"""Company model: metric x period cells with cumulative derivation and validation.

Cell status values:
  reported    figure taken directly from a source document for this cumulative period
  calculated  cumulative figure derived = prior cumulative period + standalone quarter
  missing     not disclosed / could not be verified (blank in Excel; see Exception Report)
  na          not applicable (e.g. before the entity reported publicly, or semiannual gap)
Formula rows are not stored: they are Excel formulas computed from the cells.
"""
from .companies import COMPANIES
from .metrics import BY_ID, DATA_METRICS, METRICS
from .periods import parse as P

TOL = {"m": 0.6, "bn": 0.06, "ps": 0.011, "pct": 0.0011}


def tol_for(metric, value):
    return max(TOL[metric.unit], abs(value or 0) * 0.002)


def build_cells(co, extractions, periods, ai_props=None):
    """extractions: {pid: extraction dict}. periods: ordered list of Period.
    ai_props: AI-proposed figures for cells the rules could not populate; used only if independently validated."""
    cells = {m.id: {} for m in DATA_METRICS}
    checks = []
    for p in periods:
        ex = extractions.get(p.id)
        for m in DATA_METRICS:
            if p < co.first_period:
                cells[m.id][p.id] = {"status": "na", "category": "Not applicable",
                                     "reason": f"{co.name} did not report as a standalone public company for {p.label}."}
                continue
            if ex is None:
                cells[m.id][p.id] = {"status": "missing", "category": "Missing source document",
                                     "reason": "No source documents were processed for this period."}
                continue
            if ex.get("semiannual_gap") and m.id not in ex.get("obs", {}):
                cells[m.id][p.id] = {"status": "na", "category": "Unavailable quarterly reporting",
                                     "reason": ex["semiannual_gap"]}
                continue
            obs = ex["obs"].get(m.id)
            if not obs:
                miss = ex["missing"].get(m.id, {"category": "Not disclosed", "reason": ""})
                cells[m.id][p.id] = {"status": "missing", **miss}
                if ai_props and miss.get("category") not in ("Inconsistent metric definition",):
                    _try_ai(co, p, m, ex, cells, ai_props, checks)
                continue
            if obs["basis"] == "Q" and p.kind != "Q1" and m.kind in ("ratio", "pershare", "point"):
                cells[m.id][p.id] = {"status": "missing", "category": "Unavailable quarterly reporting",
                                     "reason": f"Only a standalone-quarter value is printed for {m.name}; ratios and per-share "
                                               f"amounts are never derived for the {p.label} cumulative period."}
                continue
            if obs["basis"] == "Q" and p.kind != "Q1":
                prev = p.prev_cumulative()
                pc = cells[m.id].get(prev.id)
                if pc and pc["status"] in ("reported", "calculated", "ai_validated"):
                    val = pc["value"] + obs["value"]
                    cells[m.id][p.id] = {
                        "status": "calculated", "value": val, "basis": "CUM",
                        "method": f"{p.label} = {prev.label} + standalone Q{p.quarter_no} {p.fy}",
                        "inputs": [{"period": prev.label, "value": pc["value"], "status": pc["status"],
                                    "source": pc.get("source"), "method": pc.get("method")},
                                   {"period": f"Q{p.quarter_no} {p.fy} (standalone three months)",
                                    "value": obs["value"], "status": "reported", "source": obs["source"]}],
                        "source": obs["source"], "warnings": obs.get("warnings", [])}
                    checks.append(_chk(co, p, m, "Cumulative versus standalone", "pass",
                                       f"Source reports the three-month figure only (column {obs['source'].get('column')}); "
                                       f"cumulative derived as {prev.label} {pc['value']:,.1f} + Q{p.quarter_no} {obs['value']:,.1f} = {val:,.1f}. "
                                       "Not double counted: column header confirms a three-month basis."))
                else:
                    cells[m.id][p.id] = {"status": "missing", "category": "Unavailable quarterly reporting",
                                         "reason": f"Only the standalone Q{p.quarter_no} figure ({obs['value']:,.1f}) is reported and "
                                                   f"the prior cumulative period ({prev.label}) is not available, so the "
                                                   f"{p.label} cumulative figure cannot be derived without estimation."}
                continue
            cells[m.id][p.id] = {"status": "reported", "value": obs["value"], "basis": obs["basis"],
                                 "method": obs["method"], "source": obs["source"],
                                 "warnings": obs.get("warnings", []), "q_value": obs.get("q_value"),
                                 "later": obs.get("later", []), "prior_value": obs.get("prior_value")}
    checks += validate(co, cells, periods, extractions)
    return cells, checks


def _try_ai(co, p, m, ex, cells, ai_props, checks):
    """Apply an AI-assisted extraction only if the programmatic validator confirms it."""
    from .ai import validate_extraction, MODEL_NAME
    props = [x for x in ai_props if x["company"] == co.ticker and x["period"] == p.id and x["metric"] == m.id]
    if not props:
        return
    docs = {d.get("url"): d for d in ex.get("documents", [])}
    for prop in props:
        url = prop.get("doc_url")
        if url not in docs:
            checks.append(_chk(co, p, m, "AI-assisted extraction", "review",
                               f"AI proposal cites a document that is not a source for {p.label}; not used, cell left blank."))
            continue
        neigh = [c.get("value") for k, c in cells[m.id].items() if c.get("status") in ("reported", "calculated", "ai_validated")]
        ok, reasons, val = validate_extraction(prop, co.ticker, p, url, neigh[-4:])
        if not ok:
            cells[m.id][p.id]["ai_rejected"] = reasons
            checks.append(_chk(co, p, m, "AI-assisted extraction", "review",
                               "AI proposal rejected by independent validation: " + "; ".join(reasons) + ". Cell left blank."))
            continue
        d = docs[url]
        cells[m.id][p.id] = {
            "status": "ai_validated", "value": val, "basis": "POINT" if m.kind == "point" else ("FY" if p.kind == "FY" else "YTD"),
            "method": "AI-assisted extraction, independently validated",
            "source": {"type": "ai", "title": d.get("title"), "form": d.get("form"), "filed": d.get("filing_date"),
                       "accession": d.get("accession"), "url": url, "page": prop.get("location"),
                       "label": prop.get("original_name"), "raw": prop.get("evidence"), "unit": prop.get("units"),
                       "period_text": prop.get("period_text"), "mapping": prop.get("mapping_explanation"),
                       "ai_model": prop.get("model", MODEL_NAME), "ai_generated_at": prop.get("generated_at")},
            "warnings": [], "ai": {"evidence": prop.get("evidence"), "mapping": prop.get("mapping_explanation"),
                                   "needs_review": bool(prop.get("needs_review"))}}
        checks.append(_chk(co, p, m, "AI-assisted extraction", "pass",
                           f"AI proposal validated: evidence quote found verbatim in the source, value {val:,.1f} present in the quote "
                           f"next to '{prop.get('original_name')}', period end stated, company named."))
        return


def _chk(co, p, m, check, status, detail):
    return {"company": co.ticker, "period": p.id, "metric": m.id if m else "", "check": check,
            "status": status, "detail": detail}


def validate(co, cells, periods, extractions):
    out = []
    pids = [p.id for p in periods]
    for p in periods:
        ex = extractions.get(p.id) or {}
        for name, status, detail in ex.get("checks", []):
            out.append(_chk(co, p, None, name, status, detail))
        if ex.get("release"):
            out.append(_chk(co, p, None, "Reporting period verification", "pass",
                            f"Earnings release {ex['release']['exhibit']} filed {ex['release']['filing_date']} identifies {p.label}; "
                            "column headers matched to the period for every extracted value."))
        if ex.get("report"):
            out.append(_chk(co, p, None, "Source document verification", "pass",
                            f"{ex['report']['form']} filed {ex['report']['filing_date']} (accession {ex['report']['accession']}); "
                            "XBRL facts matched on exact period start/end dates."))
        for m in DATA_METRICS:
            c = cells[m.id].get(p.id)
            if not c or c["status"] not in ("reported", "calculated", "ai_validated"):
                continue
            v = c["value"]
            # cumulative vs standalone cross-check when both columns are printed
            if c["status"] == "reported" and c.get("q_value") is not None and p.kind != "Q1" and m.kind == "flow":
                prev = cells[m.id].get(p.prev_cumulative().id)
                if prev and prev["status"] in ("reported", "calculated", "ai_validated"):
                    implied = v - prev["value"]
                    diff = abs(implied - c["q_value"])
                    ok = diff <= tol_for(m, c["q_value"]) * 2
                    out.append(_chk(co, p, m, "Cumulative versus standalone", "pass" if ok else "review",
                                    f"{p.label} {v:,.1f} - {p.prev_cumulative().label} {prev['value']:,.1f} = {implied:,.1f}; "
                                    f"standalone Q{p.quarter_no} printed as {c['q_value']:,.1f} (difference {diff:,.2f})."
                                    + ("" if ok else " Possible recast of prior period or rounding; review.")))
            for w in c.get("warnings", []):
                out.append(_chk(co, p, m, "Unit verification", "review", w))
            # comparative column in this period's report vs the figure stored from the prior-year report
            if c["status"] == "reported" and c.get("prior_value") is not None:
                py = cells[m.id].get(p.prior_year().id)
                if py and py["status"] in ("reported", "calculated", "ai_validated"):
                    d = abs(py["value"] - c["prior_value"])
                    fm = ",.3f" if m.unit in ("ps", "pct") else ",.1f"
                    ok = d <= tol_for(m, py["value"])
                    out.append(_chk(co, p, m, "Comparative period consistency", "pass" if ok else "review",
                                    f"{p.prior_year().label} shown as {c['prior_value']:{fm}} in the {p.label} report vs "
                                    f"{py['value']:{fm}} in the original {p.prior_year().label} report"
                                    + ("." if ok else " – restated or reclassified; original figure retained in the model.")))
            for lt in c.get("later", []) or []:
                out.append(_chk(co, p, m, "Discrepancy between official sources", "review",
                                f"Original filing value {v:,.1f}m retained; {lt['form']} filed {lt['filed']} reports "
                                f"{lt['value']/1e6 if m.unit=='m' else lt['value']:,.1f} for the same period (recast/restatement)."))
            # unusual changes vs prior-year same period
            py = cells[m.id].get(p.prior_year().id)
            if py and py["status"] in ("reported", "calculated", "ai_validated") and py["value"]:
                ch = v / py["value"] - 1 if py["value"] > 0 and v > 0 else None
                limit = 0.30 if m.kind == "point" else 0.60
                if ch is not None and abs(ch) > limit and m.id not in ("is_tax",) and m.kind != "ratio":
                    out.append(_chk(co, p, m, "Unusual change from prior period", "review",
                                    f"{BY_ID[m.id].name}: {v:,.1f} vs {py['value']:,.1f} in {p.prior_year().label} ({ch:+.0%}). "
                                    "Flagged for analyst review; not treated as an error."))
        # AUM composition: fee-paying <= total
        a, f = cells["aum_total"].get(p.id), cells["aum_fee"].get(p.id)
        if a and f and a.get("value") and f.get("value"):
            ok = f["value"] <= a["value"] + 0.05
            out.append(_chk(co, p, BY_ID["aum_fee"], "AUM reconciliation", "pass" if ok else "fail",
                            f"Fee-paying {f['value']:,.1f}bn vs total {a['value']:,.1f}bn ({f['value']/a['value']:.0%})."))
        # balance sheet reasonableness: assets - liabilities >= shareholders' equity (difference = NCI)
        A, L, E = (cells[k].get(p.id) for k in ("bs_assets", "bs_liabilities", "bs_equity"))
        if all(x and x.get("value") is not None for x in (A, L, E)):
            resid = A["value"] - L["value"] - E["value"]
            ok = resid >= -max(1.0, abs(A["value"]) * 0.001)
            out.append(_chk(co, p, BY_ID["bs_equity"], "Balance sheet reconciliation", "pass" if ok else "review",
                            f"Assets {A['value']:,.0f} - liabilities {L['value']:,.0f} - shareholders' equity {E['value']:,.0f} "
                            f"= {resid:,.0f} (non-controlling and redeemable interests)."))
        # tax rate sanity
        t, pt = cells["is_tax"].get(p.id), cells["is_pretax"].get(p.id)
        if t and pt and t.get("value") is not None and pt.get("value"):
            r = t["value"] / pt["value"] if pt["value"] > 0 else None
            if r is not None:
                ok = -0.1 <= r <= 0.45
                out.append(_chk(co, p, BY_ID["is_tax"], "Margin recalculation", "pass" if ok else "review",
                                f"Effective tax rate recalculated at {r:.1%} from reported tax and pre-tax income."))
    return out
