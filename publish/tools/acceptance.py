"""Acceptance tests (section 18 of the brief), run against the real pipeline and data.

Usage: .venv/bin/python tools/acceptance.py
Network access is required for the live tests (SEC EDGAR, eqtgroup.com, ECB).
"""
import os, tempfile
import copy
import io
import json
import sys
import time
sys.path.insert(0, '.')

import openpyxl

from app import pipeline
from app.companies import ORDER
from app.metrics import DATA_METRICS, BY_ID
from app.periods import parse as P
from app.web import result_view
from app.workbook import build_workbook

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" – {detail}" if detail else ""), flush=True)


def ok_companies(r):
    return [c for c in r["companies"] if c["status"] == "ok"]


def workbook_ok(r, label):
    data = build_workbook(r)
    wb = openpyxl.load_workbook(io.BytesIO(data))
    sheets = wb.sheetnames
    want = ["Dashboard"] + [c["ticker"] for c in ok_companies(r)] + ["Update Summary", "Exception Report",
                                                                     "Source Register", "Metric Definitions"]
    check(f"{label}: workbook opens and has the expected sheets", all(s in sheets for s in want) and sheets[0] == "Dashboard",
          ", ".join(sheets))
    return data, wb


# 1. single company, live, latest period ---------------------------------------------------------
t = time.time()
r1 = pipeline.run(["BX"], target="latest", mode="live")
c = r1["companies"][0]
check("Single company (BX) live run completes", c["status"] == "ok", f"{time.time() - t:.1f}s, period {c.get('new_period')}")
check("Official documents retrieved live", any(not d.get("from_cache") for d in c["documents"]),
      "; ".join(f"{d['role']} ({'live' if not d.get('from_cache') else 'cache'})" for d in c["documents"]))
check("Latest available period identified", c["new_period"] == "9M-2026",
      f"{c['new_period']} – EDGAR checked for a newer release (Q4 2026 results are not due until late January 2027)")
workbook_ok(r1, "Single company")

# 2. duplicate update request: same latest period run again ---------------------------------------
r1b = pipeline.run(["BX"], target="latest", mode="live")
cb = r1b["companies"][0]
dup = [x for x in cb["checks"] if x["check"] == "Duplicate period detection"]
check("Duplicate update request does not create a duplicate column",
      len(cb["periods"]) == len(set(cb["periods"])) and cb["periods"].count("9M-2026") == 1 and dup and dup[0]["status"] == "pass",
      dup[0]["detail"] if dup else "")
hc = [x for x in cb["checks"] if x["check"] == "Historical consistency"]
check("Re-extraction matches the verified history", hc and hc[0]["status"] == "pass", hc[0]["detail"][:160] if hc else "")

# 3. multiple companies incl. semiannual, historical period --------------------------------------
r2 = pipeline.run(["KKR", "EQT"], target="FY-2024", mode="live")
cs = {c["ticker"]: c for c in r2["companies"]}
check("Multiple companies, historical period (FY 2024)", all(c["status"] == "ok" and c["new_period"] == "FY-2024" for c in cs.values()))
eq = cs["EQT"]
gaps = [pid for pid in eq["periods"] if P(pid).kind in ("Q1", "9M")]
na = all(eq["cells"][m.id].get(pid, {}).get("status") == "na" for m in DATA_METRICS for pid in gaps)
check("Semiannual reporter: Q1 and 9M columns blank (n/a), never interpolated", na and gaps, f"{len(gaps)} Q1/9M columns, all n/a")
check("Historical period model ends at the requested period", eq["periods"][-1] == "FY-2024" and cs["KKR"]["periods"][-1] == "FY-2024")
workbook_ok(r2, "Historical run")

# 4. adding a new period to an existing model (history store without the latest period) ---------
orig = pipeline.load_history


def trimmed(tk, include_updates=True):
    h = copy.deepcopy(orig(tk))
    h["extractions"].pop("9M-2026", None)
    return h


pipeline.load_history = trimmed
r3 = pipeline.run(["APO"], target="latest", mode="live")
pipeline.load_history = orig
c3 = r3["companies"][0]
hist = orig("APO")["extractions"]
check("New period detected and appended to an existing model", c3["status"] == "ok" and c3["new_period"] == "9M-2026"
      and c3["periods"][-1] == "9M-2026", f"periods {c3['periods'][0]} … {c3['periods'][-1]}")
same = 0
diff = []
for m in DATA_METRICS:
    for pid in c3["periods"][:-1]:
        cell = c3["cells"][m.id].get(pid, {})
        h = hist.get(pid, {}).get("obs", {}).get(m.id)
        if cell.get("status") == "reported" and h:
            if abs(cell["value"] - h["value"]) < 1e-9:
                same += 1
            else:
                diff.append((m.id, pid))
check("Historical financial information preserved unchanged", not diff, f"{same} historical reported values identical; {len(diff)} changed")
dupc = [x for x in c3["checks"] if x["check"] == "Duplicate period detection"][0]
check("New-period message states it was appended", "appended" in dupc["detail"], dupc["detail"])

# 5. cumulative H1 / 9M logic --------------------------------------------------------------------
r4 = pipeline.run(ORDER, target="latest", mode="example")
bad, n_calc, n_cross = [], 0, 0
for c in ok_companies(r4):
    for m in DATA_METRICS:
        for pid, cell in c["cells"][m.id].items():
            if cell["status"] == "calculated":
                n_calc += 1
                a, b = cell["inputs"]
                if abs(a["value"] + b["value"] - cell["value"]) > 1e-6 or m.kind != "flow":
                    bad.append((c["ticker"], m.id, pid))
                if not (P(a["period"].replace(" ", "-")) == P(pid).prev_cumulative()):
                    bad.append((c["ticker"], m.id, pid, "wrong prior"))
            if cell["status"] in ("reported", "calculated") and m.kind != "flow" and cell.get("method", "").startswith("Calculated"):
                bad.append((c["ticker"], m.id, pid, "summed point/per-share"))
for x in r4["checks"]:
    if x["check"] == "Cumulative versus standalone":
        n_cross += 1
check("H1 / 9M cumulative = prior cumulative + standalone quarter, flows only", not bad,
      f"{n_calc} calculated cumulative cells verified; {n_cross} cumulative-vs-standalone cross-checks in latest periods; issues: {bad[:3]}")

# 6. all companies, missing disclosures, exceptions, workbook, notes, formulas, dashboard links ---
check("All companies selected (completed example)", len(ok_companies(r4)) == len(ORDER))
miss = [e for e in r4["exceptions"] if e["category"] in ("Not disclosed", "Unable to verify", "Inconsistent metric definition")]
check("Missing disclosures are left blank with a reason and listed as exceptions",
      miss and all(e["explanation"] for e in miss), f"{len(miss)} blank-cell exceptions, e.g. {miss[0]['company']} {miss[0]['metric']}: {miss[0]['explanation'][:80]}")
v = result_view(r4)
check("Company-specific exceptions displayed per company", len({e["company"] for e in v["exceptions"]}) >= 4)
data, wb = workbook_ok(r4, "All companies")
notes = sum(1 for ws in wb for row in ws.iter_rows() for cell in row if cell.comment)
check("Excel cell notes generated", notes > 1000, f"{notes} notes")
dash = wb["Dashboard"]
links = [cell.value for row in dash.iter_rows() for cell in row if isinstance(cell.value, str) and cell.value.startswith("=") and "!" in cell.value]
tks = {c["ticker"] for c in ok_companies(r4)}
check("Dashboard linked to company worksheets by formula", links and all(any(f"'{t}'!" in l or f"{t}!" in l for t in tks) or "Calculations" in l or "FX" in l for l in links),
      f"{len(links)} cross-sheet link formulas, e.g. {links[0]}")
open(os.path.join(tempfile.gettempdir(), "acceptance.xlsx"), "wb").write(data)

# 7. retrieval failure ---------------------------------------------------------------------------
from app import http as H
real = H.fetch


def failing(url, **kw):
    if "1176948" in url or "ares" in url.lower():
        raise H.RetrievalError(f"Simulated network failure retrieving {url}")
    return real(url, **kw)


import app.edgar as E
import app.sources as S
import app.xbrl as X
for mod in (H, E, S, X):
    if hasattr(mod, "fetch"):
        mod.fetch = failing
S._doc_cache.clear()
r5 = pipeline.run(["ARES", "BX"], target="latest", mode="live")
for mod in (H, E, S, X):
    if hasattr(mod, "fetch"):
        mod.fetch = real
st = {c["ticker"]: c["status"] for c in r5["companies"]}
ex = [e for e in r5["exceptions"] if e["company"] == "ARES"]
check("Document retrieval failure isolated to the failing company and reported",
      st == {"ARES": "failed", "BX": "ok"} and ex and ex[0]["category"] == "Missing source document",
      f"statuses {st}; exception: {ex[0]['explanation'][:100] if ex else ''}")
build_workbook(r5)
check("Workbook still produced when one company fails", True)

# ============================================================== round 2: AI, charts, new metrics
import os
import openpyxl
from app import ai as AI
r6 = pipeline.run(ORDER, target="latest", mode="example")
a6 = r6["ai"]
tot = sum(x["stats"]["claims"] for x in a6["companies"].values() if x.get("available"))
ver = sum(x["stats"]["verified"] for x in a6["companies"].values() if x.get("available"))
check("AI earnings analysis: every cached claim passes citation validation (all 6 companies)",
      len([x for x in a6["companies"].values() if x.get("available")]) == 6 and tot == ver and tot > 0, f"{ver} of {tot} claims")
check("AI peer analysis validated", a6["peer"] and a6["peer"].get("available") and a6["peer"]["stats"]["withheld"] == 0,
      str(a6["peer"].get("stats")))
inv = [e for e in r6["exceptions"] if e.get("ai")]
check("AI exception investigations attached but exceptions stay open (no auto-close)",
      len(inv) >= 10 and all(e["status"].startswith("Open") for e in inv if e["category"] == "Manual review required"),
      f"{len(inv)} investigations")
bx = next(c for c in r6["companies"] if c["ticker"] == "BX")
bad_claims = [
    {"text": "Fee-related earnings rose 18.0% to $4,903.5 million.", "basis": "model",
     "citations": [{"type": "model", "company": "BX", "metric": "alt_fre", "period": "9M-2026", "calc": "yoy"}]},
    {"text": "Management said real estate fees recovered strongly.", "basis": "management",
     "citations": [{"type": "source", "company": "BX", "url": bx["documents"][-1]["url"], "quote": "real estate fees recovered strongly in the quarter"}]},
    {"text": "AUM rose to $1,368.3 billion.", "basis": "model", "citations": []},
]
check("Validator rejects a wrong number, an invented quote and an uncited claim",
      all(not AI.validate_claim(b, r6, "BX")[0] for b in bad_claims))
bam = next(c for c in r6["companies"] if c["ticker"] == "BAM")
aiv = [p for p, cell in bam["cells"]["cap_dry_powder"].items() if cell.get("status") == "ai_validated"]
check("AI-assisted extraction: proposals used only after independent validation", len(aiv) == 5, ", ".join(aiv))
url = "https://www.sec.gov/Archives/edgar/data/1937926/000117184326007210/exh_991.htm"
prop = {"metric": "aum_total", "original_name": "assets under management", "value": 1000, "units": "billions",
        "evidence": "over $1 trillion of assets under management"}
ok, why, _ = AI.validate_extraction(prop, "BAM", P("9M-2026"), url)
check("AI-assisted extraction rejects approximate or unverifiable figures (BAM 'over $1 trillion')", not ok, "; ".join(why)[:200])
check("BAM total AUM stays blank (fee-bearing capital not substituted)",
      bam["cells"]["aum_total"]["9M-2026"]["status"] == "missing")
# AI failure: live path enabled but the API is unreachable (local address, no external request, no charges)
os.environ.update({"AI_LIVE_ENABLED": "1", "ANTHROPIC_API_KEY": "test-invalid-key", "ANTHROPIC_BASE_URL": "http://127.0.0.1:9"})
r7 = pipeline.run(["BX"], target="H1-2026", mode="example")
pipeline.run_ai(r7, allow_live=True)          # force the live path; the API is unreachable
for k in ("AI_LIVE_ENABLED", "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"):
    os.environ.pop(k, None)
a7 = r7["ai"]["companies"]["BX"]
wb7 = build_workbook(r7)
check("AI API failure: model, values and workbook unaffected; AI marked not available",
      r7["companies"][0]["status"] == "ok" and not a7["available"] and "Connection" in (a7.get("reason") or "") and len(wb7) > 50000,
      a7.get("reason", "")[:120])
# workbook: charts use #N/A helpers; no missing value shown as zero; FRE % of mgmt fees removed
xb = build_workbook(r6)
open(os.path.join(tempfile.gettempdir(), "acc_v2.xlsx"), "wb").write(xb)
wbx = openpyxl.load_workbook(os.path.join(tempfile.gettempdir(), "acc_v2.xlsx"))
d = wbx["Dashboard"]
helper = [cell.value for row in d.iter_rows() for cell in row if isinstance(cell.value, str) and "NA()" in cell.value]
check("Dashboard charts read #N/A helper ranges (missing never plotted as zero)", len(helper) >= 30 and len(d._charts) == 6,
      f"{len(helper)} helper formulas, {len(d._charts)} charts")
usd_aum = [cell.value for row in d.iter_rows(min_row=11, max_row=11) for cell in row if isinstance(cell.value, str) and "FX Rates" in cell.value]
check("Total AUM chart uses the USD row (EQT converted with a dynamic FX link)", bool(usd_aum), usd_aum[0][:80] if usd_aum else "")
check("'FRE as % of management fees' removed; company-reported FRE margin used instead",
      "alt_fre_pct" not in BY_ID and BY_ID["alt_fre_margin"].kind == "ratio")
apo = next(c for c in r6["companies"] if c["ticker"] == "APO")
check("APO FRE margin is the company-reported figure (58.2% for 9M 2026)", abs(apo["cells"]["alt_fre_margin"]["9M-2026"]["value"] - 0.582) < 1e-9)
check("New sheets present: Earnings Analysis, Peer Analysis", {"Earnings Analysis", "Peer Analysis"} <= set(wbx.sheetnames))

print()
n = sum(1 for _, ok, _ in RESULTS if ok)
print(f"{n} of {len(RESULTS)} acceptance checks passed")
json.dump([{"name": a, "pass": b, "detail": c} for a, b, c in RESULTS],
          open(os.path.join(tempfile.gettempdir(), "acceptance.json"), "w"), indent=1)
