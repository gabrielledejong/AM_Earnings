"""Independent workbook verification.

1. Structure: sheet order, legacy notes present, formulas present, no #REF.
2. Recalculation: every formula is recalculated with the `formulas` engine
   (an independent Excel calculation engine) and compared with the cached
   value written by the generator.
"""
import sys
import zipfile

import openpyxl

path = sys.argv[1]
wb = openpyxl.load_workbook(path)
cached = openpyxl.load_workbook(path, data_only=True)
print("Sheets:", wb.sheetnames)
n_formula = n_comment = 0
bad = []
for ws in wb.worksheets:
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.value.startswith("="):
                n_formula += 1
                if "#REF" in c.value:
                    bad.append(f"{ws.title}!{c.coordinate}")
            if c.comment:
                n_comment += 1
print("Formulas:", n_formula, "Notes:", n_comment, "#REF:", bad)
z = zipfile.ZipFile(path)
names = z.namelist()
print("Legacy VML note parts:", sum(1 for n in names if n.endswith('.vml')),
      "| threaded comment parts:", sum(1 for n in names if 'threadedComment' in n))

import formulas  # noqa: E402
xl = formulas.ExcelModel().loads(path).finish()
sol = xl.calculate()
mismatch = checked = 0
fname = path.split('/')[-1].upper()
for key, val in sol.items():
    k = key.upper()
    if "!" not in k or ":" in k.split("!")[1]:
        continue
    sheet, addr = k.split("!")
    sheet = sheet.split("]")[-1].strip("'")
    try:
        ws = next(w for w in wb.worksheets if w.title.upper() == sheet)
    except StopIteration:
        continue
    cell = ws[addr]
    if not (isinstance(cell.value, str) and cell.value.startswith("=")):
        continue
    checked += 1
    got = val.value[0][0] if hasattr(val, "value") else val
    exp = cached[ws.title][addr].value
    def norm(x):
        if x is None or (isinstance(x, str) and x == ""):
            return ""
        if hasattr(x, "item"):
            x = x.item()
        try:
            return round(float(x), 6)
        except (TypeError, ValueError):
            return str(x)
    a, b = norm(got), norm(exp)
    if isinstance(a, float) and isinstance(b, float):
        ok = abs(a - b) <= 1e-6 * max(1, abs(b))
    else:
        ok = a == b
    if not ok:
        mismatch += 1
        if mismatch <= 15:
            print("  MISMATCH", ws.title, addr, cell.value[:80], "engine=", a, "cached=", b)
print(f"Recalculated {checked} formulas; mismatches: {mismatch}")
