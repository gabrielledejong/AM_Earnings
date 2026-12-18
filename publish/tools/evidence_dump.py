"""Dev tool: write compact evidence packs (model figures + release highlights) used to author cached AI analysis."""
import json, sys
sys.path.insert(0, '.')
from app.pipeline import run
from app import ai
from app.periods import parse as P
out = sys.argv[1]
r = run(["BX", "KKR", "APO", "ARES", "BAM", "EQT"], mode="example")
for c in r["companies"]:
    pk = ai.evidence_pack(c, r, max_chars=9000)
    T, py = pk["period"], pk["prior_year_period"]
    lines = [f"# {c['ticker']} {pk['period_label']} vs {P(py).label} ({c['currency']})"]
    for row in pk["model"]:
        f = lambda v: "-" if v is None else (f"{v:.4f}" if row["unit"] in ("pct",) else f"{v:,.3f}")
        lines.append(f"{row['metric']:18s} {f(row[T]):>14s} {f(row[py]):>14s}  [{row['status']}]")
    lines.append("## flags")
    for fl in pk["review_flags"]:
        lines.append(f"- {fl['check']} | {fl['metric']} | {fl['detail'][:300]}")
    for d in pk["documents"]:
        lines.append(f"## DOC {d['title']} | {d['url']}")
        lines.append(d["text"][:9000])
    open(f"{out}/{c['ticker']}.txt", "w").write("\n".join(lines))
    print(c["ticker"], sum(len(x) for x in lines))
