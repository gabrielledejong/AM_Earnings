"""Shape a pipeline result for the browser.

The browser receives display-ready rows: each cell carries its value, its
status (reported / calculated / formula / missing / na) and the same source
note text that is written into the Excel cell note, so the web view and the
workbook always show identical citations.
"""
from .mappings import MAP
from .metrics import BY_ID, METRICS, SECTIONS
from .notes import note_text
from .periods import parse as P
from .workbook import eval_formula, like_for_like_period, _num, DASH_ROWS, PEER_STATS

EXAMPLE_NOTE = "Completed example: cached verified data, not newly extracted in this session."


def _formula_note(m):
    f = m.formula
    if f.startswith("yoy:") or f.startswith("yoypos:"):
        src = BY_ID[f.split(":")[1].strip("{}")].name
        return f"Formula: {src} / {src} for the same period of the prior year − 1. Blank if either input is blank; n/m if the prior-year value is zero or negative" + (" or either period is a loss." if f.startswith("yoypos:") else ".")
    if f.startswith("taxrate:"):
        return "Formula: Income tax expense / Income before taxes. Blank if either input is blank; n/m if pre-tax income is zero or negative."
    a, b = [BY_ID[x.strip("{}")].name for x in f.split("/")]
    return f"Formula: {a} / {b}. Blank if either input is blank; n/m if the denominator is zero."


def company_view(c):
    periods = c["periods"]
    ccy = c["currency"]
    vals = {m.id: {pid: _num(c["cells"][m.id].get(pid)) for pid in periods} for m in METRICS if m.kind != "formula"}
    flagged = {(k.get("metric"), k.get("period")) for k in c.get("checks", []) if k.get("status") != "pass"}
    rows = []
    for sec, title in SECTIONS:
        rows.append({"type": "section", "label": f"{sec}. {title}"})
        for m in [x for x in METRICS if x.section == sec]:
            unit = {"m": f"{ccy} m", "bn": f"{ccy} bn", "ps": f"{ccy}/share", "pct": "%"}[m.unit]
            r = {"type": "metric", "id": m.id, "label": m.name, "unit": unit, "fmt": m.unit, "kind": m.kind, "cells": {}}
            if m.kind == "formula":
                fnote = _formula_note(m)
                for pid in periods:
                    v = eval_formula(m, vals, pid, periods)
                    if v is None:
                        r["cells"][pid] = {"s": "na", "note": "Prior-year comparative period not in the model."}
                    elif v == "":
                        r["cells"][pid] = {"s": "formula", "v": None, "note": fnote + "\nResult blank: an input is not populated."}
                    elif v == "n/m":
                        r["cells"][pid] = {"s": "formula", "v": "n/m", "note": fnote}
                    else:
                        r["cells"][pid] = {"s": "formula", "v": v, "note": fnote}
            else:
                for pid in periods:
                    cell = c["cells"][m.id].get(pid)
                    if not cell:
                        r["cells"][pid] = {"s": "missing", "note": "Not populated."}
                        continue
                    st = cell["status"]
                    out = {"s": st, "note": note_text(cell, m, ccy)}
                    if (m.id, pid) in flagged:
                        out["flag"] = True
                    if st in ("reported", "calculated", "ai_validated"):
                        out["v"] = cell["value"]
                    else:
                        out["cat"] = cell.get("category")
                    r["cells"][pid] = out
            rows.append(r)
    mp = MAP.get(c["ticker"], {})
    mapping = []
    for m in METRICS:
        if m.kind == "formula":
            continue
        e = mp.get(m.id, {})
        mapping.append({"metric": m.name, "company_name": e.get("name", "") if not e.get("blank") else "Not populated",
                        "comparability": e.get("blank") or e.get("comparability", "")})
    return {"ticker": c["ticker"], "name": c["name"], "legal_name": c["legal_name"], "currency": ccy,
            "frequency": c["frequency"], "exchange": c["exchange"], "periods": periods,
            "period_labels": {pid: P(pid).label for pid in periods}, "new_period": c["new_period"],
            "new_label": P(c["new_period"]).label, "rows": rows, "notes": c.get("notes", []),
            "release_dates": c.get("release_dates", {}), "data_source": c.get("data_source"),
            "origin": c.get("origin", {}), "awaiting": c.get("awaiting", []), "saved_periods": c.get("saved_periods", []),
            "retrieved_at": c.get("retrieved_at"), "history_built": c.get("history_built"),
            "seconds": c.get("seconds"), "checks": c.get("checks", []), "documents": c.get("documents", []),
            "mapping": mapping, "fx": c.get("fx")}


def dashboard_view(companies):
    if not companies:
        return {}
    lfl = like_for_like_period(companies)
    views = []
    if lfl and len(companies) > 1:
        views.append({"title": f"Like-for-like – {P(lfl).label}", "pmap": {c["ticker"]: lfl for c in companies},
                      "sub": f"Same cumulative period for every company ({P(lfl).describe()})."})
    views += [{"title": "Latest available results", "pmap": {c["ticker"]: c["new_period"] for c in companies},
              "sub": "Each company's most recent period. Where period lengths differ, flow figures are not directly comparable."}]
    out = []
    for v in views:
        groups = []
        for gname, mids in DASH_ROWS:
            rows = []
            for mid in mids:
                m = BY_ID[mid]
                cells, nums = {}, []
                for c in companies:
                    pid = v["pmap"][c["ticker"]]
                    if pid not in c["periods"]:
                        cells[c["ticker"]] = {"s": "na", "note": "Period not in this company's model."}
                        continue
                    if m.kind == "formula":
                        vals = {x.id: {p: _num(c["cells"][x.id].get(p)) for p in c["periods"]} for x in METRICS if x.kind != "formula"}
                        val = eval_formula(m, vals, pid, c["periods"])
                        if val in (None, ""):
                            cells[c["ticker"]] = {"s": "formula", "v": None, "note": _formula_note(m) + "\nBlank: input not populated."}
                        else:
                            cells[c["ticker"]] = {"s": "formula", "v": val, "note": _formula_note(m)}
                            if isinstance(val, float):
                                nums.append(val)
                    else:
                        cell = c["cells"][mid].get(pid)
                        if cell and cell["status"] in ("reported", "calculated", "ai_validated"):
                            cells[c["ticker"]] = {"s": cell["status"], "v": cell["value"], "note": note_text(cell, m, c["currency"])}
                        else:
                            cells[c["ticker"]] = {"s": (cell or {}).get("status", "missing"),
                                                  "note": note_text(cell, m, c["currency"]) if cell else "Not populated."}
                stats = None
                if mid in PEER_STATS and len(nums) >= 3:
                    nums.sort()
                    mid_v = nums[len(nums) // 2] if len(nums) % 2 else (nums[len(nums) // 2 - 1] + nums[len(nums) // 2]) / 2
                    stats = {"avg": sum(nums) / len(nums), "median": mid_v, "n": len(nums)}
                rows.append({"id": mid, "label": m.name, "fmt": m.unit, "cells": cells, "stats": stats})
            groups.append({"name": gname, "rows": rows})
        out.append({"title": v["title"], "sub": v["sub"],
                    "periods": {c["ticker"]: P(v["pmap"][c["ticker"]]).label for c in companies},
                    "currencies": {c["ticker"]: c["currency"] for c in companies}, "groups": groups})
    return {"views": out, "tickers": [c["ticker"] for c in companies]}


def result_view(result):
    comps = [c for c in result["companies"] if c.get("status") == "ok"]
    failed = [{"ticker": c["ticker"], "name": c["name"], "error": c.get("error")} for c in result["companies"] if c.get("status") != "ok"]
    return {"run_id": result["run_id"], "mode": result["mode"], "generated_at": result["generated_at"],
            "summary": result["summary"], "exceptions": result["exceptions"], "documents": result["documents"],
            "companies": [company_view(c) for c in comps], "failed": failed,
            "dashboard": dashboard_view(comps), "peer": peer_view(comps),
            "example_note": EXAMPLE_NOTE if result["mode"] == "example" else None,
            "ai": result.get("ai")}


# ------------------------------------------------------------------ calculated peer comparison (no AI)
PEER_ROWS = [  # (label, metric, mode)  usd: converted to USD; ratio: as reported / calculated
    ("Total AUM (USD bn)", "aum_total", "usd"),
    ("Total AUM growth, YoY", "aum_yoy", "ratio"),
    ("Fee-paying AUM (USD bn)", "aum_fee", "usd"),
    ("Fee-paying share of total AUM", "aum_fee_pct", "ratio"),
    ("Management fees (USD m)", "alt_mgmt_fees", "usd"),
    ("Management fee growth, YoY", "alt_mgmt_yoy", "ratio"),
    ("Fee-related earnings (USD m)", "alt_fre", "usd"),
    ("FRE growth, YoY", "alt_fre_yoy", "ratio"),
    ("FRE margin, company-reported", "alt_fre_margin", "ratio"),
    ("Dry powder (USD bn)", "cap_dry_powder", "usd"),
]
NOT_RANKED = {"alt_fre_margin", "cap_dry_powder"}   # company-defined measures: shown, never ranked or averaged


def _metric_value(c, mid, pid):
    m = BY_ID[mid]
    if m.kind == "formula":
        vals = {x.id: {p: _num(c["cells"][x.id].get(p)) for p in c["periods"]} for x in METRICS if x.kind != "formula"}
        v = eval_formula(m, vals, pid, c["periods"])
        return v if isinstance(v, float) else None
    return _num(c["cells"][mid].get(pid))


def peer_view(companies):
    if len(companies) < 2:
        return None
    lfl = like_for_like_period(companies)
    if not lfl:
        return {"period": None, "reason": "The selected companies have no reporting period in common with comparable data."}
    rows = []
    for label, mid, mode in PEER_ROWS:
        cells = {}
        for c in companies:
            v = _metric_value(c, mid, lfl)
            note = ""
            if v is not None and mode == "usd" and c["currency"] != "USD":
                fx = (c.get("fx") or {}).get(lfl)
                if not fx:
                    v, note = None, "No ECB rate available; not converted."
                else:
                    r = fx["end"] if BY_ID[mid].kind == "point" else fx["avg"]
                    note = f"Converted from {c['currency']} at {r:.4f} ({'period-end' if BY_ID[mid].kind == 'point' else 'period-average'} ECB rate)."
                    v = v * r
            cells[c["ticker"]] = {"v": v, "note": note}
        nums = [x["v"] for x in cells.values() if x["v"] is not None]
        if not nums:
            continue
        med = None
        if mid in PEER_STATS and len(nums) >= 3:
            s = sorted(nums)
            med = s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2
        rows.append({"id": mid, "label": label, "fmt": "pct" if mode == "ratio" else BY_ID[mid].unit,
                     "cells": cells, "median": med, "ranked": mid not in NOT_RANKED})
    return {"period": lfl, "period_label": P(lfl).label, "period_text": P(lfl).describe(),
            "tickers": [c["ticker"] for c in companies], "names": {c["ticker"]: c["name"] for c in companies},
            "rows": rows, "observations": peer_observations(companies, rows, lfl)}


def peer_observations(companies, rows, lfl):
    """Plain calculated statements (highest / lowest / spread). Never causal, never AI."""
    names = {c["ticker"]: c["name"] for c in companies}
    by = {r["id"]: r for r in rows}
    out = []

    def pct(x):
        return f"{x * 100:.1f}%"

    for mid, what in (("aum_yoy", "total AUM growth"), ("alt_mgmt_yoy", "management fee growth"),
                      ("alt_fre_yoy", "fee-related earnings growth")):
        r = by.get(mid)
        if not r:
            continue
        vals = [(t, x["v"]) for t, x in r["cells"].items() if x["v"] is not None]
        if len(vals) < 2:
            continue
        vals.sort(key=lambda kv: kv[1], reverse=True)
        (hi_t, hi), (lo_t, lo) = vals[0], vals[-1]
        out.append(f"{names[hi_t]} had the highest {what} ({pct(hi)}) and {names[lo_t]} the lowest ({pct(lo)}), "
                   f"a spread of {(hi - lo) * 100:.1f} percentage points.")
    r = by.get("aum_total")
    if r:
        vals = sorted(((t, x["v"]) for t, x in r["cells"].items() if x["v"] is not None), key=lambda kv: -kv[1])
        if len(vals) >= 2:
            out.append(f"By total AUM in USD, {names[vals[0][0]]} is the largest of the selected companies (${vals[0][1]:,.0f} bn) "
                       f"and {names[vals[-1][0]]} the smallest (${vals[-1][1]:,.0f} bn).")
        missing = [names[t] for t, x in r["cells"].items() if x["v"] is None]
        if missing:
            out.append(f"Total AUM is not shown for {_join(missing)} because no exact figure is disclosed; "
                       "fee-bearing capital is not substituted.")
    g, f = by.get("alt_mgmt_yoy"), by.get("alt_fre_yoy")
    if g and f:
        lev = [names[t] for t in g["cells"] if g["cells"][t]["v"] is not None and f["cells"].get(t, {}).get("v") is not None
               and f["cells"][t]["v"] > g["cells"][t]["v"]]
        if lev:
            out.append(f"Fee-related earnings grew faster than management fees at {_join(lev)}.")
    if any(c["currency"] != "USD" for c in companies):
        out.append("Non-USD figures are converted at ECB reference rates (period-end for AUM, period-average for fees "
                   "and earnings); growth rates are in each company's reporting currency.")
    return out


def _join(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
