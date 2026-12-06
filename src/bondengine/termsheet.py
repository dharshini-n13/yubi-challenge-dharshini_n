"""Term-sheet ingestion: JSON -> validated ``FixedRateBond`` objects (no code execution, no eval)."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .bond import CallEntry, ConventionError, FixedRateBond
from .calendars import BusinessDayConvention, Calendar
from .daycount import DayCount
from .schedule import StubType

REQUIRED = ("issue_date", "maturity_date", "coupon_rate")


def _date(x, field):
    try:
        return date.fromisoformat(x)
    except (TypeError, ValueError):
        raise ConventionError(f"{field}: expected ISO date YYYY-MM-DD, got {x!r}") from None


def _dec(x, field):
    try:
        return Decimal(str(x))
    except InvalidOperation:
        raise ConventionError(f"{field}: not a number: {x!r}") from None


def bond_from_dict(d: dict) -> FixedRateBond:
    missing = [k for k in REQUIRED if k not in d]
    if missing:
        raise ConventionError(f"term sheet missing required fields: {missing}")
    unknown = set(d) - {*REQUIRED, "name", "isin", "frequency", "day_count", "face_value", "redemption",
                        "payment_convention", "holidays", "weekends_only", "eom", "stub", "calls",
                        "settlement", "clean_price", "yield"}
    if unknown:
        raise ConventionError(f"unknown term-sheet fields: {sorted(unknown)}")
    cal = Calendar.null()
    if d.get("weekends_only") or d.get("holidays"):
        cal = Calendar.weekends_only(_date(h, "holidays") for h in d.get("holidays", []))
    calls = tuple(CallEntry(_date(c["date"], "calls.date"), _dec(c.get("price", 100), "calls.price"))
                  for c in d.get("calls", []))
    return FixedRateBond(
        issue_date=_date(d["issue_date"], "issue_date"),
        maturity_date=_date(d["maturity_date"], "maturity_date"),
        coupon_rate=_dec(d["coupon_rate"], "coupon_rate"),
        frequency=int(d.get("frequency", 2)),
        day_count=DayCount.parse(d.get("day_count", "ACT/ACT ICMA")),
        face_value=_dec(d.get("face_value", 100), "face_value"),
        redemption=_dec(d.get("redemption", 100), "redemption"),
        calendar=cal,
        payment_convention=BusinessDayConvention.parse(d.get("payment_convention", "UNADJUSTED")),
        eom=bool(d.get("eom", False)),
        stub=StubType(d.get("stub", "SHORT").upper()),
        call_schedule=calls,
        name=d.get("name", d.get("isin", "")),
    )


def load_termsheets(path: str | Path):
    """Return ``[(bond, raw_dict)]`` from a JSON file holding ``{"bonds": [...]}``."""
    doc = json.loads(Path(path).read_text())
    return [(bond_from_dict(b), b) for b in doc["bonds"]], doc
