# Yubi Challenge — Problem 1: High-Precision Bond Pricing Engine

Deterministic, convention-exact bond pricing with a 60-digit Decimal oracle, a safeguarded yield solver, zero-curve / z-spread pricing, and a web UI. **Runtime has zero third-party dependencies** (Python standard library only).

## Run it (one command)

```bash
make run          # docker build + run: prices the sample set, benchmarks, then serves the UI
# -> open http://localhost:8000
```

Equivalent without Docker (Python 3.11–3.13): `make local`.
End-to-end evaluation (excluding the image build) takes ≈ 15 s.

```bash
make test         # 49 tests: unit, edge-case, invariant, oracle parity, HTTP
make eval         # sample evaluation + benchmark only (writes out/evaluation.json)
```

## Architecture

```
src/yubi_bond/
  daycount.py   exact Fraction year fractions (30/360 US, 30E/360, 30E/360 ISDA, ACT/360, ACT/365F, ACT/ACT ISDA, ACT/ACT ICMA)
  calendars.py  business-day rules (FOLLOWING, MOD_FOLLOWING, PRECEDING) + holiday calendars
  schedule.py   backward coupon generation, EOM rule, short/long first stub
  bond.py       immutable, hashable Bond term sheet -> exact cash-flow Periods (amortisation supported)
  pricing.py    float64 hot path: price<->yield, accrued, Macaulay/modified duration, convexity, DV01, elasticity
  reference.py  60-digit Decimal oracle consuming the *same exact rational inputs*
  curve.py      zero curve (log-DF linear), Nelson-Siegel generator, z-spread solver
  batch.py      sample evaluation + seeded benchmark harness (all numbers measured, none hard-coded)
  synth.py      seeded random bond universe for out-of-sample / stress tests
  api.py        transport-independent handlers      server.py  stdlib HTTP server + static UI
tests/          unit, edge-case, invariant and parity suites
data/           synthetic sample evaluation set (+ Excel documentation golden case)
```

Execution flow: `Bond` → `build_periods` (exact cash flows, cached) → `prepare` (settlement-specific times, accrued; cached) → `price / derivs` (float) ⇄ `solve_yield` (bracketed Newton) ; oracle recomputes the same price in Decimal for parity.

## Conventions
* Prices are per **100 original face**. Market rounding is ROUND_HALF_UP to 4 dp, applied once at the edge.
* `STREET`: periodic compounding at coupon frequency, fractional first period, simple interest in the final period (Excel PRICE/YIELD compatible; golden-tested).
* `ACT365_ANNUAL`: effective annual yield with t = actual days / 365.
* A coupon due on the settlement date belongs to the seller (accrued = 0).
* Holidays: weekends and fixed-date Indian national holidays only; supply lunar holidays explicitly in production.

## API
`POST /api/price` `{bond, settle, mode: yield|clean|dirty, value, convention, curve?}` · `GET /api/sample` · `GET /api/evaluate` · `GET /api/benchmark?n=3000` · `GET /api/health`

## Notes
* The Docker image could not be built in the authoring sandbox (no Docker daemon); the identical steps (pinned install from `requirements.lock`, tests, `evaluate`) were executed in a clean virtualenv. Please run `make docker-test` once on your machine.
* Sample data is synthetic and illustrative. Fill in `SUBMISSION.md` header fields (name, roll number, repo URL, frozen SHA) before submitting.
