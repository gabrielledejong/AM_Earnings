"""Locating and loading source documents for a company and period."""
import datetime as dt
import re

from . import edgar
from .docmodel import from_html, from_pdf
from .http import fetch, RetrievalError

QUARTER_WORDS = {1: "First", 2: "Second", 3: "Third", 4: "Fourth"}
_doc_cache = {}


def load_doc(url, title="", live=False):
    """live=True re-downloads the document (used for the target period of a live run)."""
    if url in _doc_cache and not live:
        return _doc_cache[url]
    age = 0 if live else None
    if url.lower().endswith(".pdf"):
        data, meta = fetch(url, binary=True, max_age_hours=age)
        doc = from_pdf(url, data, title)
    else:
        html, meta = fetch(url, max_age_hours=age)
        doc = from_html(url, html, title)
    doc.meta = meta
    _doc_cache[url] = doc
    return doc


def _period_phrases(p):
    q = p.quarter_no
    y = p.fy
    yy = str(y)[2:]
    e = p.end()
    return [f"{QUARTER_WORDS[q]} Quarter {y}", f"{QUARTER_WORDS[q]} Quarter and Full Year {y}",
            f"Q{q} {y}", f"{q}Q'{yy}", f"{q}Q’{yy}", f"Q{q}-{yy}", f"{e:%B} {e.day}, {y}",
            f"Fourth Quarter and Full Year {y}", f"Full Year {y}", f"Q{q} {yy}"]


def clean_title(t):
    """Tidy a title scraped from an exhibit header (drops EDGAR artefacts such as 'EX-99.1' or a trailing dateline)."""
    t = t or ""
    t = re.sub(r"(?i)\b(?:RELEASE\s+)?EdgarFiling\b|\bEX(?:HIBIT)?[- ]?99\.\d\b", " ", t)
    t = re.sub(r"\s+(?:New York|Toronto|Los Angeles|Brookfield|News Release)\s*$", "", t.strip())
    t = re.sub(r"\s+(?:Fundraised|Distributable|Net|Inflows)\s*$", "", t)
    return re.sub(r"\s{2,}", " ", t).strip(" -–·")


def _release_title(html):
    head = re.sub(r"<[^>]+>", " ", html[:60000])
    head = re.sub(r"\s+", " ", head.replace("&nbsp;", " ").replace("&#160;", " ").replace("&amp;", "&").replace("&#8217;", "'"))
    m = re.search(r"([A-Z][\w&.,' ]{2,60}(?:Reports|Announces|Report)[^.]{0,80}?(?:Results|Earnings)(?: [A-Z][\w ]{0,40})?)", head)
    return (m.group(1).strip() if m else ""), head


def locate_release(company, period, filings=None, live=False):
    """Find the earnings release exhibit for a period. Returns dict or None.

    Checks every 8-K/6-K filed 2-75 days after period end (Item 2.02 is
    preferred but not required: BAM furnished its Q3 2026 release under
    Item 8.01). The exhibit must name the company and the period, and must
    not be an intra-quarter business update."""
    if company.cik is None:
        return None
    if filings is None:
        filings, _ = edgar.submissions(company.cik, live=live)
    e = period.end(company.fye_month)
    lo, hi = e + dt.timedelta(days=2), e + dt.timedelta(days=75)
    cands = [f for f in filings if f["form"] in ("8-K", "6-K")
             and lo <= dt.date.fromisoformat(f["filingDate"]) <= hi]
    cands.sort(key=lambda f: (0 if "2.02" in f["items"] else 1, f["filingDate"]))
    phrases = _period_phrases(period)
    for f in cands:
        try:
            files = edgar.filing_files(company.cik, f["accessionNumber"])
        except RetrievalError:
            continue
        ex = [x for x in files if x["name"].lower().endswith((".htm", ".html"))
              and x["name"] != f["primaryDocument"] and not re.match(r"R\d+\.htm", x["name"])
              and "index" not in x["name"] and int(x["size"] or 0) > 60000]
        for x in sorted(ex, key=lambda x: -int(x["size"] or 0)):
            html, meta = fetch(x["url"])
            title, head = _release_title(html)
            if not any(re.search(pat, head) for pat in company.entity_patterns):
                continue
            if re.search(r"(?i)business update|operating update|intra-quarter", head[:3000]):
                continue
            if not re.search(r"(?i)results|earnings|supplemental|letter to shareholders", head[:8000]):
                continue
            hl = head.lower()
            yr = str(period.fy)
            qw = QUARTER_WORDS[period.quarter_no].lower() + " quarter"
            ok = any(ph.lower() in hl for ph in phrases)
            ok = ok or (qw in hl[:6000] and yr in hl)
            ok = ok or (period.kind == "FY" and re.search(rf"\b{yr}\s+(?:annual\s+)?results", hl[:6000]) is not None)
            if not ok:
                continue
            return {"form": f["form"], "filing_date": f["filingDate"], "accession": f["accessionNumber"],
                    "items": f["items"], "url": x["url"], "exhibit": x["name"],
                    "index_url": edgar.filing_index_url(company.cik, f["accessionNumber"]),
                    "title": clean_title(title) or f"{company.name} {period.label} earnings release",
                    "retrieved_at": meta["retrieved_at"], "from_cache": meta["from_cache"]}
    return None
