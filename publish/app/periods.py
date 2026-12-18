"""Cumulative fiscal reporting periods: Q1, H1, 9M, FY.

All companies in the current universe have a 31 December fiscal year end,
but the logic is written in terms of fiscal-year start so other fiscal
calendars can be added by setting fye_month on the company.
"""
import calendar
import datetime as dt
from dataclasses import dataclass

KINDS = ["Q1", "H1", "9M", "FY"]
MONTHS = {"Q1": 3, "H1": 6, "9M": 9, "FY": 12}


@dataclass(frozen=True, order=True)
class Period:
    fy: int
    idx: int  # 0..3

    @property
    def kind(self):
        return KINDS[self.idx]

    @property
    def id(self):
        return f"{self.kind}-{self.fy}"

    @property
    def label(self):
        return f"{self.kind} {self.fy}"

    @property
    def months(self):
        return MONTHS[self.kind]

    def start(self, fye_month=12):
        m = fye_month % 12 + 1
        y = self.fy if fye_month == 12 else self.fy - 1
        return dt.date(y, m, 1)

    def end(self, fye_month=12):
        s = self.start(fye_month)
        m = s.month + self.months - 1
        y = s.year + (m - 1) // 12
        m = (m - 1) % 12 + 1
        return dt.date(y, m, calendar.monthrange(y, m)[1])

    def quarter_start(self, fye_month=12):
        """Start of the standalone three-month quarter ending at this period's end."""
        e = self.end(fye_month)
        m = e.month - 2
        y = e.year
        if m <= 0:
            m += 12
            y -= 1
        return dt.date(y, m, 1)

    @property
    def quarter_no(self):
        return self.idx + 1

    def prev(self):
        return Period(self.fy, self.idx - 1) if self.idx > 0 else Period(self.fy - 1, 3)

    def next(self):
        return Period(self.fy, self.idx + 1) if self.idx < 3 else Period(self.fy + 1, 0)

    def prior_year(self):
        return Period(self.fy - 1, self.idx)

    def prev_cumulative(self):
        """The cumulative period this one builds on (H1 builds on Q1, ...). None for Q1."""
        return Period(self.fy, self.idx - 1) if self.idx > 0 else None

    def describe(self, fye_month=12):
        e = self.end(fye_month)
        if self.kind == "Q1":
            return f"Three months ended {e:%B} {e.day}, {e.year}"
        if self.kind == "FY":
            return f"Year ended {e:%B} {e.day}, {e.year}"
        return f"{'Six' if self.kind == 'H1' else 'Nine'} months ended {e:%B} {e.day}, {e.year}"

    def describe_instant(self, fye_month=12):
        e = self.end(fye_month)
        return f"As of {e:%B} {e.day}, {e.year}"


def parse(pid):
    kind, fy = pid.split("-")
    return Period(int(fy), KINDS.index(kind))


def period_range(first, last):
    out, p = [], first
    while p <= last:
        out.append(p)
        p = p.next()
    return out


def period_for_end(end_date, fye_month=12):
    """Map a period-end date to its cumulative period (quarter ends only)."""
    for fy in (end_date.year, end_date.year + 1):
        for i in range(4):
            p = Period(fy, i)
            if p.end(fye_month) == end_date:
                return p
    return None


FIRST = Period(2022, 0)
