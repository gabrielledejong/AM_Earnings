"""Failure handling through the real API (in-process): the SOCKS proxy error, every company failing,
one company failing, and downloads after a server restart. Uses an isolated data folder.

Usage: .venv/bin/python tools/failure_test.py
"""
import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="am_fail_"))
os.environ.update({"DATA_DIR": str(TMP / "data"), "DOC_CACHE_DIR": str(TMP / "cache")})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import openpyxl  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.edgar as E  # noqa: E402
import app.eqt as Q  # noqa: E402
import app.http as H  # noqa: E402
import app.main as M  # noqa: E402
import app.sources as S  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" – {detail}" if detail else ""), flush=True)


client = TestClient(M.app)
real_get = httpx.get


def wait(job):
    for _ in range(600):
        r = client.get(f"/api/run/{job}/result")
        if r.status_code != 409:
            return r
        time.sleep(0.5)


def start(tickers):
    return client.post("/api/run", json={"tickers": tickers, "target": "latest", "mode": "live"}).json()["job_id"]


# 1. a SOCKS proxy without the socksio package (the error seen in another environment)
def socks_get(url, **kw):
    raise ImportError("Using SOCKS proxy, but the 'socksio' package is not installed. Make sure to install httpx using `pip install httpx[socks]`.")


H.httpx.get = socks_get
job = start(["BX", "KKR", "EQT"])
r = wait(job)
d = r.json().get("detail", "")
wb = client.get(f"/api/run/{job}/workbook")
check("All companies fail (proxy error): run stops with a plain explanation", r.status_code == 500 and "No company could be updated" in d
      and "proxy" in d.lower(), d[:220])
check("All companies fail: no empty workbook is generated", wb.status_code in (404, 409), f"HTTP {wb.status_code}: {wb.json().get('detail', '')[:100]}")
H.httpx.get = real_get

# 2. one company fails, the others are updated
def ares_down(url, **kw):
    if "1176948" in url:
        raise httpx.ConnectError("simulated outage")
    return real_get(url, **kw)


H.httpx.get = ares_down
job = start(["ARES", "BX"])
r = wait(job)
v = r.json()
H.httpx.get = real_get
wb = client.get(f"/api/run/{job}/workbook")
book = openpyxl.load_workbook(io.BytesIO(wb.content)) if wb.status_code == 200 else None
check("Partial failure: other companies still updated and reported", r.status_code == 200 and [c["ticker"] for c in v["companies"]] == ["BX"]
      and v["failed"] and v["failed"][0]["ticker"] == "ARES", (v.get("failed") or [{}])[0].get("error", "")[:160])
check("Partial failure: workbook built for the companies that succeeded", book is not None and "BX" in book.sheetnames and "ARES" not in book.sheetnames,
      ", ".join(book.sheetnames[:4]) if book else f"HTTP {wb.status_code}")

# 3. downloads survive a server restart (in-memory jobs cleared)
M.JOBS.clear()
wb2 = client.get(f"/api/run/{job}/workbook")
check("Workbook still downloadable after a server restart", wb2.status_code == 200 and wb2.content == wb.content, f"{len(wb2.content) // 1024} KB")
res2 = client.get(f"/api/run/{job}/result")
check("Results still available after a server restart", res2.status_code == 200 and res2.json()["companies"][0]["ticker"] == "BX")

# 4. a period that has not been published yet
job = client.post("/api/run", json={"tickers": ["BX"], "target": "FY-2026", "mode": "live"}).json()["job_id"]
r = wait(job)
d = r.json().get("detail", "")
check("Unpublished period: clear message, nothing invented", r.status_code == 500 and "has been published" in d, d[:200])

print()
print(f"{sum(1 for _, ok, _ in RESULTS if ok)} of {len(RESULTS)} failure-handling checks passed")
