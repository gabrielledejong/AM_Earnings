"""Dev tool: print the 160 characters preceding the first match of a label on each period's release."""
import re
import sys
sys.path.insert(0, '.')
from app.sources import locate_release, load_doc
from app.companies import COMPANIES
from app.periods import FIRST, Period, period_range

tk, pat = sys.argv[1], sys.argv[2]
n = int(sys.argv[3]) if len(sys.argv) > 3 else 1
co = COMPANIES[tk]
for p in period_range(FIRST, Period(2026, 2)):
    rel = locate_release(co, p)
    if not rel:
        print(p.id, 'NO RELEASE')
        continue
    doc = load_doc(rel['url'])
    shown = 0
    for pi, page in enumerate(doc.pages, 1):
        for li, ln in enumerate(page):
            m = re.search(pat, ln, re.I)
            if m and shown < n:
                h = doc.headers[pi - 1][li]
                print(f"{p.id} p{pi}: {('[H: ' + h[-150:] + '] ') if h else ''}{ln[max(0, m.start() - 170):m.end() + 90]}")
                shown += 1
    if not shown:
        print(p.id, 'no match', rel['url'])
