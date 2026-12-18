"""SEC EDGAR: filing discovery, filing indexes and XBRL company facts."""
import datetime as dt

from .http import fetch_json, RetrievalError

ARCHIVES = "https://www.sec.gov/Archives/edgar/data"


def submissions(cik, live=False):
    """All filings (recent + older pages) as a list of dicts."""
    url = f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"
    data, meta = fetch_json(url, use_cache=not live, max_age_hours=None if not live else 0)
    out = _rows(data["filings"]["recent"])
    for f in data["filings"].get("files", []):
        if f.get("filingTo", "9999") >= "2021-06-01":
            older, _ = fetch_json("https://data.sec.gov/submissions/" + f["name"])
            out += _rows(older)
    return out, meta


def _rows(r):
    keys = ["accessionNumber", "filingDate", "reportDate", "acceptanceDateTime", "form", "items",
            "primaryDocument", "primaryDocDescription"]
    n = len(r["accessionNumber"])
    return [{k: r.get(k, [""] * n)[i] for k in keys} for i in range(n)]


def filing_base(cik, acc):
    return f"{ARCHIVES}/{int(cik)}/{acc.replace('-', '')}"


def filing_index_url(cik, acc):
    return f"{filing_base(cik, acc)}/{acc}-index.htm"


def filing_files(cik, acc):
    idx, _ = fetch_json(f"{filing_base(cik, acc)}/index.json")
    return [{"name": it["name"], "size": it.get("size"), "url": f"{filing_base(cik, acc)}/{it['name']}"}
            for it in idx["directory"]["item"]]


def company_facts(cik, live=False):
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json"
    return fetch_json(url, use_cache=not live, max_age_hours=None if not live else 0)


def find_periodic_report(filings, period_end):
    """10-Q / 10-K (or 40-F) whose report date equals the period end. Earliest original filing."""
    pe = period_end.isoformat()
    c = [f for f in filings if f["reportDate"] == pe and f["form"] in ("10-Q", "10-K", "40-F", "20-F")]
    c.sort(key=lambda f: f["filingDate"])
    return c[0] if c else None


def find_earnings_8k(filings, period_end, exclude=()):
    """Earnings-release 8-K (Item 2.02 with Item 9.01 exhibits) filed 2-75 days after period end.

    Several managers also file Item 2.02 8-Ks for intra-quarter operating
    updates; callers confirm the period from the exhibit text itself."""
    lo = period_end + dt.timedelta(days=2)
    hi = period_end + dt.timedelta(days=75)
    out = []
    for f in filings:
        if f["form"] not in ("8-K", "6-K"):
            continue
        d = dt.date.fromisoformat(f["filingDate"])
        if not (lo <= d <= hi) or f["accessionNumber"] in exclude:
            continue
        if f["form"] == "8-K" and "2.02" not in f["items"]:
            continue
        out.append(f)
    out.sort(key=lambda f: f["filingDate"])
    return out
