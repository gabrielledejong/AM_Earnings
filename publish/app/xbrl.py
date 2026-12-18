"""Financial statement values from SEC XBRL company facts.

For a cumulative period the fact must cover exactly fiscal-year start to
period end (10-Q filings tag both the three-month and the year-to-date
duration, so year-to-date figures are directly reported). Balance sheet
facts are instants at period end. The original filing (earliest 10-Q/10-K
that reported the period) is cited; values reported for the same period in
later filings are kept so restatements can be flagged.
"""
import datetime as dt

from . import edgar

FORMS = ("10-Q", "10-K", "10-Q/A", "10-K/A", "40-F", "20-F")


def facts_for(cik, live=False):
    data, meta = edgar.company_facts(cik, live=live)
    return data, meta


def get(data, tag, period, kind, fye_month=12, taxonomy="us-gaap"):
    """Return dict(value, fact, later_values) or None."""
    node = data["facts"].get(taxonomy, {}).get(tag)
    if not node:
        return None
    units = node["units"]
    unit = "USD/shares" if "USD/shares" in units else ("USD" if "USD" in units else next(iter(units)))
    end = period.end(fye_month).isoformat()
    start = period.start(fye_month).isoformat()
    cands = []
    for f in units[unit]:
        if f.get("form") not in FORMS or f["end"] != end:
            continue
        if kind in ("flow", "pershare"):
            if f.get("start") != start:
                continue
        else:
            if "start" in f:
                continue
        cands.append(f)
    if not cands:
        return None
    cands.sort(key=lambda f: (f["filed"], f["accn"]))
    # the original report is the first filing made after the period ended
    orig = cands[0]
    later = [{"value": f["val"], "accn": f["accn"], "form": f["form"], "filed": f["filed"]}
             for f in cands[1:] if f["val"] != orig["val"]]
    return {"value": orig["val"], "fact": orig, "unit": unit, "tag": tag, "taxonomy": taxonomy,
            "label": node.get("label") or tag, "later": later}


def filing_doc_url(cik, accn, filings):
    for f in filings:
        if f["accessionNumber"] == accn:
            return f"{edgar.filing_base(cik, accn)}/{f['primaryDocument']}", f
    return edgar.filing_index_url(cik, accn), None
