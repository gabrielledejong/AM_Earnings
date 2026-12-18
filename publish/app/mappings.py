"""Company-specific metric mapping.

For each standardised metric: ordered source rules plus the company's
original metric name, definition differences and comparability notes.
Rule types:
  {"src": "xbrl", "tags": [...]}                       SEC XBRL company facts
  {"src": "release", "label": regex, ...}              earnings release exhibit
      unit       default unit if the document does not state it
      after      regex of a line/text that must precede the label on the page
      fixed_cols column layout when headers are segment names, e.g.
                 ["x","x","x","x","Q","x","x","x","x","LTM"]
"""

X = lambda *tags: {"src": "xbrl", "tags": list(tags)}


def R(label, unit=None, **kw):
    return {"src": "release", "label": label, "unit": unit, **kw}


# business-line sentences ("Within private equity, we raised ...") are not the group total
BAM_SEGMENT = r"(?i)\b(?:within|in) (?:our )?(?:infrastructure|private equity|real estate|credit|renewable|energy|transition|insurance|wealth)"

MAP = {
    # ------------------------------------------------------------------ Blackstone
    "BX": {
        "alt_fre_margin": {"blank": "Blackstone defines FRE margin in its earnings release (Fee Related Earnings / Fee Related Revenues) but does not print the ratio for the period, so no company-reported value exists. It is not recalculated because Fee Related Revenues is not presented as a single line.", "category": "Not disclosed", "name": "n/a – see reason"},
        "alt_perf_realized": {"rules": [R(r"^Realized Performance Revenues(?= [\d(])", "thousands")], "name": "Realized Performance Revenues (Total Segments)",
                              "comparability": "Gross, before Realized Performance Compensation. Excludes realized principal investment income (which Blackstone includes in Net Realizations)."},
        "cap_dry_powder": {"rules": [{"src": "release", "sentence": r"Total Dry Powder.{0,3}\)?(?: available for (?:future )?investments?)? (?:of|reached(?: a record)?|was|totaled) \$(?P<v>[\d,.]+) (?P<u>billion)"}],
                           "name": "Total Dry Powder", "comparability": "Undrawn capital available for investment, including side-by-side commitments."},
        "cap_deployed": {"rules": [{"src": "release", "basis": "Q", "sentence": r"(?:^|§ )Deployed \$(?P<v>[\d,.]+) (?P<u>billion) in the quarter(?: and \$(?P<ltm>[\d,.]+) billion over the LTM)?"}],
                         "name": "Capital Deployed", "comparability": "Stated to one decimal place in billions for the quarter (and LTM). H1 and 9M are calculated from standalone quarters."},
        "is_revenue": {"rules": [X("Revenues")], "name": "Total Revenues"},
        "is_comp": {"rules": [X("LaborAndRelatedExpense")], "name": "Total Compensation and Benefits"},
        "is_expenses": {"rules": [X("CostsAndExpenses")], "name": "Total Expenses"},
        "is_pretax": {"rules": [X("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest")],
                      "name": "Income Before Provision for Taxes"},
        "is_tax": {"rules": [X("IncomeTaxExpenseBenefit")], "name": "Provision for Taxes"},
        "is_ni": {"rules": [X("ProfitLoss")], "name": "Net Income"},
        "is_ni_common": {"rules": [X("NetIncomeLoss")], "name": "Net Income Attributable to Blackstone Inc."},
        "is_eps": {"rules": [X("EarningsPerShareDiluted")], "name": "Net Income Per Share of Common Stock - Diluted"},
        "aum_total": {"rules": [R(r"^Total Assets Under Management(?= \$)", "thousands")],
                      "name": "Total Assets Under Management"},
        "aum_fee": {"rules": [R(r"^Fee-Earning Assets Under Management(?= \$)", "thousands")],
                    "name": "Fee-Earning Assets Under Management",
                    "comparability": "Fee-Earning AUM: AUM on which management fees or performance revenues are earned."},
        "aum_inflows": {"rules": [R(r"^Inflows(?= [\d(])", "millions", after=r"^Total AUM Rollforward",
                                    fixed_cols=["x", "x", "x", "x", "Q", "x", "x", "x", "x", "LTM"])],
                        "name": "Inflows (Total AUM Rollforward)",
                        "comparability": "Blackstone inflows include capital raised, recallable capital, purchases and acquisitions. "
                                         "Reported for the quarter and LTM; H1 and 9M are calculated from standalone quarters."},
        "alt_mgmt_fees": {"rules": [R(r"^Total Management and Advisory Fees, Net(?= [\$\d])", "thousands")],
                          "name": "Total Management and Advisory Fees, Net (segment)"},
        "alt_fre": {"rules": [R(r"^Fee Related Earnings(?= \$)", "thousands")], "name": "Fee Related Earnings"},
        "alt_de": {"rules": [R(r"^Distributable Earnings(?= \$)", "thousands")], "name": "Distributable Earnings"},
        "bs_cash": {"rules": [X("CashAndCashEquivalentsAtCarryingValue")], "name": "Cash and Cash Equivalents"},
        "bs_assets": {"rules": [X("Assets")], "name": "Total Assets"},
        "bs_liabilities": {"rules": [X("Liabilities")], "name": "Total Liabilities"},
        "bs_equity": {"rules": [X("StockholdersEquity")], "name": "Total Blackstone Inc. Stockholders' Equity"},
        "cf_cfo": {"rules": [X("NetCashProvidedByUsedInOperatingActivities")], "name": "Net Cash Provided by Operating Activities"},
        "cf_dividends": {"blank": "Blackstone's cash flow statement reports a single line, 'Dividends/Distributions to Stockholders and Unitholders', which includes distributions to Blackstone Holdings partnership unitholders (non-controlling interests). Dividends to common stockholders alone are not presented, so the row is left blank rather than substituted.", "category": "Inconsistent metric definition", "name": "n/a – see reason"},
    },
    # ------------------------------------------------------------------ KKR
    "KKR": {
        "alt_fre_margin": {"blank": "KKR shows its FRE margin only as an LTM figure inside a chart graphic on the Fee Related Earnings slide; the value is not printed in a labelled table for the cumulative period and cannot be tied to a single period reliably, so it is left blank.", "category": "Unable to verify", "name": "n/a – see reason"},
        "alt_perf_realized": {"rules": [R(r"(?<=[\d)] )Realized Performance Income(?= [\d,]{5,} )", "thousands", after=r"Fee Related Earnings \$")],
                              "name": "Realized Performance Income (Asset Management segment)",
                              "comparability": "Gross, before Realized Performance Income Compensation. From 2Q'26 KKR reports certain realized performance fees within Fee Related Performance Revenues instead (definition change)."},
        "cap_dry_powder": {"rules": [R(r"(?<=[\d)] )Uncalled Commitments(?= \$)", "thousands", after=r"Fee Related Earnings \$"),
                                     {"src": "release", "sentence": r"Uncalled Commitments of \$(?P<v>[\d,.]+) (?P<u>billion)"}],
                           "name": "Uncalled Commitments", "comparability": "Uncalled commitments to KKR investment vehicles (KKR's 'dry powder'). Table value from 2024; rounded highlight sentence for 2022-2023."},
        "cap_deployed": {"rules": [R(r"(?<=[\d)] )Capital Invested(?= \$)", "thousands", after=r"Fee Related Earnings \$"),
                                   {"src": "release", "basis": "Q", "sentence": r"Capital Invested of \$(?P<v>[\d,.]+) (?P<u>billion) in the quarter(?: and \$(?P<ltm>[\d,.]+) billion (?:for the year|in the LTM))?"}],
                         "name": "Capital Invested", "comparability": "Table value (Q and YTD) from 2024; 2022-2023 from rounded highlight sentences (quarter, full year)."},
        "bs_cash": {"blank": "Not populated: the balance sheet presents cash under a company-specific XBRL element that includes cash held by consolidated funds / insurance entities, and the standard element is reported only combined with restricted cash. Neither is equivalent to the standardised metric, so the row is left blank rather than substituted.", "category": "Inconsistent metric definition", "name": "n/a – see reason"},
        "is_revenue": {"rules": [X("Revenues")], "name": "Total Revenues",
                       "comparability": "Includes Global Atlantic insurance revenues (premiums, net investment income)."},
        "is_comp": {"rules": [R(r"(?<![\w-])Compensation and Benefits(?= \$?\s?[\d(])", "thousands",
                                within=r"(?i)statements? of operations|Total Expenses")],
                    "name": "Compensation and Benefits (Asset Management)",
                    "comparability": "Asset Management compensation only; insurance expenses are presented separately."},
        "is_expenses": {"rules": [X("NoninterestExpense")], "name": "Total Expenses"},
        "is_pretax": {"rules": [X("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest")],
                      "name": "Income (Loss) Before Taxes"},
        "is_tax": {"rules": [X("IncomeTaxExpenseBenefit")], "name": "Income Tax Expense (Benefit)"},
        "is_ni": {"rules": [X("ProfitLoss")], "name": "Net Income (Loss)"},
        "is_ni_common": {"rules": [X("NetIncomeLossAvailableToCommonStockholdersBasic")],
                         "name": "Net Income (Loss) Attributable to KKR & Co. Inc. Common Stockholders"},
        "is_eps": {"rules": [R(r"Net Income \(Loss\) Attributable to KKR & Co\. Inc\.\s+Per Share of Common Stock\s+Basic\s+\$?\s?[\d.()]+(?:\s+\$?\s?[\d.()]+){3}\s+Diluted", None, unit_override="ones", per_share=True)],
                   "name": "Net Income (Loss) Attributable to KKR & Co. Inc. Per Share of Common Stock - Diluted"},
        "aum_total": {"rules": [R(r"(?<!Fee Paying )Assets Under Management(?= \$)", "thousands")], "name": "Assets Under Management"},
        "aum_fee": {"rules": [R(r"Fee Paying Assets Under Management(?= \$)", "thousands")], "name": "Fee Paying Assets Under Management",
                    "comparability": "FPAUM: AUM on which base management fees are earned (excludes uncalled commitments for most funds)."},
        "aum_inflows": {"rules": [R(r"New Capital Raised(?: \(AUM\))?(?= \$)", "thousands"), R(r"(?<!New )Capital Raised(?= \$)", "thousands"),
                                  {"src": "release", "basis": "Q",
                                   "sentence": r"New Capital Raised of \$(?P<v>\d[\d.]*) (?P<u>billion) in the quarter(?: and \$(?P<ltm>\d[\d.]*) billion in the LTM)?"}],
                        "name": "New Capital Raised / Capital Raised"},
        "alt_mgmt_fees": {"rules": [R(r"Management Fees(?= \$)", "thousands")], "name": "Management Fees (Asset Management segment)"},
        "alt_fre": {"rules": [R(r"Fee Related Earnings(?= \$)", "thousands")], "name": "Fee Related Earnings"},
        "alt_de": {"rules": [R(r"Adjusted Net Income(?= \$)", "thousands"), R(r"After-tax Distributable Earnings(?= \$)", "thousands")],
                   "name": "Adjusted Net Income (from 2024); After-tax Distributable Earnings (2022-2023)",
                   "comparability": "KKR's primary after-tax non-GAAP measure. KKR replaced After-tax Distributable Earnings "
                                    "with Adjusted Net Income in Q1 2024 (includes insurance operating earnings) – a definition change across the series."},
        "bs_assets": {"rules": [X("Assets")], "name": "Total Assets"},
        "bs_liabilities": {"rules": [X("Liabilities")], "name": "Total Liabilities"},
        "bs_equity": {"rules": [X("StockholdersEquity")], "name": "Total KKR & Co. Inc. Stockholders' Equity"},
        "cf_cfo": {"rules": [X("NetCashProvidedByUsedInOperatingActivities")], "name": "Net Cash Provided (Used) by Operating Activities"},
        "cf_dividends": {"rules": [X("PaymentsOfDividendsCommonStock")], "name": "Distributions to common stockholders"},
    },
    # ------------------------------------------------------------------ Apollo
    "APO": {
        "alt_fre_margin": {"rules": [R(r"FRE Margin(?= [\d.]+%)", None, unit_override="ones", per_share=True, fixed_cols={"Q1": ["x", "x", "Q", "x", "x"], "H1": ["x", "x", "x", "x", "YTD"], "9M": ["x", "x", "x", "x", "YTD"], "FY": ["x", "x", "x", "x", "FY"]})],
                           "name": "FRE Margin", "comparability": "FRE / fee-related revenues, where fee-related revenues include management fees, capital solutions fees and other, net, and fee-related performance fees."},
        "alt_perf_realized": {"rules": [R(r"(?<!Net )Realized performance fees\d?(?= \$)", "millions",
                                          fixed_cols={"Q1": ["x", "x", "Q", "x", "x", "x", "x"], "H1": ["x", "x", "x", "x", "x", "YTD", "x"],
                                                      "9M": ["x", "x", "x", "x", "x", "YTD", "x"], "FY": ["x", "x", "x", "x", "x", "FY", "x"]})],
                              "name": "Realized performance fees (Principal Investing segment)",
                              "comparability": "Gross, before realized principal investing compensation."},
        "cap_dry_powder": {"rules": [{"src": "release", "sentence": r"Dry [Pp]owder (?:was|of|totaled|reached(?: a (?:new )?record)?(?: at)?) \$(?P<v>[\d,.]+) (?P<u>billion)"}],
                           "name": "Dry Powder", "comparability": "Capital available for investment within performance fee-eligible AUM plus capital that does not earn performance fees; stated in whole billions."},
        "cap_deployed": {"rules": [R(r"Gross Capital Deployment(?= \$)", "billions",
                                     fixed_cols={"Q1": ["Q", "x"], "H1": ["Q", "x"], "9M": ["Q", "x"], "FY": ["Q", "FY"]})],
                         "name": "Gross Capital Deployment", "comparability": "Quarter and LTM shown in whole billions; H1 and 9M calculated from standalone quarters; FY = LTM at the December quarter."},
        "is_comp": {"blank": "Apollo's consolidated statement of operations does not present a single compensation and benefits total (compensation is split across asset management and retirement services expense lines), so no equivalent figure exists.", "category": "Not disclosed", "name": "n/a – see reason"},
        "bs_cash": {"blank": "Not populated: the balance sheet presents cash under a company-specific XBRL element that includes cash held by consolidated funds / insurance entities, and the standard element is reported only combined with restricted cash. Neither is equivalent to the standardised metric, so the row is left blank rather than substituted.", "category": "Inconsistent metric definition", "name": "n/a – see reason"},
        "is_revenue": {"rules": [X("Revenues")], "name": "Total Revenues",
                       "comparability": "Includes Athene retirement services revenues following the January 1, 2022 merger."},
        "is_expenses": {"rules": [X("OperatingExpenses")], "name": "Total Expenses"},
        "is_pretax": {"rules": [X("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest")],
                      "name": "Income (loss) before income tax (provision) benefit"},
        "is_tax": {"rules": [X("IncomeTaxExpenseBenefit")], "name": "Income tax provision (benefit)"},
        "is_ni": {"rules": [X("ProfitLoss")], "name": "Net income (loss)"},
        "is_ni_common": {"rules": [X("NetIncomeLossAvailableToCommonStockholdersBasic")],
                         "name": "Net income (loss) attributable to Apollo Global Management, Inc. common stockholders"},
        "is_eps": {"rules": [X("EarningsPerShareDiluted")], "name": "Net income (loss) per share - Diluted"},
        "aum_total": {"rules": [R(r"Total Assets Under Management(?: \([“\"]AUM[”\"]\)\d?)?(?= \$)", "billions", single_point=True)], "name": "Total Assets Under Management"},
        "aum_fee": {"rules": [R(r"Fee-Generating AUM(?: \([“\"]FGAUM[”\"]\)\d?)?(?= \$)", "billions", single_point=True)], "name": "Fee-Generating AUM",
                    "comparability": "FGAUM includes AUM on which management, monitoring or advisory fees are earned, including fees from Athene."},
        "aum_inflows": {"rules": [R(r"(?<!Net )Inflows\d?(?= \$)", "billions")], "name": "Inflows"},
        "alt_mgmt_fees": {"rules": [R(r"Management fees(?= \$)", "millions")], "name": "Management fees (Asset Management)"},
        "alt_fre": {"rules": [R(r"Fee Related Earnings(?= \$)", "millions")], "name": "Fee Related Earnings"},
        "alt_de": {"rules": [R(r"Adjusted Net Income(?: \(“ANI”\))?(?= \$)", "millions")], "name": "Adjusted Net Income",
                   "comparability": "Sum of FRE, Spread Related Earnings and Principal Investing Income, less HoldCo costs and taxes."},
        "bs_assets": {"rules": [X("Assets")], "name": "Total Assets"},
        "bs_liabilities": {"rules": [X("Liabilities")], "name": "Total Liabilities"},
        "bs_equity": {"rules": [X("StockholdersEquity")], "name": "Total Apollo Global Management, Inc. Stockholders' Equity"},
        "cf_cfo": {"rules": [X("NetCashProvidedByUsedInOperatingActivities")], "name": "Net cash provided by (used in) operating activities"},
        "cf_dividends": {"rules": [X("PaymentsOfDividendsCommonStock")], "name": "Dividends paid to common stockholders"},
    },
    # ------------------------------------------------------------------ Ares
    "ARES": {
        "alt_fre_margin": {"rules": [R(r"Fee Related Earnings margin(?=(?:\(\d\))? [\d.]+%)", None, unit_override="ones", per_share=True,
                                       fixed_cols={"Q1": ["Q", "x", "x", "x"], "H1": ["x", "x", "YTD", "x"], "9M": ["x", "x", "YTD", "x"], "FY": ["x", "x", "FY", "x"]}),
                                     R(r"Fee Related Earnings margin(?=(?:\(\d\))? [\d.]+%)", None, unit_override="ones", per_share=True,
                                       fixed_cols={"Q1": ["Q", "x", "x", "x", "x", "x"], "H1": ["x", "x", "x", "YTD", "x", "x"], "9M": ["x", "x", "x", "YTD", "x", "x"], "FY": ["x", "x", "x", "FY", "x", "x"]})],
                           "name": "Fee Related Earnings margin", "comparability": "FRE / (segment management fees + fee related performance revenues + other fees)."},
        "alt_perf_realized": {"blank": "Ares's Financial Summary presents realized performance income only net of performance-related compensation ('Realized net performance income'); the gross figure appears only by segment inside the RI reconciliation tables. A net figure is not comparable with peers' gross realized performance revenues, so the row is left blank.", "category": "Inconsistent metric definition", "name": "n/a – see reason"},
        "cap_dry_powder": {"rules": [{"src": "release", "sentence": r"Available Capital (?:of|was) \$(?P<v>[\d,.]+) (?P<u>billion)"}],
                           "name": "Available Capital", "comparability": "Uncalled committed capital plus undrawn debt facilities of funds; broader than peers' dry powder."},
        "cap_deployed": {"rules": [{"src": "release", "basis": "Q", "sentence": r"Total Gross Capital Deployment during Q[1-4]-\d\d was \$(?P<v>[\d,.]+) (?P<u>billion)"}],
                         "name": "Gross Capital Deployment", "comparability": "Quarterly figure only; H1, 9M and FY calculated from standalone quarters."},
        "bs_cash": {"blank": "Not populated: the balance sheet presents cash under a company-specific XBRL element that includes cash held by consolidated funds / insurance entities, and the standard element is reported only combined with restricted cash. Neither is equivalent to the standardised metric, so the row is left blank rather than substituted.", "category": "Inconsistent metric definition", "name": "n/a – see reason"},
        "is_revenue": {"rules": [X("RevenueFromContractWithCustomerExcludingAssessedTax")], "name": "Total revenues",
                       "comparability": "Ares tags GAAP total revenues with this element; us-gaap:Revenues carries segment revenues in its filings."},
        "is_comp": {"rules": [X("LaborAndRelatedExpense")], "name": "Compensation and benefits"},
        "is_expenses": {"rules": [X("OperatingExpenses")], "name": "Total expenses"},
        "is_pretax": {"rules": [X("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest")],
                      "name": "Income before taxes"},
        "is_tax": {"rules": [X("IncomeTaxExpenseBenefit")], "name": "Income tax expense"},
        "is_ni": {"rules": [X("ProfitLoss")], "name": "Net income"},
        "is_ni_common": {"rules": [X("NetIncomeLossAvailableToCommonStockholdersBasic")],
                         "name": "Net income attributable to Ares Management Corporation Class A common stockholders"},
        "is_eps": {"rules": [R(r"(?<=\d )Diluted(?= \$\s?\(?[\d.]+\)? \$)", None, unit_override="ones", per_share=True,
                               after=r"(?i)Net income (?:\(loss\) )?(?:attributable to Ares Management Corporation )?per share of Class A", header_from_page=True)],
                   "name": "Net income attributable to Ares Management Corporation per share of Class A common stock - Diluted"},
        "aum_total": {"rules": [{"src": "release", "sentence": r"Total Assets Under Management \(.AUM.?\) of \$(?P<v>[\d,.]+) (?P<u>billion|trillion)"}],
                      "name": "Total Assets Under Management"},
        "aum_fee": {"rules": [{"src": "release", "sentence": r"Total Fee Paying AUM \(.FPAUM.?\) of \$(?P<v>[\d,.]+) (?P<u>billion|trillion)"}],
                    "name": "Total Fee Paying AUM",
                    "comparability": "FPAUM: AUM from which Ares directly earns management fees."},
        "alt_mgmt_fees": {"rules": [R(r"(?<=Revenues )Management fees(?= \$[\d,]{6,})", "thousands")],
                          "name": "Management fees (GAAP consolidated statement of operations)",
                          "comparability": "GAAP management fees; Ares's segment total differs slightly because consolidated "
                                           "fund eliminations are reversed in segment reporting."},
        "alt_fre": {"rules": [R(r"Fee Related Earnings(?= \$)", "thousands")], "name": "Fee Related Earnings"},
        "alt_de": {"rules": [R(r"After-tax Realized Income(?= \$)", "thousands")], "name": "After-tax Realized Income",
                   "comparability": "Ares's after-tax realized earnings measure; Ares does not report Distributable Earnings."},
        "bs_assets": {"rules": [X("Assets")], "name": "Total assets"},
        "bs_liabilities": {"rules": [X("Liabilities")], "name": "Total liabilities"},
        "bs_equity": {"rules": [X("StockholdersEquity")], "name": "Total stockholders' equity (Ares Management Corporation)"},
        "cf_cfo": {"rules": [X("NetCashProvidedByUsedInOperatingActivities")], "name": "Net cash provided by (used in) operating activities"},
        "cf_dividends": {"rules": [X("PaymentsOfDividendsCommonStock", "PaymentsOfDividends")], "name": "Dividends paid"},
    },
    # ------------------------------------------------------------------ Brookfield Asset Management
    "BAM": {
        "alt_fre_margin": {"blank": "Brookfield Asset Management does not print an FRE margin in its earnings release.", "category": "Not disclosed", "name": "n/a – see reason"},
        "alt_perf_realized": {"blank": "Brookfield reports realized carried interest net of costs and NCI ('Realized carried interest, net') and, before 2025, through its share of the asset management business; a gross realized performance revenue figure comparable with peers is not presented.", "category": "Inconsistent metric definition", "name": "n/a – see reason"},
        "cap_dry_powder": {"rules": [{"src": "release", "sentence": r"[Aa]s (?:at|of) [A-Z][a-z]+ \d{1,2}, \d{4}, we had \$(?P<v>[\d,.]+) (?P<u>billion) of uncalled fund commitments"}],
                           "name": "Uncalled fund commitments", "comparability": "Total uncalled fund commitments (fee-earning and not yet fee-earning); stated in whole billions."},
        "aum_inflows": {"rules": [
            {"src": "release", "basis": "Q", "join": True, "reject_pre": BAM_SEGMENT,
             "sentence": r"(?i)\b(?:fundraised|raised|fundraising of)(?: a record| record)? \$(?P<v>[\d,.]+) (?P<u>billion)(?: of capital)? (?:in|during) the (?:(?P<q>first|second|third|fourth) quarter(?: of (?P<y>\d{4}))?|quarter\b)"},
            {"src": "release", "basis": "Q", "join": True, "reject_pre": BAM_SEGMENT,
             "sentence": r"(?i)\b(?:(?P<q>first|second|third|fourth) quarter|quarterly) fundraising of \$(?P<v>[\d,.]+) (?P<u>billion)"},
            {"src": "release", "basis": "Q", "join": True, "reject_pre": BAM_SEGMENT,
             "sentence": r"(?i)\$(?P<v>[\d,.]+) (?P<u>billion) (?:raised )?during the (?P<q>first|second|third|fourth) quarter"}],
            "name": "Capital raised in the quarter (fundraising)",
            "comparability": "Brookfield states fundraising for the quarter in its release headline and highlights; it includes insurance and "
                             "investment-mandate capital. H1, 9M and FY are calculated from the standalone quarters because Brookfield's "
                             "'year-to-date' totals sometimes include capital raised after the quarter ended."},
        "cap_deployed": {"blank": "Brookfield states capital deployed by business line in narrative text without a group total for the period, so no verified total exists.", "category": "Not disclosed", "name": "n/a – see reason"},
        "is_revenue": {"rules": [X("Revenues")], "name": "Total revenues", "gaap_from": "Q1-2025",
                       "comparability": "Consolidated revenues are only presented from 2024; before the February 2025 "
                                        "arrangement BAM Ltd. equity-accounted its interest in the asset management business."},
        "is_comp": {"rules": [X("EmployeeBenefitsAndShareBasedCompensation")], "name": "Compensation, benefits and share-based compensation", "gaap_from": "Q1-2025"},
        "is_expenses": {"rules": [X("CostsAndExpenses")], "name": "Total expenses", "gaap_from": "Q1-2025"},
        "is_pretax": {"rules": [X("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest")], "name": "Income before taxes", "gaap_from": "Q1-2025"},
        "is_tax": {"rules": [X("IncomeTaxExpenseBenefit")], "name": "Income tax expense", "gaap_from": "Q1-2025"},
        "is_ni": {"rules": [X("ProfitLoss")], "name": "Net income", "gaap_from": "Q1-2025"},
        "is_ni_common": {"rules": [X("NetIncomeLossAvailableToCommonStockholdersBasic", "NetIncomeLoss")],
                         "name": "Net income attributable to Brookfield Asset Management Ltd.", "gaap_from": "Q1-2025"},
        "aum_fee": {"rules": [{"src": "release", "sentence": r"[Ff]ee-bearing capital (?:[a-z ]{0,30}?\d+%[a-z ]{0,40}? to|was|grew to|increased to|reached|totaled|stood at|of)\s+\$(?P<v>\d[\d,.]*) (?P<u>billion|trillion)"}],
                    "name": "Fee-Bearing Capital",
                    "comparability": "Fee-bearing capital: capital on which BAM earns fees, including uncalled commitments that earn fees. Broader than peers' FPAUM."},
        "alt_mgmt_fees": {"rules": [R(r"^Base management and advisory fees(?: \d)?(?= \$?\d)", "millions"),
                                    R(r"^Base management fees(?: \d)?(?= \$?\d)", "millions")],
                          "name": "Base management and advisory fees"},
        "alt_fre": {"rules": [R(r"^Fee-related earnings(?: \d)?(?= \$?\d)", "millions")], "name": "Fee-Related Earnings"},
        "alt_de": {"rules": [R(r"^Distributable earnings(?: \d)?(?= \$?\d)", "millions")], "name": "Distributable Earnings"},
        "is_eps": {"rules": [R(r"^Diluted(?= \$\(?\d)", None, unit_override="ones", per_share=True, after=r"Net income attributable to BAM per share")],
                   "name": "Net income attributable to BAM per share - Diluted", "gaap_from": "Q1-2025"},
        "bs_cash": {"rules": [X("CashAndCashEquivalentsAtCarryingValue")], "name": "Cash and cash equivalents", "gaap_from": "Q1-2025"},
        "bs_assets": {"rules": [X("Assets")], "name": "Total assets", "gaap_from": "Q1-2025"},
        "bs_liabilities": {"rules": [X("Liabilities")], "name": "Total liabilities", "gaap_from": "Q1-2025"},
        "bs_equity": {"rules": [X("StockholdersEquity")], "name": "Equity attributable to Brookfield Asset Management Ltd.", "gaap_from": "Q1-2025"},
        "cf_cfo": {"rules": [X("NetCashProvidedByUsedInOperatingActivities")], "name": "Cash flows from operating activities", "gaap_from": "Q1-2025"},
        "cf_dividends": {"rules": [X("PaymentsOfDividends")], "name": "Dividends paid", "gaap_from": "Q1-2025"},
    },
}


def mapping(ticker, metric_id):
    return MAP.get(ticker, {}).get(metric_id)


from .eqt import eqt_mapping  # noqa: E402 - EQT entries are defined next to the PDF extractor

MAP["EQT"] = eqt_mapping()
