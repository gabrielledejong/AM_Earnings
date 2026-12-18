"""Genuine new-period test in an isolated environment.

1. Copies the seeded models to a temporary folder and deletes each company's latest period.
2. Starts with an EMPTY document cache, so every filing must be downloaded from its original public source.
3. Runs a real live update ("latest available") for all six companies and checks that the tool discovers the
   missing period, downloads the documents over the internet, extracts the figures, appends the column,
   preserves history, writes source notes, updates dashboard and peer comparison, builds the workbook and saves
   the period for the next update. New figures are compared with the original verified data.
4. Simulates an earnings release published before the 10-Q (the 10-Q is hidden from the filing list), then
   re-runs the same period with the 10-Q visible.

Usage: .venv/bin/python tools/newperiod_test.py
"""
import io
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="am_newperiod_"))
ORIG = ROOT / "data" / "history"
HIST = TMP / "history"
HIST.mkdir()
REMOVED = {}
for f in ORIG.glob("*.json"):
    h = json.loads(f.read_text())
    tk = f.stem
    keys = sorted(h["extractions"], key=lambda k: (int(k.split("-")[1]), ["Q1", "H1", "9M", "FY"].index(k.split("-")[0])))
    cut = "FY-2025" if tk == "EQT" else keys[-2]          # remove everything after this period
    idx = keys.index(cut)
    REMOVED[tk] = keys[idx + 1:]
    for k in REMOVED[tk]:
        del h["extractions"][k]
    (HIST / f.name).write_text(json.dumps(h))
os.environ.update({"HISTORY_DIR": str(HIST), "DATA_DIR": str(TMP / "data"), "DOC_CACHE_DIR": str(TMP / "cache")})
sys.path.insert(0, str(ROOT))

import openpyxl  # noqa: E402
from app import edgar, http, pipeline, store  # noqa: E402
from app.companies import ORDER  # noqa: E402
from app.metrics import BY_ID, DATA_METRICS  # noqa: E402
from app.model import tol_for  # noqa: E402
from app.web import result_view  # noqa: E402
from app.workbook import build_workbook  # noqa: E402

assert len(list((TMP / "cache").glob("*"))) == 0, "cache must start empty"
NET = {"live": 0, "cached": 0, "hosts": set()}
_real = http.fetch


def counting_fetch(url, **kw):
    out = _real(url, **kw)
    if out[1].get("from_cache"):
        NET["cached"] += 1
    else:
        NET["live"] += 1
        NET["hosts"].add(url.split("/")[2])
    return out


http.fetch = counting_fetch
for mod in ("edgar", "sources", "xbrl", "eqt", "fx"):
    m = sys.modules.get(f"app.{mod}") or __import__(f"app.{mod}", fromlist=["x"])
    if hasattr(m, "fetch"):
        m.fetch = counting_fetch


# fetch_json wrappers must keep returning (data, meta)
def fetch_json(url, **kw):
    text, meta = counting_fetch(url, **kw)
    return json.loads(text), meta


for mod in ("edgar", "xbrl", "eqt"):
    m = sys.modules[f"app.{mod}"]
    if hasattr(m, "fetch_json"):
        m.fetch_json = fetch_json
http.fetch_json = fetch_json

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" – {detail}" if detail else ""))


print(f"Isolated environment: removed {', '.join(f'{k}: {v}' for k, v in REMOVED.items())}")
orig = {tk: json.loads((ORIG / f"{tk}.json").read_text())["extractions"] for tk in ORDER}
# verified model cells (after cumulative derivation) from the completed example built on the full history
VERIFIED = {c["ticker"]: c["cells"] for c in json.loads((ROOT / "data" / "example" / "result.json").read_text())["companies"]}

# ------------------------------------------------------------------ 1. live update, all six companies
t = time.time()
r = pipeline.run(ORDER, target="latest", mode="live")
secs = time.time() - t
print(f"live run: {secs:.0f}s, {NET['live']} live downloads from {sorted(NET['hosts'])}, {NET['cached']} cache hits")
for c in r["companies"]:
    tk = c["ticker"]
    want = [k for k in REMOVED[tk] if not (tk == "EQT" and k.startswith(("Q1", "9M")))][-1]
    if c["status"] != "ok":
        check(f"{tk}: update completed", False, c.get("error"))
        continue
    check(f"{tk}: discovered the missing period on its own", c["new_period"] == want, f"found {c['new_period']}, expected {want}")
    docs = c["documents"]
    check(f"{tk}: documents downloaded from the original source (not a saved copy)",
          docs and all(not d.get("from_cache") for d in docs), "; ".join(f"{d['role']}: {d['url'][:70]}" for d in docs))
    T = c["new_period"]
    n = c["cells"]
    same, diff = 0, []
    for m in DATA_METRICS:
        a = VERIFIED[tk][m.id].get(T)
        a = a if a and a.get("status") in ("reported", "calculated", "ai_validated") else None
        b = n[m.id].get(T, {})
        if a:
            if b.get("status") in ("reported", "calculated", "ai_validated") and abs(b["value"] - a["value"]) <= tol_for(m, a["value"]):
                same += 1
            else:
                diff.append(f"{m.id}: new {b.get('value')} vs verified {a['value']}")
    check(f"{tk}: new figures match the original verified data", not diff, f"{same} identical" + (f"; {diff[:3]}" if diff else ""))
    hist_bad = []
    for pid in c["periods"]:
        if pid == T or pid in REMOVED[tk]:
            continue
        for m in DATA_METRICS:
            cell = n[m.id].get(pid, {})
            ov = orig[tk][pid]["obs"].get(m.id)
            if ov and cell.get("status") == "reported" and abs(cell["value"] - ov["value"]) > 1e-9:
                hist_bad.append(f"{pid} {m.id}")
    check(f"{tk}: historical figures preserved", not hist_bad, f"{len(c['periods']) - 1} earlier columns; changed: {hist_bad[:3]}")
    check(f"{tk}: new column appended once (no duplicates)", c["periods"].count(T) == 1 and c["periods"][-1] == T,
          f"columns {c['periods'][0]} … {c['periods'][-1]}")
    saved = store.updates(tk)["extractions"]
    check(f"{tk}: period saved for the next update", T in saved, ", ".join(saved))

v = result_view(r)
check("Dashboard covers every company", set(v["dashboard"]["tickers"]) == set(ORDER))
check("Peer comparison built from the new data", v["peer"] and v["peer"]["period"] and len(v["peer"]["rows"]) >= 8,
      f"{v['peer']['period_label']}, {len(v['peer']['rows'])} rows")
xb = build_workbook(r)
wb = openpyxl.load_workbook(io.BytesIO(xb))
bx = wb["BX"]
hdr_row = next(row for row in bx.iter_rows(min_row=1, max_row=12) if any(str(c.value or "").startswith("9M 2026") for c in row))
col = next(c.column for c in hdr_row if str(c.value or "").startswith("9M 2026"))
notes = [bx.cell(row=i, column=col).comment for i in range(1, bx.max_row + 1)]
notes = [n.text for n in notes if n]
src = [t for t in notes if t.startswith("Directly reported")]
check("Workbook opens; new column has source notes with document, quoted metric name, period and link",
      len(src) >= 15 and all("http" in t and 'Metric: "' in t and "Period:" in t for t in src),
      f"{len(wb.sheetnames)} sheets; {len(notes)} notes in BX 9M 2026; e.g. {notes[0][:160]!r}")

# ------------------------------------------------------------------ 2. next update starts from the saved period
NET.update(live=0, cached=0)
r2 = pipeline.run(["BX"], target="latest", mode="live")
c2 = r2["companies"][0]
check("Re-running retains the saved period (refreshed in place, no duplicate column)",
      c2["status"] == "ok" and c2["periods"].count("9M-2026") == 1 and c2["origin"].get("H1-2026") == "history"
      and any(k["check"] == "Duplicate period detection" and "already exists" in k["detail"] for k in c2["checks"]),
      next((k["detail"] for k in c2["checks"] if k["check"] == "Duplicate period detection"), ""))
card = pipeline.company_card("BX")
check("Saved period shows as the model's latest period", card["latest_period"] == "9M-2026" and "9M-2026" in card["updated_periods"])

# ------------------------------------------------------------------ 3. release before the 10-Q, then the 10-Q
shutil.rmtree(TMP / "data" / "store")
real_find = edgar.find_periodic_report
edgar.find_periodic_report = lambda filings, pe: None if pe.isoformat() == "2026-09-30" else real_find(filings, pe)
import app.engine as E  # noqa: E402
E.edgar.find_periodic_report = edgar.find_periodic_report
# as of the release date the SEC's XBRL data does not yet contain the 10-Q, so hide facts filed after the release
import app.xbrl as X  # noqa: E402
real_facts = X.facts_for


def facts_as_of_release(cik, live=False):
    data, meta = real_facts(cik, live=live)
    data = json.loads(json.dumps(data))
    for tax in data["facts"].values():
        for node in tax.values():
            for u, rows in node["units"].items():
                node["units"][u] = [x for x in rows if x.get("filed", "") <= "2026-10-22"]
    return data, meta


X.facts_for = facts_as_of_release
r3 = pipeline.run(["BX"], target="9M-2026", mode="live")
X.facts_for = real_facts
c3 = r3["companies"][0]
aw = c3.get("awaiting", [])
rel_vals = sum(1 for m in DATA_METRICS if c3["cells"][m.id]["9M-2026"].get("status") in ("reported", "calculated"))
check("Release before the 10-Q: release figures populated now, statement items marked 'awaiting filing'",
      c3["status"] == "ok" and aw and rel_vals >= 5, f"{rel_vals} populated, {len(aw)} awaiting: {', '.join(aw[:6])}")
edgar.find_periodic_report = real_find
E.edgar.find_periodic_report = real_find
r4 = pipeline.run(["BX"], target="9M-2026", mode="live")
c4 = r4["companies"][0]
filled = sum(1 for m in aw if c4["cells"][m]["9M-2026"].get("status") in ("reported", "calculated"))
check("After the 10-Q is filed, re-running the same period fills the awaiting items",
      c4["status"] == "ok" and not c4.get("awaiting") and filled == len(aw), f"{filled} of {len(aw)} filled")

print()
print(f"{sum(1 for _, ok, _ in RESULTS if ok)} of {len(RESULTS)} new-period checks passed")
json.dump([{"name": a, "pass": b, "detail": c} for a, b, c in RESULTS], open(TMP / "results.json", "w"), indent=1)
print("results:", TMP / "results.json")
