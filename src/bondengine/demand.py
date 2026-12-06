"""Price elasticity of demand for a bond issue (primary-market bid book).

Two meanings of "price elasticity" matter for bonds; the engine exposes both:

1. Yield elasticity of price   ``(dP/P)/(dy/y) = -ModDur * y``        -> ``pricing.risk_metrics``
2. Elasticity of *demand*      ``(dQ/Q)/(dP/P)``                       -> this module

Given an order book of (price, cumulative quantity demanded) we fit either a constant-elasticity
(log-log) or a linear demand curve by OLS and report the elasticity with a bootstrap interval, plus
the proceeds-maximising price for a linear book (``P* = a / 2b``).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class DemandFit:
    model: str
    elasticity: float          # point elasticity at the mean price
    ci95: tuple                # bootstrap (2.5 %, 97.5 %)
    r2: float
    revenue_max_price: float | None
    intercept: float
    slope: float

    def demand(self, price: float) -> float:
        if self.model == "loglog":
            return float(np.exp(self.intercept) * price ** self.slope)
        return max(self.intercept + self.slope * price, 0.0)


def _fit(model: str, p: np.ndarray, q: np.ndarray):
    x, yv = (np.log(p), np.log(q)) if model == "loglog" else (p, q)
    A = np.vstack([np.ones_like(x), x]).T
    (a, b), *_ = np.linalg.lstsq(A, yv, rcond=None)
    pred = a + b * x
    ss_res = float(((yv - pred) ** 2).sum())
    ss_tot = float(((yv - yv.mean()) ** 2).sum())
    return a, b, (1 - ss_res / ss_tot) if ss_tot > 0 else 1.0


def _elasticity(model: str, a: float, b: float, p_ref: float) -> float:
    if model == "loglog":
        return b
    q = a + b * p_ref
    return b * p_ref / q if q > 0 else float("-inf")


def fit_demand(prices, quantities, model: str = "loglog", n_boot: int = 500, seed: int = 0) -> DemandFit:
    p = np.asarray(prices, dtype=float)
    q = np.asarray(quantities, dtype=float)
    if p.shape != q.shape or p.size < 3:
        raise ValueError("need >= 3 matching (price, quantity) observations")
    if (p <= 0).any() or (q <= 0).any():
        raise ValueError("prices and quantities must be positive")
    if model not in ("loglog", "linear"):
        raise ValueError("model must be 'loglog' or 'linear'")
    a, b, r2 = _fit(model, p, q)
    p_ref = float(p.mean())
    e = _elasticity(model, a, b, p_ref)
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        idx = rng.integers(0, p.size, p.size)
        if np.ptp(p[idx]) == 0:
            continue
        ab = _fit(model, p[idx], q[idx])
        boots.append(_elasticity(model, ab[0], ab[1], p_ref))
    lo, hi = (np.percentile(boots, [2.5, 97.5]) if boots else (np.nan, np.nan))
    rev = a / (-2 * b) if model == "linear" and b < 0 else None
    if rev is not None and not (p.min() <= rev <= p.max()):
        rev = None  # optimum lies outside the observed price range: extrapolation, so we do not report it
    return DemandFit(model, e, (float(lo), float(hi)), r2, rev, float(a), float(b))
