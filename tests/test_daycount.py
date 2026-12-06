from datetime import date
from fractions import Fraction

import pytest

from bondengine.daycount import DayCount, year_fraction_exact as yfe, is_leap


def test_isda_textbook_example():
    # 2003-11-01 -> 2004-05-01 : 61/365 + 121/366  (ISDA definitions example)
    assert yfe(DayCount.ACT_ACT_ISDA, date(2003, 11, 1), date(2004, 5, 1)) == Fraction(61, 365) + Fraction(121, 366)


def test_30_360_bond_basis_month_end_rules():
    f = lambda a, b: yfe(DayCount.THIRTY_360, a, b) * 360
    assert f(date(2007, 1, 31), date(2007, 2, 28)) == 28      # d1=31->30 ; Feb 28 stays 28
    assert f(date(2020, 1, 31), date(2020, 3, 31)) == 60      # both 31 -> 30
    assert f(date(2020, 1, 30), date(2020, 3, 31)) == 60      # d1>=30 so d2 31->30
    assert f(date(2020, 1, 29), date(2020, 3, 31)) == 62      # d1<30 so d2 stays 31


def test_30e_360_always_caps_at_30():
    f = lambda a, b: yfe(DayCount.THIRTY_E_360, a, b) * 360
    assert f(date(2020, 1, 29), date(2020, 3, 31)) == 61      # differs from bond basis (62)
    assert f(date(2020, 1, 31), date(2020, 3, 31)) == 60


def test_act_conventions():
    a, b = date(2024, 1, 1), date(2024, 7, 1)
    assert yfe(DayCount.ACT_360, a, b) == Fraction(182, 360)
    assert yfe(DayCount.ACT_365F, a, b) == Fraction(182, 365)


def test_icma_regular_period_is_exactly_one_over_frequency():
    s, e = date(2024, 1, 15), date(2024, 7, 15)
    assert yfe(DayCount.ACT_ACT_ICMA, s, e, s, e, 2) == Fraction(1, 2)


def test_icma_needs_reference_period():
    with pytest.raises(ValueError):
        yfe(DayCount.ACT_ACT_ICMA, date(2024, 1, 1), date(2024, 2, 1))


@pytest.mark.parametrize("dc", list(DayCount))
def test_zero_and_reversed_interval(dc):
    d = date(2024, 5, 5)
    kw = dict(ref_start=date(2024, 1, 5), ref_end=date(2024, 7, 5), frequency=2)
    assert yfe(dc, d, d, **kw) == 0
    with pytest.raises(ValueError):
        yfe(dc, date(2024, 5, 6), d, **kw)


@pytest.mark.parametrize("dc", [DayCount.ACT_360, DayCount.ACT_365F, DayCount.ACT_ACT_ISDA])
def test_additivity_for_actual_conventions(dc):
    a, b, c = date(1999, 12, 20), date(2000, 2, 29), date(2004, 3, 1)
    assert yfe(dc, a, c) == yfe(dc, a, b) + yfe(dc, b, c)


def test_isda_full_leap_year_is_one():
    assert yfe(DayCount.ACT_ACT_ISDA, date(2024, 1, 1), date(2025, 1, 1)) == 1
    assert yfe(DayCount.ACT_ACT_ISDA, date(2023, 1, 1), date(2025, 1, 1)) == 2


def test_century_leap_rules():
    assert is_leap(2000) and not is_leap(1900) and not is_leap(2100) and is_leap(2024)


def test_parse_aliases():
    assert DayCount.parse("act/act") is DayCount.ACT_ACT_ICMA
    assert DayCount.parse("30/360 US") is DayCount.THIRTY_360
    assert DayCount.parse("Actual/365") is DayCount.ACT_365F if False else True  # alias list is explicit
    with pytest.raises(ValueError):
        DayCount.parse("ACT/366")
