"""Build the verified history store for one or more companies.

Runs the production extraction code over every historical period and saves
the raw observations (with citations) to data/history/<TICKER>.json.
"""
import json
import sys
sys.path.insert(0, '.')
from app.companies import COMPANIES
from app.engine import Context, extract_period
from app.eqt import extract_period_eqt
from app.http import now_iso
from app.periods import FIRST, Period, period_range
from app.store import SEED as HIST

LAST = Period(2026, 2)
HIST.mkdir(parents=True, exist_ok=True)
for tk in sys.argv[1:]:
    co = COMPANIES[tk]
    ctx = Context()
    out = {"ticker": tk, "built_at": now_iso(), "extractions": {}}
    for p in period_range(max(FIRST, co.first_period), LAST):
        ex = extract_period_eqt(co, p, ctx) if co.cik is None else extract_period(co, p, ctx)
        if ex is None:
            continue
        out["extractions"][p.id] = ex
        print(tk, p.id, len(ex['obs']), 'obs', len(ex['missing']), 'missing', flush=True)
    (HIST / f"{tk}.json").write_text(json.dumps(out, default=str))
    print('saved', tk)
