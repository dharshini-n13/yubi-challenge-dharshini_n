"""Runtime invariant self-checks (also surfaced in the demo report). Deterministic, seeded."""
from __future__ import annotations

import hashlib
import random
from datetime import date
from decimal import Decimal

import numpy as np

from .batch import Portfolio
from .bond import FixedRateBond
from .daycount import DayCount
from .pricing import clean_price, dirty_price, risk_metrics, yield_to_maturity
from .synthetic import random_bond, random_settlement, random_yield


def _fingerprint(seed: int, n: int = 60) -> str:
    rng = random.Random(seed)
    h = hashlib.sha256()
    for _ in range(n):
        b = random_bond(rng)
        s = random_settlement(rng, b)
        y = random_yield(rng)
        h.update(str(clean_price(b, s, y)).encode())
    return h.hexdigest()[:16]


def run_selfchecks(seed: int = 5, n: int = 200) -> list[dict]:
    rng = random.Random(seed)
    res = []

    def record(name, ok, detail):
        res.append({"name": name, "passed": bool(ok), "detail": detail})

    # 1. par bond prices at 100 when yield == coupon on a coupon date (any convention with additive periods)
    worst = Decimal(0)
    for dc in DayCount:
        b = FixedRateBond(date(2020, 1, 15), date(2030, 1, 15), Decimal("0.065"), 2, dc)
        worst = max(worst, abs(clean_price(b, date(2020, 1, 15), "0.065") - 100) if dc in
                    (DayCount.THIRTY_360, DayCount.THIRTY_E_360, DayCount.ACT_ACT_ICMA) else Decimal(0))
    record("par bond: price(coupon) = 100 (30/360, 30E/360, ACT/ACT ICMA)", worst < Decimal("1e-40"), f"max |P-100| = {float(worst):.1e}")

    # 2. price -> yield -> price round trip
    worst = Decimal(0)
    cases = [(random_bond(rng),) for _ in range(n)]
    for (b,) in cases:
        s, y = random_settlement(rng, b), random_yield(rng)
        c = clean_price(b, s, y)
        worst = max(worst, abs(yield_to_maturity(b, s, clean=c) - y))
    record(f"round-trip yield(price(y)) = y over {n} random bonds", worst < Decimal("1e-20"), f"max |dy| = {float(worst):.1e}")

    # 3. monotone: price strictly decreasing in yield
    viol = 0
    for (b,) in cases[:60]:
        s = random_settlement(rng, b)
        ps = [dirty_price(b, s, Decimal(k) / 200) for k in range(-10, 40)]
        viol += sum(1 for a, c in zip(ps, ps[1:]) if not c < a)
    record("price strictly decreasing in yield (60 bonds x 50 yields)", viol == 0, f"{viol} violations")

    # 4. analytic duration == finite-difference derivative of exact price
    worst = 0.0
    for (b,) in cases[:40]:
        s, y = random_settlement(rng, b), random_yield(rng)
        h = Decimal("1e-8")
        fd = -(dirty_price(b, s, y + h) - dirty_price(b, s, y - h)) / (2 * h) / dirty_price(b, s, y)
        worst = max(worst, abs(float(fd - risk_metrics(b, s, y).modified_duration)))
    record("analytic modified duration = central finite difference", worst < 1e-6, f"max diff = {worst:.1E}")

    # 5. vectorised engine == exact engine
    rng2 = random.Random(seed + 1)
    bonds = [random_bond(rng2) for _ in range(300)]
    setts = [random_settlement(rng2, b) for b in bonds]
    ys = [random_yield(rng2) for _ in bonds]
    pf = Portfolio.compile(bonds, setts)
    vec = pf.clean(np.array([float(v) for v in ys]))
    ex = np.array([float(clean_price(b, s, y)) for b, s, y in zip(bonds, setts, ys)])
    d = float(np.max(np.abs(vec - ex)))
    record("vectorised engine == exact Decimal engine (300 bonds)", d < 1e-9, f"max |dP| = {d:.1E}")

    # 6. determinism
    a, b2 = _fingerprint(seed), _fingerprint(seed)
    record("deterministic: identical SHA-256 fingerprint across runs", a == b2, a)
    return res
