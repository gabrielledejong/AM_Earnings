"""Metric extraction from earnings releases.

The matcher never guesses. A value is accepted only when:
  1. a row label matches the company's mapping for the metric,
  2. the column headers of that table can be parsed into periods,
  3. the number of values on the row lines up with the parsed columns, and
  4. a column exists for the requested period with the right basis
     (standalone quarter, year-to-date, full year or point-in-time).
Otherwise the metric is reported as not found, with the reason.
"""
import re
from dataclasses import dataclass, field
from typing import Optional

from .docmodel import TOKEN_RE, parse_num

UNIT_RE = re.compile(r"(?i)(?:\$|US\$|USD|€|EUR|SEK)?\s*(?:in\s+)?(thousands|millions|billions|EURm|MEUR|EUR\s*m\b|€m\b|EUR\s*bn|€bn)")
UNIT_SCALE = {"ones": 1.0, "thousands": 1e3, "millions": 1e6, "billions": 1e9, "eurm": 1e6, "meur": 1e6, "eur m": 1e6,
              "€m": 1e6, "eur bn": 1e9, "eurbn": 1e9, "€bn": 1e9}

_Q = r"['’]"
COL_TOKEN = re.compile(
    r"(?P<chg>%\s*Change(?:\s+vs\.?\s*(?:[1-4]Q" + _Q + r"\d\d|FY" + _Q + r"?\d\d|Q[1-4][-–]\d\d|YTD[-–'’]\d\d|[A-Z]\w*)(?:\s+(?:YTD|LTM))?)?"
    r"|vs\.?\s*(?:[1-4]Q" + _Q + r"\d\d|FY" + _Q + r"?\d\d|Q[1-4][-–]\d\d|YTD[-–'’]\d\d)(?:\s+(?:YTD|LTM))?"
    r"|(?<!except )Per\s+Share|\bChange\b)"
    r"|\b(?P<b6>LTM|YTD)\s+(?P<q6>[1-4])Q" + _Q + r"(?P<y6>\d\d)"
    r"|(?P<q1>[1-4])Q" + _Q + r"(?P<y1>\d\d)(?:\s+(?P<b1>YTD|LTM)(?![-–'’]\s?\d)(?!\s+[1-4]Q))?"
    r"|\bQ(?P<q2>[1-4])[-–\s]" + _Q + r"?(?P<y2>\d\d(?:\d\d)?)\b(?:\s+(?P<b2>YTD|LTM))?"
    r"|\b(?P<b3>YTD|LTM|FY|TTM)\s?[-–'’]\s?(?P<y3>\d\d(?:\d\d)?)\b"
    r"|\b(?P<b5>FY|H1|9M|Q1|Q3|YTD)\s(?P<y5>20\d\d)\b"
    r"|\b(?P<b4>FY)(?P<y4>20\d\d)\b",
    re.I)

PHRASE_RE = re.compile(r"(?i)\b(?:(three|six|nine|twelve)\s+months\s+ended|LTM\s+ended|years?\s+ended|quarter\s+ended)(?:\s+(January|February|March|April|May|June|July|August|September|October|November|December))?")
MONTH_Q = {"march": 1, "june": 2, "september": 3, "december": 4}
YEAR_RUN = re.compile(r"(?<![\d,.$/])((?:\b20\d\d\b[\s|]+){1,7}\b20\d\d\b)(?![\d,.])")


@dataclass
class Col:
    basis: str               # Q | YTD | LTM | FY | CHG
    fy: Optional[int] = None
    q: Optional[int] = None

    def __repr__(self):
        return f"{self.basis}{self.q or ''}/{self.fy or ''}"


def _yr(y):
    y = int(y)
    return y + 2000 if y < 100 else y


COL_TOKEN_SUFFIX = re.compile(COL_TOKEN.pattern.replace(
    r"|\b(?P<b6>LTM|YTD)\s+(?P<q6>[1-4])Q" + _Q + r"(?P<y6>\d\d)", r"|(?P<b6>\bNEVERMATCH)(?P<q6>x)(?P<y6>x)").replace(
    r"(?![-–'’]\s?\d)(?!\s+[1-4]Q)", r"(?![-–'’]\s?\d)"), re.I)


def parse_tokens(text):
    """Header tokens -> columns. Detects whether YTD/LTM is written as a suffix
    ("3Q'26 YTD", Blackstone/KKR) or a prefix ("LTM 1Q'22", Apollo)."""
    suffix = bool(re.search(r"[1-4]Q['’]\d\d\s+(?:YTD|LTM)\s*(?:$|\||vs\.?|%)", text.strip()))
    rx = COL_TOKEN_SUFFIX if suffix else COL_TOKEN
    cols = []
    for m in rx.finditer(text):
        if m.group("chg"):
            cols.append((m.start(), m.end(), Col("CHG")))
        elif m.group("q6"):
            cols.append((m.start(), m.end(), Col(m.group("b6").upper(), _yr(m.group("y6")), int(m.group("q6")))))
        elif m.group("q1"):
            b = (m.group("b1") or "Q").upper()
            cols.append((m.start(), m.end(), Col(b, _yr(m.group("y1")), int(m.group("q1")))))
        elif m.group("q2"):
            b = (m.group("b2") or "Q").upper()
            cols.append((m.start(), m.end(), Col(b, _yr(m.group("y2")), int(m.group("q2")))))
        elif m.group("b3"):
            b = m.group("b3").upper().replace("TTM", "LTM")
            cols.append((m.start(), m.end(), Col(b, _yr(m.group("y3")), 4 if b == "FY" else None)))
        elif m.group("b5"):
            b = m.group("b5").upper()
            mapping = {"FY": ("FY", 4), "H1": ("YTD", 2), "9M": ("YTD", 3), "Q1": ("Q", 1), "Q3": ("Q", 3), "YTD": ("YTD", None)}
            bb, q = mapping[b]
            cols.append((m.start(), m.end(), Col(bb, int(m.group("y5")), q)))
        elif m.group("b4"):
            cols.append((m.start(), m.end(), Col("FY", int(m.group("y4")), 4)))
    return cols


def parse_phrase_header(text):
    """'Three Months Ended ... Nine Months Ended ... 2026 2025 2026 2025' style headers.

    Uses the LAST run of bare years in the text that has period phrases in the
    350 characters before it."""
    for ym in reversed(list(YEAR_RUN.finditer(text))):
        before = text[max(0, ym.start() - 350):ym.start()]
        phrases = list(PHRASE_RE.finditer(before))
        if not phrases:
            continue
        # keep only the phrases of this header (drop ones separated by numeric data)
        keep = []
        for m in phrases:
            if keep and re.search(r"\d[\d,]{3,}", before[keep[-1].end():m.start()]):
                keep = []
            keep.append(m)
        if re.search(r"\d[\d,]{3,}", before[keep[-1].end():]):
            continue
        yrs = re.findall(r"20\d\d", ym.group(1))
        bases = []
        for m in keep:
            w = m.group(0).lower()
            if w.startswith(("three", "quarter")):
                bases.append("Q")
            elif w.startswith(("six", "nine")):
                bases.append("YTD")
            elif w.startswith(("twelve", "ltm")):
                bases.append("LTM")
            else:
                bases.append("FY")
        if len(yrs) % len(bases) != 0:
            continue
        per = len(yrs) // len(bases)
        cols = []
        for i, b in enumerate(bases):
            mon = (keep[i].group(2) or "").lower()
            q = 4 if b == "FY" else MONTH_Q.get(mon)
            for y in yrs[i * per:(i + 1) * per]:
                cols.append(Col(b, int(y), q))
        parse_phrase_header.last_span = (max(0, ym.start() - 350) + keep[0].start(), ym.end())
        return cols
    return None


def header_columns(text):
    """Parse the last coherent header in `text` into a list of Col."""
    if not text:
        return None
    segs = [s for s in text.split(" | ") if s.strip()]
    best = None
    for seg in reversed(segs):
        toks = parse_tokens(seg)
        if sum(1 for t in toks if t[2].basis != "CHG") >= 2:
            best = [t[2] for t in toks]
            break
    if best is None:
        best = parse_phrase_header(text)
    return best


def slide_header(prefix):
    """For slide text: find the last cluster of column tokens before the label."""
    toks = parse_tokens(prefix)
    if not toks:
        ph = parse_phrase_header(prefix)
        return ph, (prefix[parse_phrase_header.last_span[0]:parse_phrase_header.last_span[1]] if ph else "")
    clusters, cur = [], [toks[0]]
    for a, b in zip(toks, toks[1:]):
        gap = prefix[a[1]:b[0]]
        if len(gap) <= 40 and not re.search(r"\d[\d,]{2,}|\$\s?\d", gap):
            cur.append(b)
        else:
            clusters.append(cur)
            cur = [b]
    clusters.append(cur)
    for cl in reversed(clusters):
        if sum(1 for t in cl if t[2].basis != "CHG") >= 2:
            return [t[2] for t in cl], prefix[cl[0][0]:cl[-1][1]]
    ph = parse_phrase_header(prefix)
    return ph, (prefix[parse_phrase_header.last_span[0]:parse_phrase_header.last_span[1]] if ph else "")


def detect_unit(text):
    found = None
    for m in UNIT_RE.finditer(text):
        found = m.group(1).lower().replace("  ", " ")
    return found


@dataclass
class Hit:
    value: float                 # in absolute units (e.g. dollars)
    raw: str                     # raw token as printed
    unit: str
    basis: str                   # Q | YTD | FY | POINT
    col: Col
    columns: list
    label: str
    page: Optional[int]
    paginated: bool
    snippet: str
    header: str
    line_index: int = 0
    warnings: list = field(default_factory=list)
    q_value: Optional[float] = None   # standalone-quarter value on the same row, if shown


def _align(values, cols):
    if len(values) == len(cols):
        return list(zip(values, cols))
    # Some layouts omit change values when not meaningful; try dropping CHG columns + % values
    vals = [v for v in values if not v.endswith("%")]
    cs = [c for c in cols if c.basis != "CHG"]
    if len(vals) == len(cs):
        return list(zip(vals, cs))
    return None


def _pick(pairs, period, kind, doc_period):
    """Choose the column for the requested period.

    kind: 'flow' or 'point'. Returns (raw, col, basis) or None."""
    fy, qn = period.fy, period.quarter_no
    def q_of(c):
        if c.q:
            return c.q
        if c.basis in ("Q", "YTD", "LTM"):
            # comparative layouts show the same quarter for current and prior year
            return doc_period.quarter_no
        return None
    if kind == "point":
        for raw, c in pairs:
            if c.basis in ("Q", "YTD", "FY", "LTM") and c.fy == fy and (q_of(c) == qn or (c.basis == "FY" and qn == 4)):
                return raw, c, "POINT"
        return None
    # flow: prefer directly reported cumulative
    for raw, c in pairs:
        if c.fy != fy:
            continue
        if period.kind == "FY" and c.basis == "FY":
            return raw, c, "FY"
        if period.kind == "FY" and c.basis in ("YTD", "LTM") and q_of(c) == 4:
            return raw, c, "FY"  # twelve months ended December 31 = fiscal year (Dec FYE)
        if period.kind in ("H1", "9M") and c.basis == "YTD" and q_of(c) == qn:
            return raw, c, "YTD"
        if period.kind == "Q1" and c.basis in ("Q", "YTD") and q_of(c) == 1:
            return raw, c, "YTD"
    for raw, c in pairs:  # standalone quarter (caller derives cumulative)
        if c.fy == fy and c.basis == "Q" and q_of(c) == qn:
            return raw, c, "Q"
    return None


SENT_UNIT = {"billion": 1e9, "trillion": 1e12, "million": 1e6}
QWORD = {"first": 1, "second": 2, "third": 3, "fourth": 4}


def find_sentence(doc, spec, period):
    """Point-in-time figure stated in a highlight sentence, e.g.
    'Total Fee Paying AUM ("FPAUM") of $416.4 billion'. Approximate wording is rejected."""
    rx = re.compile(spec["sentence"])
    reject = re.compile(spec["reject_pre"]) if spec.get("reject_pre") else None
    for pi, page in enumerate(doc.pages, 1):
        # "join": match across line breaks (release paragraphs are sometimes split over several text lines)
        lines = [" ".join(page)] if spec.get("join") else page
        for li, ln in enumerate(lines):
            for m in rx.finditer(ln):
                if reject:
                    start = max(ln.rfind(". ", 0, m.start()), ln.rfind("• ", 0, m.start()), 0)
                    if reject.search(ln[start:m.start()]):
                        continue
                pre = ln[max(0, m.start() - 25):m.start()].lower()
                if re.search(r"(approximately|over|more than|nearly|almost|about|~)\s*$", pre) or \
                        re.search(r"(approximately|over|more than|nearly|almost|about)\s+\$", m.group(0).lower()):
                    continue
                v = parse_num(m.group("v"))
                if v is None:
                    continue
                gd = m.groupdict()
                # a quarter named in the sentence ("in the third quarter of 2025") must be the period's own quarter
                if gd.get("q") and QWORD.get(gd["q"].lower()) != period.quarter_no:
                    continue
                if gd.get("y") and int(gd["y"]) != period.fy:
                    continue
                u = m.group("u").lower()
                snippet = ln[max(0, m.start() - 60): m.end() + 60]
                basis = spec.get("basis", "POINT")
                raw = m.group("v")
                if basis == "Q" and period.kind == "FY" and "ltm" in m.groupdict() and m.group("ltm"):
                    basis, raw = "FY", m.group("ltm")  # LTM at a December quarter-end = fiscal year
                    v = parse_num(raw)
                elif basis == "Q" and period.kind == "Q1":
                    basis = "YTD"
                col = Col(basis, period.fy, period.quarter_no)
                return Hit(v * SENT_UNIT[u], raw, u + "s" if not u.endswith("s") else u, basis, col, [col],
                           m.group(0)[:80], pi if doc.paginated else None, doc.paginated, snippet.strip(),
                           ("highlight sentence (as of period end)" if basis == "POINT" else "highlight sentence (" + {"Q": "in the quarter", "YTD": "in the quarter = year to date", "FY": "LTM at December = fiscal year"}[basis] + ")"), li, []), []
    return None, ["highlight sentence not found"]


def find_metric(doc, spec, period, kind):
    """Search all matches; prefer a directly reported cumulative column over a standalone quarter."""
    if spec.get("sentence"):
        return find_sentence(doc, spec, period)
    first_q, reasons = None, []
    for hit, rs in _iter_metric(doc, spec, period, kind):
        reasons += rs
        if hit is None:
            continue
        if hit.basis == "Q" and period.kind != "Q1":
            first_q = first_q or hit
            continue
        return hit, reasons
    if first_q:
        return first_q, reasons
    if not reasons:
        reasons.append("label not found in document")
    return None, reasons


def _iter_metric(doc, spec, period, kind):
    reasons = []
    label_re = re.compile(spec["label"], re.I)
    within = re.compile(spec["within"], re.I) if spec.get("within") else None
    after = re.compile(spec["after"], re.I) if spec.get("after") else None
    dp = spec.get("_doc_period", period)
    for pi, page in enumerate(doc.pages, 1):
        if within and not any(within.search(ln) for ln in page):
            continue
        if spec.get("pages") and pi not in spec["pages"]:
            continue
        a_line, a_pos = (0, 0)
        if after:
            found = None
            for li, ln in enumerate(page):
                am = after.search(ln)
                if am:
                    found = (li, am.end())
                    break
            if not found:
                continue
            a_line, a_pos = found
        for li, ln in enumerate(page):
            if li < a_line:
                continue
            for m in label_re.finditer(ln):
                if li == a_line and after and m.start() < a_pos:
                    continue
                rest = ln[m.end():]
                rest = re.sub(r"^\s*(?:\(\d\)|\(\w\)|\d\b(?=\s+[\$(\d])|[¹²³⁴⁵⁶⁷⁸⁹⁰⁽⁾]+)\s*", " ", rest)
                rest = rest.replace("$ ", "$").replace("€ ", "€").replace("( ", "(").replace(" )", ")")
                run = []
                for t in rest.split():
                    if TOKEN_RE.match(t):
                        run.append(t)
                    else:
                        break
                if len(run) < 2:
                    if spec.get("single_point") and kind == "point" and len(run) == 1:
                        v1 = parse_num(run[0])
                        unit = detect_unit(ln[max(0, m.start() - 300):m.start()]) or spec.get("unit")
                        if v1 is not None and unit in UNIT_SCALE:
                            col = Col("POINT", period.fy, period.quarter_no)
                            yield Hit(v1 * UNIT_SCALE[unit], run[0], unit, "POINT", col, [col], m.group(0).strip(),
                                      pi if doc.paginated else None, doc.paginated,
                                      ln[max(0, m.start() - 10): m.end() + 60].strip(),
                                      "single current-period value (highlights table, as of period end)", li, []), reasons
                            reasons = []
                    continue
                hdr_text = doc.headers[pi - 1][li] if doc.headers and doc.headers[pi - 1][li] else ""
                fixed = spec.get("fixed_cols")
                if isinstance(fixed, dict):
                    fixed = fixed.get(dp.kind)
                if fixed:
                    cols = [Col("CHG") if c == "x" else Col(c, dp.fy, 4 if c == "FY" else dp.quarter_no)
                            for c in fixed]
                    hdr_shown = "column layout: " + " / ".join(fixed)
                    ctx = " ".join(page[max(0, li - 6):li])
                elif hdr_text:
                    cols = header_columns(hdr_text)
                    hdr_shown = hdr_text
                    ctx = hdr_text
                else:
                    prefix = ln[max(0, m.start() - 2500):m.start()]
                    if spec.get("header_from_page"):
                        prefix = " ".join(page[:li]) + " " + prefix
                    cols, hdr_shown = slide_header(prefix)
                    hpos = prefix.rfind(hdr_shown) if hdr_shown else -1
                    ctx = prefix[max(0, hpos - 250):] if hpos >= 0 else prefix[-900:]
                if not cols:
                    reasons.append(f"p{pi}: label found but column headers could not be parsed")
                    continue
                pairs = _align(run, cols)
                if not pairs:
                    reasons.append(f"p{pi}: {len(run)} values vs {len(cols)} columns {cols}")
                    continue
                pick = _pick(pairs, period, "point" if kind == "point" else "flow", dp)
                if not pick:
                    reasons.append(f"p{pi}: no column for {period.label} in {cols}")
                    continue
                raw, col, basis = pick
                val = parse_num(raw)
                if val is None:
                    reasons.append(f"p{pi}: value shown as '{raw}' (not disclosed / nil)")
                    continue
                unit = detect_unit(ctx) or spec.get("unit")
                if spec.get("unit_override"):
                    unit = spec["unit_override"]
                if unit is None:
                    reasons.append(f"p{pi}: units could not be determined")
                    continue
                scale = UNIT_SCALE.get(unit.replace(" ", " "), None)
                if scale is None:
                    reasons.append(f"p{pi}: unrecognised unit '{unit}'")
                    continue
                warnings = []
                if spec.get("unit") and UNIT_SCALE.get(spec["unit"]) != scale and not spec.get("unit_override"):
                    warnings.append(f"Unit detected as '{unit}' (mapping default '{spec['unit']}')")
                pct = raw.endswith("%")
                value = val if (pct or spec.get("per_share")) else val * scale
                q_value = None
                if basis in ("YTD", "FY") and kind != "point":
                    for r2, c2 in pairs:
                        if c2.basis == "Q" and c2.fy == period.fy and (c2.q or dp.quarter_no) == period.quarter_no:
                            v2 = parse_num(r2)
                            if v2 is not None:
                                q_value = v2 * (1 if spec.get("per_share") else scale)
                snippet = ln[max(0, m.start() - 10): m.end() + 120] if len(ln) > 200 else ln
                yield Hit(value, raw, unit, basis, col, cols, m.group(0).strip(), pi if doc.paginated else None,
                          doc.paginated, snippet.strip(), hdr_shown[-200:], li, warnings, q_value), reasons
                reasons = []
    yield None, reasons
