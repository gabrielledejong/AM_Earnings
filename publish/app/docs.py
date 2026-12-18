"""Document parsing: turn SEC HTML filings and company PDFs into
labelled rows of numbers that the metric matcher can search.

Each row keeps: table index, row index, label, numeric values (in reported
order), the raw cell texts, the header lines of the table seen so far and the
nearest preceding text (used for citations). PDF rows also keep the page number.
"""
import re
from bs4 import BeautifulSoup

NUM_RE = re.compile(r"^\(?[-−]?[$€]?\(?[\d,]+(\.\d+)?\)?%?\)?$")
DASHES = ("—", "–", "-", "—%", "–%", "-%", "—x")


def clean(t):
    t = t.replace("\xa0", " ").replace("​", "").replace("—", "—").replace("–", "–")
    return re.sub(r"\s+", " ", t).strip()


def parse_number(tok):
    """'(1,234.5)' -> -1234.5 ; '12.3%' -> 12.3 ; dash -> 0.0 is NOT assumed: returns None."""
    t = tok.replace("$", "").replace("€", "").replace(",", "").replace(" ", "")
    neg = t.startswith("(") or t.endswith(")") or t.startswith("-") or t.startswith("−")
    t = t.replace("(", "").replace(")", "").replace("%", "").lstrip("-−")
    if not t:
        return None
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def is_num(tok):
    t = tok.replace(" ", "")
    return bool(NUM_RE.match(t)) or t in DASHES


def merge_cells(cells):
    """EDGAR tables split '$', '1,234' and ')' into separate cells. Rejoin them."""
    out = []
    for c in cells:
        c = clean(c)
        if c == "":
            continue
        if out and c in (")", "%", ")%", "%)", "x"):
            out[-1] += c
            continue
        if out and out[-1] in ("$", "(", "$(", "€", "(€", "€(", "$ (", "( $"):
            out[-1] = out[-1] + c
            continue
        out.append(c)
    return out


def _split_row(tokens):
    label_parts, vals, raw = [], [], []
    for tok in tokens:
        if is_num(tok) and label_parts and not re.match(r"^\(\d\)$", tok):
            raw.append(tok)
            vals.append(parse_number(tok))
        elif is_num(tok) and not label_parts and vals:
            raw.append(tok)
            vals.append(parse_number(tok))
        else:
            if vals:
                raw.append(tok)
                vals.append(None)
            else:
                label_parts.append(tok)
    # strip footnote markers like "(a)" from labels
    label = re.sub(r"\s*\((?:[a-z]|\d)\)\s*$", "", " ".join(label_parts)).strip()
    return label, vals, raw


def html_rows(html):
    soup = BeautifulSoup(html, "lxml")
    rows = []
    for ti, table in enumerate(soup.find_all("table")):
        ctx = []
        prev = table
        for _ in range(15):
            prev = prev.find_previous(["p", "div"])
            if prev is None:
                break
            if prev.find_parent("table") is not None or prev.find("table") is not None:
                continue
            t = clean(prev.get_text(" "))
            if t and len(t) < 160 and t not in ctx:
                ctx.append(t)
            if len(ctx) >= 2:
                break
        header_lines = []
        for ri, tr in enumerate(table.find_all("tr")):
            m = merge_cells([td.get_text(" ") for td in tr.find_all(["td", "th"])])
            if not m:
                continue
            label, vals, raw = _split_row(m)
            if not any(v is not None for v in vals) or not label:
                header_lines.append(" | ".join(m))
                continue
            rows.append({"table": ti, "row": ri, "label": label, "values": vals, "raw": raw,
                         "headers": header_lines[-4:], "context": list(reversed(ctx))})
    return rows


def pdf_rows(data):
    import io
    import pdfplumber
    rows = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        n = len(pdf.pages)
        for pi, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            heading = ""
            for li, line in enumerate(text.split("\n")):
                toks = line.split()
                j = len(toks)
                while j > 0 and is_num(toks[j - 1]):
                    j -= 1
                label = " ".join(toks[:j])
                nums = toks[j:]
                if not nums or not label:
                    if label and len(label) < 120:
                        heading = label
                    continue
                rows.append({"page": pi, "pages": n, "line": li, "label": label,
                             "values": [parse_number(t) for t in nums], "raw": nums,
                             "context": [heading], "text": line})
    return rows


def pdf_text_pages(data):
    import io
    import pdfplumber
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return [(p.extract_text() or "") for p in pdf.pages]
