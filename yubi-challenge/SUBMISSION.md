# Submission

**Submission Header:** Problem 1 – High-Precision Bond Pricing Engine
**Candidate Name:** `<FULL NAME>`
**Institution & Roll Identifier:** `<VIT | ROLL NUMBER>`
**GitHub Repository Link:** `<URL>`
**Target Commit Hash:** `<SHA>`

## 1. Problem Definition
Price fixed-income instruments deterministically, at high throughput, from term-sheet conventions (day-count, schedules, stubs, amortisation, business-day rules) and market data (yield, price, zero curve). Outputs must be reproducible to rounding conventions and invertible (price ⇄ yield). "Price elasticity" is implemented as yield elasticity ε = (dP/P)/(dy/y), plus DV01, duration and convexity.

## 2. Solution Approach with Use Case
A trader/ops user opens the UI:
1. Picks a preset or enters a term sheet (dates, coupon, frequency, day-count, calendar, amortisation).
2. Enters a yield, clean or dirty price; the engine solves the other side.
3. Reads clean/dirty/accrued, risk measures, cash-flow table and PVs, price–yield profile, stress ladder, and z-spread vs a zero curve.
4. Every quote shows its parity against a 60-digit Decimal oracle.

Trade-offs: *float64 hot path + Decimal oracle* instead of Decimal everywhere (≈500× faster, error ≤ ~4e-12 per 100, rounding done once at the edge, half-up). *Exact rational schedule inputs* (Fractions) so convention bugs cannot hide inside float noise. *Stdlib only*: zero dependency risk, slower than NumPy/Rust for bulk.

## 3. User Interface Design
Single-page UI (no build step) served by the engine: live recalculation, KPI cards, SVG price–yield chart with duration/convexity overlay, cash-flow bars, curve view, stress table, and an in-browser benchmark/oracle panel.

## 4. System Architecture & Technical Approach
`P(y)=Σ CFᵢ·(1+y/f)^−(w+i)`, w = remaining fraction of the current period; last period uses simple interest `CF/(1+y·w/f)`. Alternative ACT/365 effective-annual convention (`t = days/365`). Curve pricing: `Σ CFᵢ·DF(tᵢ)·e^(−z·tᵢ)`, log-DF-linear interpolation.
- Day-counts return exact `Fraction`s (30/360 US, 30E/360, ISDA, ACT/360, ACT/365F, ACT/ACT ISDA & ICMA).
- Schedules generate backward from maturity with EOM and stub handling; accrual uses unadjusted dates, payment uses adjusted dates.
- Yield solve: safeguarded Newton (analytic dP/dy) inside a bracket; price is strictly decreasing in y, so bracketing is guaranteed. Duration, convexity are analytic.
- Caches: cash-flow periods and settlement-prepared flows are LRU-cached (frozen, hashable `Bond`).

## 5. Invariants, Concurrency & Edge Conditions
Invariants (all tested): clean + accrued = dirty; 0 ≤ accrued ≤ coupon; par bond = 100 at coupon yield; Σ principal = 100; price strictly decreasing in yield; price→yield→price round-trip ≤ 1e-9; float vs Decimal oracle ≤ 1e-9; analytic risk = finite differences; z-spread round-trip ≤ 1e-10; golden values from Excel docs (94.63436162, 6.5 %). Pricing is pure, so the server is thread-safe by construction.
Edge cases: settlement on coupon date (coupon belongs to seller), final-period simple interest, short first stub, amortisation, EOM/Feb, leap years, negative yields, zero coupon, 0.5 %–900 price extremes, NaN/∞/non-positive price, settle ≥ maturity, malformed JSON/term sheets (HTTP 400).

## 6. Empirical Benchmarks & Performance Metrics
Environment: 2 vCPU sandbox, CPython 3.13, seed 7, 8,000 random bonds (all conventions, 15 % amortising), measured by `make eval`; figures vary ±40 % run to run.
- Warm full quotes (price+risk): ≈45–75 k/s. Cold (schedule+quote): ≈1.4–2 k/s, p50 ≈0.25–0.3 ms, p99 ≈3–4 ms.
- Yield solves: ≈7.5–13 k/s; round-trip price error ≤ 1.8e-11.
- Float price vs Decimal oracle: ≈500× faster; max |Δ| 3.5e-12 over 1,500 bonds; 0 disagreements at 4 dp.
Assumptions: synthetic bonds, prices per 100 original face, T+0 style settlement date supplied by caller.

## 7. Trade-Off Analysis & Scalability Limits
Memory for speed (LRU caches). Exactness for cold-path speed (Fraction arithmetic). Runtime flexibility over compile-time optimisation (Python).
At 10× scale the bottleneck is the **cold path** (Fraction schedule build, ~0.7 ms). Remediation: cache schedule templates by (freq, day-count, maturity) and shift by integer days; integer-day arithmetic for regular periods; fan out with a process pool; move the kernel to NumPy/Rust. Warm path scales near-linearly per core. Fixed-date holidays only; lunar holidays must be supplied by the caller.

## 8. AI Assistance Audit Log (Mandatory)
Tools: Claude (Sonnet 5.5) in Cowork for design, code and test drafting; pytest and a Decimal oracle as independent checks. *(Candidate: edit to match your own usage.)*
- **Bug 1 – overflow.** AI bracketed yield at `−0.999999·f`; for 30-year bonds `base**-t` overflowed. Diagnosis: the singularity makes price astronomically large. Fix: start at `−0.5f` and walk toward the bound, treating overflow as +∞.
- **Bug 2 – wrong test oracle.** AI asserted 30/360 Feb-28→Mar-31 = 33 days; NASD rules give 30. The code was right, the expectation wrong; verified by hand against the rule.
- **Bug 3 – late validation.** Amortisation dates were checked at first pricing; a test showed invalid sheets constructing silently. Fix: validate at construction.
- **Performance.** First cut built every period since issue; profiling showed 4 s/1.5 k bonds; fix: skip settled periods.
