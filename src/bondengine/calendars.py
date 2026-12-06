"""Holiday calendars and business-day conventions."""
from __future__ import annotations

import calendar as _std_calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum


class BusinessDayConvention(str, Enum):
    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"
    MODIFIED_PRECEDING = "MODIFIED_PRECEDING"

    @classmethod
    def parse(cls, text: str) -> "BusinessDayConvention":
        key = text.strip().upper().replace(" ", "_").replace("-", "_")
        key = {"MF": "MODIFIED_FOLLOWING", "MODFOLLOWING": "MODIFIED_FOLLOWING",
               "MP": "MODIFIED_PRECEDING", "F": "FOLLOWING", "P": "PRECEDING"}.get(key, key)
        try:
            return cls(key)
        except ValueError:
            raise ValueError(f"unknown business-day convention: {text!r}") from None


def add_months(d: date, months: int, eom: bool = False) -> date:
    """Add calendar months, clamping the day to the month length.

    With ``eom`` a month-end start date stays on the month end (Feb 28 + 6m -> Aug 31).
    """
    y, m0 = divmod(d.year * 12 + (d.month - 1) + months, 12)
    m = m0 + 1
    last = _std_calendar.monthrange(y, m)[1]
    src_last = _std_calendar.monthrange(d.year, d.month)[1]
    day = last if (eom and d.day == src_last) else min(d.day, last)
    return date(y, m, day)


@dataclass(frozen=True)
class Calendar:
    name: str = "NULL"
    holidays: frozenset = field(default_factory=frozenset)
    weekend: frozenset = frozenset()  # weekday() numbers; Saturday=5, Sunday=6

    @classmethod
    def null(cls) -> "Calendar":
        return cls("NULL")

    @classmethod
    def weekends_only(cls, holidays=()) -> "Calendar":
        return cls("WEEKENDS", frozenset(holidays), frozenset({5, 6}))

    @classmethod
    def custom(cls, name: str, holidays, weekend=(5, 6)) -> "Calendar":
        return cls(name, frozenset(holidays), frozenset(weekend))

    def is_business_day(self, d: date) -> bool:
        return d.weekday() not in self.weekend and d not in self.holidays

    def adjust(self, d: date, convention: BusinessDayConvention) -> date:
        B = BusinessDayConvention
        if convention is B.UNADJUSTED or self.is_business_day(d):
            return d
        if convention in (B.FOLLOWING, B.MODIFIED_FOLLOWING):
            out = d
            while not self.is_business_day(out):
                out += timedelta(days=1)
            if convention is B.MODIFIED_FOLLOWING and out.month != d.month:
                out = d
                while not self.is_business_day(out):
                    out -= timedelta(days=1)
            return out
        out = d
        while not self.is_business_day(out):
            out -= timedelta(days=1)
        if convention is B.MODIFIED_PRECEDING and out.month != d.month:
            out = d
            while not self.is_business_day(out):
                out += timedelta(days=1)
        return out

    def advance_business_days(self, d: date, n: int) -> date:
        step = 1 if n >= 0 else -1
        remaining = abs(n)
        while remaining:
            d += timedelta(days=step)
            if self.is_business_day(d):
                remaining -= 1
        return d
