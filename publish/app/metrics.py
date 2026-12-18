"""Standardised metric template, identical for every company worksheet.

kind:
  flow     additive over time; cumulative periods may be derived from standalone quarters
  point    balance at period end (never summed)
  pershare reported per-share amount for the cumulative period (never summed)
  ratio    company-reported percentage for the cumulative period (never summed or derived)
  formula  calculated in Excel from other rows
unit: 'm'  = millions of reporting currency
      'bn' = billions of reporting currency
      'ps' = currency per share
      'pct' = percentage (formula rows)
"""
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Metric:
    id: str
    name: str
    section: str
    kind: str
    unit: str
    definition: str
    formula: Optional[str] = None       # e.g. "{is_pretax}/{is_revenue}" or "yoy:{is_revenue}"
    dashboard: bool = True
    zero_guard: bool = True


SECTIONS = [
    ("A", "Income Statement (GAAP / IFRS, as reported)"),
    ("B", "Profitability"),
    ("C", "Assets Under Management"),
    ("D", "Alternative Asset Manager Metrics (non-GAAP, company-defined)"),
    ("E", "Balance Sheet"),
    ("F", "Cash Flow"),
]

METRICS = [
    Metric("is_revenue", "Total revenues", "A", "flow", "m",
           "Total revenues as presented in the consolidated statement of operations / income statement."),
    Metric("is_comp", "Compensation and benefits", "A", "flow", "m",
           "Total compensation and benefits expense, including performance-based compensation where presented within the line."),
    Metric("is_expenses", "Total expenses", "A", "flow", "m",
           "Total expenses as presented in the consolidated statement of operations."),
    Metric("is_pretax", "Income before taxes", "A", "flow", "m",
           "Income (loss) before provision for income taxes."),
    Metric("is_tax", "Income tax expense (benefit)", "A", "flow", "m",
           "Provision for (benefit from) income taxes. Positive = expense."),
    Metric("is_ni", "Net income (incl. non-controlling interests)", "A", "flow", "m",
           "Consolidated net income (loss) before attribution to non-controlling interests."),
    Metric("is_ni_common", "Net income attributable to common shareholders", "A", "flow", "m",
           "Net income (loss) attributable to the company's common / Class A shareholders."),
    Metric("is_eps", "Diluted EPS", "A", "pershare", "ps",
           "Diluted earnings per share for the cumulative period as reported. Never derived by adding quarterly EPS."),

    Metric("pr_pretax_margin", "Pre-tax margin", "B", "formula", "pct",
           "Income before taxes / Total revenues.", "{is_pretax}/{is_revenue}"),
    Metric("pr_net_margin", "Net income margin", "B", "formula", "pct",
           "Net income attributable to common shareholders / Total revenues.", "{is_ni_common}/{is_revenue}"),
    Metric("pr_tax_rate", "Effective tax rate", "B", "formula", "pct",
           "Income tax expense / Income before taxes. Shown as n/m when pre-tax income is zero or negative.",
           "taxrate:{is_tax}:{is_pretax}"),
    Metric("pr_comp_ratio", "Compensation-to-revenue ratio", "B", "formula", "pct",
           "Compensation and benefits / Total revenues.", "{is_comp}/{is_revenue}"),
    Metric("pr_rev_yoy", "Revenue growth (YoY, same cumulative period)", "B", "formula", "pct",
           "Total revenues / Total revenues for the same cumulative period of the prior year - 1.", "yoy:{is_revenue}"),
    Metric("pr_ni_yoy", "Net income growth (YoY)", "B", "formula", "pct",
           "Net income attributable to common shareholders vs. same cumulative period of prior year. n/m when either period is a loss.",
           "yoypos:{is_ni_common}"),

    Metric("aum_total", "Total AUM", "C", "point", "bn",
           "Total assets under management at period end, as defined by each company."),
    Metric("aum_fee", "Fee-paying AUM (company-defined)", "C", "point", "bn",
           "Fee-earning / fee-paying / fee-generating AUM or fee-bearing capital at period end. Definitions differ (see Metric Definitions)."),
    Metric("aum_fee_pct", "Fee-paying AUM as % of total AUM", "C", "formula", "pct",
           "Fee-paying AUM / Total AUM.", "{aum_fee}/{aum_total}"),
    Metric("aum_yoy", "Total AUM growth (YoY)", "C", "formula", "pct",
           "Total AUM / Total AUM at the same point of the prior year - 1.", "yoy:{aum_total}"),
    Metric("aum_inflows", "Capital raised / inflows (company-defined)", "C", "flow", "bn",
           "Gross capital raised or inflows during the cumulative period, as defined by each company. "
           "Definitions differ materially (capital raised vs. gross inflows incl. acquisitions); not comparable across companies."),
    Metric("cap_deployed", "Capital deployed / invested (company-defined)", "C", "flow", "bn",
           "Capital invested by the funds and accounts managed during the cumulative period, as defined by each company "
           "(Capital Deployed, Capital Invested or Gross Capital Deployment)."),
    Metric("cap_dry_powder", "Dry powder / uncalled capital (company-defined)", "C", "point", "bn",
           "Capital available for future investment at period end, as defined by each company "
           "(Total Dry Powder, Uncalled Commitments, Dry Powder, Available Capital or uncalled fund commitments)."),

    Metric("alt_mgmt_fees", "Management fees", "D", "flow", "m",
           "Management fees in the company's segment / fee-related earnings presentation."),
    Metric("alt_mgmt_yoy", "Management fee growth (YoY)", "D", "formula", "pct",
           "Management fees vs. same cumulative period of prior year.", "yoypos:{alt_mgmt_fees}"),
    Metric("alt_fre", "Fee-related earnings (FRE)", "D", "flow", "m",
           "Fee-related earnings as defined by each company (non-GAAP)."),
    Metric("alt_fre_margin", "FRE margin (company-reported)", "D", "ratio", "pct",
           "Fee-related earnings margin exactly as printed by the company for the cumulative period. Never derived. "
           "Each company's denominator differs (see Metric Definitions)."),
    Metric("alt_fre_yoy", "FRE growth (YoY)", "D", "formula", "pct",
           "Fee-related earnings vs. same cumulative period of prior year.", "yoypos:{alt_fre}"),
    Metric("alt_de", "Distributable earnings / adjusted net income", "D", "flow", "m",
           "Each company's primary after-tax non-GAAP earnings measure (Distributable Earnings, Adjusted Net Income or After-tax Realized Income)."),
    Metric("alt_perf_realized", "Realized performance revenues (gross)", "D", "flow", "m",
           "Realized carried interest and incentive / performance fees for the cumulative period, before performance-related "
           "compensation, as presented in each company's segment results."),

    Metric("bs_cash", "Cash and cash equivalents", "E", "point", "m",
           "Cash and cash equivalents (company level unless noted), at period end."),
    Metric("bs_assets", "Total assets", "E", "point", "m", "Total assets at period end."),
    Metric("bs_liabilities", "Total liabilities", "E", "point", "m", "Total liabilities at period end."),
    Metric("bs_equity", "Shareholders' equity (excl. non-controlling interests)", "E", "point", "m",
           "Equity attributable to the company's shareholders at period end."),

    Metric("cf_cfo", "Cash flow from operating activities", "F", "flow", "m",
           "Net cash provided by (used in) operating activities. Reported on a year-to-date basis in 10-Q filings."),
    Metric("cf_dividends", "Dividends paid to common shareholders", "F", "flow", "m",
           "Cash dividends paid to common / Class A shareholders (shown as a positive amount)."),
]

BY_ID = {m.id: m for m in METRICS}
DATA_METRICS = [m for m in METRICS if m.kind != "formula"]

EXCLUDED_METRICS = {
    "Operating income": "Not presented by most alternative asset managers (no operating subtotal in the statement of operations). Pre-tax margin is used instead.",
    "Performance / incentive fees (GAAP)": "Presentation differs fundamentally (carried interest allocations vs. incentive fees vs. performance revenues) and several companies record them within investment income.",
    "Interest expense": "Tagged inconsistently and, for KKR and Apollo, dominated by consolidated insurance and fund-level interest.",
    "Total debt / net debt": "Consolidated debt includes non-recourse CLO and fund vehicle obligations for several companies; no comparable corporate debt figure is consistently tagged.",
    "Capital expenditures / free cash flow": "Not presented as a separate line by most companies; free cash flow is not a meaningful measure for these businesses.",
    "AUM by investment strategy": "Investigated: segment taxonomies differ (Blackstone: Real Estate / Private Equity / Credit & Insurance / Multi-Asset Investing; KKR: Private Equity / Real Assets / Credit and Liquid Strategies; Apollo: Credit / Equity; Ares: Credit / Real Assets / Secondaries / Private Equity / Other; Brookfield: renewable power and transition, infrastructure, private equity, real estate, credit; EQT: Private Capital / Real Assets), and Blackstone, KKR and Ares re-segmented during 2022-2026. Mapping these into common strategy buckets would require allocating balances that the companies do not split (e.g. KKR infrastructure inside Real Assets vs. Blackstone infrastructure inside Private Equity), so no standardised strategy split is shown.",
    "Beginning AUM / market appreciation / realizations / FX (AUM roll-forward)": "Investigated: Blackstone (Total AUM Rollforward), KKR (AUM Rollforward), Ares (AUM Rollforward) and Apollo (Asset Management AUM rollforward) publish roll-forwards, but with different line items (e.g. Blackstone combines market activity and FX; KKR shows 'Distributions and Other'; Ares splits 'Net new par/equity commitments' and 'Change in fund value'), and Brookfield and EQT do not publish a comparable total-AUM roll-forward. Only inflows are standardised; the remaining lines are not forced into common categories.",
    "Accrued carried interest": "Investigated: Blackstone and Apollo report net accrued performance revenues / fee receivable, KKR reports gross unrealized carried interest, Ares reports net accrued performance income within its balance sheet slide and Brookfield reports a different accumulated carried interest measure. Gross and net measures are not comparable, so the metric is excluded rather than forced into one row.",
    "FRE as % of management fees": "Removed from the template in this version. FRE includes fee-related performance revenues, transaction / capital solutions fees and other fee income that are not management fees, so the ratio exceeded 100% for Apollo and is not a margin. The company-reported FRE margin is shown instead where the company prints it.",
    "Fee-related revenues (total)": "Only Apollo prints a total 'Fee Related Revenues' line consistently; Blackstone, KKR and Ares define the denominator in footnotes or present components only, so a standardised FRE margin cannot be recalculated reliably for every company.",
}
