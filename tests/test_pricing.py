import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal, getcontext, localcontext

import pytest

from bondengine import (CallEntry, ConventionError, DayCount, FixedRateBond, SolverError, StubType, clean_price,
                        dirty_price, risk_metrics, yield_to_maturity, yield_to_worst)
from bondengine.calendars import BusinessDayConvention, Calendar

D = Decimal
ISSUE, MAT = date(2020, 1, 15), date(2030, 1, 15)


def bond(rate="0.05", f=2, dc=DayCount.THIRTY_360, **kw):
    return FixedRateBond(ISSUE, MAT, D(rate), f, dc, **kw)


def test_textbook_price():
    # 10y 5% semi at 6% yield -> 92.5613 (standard textbook value)
    assert abs(clean_price(bond(), ISSUE, "0.06") - D("92.5612625698")) < D("1e-9")


def test_zero_coupon_closed_form():
    from bondengine.precision import CTX
    z = bond("0", 1)
    expect = CTX.divide(D(100), CTX.power(D("1.05"), 10))
    assert abs(clean_price(z, ISSUE, "0.05") - expect) < D("1e-35")


@pytest.mark.parametrize("dc", [DayCount.THIRTY_360, DayCount.THIRTY_E_360, DayCount.ACT_ACT_ICMA])
@pytest.mark.parametrize("f", [1, 2, 4, 12])
def test_par_bond_prices_at_100(dc, f):
    b = bond("0.065", f, dc)
    assert abs(clean_price(b, ISSUE, "0.065") - 100) < D("1e-35")


def test_zero_yield_price_is_sum_of_cashflows():
    b = bond()
    assert clean_price(b, ISSUE, "0") == sum(b.legs(ISSUE).amounts)


def test_accrued_interest_30_360():
    b = bond("0.06")
    # 2 months into first semi period: 60/360 * 6% * 100
    assert b.accrued_interest(date(2020, 3, 15)) == D("1")
    assert b.accrued_interest(ISSUE) == 0


def test_settlement_on_coupon_date_excludes_that_flow():
    b = bond()
    s = date(2025, 1, 15)
    legs = b.legs(s)
    assert legs.pay_dates[0] == date(2025, 7, 15) and b.accrued_interest(s) == 0
    assert dirty_price(b, s, "0.05") == clean_price(b, s, "0.05")


def test_last_cashflow_includes_redemption_and_single_flow_bond():
    b = bond()
    s = date(2029, 12, 1)
    legs = b.legs(s)
    assert len(legs.amounts) == 1 and legs.amounts[0] == D("102.5")
    y = yield_to_maturity(b, s, clean=D("101"))
    assert abs(clean_price(b, s, y) - 101) < D("1e-25")


def test_settlement_at_or_after_maturity_is_rejected():
    for s in (MAT, date(2031, 1, 1)):
        with pytest.raises(ValueError):
            bond().legs(s)


def test_settlement_before_issue_is_allowed_and_accrues_nothing():
    b = bond()
    assert b.accrued_interest(date(2019, 12, 1)) == 0
    assert clean_price(b, date(2019, 12, 1), "0.05") > 0


def test_yield_roundtrip_exactness():
    b = bond("0.0725", 4, DayCount.ACT_ACT_ICMA)
    s = date(2023, 5, 17)
    for y in ("0.001", "0.0725", "0.15", "0.60"):
        p = clean_price(b, s, y)
        assert abs(yield_to_maturity(b, s, clean=p) - D(y)) < D("1e-25")


def test_negative_yield_supported():
    b = bond("0.01", 1)
    p = clean_price(b, ISSUE, "-0.005")
    assert p > 100 + 0  # sum of coupons > 0 so price above par
    assert abs(yield_to_maturity(b, ISSUE, clean=p) - D("-0.005")) < D("1e-25")


@pytest.mark.parametrize("price", ["0.01", "5", "40", "250", "1000"])
def test_solver_brackets_extreme_prices(price):
    b = bond()
    y = yield_to_maturity(b, ISSUE, clean=D(price))
    assert abs(clean_price(b, ISSUE, y) - D(price)) < D("1e-20")


@pytest.mark.parametrize("bad", ["0", "-5", "NaN", "Infinity"])
def test_solver_rejects_invalid_prices(bad):
    with pytest.raises((ValueError, ArithmeticError)):
        yield_to_maturity(bond(), ISSUE, clean=D(bad))


def test_clean_or_dirty_exactly_one():
    with pytest.raises(ValueError):
        yield_to_maturity(bond(), ISSUE)
    with pytest.raises(ValueError):
        yield_to_maturity(bond(), ISSUE, clean=100, dirty=100)
    s = date(2022, 4, 1)
    b = bond()
    d = dirty_price(b, s, "0.07")
    assert abs(yield_to_maturity(b, s, dirty=d) - D("0.07")) < D("1e-25")


def test_risk_metrics_relationships():
    b, s, y = bond("0.07", 2, DayCount.ACT_ACT_ICMA), date(2022, 8, 3), D("0.08")
    r = risk_metrics(b, s, y)
    assert r.macaulay_duration > r.modified_duration > 0
    assert abs(r.modified_duration - r.macaulay_duration / (1 + y / 2)) < D("1e-25")
    assert r.convexity > 0 and r.dv01 > 0
    assert abs(r.elasticity + r.modified_duration * y) < D("1e-25")
    # DV01 is the 1bp price change
    h = D("0.0001")
    assert abs((dirty_price(b, s, y) - dirty_price(b, s, y + h)) - r.dv01) < D("5e-3") * r.dv01


def test_duration_convexity_second_order_taylor():
    b, s, y = bond(), ISSUE, D("0.06")
    r = risk_metrics(b, s, y)
    dy = D("0.0010")
    approx = r.dirty_price * (1 - r.modified_duration * dy + r.convexity * dy * dy / 2)
    assert abs(approx - dirty_price(b, s, y + dy)) < D("1e-3")


def test_callable_yield_to_worst():
    calls = (CallEntry(date(2026, 1, 15), D("102")), CallEntry(date(2028, 1, 15), D("100")))
    b = bond("0.08", 2, DayCount.THIRTY_360, call_schedule=calls)
    y, work = yield_to_worst(b, ISSUE, D("110"))      # premium bond -> worst is a call
    assert work != "maturity" and y < yield_to_maturity(b, ISSUE, clean=D("110"))
    y2, work2 = yield_to_worst(b, ISSUE, D("90"))     # discount bond -> worst is maturity
    assert work2 == "maturity"


def test_call_date_validation():
    with pytest.raises(ConventionError):
        bond(call_schedule=(CallEntry(date(2026, 2, 1), D("100")),))
    with pytest.raises(ConventionError):
        bond(call_schedule=(CallEntry(MAT, D("100")),))


@pytest.mark.parametrize("kw", [
    dict(frequency=3), dict(frequency=0), dict(coupon_rate=D("1.5")), dict(coupon_rate=D("-0.01")),
    dict(face_value=D("0")), dict(redemption=D("-1")),
])
def test_term_sheet_validation(kw):
    base = dict(issue_date=ISSUE, maturity_date=MAT, coupon_rate=D("0.05"), frequency=2)
    base.update(kw)
    with pytest.raises(ConventionError):
        FixedRateBond(**base)


def test_maturity_before_issue_rejected():
    with pytest.raises(ConventionError):
        FixedRateBond(MAT, ISSUE, D("0.05"))


def test_icma_long_first_stub_uses_quasi_coupons():
    kw = dict(issue_date=date(2024, 11, 20), maturity_date=date(2034, 8, 31), coupon_rate=D("0.08"),
              stub=StubType.LONG)
    b = FixedRateBond(day_count=DayCount.ACT_ACT_ICMA, **kw)
    p = b.periods[0]
    assert p.end == date(2025, 8, 31) and p.start < p.ref_start
    # coupon = 1/f for the regular quasi-period + a fraction of the earlier one: strictly between 1/f and 2/f
    frac = b.coupon_amount(p) / (100 * D("0.08"))
    assert D("0.5") < frac < D("1.0")
    expected = D(1) / 2 + D((date(2025, 2, 28) - date(2024, 11, 20)).days) / D((date(2025, 2, 28) - date(2024, 8, 28)).days) / 2
    assert abs(frac - expected) < D("1e-25")
    assert FixedRateBond(day_count=DayCount.ACT_ACT_ISDA, **kw).periods[0].end == date(2025, 8, 31)


def test_leap_day_and_century_edges():
    b = FixedRateBond(date(2020, 2, 29), date(2100, 2, 28), D("0.05"), 1, DayCount.ACT_ACT_ISDA)
    p = clean_price(b, date(2024, 2, 29), "0.05")
    assert p > 0 and b.accrued_interest(date(2024, 2, 29)) >= 0


def test_adjusted_payment_dates_shift_discounting():
    cal = Calendar.weekends_only()
    plain = FixedRateBond(date(2024, 1, 31), date(2029, 1, 31), D("0.08"), 2, DayCount.ACT_365F)
    adj = FixedRateBond(date(2024, 1, 31), date(2029, 1, 31), D("0.08"), 2, DayCount.ACT_365F, calendar=cal,
                        payment_convention=BusinessDayConvention.FOLLOWING)
    s = date(2024, 2, 1)
    assert all(cal.is_business_day(d) for d in adj.legs(s).pay_dates)
    assert clean_price(adj, s, "0.08") != clean_price(plain, s, "0.08")


# ------------------------------------------------------------------ isolation / concurrency
def test_independent_of_callers_global_decimal_context():
    b, s = bond("0.0733", 4, DayCount.ACT_ACT_ICMA), date(2023, 3, 3)
    ref = clean_price(b, s, "0.0811")
    with localcontext() as ctx:
        ctx.prec = 5
        assert clean_price(b, s, "0.0811") == ref
    old = getcontext().prec
    getcontext().prec = 8
    try:
        assert clean_price(b, s, "0.0811") == ref
    finally:
        getcontext().prec = old


def test_thread_safety_same_results_under_contention():
    b = bond("0.0733", 4, DayCount.ACT_ACT_ICMA)
    s = date(2023, 3, 3)
    yields = [D(k) / 1000 for k in range(10, 150)]
    serial = [clean_price(b, s, y) for y in yields]
    with ThreadPoolExecutor(8) as ex:
        par = list(ex.map(lambda y: clean_price(b, s, y), yields * 3))
    assert par == serial * 3


def test_term_sheet_objects_are_immutable():
    b = bond()
    with pytest.raises(Exception):
        b.coupon_rate = D("0.5")


def test_icma_single_stub_uses_notional_regular_period():
    # whole life is one short stub: coupon = rate * days/(notional period days) / f  (ICMA rule 251.1)
    b = FixedRateBond(date(2022, 7, 10), date(2023, 3, 17), D("0.1175"), 1, DayCount.ACT_ACT_ICMA)
    p = b.periods[0]
    assert (p.ref_start, p.ref_end) == (date(2022, 3, 17), date(2023, 3, 17))
    assert abs(b.coupon_amount(p) - D("11.75") * D(250) / D(365)) < D("1e-25")
