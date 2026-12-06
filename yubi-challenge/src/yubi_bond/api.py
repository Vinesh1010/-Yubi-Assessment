"""Transport-independent request handlers (unit-testable without sockets)."""
from __future__ import annotations

from datetime import date

from . import reference as ref
from .batch import benchmark, evaluate_sample, load_sample, sample_curve
from .bond import Bond, build_periods
from .curve import ZeroCurve, nelson_siegel, price_on_curve, solve_z_spread
from .errors import BondError
from .pricing import CONVENTIONS, STREET, prepare, quote_from_price, quote_from_yield, round_price
from .daycount import DayCount
from .calendars import BDC, CALENDARS


def _num(x, what):
    try:
        return float(x)
    except (TypeError, ValueError):
        raise BondError(f"{what} must be a number")


def price_request(body: dict) -> dict:
    bond = Bond.from_dict(body.get("bond") or {})
    try:
        settle = date.fromisoformat(str(body["settle"]))
    except (KeyError, ValueError):
        raise BondError("settle must be YYYY-MM-DD")
    conv = body.get("convention", STREET)
    mode, value = body.get("mode", "yield"), _num(body.get("value"), "value")
    if mode == "yield":
        q = quote_from_yield(bond, settle, value / 100.0, conv)       # UI sends percent
    elif mode in ("clean", "dirty"):
        q = quote_from_price(bond, settle, value, conv, clean=(mode == "clean"))
    else:
        raise BondError("mode must be yield | clean | dirty")
    prep = prepare(bond, settle, conv)
    y = q.yield_

    # cash flows with PVs
    rows = []
    base = 1 + y / prep.f
    for i, (d, pd, c, cx, t) in enumerate(zip(prep.dates, prep.paydates, prep.cf, prep.cf_x, prep.t)):
        df = (1 / (1 + y * t / prep.f)) if prep.simple else base ** -t
        per = build_periods(bond, settle)[i]
        rows.append({"date": d.isoformat(), "pay_date": pd.isoformat(), "coupon": float(per.coupon),
                     "principal": float(per.principal), "total": c, "t": t, "df": df, "pv": c * df})

    # price-yield curve + duration/convexity approximation
    lo, hi = max(y - 0.04, prep.y_min * 0.5 if prep.y_min < -0.2 else -0.02), y + 0.05
    grid = [lo + (hi - lo) * k / 80 for k in range(81)]
    curve = [{"y": g * 100, "clean": prep.price(g) - prep.accrued,
              "approx": q.clean + (-q.modified * q.dirty) * (g - y) + 0.5 * q.convexity * q.dirty * (g - y) ** 2}
             for g in grid]
    shocks = []
    for bp in (-200, -100, -50, -25, 25, 50, 100, 200):
        yy = y + bp / 1e4
        full = prep.price(yy) - prep.accrued
        approx = q.clean + (-q.modified * q.dirty) * (bp / 1e4) + 0.5 * q.convexity * q.dirty * (bp / 1e4) ** 2
        shocks.append({"bp": bp, "price": full, "approx": approx, "err": approx - full,
                       "pct": (full / q.clean - 1) * 100})

    oracle = ref.dirty_price(prep, y)
    out = {
        "quote": q.as_dict(), "convention": conv, "w": float(prep.w), "cashflows": rows,
        "price_yield": curve, "shocks": shocks,
        "oracle": {"dirty": str(round(oracle, 12)), "abs_err": abs(q.dirty - float(oracle)),
                   "digits": ref.PREC},
        "schedule": {"issue": bond.issue.isoformat(), "maturity": bond.maturity.isoformat(),
                     "settle": settle.isoformat(), "n_remaining": len(rows)},
    }
    cv = body.get("curve")
    if cv:
        zc = _curve(cv)
        z = solve_z_spread(bond, settle, zc, q.clean)
        d0, c0 = price_on_curve(bond, settle, zc, 0.0)
        out["curve"] = {"z_spread_bp": z * 1e4, "clean_on_curve": c0, "rich_cheap": q.clean - c0,
                        "points": [{"t": t, "zero": zc.zero(t) * 100} for t in
                                   [0.25 + k * 0.25 for k in range(0, 120)] if t <= max(zc.t[-1], 1)]}
    return out


def _curve(spec) -> ZeroCurve:
    if "points" in spec:
        return ZeroCurve([(p[0], p[1]) for p in spec["points"]])
    return ZeroCurve(nelson_siegel(spec["beta0"], spec["beta1"], spec["beta2"], spec["tau"]))


def sample_request() -> dict:
    data = load_sample()
    return {"settle": data["settle"], "bonds": data["bonds"], "curve": data["curve"],
            "options": {"day_counts": [m.value for m in DayCount], "bdc": [m.value for m in BDC],
                        "calendars": list(CALENDARS), "conventions": list(CONVENTIONS)}}


def evaluate_request() -> dict:
    return {"rows": evaluate_sample()}


def benchmark_request(n: int = 3000) -> dict:
    return benchmark(min(max(n, 200), 20000), oracle_n=min(600, n))
