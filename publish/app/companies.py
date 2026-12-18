"""Company universe and entity identification.

Entity checks matter: EDGAR ticker "EQT" is EQT Corporation (a US natural gas
producer, CIK 33213), not EQT AB; "BN" is Brookfield Corporation, not
Brookfield Asset Management (BAM, CIK 1937926). Each company is pinned to an
exact legal entity and identifier, and documents are checked for the legal
name before any figure is accepted.
"""
from dataclasses import dataclass, field
from typing import Optional

from .periods import Period


@dataclass
class Company:
    ticker: str
    name: str
    legal_name: str
    cik: Optional[int]
    currency: str
    exchange: str
    frequency: str             # 'quarterly' | 'semiannual'
    first_period: Period       # first period with a public standalone report
    ir_url: str
    entity_patterns: list      # regexes that must appear in a source document
    notes: list = field(default_factory=list)
    fye_month: int = 12


COMPANIES = {
    "BX": Company(
        "BX", "Blackstone", "Blackstone Inc.", 1393818, "USD", "NYSE", "quarterly", Period(2022, 0),
        "https://ir.blackstone.com/", [r"Blackstone"],
        ["Fee-Earning AUM is Blackstone's fee-paying AUM measure.",
         "Distributable Earnings is Blackstone's primary non-GAAP earnings measure."]),
    "KKR": Company(
        "KKR", "KKR", "KKR & Co. Inc.", 1404912, "USD", "NYSE", "quarterly", Period(2022, 0),
        "https://ir.kkr.com/", [r"KKR"],
        ["GAAP results consolidate Global Atlantic (insurance) and are not comparable to pure asset managers.",
         "KKR reports Adjusted Net Income rather than Distributable Earnings."]),
    "APO": Company(
        "APO", "Apollo Global Management", "Apollo Global Management, Inc.", 1858681, "USD", "NYSE",
        "quarterly", Period(2022, 0), "https://ir.apollo.com/", [r"Apollo"],
        ["GAAP results consolidate Athene (retirement services) following the January 1, 2022 merger.",
         "Apollo reports Fee-Generating AUM and Adjusted Net Income."]),
    "ARES": Company(
        "ARES", "Ares Management", "Ares Management Corporation", 1176948, "USD", "NYSE", "quarterly",
        Period(2022, 0), "https://ir.aresmgmt.com/", [r"Ares Management"],
        ["Ares reports Fee Paying AUM and Realized Income (not Distributable Earnings)."]),
    "BAM": Company(
        "BAM", "Brookfield Asset Management", "Brookfield Asset Management Ltd.", 1937926, "USD",
        "NYSE / TSX", "quarterly", Period(2022, 3), "https://bam.brookfield.com/",
        [r"Brookfield Asset Management"],
        ["Distinct from Brookfield Corporation (NYSE: BN, CIK 2161815).",
         "Spun off from Brookfield Corporation in December 2022; no standalone reporting before FY 2022.",
         "Until February 2025 BAM Ltd. held a minority interest in the asset management business and "
         "filed as a foreign private issuer (6-K/40-F). Consolidated GAAP figures before 2025 are not "
         "comparable with later periods.",
         "BAM reports Fee-Bearing Capital as its fee-paying capital measure."]),
    "EQT": Company(
        "EQT", "EQT AB", "EQT AB (publ)", None, "EUR", "Nasdaq Stockholm", "semiannual", Period(2022, 0),
        "https://eqtgroup.com/shareholders/reports-and-presentations", [r"EQT AB"],
        ["Not EQT Corporation (NYSE: EQT, CIK 33213), an unrelated US natural gas producer.",
         "Reports financial statements semiannually (Half-year Report and Year-end Report). "
         "Q1 and Q3 announcements disclose AUM and fee-generating AUM only.",
         "Reports in EUR under IFRS."]),
}

ORDER = ["BX", "KKR", "APO", "ARES", "BAM", "EQT"]

EXCLUDED = {
    "CVC Capital Partners": "Listed on Euronext Amsterdam in April 2024. Public semiannual reporting "
                            "covers H1 2024 onward only, which is too short to build a four-year "
                            "historical model without relying on IPO prospectus pro-forma figures.",
    "BNP Paribas": "BNP Paribas is a universal bank. Its asset management activities are reported "
                   "within a banking segment, with no standalone financial statements or AUM "
                   "roll-forward. Including it would mix consolidated banking results with asset "
                   "management results.",
}
