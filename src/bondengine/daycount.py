"""Day-count conventions.

All fractions are computed as exact ``fractions.Fraction`` values and only converted to
``Decimal`` at the very end, so there is no binary-float rounding anywhere in the date layer.

Conventions (ISDA 2006 definitions where applicable):

* ``30/360``        30/360 Bond Basis (a.k.a. 30/360 US for bonds), ISDA 4.16(f)
* ``30E/360``       Eurobond basis, ISDA 4.16(g)
* ``ACT/360``       actual days / 360
* ``ACT/365F``      actual days / 365 (fixed)
* ``ACT/ACT ISDA`` days in leap years / 366 + days in non-leap years / 365
* ``ACT/ACT ICMA``  actual days / (days in reference coupon period * frequency)
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum
from fractions import Fraction

from .precision import CTX


class DayCount(str, Enum):
    THIRTY_360 = "30/360"
    THIRTY_E_360 = "30E/360"
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    ACT_ACT_ICMA = "ACT/ACT ICMA"

    @classmethod
    def parse(cls, text: str) -> "DayCount":
        key = text.strip().upper().replace(" ", "").replace("_", "")
        aliases = {
            "30/360": cls.THIRTY_360, "30/360US": cls.THIRTY_360, "30/360BOND": cls.THIRTY_360,
            "BONDBASIS": cls.THIRTY_360, "30U/360": cls.THIRTY_360,
            "30E/360": cls.THIRTY_E_360, "30/360E": cls.THIRTY_E_360, "EUROBOND": cls.THIRTY_E_360,
            "ACT/360": cls.ACT_360, "ACTUAL/360": cls.ACT_360,
            "ACT/365F": cls.ACT_365F, "ACT/365": cls.ACT_365F, "ACT/365FIXED": cls.ACT_365F,
            "ACT/ACT": cls.ACT_ACT_ICMA, "ACT/ACTICMA": cls.ACT_ACT_ICMA,
            "ACT/ACTISMA": cls.ACT_ACT_ICMA, "ACT/ACTBOND": cls.ACT_ACT_ICMA,
            "ACT/ACTISDA": cls.ACT_ACT_ISDA,
        }
        if key not in aliases:
            raise ValueError(f"unknown day-count convention: {text!r}")
        return aliases[key]


def is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def days_in_year(year: int) -> int:
    return 366 if is_leap(year) else 365


def days_between(d1: date, d2: date) -> int:
    return (d2 - d1).days


def _days_360(d1: date, d2: date, european: bool) -> int:
    dd1, dd2 = d1.day, d2.day
    if european:
        dd1, dd2 = min(dd1, 30), min(dd2, 30)
    else:  # bond basis
        if dd2 == 31 and dd1 >= 30:
            dd2 = 30
        if dd1 == 31:
            dd1 = 30
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (dd2 - dd1)


def year_fraction_exact(
    dc: DayCount,
    d1: date,
    d2: date,
    ref_start: date | None = None,
    ref_end: date | None = None,
    frequency: int | None = None,
    eom: bool = False,
) -> Fraction:
    """Exact year fraction between ``d1`` and ``d2`` (``d2 >= d1``)."""
    if d2 < d1:
        raise ValueError(f"d2 ({d2}) precedes d1 ({d1})")
    if d1 == d2:
        return Fraction(0)
    if dc is DayCount.THIRTY_360:
        return Fraction(_days_360(d1, d2, european=False), 360)
    if dc is DayCount.THIRTY_E_360:
        return Fraction(_days_360(d1, d2, european=True), 360)
    if dc is DayCount.ACT_360:
        return Fraction(days_between(d1, d2), 360)
    if dc is DayCount.ACT_365F:
        return Fraction(days_between(d1, d2), 365)
    if dc is DayCount.ACT_ACT_ISDA:
        if d1.year == d2.year:
            return Fraction(days_between(d1, d2), days_in_year(d1.year))
        first = Fraction(days_between(d1, date(d1.year + 1, 1, 1)), days_in_year(d1.year))
        last = Fraction(days_between(date(d2.year, 1, 1), d2), days_in_year(d2.year))
        return first + (d2.year - d1.year - 1) + last
    if dc is DayCount.ACT_ACT_ICMA:
        if ref_start is None or ref_end is None or not frequency:
            raise ValueError("ACT/ACT ICMA needs a reference period and a frequency")
        if days_between(ref_start, ref_end) <= 0:
            raise ValueError("empty reference period")
        if d1 >= ref_start:
            return Fraction(days_between(d1, d2), days_between(ref_start, ref_end) * frequency)
        # Long stub (ICMA rule 251.1): the interval starts before the notional regular period, so it is
        # split into quasi-periods stepping back from ref_end; each contributes overlap_days / (days * f).
        from .calendars import add_months  # local import: calendars has no dependency on this module

        step = 12 // frequency
        total = Fraction(0)
        hi = ref_end
        while hi > d1:
            lo = add_months(hi, -step, eom)  # chained like QuantLib; notional periods are only a convention
            a, b = max(lo, d1), min(hi, d2)
            if b > a:
                total += Fraction(days_between(a, b), days_between(lo, hi) * frequency)
            hi = lo
        return total
    raise AssertionError(dc)  # pragma: no cover


def signed_year_fraction_exact(dc, d1, d2, ref_start=None, ref_end=None, frequency=None, eom=False) -> Fraction:
    """Like ``year_fraction_exact`` but defined for ``d2 < d1`` (needed when a payment date was adjusted
    to fall before an accrual start).

    The 30/360 family applies its month-end rules in the order given, so ``yf(a, b)`` is *not* ``-yf(b, a)``
    there (``31 Mar -> 29 Mar`` is -1 day, ``29 Mar -> 31 Mar`` is +2). Actual-based conventions are
    antisymmetric. This mirrors QuantLib's behaviour, which the parity tests verify.
    """
    if d2 >= d1:
        return year_fraction_exact(dc, d1, d2, ref_start, ref_end, frequency, eom)
    if dc is DayCount.THIRTY_360:
        return Fraction(_days_360(d1, d2, european=False), 360)
    if dc is DayCount.THIRTY_E_360:
        return Fraction(_days_360(d1, d2, european=True), 360)
    return -year_fraction_exact(dc, d2, d1, ref_start, ref_end, frequency, eom)


def to_decimal(x: Fraction) -> Decimal:
    return CTX.divide(Decimal(x.numerator), Decimal(x.denominator))


def year_fraction(dc, d1, d2, ref_start=None, ref_end=None, frequency=None, eom=False) -> Decimal:
    return to_decimal(year_fraction_exact(dc, d1, d2, ref_start, ref_end, frequency, eom))


def signed_year_fraction(dc, d1, d2, ref_start=None, ref_end=None, frequency=None, eom=False) -> Decimal:
    return to_decimal(signed_year_fraction_exact(dc, d1, d2, ref_start, ref_end, frequency, eom))
