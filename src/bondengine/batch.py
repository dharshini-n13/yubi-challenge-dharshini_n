"""Vectorised float64 engine for pricing many bonds at once.

Design: the *date logic* (schedules, day counts, accrued interest) is expensive but static, so it is
done once per (bond, settlement) by the exact engine and compiled into dense padded arrays
(`cf`, cumulative time `T`). All yield-dependent maths (price, yield solve, duration, convexity)
is then pure NumPy, 100 % branch-free over the book.

    dirty_i(y) = sum_k cf_ik * exp(-f_i * T_ik * ln(1 + y_i/f_i))

Padding cells have cf = 0, so they contribute nothing and need no mask.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np

from .bond import FixedRateBond


@dataclass
class BondBook:
    cf: np.ndarray        # (n, m) cash flows per 100 face
    T: np.ndarray         # (n, m) cumulative year-fractions from settlement
    f: np.ndarray         # (n,) coupon / compounding frequency
    accrued: np.ndarray   # (n,) accrued interest per 100 face
    guess: np.ndarray     # (n,) starting yield for the solver (coupon rate)

    @property
    def size(self) -> int:
        return self.cf.shape[0]

    # ----- compilation ---------------------------------------------------------------------
    @classmethod
    def from_legs(cls, legs: list, guesses: list[float]) -> "BondBook":
        n = len(legs)
        m = max(len(l.amounts) for l in legs)
        cf = np.zeros((n, m))
        T = np.zeros((n, m))
        for i, l in enumerate(legs):
            k = len(l.amounts)
            cf[i, :k] = [float(a) for a in l.amounts]
            T[i, :k] = np.cumsum([float(t) for t in l.taus])
            T[i, k:] = T[i, k - 1]
        f = np.array([float(l.frequency) for l in legs])
        acc = np.array([float(l.accrued) for l in legs])
        return cls(cf, T, f, acc, np.array(guesses, dtype=float))

    @classmethod
    def compile(cls, bonds: list[FixedRateBond], settlement: date | list[date]) -> "BondBook":
        sett = [settlement] * len(bonds) if isinstance(settlement, date) else list(settlement)
        return cls.from_legs([b.legs(s) for b, s in zip(bonds, sett)], [float(b.coupon_rate) for b in bonds])

    # ----- pricing -------------------------------------------------------------------------
    def _df(self, y: np.ndarray) -> np.ndarray:
        b = 1.0 + y / self.f
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.exp(-(self.f * np.log(b))[:, None] * self.T)

    def dirty(self, y) -> np.ndarray:
        y = np.broadcast_to(np.asarray(y, dtype=float), (self.size,))
        return (self.cf * self._df(y)).sum(axis=1)

    def clean(self, y) -> np.ndarray:
        return self.dirty(y) - self.accrued

    def risk(self, y) -> dict[str, np.ndarray]:
        y = np.broadcast_to(np.asarray(y, dtype=float), (self.size,))
        b = 1.0 + y / self.f
        pv = self.cf * self._df(y)
        p = pv.sum(axis=1)
        s1 = (pv * self.T).sum(axis=1)
        s2 = (pv * (self.T ** 2 / (b ** 2)[:, None] + self.T / (self.f * b ** 2)[:, None])).sum(axis=1)
        mod = s1 / b / p
        return {
            "dirty": p,
            "macaulay": s1 / p,
            "modified": mod,
            "convexity": s2 / p,
            "dv01": mod * p * 1e-4,
            "elasticity": -mod * y,
        }

    # ----- yield solve ---------------------------------------------------------------------
    def ytm(self, clean_price, tol: float = 1e-14, max_iter: int = 100) -> tuple[np.ndarray, np.ndarray]:
        """Vectorised safeguarded Newton. Returns ``(yields, converged_mask)``; failures are NaN."""
        target = np.broadcast_to(np.asarray(clean_price, dtype=float), (self.size,)) + self.accrued
        n = self.size
        ok_input = target > 0
        g = lambda y: self.dirty(y) - target
        lo = np.full(n, -0.5)
        hi = np.ones(n)
        for _ in range(60):                         # expand hi while price(hi) > target
            bad = g(hi) > 0
            if not bad.any():
                break
            hi = np.where(bad, hi * 2, hi)
        for _ in range(60):                         # expand lo toward -f while price(lo) < target
            bad = g(lo) < 0
            if not bad.any():
                break
            lo = np.where(bad, -self.f + (lo + self.f) / 2, lo)
        y = np.clip(self.guess, lo, hi)
        done = ~ok_input
        for _ in range(max_iter):
            b = 1.0 + y / self.f
            pv = self.cf * np.exp(-(self.f * np.log(b))[:, None] * self.T)
            r = pv.sum(axis=1) - target
            d1 = -(pv * self.T).sum(axis=1) / b
            lo = np.where(r > 0, y, lo)
            hi = np.where(r <= 0, y, hi)
            with np.errstate(invalid="ignore", divide="ignore"):
                y_new = y - r / d1
            outside = ~np.isfinite(y_new) | (y_new <= lo) | (y_new >= hi)
            y_new = np.where(outside, 0.5 * (lo + hi), y_new)
            step = np.abs(y_new - y)
            y = np.where(done, y, y_new)
            done = done | (step < tol)
            if done.all():
                break
        converged = done & ok_input
        return np.where(converged, y, np.nan), converged


class Portfolio:
    """A book split into length buckets (padded to the next power of two cash flows).

    Mixing monthly 30y bonds (360 flows) with annual 2y bonds (2 flows) in one dense matrix would waste
    >95 % of memory and FLOPs on zero padding. Bucketing bounds padding waste at <2x per block and
    keeps each block small enough to stay cache/RAM friendly. Results always come back in input order.
    """

    def __init__(self, blocks: list[tuple[np.ndarray, BondBook]], n: int):
        self.blocks, self.n = blocks, n

    @classmethod
    def compile(cls, bonds: list[FixedRateBond], settlement: date | list[date]) -> "Portfolio":
        n = len(bonds)
        sett = [settlement] * n if isinstance(settlement, date) else list(settlement)
        buckets: dict[int, list[int]] = {}
        legs = []
        for i, (b, s) in enumerate(zip(bonds, sett)):
            l = b.legs(s)
            legs.append(l)
            buckets.setdefault(1 << max(len(l.amounts) - 1, 0).bit_length(), []).append(i)
        blocks = []
        for _, idx in sorted(buckets.items()):
            ia = np.array(idx)
            blocks.append((ia, BondBook.from_legs([legs[i] for i in idx], [float(bonds[i].coupon_rate) for i in idx])))
        return cls(blocks, n)

    def _apply(self, fn, y) -> np.ndarray:
        y = np.broadcast_to(np.asarray(y, dtype=float), (self.n,))
        out = np.empty(self.n)
        for idx, blk in self.blocks:
            out[idx] = fn(blk, y[idx])
        return out

    def dirty(self, y):
        return self._apply(lambda b, v: b.dirty(v), y)

    def clean(self, y):
        return self._apply(lambda b, v: b.clean(v), y)

    def risk(self, y) -> dict[str, np.ndarray]:
        y = np.broadcast_to(np.asarray(y, dtype=float), (self.n,))
        res = None
        for idx, blk in self.blocks:
            r = blk.risk(y[idx])
            if res is None:
                res = {k: np.empty(self.n) for k in r}
            for k, v in r.items():
                res[k][idx] = v
        return res

    def ytm(self, clean_price):
        c = np.broadcast_to(np.asarray(clean_price, dtype=float), (self.n,))
        y = np.empty(self.n)
        ok = np.empty(self.n, dtype=bool)
        for idx, blk in self.blocks:
            yy, oo = blk.ytm(c[idx])
            y[idx], ok[idx] = yy, oo
        return y, ok
