"""Day-count conventions.

All year fractions are returned as exact ``fractions.Fraction`` so that the float
fast path and the Decimal reference path are derived from *identical* rational
inputs - any disagreement between them is then pure floating-point error, never a
convention bug.
"""
from __future__ import annotations

import calendar
from datetime import date
from enum import Enum
from fractions import Fraction

from .errors import BondError


def _last_feb(d: date) -> bool:
    return d.month == 2 and d.day == calendar.monthrange(d.year, 2)[1]


def days_30_360_us(a: date, b: date) -> int:
    """NASD / Bond-Basis 30/360 (Excel basis 0)."""
    d1, d2 = a.day, b.day
    if _last_feb(a) and _last_feb(b):
        d2 = 30
    if _last_feb(a):
        d1 = 30
    if d2 == 31 and d1 >= 30:
        d2 = 30
    if d1 == 31:
        d1 = 30
    return 360 * (b.year - a.year) + 30 * (b.month - a.month) + (d2 - d1)


def days_30e_360(a: date, b: date) -> int:
    """Eurobond 30E/360 (Excel basis 4)."""
    d1, d2 = min(a.day, 30), min(b.day, 30)
    return 360 * (b.year - a.year) + 30 * (b.month - a.month) + (d2 - d1)


def days_30e_360_isda(a: date, b: date) -> int:
    """30E/360 ISDA (end-of-February treated as the 30th; maturity exception omitted)."""
    d1 = 30 if (a.day == 31 or _last_feb(a)) else a.day
    d2 = 30 if (b.day == 31 or _last_feb(b)) else b.day
    return 360 * (b.year - a.year) + 30 * (b.month - a.month) + (d2 - d1)


def days_actual(a: date, b: date) -> int:
    return (b - a).days


def yf_act_act_isda(a: date, b: date) -> Fraction:
    """Actual days in each calendar year over that year's length (365/366)."""
    if b < a:
        return -yf_act_act_isda(b, a)
    total = Fraction(0)
    for y in range(a.year, b.year + 1):
        s, e = max(a, date(y, 1, 1)), min(b, date(y + 1, 1, 1))
        if e > s:
            total += Fraction((e - s).days, 366 if calendar.isleap(y) else 365)
    return total


class DayCount(str, Enum):
    D30_360 = "30/360"
    D30E_360 = "30E/360"
    D30E_360_ISDA = "30E/360 ISDA"
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    ACT_ACT_ICMA = "ACT/ACT ICMA"

    # -- day counting (numerator used for in-period fractions) ------------------
    def days(self, a: date, b: date) -> int:
        if self is DayCount.D30_360:
            return days_30_360_us(a, b)
        if self is DayCount.D30E_360:
            return days_30e_360(a, b)
        if self is DayCount.D30E_360_ISDA:
            return days_30e_360_isda(a, b)
        return days_actual(a, b)

    def year_fraction(self, a: date, b: date, ref: tuple[date, date] | None = None,
                      freq: int | None = None) -> Fraction:
        if self in (DayCount.D30_360, DayCount.D30E_360, DayCount.D30E_360_ISDA):
            return Fraction(self.days(a, b), 360)
        if self is DayCount.ACT_360:
            return Fraction((b - a).days, 360)
        if self is DayCount.ACT_365F:
            return Fraction((b - a).days, 365)
        if self is DayCount.ACT_ACT_ISDA:
            return yf_act_act_isda(a, b)
        if self is DayCount.ACT_ACT_ICMA:
            if ref is None or not freq:
                raise BondError("ACT/ACT ICMA needs a reference period and frequency")
            return Fraction((b - a).days, freq * (ref[1] - ref[0]).days)
        raise BondError(f"unsupported day count {self}")  # pragma: no cover

    @classmethod
    def parse(cls, s: str) -> "DayCount":
        key = str(s).strip().upper().replace("_", "/").replace("  ", " ")
        for m in cls:
            if m.value == key or m.name.replace("_", "/") == key:
                return m
        raise BondError(f"unknown day count '{s}'. Options: {[m.value for m in cls]}")
