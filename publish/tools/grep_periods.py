"""Dev tool: for one company, locate each period's earnings release and print lines matching a regex."""
import re
import sys
sys.path.insert(0, '.')
from app import edgar
from app.http import fetch
from app.docmodel import from_html
from app.periods import FIRST, Period, period_range, parse

cik = int(sys.argv[1])
pat = sys.argv[2]
only = sys.argv[3].split(',') if len(sys.argv) > 3 else None
filings, _ = edgar.submissions(cik)
for p in period_range(FIRST, Period(2026, 2)):
    if only and p.id not in only:
        continue
    cands = [f for f in filings if f['form'] in ('8-K', '6-K')]
    import datetime as dt
    e = p.end()
    cands = [f for f in cands if e + dt.timedelta(days=2) <= dt.date.fromisoformat(f['filingDate']) <= e + dt.timedelta(days=75)]
    best = None
    for f in cands:
        files = [x for x in edgar.filing_files(cik, f['accessionNumber'])
                 if x['name'].lower().endswith('.htm') and x['name'] != f['primaryDocument'] and not x['name'].startswith('R') and 'index' not in x['name']]
        for x in sorted(files, key=lambda x: -int(x['size'] or 0)):
            if int(x['size'] or 0) < 60000:
                continue
            html, _ = fetch(x['url'])
            head = re.sub(r'<[^>]+>', ' ', html[:20000])
            if re.search(r'(?i)(quarter|year|annual|results|Q[1-4]\s+20)', head):
                best = (f, x, html)
                break
        if best:
            break
    if not best:
        print(p.id, 'NO RELEASE')
        continue
    doc = from_html(best[1]['url'], best[2])
    print(f"== {p.id} {best[0]['filingDate']} {best[1]['name']} kind={doc.kind} pages={doc.n_pages} :: {doc.title[:80]}")
    for pi, page in enumerate(doc.pages, 1):
        for ln in page:
            for m in re.finditer(pat, ln, re.I):
                s = ln[max(0, m.start() - 60): m.end() + 140]
                print(f"   p{pi}: ...{s}")
