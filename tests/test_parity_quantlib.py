"""Differential tests against QuantLib (independent oracle)."""
from datetime import date
from decimal import Decimal

import pytest

ql = pytest.importorskip("QuantLib")

from bondengine import DayCount, FixedRateBond, clean_price
from bondengine.curve import ZeroCurve, dirty_from_curve, z_spread
from bondengine.oracle import OracleBond, qd
from bondengine.parity import run_parity

TOL = {"clean": 1e-8, "accrued": 1e-9, "ytm": 1e-10, "modified": 1e-8, "macaulay": 1e-8, "convexity": 1e-7}


@pytest.mark.parametrize("adjusted", [False, True], ids=["unadjusted-dates", "business-day-adjusted-dates"])
def test_random_bonds_match_quantlib(adjusted):
    res = run_parity(n_per_convention=120, seed=99 if adjusted else 7, adjusted=adjusted)
    assert res
    for conv, row in res.items():
        for metric, tol in TOL.items():
            assert row[metric] < tol, f"{conv}/{metric}: {row[metric]:.2e} >= {tol}"


def test_cashflow_dates_and_amounts_match_quantlib_including_stubs():
    b = FixedRateBond(date(2024, 11, 20), date(2034, 8, 31), Decimal("0.0850"), 2, DayCount.ACT_ACT_ICMA)
    s = date(2025, 3, 14)
    o = OracleBond(b, s)
    mine = [(d, float(a)) for d, a in b.cashflow_table(s)]
    ref = o.cashflows()
    # QuantLib lists the final coupon and redemption separately; merge them
    merged = {}
    for d, a in ref:
        k = date(d.year(), d.month(), d.dayOfMonth())
        merged[k] = merged.get(k, 0.0) + a
    assert [d for d, _ in mine] == sorted(merged)
    assert all(abs(a - merged[d]) < 1e-9 for d, a in mine)


def test_curve_valuation_matches_quantlib_zero_curve():
    val = date(2025, 3, 14)
    days = [91, 182, 365, 730, 1095, 1825, 2555, 3650, 5475, 10950]
    rates = [0.0655, 0.066, 0.0668, 0.0675, 0.0682, 0.0693, 0.0702, 0.071, 0.0715, 0.0718]
    cv = ZeroCurve(val, tuple(d / 365 for d in days), tuple(rates))
    b = FixedRateBond(date(2022, 4, 8), date(2032, 4, 8), Decimal("0.071"), 2, DayCount.ACT_ACT_ICMA)
    o = OracleBond(b, val)
    qcurve = ql.ZeroCurve([qd(val)] + [qd(val) + d for d in days], [rates[0]] + rates, ql.Actual365Fixed(),
                          ql.NullCalendar(), ql.Linear(), ql.Continuous)
    qcurve.enableExtrapolation()
    o.ql_bond.setPricingEngine(ql.DiscountingBondEngine(ql.YieldTermStructureHandle(qcurve)))
    assert abs(dirty_from_curve(b, cv) - o.ql_bond.NPV()) < 1e-8


def test_z_spread_roundtrip():
    val = date(2025, 3, 14)
    cv = ZeroCurve(val, (0.5, 2.0, 10.0), (0.05, 0.06, 0.07))
    b = FixedRateBond(date(2022, 4, 8), date(2032, 4, 8), Decimal("0.08"), 2, DayCount.ACT_ACT_ICMA)
    target = dirty_from_curve(b, cv, 0.0123) - float(b.accrued_interest(val))
    assert abs(z_spread(b, cv, target) - 0.0123) < 1e-9


def test_30_360_with_adjusted_payment_dates_regression():
    """Previously diverged from QuantLib (one-day effects around the 31st). QuantLib discounts each coupon
    as yf(accrual_start, pay) - yf(accrual_start, last_pay), and 30/360 is order-dependent."""
    from bondengine.calendars import BusinessDayConvention, Calendar
    b = FixedRateBond(date(2012, 12, 31), date(2022, 6, 30), Decimal("0.05"), 2, DayCount.THIRTY_360,
                      calendar=Calendar.weekends_only(), payment_convention=BusinessDayConvention.MODIFIED_FOLLOWING)
    s = date(2017, 7, 6)
    o = OracleBond(b, s)
    for y in ("0.0", "0.03", "0.2068"):
        assert abs(float(clean_price(b, s, y)) - o.clean(float(y))) < 1e-9


def test_30_360_day_count_is_order_dependent_like_quantlib():
    from bondengine.daycount import signed_year_fraction_exact as sf
    d = ql.Thirty360(ql.Thirty360.BondBasis)
    for a, b in [(date(2013, 3, 31), date(2013, 3, 29)), (date(2013, 3, 29), date(2013, 3, 31))]:
        assert sf(DayCount.THIRTY_360, a, b) * 360 == d.dayCount(qd(a), qd(b))
