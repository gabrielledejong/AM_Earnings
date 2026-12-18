"""FastAPI server: public, no login. Serves the single-page app and the API.

Endpoints
  GET  /api/companies               company cards, excluded companies, metric list
  POST /api/run                     start a run {tickers, target, mode} -> {job_id}
  GET  /api/run/{job_id}/events     server-sent events with real processing stages
  GET  /api/run/{job_id}/result     display-ready result
  GET  /api/run/{job_id}/workbook   Excel workbook (.xlsx)
  GET  /api/example                 precomputed completed example (all companies)
  GET  /api/example/workbook        workbook for the completed example
"""
import json
import os
import queue
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .companies import COMPANIES, EXCLUDED, ORDER
from .metrics import EXCLUDED_METRICS, METRICS, SECTIONS
from .periods import parse as P
from .pipeline import company_card, preview_sources, run
from . import store
from .web import result_view
from .workbook import build_workbook

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
EXAMPLE = ROOT / "data" / "example"

app = FastAPI(title="Asset Management Earnings Intelligence", docs_url=None, redoc_url=None)
app.add_middleware(GZipMiddleware, minimum_size=2000)

JOBS = {}
JOB_TTL = 24 * 3600          # results and workbooks stay downloadable for a day
RUNS = store.DATA_DIR / "runs"
RUNS.mkdir(parents=True, exist_ok=True)
# live updates processed at once (others wait their turn); set MAX_LIVE_RUNS=1 on 512 MB hosts
MAX_LIVE = threading.Semaphore(int(os.environ.get("MAX_LIVE_RUNS", "2")))
LOCK = threading.Lock()


class RunRequest(BaseModel):
    tickers: list
    target: str = "latest"
    mode: str = "live"


def _gc():
    now = time.time()
    with LOCK:
        for k in [k for k, j in JOBS.items() if now - j["t"] > JOB_TTL]:
            JOBS.pop(k, None)
    for f in RUNS.glob("*"):
        try:
            if now - f.stat().st_mtime > JOB_TTL:
                f.unlink()
        except OSError:
            pass


def _persist(job_id, job):
    """Keep the finished run on disk so downloads survive a server restart or a long review session."""
    try:
        (RUNS / f"{job_id}.json").write_text(json.dumps({"view": job["view"], "name": job["name"]}, default=str))
        if job["xlsx"]:
            (RUNS / f"{job_id}.xlsx").write_bytes(job["xlsx"])
    except OSError:
        pass


@app.get("/api/companies")
def companies():
    cards = [company_card(tk) for tk in ORDER]
    return {"companies": cards,
            "excluded": [{"name": k, "reason": v} for k, v in EXCLUDED.items()],
            "metrics": [{"id": m.id, "name": m.name, "section": m.section, "kind": m.kind, "unit": m.unit,
                         "definition": m.definition} for m in METRICS],
            "sections": SECTIONS,
            "excluded_metrics": [{"name": k, "reason": v} for k, v in EXCLUDED_METRICS.items()],
            "example_available": (EXAMPLE / "result.json").exists(),
            "example_built": json.loads((EXAMPLE / "meta.json").read_text()) if (EXAMPLE / "meta.json").exists() else None}


@app.post("/api/run")
def start_run(req: RunRequest):
    _gc()
    tickers = [t for t in req.tickers if t in COMPANIES]
    if not tickers:
        raise HTTPException(400, "Select at least one company.")
    if req.mode not in ("live", "example"):
        raise HTTPException(400, "Unknown mode.")
    if req.target != "latest":
        try:
            P(req.target)
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "Unknown period.")
    job_id = uuid.uuid4().hex
    q = queue.Queue()
    job = {"t": time.time(), "q": q, "events": [], "result": None, "view": None, "xlsx": None, "error": None,
           "done": False, "name": None}
    with LOCK:
        JOBS[job_id] = job

    def emit(ev):
        ev = {**ev, "ts": time.time()}
        job["events"].append(ev)
        q.put(ev)

    def work():
        sem = MAX_LIVE if req.mode == "live" else None
        try:
            if sem:
                if not sem.acquire(timeout=1):
                    emit({"company": "ALL", "stage": "Waiting for a free processing slot", "status": "running",
                          "detail": "Another live analysis is running; this run will start automatically."})
                    sem.acquire()
            res = run(tickers, target=req.target, mode=req.mode, emit=emit)
            job["result"] = res
            if res.get("all_failed"):
                reasons = "; ".join(f"{c['name']}: {c.get('error', '')}" for c in res["companies"])
                job["error"] = ("No company could be updated, so no workbook was created. " + reasons)
                emit({"company": "ALL", "stage": "Update stopped", "status": "error", "detail": job["error"]})
                return
            job["view"] = result_view(res)
            emit({"company": "ALL", "stage": "Preparing Excel workbook", "status": "running"})
            job["xlsx"] = build_workbook(res)
            tag = "_".join(c["ticker"] for c in res["companies"] if c.get("status") == "ok")
            job["name"] = f"AM_Earnings_Model_{tag}_{res['generated_at'][:10]}.xlsx"
            _persist(job_id, job)
            emit({"company": "ALL", "stage": "Preparing Excel workbook", "status": "done",
                  "detail": f"{len(job['xlsx']) // 1024} KB"})
        except Exception as e:  # noqa: BLE001
            job["error"] = f"{type(e).__name__}: {e}"
            emit({"company": "ALL", "stage": "Run failed", "status": "error", "detail": job["error"]})
        finally:
            if sem:
                sem.release()
            job["done"] = True
            q.put(None)

    threading.Thread(target=work, daemon=True).start()
    return {"job_id": job_id}


PREVIEW_LIMIT = threading.Semaphore(3)


@app.post("/api/preview")
def preview(req: RunRequest):
    """Review step: identify the source documents for the selected companies and period (no extraction)."""
    tickers = [t for t in req.tickers if t in COMPANIES]
    if not tickers:
        raise HTTPException(400, "Select at least one company.")
    if req.target != "latest":
        try:
            P(req.target)
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "Unknown period.")
    if not PREVIEW_LIMIT.acquire(timeout=20):
        raise HTTPException(429, "The server is busy. Please try again in a moment.")
    try:
        return {"companies": preview_sources(tickers, req.target)}
    finally:
        PREVIEW_LIMIT.release()


def _job(job_id):
    j = JOBS.get(job_id)
    if j:
        return j
    f = RUNS / f"{job_id}.json"
    if len(job_id) == 32 and job_id.isalnum() and f.exists():
        d = json.loads(f.read_text())
        x = RUNS / f"{job_id}.xlsx"
        return {"done": True, "error": None, "events": [], "view": d["view"], "name": d["name"],
                "xlsx": x.read_bytes() if x.exists() else None, "result": None}
    raise HTTPException(404, "This update is no longer available (results are kept for 24 hours). Please run the update again.")


@app.get("/api/run/{job_id}/events")
def events(job_id: str):
    j = _job(job_id)

    def gen():
        sent = 0
        while True:
            while sent < len(j["events"]):
                yield f"data: {json.dumps(j['events'][sent])}\n\n"
                sent += 1
            if j["done"] and sent >= len(j["events"]):
                yield f"event: end\ndata: {json.dumps({'ok': j['error'] is None})}\n\n"
                return
            try:
                j["q"].get(timeout=15)
            except queue.Empty:
                yield ": keep-alive\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/run/{job_id}/result")
def result(job_id: str):
    j = _job(job_id)
    if not j["done"]:
        raise HTTPException(409, "Run still in progress.")
    if j["error"]:
        raise HTTPException(500, j["error"])
    return JSONResponse(j["view"])


def _xlsx_response(data, name):
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/run/{job_id}/workbook")
def workbook(job_id: str):
    j = _job(job_id)
    if j.get("error"):
        raise HTTPException(409, "No workbook was created because this update did not complete. " + j["error"][:300])
    if not j["xlsx"]:
        raise HTTPException(409, "The workbook is still being prepared. Please try again in a few seconds.")
    return _xlsx_response(j["xlsx"], j["name"])


@app.get("/api/example")
def example():
    f = EXAMPLE / "view.json"
    if not f.exists():
        raise HTTPException(404, "Completed example not built.")
    return FileResponse(f, media_type="application/json")


@app.get("/api/example/workbook")
def example_workbook():
    f = EXAMPLE / "workbook.xlsx"
    if not f.exists():
        raise HTTPException(404, "Completed example not built.")
    return FileResponse(f, filename="AM_Earnings_Model_Completed_Example.xlsx",
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.get("/healthz")
def health():
    return {"ok": True}


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
