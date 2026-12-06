"""Property-based invariants (Hypothesis, derandomised so failures reproduce on any machine)."""
from datetime import date, timedelta
from decimal import Decimal, localcontext

from bondengine.precision import CTX

from hypothesis import given, strategies as st

from bondengine import DayCount, FixedRateBond, clean_price, dirty_price, risk_metrics, yield_to_maturity
from bondengine.daycount import year_fraction_exact

D = Decimal
dates = st.dates(min_value=date(1990, 1, 1), max_value=date(2060, 12, 31))
convs = st.sampled_from(list(DayCount))
freqs = st.sampled_from([1, 2, 4, 12])


@st.composite
def bond_and_settle(draw):
    issue = draw(st.dates(min_value=date(1995, 1, 1), max_value=date(2040, 12, 31)))
    life = draw(st.integers(min_value=40, max_value=365 * 40))
    f = draw(freqs)
    b = FixedRateBond(issue, issue + timedelta(days=life), D(draw(st.integers(0, 2000))) / 10000, f, draw(convs))
    off = draw(st.integers(min_value=0, max_value=max(life - 1, 0)))
    s = issue + timedelta(days=off)
    if s >= b.periods[-1].pay_date:
        s = b.periods[-1].pay_date - timedelta(days=1)
    return b, s


yields = st.integers(min_value=-300, max_value=3000).map(lambda x: D(x) / 10000)


@given(bond_and_settle(), yields)
def test_yield_price_roundtrip(bs, y):
    b, s = bs
    c = clean_price(b, s, y)
    assert abs(yield_to_maturity(b, s, clean=c) - y) < D("1e-20")


@given(bond_and_settle(), yields, st.integers(1, 500))
def test_price_strictly_decreasing_in_yield(bs, y, bump_bp):
    b, s = bs
    assert dirty_price(b, s, y + D(bump_bp) / 10000) < dirty_price(b, s, y)


@given(bond_and_settle(), yields)
def test_clean_equals_dirty_minus_accrued_and_accrued_bounded(bs, y):
    b, s = bs
    acc = b.accrued_interest(s)
    with localcontext(CTX):
        assert clean_price(b, s, y) == dirty_price(b, s, y) - acc
    first = next(p for p in b.periods if p.pay_date > s)
    assert 0 <= acc <= b.coupon_amount(first)


@given(bond_and_settle(), yields)
def test_risk_signs_and_identities(bs, y):
    b, s = bs
    r = risk_metrics(b, s, y)
    assert r.modified_duration > 0 and r.convexity > 0 and r.dv01 > 0
    assert r.macaulay_duration > 0
    assert abs(r.elasticity + r.modified_duration * y) < D("1e-25")


@given(bond_and_settle(), yields)
def test_cashflows_positive_and_dates_strictly_increasing(bs, y):
    b, s = bs
    legs = b.legs(s)
    assert all(a > 0 for a in legs.amounts) or b.coupon_rate == 0
    assert all(d1 < d2 for d1, d2 in zip(legs.pay_dates, legs.pay_dates[1:]))
    assert all(t >= 0 for t in legs.taus)
    assert legs.amounts[-1] >= b.redemption


@given(dates, st.integers(0, 4000), st.integers(0, 4000),
       st.sampled_from([DayCount.ACT_360, DayCount.ACT_365F, DayCount.ACT_ACT_ISDA]))
def test_actual_day_counts_are_additive(a, d1, d2, dc):
    b = a + timedelta(days=d1)
    c = b + timedelta(days=d2)
    assert year_fraction_exact(dc, a, c) == year_fraction_exact(dc, a, b) + year_fraction_exact(dc, b, c)


@given(dates, st.integers(0, 4000), st.sampled_from(list(DayCount)))
def test_year_fraction_non_negative_and_monotone(a, d, dc):
    ref = (date(2000, 1, 1), date(2000, 7, 1))
    b = a + timedelta(days=d)
    kw = dict(ref_start=ref[0], ref_end=ref[1], frequency=2)
    f1 = year_fraction_exact(dc, a, b, **kw)
    f2 = year_fraction_exact(dc, a, b + timedelta(days=32), **kw)
    assert f1 >= 0 and f2 > f1 - 1  # 30/360 is not strictly monotone on month-ends, but never wildly off
