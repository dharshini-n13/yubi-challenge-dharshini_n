# Problem 1: High-Precision Bond Pricing Engine

**Candidate Name:** [YOUR FULL NAME]
**Institution & Roll Identifier:** [COLLEGE NAME | ROLL NUMBER]
**GitHub Repository Link:** [URL]
**Target Commit Hash:** [FULL SHA]

## 1. Problem Definition
Price fixed-income instruments deterministically from term-sheet conventions: day counts, schedules, accrued interest, price↔yield, risk, and price elasticity, at book scale. Two engines share one date layer, exact (Decimal) and vectorised (float64), both checked against an independent oracle.

## 2. Solution Approach with use case
A desk loads JSON term sheets with a quote (yield or clean price):
1. Term sheet is validated (unknown fields, bad dates, unsupported combos fail loudly).
2. The schedule is generated backward from maturity; payment dates are business-day adjusted.
3. The engine returns clean/dirty/accrued, YTM, yield-to-worst, duration, convexity, DV01, elasticity.
4. For a book, cash flows are compiled once, then repriced at array speed as quotes move.

**Trade-off.** Exact Decimal for contractual maths vs float64 for throughput: a 12,500× speed gap, bridged by compile-once. Float is used only where inputs are approximate (quotes, curves).

## 3. User Interface
CLI (`price`, `parity`, `check`, `bench`, `demo`) and a self-contained, dependency-free HTML report.

## 4. System Architecture & Technical Approach
**Formulation.** With b = 1 + y/f and cumulative times T_k: DF_k = b^(−f·T_k); P = ΣCF_k·DF_k; clean = P − accrued. Derivatives are analytic: P′ = −ΣCF·DF·T/b, P″ = ΣCF·DF·(T²/b² + T/(f·b²)). Modified duration = −P′/P, convexity = P″/P, DV01 = −P′·1bp. **Yield elasticity** (dP/P)/(dy/y) = −ModDur·y. **Demand elasticity** (dQ/Q)/(dP/P) is fitted from an order book (log-log OLS, bootstrap CI). Both readings of "price elasticity" are provided because the brief is ambiguous.

**Choices.** `Fraction` for day counts (no float drift); schedule dates anchored on maturity (no month-end drift); safeguarded Newton (bracket + bisection) that raises `SolverError` rather than return a wrong yield; length-bucketed arrays so 360-flow monthly bonds do not inflate memory for 2-flow bonds.

## 5. Invariants, Concurrency & Edge Conditions
**Guaranteed:** determinism (identical SHA-256 across processes and PYTHONHASHSEED values); immutable term sheets; private Decimal context (caller's precision cannot change results; tested with 8 threads); price strictly decreasing in yield; yield(price(y)) = y to 1e-20; par bond prices at 100; analytic duration equals finite difference; vectorised = exact within 3e-12; non-convergence is flagged (NaN + mask), never silent.
**Targeted:** leap days, non-leap 2100, 30/360 month-end rules, EOM roll, short/long stubs, settlement on a coupon date, one remaining cash flow, negative and 60% yields, prices 0.01 to 1000, NaN/negative prices, malformed term sheets. 124 tests incl. derandomised Hypothesis properties.

## 6. Empirical Benchmarks
Environment: 1 core, Xeon 2.3 GHz, Python 3.12.3, NumPy 2.2.6; 50,000 bonds, seed 42, 6 day counts, frequencies 1/2/4/12, tenors to 30y, random stubs.
- **QuantLib 1.44 parity** (random bonds, all conventions): 5,500 bonds, short/long stubs, adjusted dates: max |Δ| 1e-11 price, 2e-14 yield, 6e-13 duration, 2e-11 convexity.
- Vectorised: **5.2M** prices/s, **108k** yield solves/s, 1.7M full risk sets/s; 1,000-bond refresh p50 0.21 ms, p99 0.32 ms; 100% solver convergence.
- Exact engine: 414 prices/s (p50 1.1 ms, p99 17 ms); yield solve p50 10.5 ms, p99 165 ms.
- Compile (dates→arrays): 5,300 bonds/s.
Full output: `docs/benchmark_results.json` (sandbox numbers, not production claims).

## 7. Trade-Off Analysis & Scalability Limits
**At 10× (500k bonds):** compile (single-threaded Python/Decimal date logic) becomes the bottleneck at ~95 s versus <0.1 s to reprice. Remedy: cache schedules, compile in a process pool, or move the date layer to Rust. The exact solver's p99 (165 ms) comes from 360-flow monthly bonds; remedy: seed one exact Newton step from the float result. Chunking bounds memory.
**Known gaps:** adjusted-date ICMA and single-stub ICMA cannot be oracle-checked (QuantLib raises or approximates); no floating-rate or amortising bonds.

## 8. AI Assistance Audit Log
**Tools:** Claude (chat) for scaffolding, code and tests. [Edit this list to match what you actually used.]
**Flaws found:**
1. *Wrong first-period discounting.* The AI discounted the first cash flow with a fresh day count from settlement. Parity failed on 11/1500 30/360 bonds settling on the 31st: QuantLib's implied first τ was 259/360, not 260/360 (period − accrued, as 30/360 is not additive). Fixed.
2. *Muddled solver code:* no-op lines in the lower-bracket loop; rewritten as halving toward y = −f.
3. *Wrong test precision:* 50-digit Decimals subtracted at 28 digits; fixed with the engine context.
4. *Anchored vs chained quasi-periods.* Long-stub ICMA quasi-periods were anchored on the end date; parity failed on month-end maturities. QuantLib chains them; adopted.
5. *Wrong guess at the oracle's rule.* My adjusted-date 30/360 discounting disagreed with QuantLib on 0.5% of segments; curve-fitting hypotheses failed. QuantLib's `getStepwiseDiscountTime` source gave the exact rule (and showed 30/360 is order-dependent); now exact to 1e-11.
6. *Trusting the oracle blindly.* A single-stub ICMA mismatch (0.1 price) was QuantLib approximating; verified against the ICMA rule, excluded, unit-tested.
