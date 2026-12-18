"""End-to-end tests against the running server (default http://127.0.0.1:8765): real live runs, progress events,
results, workbook downloads, concurrency and error responses.

Usage: .venv/bin/python tools/e2e_api.py [base_url]
"""
import io
import json
import sys
import threading
import time

import httpx
import openpyxl

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" – {detail}" if detail else ""), flush=True)


def run(tickers, target="latest"):
    t = time.time()
    r = httpx.post(f"{BASE}/api/run", json={"tickers": tickers, "target": target, "mode": "live"}, timeout=30)
    r.raise_for_status()
    job = r.json()["job_id"]
    events = []
    with httpx.stream("GET", f"{BASE}/api/run/{job}/events", timeout=600) as s:
        for line in s.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
            if line.startswith("event: end"):
                break
    res = httpx.get(f"{BASE}/api/run/{job}/result", timeout=60)
    view = res.json() if res.status_code == 200 else {"error": res.json().get("detail")}
    wb = httpx.get(f"{BASE}/api/run/{job}/workbook", timeout=60)
    return {"job": job, "events": events, "view": view, "wb": wb, "secs": time.time() - t}


def verify(name, out, tickers, period=None):
    v = out["view"]
    if "error" in v:
        check(f"{name}: completed", False, v["error"])
        return
    ok = [c["ticker"] for c in v["companies"]]
    check(f"{name}: all selected companies updated", sorted(ok) == sorted(tickers) and not v["failed"],
          f"{out['secs']:.0f}s; periods {v['summary']['periods_text']}")
    if period:
        check(f"{name}: requested period used", all(c["new_period"] == period for c in v["companies"]))
    stages = {e["stage"] for e in out["events"]}
    check(f"{name}: real progress events streamed", {"Locating financial disclosures", "Retrieving source documents",
                                                     "Validating extracted figures"} <= stages, f"{len(out['events'])} events")
    wb = out["wb"]
    good = wb.status_code == 200 and wb.headers.get("content-type", "").startswith("application/vnd.openxml")
    if good:
        book = openpyxl.load_workbook(io.BytesIO(wb.content))
        sheets = book.sheetnames
        good = sheets[0] == "Dashboard" and all(t in sheets for t in tickers) and not any(
            s in sheets for s in {"BX", "KKR", "APO", "ARES", "BAM", "EQT"} - set(tickers))
        check(f"{name}: workbook downloads and contains exactly the selected companies", good,
              f"{len(wb.content) // 1024} KB, {wb.headers.get('content-disposition')}, sheets: {', '.join(sheets[:9])}")
    else:
        check(f"{name}: workbook downloads", False, f"HTTP {wb.status_code} {wb.text[:120]}")
    if len(tickers) > 1:
        check(f"{name}: calculated peer comparison present", v.get("peer") and v["peer"].get("period") and len(v["peer"]["rows"]) >= 6,
              (v.get("peer") or {}).get("period_label", ""))
    else:
        check(f"{name}: no peer comparison for a single company", v.get("peer") is None)


# 1. example endpoints (no external retrieval: served from files)
t = time.time()
e = httpx.get(f"{BASE}/api/example", timeout=30)
ex_t = time.time() - t
w = httpx.get(f"{BASE}/api/example/workbook", timeout=30)
check("Completed example loads quickly", e.status_code == 200 and ex_t < 2, f"{ex_t * 1000:.0f} ms, {len(e.content) // 1024} KB")
check("Completed example workbook downloads", w.status_code == 200 and len(w.content) > 100000, f"{len(w.content) // 1024} KB")

# 2. error responses are JSON messages the page can show (never a bare 'Run not found')
bad = httpx.get(f"{BASE}/api/run/{'0' * 32}/workbook", timeout=10)
check("Expired or unknown run returns a helpful message", bad.status_code == 404 and "24 hours" in bad.json()["detail"], bad.json()["detail"])
bad2 = httpx.post(f"{BASE}/api/run", json={"tickers": [], "mode": "live"}, timeout=10)
check("Empty selection rejected with a message", bad2.status_code == 400, bad2.json().get("detail"))

# 3. combinations
out = run(["BX"])
verify("Single company (BX, latest)", out, ["BX"])
single_job = out["job"]
out = run(["BX", "APO", "BAM"])
verify("BX + APO + BAM (latest)", out, ["BX", "APO", "BAM"])
out = run(["KKR", "APO", "EQT"])
verify("KKR + APO + EQT (mixed reporting frequency)", out, ["KKR", "APO", "EQT"])
out = run(["KKR", "EQT"], target="FY-2024")
verify("Historical period FY 2024 (KKR + EQT)", out, ["KKR", "EQT"], period="FY-2024")
out = run(["EQT"], target="H1-2026")
verify("Semiannual reporter (EQT H1 2026)", out, ["EQT"], period="H1-2026")

# 4. two users at the same time (all six companies + a single company)
res = {}
ths = [threading.Thread(target=lambda k, a: res.__setitem__(k, run(a)), args=("all", ["BX", "KKR", "APO", "ARES", "BAM", "EQT"])),
       threading.Thread(target=lambda k, a: res.__setitem__(k, run(a)), args=("one", ["ARES"]))]
t = time.time()
[x.start() for x in ths]
[x.join() for x in ths]
check("Two users at once: both runs complete independently", "error" not in res["all"]["view"] and "error" not in res["one"]["view"],
      f"{time.time() - t:.0f}s wall clock")
verify("Concurrent user A: all six companies", res["all"], ["BX", "KKR", "APO", "ARES", "BAM", "EQT"])
verify("Concurrent user B: Ares", res["one"], ["ARES"])

# 5. repeated update of the same period: no duplicate column
out = run(["BX"])
c = out["view"]["companies"][0]
check("Repeated update for the same period: no duplicate column", c["periods"].count(c["new_period"]) == 1,
      next((k["detail"] for k in c["checks"] if k["check"] == "Duplicate period detection"), ""))

# 6. earlier run's workbook still downloadable later in the session
again = httpx.get(f"{BASE}/api/run/{single_job}/workbook", timeout=30)
check("Earlier workbook still downloadable later in the session", again.status_code == 200, f"{len(again.content) // 1024} KB")

print()
print(f"{sum(1 for _, ok, _ in RESULTS if ok)} of {len(RESULTS)} end-to-end checks passed")
