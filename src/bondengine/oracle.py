"""QuantLib reference implementation used as an independent oracle for parity testing.

QuantLib is a *dev/test* dependency only; the engine itself never imports this module.
"""
from __future__ import annotations

from datetime import date

import QuantLib as ql

from .bond import FixedRateBond
from .calendars import BusinessDayConvention
from .daycount import DayCount

_FREQ = {1: ql.Annual, 2: ql.Semiannual, 4: ql.Quarterly, 12: ql.Monthly}
_BDC = {
    BusinessDayConvention.UNADJUSTED: ql.Unadjusted,
    BusinessDayConvention.FOLLOWING: ql.Following,
    BusinessDayConvention.MODIFIED_FOLLOWING: ql.ModifiedFollowing,
    BusinessDayConvention.PRECEDING: ql.Preceding,
    BusinessDayConvention.MODIFIED_PRECEDING: ql.ModifiedPreceding,
}


def qd(d: date) -> ql.Date:
    return ql.Date(d.day, d.month, d.year)


def ql_daycounter(dc: DayCount, schedule=None):
    return {
        DayCount.THIRTY_360: lambda: ql.Thirty360(ql.Thirty360.BondBasis),
        DayCount.THIRTY_E_360: lambda: ql.Thirty360(ql.Thirty360.European),
        DayCount.ACT_360: ql.Actual360,
        DayCount.ACT_365F: ql.Actual365Fixed,
        DayCount.ACT_ACT_ISDA: lambda: ql.ActualActual(ql.ActualActual.ISDA),
        DayCount.ACT_ACT_ICMA: lambda: ql.ActualActual(ql.ActualActual.Bond, schedule),
    }[dc]()


class OracleBond:
    def __init__(self, bond: FixedRateBond, settlement: date):
        self.bond, self.settle = bond, settlement
        ql.Settings.instance().evaluationDate = qd(settlement)
        cal = ql.NullCalendar() if not bond.calendar.weekend else ql.WeekendsOnly()
        p0 = bond.periods[0]
        long_first = len(bond.periods) > 1 and p0.is_stub and p0.start < p0.ref_start
        extra = [qd(p0.end)] if long_first else []   # QuantLib expresses a long first coupon via firstDate
        self.schedule = ql.Schedule(
            qd(bond.issue_date), qd(bond.maturity_date), ql.Period(_FREQ[bond.frequency]),
            ql.NullCalendar(), ql.Unadjusted, ql.Unadjusted, ql.DateGeneration.Backward, False, *extra)
        self.dc = ql_daycounter(bond.day_count, self.schedule)
        self.freq = _FREQ[bond.frequency]
        self.ql_bond = ql.FixedRateBond(
            0, float(bond.face_value), self.schedule, [float(bond.coupon_rate)], self.dc,
            _BDC[bond.payment_convention], float(bond.redemption), qd(bond.issue_date),
            cal if bond.payment_convention is not BusinessDayConvention.UNADJUSTED else ql.NullCalendar())
        self.sd = qd(settlement)

    def _rate(self, y: float):
        return ql.InterestRate(y, self.dc, ql.Compounded, self.freq)

    def clean(self, y: float) -> float:
        return ql.BondFunctions.cleanPrice(self.ql_bond, self._rate(y), self.sd)

    def dirty(self, y: float) -> float:
        return self.clean(y) + self.accrued()

    def accrued(self) -> float:
        return ql.BondFunctions.accruedAmount(self.ql_bond, self.sd)

    def ytm(self, clean_price: float) -> float:
        return ql.BondFunctions.bondYield(self.ql_bond, ql.BondPrice(clean_price, ql.BondPrice.Clean), self.dc, ql.Compounded, self.freq,
                                          self.sd, 1e-14, 200)

    def modified_duration(self, y: float) -> float:
        return ql.BondFunctions.duration(self.ql_bond, self._rate(y), ql.Duration.Modified, self.sd)

    def macaulay_duration(self, y: float) -> float:
        return ql.BondFunctions.duration(self.ql_bond, self._rate(y), ql.Duration.Macaulay, self.sd)

    def convexity(self, y: float) -> float:
        return ql.BondFunctions.convexity(self.ql_bond, self._rate(y), self.sd)

    def cashflows(self):
        return [(cf.date(), cf.amount()) for cf in self.ql_bond.cashflows() if cf.date() > self.sd]
