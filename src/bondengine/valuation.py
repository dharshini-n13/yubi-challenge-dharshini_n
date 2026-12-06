"""High-level valuation of a term sheet: price <-> yield, risk, yield-to-worst."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .bond import FixedRateBond
from .pricing import (RiskMetrics, clean_price, risk_metrics, yield_to_maturity, yield_to_worst)
from .precision import D


@dataclass(frozen=True)
class Valuation:
    bond: FixedRateBond
    settlement: date
    clean: Decimal
    dirty: Decimal
    accrued: Decimal
    ytm: Decimal
    risk: RiskMetrics
    ytw: Decimal | None = None
    workout: str | None = None
    input_kind: str = "yield"


def value(bond: FixedRateBond, settlement: date, *, clean=None, yld=None) -> Valuation:
    if (clean is None) == (yld is None):
        raise ValueError("provide exactly one of clean= or yld=")
    if yld is not None:
        y = D(yld)
        c = clean_price(bond, settlement, y)
        kind = "yield"
    else:
        c = D(clean)
        y = yield_to_maturity(bond, settlement, clean=c)
        kind = "price"
    acc = bond.accrued_interest(settlement)
    r = risk_metrics(bond, settlement, y)
    ytw = work = None
    if bond.call_schedule:
        ytw, work = yield_to_worst(bond, settlement, c)
    return Valuation(bond, settlement, c, c + acc, acc, y, r, ytw, work, kind)
