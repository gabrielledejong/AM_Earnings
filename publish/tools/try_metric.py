"""Dev tool: run one label spec across every period's release for a company."""
import json
import sys
sys.path.insert(0, '.')
from app.sources import locate_release, load_doc
from app.companies import COMPANIES
from app.periods import FIRST, Period, period_range
from app.extract import find_metric

tk, label, kind = sys.argv[1], sys.argv[2], sys.argv[3]
extra = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
co = COMPANIES[tk]
for p in period_range(max(FIRST, co.first_period), Period(2026, 2)):
    rel = locate_release(co, p)
    if not rel:
        print(f"{p.id:8s} NO RELEASE")
        continue
    doc = load_doc(rel['url'])
    spec = {"label": label, **extra, "_doc_period": p}
    hit, reasons = find_metric(doc, spec, p, kind)
    if hit:
        print(f"{p.id:8s} {hit.value/1e6:>14,.1f}m  {hit.basis:5s} col={hit.col} p={hit.page} unit={hit.unit} cols={hit.columns} {hit.warnings or ''}")
    else:
        print(f"{p.id:8s} NOT FOUND {reasons[:3]}")
