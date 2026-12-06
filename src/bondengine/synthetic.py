"""Seeded synthetic bonds / market data (no paid data feed needed; fully reproducible)."""
from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

from .bond import FixedRateBond
from .calendars import BusinessDayConvention, Calendar
from .daycount import DayCount
from .schedule import StubType

FREQS = (1, 2, 4, 12)
CONVENTIONS = tuple(DayCount)


def random_bond(rng: random.Random, convention: DayCount | None = None, adjusted: bool = False,
                allow_stub: bool = True) -> FixedRateBond:
    # QuantLib's ACT/ACT ICMA raises ('Dates out of range of schedule') once a payment date is shifted past its
    # reference period, so it cannot act as an oracle for business-day-adjusted ICMA bonds.
    pool = tuple(c for c in CONVENTIONS if not (adjusted and c is DayCount.ACT_ACT_ICMA))
    dc = convention or rng.choice(pool)
    freq = rng.choice(FREQS)
    issue = date(2000, 1, 1) + timedelta(days=rng.randrange(0, 365 * 24))
    maturity = issue + timedelta(days=rng.randrange(200, 365 * 30))
    if not allow_stub:
        # force maturity onto the coupon grid so there is no stub
        from .calendars import add_months
        maturity = add_months(issue, (12 // freq) * rng.randrange(1, 12 * freq), False)
    rate = Decimal(rng.randrange(0, 1400)) / Decimal(10000)  # 0 %..13.99 %
    cal, conv = Calendar.null(), BusinessDayConvention.UNADJUSTED
    if adjusted:
        cal = Calendar.weekends_only()
        conv = rng.choice([BusinessDayConvention.FOLLOWING, BusinessDayConvention.MODIFIED_FOLLOWING,
                           BusinessDayConvention.PRECEDING])
    stub = rng.choice([StubType.SHORT, StubType.SHORT, StubType.LONG]) if allow_stub else StubType.SHORT
    bond = FixedRateBond(issue, maturity, rate, freq, dc, calendar=cal, payment_convention=conv, stub=stub)
    if stub is StubType.LONG and len(bond.periods) == 1:
        # a "long" stub needs a regular coupon after it; otherwise fall back to a short stub
        bond = FixedRateBond(issue, maturity, rate, freq, dc, calendar=cal, payment_convention=conv)
    return bond


def random_settlement(rng: random.Random, bond: FixedRateBond) -> date:
    first_pay = bond.periods[0].pay_date
    last_pay = bond.periods[-1].pay_date
    span = (last_pay - bond.issue_date).days
    d = bond.issue_date + timedelta(days=rng.randrange(0, max(span - 1, 1)))
    return min(d, last_pay - timedelta(days=1)) if d >= last_pay else d


def random_yield(rng: random.Random) -> Decimal:
    return Decimal(rng.randrange(-50, 2500)) / Decimal(10000)  # -0.5 %..25 %
