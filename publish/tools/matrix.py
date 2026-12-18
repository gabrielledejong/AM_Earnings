"""Dev tool: run the engine for a company over all periods and print a metric x period matrix."""
import os, tempfile
import json
import sys
sys.path.insert(0, '.')
from app.companies import COMPANIES
from app.engine import Context, extract_period
from app.metrics import DATA_METRICS
from app.periods import FIRST, Period, period_range

tk = sys.argv[1]
only = sys.argv[2].split(',') if len(sys.argv) > 2 and sys.argv[2] else None
co = COMPANIES[tk]
ctx = Context()
res = {}
periods = period_range(max(FIRST, co.first_period), Period(2026, 2))
for p in periods:
    res[p.id] = extract_period(co, p, ctx)
json.dump(res, open(os.path.join(tempfile.gettempdir(), f"matrix_{tk}.json"), 'w'), indent=1, default=str)
mids = [m.id for m in DATA_METRICS if not only or m.id in only]
print(f"){'metric':16s}" + "".join(f"{p.id:>10s}" for p in periods))
for mid in mids:
    row = f"{mid:16s}"
    for p in periods:
        o = res[p.id]['obs'].get(mid)
        if o:
            v = o['value']
            tag = {'Q': 'q', 'YTD': '', 'FY': '', 'POINT': ''}[o['basis']]
            row += f"{v:>9,.1f}{tag or ' '}" if abs(v) < 1e5 else f"{v:>9,.0f}{tag or ' '}"
        else:
            row += f"{'—':>10s}"
    print(row)
print("\nMISSING REASONS (first period seen):")
seen = set()
for p in periods:
    for mid, r in res[p.id]['missing'].items():
        if mid in mids and mid not in seen:
            seen.add(mid)
            print(f"  {mid} [{p.id}]: {r['category']}: {r['reason'][:230]}")
