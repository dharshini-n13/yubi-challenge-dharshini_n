"""Fixed-rate bond term sheet and cash-flow generation."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import cached_property

from .calendars import BusinessDayConvention, Calendar
from .daycount import DayCount, signed_year_fraction, year_fraction
from .precision import HUNDRED, ZERO, D, exact
from .schedule import VALID_FREQUENCIES, CouponPeriod, StubType, build_periods


class ConventionError(ValueError):
    """The requested combination of term-sheet conventions is not supported / not meaningful."""


@dataclass(frozen=True)
class CallEntry:
    """Issuer call: redeem at ``price`` (per 100 face) on ``date`` (must be a coupon date)."""
    date: date
    price: Decimal = Decimal(100)


@dataclass(frozen=True)
class Legs:
    """Outstanding cash flows at a settlement date, in the form the pricer consumes."""
    pay_dates: tuple
    amounts: tuple      # Decimal, per 100 face; last one includes redemption
    taus: tuple         # Decimal year-fractions between consecutive dates (first from settlement)
    accrued: Decimal    # accrued interest per 100 face at settlement
    frequency: int


@dataclass(frozen=True)
class FixedRateBond:
    issue_date: date
    maturity_date: date
    coupon_rate: Decimal                       # annual nominal rate, 0.0725 == 7.25 %
    frequency: int = 2
    day_count: DayCount = DayCount.ACT_ACT_ICMA
    face_value: Decimal = Decimal(100)
    redemption: Decimal = Decimal(100)         # per 100 face
    calendar: Calendar = field(default_factory=Calendar.null)
    payment_convention: BusinessDayConvention = BusinessDayConvention.UNADJUSTED
    eom: bool = False
    stub: StubType = StubType.SHORT
    call_schedule: tuple = ()
    name: str = ""

    def __post_init__(self):
        object.__setattr__(self, "coupon_rate", D(self.coupon_rate))
        object.__setattr__(self, "face_value", D(self.face_value))
        object.__setattr__(self, "redemption", D(self.redemption))
        if self.frequency not in VALID_FREQUENCIES:
            raise ConventionError(f"frequency must be one of {VALID_FREQUENCIES}")
        if self.maturity_date <= self.issue_date:
            raise ConventionError("maturity must be after issue date")
        if not (ZERO <= self.coupon_rate <= 1):
            raise ConventionError("coupon_rate must be within [0, 1] (e.g. 0.0725 for 7.25%)")
        if self.face_value <= 0 or self.redemption <= 0:
            raise ConventionError("face value and redemption must be positive")
        ends = {p.end for p in self.periods}
        for c in self.call_schedule:
            if c.date not in ends or c.date >= self.maturity_date:
                raise ConventionError(f"call date {c.date} must be an interior coupon date")

    # ----- schedule ------------------------------------------------------------------------
    @cached_property
    def periods(self) -> tuple[CouponPeriod, ...]:
        return build_periods(self.issue_date, self.maturity_date, self.frequency, self.calendar,
                             self.payment_convention, self.eom, self.stub)

    def _fraction(self, d1: date, d2: date, p: CouponPeriod) -> Decimal:
        return year_fraction(self.day_count, d1, d2, p.ref_start, p.ref_end, self.frequency, self.eom)

    def _signed_fraction(self, d1: date, d2: date, p: CouponPeriod) -> Decimal:
        return signed_year_fraction(self.day_count, d1, d2, p.ref_start, p.ref_end, self.frequency, self.eom)

    @exact
    def coupon_amount(self, p: CouponPeriod) -> Decimal:
        """Coupon per 100 face: rate * year_fraction(accrual period)."""
        return HUNDRED * self.coupon_rate * self._fraction(p.start, p.end, p)

    # ----- cash flows ----------------------------------------------------------------------
    def _outstanding(self, settlement: date, call: CallEntry | None):
        out = [p for p in self.periods if p.pay_date > settlement]
        if call is not None:
            if call not in self.call_schedule:
                raise ConventionError("call is not part of this bond's call schedule")
            out = [p for p in out if p.end <= call.date]
        if not out:
            raise ValueError(f"nothing outstanding at settlement {settlement} (bond already matured / called)")
        return out

    @exact
    def legs(self, settlement: date, call: CallEntry | None = None) -> Legs:
        """Cash flows still to be paid after ``settlement`` (flows dated on settlement are excluded)."""
        out = self._outstanding(settlement, call)
        redemption = call.price if call is not None else self.redemption
        amounts, taus, pays = [], [], []
        prev = settlement
        for i, p in enumerate(out):
            amt = self.coupon_amount(p)
            if i == len(out) - 1:
                amt += redemption
            pay = p.pay_date
            # Street-convention discount time for this coupon (SIFMA/ICMA, same as QuantLib's stepwise rule):
            #   tau = yf(accrual_start, pay) - yf(accrual_start, last)   when last != accrual_start
            #   tau = yf(last, pay)                                      when last == accrual_start
            # with last = previous *payment* date (settlement for the first coupon). For additive
            # conventions this equals a direct day count; for 30/360 (not additive, and sensitive to the
            # 31st) it is the "period minus accrued" form, which also handles business-day-adjusted dates.
            if prev != p.start:
                tau = self._signed_fraction(p.start, pay, p) - self._signed_fraction(p.start, prev, p)
            else:
                tau = self._fraction(prev, pay, p)
            taus.append(tau)
            amounts.append(amt)
            pays.append(pay)
            prev = pay
        return Legs(tuple(pays), tuple(amounts), tuple(taus), self.accrued_interest(settlement), self.frequency)

    @exact
    def accrued_interest(self, settlement: date) -> Decimal:
        """Accrued coupon per 100 face, using the day-count of the accrual period containing settlement."""
        p = next((q for q in self.periods if q.pay_date > settlement), None)
        if p is None:
            raise ValueError(f"bond matured before settlement {settlement}")
        if settlement <= p.start:
            return ZERO
        return HUNDRED * self.coupon_rate * self._fraction(p.start, min(settlement, p.end), p)

    def cashflow_table(self, settlement: date):
        legs = self.legs(settlement)
        return [(d, a) for d, a in zip(legs.pay_dates, legs.amounts)]
