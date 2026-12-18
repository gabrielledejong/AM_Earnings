"""HTTP client with polite rate limiting and an on-disk document cache.

SEC EDGAR asks automated clients to declare a User-Agent and stay under
10 requests/second. We stay well below that (max ~4/s).
"""
import datetime as dt
import hashlib
import json
import os
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
CACHE = Path(os.environ.get("DOC_CACHE_DIR", ROOT / "data" / "cache"))
CACHE.mkdir(parents=True, exist_ok=True)

SEC_UA = os.environ.get(
    "SEC_USER_AGENT",
    "AssetMgmtEarningsIntelligence/1.0 (public research demo; admin@example.org)")
WEB_UA = "Mozilla/5.0 (compatible; AssetMgmtEarningsIntelligence/1.0; public research demo)"

_lock = threading.Lock()
_last = {"t": 0.0}


class RetrievalError(Exception):
    pass


def _key(url):
    return hashlib.sha1(url.encode()).hexdigest()


def now_iso():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def fetch(url, *, use_cache=True, max_age_hours=None, binary=False):
    """Return (content, meta). meta has retrieved_at and from_cache.

    use_cache=False forces a live request (used by "Run Live Analysis" for
    filing indexes, so newly released results are discovered)."""
    k = _key(url)
    body_p = CACHE / (k + ".bin")
    meta_p = CACHE / (k + ".json")
    if use_cache and body_p.exists() and meta_p.exists():
        meta = json.loads(meta_p.read_text())
        ok = True
        if max_age_hours is not None:
            t = dt.datetime.fromisoformat(meta["retrieved_at"])
            ok = (dt.datetime.now(dt.timezone.utc) - t).total_seconds() < max_age_hours * 3600
        if ok:
            data = body_p.read_bytes()
            return (data if binary else data.decode("utf-8", "replace")), {**meta, "from_cache": True}
    ua = SEC_UA if "sec.gov" in url else WEB_UA
    with _lock:
        wait = 0.25 - (time.time() - _last["t"])
        if wait > 0:
            time.sleep(wait)
        _last["t"] = time.time()
    try:
        r = httpx.get(url, headers={"User-Agent": ua}, timeout=45, follow_redirects=True)
    except httpx.HTTPError as e:
        raise RetrievalError(f"Network error retrieving {url}: {type(e).__name__}") from e
    except ImportError as e:  # e.g. a SOCKS proxy configured without the socksio package
        raise RetrievalError(f"Network configuration error retrieving {url}: {e}") from e
    if r.status_code != 200:
        raise RetrievalError(f"HTTP {r.status_code} retrieving {url}")
    meta = {"url": url, "retrieved_at": now_iso(), "bytes": len(r.content),
            "content_type": r.headers.get("content-type", "")}
    body_p.write_bytes(r.content)
    meta_p.write_text(json.dumps(meta))
    return (r.content if binary else r.text), {**meta, "from_cache": False}


def fetch_json(url, **kw):
    text, meta = fetch(url, **kw)
    return json.loads(text), meta
