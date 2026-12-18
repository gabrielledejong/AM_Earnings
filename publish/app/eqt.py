"""EQT AB (Nasdaq Stockholm) – semiannual IFRS reporting in EUR.

Sources: Half-year Report and Year-end Report PDFs on eqtgroup.com.
The summary income statement shows, for each period, three columns:
adjusted | items affecting comparability | IFRS reported. The IFRS
reported figure (last value of the current-period group) is used for the
income statement rows; the Key financials page supplies management fees,
adjusted net income and FAUM; the key cash flow / balance sheet page
supplies cash, total assets, total liabilities and operating cash flow.

Q1 and Q3 announcements present FAUM only as chart graphics, so Q1 and 9M
columns are left blank (not interpolated).
"""
import datetime as dt
import re

from .docmodel import TOKEN_RE, parse_num
from .http import fetch, now_iso
from .periods import Period
from .sources import load_doc

REPORTS_PAGE = "https://eqtgroup.com/shareholders/reports-and-presentations"
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"

# metric -> (finder key, label regex, sign, unit, mapped name)
STMT = {
    "is_revenue": ("is", r"^Total revenue", 1, "m", "Total revenue"),
    "is_comp": ("is", r"^Personnel expenses", -1, "m", "Personnel expenses"),
    "is_expenses": ("is", r"^Tot[ao]l oper[ao]ting expenses", -1, "m", "Total operating expenses"),
    "is_pretax": ("is", r"^Profit before income (?:tax|lox)(?: \(EBT\))?", 1, "m", "Profit before income tax (EBT)"),
    "is_tax": ("is", r"^Income taxes", -1, "m", "Income taxes"),
    "is_ni": ("is", r"^Net income(?= -?\d)", 1, "m", "Net income"),
    "is_ni_common": ("is_owner", r"^-?\s?Owners of the parent company", 1, "m", "Net income attributable to owners of the parent company"),
    "is_eps": ("is_eps", r"^after dilution", 1, "ps", "Earnings per share, after dilution"),
    "alt_mgmt_fees": ("is", r"^Management fees?(?= -?\d)", 1, "m", "Management fees"),
    "bs_assets": ("bs", r"Total assets(?= -?\d)", 1, "m", "Total assets"),
    "bs_equity": ("bs", r"Total equity attributable to (?:owners|shareholders) of the parent(?: company)?(?= -?\d)", 1, "m",
                  "Total equity attributable to owners of the parent company"),
    "bs_liabilities": ("bs", r"Total liabilities(?! and)(?= -?\d)", 1, "m", "Total liabilities"),
    "bs_cash": ("cf", r"^Cash and cash equivalents at the end of (?:the )?period", 1, "m", "Cash and cash equivalents at the end of the period"),
    "cf_cfo": ("cf", r"^Net cash from(?: \(\+\))?(?: / used in \(-\))? operating activities", 1, "m", "Net cash from operating activities"),
    "alt_de": ("apm", r"^Adjusted net income(?: for the period)?(?: from continuing(?: operations)?)?(?:, ?(?:EUR|€) ?m)?(?= -?\d)", 1, "m", "Adjusted net income"),
}
POINT = {"aum_fee", "aum_total", "bs_cash", "bs_assets", "bs_liabilities"}

NAMES = {k: v[4] for k, v in STMT.items()}
NAMES.update({"aum_fee": "FAUM (fee-generating assets under management)", "aum_total": "Total AUM",
              "aum_inflows": "Gross inflows"})

NOT_DISCLOSED = {
    "alt_fre": "EQT does not report fee-related earnings; its fee-related profitability measure is fee-related EBITDA, "
               "which is defined differently (before depreciation and amortisation).",
    "cf_dividends": "Dividends paid are not shown as a separate line in the condensed cash flow statement "
                    "(included within net cash from financing activities).",
    "alt_fre_margin": "EQT does not report fee-related earnings or an FRE margin (it reports fee-related EBITDA margin, "
                      "which is defined before depreciation and amortisation and is not equivalent).",
    "alt_perf_realized": "EQT recognises carried interest revenue under IFRS 15 when it is highly probable that no significant "
                         "reversal will occur; a realized (cash) carried interest figure comparable to US peers' realized "
                         "performance revenues is not presented in the income statement or key figures.",
    "cap_dry_powder": "Not extracted: EQT's Half-year and Year-end Reports do not present a total dry powder figure in the "
                      "statements or key figures tables parsed by this application, so no verified value is available.",
    "cap_deployed": "Not extracted: EQT does not present a group-level capital deployed total in the statements or key "
                    "figures tables parsed by this application, so no verified value is available.",
}
PAGE_NAMES = {"is": "consolidated income statement", "is_owner": "consolidated income statement",
              "is_eps": "consolidated income statement", "bs": "consolidated balance sheet",
              "cf": "consolidated cash flow statement", "apm": "alternative performance measures reconciliation"}


def list_reports(live=False):
    """Parse the reports page data: event title -> {date, files{label: url}, report_url}.

    Each event (e.g. "Half-year Report 2026") carries its publication date and
    attachments (report, presentation, transcript). The report itself is the
    attachment whose label equals the event title."""
    html, meta = fetch(REPORTS_PAGE, use_cache=True, max_age_hours=(0 if live else None))
    s = html.replace('\\"', '"')
    events = {}
    chunks = s.split('{"date":"')[1:]
    for ch in chunks:
        date = ch[:10]
        files = re.findall(r'"_type":"fileAttachment","file":\{"asset":\{"_ref":"[^"]+"\}\},"fileUrl":"([^"]+\.pdf)","label":"([^"]+)"', ch)
        titles = re.findall(r'"title":"([^"]{3,90})"\}', ch)
        if not files or not titles:
            continue
        title = titles[-1].replace("\\u0026", "&")
        fmap = {}
        for url, label in files:
            fmap.setdefault(label.replace("\\u0026", "&"), url)
        report = next((u for lab, u in fmap.items() if lab.strip().lower() == title.strip().lower()), None)
        if title not in events:
            events[title] = {"date": date, "files": fmap, "report_url": report or files[0][0]}
    return events, meta


def _find(events, period):
    fy = period.fy
    pats = {"H1": rf"^half-year report {fy}$", "FY": rf"year-end report {fy}$",
            "Q1": rf"^q1 announcement {fy}$", "9M": rf"^q3 announcement {fy}$"}
    for title, ev in events.items():
        if re.search(pats[period.kind], title.strip().lower()):
            return title, ev
    return None, None


def _pub_date(doc):
    text = " ".join(" ".join(p) for p in doc.pages[:2])
    m = re.search(rf"\b(\d{{1,2}}) ({MONTHS}) (20\d\d)\b", text)
    if not m:
        return None
    return dt.datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%d %B %Y").date().isoformat()


def _page(doc, must):
    for i, pg in enumerate(doc.pages):
        t = "\n".join(pg)
        if all(re.search(x, t, re.M) for x in must):
            return i
    return None


def _run(line, label_re):
    m = re.search(label_re, line)
    if not m:
        return None, None
    toks = line[m.end():].split()
    run = []
    for t in toks:
        if TOKEN_RE.match(t):
            run.append(t)
        else:
            break
    return m, run


def latest_eqt_period(co, ctx):
    docs, _ = list_reports(live=ctx.live)
    best = None
    for title in docs:
        t = title.lower().strip().replace("eqt ab's ", "")
        m = re.search(r"(half-year report|year-end report) (20\d\d)$", t)
        if m:
            p = Period(int(m.group(2)), 1 if "half" in m.group(1) else 3)
            best = p if best is None or p > best else best
    return best


def extract_period_eqt(co, period, ctx, live=False, emit=None):
    events, meta = list_reports(live=live)
    out = {"company": co.ticker, "period": period.id, "obs": {}, "missing": {}, "documents": [], "checks": [],
           "release": None, "report": None, "started": now_iso()}
    title, ev = _find(events, period)
    url = ev["report_url"] if ev else None
    if period.kind in ("Q1", "9M"):
        out["semiannual_gap"] = ("EQT AB reports financial statements semiannually. The "
                                 f"{'Q1' if period.kind == 'Q1' else 'Q3'} announcement presents FAUM only in chart "
                                 "graphics, so no figure is extracted and nothing is interpolated.")
        if url:
            doc = load_doc(url, f"EQT AB {title}", live=live)
            out["documents"].append({"role": "Quarterly announcement (reviewed)", "title": f"EQT AB {title}",
                                     "form": "Company report (PDF)", "url": url, "filing_date": ev["date"],
                                     "retrieved_at": doc.meta["retrieved_at"], "from_cache": doc.meta["from_cache"]})
            out["publication_date"] = ev["date"]
        return out
    if not url:
        out["missing"] = {s[0]: {"category": "Missing source document",
                                 "reason": f"No {'Half-year' if period.kind == 'H1' else 'Year-end'} Report {period.fy} listed on {REPORTS_PAGE}"}
                          for s in SPECS}
        return out
    doc = load_doc(url, f"EQT AB {title}", live=live)
    pub = ev["date"]
    out["publication_date"] = pub
    full_title = f"EQT AB {title}" if not title.startswith("EQT") else title
    out["documents"].append({"role": ("Half-year Report" if period.kind == "H1" else "Year-end Report") + " (PDF)",
                             "title": full_title, "form": "Company report (PDF)", "url": url, "filing_date": pub,
                             "retrieved_at": doc.meta["retrieved_at"], "from_cache": doc.meta["from_cache"]})
    text = doc.text()
    ok_entity = re.search(r"EQT\s*AB", text) is not None
    out["checks"].append(("Company identity", "pass" if ok_entity else "fail",
                          "Document names EQT AB (publ), Nasdaq Stockholm – not EQT Corporation (NYSE: EQT)."))
    out["checks"].append(("Currency verification", "pass" if re.search(r"EURm|EUR m|€", text) else "fail",
                          "Figures stated in EUR (EURm / EURbn)."))
    found = _statements(doc, period)
    for chk in found["checks"]:
        out["checks"].append(chk)
    for mid, (key, lab, sign, unit, name) in STMT.items():
        r = _stmt_value(doc, found, key, lab, period)
        if mid == "bs_assets" and r.get("value") is None and found.get("bs") is not None:
            r2 = _stmt_value(doc, found, "bs", r"Total equity and liabilities(?= -?\d)", period)
            if r2.get("value") is not None:
                r2["column"] += "; balance sheet total (total assets = total equity and liabilities); the assets side of this page has no machine-readable text"
                r = r2
        if mid == "alt_mgmt_fees" and r.get("value") is None:
            r2 = _kpi_mgmt_fees(doc, found)
            if r2.get("value") is not None:
                r = r2
        if r.get("value") is None:
            out["missing"][mid] = {"category": r.get("category", "Not disclosed"),
                                   "reason": r["reason"].format(doc=full_title)}
            continue
        _add(out, mid, r["value"] * sign, r["raw"], r["label"], r["page"], r["line"], r["column"], unit, sign,
             period, full_title, url, pub, doc,
             prior=(r["prior"] * sign if r.get("prior") is not None and mid not in POINT else None))
    for mid, r in _aum(doc, found, period).items():
        if r.get("value") is None:
            out["missing"][mid] = {"category": r.get("category", "Not disclosed"), "reason": r["reason"].format(doc=full_title)}
        else:
            _add(out, mid, r["value"], r["raw"], r["label"], r["page"], r["line"], r["column"], "bn", 1,
                 period, full_title, url, pub, doc, note=r.get("note"))
    for mid, reason in NOT_DISCLOSED.items():
        out["missing"].setdefault(mid, {"category": "Inconsistent metric definition" if mid in ("bs_equity", "alt_fre", "alt_fre_margin", "alt_perf_realized")
                                        else "Not disclosed", "reason": reason})
    out["finished"] = now_iso()
    return out


# ---------------------------------------------------------------------------
NUM = r"-?[\d,]+(?:\.\d+)?"


def _norm_header(h):
    h = re.sub(r"\bH[l1I]\s?(\d{4})", r"H1 \1", h)
    return h


def _header_ok(header, period):
    """True if the column header names the current period before the comparative one."""
    h = _norm_header(header)
    if period.kind == "H1":
        a, b = h.find(f"H1 {period.fy}"), h.find(f"H1 {period.fy - 1}")
        return a >= 0 and (b < 0 or a < b)
    h2 = re.sub(r"H[12]\s?\d{4}", " ", h)
    return re.search(rf"\b{period.fy}\s+(?:restated\s+)?{period.fy - 1}\b", h2) is not None


def _statements(doc, period):
    """Locate the IFRS statements: income statement, balance sheet, cash flow, APM page."""
    res = {"checks": [], "is": None, "bs": None, "cf": None, "apm_from": None, "header": None}
    for i, pg in enumerate(doc.pages):
        t = "\n".join(pg)
        if (re.search(r"(?m)^Personnel expenses", t) and re.search(r"(?m)^Total revenue", t)
                and re.search(r"(?m)^(EURm|€m) Note", t)):
            res["is"] = i
            res["header"] = next(ln for ln in pg if re.match(r"(EURm|€m) Note", ln))
            break
    if res["is"] is None:
        return res
    ok = _header_ok(res["header"], period)
    res["checks"].append(("Reporting period verification", "pass" if ok else "fail",
                          f"Income statement (page {res['is'] + 1}) column header '{res['header'][:60]}' lists the "
                          f"current period before the comparative period."))
    if not ok:
        res["is"] = None
        return res
    res["kind"] = period.kind
    res["ncols"] = 4 if period.kind == "FY" else 2
    res["idx"] = 2 if period.kind == "FY" else 0
    for i in range(res["is"] + 1, min(res["is"] + 6, doc.n_pages)):
        t = "\n".join(doc.pages[i])
        if res["bs"] is None and re.search(r"Total liabilities(?! and) -?\d", t) and \
                re.search(r"Total assets -?\d|Total equity and liabilities -?\d", t):
            res["bs"] = i
        if res["cf"] is None and re.search(r"(?m)^Net cash from.{0,20}operating activities", t) and \
                re.search(r"(?m)^Cash and cash equivalents at the end", t):
            res["cf"] = i
    res["apm_from"] = res["is"] + 1
    return res


def _num_run(text):
    run = []
    for t in text.split():
        if re.fullmatch(NUM, t) or t in ("-", "–"):
            run.append(t)
        else:
            break
    return run


def _stmt_value(doc, f, key, lab, period):
    if f.get("is") is None:
        return {"category": "Unable to verify", "reason": "Could not locate and verify the consolidated income statement in {doc}."}
    if key in ("is", "is_owner", "is_eps"):
        pi = f["is"]
    elif key == "apm":
        pi = None
    else:
        pi = f.get(key)
    if key != "apm" and pi is None:
        return {"category": "Unable to verify", "reason": f"Could not locate the {PAGE_NAMES[key]} in {{doc}}."}
    pages = [pi] if key != "apm" else list(range(f["apm_from"], doc.n_pages))
    for pj in pages:
        lines = doc.pages[pj]
        start = 0
        if key == "is_owner":
            ni = next((k for k, ln in enumerate(lines) if re.match(r"Net income(?= -?\d)", ln)), None)
            if ni is None:
                break
            start = ni + 1
        if key == "is_eps":
            e = next((k for k, ln in enumerate(lines) if re.match(r"Earnings per share", ln)), None)
            start = e + 1 if e is not None else 0  # heading sometimes lost in the text layer
        for li in range(start, len(lines)):
            ln = lines[li]
            if key == "is_owner" and re.match(r"Earnings per share", ln):
                break
            m = re.search(lab, ln)
            if not m:
                continue
            run = _num_run(ln[m.end():])
            ncols = 4 if period.kind == "FY" else 2
            idx = 2 if period.kind == "FY" else 0
            if key == "bs" or key == "cf":
                ncols, idx = 2, 0
            if len(run) == ncols + 1 and re.fullmatch(r"\d{1,2}", run[0]):
                run = run[1:]  # leading note reference
            if key == "is_eps":
                run = [r for r in run if "." in r]
            if len(run) < ncols:
                if key == "apm":
                    continue
                return {"category": "Unable to verify",
                        "reason": f"'{m.group(0).strip()}' found on page {pj + 1} of {{doc}} but {len(run)} value(s) "
                                  f"shown where {ncols} columns are expected; column alignment not verifiable."}
            raw = run[idx]
            v = parse_num(raw)
            if v is None:
                return {"category": "Not disclosed", "reason": f"'{m.group(0).strip()}' shown as '{raw}' on page {pj + 1} of {{doc}}."}
            col = {("FY", 2): f"Full year {period.fy} (third of four columns: H2 {period.fy}, H2 {period.fy - 1}, {period.fy}, {period.fy - 1})",
                   ("H1", 0): f"H1 {period.fy} (first of two columns: H1 {period.fy}, H1 {period.fy - 1})"}.get(
                (period.kind, idx), f"Current period (first column; comparative {period.fy - 1 if period.kind == 'FY' else 'prior year-end'} second)")
            pv = parse_num(run[idx + 1]) if len(run) > idx + 1 and key not in ("bs",) else None
            return {"value": v, "raw": raw, "label": m.group(0).strip(), "page": pj, "line": ln, "column": col,
                    "prior": pv}
    return {"category": "Not disclosed",
            "reason": f"Line not presented in the {PAGE_NAMES[key]} of {{doc}}."}


def _kpi_mgmt_fees(doc, f):
    """Fallback: Key figures page 'Management fees' (first value = current period)."""
    lim = f.get("is") or doc.n_pages
    for i in range(0, lim):
        pg = doc.pages[i]
        if not any(re.match(r"Key [Ff]igures|Key financials", ln) for ln in pg[:3]):
            continue
        for ln in pg:
            m = re.match(r"Management fees?(?: \(EURm\))?(?= -?\d)", ln)
            if m:
                run = _num_run(ln[m.end():])
                if f.get("kind") == "FY":
                    if len(run) >= 4:
                        return {"value": parse_num(run[2]), "raw": run[2], "label": m.group(0), "page": i, "line": ln,
                                "column": "Full year (third of four columns: H2, H2 prior, full year, prior full year) of the Key figures table"}
                elif run:
                    return {"value": parse_num(run[0]), "raw": run[0], "label": m.group(0), "page": i, "line": ln,
                            "column": "Current period (first column of the Key figures table)"}
    return {}


def _aum(doc, f, period):
    out = {}
    lim = f.get("is") or min(14, doc.n_pages)
    end_txt = ("30 June " if period.kind == "H1" else "31 December ") + str(period.fy)
    # 1) Key figures table: "FAUM (end of period)" with one-decimal values (group level)
    for i in range(0, lim):
        for ln in doc.pages[i]:
            m = re.match(r"FAUM \(end of period\)", ln)
            if m:
                run = _num_run(ln[m.end():])
                if run and re.fullmatch(r"\d+\.\d", run[0]):
                    out["aum_fee"] = {"value": parse_num(run[0]), "raw": run[0], "label": m.group(0), "page": i,
                                      "line": ln, "column": f"End of period ({end_txt}), first column of the Key figures table"}
                    break
        if "aum_fee" in out:
            break
    text_pages = [(i, " ".join(doc.pages[i])) for i in range(0, lim)]
    # 2) Group-level summary sentences (always next to the Total AUM statement)
    ccy = r"(?:EUR ?|€ ?)"
    for i, t in text_pages:
        ta = re.search(rf"Total AUM\d? was {ccy}(\d[\d.,]*) ?bn", t)
        if not ta:
            continue
        win = t[max(0, ta.start() - 450): ta.end() + 300]
        if "aum_total" not in out:
            out["aum_total"] = {"value": parse_num(ta.group(1)), "raw": ta.group(0), "label": "Total AUM", "page": i,
                                "line": t[max(0, ta.start() - 60): ta.end() + 20],
                                "column": f"End of period ({end_txt}); narrative figure rounded to EUR bn",
                                "note": "Rounded to the nearest EUR billion in the report narrative."}
        fm = re.search(rf"FAUM (?:increased to|decreased to|amounted to|was) {ccy}(\d[\d.,]*) ?bn", win)
        if fm and "aum_fee" not in out:
            out["aum_fee"] = {"value": parse_num(fm.group(1)), "raw": fm.group(0), "label": "FAUM", "page": i,
                              "line": win[max(0, fm.start() - 40 - 0): fm.end() + 20],
                              "column": f"End of period ({end_txt}); narrative figure rounded to EUR bn",
                              "note": "Rounded to the nearest EUR billion in the report narrative."}
        gm = re.search(rf"Gross inflows (?:amounted to|were|of) {ccy}(\d[\d.,]*) ?bn", win)
        if gm and "aum_inflows" not in out:
            out["aum_inflows"] = {"value": parse_num(gm.group(1)), "raw": gm.group(0), "label": "Gross inflows", "page": i,
                                  "line": win[max(0, gm.start() - 40): gm.end() + 30],
                                  "column": f"{period.describe()}; narrative figure",
                                  "note": "Narrative figure as stated (EUR bn, typically rounded)."}
        break
    # 3) H1 2022 and earlier: the table is titled "AUM by segment" (the measure was renamed FAUM later)
    if "aum_fee" not in out:
        for i in range(0, lim):
            pg = doc.pages[i]
            if not any("AUM by segment" in ln for ln in pg):
                continue
            for ln in pg:
                m = re.match(rf"At {end_txt}", ln)
                if m:
                    run = _num_run(ln[m.end():])
                    if len(run) >= 3:
                        out["aum_fee"] = {"value": parse_num(run[2]), "raw": run[2], "label": f"AUM by segment – Total, At {end_txt}",
                                          "page": i, "line": ln, "column": "Total column (Private Capital + Real Assets)",
                                          "note": "This report labels fee-generating AUM as 'AUM'; EQT renamed the measure FAUM from H2 2022."}
                        break
            if "aum_fee" in out:
                break
    for mid in ("aum_fee", "aum_total", "aum_inflows"):
        out.setdefault(mid, {"category": "Not disclosed",
                             "reason": {"aum_fee": "No group-level FAUM figure found in the text of {doc} (chart graphics are not read).",
                                        "aum_total": "No group-level Total AUM figure is stated in the text of {doc} (shown only in chart graphics).",
                                        "aum_inflows": "No group-level gross inflows figure is stated next to the AUM summary in {doc}; segment-level or chart-only figures are not summed."}[mid]})
    return out


def _add(out, mid, val, raw, label, page, line, column, unit, sign, period, full_title, url, pub, doc, note=None, prior=None):
    point = mid in POINT
    out["obs"][mid] = {
        "value": val, "basis": "POINT" if point else ("FY" if period.kind == "FY" else "YTD"),
        "status": "reported", "method": "Directly reported",
        "source": {"type": "pdf", "title": full_title, "form": "Company report (PDF)", "filed": pub,
                   "url": url, "page": f"Page {page + 1} of {doc.n_pages}", "label": label,
                   "mapped_name": NAMES[mid],
                   "raw": raw + (" (shown as an expense, sign reversed)" if sign < 0 else ""),
                   "unit": {"bn": "EUR billions", "ps": "EUR per share"}.get(unit, "EUR millions"),
                   "column": column, "snippet": line[:220],
                   "period_text": period.describe_instant() if point else period.describe(),
                   "note": note},
        "warnings": [], "prior_value": prior}


COMPARABILITY = {
    "is_revenue": "IFRS consolidated income statement (EUR). Includes carried interest and investment income.",
    "is_comp": "IFRS personnel expenses; excludes acquisition-related personnel expenses shown on a separate line in some years.",
    "is_ni_common": "Net income attributable to owners of the parent company (IFRS).",
    "is_eps": "Earnings per share after dilution (IFRS), EUR.",
    "alt_mgmt_fees": "IFRS management fees from the consolidated income statement.",
    "alt_de": "EQT's Adjusted net income (alternative performance measure): net income adjusted for items affecting "
              "comparability and revenue adjustments. Includes carried interest; definitions of the US peers' distributable earnings measures differ.",
    "aum_fee": "FAUM (fee-generating AUM). H1 2022 report labels the same measure 'AUM'. Where the Key figures table is not "
               "machine-readable the narrative figure (rounded to EUR bn) is used and noted.",
    "aum_total": "Total AUM from the report narrative, rounded to the nearest EUR billion. Not stated in text before H1 2023.",
    "aum_inflows": "Gross inflows from the report narrative (EUR bn, as stated). Only where stated next to the group AUM summary.",
    "bs_assets": "Consolidated balance sheet total.",
    "bs_equity": "Total equity attributable to owners of the parent company.",
    "cf_cfo": "Condensed consolidated cash flow statement, cumulative for the half-year / full year.",
}


def eqt_mapping():
    """Company mapping entries for the Metric Definitions sheet and the web view."""
    out = {}
    for mid, (key, lab, sign, unit, name) in STMT.items():
        out[mid] = {"rules": [{"src": "pdf", "src_text": f"Half-year / Year-end Report PDF – {PAGE_NAMES[key]}"}],
                    "name": name + (" (key figures table where not on the income statement)" if mid == "alt_mgmt_fees" else ""),
                    "comparability": COMPARABILITY.get(mid, "IFRS, EUR.")}
    for mid in ("aum_fee", "aum_total", "aum_inflows"):
        out[mid] = {"rules": [{"src": "pdf", "src_text": "Half-year / Year-end Report PDF – Key figures table / operational highlights text"}],
                    "name": NAMES[mid], "comparability": COMPARABILITY[mid]}
    for mid, reason in NOT_DISCLOSED.items():
        out[mid] = {"blank": reason, "name": "n/a – see reason",
                    "category": "Inconsistent metric definition" if mid in ("alt_fre", "alt_fre_margin", "alt_perf_realized") else "Not disclosed"}
    return out
