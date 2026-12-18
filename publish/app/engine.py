"""Extraction engine: one company, one cumulative period.

Produces raw observations with full source citations. Cumulative
derivation (standalone quarter -> cumulative) and validation happen in
model.py / validate.py because they need the neighbouring periods.
"""
import re

from . import edgar, xbrl
from .companies import COMPANIES
from .extract import find_metric
from .http import RetrievalError, now_iso
from .mappings import MAP
from .metrics import BY_ID, DATA_METRICS
from .periods import parse as parse_period
from .sources import load_doc, locate_release

SCALE = {"m": 1e6, "bn": 1e9, "ps": 1.0, "pct": 1.0}
UNIT_WORD = {1e3: "thousands", 1e6: "millions", 1e9: "billions", 1.0: ""}


class Context:
    """Per-run cache of filings and XBRL facts for each company."""

    def __init__(self, live=False, log=None):
        self.live = live
        self.log = log or (lambda *a, **k: None)
        self.filings = {}
        self.facts = {}
        self.docs_used = {}

    def get_filings(self, co):
        if co.ticker not in self.filings:
            self.filings[co.ticker], meta = edgar.submissions(co.cik, live=self.live)
            self.filings[co.ticker + ":meta"] = meta
        return self.filings[co.ticker]

    def get_facts(self, co):
        if co.ticker not in self.facts:
            self.facts[co.ticker], meta = xbrl.facts_for(co.cik, live=self.live)
            self.facts[co.ticker + ":meta"] = meta
        return self.facts[co.ticker]


def _fmt_raw(v, unit_word, ccy="$"):
    if unit_word == "":
        return f"{ccy}{v:,.2f}"
    return f"{ccy}{v:,.0f}" if abs(v) >= 100 else f"{ccy}{v:,.1f}"


def _period_text(period, kind, basis):
    if kind == "point":
        return period.describe_instant()
    if basis == "Q":
        e = period.end()
        return f"Three months ended {e:%B} {e.day}, {e.year} (standalone quarter)"
    return period.describe()


def extract_period(co, period, ctx):
    """Return dict with release, report, observations and misses."""
    out = {"company": co.ticker, "period": period.id, "obs": {}, "missing": {}, "documents": [],
           "checks": [], "started": now_iso()}
    if co.cik is None:
        raise ValueError("non-SEC company handled by its own extractor")
    filings = ctx.get_filings(co)
    report = edgar.find_periodic_report(filings, period.end(co.fye_month))
    release = locate_release(co, period, filings=filings)
    out["release"] = release
    out["report"] = None
    if report:
        out["report"] = {"form": report["form"], "filing_date": report["filingDate"],
                         "accession": report["accessionNumber"],
                         "url": f"{edgar.filing_base(co.cik, report['accessionNumber'])}/{report['primaryDocument']}",
                         "index_url": edgar.filing_index_url(co.cik, report["accessionNumber"]),
                         "title": f"{co.legal_name} Form {report['form']} for the period ended {period.end():%B %d, %Y}"}
        out["documents"].append({"role": "Periodic report (XBRL financial statements)", **out["report"]})
    if release:
        out["documents"].append({"role": "Earnings release", **release})
    facts = ctx.get_facts(co)
    fmeta = ctx.facts.get(co.ticker + ":meta") or {}
    if out["report"]:
        # the figures come from the SEC XBRL company-facts data for this filing
        for d in out["documents"]:
            if d["role"].startswith("Periodic report"):
                d.update({"retrieved_at": fmeta.get("retrieved_at"), "from_cache": fmeta.get("from_cache", True),
                          "via": "SEC XBRL company facts API (data.sec.gov)"})
    doc = None
    if release:
        doc = load_doc(release["url"], release["title"], live=ctx.live)
        for d in out["documents"]:
            if d["role"] == "Earnings release":
                d.update({"retrieved_at": doc.meta["retrieved_at"], "from_cache": doc.meta["from_cache"]})
        # entity check on the document itself
        if not any(re.search(p, doc.text()[:20000]) for p in co.entity_patterns):
            out["checks"].append(("Company identity", "fail", f"{co.legal_name} not named in {release['url']}"))
            doc = None
        else:
            out["checks"].append(("Company identity", "pass", f"Release names {co.legal_name}; SEC CIK {co.cik}"))
    ent = facts.get("entityName", "")
    if ent:
        ok = re.sub(r"[^a-z]", "", ent.lower())[:8] == re.sub(r"[^a-z]", "", co.legal_name.lower())[:8]
        out["checks"].append(("Company identity (XBRL)", "pass" if ok else "fail", f"XBRL entity: {ent}"))

    cmap = MAP.get(co.ticker, {})
    for m in DATA_METRICS:
        mp = cmap.get(m.id)
        if not mp or mp.get("blank"):
            out["missing"][m.id] = {"category": (mp or {}).get("category", "Not disclosed"),
                                    "reason": (mp or {}).get("blank") or
                                    "No comparable figure is disclosed by this company (see Metric Definitions)."}
            continue
        if mp.get("gaap_from") and period < parse_period(mp["gaap_from"]):
            out["missing"][m.id] = {"category": "Inconsistent metric definition",
                                    "reason": f"Consolidated GAAP figures before {parse_period(mp['gaap_from']).label} are not "
                                              "comparable (pre-reorganisation structure: BAM Ltd. held a minority interest in the "
                                              "asset management business and filed as a foreign private issuer); left blank by design."}
            continue
        reasons = []
        for rule in mp["rules"]:
            if rule["src"] == "xbrl":
                obs = _from_xbrl(co, period, m, rule, mp, facts, filings, ctx, reasons)
            else:
                if doc is None:
                    reasons.append("earnings release not located" if not release else "release failed identity check")
                    continue
                obs = _from_release(co, period, m, rule, mp, doc, release, reasons)
            if obs:
                out["obs"][m.id] = obs
                break
        if m.id not in out["obs"]:
            xbrl_only = all(r["src"] == "xbrl" for r in mp["rules"])
            if any(r["src"] == "xbrl" for r in mp["rules"]) and not out["report"] and release:
                out["missing"][m.id] = {"category": "Awaiting filing",
                                        "reason": f"The earnings release is out, but this figure comes from the {('10-K' if period.kind == 'FY' else '10-Q')} "
                                                  "financial statements, which have not been filed yet. Run the update again for this "
                                                  "period once the filing is on SEC EDGAR (usually within a few weeks)."}
                continue
            if xbrl_only and out["report"]:
                cat = "Unable to verify"
                reasons.append(f"value not available in SEC XBRL company facts for this exact period although the "
                               f"{out['report']['form']} was filed (possibly tagged with a dimension or a company-specific element)")
            elif any("values vs" in r or "column" in r for r in reasons):
                cat = "Unable to verify"
            else:
                cat = "Not disclosed"
            out["missing"][m.id] = {"category": cat, "reason": "; ".join(dict.fromkeys(reasons))[:600]}
    out["finished"] = now_iso()
    return out


def _from_xbrl(co, period, m, rule, mp, facts, filings, ctx, reasons):
    for tag in rule["tags"]:
        r = xbrl.get(facts, tag, period, m.kind, co.fye_month)
        if not r:
            reasons.append(f"XBRL us-gaap:{tag} not reported for {period.label}")
            continue
        f = r["fact"]
        if r["unit"] not in ("USD", "USD/shares"):
            reasons.append(f"XBRL {tag} unit {r['unit']} is not USD")
            continue
        url, filing = xbrl.filing_doc_url(co.cik, f["accn"], filings)
        val = r["value"] / SCALE[m.unit]
        form = f.get("form")
        title = f"{co.legal_name} Form {form} for the period ended {period.end():%B %d, %Y}"
        stmt = {"E": "Consolidated Statements of Financial Condition / Balance Sheet",
                "F": "Consolidated Statements of Cash Flows"}.get(m.section, "Consolidated Statements of Operations")
        raw = r["value"]
        obs = {"value": val, "basis": "POINT" if m.kind == "point" else ("FY" if period.kind == "FY" else "YTD"),
               "status": "reported", "method": "Directly reported (XBRL)",
               "source": {"type": "xbrl", "title": title, "form": form, "filed": f["filed"], "accession": f["accn"],
                          "url": url, "index_url": edgar.filing_index_url(co.cik, f["accn"]),
                          "section": stmt, "page": None,
                          "label": mp.get("name"), "xbrl": f"us-gaap:{tag}", "xbrl_label": r["label"],
                          "raw": (f"${raw:,.2f} per share" if m.unit == "ps" else f"${raw:,.0f}"),
                          "unit": "USD per share" if m.unit == "ps" else "USD",
                          "period_text": _period_text(period, m.kind, "YTD"),
                          "fact_period": (f.get("start", "") + " to " if f.get("start") else "instant ") + f["end"]},
               "later": r["later"]}
        if m.id == "cf_dividends" and val < 0:
            obs["value"] = -val
        return obs
    return None


def _from_release(co, period, m, rule, mp, doc, release, reasons):
    spec = {**rule, "_doc_period": period}
    kind = "point" if m.kind == "point" else "flow"
    hit, rs = find_metric(doc, spec, period, kind)
    if not hit:
        reasons += [f"release: {x}" for x in rs[:3]]
        return None
    if m.kind == "ratio":
        if not hit.raw.strip().endswith("%"):
            reasons.append("release: ratio value is not printed as a percentage")
            return None
        val = hit.value / 100.0
    else:
        val = hit.value / SCALE[m.unit] if not rule.get("per_share") else hit.value
    unit_word = hit.unit if hit.unit != "ones" else ""
    loc = (f"Page {hit.page} of {doc.n_pages}" if hit.page else None)
    section = None
    if not hit.page:
        section = "Earnings release exhibit (HTML, no page breaks); table row shown below"
    obs = {"value": val, "basis": "POINT" if kind == "point" else hit.basis, "status": "reported",
           "method": "Directly reported" if hit.basis != "Q" else "Standalone quarter reported (cumulative derived)",
           "source": {"type": "release", "title": release["title"], "form": release["form"],
                      "filed": release["filing_date"], "accession": release["accession"],
                      "url": release["url"], "index_url": release["index_url"], "page": loc, "section": section,
                      "label": hit.label, "mapped_name": mp.get("name"),
                      "raw": hit.raw, "unit": ("percent" if m.kind == "ratio" else
                                               (f"USD {unit_word}".strip() if unit_word else "USD per share")),
                      "column": repr(hit.col), "columns": [repr(c) for c in hit.columns], "header": hit.header,
                      "snippet": hit.snippet[:240],
                      "period_text": _period_text(period, m.kind, hit.basis)},
           "warnings": hit.warnings}
    if hit.q_value is not None and m.kind != "ratio":
        obs["q_value"] = hit.q_value / SCALE[m.unit] if not rule.get("per_share") else hit.q_value
    return obs
