"""Independent spot check: look up each sampled value in the human-readable source document.

For every sampled cell, the cited document is opened (HTML filing, release exhibit
or PDF) and the value is searched for as it would be printed (millions, thousands
or billions, parentheses for negatives). The surrounding text is printed so the
label/value pairing can be read by a person.
"""
import json
import re
import sys
sys.path.insert(0, '.')
from app.sources import load_doc

SAMPLE = ["is_revenue", "is_pretax", "is_ni_common", "is_eps", "aum_total", "aum_fee", "alt_mgmt_fees", "alt_fre",
          "alt_de", "bs_assets", "cf_cfo"]
res = json.load(open(sys.argv[1] if len(sys.argv) > 1 else 'data/example/result.json'))
only = sys.argv[2].split(',') if len(sys.argv) > 2 else None


def variants(v, unit):
    out = []
    if unit == "ps":
        out.append(f"{abs(v):.2f}")
        out.append(f"{abs(v):.3f}")
    elif unit == "bn":
        out += [f"{abs(v):,.1f}", f"{abs(v):,.0f}", f"{abs(v) * 1000:,.0f}", f"{abs(v) * 1e6:,.0f}"]
    else:
        out += [f"{abs(v):,.0f}", f"{abs(v):,.1f}", f"{abs(v) * 1000:,.0f}"]
    return list(dict.fromkeys(out))


docs = {}
for c in res["companies"]:
    if c.get("status") != "ok" or (only and c["ticker"] not in only):
        continue
    T = c["new_period"]
    print(f"===== {c['ticker']} {T}")
    for mid in SAMPLE:
        cell = c["cells"][mid].get(T)
        if not cell or cell["status"] != "reported":
            print(f"  {mid:14s} (not reported: {cell and cell['status']})")
            continue
        src = cell["source"]
        url = src["url"]
        if url not in docs:
            docs[url] = load_doc(url, src.get("title"))
        text = docs[url].text()
        unit = {"is_eps": "ps", "aum_total": "bn", "aum_fee": "bn"}.get(mid, "m")
        hit = None
        for s in variants(cell["value"], unit):
            for m in re.finditer(r"(?<![\d,.])\(?\$?\s?" + re.escape(s) + r"(?![\d,]|\.\d)", text):
                ctx = text[max(0, m.start() - 110): m.end() + 15].replace("\n", " ")
                lab = (src.get("label") or "").split()[0:2]
                if not hit:
                    hit = ctx
                if lab and all(w.lower() in ctx.lower() for w in lab):
                    hit = ctx
                    break
            if hit:
                break
        print(f"  {mid:14s} {cell['value']:>12,.2f}  [{src.get('label') or src.get('xbrl')}]  ->  {'FOUND: ...' + hit[-140:] if hit else 'NOT FOUND IN DOCUMENT TEXT'}")
