"""Coupon-date generation (backward from maturity, short/long first stub supported)."""
from __future__ import annotations

import calendar
from datetime import date


def add_months(anchor: date, n: int, day: int | None = None) -> date:
    """anchor shifted by n months; day clamped to month length (no drift: always from anchor)."""
    y, m = divmod(anchor.year * 12 + anchor.month - 1 + n, 12)
    m += 1
    dim = calendar.monthrange(y, m)[1]
    return date(y, m, min(day or anchor.day, dim))


def generate_schedule(issue: date, maturity: date, freq: int, eom: bool = False) -> list[date]:
    """Notional period boundaries D0 <= issue < D1 < ... < Dn = maturity.

    D0 may precede issue (notional start of a stub first period - needed for ICMA).
    """
    if freq not in (1, 2, 4, 12):
        raise ValueError("frequency must be 1, 2, 4 or 12")
    step = 12 // freq
    is_eom = eom and maturity.day == calendar.monthrange(maturity.year, maturity.month)[1]
    dates = [maturity]
    k = 1
    while True:
        d = add_months(maturity, -step * k)
        if is_eom:
            d = d.replace(day=calendar.monthrange(d.year, d.month)[1])
        dates.append(d)
        if d <= issue:
            break
        k += 1
    dates.reverse()
    return dates
