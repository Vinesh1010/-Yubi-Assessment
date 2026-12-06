"""Seeded synthetic bond universe for out-of-sample tests and benchmarks."""
from __future__ import annotations

import random
from datetime import date, timedelta
from fractions import Fraction

from .bond import Bond
from .calendars import BDC
from .daycount import DayCount
from .schedule import add_months


def random_bond(rng: random.Random, allow_amort: bool = True) -> tuple[Bond, date]:
    issue = date(2015, 1, 1) + timedelta(days=rng.randrange(0, 3650))
    maturity = add_months(issue, 12 * rng.randint(1, 30) + rng.randint(0, 11)) + timedelta(days=rng.randint(0, 27))
    freq = rng.choice((1, 2, 2, 4, 12))
    dc = rng.choice(list(DayCount))
    coupon = Fraction(rng.randint(0, 240), 20)            # 0 .. 12.00 %
    bond = Bond(issue=issue, maturity=maturity, coupon_pct=coupon, freq=freq, day_count=dc,
                bdc=rng.choice(list(BDC)), calendar=rng.choice(("NONE", "WEEKENDS", "IN-FIXED")),
                eom=rng.random() < 0.3)
    if allow_amort and rng.random() < 0.15:
        from .bond import build_periods
        per = build_periods(bond)
        if len(per) > 4:
            picks = sorted(rng.sample([p.pe for p in per[:-1]], 2))
            bond = Bond(**{**bond.__dict__, "amortization": tuple((d, Fraction(rng.randint(5, 30))) for d in picks)})
    span = (maturity - issue).days
    settle = issue + timedelta(days=rng.randrange(0, max(span - 1, 1)))
    return bond, settle
