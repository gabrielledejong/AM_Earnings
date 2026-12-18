"""Precompute the 'Explore Completed Example' run from the verified history store."""
import json
import sys
sys.path.insert(0, '.')
from app.companies import ORDER
from app.http import now_iso
from app.pipeline import ROOT, run
from app.web import result_view
from app.workbook import build_workbook

out = ROOT / "data" / "example"
out.mkdir(parents=True, exist_ok=True)
res = run(ORDER, target="latest", mode="example")
for c in res["companies"]:
    print(c["ticker"], c["status"], c.get("new_period"), c.get("error", ""))
(out / "result.json").write_text(json.dumps(res, default=str))
(out / "view.json").write_text(json.dumps(result_view(res), default=str))
(out / "workbook.xlsx").write_bytes(build_workbook(res))
(out / "meta.json").write_text(json.dumps({"built_at": now_iso(), "history_built": {c["ticker"]: c.get("history_built") for c in res["companies"]}}))
print(json.dumps(res["summary"], indent=1)[:1500])
