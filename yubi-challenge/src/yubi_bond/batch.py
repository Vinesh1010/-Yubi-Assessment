"""Batch evaluation + benchmark harness (all numbers it prints are measured, never hard-coded)."""
from __future__ import annotations

import json
import os
import platform
import random
import statistics
import sys
import time
from datetime import date
from pathlib import Path

from . import reference as ref
from .bond import Bond
from .curve import ZeroCurve, nelson_siegel, price_on_curve, solve_z_spread
from .pricing import STREET, prepare, quote_from_price, quote_from_yield, round_price, solve_yield
from .synth import random_bond

DATA = Path(os.environ.get("YUBI_DATA", Path(__file__).resolve().parents[2] / "data"))


def load_sample() -> dict:
    return json.loads((DATA / "sample_bonds.json").read_text())


def sample_curve(spec: dict) -> ZeroCurve:
    return ZeroCurve(nelson_siegel(spec["beta0"], spec["beta1"], spec["beta2"], spec["tau"]))


def evaluate_sample() -> list[dict]:
    data = load_sample()
    curve = sample_curve(data["curve"])
    rows = []
    for item in data["bonds"]:
        bond = Bond.from_dict(item)
        settle = date.fromisoformat(item.get("settle", data["settle"]))
        conv = item.get("yield_convention", data.get("yield_convention_default", STREET))
        q = quote_from_yield(bond, settle, item["yield"], conv) if "yield" in item else \
            quote_from_price(bond, settle, item["clean_price"], conv)
        prep = prepare(bond, settle, conv)
        oracle = ref.dirty_price(prep, q.yield_)
        z = solve_z_spread(bond, settle, curve, q.clean)
        rt = quote_from_price(bond, settle, float(round_price(q.clean, 12)), conv).yield_
        rows.append({
            "name": bond.name, "settle": settle.isoformat(), "convention": conv,
            "yield": q.yield_, "clean": q.clean, "dirty": q.dirty, "accrued": q.accrued,
            "clean_rounded": str(round_price(q.clean)), "modified": q.modified, "macaulay": q.macaulay,
            "convexity": q.convexity, "dv01": q.dv01, "z_spread_bp": z * 1e4,
            "oracle_abs_err": abs(q.dirty - float(oracle)), "roundtrip_yield_err": abs(rt - q.yield_),
            "expected_clean": item.get("expected_clean"),
        })
    return rows


def _universe(n: int, seed: int):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        b, s = random_bond(rng)
        out.append((b, s, rng.choice((STREET, STREET, "ACT365_ANNUAL")), rng.uniform(0.0, 0.14)))
    return out


def benchmark(n: int = 20000, seed: int = 7, oracle_n: int = 1500) -> dict:
    uni = _universe(n, seed)
    prepare.cache_clear()
    from .bond import build_periods
    build_periods.cache_clear()

    # 1) cold: schedule + cash flows + pricing, per bond, with per-call latency
    lat = []
    t0 = time.perf_counter()
    for b, s, c, y in uni:
        a = time.perf_counter_ns()
        quote_from_yield(b, s, y, c)
        lat.append(time.perf_counter_ns() - a)
    cold = time.perf_counter() - t0
    lat_us = sorted(x / 1e3 for x in lat)
    pct = lambda p: lat_us[min(len(lat_us) - 1, int(p * len(lat_us)))]

    # 2) warm: cash flows cached (typical intraday re-pricing as yields tick)
    t0 = time.perf_counter()
    for b, s, c, y in uni:
        quote_from_yield(b, s, y + 0.0001, c)
    warm = time.perf_counter() - t0

    # 3) price -> yield solves
    prices = [(b, s, c, prepare(b, s, c).price(y) - prepare(b, s, c).accrued) for b, s, c, y in uni]
    t0 = time.perf_counter()
    solved = [quote_from_price(b, s, p, c).yield_ for b, s, c, p in prices]
    solve_t = time.perf_counter() - t0
    rt = max(abs(prepare(b, s, c).price(yy) - prepare(b, s, c).price(y0))
             for (b, s, c, y0), yy in zip(uni[:5000], solved[:5000]))

    # 4) Decimal oracle baseline + parity
    sub = uni[:oracle_n]
    t0 = time.perf_counter()
    oracle = [ref.dirty_price(prepare(b, s, c), y) for b, s, c, y in sub]
    dec_t = time.perf_counter() - t0
    t0 = time.perf_counter()
    fast = [prepare(b, s, c).price(y) for b, s, c, y in sub]
    fast_t = time.perf_counter() - t0
    parity = max(abs(f - float(o)) for f, o in zip(fast, oracle))
    rounded_mismatch = sum(1 for f, o in zip(fast, oracle) if round_price(f) != round(o, 4)
                           and abs(f - float(o)) > 1e-9)

    return {
        "environment": {"python": sys.version.split()[0], "platform": platform.platform(),
                        "cpus": os.cpu_count(), "seed": seed, "bonds": n},
        "cold_quotes_per_sec": n / cold, "warm_quotes_per_sec": n / warm,
        "latency_us": {"p50": pct(0.5), "p90": pct(0.9), "p99": pct(0.99), "max": lat_us[-1]},
        "yield_solves_per_sec": n / solve_t,
        "roundtrip_max_price_err": rt,
        "decimal_baseline_prices_per_sec": len(sub) / dec_t,
        "float_prices_per_sec": len(sub) / fast_t,
        "speedup_vs_decimal": (len(sub) / fast_t) / (len(sub) / dec_t),
        "parity_max_abs_err_vs_60digit_oracle": parity,
        "parity_samples": len(sub),
        "rounding_disagreements_at_4dp": rounded_mismatch,
        "unique_cashflow_sets": build_periods.cache_info().currsize,
    }
