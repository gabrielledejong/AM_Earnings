"""Model store: the existing financial models that each live update builds on.

Two layers, merged period by period:
  * data/history/{TK}.json  - the seeded four-year models (verified, shipped with the app, read-only)
  * {DATA_DIR}/store/{TK}.json - periods added or refreshed by live updates in this app

A live update writes the periods it extracted into the second layer, so the
next quarter's update starts from a model that already contains them. The
location is configurable (DATA_DIR) so a host's persistent disk can be used.
"""
import json
import os
import tempfile
import threading
from pathlib import Path

from .periods import parse as P

ROOT = Path(__file__).resolve().parent.parent
SEED = Path(os.environ.get("HISTORY_DIR", ROOT / "data" / "history"))
DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data"))
STORE = DATA_DIR / "store"
_lock = threading.Lock()


def _read(p):
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except (OSError, ValueError):
        return None


def seed(tk):
    return _read(SEED / f"{tk}.json")


def updates(tk):
    return _read(STORE / f"{tk}.json") or {"extractions": {}}


def load(tk):
    """Merged model: seeded history plus every period saved by live updates (live wins)."""
    s = seed(tk)
    u = updates(tk)
    if not s and not u["extractions"]:
        return None
    out = dict(s or {"extractions": {}})
    ex = {pid: {**e, "origin": "history"} for pid, e in (s or {}).get("extractions", {}).items()}
    for pid, e in u["extractions"].items():
        ex[pid] = {**e, "origin": "update"}
    out["extractions"] = ex
    return out


def save_periods(tk, extractions):
    """Persist live-extracted periods (dict pid -> extraction). Atomic write, safe across threads."""
    if not extractions:
        return
    with _lock:
        STORE.mkdir(parents=True, exist_ok=True)
        cur = updates(tk)
        for pid, e in extractions.items():
            e = {k: v for k, v in e.items() if k not in ("origin",)}
            cur["extractions"][pid] = e
        cur["extractions"] = dict(sorted(cur["extractions"].items(), key=lambda kv: P(kv[0])))
        fd, tmp = tempfile.mkstemp(dir=STORE, suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(cur, f, default=str)
        os.replace(tmp, STORE / f"{tk}.json")
