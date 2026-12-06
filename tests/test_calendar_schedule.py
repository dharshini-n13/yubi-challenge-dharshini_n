from datetime import date

import pytest

from bondengine.calendars import BusinessDayConvention as B, Calendar, add_months
from bondengine.schedule import StubType, build_periods, regular_dates

WE = Calendar.weekends_only()


def test_add_months_clamps_and_eom():
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2023, 1, 31), 1) == date(2023, 2, 28)
    assert add_months(date(2023, 2, 28), 6, eom=True) == date(2023, 8, 31)
    assert add_months(date(2023, 2, 28), 6, eom=False) == date(2023, 8, 28)
    assert add_months(date(2024, 3, 15), -15) == date(2022, 12, 15)


def test_business_day_conventions():
    sat = date(2024, 3, 30)
    assert WE.adjust(sat, B.UNADJUSTED) == sat
    assert WE.adjust(sat, B.FOLLOWING) == date(2024, 4, 1)
    assert WE.adjust(sat, B.PRECEDING) == date(2024, 3, 29)
    assert WE.adjust(sat, B.MODIFIED_FOLLOWING) == date(2024, 3, 29)   # would roll into April -> go back
    assert WE.adjust(date(2024, 8, 31), B.MODIFIED_FOLLOWING) == date(2024, 8, 30)
    assert WE.adjust(date(2024, 6, 1), B.MODIFIED_PRECEDING) == date(2024, 6, 3)  # would roll into May


def test_holidays_are_skipped():
    cal = Calendar.weekends_only([date(2024, 4, 1)])
    assert cal.adjust(date(2024, 3, 30), B.FOLLOWING) == date(2024, 4, 2)
    assert cal.advance_business_days(date(2024, 3, 28), 2) == date(2024, 4, 3) - (date(2024, 4, 3) - date(2024, 4, 2))


def test_regular_schedule_no_stub():
    d, stub = regular_dates(date(2020, 1, 15), date(2030, 1, 15), 2, False, StubType.SHORT)
    assert not stub and len(d) == 21 and d[0] == date(2020, 1, 15) and d[-1] == date(2030, 1, 15)


def test_short_and_long_front_stub():
    d, stub = regular_dates(date(2024, 11, 20), date(2034, 8, 31), 2, False, StubType.SHORT)
    assert stub and d[:3] == [date(2024, 11, 20), date(2025, 2, 28), date(2025, 8, 31)]
    d2, _ = regular_dates(date(2024, 11, 20), date(2034, 8, 31), 2, False, StubType.LONG)
    assert d2[:2] == [date(2024, 11, 20), date(2025, 8, 31)] and len(d2) == len(d) - 1


def test_anchor_from_maturity_prevents_month_end_drift():
    d, _ = regular_dates(date(2020, 2, 29), date(2030, 8, 31), 2, False, StubType.SHORT)
    assert all(x.day in (28, 29, 31) for x in d[1:])
    assert d[-1] == date(2030, 8, 31) and d[-2] == date(2030, 2, 28) and d[-3] == date(2029, 8, 31)


@pytest.mark.parametrize("freq", [1, 2, 4, 12])
@pytest.mark.parametrize("stub", list(StubType))
def test_periods_are_contiguous_and_cover_issue_to_maturity(freq, stub):
    ps = build_periods(date(2021, 3, 17), date(2031, 1, 9), freq, WE, B.MODIFIED_FOLLOWING, False, stub)
    assert ps[0].start == date(2021, 3, 17) and ps[-1].end == date(2031, 1, 9)
    assert all(a.end == b.start for a, b in zip(ps, ps[1:]))
    assert all(p.start < p.end for p in ps)
    assert all(WE.is_business_day(p.pay_date) for p in ps)


def test_invalid_schedule_inputs():
    with pytest.raises(ValueError):
        regular_dates(date(2030, 1, 1), date(2020, 1, 1), 2, False, StubType.SHORT)
    with pytest.raises(ValueError):
        regular_dates(date(2020, 1, 1), date(2030, 1, 1), 3, False, StubType.SHORT)
