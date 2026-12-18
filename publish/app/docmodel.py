"""Uniform document model: a document is a list of pages, each a list of text lines.

* SEC HTML with real tables: each table row becomes one line ("label v1 v2 ...").
* SEC HTML converted from slide decks (KKR, Ares, Apollo): each slide's
  text layer becomes a page; page numbers follow the slide order.
* PDFs (EQT): pdfplumber text lines with physical page numbers.

Page numbers are only reported when the document has real pagination
(PDF pages or explicit page breaks in the filing). HTML filings without page
breaks are cited by table/section instead, never by an invented page.
"""
import io
import re

from bs4 import BeautifulSoup

from .docs import clean

NUM = r"\(?[-−]?[$€]?\s?\(?\d[\d,]*(?:\.\d+)?\)?%?\)?"
TOKEN_RE = re.compile(r"^(?:\(?[-−]?[$€]?\(?\d[\d,]*(?:\.\d+)?\)?%?\)?|[—–-]|n/?m|NM)$", re.I)


class Doc:
    def __init__(self, url, title, kind, pages, paginated, headers=None):
        self.headers = headers or [["" for _ in pg] for pg in pages]  # table header text per line
        self.url = url
        self.title = title
        self.kind = kind            # 'html-table' | 'html-slides' | 'pdf'
        self.pages = pages          # list of list[str]
        self.paginated = paginated

    @property
    def n_pages(self):
        return len(self.pages)

    def text(self):
        return "\n".join("\n".join(p) for p in self.pages)


def _split_pages_html(html):
    parts = re.split(r'(?i)<div[^>]*page-break-(?:before|after)\s*:\s*always[^>]*>', html)
    return parts


def _cell_text(td):
    return clean(td.get_text(" "))


def _is_data_row(cells):
    """A data row has a label and at least one numeric token that is not a bare year."""
    nums = [c for c in cells[1:] if TOKEN_RE.match(c.replace("$ ", "$")) and not re.fullmatch(r"[—–-]", c)]
    if not nums or TOKEN_RE.match(cells[0]):
        return False
    return not all(re.fullmatch(r"(19|20)\d\d", c) for c in nums)


def _rows_to_lines(table):
    """Return (line, header) pairs. header = most recent non-numeric row(s) of the table."""
    lines = []
    hdr = []
    for tr in table.find_all("tr"):
        cells = [_cell_text(td) for td in tr.find_all(["td", "th"])]
        cells = [c for c in cells if c]
        if not cells:
            continue
        # glue "$" / "(" / ")" / "%" fragments to their numbers
        out = []
        for c in cells:
            if out and c in (")", "%", ")%", "%)", "x"):
                out[-1] += c
            elif out and out[-1] in ("$", "(", "$(", "€", "(€", "€("):
                out[-1] += c
            else:
                out.append(c)
        text = " ".join(out)
        if not _is_data_row(out):
            hdr.append(text)
            hdr = hdr[-6:]
            lines.append((text, ""))
        else:
            lines.append((text, " | ".join(hdr)))
    return lines


def from_html(url, html, title=""):
    parts = _split_pages_html(html)
    paginated = len(parts) > 3
    pages, page_hdrs = [], []
    n_tables = 0
    for part in parts:
        soup = BeautifulSoup(part, "lxml")
        lines, hdrs = [], []
        for t in soup.find_all("table"):
            n_tables += 1
            rl = _rows_to_lines(t)
            t.replace_with(soup.new_string("\n@@TABLE@@" + "\x1f".join(a + "\x1e" + b for a, b in rl) + "@@END@@\n"))
        text = soup.get_text("\n")
        for block in text.split("\n"):
            if block.startswith("@@TABLE@@"):
                for item in block[9:].replace("@@END@@", "").split("\x1f"):
                    if item:
                        a, _, b = item.partition("\x1e")
                        lines.append(a)
                        hdrs.append(b)
            else:
                b = clean(block)
                if b:
                    lines.append(b)
                    hdrs.append("")
        pages.append(lines)
        page_hdrs.append(hdrs)
    kind = "html-table" if n_tables > 5 else "html-slides"
    if not paginated:
        pages = [[ln for p in pages for ln in p]]
        page_hdrs = [[h for p in page_hdrs for h in p]]
    if not title:
        title = next((ln for p in pages for ln in p if len(ln) > 20), "")[:150]
    return Doc(url, title, kind, pages, paginated, page_hdrs)


def from_pdf(url, data, title=""):
    import pdfplumber
    pages = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            pages.append([clean(ln) for ln in (page.extract_text() or "").split("\n") if clean(ln)])
    return Doc(url, title, "pdf", pages, True)


def parse_num(tok):
    t = tok.replace("$", "").replace("€", "").replace(",", "").replace(" ", "").replace("−", "-")
    if re.fullmatch(r"[—–-]", t):
        return None
    neg = "(" in t or t.startswith("-")
    t = t.replace("(", "").replace(")", "").replace("%", "").lstrip("-")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def numbers_after(line, label_re, flags=re.I):
    """Find label in a line and return (label_text, [raw tokens]) of the number run after it."""
    m = re.search(label_re, line, flags)
    if not m:
        return None
    rest = line[m.end():]
    # skip footnote markers like (1) or ⁽¹⁾ and a currency word
    rest = re.sub(r"^\s*(?:\(\d\)|\(\w\)|[¹²³⁴⁵⁶⁷⁸⁹⁰⁽⁾]+|\d\)(?=\s))\s*", " ", rest)
    toks = rest.replace("$ ", "$").replace("€ ", "€").replace("( ", "(").replace(" )", ")").split()
    run = []
    for t in toks:
        if TOKEN_RE.match(t):
            run.append(t)
        else:
            break
    return m.group(0), run
