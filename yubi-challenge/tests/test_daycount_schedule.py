import random
from datetime import date, timedelta
from fractions import Fraction

import pytest

from yubi_bond.calendars import BDC, adjust, is_business_day
from yubi_bond.daycount import DayCount, days_30_360_us, days_30e_360, yf_act_act_isda
from yubi_bond.errors import BondError
from yubi_bond.schedule import add_months, generate_schedule


def test_30_360_us_known_values():
    assert days_30_360_us(date(2007, 1, 31), date(2007, 3, 31)) == 60
    assert days_30_360_us(date(2007, 2, 28), date(2007, 3, 31)) == 30     # NASD: Feb-EOM start -> d1=30, then d2=31 -> 30
    assert days_30_360_us(date(2008, 2, 29), date(2008, 3, 31)) == 30     # leap EOM -> d1=30 so d2=30
    assert days_30_360_us(date(2008, 2, 15), date(2008, 5, 15)) == 90


def test_30e_360_differs_from_us_on_31st():
    assert days_30e_360(date(2007, 1, 15), date(2007, 3, 31)) == 75
    assert days_30_360_us(date(2007, 1, 15), date(2007, 3, 31)) == 76


def test_act_act_isda_additive_and_leap_aware():
    a, b, c = date(2023, 6, 1), date(2024, 3, 1), date(2025, 9, 1)
    assert yf_act_act_isda(a, c) == yf_act_act_isda(a, b) + yf_act_act_isda(b, c)
    assert yf_act_act_isda(date(2024, 1, 1), date(2025, 1, 1)) == 1
    assert yf_act_act_isda(date(2023, 1, 1), date(2025, 1, 1)) == 2


def test_act_icma_regular_period_is_exactly_one_over_freq():
    ref = (date(2026, 1, 15), date(2026, 7, 15))
    assert DayCount.ACT_ACT_ICMA.year_fraction(*ref, ref=ref, freq=2) == Fraction(1, 2)


def test_icma_requires_reference():
    with pytest.raises(BondError):
        DayCount.ACT_ACT_ICMA.year_fraction(date(2026, 1, 1), date(2026, 2, 1))


def test_parse_errors():
    with pytest.raises(BondError):
        DayCount.parse("ACT/999")


@pytest.mark.parametrize("freq", [1, 2, 4, 12])
def test_schedule_properties_random(freq):
    rng = random.Random(freq)
    for _ in range(300):
        issue = date(2000, 1, 1) + timedelta(days=rng.randrange(9000))
        mat = issue + timedelta(days=rng.randint(40, 9000))
        s = generate_schedule(issue, mat, freq, eom=rng.random() < .5)
        assert s[-1] == mat and s[0] <= issue < s[1]
        assert all(x < y for x, y in zip(s, s[1:]))
        gaps = [(y - x).days for x, y in zip(s, s[1:])]
        assert max(gaps) <= 12 // freq * 31 + 1            # no period longer than its nominal span


def test_eom_rule_keeps_month_ends():
    s = generate_schedule(date(2025, 5, 31), date(2026, 5, 31), 4, eom=True)
    assert s == [date(2025, 5, 31), date(2025, 8, 31), date(2025, 11, 30), date(2026, 2, 28), date(2026, 5, 31)]
    no = generate_schedule(date(2025, 5, 31), date(2026, 5, 31), 4, eom=False)
    assert date(2025, 11, 30) in no and date(2026, 2, 28) in no  # clamped but anchored on 31st, not drifting


def test_add_months_no_drift():
    assert add_months(date(2026, 5, 31), -3) == date(2026, 2, 28)
    assert add_months(date(2026, 5, 31), -6) == date(2025, 11, 30)
    assert add_months(date(2026, 5, 31), -9) == date(2025, 8, 31)


def test_business_day_adjustments():
    sat = date(2026, 12, 5)
    assert adjust(sat, BDC.FOLLOWING, "WEEKENDS") == date(2026, 12, 7)
    assert adjust(sat, BDC.PRECEDING, "WEEKENDS") == date(2026, 12, 4)
    assert adjust(sat, BDC.UNADJUSTED, "WEEKENDS") == sat
    eom_sat = date(2026, 5, 30)                       # Saturday, last business day of May is Fri 29
    assert adjust(eom_sat, BDC.MODIFIED_FOLLOWING, "WEEKENDS") == date(2026, 5, 29)
    assert not is_business_day(date(2026, 8, 15), "IN-FIXED")      # Independence Day (Saturday in 2026 -> use a weekday year)
    assert not is_business_day(date(2027, 1, 26), "IN-FIXED") and is_business_day(date(2027, 1, 26), "WEEKENDS")
