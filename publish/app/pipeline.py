"""Run orchestration: the guided "Run Earnings Analysis" workflow.

Historical columns come from the verified history store (data/history),
which was produced by running this same extraction code over every
historical period. The target period is extracted again in the run itself
(live mode) or read from the store (completed example), and every stage
reported to the UI corresponds to work actually performed.
"""
import datetime as dt
import json
import time
import traceback
import uuid
from pathlib import Path

from . import ai as aimod
from . import fx as fxmod
from .companies import COMPANIES, ORDER
from .engine import Context, extract_period
from .eqt import extract_period_eqt, latest_eqt_period
from .metrics import BY_ID, DATA_METRICS
from .model import build_cells, tol_for
from .periods import FIRST, Period, parse as P, period_range
from .sources import clean_title, locate_release
from . import store

ROOT = Path(__file__).resolve().parent.parent
MAX_GAP_FILL = 8   # missing periods between the saved model and the requested period, retrieved live


class NotPublished(Exception):
    """The requested period has no published results at the source yet."""


def load_history(tk, include_updates=True):
    """The existing model for a company: seeded history plus periods saved by earlier live updates."""
    return store.load(tk) if include_updates else store.seed(tk)


def history_periods(tk):
    h = load_history(tk)
    return sorted(h["extractions"].keys(), key=P) if h else []


def company_card(tk):
    co = COMPANIES[tk]
    h = load_history(tk)
    pids = sorted(h["extractions"], key=P) if h else []
    latest = pids[-1] if pids else None
    rel = None
    if latest:
        ex = h["extractions"][latest]
        rel = (ex.get("release") or {}).get("filing_date") or ex.get("publication_date")
    full_latest = latest
    if co.frequency == "semiannual" and h:
        fulls = [p for p in pids if P(p).kind in ("H1", "FY")]
        full_latest = fulls[-1] if fulls else None
        if full_latest:
            ex = h["extractions"][full_latest]
            rel = (ex.get("release") or {}).get("filing_date") or ex.get("publication_date")
        pids = [p for p in pids if P(p) >= P(fulls[0])] if fulls else pids
    return {"ticker": tk, "name": co.name, "legal_name": co.legal_name, "currency": co.currency,
            "exchange": co.exchange, "frequency": co.frequency, "cik": co.cik,
            "latest_period": latest, "latest_label": P(latest).label if latest else None,
            "latest_period_end": P(latest).end().isoformat() if latest else None,
            "latest_release_date": rel,
            "latest_full_period": full_latest,
            "history_built": h.get("built_at") if h else None,
            "periods": pids, "notes": co.notes, "ir_url": co.ir_url,
            "selectable": selectable_periods(co),
            "updated_periods": sorted((k for k, e in (h or {}).get("extractions", {}).items() if e.get("origin") == "update"), key=P)}


def selectable_periods(co):
    """Every reporting period that has ended, from the model's first period to today. Computed from the calendar,
    so future quarters appear automatically without code changes."""
    out, p = [], max(FIRST, co.first_period)
    while p.end(co.fye_month) < dt.date.today():
        if co.frequency != "semiannual" or p.kind in ("H1", "FY"):
            out.append(p.id)
        p = p.next()
    return out[::-1]


def _emit(cb, **kw):
    if cb:
        cb(kw)


def run(tickers, target="latest", mode="live", emit=None):
    t0 = time.time()
    run_id = uuid.uuid4().hex[:10]
    tickers = [t for t in ORDER if t in tickers]
    result = {"run_id": run_id, "mode": mode, "target": target,
              "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
              "companies": [], "exceptions": [], "documents": [], "checks": []}
    ctx = Context(live=(mode == "live"))
    for tk in tickers:
        ct0 = time.time()
        co = COMPANIES[tk]
        hist = load_history(tk, include_updates=(mode == "live"))
        entry = {"ticker": tk, "name": co.name, "legal_name": co.legal_name, "currency": co.currency,
                 "exchange": co.exchange, "frequency": co.frequency, "status": "ok", "notes": co.notes}
        try:
            hist_ex = hist["extractions"] if hist else {}
            entry["history_built"] = hist.get("built_at") if hist else None
            # ---------------------------------------------------------------- locate target period
            _emit(emit, company=tk, stage="Locating financial disclosures", status="running")
            if target == "latest":
                if mode == "live":
                    T, how = detect_latest(co, ctx, hist_ex)
                else:
                    full = [k for k in hist_ex if co.frequency != "semiannual" or P(k).kind in ("H1", "FY")]
                    T, how = P(max(full, key=P)), "latest reported period in the verified history store"
            else:
                T, how = P(target), "requested historical period"
                if T < co.first_period:
                    raise ValueError(f"{co.name} has no public standalone report for {T.label}")
            _emit(emit, company=tk, stage="Locating financial disclosures", status="done",
                  detail=f"{T.label}: {how}")
            entry["new_period"] = T.id
            first = max(FIRST, co.first_period)
            periods = period_range(first, T)
            baseline = [p for p in periods if p < T]
            exs = {p.id: hist_ex[p.id] for p in baseline if p.id in hist_ex}
            origin = {pid: hist_ex[pid].get("origin", "history") for pid in exs}
            filled = {}
            # ---------------------------------------------------------------- retrieve + extract target
            if mode == "live":
                _emit(emit, company=tk, stage="Retrieving source documents", status="running")
                last_known = max((P(k) for k in hist_ex), default=None)
                gaps = [p for p in baseline if p.id not in exs and last_known is not None and p > last_known]
                if len(gaps) > MAX_GAP_FILL:
                    raise ValueError(f"{len(gaps)} reporting periods are missing between the saved model and {T.label}; "
                                     f"update an earlier period first (at most {MAX_GAP_FILL} at a time).")
                for g in gaps:
                    _emit(emit, company=tk, stage="Retrieving source documents", status="running",
                          detail=f"Filling missing period {g.label} before {T.label}")
                    gx = _extract(co, g, ctx, emit, tk)
                    gx["data_source"] = "live"
                    exs[g.id] = filled[g.id] = gx
                    origin[g.id] = "new"
                new_ex = _extract(co, T, ctx, emit, tk)
                ndocs = len(new_ex.get("documents", []))
                cached = sum(1 for d in new_ex.get("documents", []) if d.get("from_cache"))
                _emit(emit, company=tk, stage="Retrieving source documents", status="done",
                      detail=f"{ndocs} document(s); {ndocs - cached} fetched live, {cached} from cache")
                _emit(emit, company=tk, stage="Identifying financial statements", status="done",
                      detail=_ident_detail(new_ex))
                _emit(emit, company=tk, stage="Matching financial metrics", status="done",
                      detail=f"{len(new_ex['obs'])} of {len(DATA_METRICS)} standard data rows matched")
                new_ex["data_source"] = "live"
            else:
                new_ex = hist_ex.get(T.id)
                if new_ex is None:
                    raise ValueError(f"No verified history for {T.label}")
                new_ex = {**new_ex, "data_source": "cache",
                          "documents": [{**d, "from_cache": True} for d in new_ex.get("documents", [])]}
                _emit(emit, company=tk, stage="Loading verified cached extraction", status="done",
                      detail=f"History built {entry['history_built']}")
            exs[T.id] = new_ex
            origin[T.id] = "new" if mode == "live" else "history"
            # ---------------------------------------------------------------- cumulative + validation
            _emit(emit, company=tk, stage="Calculating cumulative reporting periods", status="running")
            cells, checks = build_cells(co, exs, periods, ai_props=aimod.cached_extractions())
            n_ai = sum(1 for m in DATA_METRICS if cells[m.id].get(T.id, {}).get("status") == "ai_validated")
            n_ai_rej = sum(1 for m in DATA_METRICS if cells[m.id].get(T.id, {}).get("ai_rejected"))
            if n_ai or n_ai_rej:
                _emit(emit, company=tk, stage="AI-assisted extraction (validated)", status="done",
                      detail=f"{n_ai} AI-proposed figure(s) passed independent validation for {T.label}; {n_ai_rej} rejected and left blank")
            ncalc = sum(1 for m in DATA_METRICS if cells[m.id].get(T.id, {}).get("status") == "calculated")
            _emit(emit, company=tk, stage="Calculating cumulative reporting periods", status="done",
                  detail=f"{ncalc} cumulative figure(s) derived from standalone quarters for {T.label}")
            _emit(emit, company=tk, stage="Validating extracted figures", status="running")
            checks = [c for c in checks if c["period"] == T.id or c["check"] == "Cumulative versus standalone" and c["period"] == T.id]
            checks += consistency_checks(co, T, new_ex, hist_ex, mode)
            checks.append(dup_check(co, T, hist_ex, mode))
            npass = sum(1 for c in checks if c["status"] == "pass")
            _emit(emit, company=tk, stage="Validating extracted figures", status="done",
                  detail=f"{npass} of {len(checks)} checks passed; {sum(1 for c in checks if c['status'] != 'pass')} flagged for review")
            _emit(emit, company=tk, stage="Updating financial model", status="done",
                  detail=f"{len(baseline)} historical periods preserved; {T.label} populated in a new column")
            if co.currency != "USD":
                try:
                    entry["fx"] = fxmod.rates_for(co.currency, [p for p in periods if p.kind in ("H1", "FY") or p == T],
                                                  live=(mode == "live"))
                except Exception as e:  # noqa: BLE001 - FX is only needed for the USD view
                    entry["fx"] = None
                    entry["fx_error"] = f"ECB reference rates unavailable ({type(e).__name__}); USD view left blank for {co.name}."
                    checks.append({"company": tk, "period": T.id, "metric": "", "check": "Currency verification",
                                   "status": "review", "detail": entry["fx_error"]})
            if mode == "live":
                store.save_periods(tk, {**filled, T.id: new_ex})
                entry["saved_periods"] = [*filled, T.id]
                if filled:
                    checks.append({"company": tk, "period": T.id, "metric": "", "check": "Missing period retrieval",
                                   "status": "pass", "detail": f"{', '.join(P(x).label for x in filled)} were not in the saved model and "
                                                               "were retrieved live before the requested period."})
            entry.update({"periods": [p.id for p in periods], "cells": cells, "checks": checks, "origin": origin,
                          "awaiting": sorted(m for m, v in new_ex.get("missing", {}).items() if v.get("category") == "Awaiting filing"),
                          "release_dates": {pid: ((exs[pid].get("release") or {}).get("filing_date")
                                                  or exs[pid].get("publication_date")) for pid in exs},
                          "documents": new_ex.get("documents", []), "data_source": new_ex["data_source"],
                          "retrieved_at": _retrieved(new_ex)})
            _emit(emit, company=tk, stage="Generating source notes", status="done",
                  detail=f"{sum(1 for m in DATA_METRICS if cells[m.id].get(T.id, {}).get('status') in ('reported', 'calculated'))} cell notes for {T.label}")
        except Exception as e:  # noqa: BLE001 - surface any failure as a company-level exception
            entry["status"] = "failed"
            entry["error"] = friendly_error(e)
            entry["trace"] = traceback.format_exc()[-1500:]
            _emit(emit, company=tk, stage="Processing failed", status="error", detail=entry["error"])
        entry["seconds"] = round(time.time() - ct0, 1)
        result["companies"].append(entry)
    result["all_failed"] = not any(c["status"] == "ok" for c in result["companies"])
    if result["all_failed"]:
        result["duration_s"] = round(time.time() - t0, 1)
        return result
    _emit(emit, company="ALL", stage="Creating the consolidated dashboard", status="running")
    assemble(result)
    run_ai(result, emit, allow_live=(mode == "live"))
    result["duration_s"] = round(time.time() - t0, 1)
    result["summary"] = summarize(result)
    _emit(emit, company="ALL", stage="Creating the consolidated dashboard", status="done")
    return result


def _extract(co, T, ctx, emit, tk):
    """Live retrieval and extraction of one period. Raises NotPublished if the source has nothing for it yet."""
    if co.cik is None:
        ex = extract_period_eqt(co, T, ctx, live=True, emit=lambda **k: _emit(emit, company=tk, **k))
        if T.kind in ("H1", "FY") and not ex.get("documents"):
            raise NotPublished(f"EQT AB has not yet published its {'Half-year' if T.kind == 'H1' else 'Year-end'} "
                               f"Report {T.fy} on its investor relations site.")
    else:
        ex = extract_period(co, T, ctx)
        if not ex.get("release") and not ex.get("report"):
            raise NotPublished(f"No {T.label} earnings release or 10-Q/10-K for {co.name} has been published on SEC EDGAR yet.")
    return ex


def friendly_error(e):
    msg = str(e)
    if isinstance(e, NotPublished):
        return msg
    if "socks" in msg.lower() or "proxy" in msg.lower():
        return "The server's network proxy blocked the connection to the document source. No figures were changed."
    if type(e).__name__ == "RetrievalError":
        return f"The source document could not be retrieved ({msg}). No figures were changed; please try again shortly."
    return f"Processing failed ({type(e).__name__}: {msg[:200]}). No figures were changed."


def run_ai(result, emit=None, allow_live=False):
    """AI analysis stage. Failures are contained: the model and workbook never depend on it."""
    t0 = time.time()
    status = aimod.live_status()
    out = {"status": status, "companies": {}, "peer": None, "exception_log": [], "errors": []}
    ok_cos = [c for c in result["companies"] if c["status"] == "ok"]
    for c in ok_cos:
        _emit(emit, company=c["ticker"], stage="AI earnings analysis", status="running")
        try:
            a = aimod.analyse_company(c, result, allow_live=allow_live and status["available"])
        except Exception as e:  # noqa: BLE001
            a = {"available": False, "ticker": c["ticker"], "period": c.get("new_period"),
                 "reason": f"AI analysis failed ({type(e).__name__}); financial model unaffected."}
            out["errors"].append(a["reason"])
        out["companies"][c["ticker"]] = a
        if a.get("available"):
            st = a["stats"]
            _emit(emit, company=c["ticker"], stage="AI earnings analysis", status="done",
                  detail=f"{a['meta'].get('mode', '').capitalize()} result: {st['verified']} of {st['claims']} claims passed citation validation"
                         + (f"; {st['withheld']} withheld" if st["withheld"] else ""))
        else:
            _emit(emit, company=c["ticker"], stage="AI earnings analysis", status="skipped", detail=a.get("reason", ""))
    try:
        out["exception_log"] = aimod.analyse_exceptions(result)
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"AI exception investigation failed ({type(e).__name__})")
    if len(ok_cos) >= 2:
        from .workbook import like_for_like_period
        lfl = like_for_like_period(ok_cos)
        if lfl:
            try:
                out["peer"] = aimod.peer_analysis(result, lfl)
            except Exception as e:  # noqa: BLE001
                out["peer"] = {"available": False, "period": lfl, "reason": f"AI peer analysis failed ({type(e).__name__})"}
    out["seconds"] = round(time.time() - t0, 2)
    result["ai"] = out
    n_inv = sum(1 for e in result["exceptions"] if e.get("ai"))
    _emit(emit, company="ALL", stage="AI exception investigation", status="done",
          detail=f"{n_inv} exception(s) carry a validated AI investigation")


def preview_sources(tickers, target="latest"):
    """Identify (but do not extract) the source documents a run would use, for the review step."""
    from .eqt import _find, list_reports
    ctx = Context(live=True)
    out = []
    for tk in [t for t in ORDER if t in tickers]:
        co = COMPANIES[tk]
        item = {"ticker": tk, "name": co.name, "currency": co.currency, "documents": [], "note": ""}
        try:
            hist_ex = (load_history(tk) or {}).get("extractions", {})
            if target == "latest":
                T, how = detect_latest(co, ctx, hist_ex)
            else:
                T, how = P(target), "requested period"
            item.update({"period": T.id, "period_label": T.label, "how": how})
            if co.cik is None:
                events, _ = list_reports(live=True)
                title, ev = _find(events, T)
                if ev:
                    item["documents"].append({"role": "Half-year / Year-end Report (PDF)", "title": f"EQT AB {title}",
                                              "date": ev["date"], "url": ev["report_url"]})
            else:
                rel = locate_release(co, T, filings=ctx.get_filings(co))
                if rel:
                    item["documents"].append({"role": f"Earnings release ({rel['form']} {rel['exhibit']})", "title": rel["title"],
                                              "date": rel["filing_date"], "url": rel["url"]})
                item["documents"].append({"role": "XBRL financial statements", "title": "10-Q / 10-K / 6-K XBRL company facts (SEC EDGAR)",
                                          "date": "", "url": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{co.cik:010d}.json"})
            if not any("release" in d["role"].lower() or "report" in d["role"].lower() for d in item["documents"]):
                item["note"] = "Earnings release not found yet; the run will report this as a missing source document."
        except Exception as e:  # noqa: BLE001
            item["note"] = f"Source lookup failed ({type(e).__name__}); the run will retry."
        out.append(item)
    return out


def _ident_detail(ex):
    parts = []
    if ex.get("report"):
        parts.append(f"{ex['report']['form']} financial statements (XBRL)")
    if ex.get("release"):
        parts.append(f"earnings release {ex['release'].get('exhibit') or ex['release'].get('title')}")
    for d in ex.get("documents", []):
        if d.get("role", "").startswith("Interim") or d.get("role", "").startswith("Half-year") or d.get("role", "").startswith("Year-end"):
            parts.append(d.get("title"))
    return "; ".join(dict.fromkeys(parts)) or "no statements identified"


def _retrieved(ex):
    ts = [d.get("retrieved_at") for d in ex.get("documents", []) if d.get("retrieved_at")]
    return max(ts) if ts else None


def detect_latest(co, ctx, hist_ex):
    """Check the source for releases newer than the history store."""
    known = sorted(hist_ex, key=P)
    last = P(known[-1]) if known else max(FIRST, co.first_period)
    if co.cik is None:
        p = latest_eqt_period(co, ctx)
        return p, "latest report on eqtgroup.com"
    filings = ctx.get_filings(co)
    cand = last.next()
    while cand.end(co.fye_month) < dt.date.today():
        if locate_release(co, cand, filings=filings):
            last = cand
            cand = cand.next()
        else:
            break
    return last, ("new earnings release found on SEC EDGAR" if last.id not in hist_ex
                  else "no newer earnings release published yet; latest period retrieved again and checked")


def consistency_checks(co, T, new_ex, hist_ex, mode):
    out = []
    old = hist_ex.get(T.id)
    if mode != "live":
        return out
    if not old:
        out.append({"company": co.ticker, "period": T.id, "metric": "", "check": "Historical consistency",
                    "status": "pass", "detail": f"{T.label} is new – not present in the verified history store."})
        return out
    diffs, same = [], 0
    for m in DATA_METRICS:
        a, b = new_ex["obs"].get(m.id), old["obs"].get(m.id)
        if a and b:
            if abs(a["value"] - b["value"]) <= tol_for(m, b["value"]):
                same += 1
            else:
                diffs.append(f"{m.name}: live {a['value']:,.2f} vs stored {b['value']:,.2f}")
        elif bool(a) != bool(b):
            diffs.append(f"{m.name}: {'found live but not in history' if a else 'in history but not found live'}")
    out.append({"company": co.ticker, "period": T.id, "metric": "", "check": "Historical consistency",
                "status": "pass" if not diffs else "review",
                "detail": f"Live extraction re-compared with verified history: {same} identical values"
                          + (f"; differences: {'; '.join(diffs)}" if diffs else ".")})
    return out


def dup_check(co, T, hist_ex, mode):
    if T.id in hist_ex:
        return {"company": co.ticker, "period": T.id, "metric": "", "check": "Duplicate period detection",
                "status": "pass", "detail": f"{T.label} already exists in the historical model. The column is refreshed in place – "
                                            "no duplicate column created and no earlier period overwritten."}
    return {"company": co.ticker, "period": T.id, "metric": "", "check": "Duplicate period detection", "status": "pass",
            "detail": f"{T.label} not previously in the model; appended as the next column after the last historical period."}


NEXT_DOC = {"Not disclosed": "Earnings supplement or 10-Q/annual report MD&A (if the company discloses the metric elsewhere)",
            "Not applicable": "None",
            "Unavailable quarterly reporting": "None – the company does not publish this figure for the period",
            "Inconsistent metric definition": "None – structural difference documented in Metric Definitions",
            "Unable to verify": "Matching table in the 10-Q / 10-K MD&A",
            "Missing source document": "Company investor relations site / SEC EDGAR filing index",
            "Awaiting filing": "The 10-Q / 10-K for this period, once filed on SEC EDGAR"}
ACTION = {"Not disclosed": "No action – left blank by design", "Not applicable": "No action",
          "Unavailable quarterly reporting": "No action – do not interpolate",
          "Inconsistent metric definition": "No action – excluded from comparisons",
          "Unable to verify": "Analyst to verify against source and populate manually if confirmed",
          "Missing source document": "Retry retrieval; check filing calendar",
          "Awaiting filing": "Run the update again for this period after the filing is published"}


def assemble(result):
    for c in result["companies"]:
        if c["status"] != "ok":
            result["exceptions"].append({"company": c["ticker"], "period": c.get("new_period", ""), "metric": "All metrics",
                                         "category": "Missing source document", "explanation": c.get("error", ""),
                                         "documents": "", "additional": NEXT_DOC["Missing source document"],
                                         "action": "Retry the run; if it persists, check the source website",
                                         "status": "Open"})
            continue
        T = c["new_period"]
        docs = "; ".join(f"{d.get('role')}: {d.get('title') or d.get('url')}" for d in c["documents"])
        for m in DATA_METRICS:
            cell = c["cells"][m.id].get(T)
            if cell and cell["status"] in ("missing", "na"):
                cat = cell.get("category", "Not disclosed")
                result["exceptions"].append({"company": c["ticker"], "period": P(T).label, "metric": m.name,
                                             "period_id": T, "metric_id": m.id,
                                             "category": cat, "explanation": cell.get("reason", ""), "documents": docs,
                                             "additional": NEXT_DOC.get(cat, ""), "action": ACTION.get(cat, "Analyst review"),
                                             "status": ("Open – analyst review" if cat == "Unable to verify" else
                                                        "Open – awaiting filing" if cat == "Awaiting filing" else "Closed – expected")})
        for ch in c["checks"]:
            if ch["status"] != "pass":
                result["exceptions"].append({"company": c["ticker"], "period": P(ch["period"]).label,
                                             "period_id": ch["period"], "metric_id": ch["metric"] or "", "check": ch["check"],
                                             "metric": BY_ID[ch["metric"]].name if ch["metric"] in BY_ID else "General",
                                             "category": {"Unusual change from prior period": "Manual review required",
                                                          "Discrepancy between official sources": "Conflicting reported figures",
                                                          "Cumulative versus standalone": "Calculation discrepancy",
                                                          "Unit verification": "Manual review required"}.get(ch["check"], "Manual review required"),
                                             "explanation": f"{ch['check']}: {ch['detail']}", "documents": docs,
                                             "additional": "Original filing and later filing for the same period" if "Discrepancy" in ch["check"] else "",
                                             "action": "Analyst review", "status": "Open – analyst review"})
        for d in c["documents"]:
            result["documents"].append({"company": c["ticker"], "period": P(T).label, **d,
                                        "title": clean_title(d.get("title"))})
        result["checks"] += c["checks"]


def summarize(result):
    comps = [c for c in result["companies"] if c["status"] == "ok"]
    by = []
    tot = {"reported": 0, "calculated": 0, "blank": 0}
    for c in comps:
        T = c["new_period"]
        rep = sum(1 for m in DATA_METRICS if c["cells"][m.id].get(T, {}).get("status") == "reported")
        calc = sum(1 for m in DATA_METRICS if c["cells"][m.id].get(T, {}).get("status") == "calculated")
        aiv = sum(1 for m in DATA_METRICS if c["cells"][m.id].get(T, {}).get("status") == "ai_validated")
        blank = len(DATA_METRICS) - rep - calc - aiv
        tot["ai"] = tot.get("ai", 0) + aiv
        tot["reported"] += rep
        tot["calculated"] += calc
        tot["blank"] += blank
        cp = sum(1 for x in c["checks"] if x["status"] == "pass")
        by.append({"ticker": c["ticker"], "period": P(T).label, "release_date": c["release_dates"].get(T) or "",
                   "populated": rep + calc + aiv, "reported": rep, "calculated": calc, "ai": aiv, "blank": blank,
                   "checks_pass": cp, "checks_total": len(c["checks"]),
                   "checks_review": len(c["checks"]) - cp, "seconds": c["seconds"],
                   "data_source": ("Live extraction" if c["data_source"] == "live" else "Completed example (prepared from filings)")})
    allchecks = result["checks"]
    docs = result["documents"]
    return {"mode_text": "Live analysis" if result["mode"] == "live" else "Completed example, prepared from the companies' public filings",
            "duration_s": result.get("duration_s"), "companies_ok": len(comps), "companies_total": len(result["companies"]),
            "periods_text": ", ".join(f"{c['ticker']} {P(c['new_period']).label}" for c in comps),
            "documents": len(docs), "docs_live": sum(1 for d in docs if not d.get("from_cache")),
            "docs_cached": sum(1 for d in docs if d.get("from_cache")),
            "populated": tot["reported"] + tot["calculated"] + tot.get("ai", 0), "ai": tot.get("ai", 0), **tot,
            "checks_pass": sum(1 for x in allchecks if x["status"] == "pass"), "checks_total": len(allchecks),
            "checks_review": sum(1 for x in allchecks if x["status"] != "pass"),
            "exceptions": len(result["exceptions"]), "by_company": by}
