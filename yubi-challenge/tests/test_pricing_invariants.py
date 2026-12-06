"""Core invariants: textbook/Excel golden values, monotonicity, parity, round-trip, edge cases."""
import random
from datetime import date, timedelta
from fractions import Fraction

import pytest

from yubi_bond import (ACT365, STREET, Bond, BondError, prepare, quote_from_price, quote_from_yield,
                       round_price, solve_yield)
from yubi_bond import reference as ref
from yubi_bond.bond import build_periods
from yubi_bond.synth import random_bond


def B(**kw):
    d = dict(issue_date="2020-01-01", maturity_date="2030-01-01", coupon=5, frequency=2)
    d.update(kw)
    return Bond.from_dict(d)


# ---------------------------------------------------------------- golden values
def test_textbook_10y_5pct_at_6pct():
    q = quote_from_yield(B(), date(2020, 1, 1), 0.06)
    assert abs(q.clean - 92.5612625698) < 1e-9          # 2.5*(1-1.03^-20)/0.03 + 100*1.03^-20
    assert str(round_price(q.clean)) == "92.5613"


def test_excel_price_documentation_case():
    b = B(issue_date="2007-11-15", maturity_date="2017-11-15", coupon=5.75)
    q = quote_from_yield(b, date(2008, 2, 15), 0.065)
    assert abs(q.clean - 94.63436162) < 5e-9
    assert abs(q.accrued - 1.4375) < 1e-12


def test_excel_yield_documentation_case():
    b = B(issue_date="2006-11-15", maturity_date="2016-11-15", coupon=5.75)
    assert abs(quote_from_price(b, date(2008, 2, 15), 95.04287).yield_ - 0.065) < 1e-7


def test_par_bond_prices_at_par_on_coupon_date():
    for dc in ("30/360", "30E/360", "ACT/ACT ICMA"):
        q = quote_from_yield(B(day_count=dc), date(2022, 7, 1), 0.05)
        assert abs(q.clean - 100) < 1e-10 and q.accrued == 0


def test_zero_coupon_closed_form():
    b = B(coupon=0, frequency=1, day_count="ACT/365F", issue_date="2026-03-10", maturity_date="2029-03-10")
    s = date(2026, 12, 8)
    q = quote_from_yield(b, s, 0.08, ACT365)
    t = (date(2029, 3, 10) - s).days / 365
    assert abs(q.dirty - 100 * 1.08 ** -t) < 1e-10 and q.accrued == 0


# ---------------------------------------------------------------- structural invariants
def test_clean_plus_accrued_is_dirty_and_accrued_bounded():
    rng = random.Random(11)
    for _ in range(400):
        b, s = random_bond(rng)
        q = quote_from_yield(b, s, rng.uniform(0, .12))
        assert abs(q.clean + q.accrued - q.dirty) < 1e-12
        cur = build_periods(b, s)[0]
        assert -1e-12 <= q.accrued <= float(cur.coupon) + 1e-12


def test_cashflows_sum_principal_to_face():
    rng = random.Random(5)
    for _ in range(300):
        b, _s = random_bond(rng)
        assert sum(p.principal for p in build_periods(b)) == 100


def test_price_strictly_decreasing_in_yield():
    rng = random.Random(3)
    for _ in range(200):
        b, s = random_bond(rng)
        p = prepare(b, s, STREET)
        ys = sorted(rng.uniform(-0.02, 0.3) for _ in range(8))
        ps = [p.price(y) for y in ys]
        assert all(x > z for x, z in zip(ps, ps[1:]))


def test_accrued_zero_on_coupon_date_and_ex_flows_excluded():
    b = B()
    q = quote_from_yield(b, date(2025, 7, 1), 0.05)
    assert q.accrued == 0
    assert prepare(b, date(2025, 7, 1)).dates[0] == date(2026, 1, 1)        # coupon due *today* belongs to seller


def test_amortising_bond_principal_and_coupon_on_outstanding():
    b = B(issue_date="2026-01-15", maturity_date="2031-01-15", coupon=8,
          amortization=[{"date": "2029-01-15", "pct": 20}, {"date": "2030-01-15", "pct": 30}])
    per = build_periods(b)
    assert [float(p.outstanding) for p in per][-1] == 50.0 and per[0].outstanding == 100
    assert sum(p.principal for p in per if p.pe < date(2031, 1, 15)) == 50
    assert per[-1].principal == 50
    assert per[-1].coupon == Fraction(50) * Fraction(8, 100) / 2


def test_first_stub_accrual_counts_from_issue_only():
    b = B(issue_date="2026-10-20", maturity_date="2031-06-30", coupon=8, day_count="ACT/ACT ICMA")
    per = build_periods(b)
    first = per[0]
    assert first.start == date(2026, 10, 20) and first.ps < first.start
    assert first.coupon < Fraction(4)                                   # short stub pays less than a full coupon


def test_final_coupon_period_uses_simple_interest():
    b = B(issue_date="2021-02-20", maturity_date="2027-02-20", coupon=6.5)
    p = prepare(b, date(2026, 12, 8))
    assert p.simple and len(p.cf) == 1
    y = 0.07
    assert abs(p.price(y) - p.cf[0] / (1 + y * p.t[0] / 2)) < 1e-14


# ---------------------------------------------------------------- numerical parity
def test_float_vs_decimal_oracle_parity_out_of_sample():
    rng = random.Random(2024)
    worst = 0.0
    for _ in range(800):
        b, s = random_bond(rng)
        for conv in (STREET, ACT365):
            y = rng.uniform(-0.01, 0.2)
            p = prepare(b, s, conv)
            worst = max(worst, abs(p.price(y) - float(ref.dirty_price(p, y))))
    assert worst < 1e-9


def test_yield_solver_matches_decimal_bisection():
    rng = random.Random(8)
    for _ in range(40):
        b, s = random_bond(rng)
        p = prepare(b, s, STREET)
        y = rng.uniform(0, .15)
        target = p.price(y)
        assert abs(solve_yield(p, target) - float(ref.solve_yield(p, ref_dec(target)))) < 1e-10


def ref_dec(x):
    from decimal import Decimal
    return Decimal(x)


def test_price_yield_roundtrip_stress():
    rng = random.Random(99)
    for _ in range(1500):
        b, s = random_bond(rng)
        conv = rng.choice((STREET, ACT365))
        y = rng.choice((rng.uniform(-0.03, 0.4), rng.uniform(0, 0.001), rng.uniform(0.5, 0.9)))
        p = prepare(b, s, conv)
        try:
            target = p.price(y)
        except OverflowError:
            continue
        got = solve_yield(p, target)
        assert abs(p.price(got) - target) <= 1e-9 * max(1, target)


def test_duration_and_convexity_match_finite_differences():
    rng = random.Random(21)
    h = 1e-5
    for _ in range(200):
        b, s = random_bond(rng)
        y = rng.uniform(0.01, .12)
        p = prepare(b, s, STREET)
        q = quote_from_yield(b, s, y)
        P0, Pu, Pd = p.price(y), p.price(y + h), p.price(y - h)
        assert abs(q.modified - (-(Pu - Pd) / (2 * h) / P0)) < 1e-5 * max(1, q.modified)
        assert abs(q.convexity - ((Pu - 2 * P0 + Pd) / h ** 2 / P0)) < 2e-3 * max(1, abs(q.convexity))
        assert abs(q.dv01 - (Pd - Pu) / 2 / h / 1e4) < 1e-6 * max(1, P0)


def test_macaulay_between_zero_and_maturity_and_zero_coupon_equals_tenor():
    b = B(coupon=0, frequency=1, day_count="ACT/365F", issue_date="2026-03-10", maturity_date="2029-03-10")
    s = date(2026, 12, 8)
    q = quote_from_yield(b, s, 0.08, ACT365)
    assert abs(q.macaulay - (date(2029, 3, 10) - s).days / 365) < 1e-12


# ---------------------------------------------------------------- rounding & input hardening
def test_round_half_up_not_bankers_not_binary():
    assert str(round_price(100.00005)) == "100.0001"      # binary repr would round down, banker's would too
    assert str(round_price(0.00015)) == "0.0002"
    assert str(round_price(99.99995)) == "100.0000"


@pytest.mark.parametrize("bad", [
    dict(maturity_date="2019-01-01"), dict(frequency=3), dict(coupon=-1), dict(day_count="X"),
    dict(calendar="MARS"), dict(issue_date="not-a-date"),
    dict(amortization=[{"date": "2025-03-03", "pct": 10}]),
    dict(amortization=[{"date": "2025-01-01", "pct": 100}]),
])
def test_invalid_term_sheets_rejected(bad):
    with pytest.raises(BondError):
        B(**bad)


def test_settlement_bounds_and_bad_prices_rejected():
    b = B()
    with pytest.raises(BondError):
        quote_from_yield(b, date(2030, 1, 1), 0.05)
    with pytest.raises(BondError):
        quote_from_yield(b, date(2019, 12, 31), 0.05)
    for bad in (0, -5, float("nan"), float("inf")):
        with pytest.raises(BondError):
            quote_from_price(b, date(2024, 1, 1), bad)
    with pytest.raises(BondError):
        quote_from_price(b, date(2024, 1, 1), 1e12)


def test_extreme_prices_still_solve():
    b = B(maturity_date="2060-01-01", coupon=0.1)
    for price in (0.5, 5, 30, 100, 300, 900):
        q = quote_from_price(b, date(2024, 1, 1), price)
        assert abs(q.clean - price) < 1e-7
