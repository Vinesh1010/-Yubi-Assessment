"""Float fast path: price <-> yield, accrued, duration, convexity, DV01, elasticity.

Yield conventions
  STREET      : periodic compounding at the coupon frequency with a fractional first
                period (ICMA/ISMA, Excel PRICE/YIELD). Last coupon period -> simple interest.
  ACT365_ANNUAL: effective annual yield, t = actual days / 365 (common in Indian
                corporate-bond / G-Sec screens).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from functools import lru_cache

from .bond import Bond, build_periods
from .errors import BondError

STREET, ACT365 = "STREET", "ACT365_ANNUAL"
CONVENTIONS = (STREET, ACT365)


class Prepared:
    """Settlement-specific, yield-independent data. Immutable; cached per (bond, settle, conv)."""
    __slots__ = ("bond", "settle", "conv", "f", "simple", "cf", "t", "accrued", "w",
                 "cf_x", "t_x", "accrued_x", "dates", "paydates", "y_min")

    def price(self, y: float) -> float:
        """Dirty price per 100 original face."""
        if self.simple:
            return self.cf[0] / (1.0 + y * self.t[0] / self.f)
        base = 1.0 + y / self.f
        if base <= 0:
            raise BondError("yield below the compounding floor")
        return math.fsum(c * base ** -t for c, t in zip(self.cf, self.t))

    def derivs(self, y: float):
        """(P, dP/dy, d2P/dy2)."""
        f = self.f
        if self.simple:
            a = self.t[0] / f
            den = 1.0 + y * a
            c = self.cf[0]
            return c / den, -c * a / den ** 2, 2 * c * a * a / den ** 3
        base = 1.0 + y / f
        if base <= 0:
            raise BondError("yield below the compounding floor")
        p = d1 = d2 = 0.0
        ps, d1s, d2s = [], [], []
        for c, t in zip(self.cf, self.t):
            v = c * base ** -t
            ps.append(v)
            d1s.append(-v * t / (f * base))
            d2s.append(v * t * (t + 1) / (f * f * base * base))
        return math.fsum(ps), math.fsum(d1s), math.fsum(d2s)


@lru_cache(maxsize=65536)
def prepare(bond: Bond, settle: date, conv: str = STREET) -> Prepared:
    if conv not in CONVENTIONS:
        raise BondError(f"yield convention must be one of {CONVENTIONS}")
    if settle < bond.issue:
        raise BondError("settlement before issue date (when-issued trades unsupported)")
    if settle >= bond.maturity:
        raise BondError("settlement on/after maturity - nothing to price")
    periods = build_periods(bond, settle)
    cur = periods[0]
    dc = bond.day_count
    a = Fraction(dc.days(cur.ps, settle), dc.days(cur.ps, cur.pe))      # elapsed fraction
    w = 1 - a
    accrued_x = cur.outstanding * bond.rate * dc.year_fraction(
        cur.start, settle, ref=(cur.ps, cur.pe), freq=bond.freq)
    rem = periods
    p = Prepared()
    p.bond, p.settle, p.conv = bond, settle, conv
    p.cf_x = tuple(r.coupon + r.principal for r in rem)
    if conv == STREET:
        p.f = bond.freq
        p.t_x = tuple(w + m for m in range(len(rem)))
        p.simple = len(rem) == 1
    else:
        p.f = 1
        p.t_x = tuple(Fraction(max((r.pay - settle).days, 0), 365) for r in rem)
        p.simple = False
    p.accrued_x, p.w = accrued_x, w
    p.cf = tuple(float(c) for c in p.cf_x)
    p.t = tuple(float(t) for t in p.t_x)
    p.accrued = float(accrued_x)
    p.dates = tuple(r.pe for r in rem)
    p.paydates = tuple(r.pay for r in rem)
    p.y_min = (-0.999999 * p.f) if not p.simple else -0.999999 / float(w / p.f if w else Fraction(1, p.f))
    return p


def round_price(x: float, dp: int = 4) -> Decimal:
    """Market price rounding: ROUND_HALF_UP on the decimal repr (never banker's, never binary-tie)."""
    return Decimal(repr(x)).quantize(Decimal(1).scaleb(-dp), rounding=ROUND_HALF_UP)


def solve_yield(prep: Prepared, dirty: float, tol: float = 1e-14) -> float:
    """Safeguarded Newton (rtsafe): analytic derivative, bisection fallback inside a bracket.

    Price is strictly decreasing in yield for non-negative cash flows, so the bracket
    [lo, hi] is guaranteed to contain the unique root.
    """
    if not (dirty > 0 and math.isfinite(dirty)):
        raise BondError("price must be a positive finite number")
    def safe(y: float) -> float:
        try:
            return prep.price(y)
        except OverflowError:
            return math.inf

    lo = max(prep.y_min, -0.5 * prep.f)
    while safe(lo) < dirty:                       # walk toward the singularity at y_min
        nxt = 0.5 * (lo + prep.y_min)
        if nxt - lo < 1e-9:
            raise BondError("price too high: implies a yield below the lower bound")
        lo = nxt
    hi = 0.5
    while prep.price(hi) > dirty:
        hi *= 2
        if hi > 1e6:
            raise BondError("price too low: no yield found")
    y = min(max(0.05, lo + 1e-9), hi)
    for _ in range(200):
        p, d1, _ = prep.derivs(y)
        err = p - dirty
        if abs(err) < 1e-13 * max(1.0, dirty):
            return y
        if err > 0:
            lo = y
        else:
            hi = y
        step_ok = d1 != 0
        yn = y - err / d1 if step_ok else float("nan")
        if not (lo < yn < hi):
            yn = 0.5 * (lo + hi)
        if abs(yn - y) < tol:
            return yn
        y = yn
    return y


@dataclass(frozen=True)
class Quote:
    yield_: float
    clean: float
    dirty: float
    accrued: float
    macaulay: float
    modified: float
    convexity: float
    dv01: float            # price change per 1bp, per 100 face
    elasticity: float      # (dP/P)/(dy/y)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["yield"] = d.pop("yield_")
        d["clean_rounded"] = str(round_price(self.clean))
        d["dirty_rounded"] = str(round_price(self.dirty))
        d["accrued_rounded"] = str(round_price(self.accrued, 6))
        return d


def quote_from_yield(bond: Bond, settle: date, y: float, conv: str = STREET) -> Quote:
    prep = prepare(bond, settle, conv)
    p, d1, d2 = prep.derivs(y)
    mod = -d1 / p
    if prep.simple:
        mac = float(prep.t_x[0] / prep.f)
    else:
        mac = mod * (1.0 + y / prep.f)
    return Quote(y, p - prep.accrued, p, prep.accrued, mac, mod, d2 / p, -d1 / 1e4, -mod * y)


def quote_from_price(bond: Bond, settle: date, price: float, conv: str = STREET,
                     clean: bool = True) -> Quote:
    prep = prepare(bond, settle, conv)
    dirty = price + prep.accrued if clean else price
    return quote_from_yield(bond, settle, solve_yield(prep, dirty), conv)
