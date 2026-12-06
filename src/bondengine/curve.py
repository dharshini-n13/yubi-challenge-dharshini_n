"""Market-data layer: zero curve, curve-based valuation and z-spread.

Zero rates are continuously compounded, ACT/365F, interpolated linearly in rate and extrapolated flat.
Curve work uses float64 (market quotes are themselves approximate); contractual cash-flow maths
stays in the Decimal engine.
"""
from __future__ import annotations

import bisect
import csv
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .bond import FixedRateBond


@dataclass(frozen=True)
class ZeroCurve:
    valuation_date: date
    tenors: tuple   # year fractions (ACT/365F), strictly increasing
    rates: tuple    # continuously-compounded zero rates

    def __post_init__(self):
        if len(self.tenors) != len(self.rates) or not self.tenors:
            raise ValueError("curve needs matching, non-empty tenors and rates")
        if any(b <= a for a, b in zip(self.tenors, self.tenors[1:])):
            raise ValueError("tenors must be strictly increasing")
        if self.tenors[0] <= 0:
            raise ValueError("tenors must be positive")

    @classmethod
    def from_csv(cls, path: str | Path, valuation_date: date) -> "ZeroCurve":
        with open(path, newline="") as fh:
            rows = sorted((float(r["tenor_years"]), float(r["zero_rate"])) for r in csv.DictReader(fh))
        return cls(valuation_date, tuple(r[0] for r in rows), tuple(r[1] for r in rows))

    def zero(self, t: float) -> float:
        xs, ys = self.tenors, self.rates
        if t <= xs[0]:
            return ys[0]
        if t >= xs[-1]:
            return ys[-1]
        i = bisect.bisect_right(xs, t)
        w = (t - xs[i - 1]) / (xs[i] - xs[i - 1])
        return ys[i - 1] * (1 - w) + ys[i] * w

    def discount(self, t: float, spread: float = 0.0) -> float:
        return math.exp(-(self.zero(t) + spread) * t) if t > 0 else 1.0

    def shifted(self, bump: float) -> "ZeroCurve":
        return ZeroCurve(self.valuation_date, self.tenors, tuple(r + bump for r in self.rates))


def dirty_from_curve(bond: FixedRateBond, curve: ZeroCurve, spread: float = 0.0) -> float:
    """PV of outstanding cash flows (per 100 face) off the curve, settlement = valuation date."""
    legs = bond.legs(curve.valuation_date)
    return sum(float(a) * curve.discount((d - curve.valuation_date).days / 365.0, spread)
               for d, a in zip(legs.pay_dates, legs.amounts))


def z_spread(bond: FixedRateBond, curve: ZeroCurve, clean_price: float, tol: float = 1e-12) -> float:
    """Constant continuously-compounded spread s such that PV(curve + s) == dirty market price."""
    target = clean_price + float(bond.accrued_interest(curve.valuation_date))
    lo, hi = -0.5, 2.0
    if dirty_from_curve(bond, curve, lo) < target or dirty_from_curve(bond, curve, hi) > target:
        raise ValueError("market price is outside the range reachable by a z-spread in [-50%, +200%]")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if dirty_from_curve(bond, curve, mid) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo < tol:
            break
    return 0.5 * (lo + hi)
