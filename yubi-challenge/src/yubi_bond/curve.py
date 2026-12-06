"""Zero curve (continuous compounding), log-DF-linear interpolation, z-spread solver."""
from __future__ import annotations

import bisect
import math
from datetime import date

from .bond import Bond
from .errors import BondError
from .pricing import prepare, STREET


class ZeroCurve:
    def __init__(self, points):
        pts = sorted((float(t), float(r)) for t, r in points)
        if len(pts) < 2 or any(t <= 0 for t, _ in pts):
            raise BondError("curve needs >= 2 points with positive tenors (years)")
        if len({t for t, _ in pts}) != len(pts):
            raise BondError("duplicate curve tenors")
        self.t = [t for t, _ in pts]
        self.r = [r for _, r in pts]
        self.lnd = [-r * t for t, r in pts]            # ln DF at each knot

    def df(self, t: float) -> float:
        if t <= 0:
            return 1.0
        if t <= self.t[0]:                               # flat zero rate before first knot
            return math.exp(-self.r[0] * t)
        if t >= self.t[-1]:                              # flat zero rate after last knot
            return math.exp(-self.r[-1] * t)
        i = bisect.bisect_right(self.t, t)
        t0, t1 = self.t[i - 1], self.t[i]
        w = (t - t0) / (t1 - t0)
        return math.exp(self.lnd[i - 1] * (1 - w) + self.lnd[i] * w)

    def zero(self, t: float) -> float:
        return -math.log(self.df(t)) / t if t > 0 else self.r[0]

    def shifted(self, bp: float) -> "ZeroCurve":
        return ZeroCurve(zip(self.t, (r + bp / 1e4 for r in self.r)))


def nelson_siegel(b0: float, b1: float, b2: float, tau: float, tenors=None):
    tenors = tenors or [0.25, 0.5, 1, 2, 3, 5, 7, 10, 15, 20, 30]
    out = []
    for t in tenors:
        x = t / tau
        g = (1 - math.exp(-x)) / x
        out.append((t, b0 + b1 * g + b2 * (g - math.exp(-x))))
    return out


def price_on_curve(bond: Bond, settle: date, curve: ZeroCurve, z_spread: float = 0.0):
    """(dirty, clean) with flows discounted at DF(t)*exp(-z t), t = ACT/365 from settlement."""
    prep = prepare(bond, settle, STREET)
    dirty = 0.0
    for c, pay in zip(prep.cf, prep.paydates):
        t = max((pay - settle).days, 0) / 365.0
        dirty += c * curve.df(t) * math.exp(-z_spread * t)
    return dirty, dirty - prep.accrued


def solve_z_spread(bond: Bond, settle: date, curve: ZeroCurve, clean_price: float) -> float:
    prep = prepare(bond, settle, STREET)
    target = clean_price + prep.accrued
    f = lambda z: price_on_curve(bond, settle, curve, z)[0] - target
    lo, hi = -0.5, 0.5
    if f(lo) < 0 or f(hi) > 0:
        raise BondError("z-spread outside [-50%, +50%] - check price/curve")
    for _ in range(200):                     # price strictly decreasing in z: bisection is safe
        mid = 0.5 * (lo + hi)
        if f(mid) > 0:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-15:
            break
    return 0.5 * (lo + hi)
