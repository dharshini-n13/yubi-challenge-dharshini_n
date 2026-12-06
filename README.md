# Yubi Challenge: Problem 1, High-Precision Bond Pricing Engine

Deterministic fixed-income pricing in exact decimal arithmetic, a vectorised NumPy engine for book-scale
throughput, and an independent QuantLib oracle proving agreement to ~1e-12.

## Run it (one command, no Docker needed)

```bash
make run          # creates .venv with the exact pinned dependencies, runs everything (~1 min), writes out/report.html
```

* **WSL / Linux / macOS without make:** `./run.sh`  (needs `python3` and `python3-venv`:
  `sudo apt install python3 python3-venv make`)
* **Native Windows (cmd/PowerShell):** `run.bat`  (needs any Python 3.10 to 3.14; from python.org or the Microsoft Store)
* **Docker (optional):** `make docker-run` (builds the pinned image in `Dockerfile`)

Tested on Python 3.10, 3.12, 3.13 and 3.14.4 (any of 3.10 to 3.14 works; use whatever you already have installed).
Run the tests with `make test` (about 1 minute, 126 tests).

The demo prices 11 awkward term sheets, differential-tests against QuantLib, runs the invariant self-checks,
benchmarks 10,000 seeded bonds, fits a demand-elasticity model and writes `out/report.html` (open it in a browser).

## What it does

| Capability | Where |
|---|---|
| 6 day-counts: 30/360 Bond, 30E/360, ACT/360, ACT/365F, ACT/ACT ISDA, ACT/ACT ICMA (exact `Fraction` maths) | `daycount.py` |
| Calendars, 5 business-day conventions, EOM, backward schedules, short/long front stubs | `calendars.py`, `schedule.py` |
| Term sheets: coupon, frequency 1/2/4/12, zero coupon, adjusted pay dates, call schedules | `bond.py`, `termsheet.py` |
| Clean / dirty / accrued, YTM (safeguarded Newton + bisection), yield-to-worst | `pricing.py` |
| Macaulay & modified duration, convexity, DV01, **yield elasticity** (analytic, not bumped) | `pricing.py` |
| Vectorised engine: price, yield, risk for whole books, length-bucketed | `batch.py` |
| Market data: zero curve, curve valuation, z-spread | `curve.py` |
| **Demand elasticity** from an order book (log-log / linear OLS + bootstrap CI) | `demand.py` |
| QuantLib differential harness, self-checks, benchmark, HTML report | `parity.py`, `selfcheck.py`, `benchmark.py`, `report.py` |

## CLI

```bash
PYTHONPATH=src python -m bondengine price data/sample_bonds.json   # your own term sheets: same JSON schema
PYTHONPATH=src python -m bondengine parity --n 500                 # QuantLib differential test
PYTHONPATH=src python -m bondengine check                          # runtime invariants
PYTHONPATH=src python -m bondengine bench --n 100000               # throughput / latency
```

```python
from datetime import date; from decimal import Decimal
from bondengine import FixedRateBond, DayCount, value
b = FixedRateBond(date(2020,1,15), date(2030,1,15), Decimal("0.05"), 2, DayCount.THIRTY_360)
v = value(b, date(2020,1,15), yld="0.06")
print(v.clean, v.risk.modified_duration)       # 92.5612625698..., 7.665...
```

## Architecture

```
term sheet (JSON) --> FixedRateBond --> periods (schedule) --> Legs(amounts, tau_k, accrued)
                                                                 |                |
                                         exact Decimal engine <--+                +--> BondBook / Portfolio (float64, padded arrays)
                                         (pricing.py, 50 digits)                       price / ytm / risk, fully vectorised
                                                  ^
                                      QuantLib oracle (tests, demo) -- differential checks
```

The expensive, branchy date logic runs once per (bond, settlement) in the exact engine. The yield-dependent maths
(the part that is repeated millions of times) is branch-free NumPy over padded arrays. Both share the same `Legs`, so
they cannot disagree about dates; the test-suite shows they agree numerically to ~3e-12.

## Conventions and known limitations (stated, not hidden)

* Yield = periodically compounded at the coupon frequency (street convention). Each coupon is discounted over
  `yf(accrual_start, pay) - yf(accrual_start, previous_pay)` (settlement for the first coupon), the SIFMA/ICMA
  "period minus accrued" form, identical to QuantLib's stepwise rule. This is what makes 30/360 (not additive, and
  order-dependent around the 31st) correct with business-day-adjusted payment dates.
* Coupon = `rate x day_count_fraction(accrual period)`; ACT/ACT ICMA stubs use the notional regular period;
  long first stubs use chained quasi-coupon periods (ICMA rule 251.1), as QuantLib does.
* Parity coverage: all 6 conventions, short and long stubs, unadjusted and business-day-adjusted dates, to ~1e-11.
  Two cases cannot be oracle-checked and are excluded (documented in code): ACT/ACT ICMA with *adjusted* payment
  dates (QuantLib raises an exception) and an ACT/ACT ICMA bond whose whole life is a single sub-period stub
  (QuantLib approximates the reference period; ours follows the ICMA rule and has a unit test).
* Not implemented: floating-rate, amortising, ex-coupon periods, inflation-linked. Prices are per 100 face.
* Benchmarks were measured on a **1-core 2.3 GHz Xeon sandbox**; rerun `make bench` on your hardware.
