"""Exact (Decimal) bond pricing, yield solving and risk measures.

Street convention (matches QuantLib ``InterestRate(y, dc, Compounded, f)``):

    DF_k = prod_{j<=k} (1 + y/f) ** (-f * tau_j)       tau_j = day-count fraction between flows
    dirty  = sum_k CF_k * DF_k            clean = dirty - accrued

With T_k = sum_{j<=k} tau_j and b = 1 + y/f, DF_k = b ** (-f*T_k), so analytically

    dP/dy   = -sum CF_k DF_k T_k / b
    d2P/dy2 =  sum CF_k DF_k (T_k**2 / b**2 + T_k / (f b**2))

Modified duration = -P'/P, Macaulay = modified * b, convexity = P''/P, DV01 = -P' * 1e-4.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .bond import CallEntry, FixedRateBond, Legs
from .precision import BP, ONE, ZERO, D, exact

TOL = Decimal("1e-28")
MAX_ITER = 200


class SolverError(RuntimeError):
    """Yield could not be bracketed / did not converge. Never silently returns a wrong number."""


@dataclass(frozen=True)
class RiskMetrics:
    dirty_price: Decimal
    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    dv01: Decimal               # price change per 1bp yield rise, per 100 face
    elasticity: Decimal         # (dP/P)/(dy/y) = -ModDur * y


def _cum(taus):
    out, t = [], ZERO
    for x in taus:
        t += x
        out.append(t)
    return out


def _dirty(legs: Legs, y: Decimal, T) -> Decimal:
    f = Decimal(legs.frequency)
    b = ONE + y / f
    if b <= 0:
        raise ValueError("yield must exceed -frequency (discount base 1+y/f must be positive)")
    return sum((cf * b ** (-(f * t)) for cf, t in zip(legs.amounts, T)), ZERO)


def _derivs(legs: Legs, y: Decimal, T):
    f = Decimal(legs.frequency)
    b = ONE + y / f
    p = d1 = d2 = ZERO
    mac_num = ZERO
    for cf, t in zip(legs.amounts, T):
        pv = cf * b ** (-(f * t))
        p += pv
        d1 -= pv * t / b
        d2 += pv * (t * t / (b * b) + t / (f * b * b))
        mac_num += pv * t
    return p, d1, d2, mac_num


@exact
def dirty_price(bond: FixedRateBond, settlement: date, ytm, call: CallEntry | None = None) -> Decimal:
    legs = bond.legs(settlement, call)
    return _dirty(legs, D(ytm), _cum(legs.taus))


@exact
def clean_price(bond: FixedRateBond, settlement: date, ytm, call: CallEntry | None = None) -> Decimal:
    legs = bond.legs(settlement, call)
    return _dirty(legs, D(ytm), _cum(legs.taus)) - legs.accrued


def _solve(legs: Legs, target_dirty: Decimal, guess: Decimal) -> Decimal:
    """Safeguarded Newton: Newton steps inside a shrinking bracket, bisection when Newton leaves it."""
    if not target_dirty.is_finite() or target_dirty <= 0:
        raise ValueError("price must be a positive, finite number")
    f = Decimal(legs.frequency)
    T = _cum(legs.taus)
    g = lambda y: _dirty(legs, y, T) - target_dirty  # strictly decreasing in y on (-f, inf)
    lo, hi = Decimal("-0.5"), Decimal("1")
    for _ in range(80):                       # expand upward until price(hi) <= target
        if g(hi) <= 0:
            break
        hi *= 2
    else:
        raise SolverError("could not bracket yield from above")
    for _ in range(80):                       # expand downward (towards -f) until price(lo) >= target
        if g(lo) >= 0:
            break
        lo = -f + (lo + f) / 2                # halve the distance to the singularity at y = -f
    else:
        raise SolverError("could not bracket yield from below")
    y = min(max(guess, lo), hi)
    for _ in range(MAX_ITER):
        p, d1, _, _ = _derivs(legs, y, T)
        r = p - target_dirty
        if r == 0:
            return y
        if r > 0:
            lo = y
        else:
            hi = y
        y_new = y - r / d1 if d1 != 0 else None
        if y_new is None or not (lo < y_new < hi):
            y_new = (lo + hi) / 2
        if abs(y_new - y) < TOL:
            return y_new
        y = y_new
    raise SolverError(f"no convergence after {MAX_ITER} iterations")


@exact
def yield_to_maturity(bond: FixedRateBond, settlement: date, clean=None, dirty=None,
                      call: CallEntry | None = None) -> Decimal:
    """Periodically-compounded yield (compounding = coupon frequency) from a clean *or* dirty price."""
    if (clean is None) == (dirty is None):
        raise ValueError("pass exactly one of clean= or dirty=")
    legs = bond.legs(settlement, call)
    target = D(dirty) if dirty is not None else D(clean) + legs.accrued
    return _solve(legs, target, bond.coupon_rate)


@exact
def risk_metrics(bond: FixedRateBond, settlement: date, ytm, call: CallEntry | None = None) -> RiskMetrics:
    y = D(ytm)
    legs = bond.legs(settlement, call)
    T = _cum(legs.taus)
    p, d1, d2, mac_num = _derivs(legs, y, T)
    b = ONE + y / Decimal(legs.frequency)
    mod = -d1 / p
    return RiskMetrics(
        dirty_price=p,
        macaulay_duration=mac_num / p,
        modified_duration=mod,
        convexity=d2 / p,
        dv01=-d1 * BP,
        elasticity=-mod * y,
    )


@exact
def yield_to_worst(bond: FixedRateBond, settlement: date, clean):
    """Lowest yield over maturity and every still-live call date. Returns ``(yield, workout)``."""
    best = (yield_to_maturity(bond, settlement, clean=clean), "maturity")
    for c in bond.call_schedule:
        if c.date > settlement:
            y = yield_to_maturity(bond, settlement, clean=clean, call=c)
            if y < best[0]:
                best = (y, c.date.isoformat())
    return best
