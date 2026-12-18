import re
import sys
sys.path.insert(0, '.')
from app.http import fetch
from app.sources import load_doc

h, _ = fetch('https://eqtgroup.com/shareholders/reports-and-presentations')
s = h.replace('\\"', '"')
docs = {}
for m in re.finditer(r'https://cdn\.sanity\.io/files/[^"\\]+\.pdf', s):
    ctx = s[max(0, m.start() - 700):m.start()]
    t = re.findall(r'"title":"([^"]{3,90})"', ctx)
    if t:
        docs.setdefault(t[-1], m.group(0))
pat = re.compile(sys.argv[1], re.I)
want = sys.argv[2].split(',')
for title, url in docs.items():
    if not any(w.lower() in title.lower() for w in want):
        continue
    d = load_doc(url, title)
    print(f"===== {title} ({d.n_pages}p) {url[-44:]}")
    for pi, pg in enumerate(d.pages, 1):
        for ln in pg:
            if pat.search(ln):
                print(f"  p{pi}: {ln[:170]}")
