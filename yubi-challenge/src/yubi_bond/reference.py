"""Arbitrary-precision (Decimal, 60 digits) reference implementation.

Consumes the *exact rational* inputs from ``prepare`` so it is an independent oracle
for the float path: only the arithmetic differs, never the conventions.
"""
from __future__ import annotations

from decimal import Decimal, localcontext
from fractions import Fraction

from .pricing import Prepared

PREC = 60


def _dec(x: Fraction) -> Decimal:
    return Decimal(x.numerator) / Decimal(x.denominator)


def dirty_price(prep: Prepared, y) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = PREC
        y = Decimal(y)  # exact binary value of the float input
        f = Decimal(prep.f)
        if prep.simple:
            return _dec(prep.cf_x[0]) / (1 + y * _dec(prep.t_x[0]) / f)
        base = 1 + y / f
        total = Decimal(0)
        for c, t in zip(prep.cf_x, prep.t_x):
            total += _dec(c) * base ** (-_dec(t))
        return total


def solve_yield(prep: Prepared, dirty) -> Decimal:
    """Bisection to 1e-40 - slow but trivially correct."""
    with localcontext() as ctx:
        ctx.prec = PREC
        dirty = Decimal(dirty)
        lo, hi = Decimal(prep.y_min), Decimal("0.5")
        while dirty_price(prep, hi) > dirty:
            hi *= 2
        for _ in range(180):
            mid = (lo + hi) / 2
            if dirty_price(prep, mid) > dirty:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2
