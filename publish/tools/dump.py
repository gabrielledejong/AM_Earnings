import re
import sys
sys.path.insert(0, '.')
from app.http import fetch
from app.docs import html_rows, pdf_rows

url = sys.argv[1]
pat = sys.argv[2] if len(sys.argv) > 2 else None
if url.lower().endswith('.pdf'):
    data, _ = fetch(url, binary=True)
    rows = pdf_rows(data)
else:
    html, _ = fetch(url)
    rows = html_rows(html)
for r in rows:
    if pat and not re.search(pat, r['label'], re.I):
        continue
    loc = f"p{r['page']}" if 'page' in r else f"{r['table']}.{r['row']}"
    hdr = (r.get('headers') or [''])[-1] if r.get('headers') else r['context'][0]
    print(loc, '|', r['label'][:70], '|', ' '.join(r['raw'])[:110], '|H:', hdr[:90])
