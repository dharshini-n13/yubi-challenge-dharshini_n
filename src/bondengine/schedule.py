"""Coupon schedule generation (backward from maturity, short/long front stub)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from .calendars import BusinessDayConvention, Calendar, add_months

VALID_FREQUENCIES = (1, 2, 4, 12)


class StubType(str, Enum):
    SHORT = "SHORT"
    LONG = "LONG"


@dataclass(frozen=True)
class CouponPeriod:
    start: date        # unadjusted accrual start
    end: date          # unadjusted accrual end
    pay_date: date     # business-day adjusted payment date
    ref_start: date    # ACT/ACT ICMA reference period (notional regular period)
    ref_end: date
    is_stub: bool = False


def regular_dates(issue: date, maturity: date, frequency: int, eom: bool, stub: StubType):
    """Unadjusted accrual dates ``[issue, ..., maturity]``, generated backward from maturity.

    Every date is computed from the maturity anchor (``maturity - k*step``), never by chaining,
    so month-end clamping cannot drift (31 Aug -> 28 Feb -> 31 Aug stays 31 Aug).
    Returns ``(dates, has_front_stub)``.
    """
    if frequency not in VALID_FREQUENCIES:
        raise ValueError(f"frequency must be one of {VALID_FREQUENCIES}, got {frequency}")
    if maturity <= issue:
        raise ValueError(f"maturity {maturity} must be after issue {issue}")
    step = 12 // frequency
    dates = [maturity]
    k = 1
    while True:
        d = add_months(maturity, -step * k, eom)
        if d <= issue:
            break
        dates.append(d)
        k += 1
    has_stub = d != issue
    if has_stub and stub is StubType.LONG and len(dates) > 1:
        dates.pop()  # merge the first regular period into the stub -> long first coupon
    dates.append(issue)
    dates.reverse()
    return dates, has_stub


def build_periods(
    issue: date,
    maturity: date,
    frequency: int,
    calendar: Calendar,
    payment_convention: BusinessDayConvention,
    eom: bool = False,
    stub: StubType = StubType.SHORT,
) -> tuple[CouponPeriod, ...]:
    dates, has_stub = regular_dates(issue, maturity, frequency, eom, stub)
    step = 12 // frequency
    periods = []
    for i in range(len(dates) - 1):
        s, e = dates[i], dates[i + 1]
        first = i == 0
        is_stub = first and has_stub
        if is_stub:
            ref_s, ref_e = add_months(e, -step, eom), e  # notional regular period ending at e
        else:
            ref_s, ref_e = s, e
        periods.append(CouponPeriod(s, e, calendar.adjust(e, payment_convention), ref_s, ref_e, is_stub))
    return tuple(periods)
