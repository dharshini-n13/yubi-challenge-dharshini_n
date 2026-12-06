import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from bondengine.cli import DATA, main
from bondengine.curve import ZeroCurve, dirty_from_curve, z_spread
from bondengine.demand import fit_demand
from bondengine.termsheet import bond_from_dict, load_termsheets
from bondengine import ConventionError, DayCount, FixedRateBond
from decimal import Decimal

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ curve
def test_flat_curve_discounting_closed_form():
    v = date(2025, 1, 1)
    cv = ZeroCurve(v, (1.0, 30.0), (0.05, 0.05))
    z = FixedRateBond(date(2024, 1, 1), date(2030, 1, 1), Decimal("0"), 1, DayCount.ACT_365F)
    t = (date(2030, 1, 1) - v).days / 365
    assert abs(dirty_from_curve(z, cv) - 100 * np.exp(-0.05 * t)) < 1e-9
    assert abs(cv.discount(t, 0.01) - np.exp(-0.06 * t)) < 1e-12


def test_curve_validation_and_interpolation():
    v = date(2025, 1, 1)
    with pytest.raises(ValueError):
        ZeroCurve(v, (2.0, 1.0), (0.05, 0.05))
    with pytest.raises(ValueError):
        ZeroCurve(v, (), ())
    cv = ZeroCurve(v, (1.0, 3.0), (0.04, 0.06))
    assert cv.zero(0.1) == 0.04 and cv.zero(99) == 0.06 and abs(cv.zero(2.0) - 0.05) < 1e-15


def test_z_spread_unreachable_price_rejected():
    cv = ZeroCurve(date(2025, 1, 1), (1.0,), (0.05,))
    b = FixedRateBond(date(2024, 1, 1), date(2030, 1, 1), Decimal("0.05"), 2, DayCount.THIRTY_360)
    with pytest.raises(ValueError):
        z_spread(b, cv, 1e-9)


# ------------------------------------------------------------------ demand elasticity
def test_demand_elasticity_recovers_known_loglog_parameter():
    rng = np.random.default_rng(0)
    p = np.linspace(95, 105, 40)
    q = 1e6 * (p / 100) ** -2.2 * np.exp(rng.normal(0, 0.01, p.size))
    f = fit_demand(p, q, "loglog")
    assert abs(f.elasticity + 2.2) < 0.1 and f.ci95[0] < -2.2 < f.ci95[1] + 0.05 and f.r2 > 0.98


def test_linear_demand_unit_elastic_revenue_peak():
    p = np.linspace(80, 120, 30)
    q = 1000 - 8 * p + np.random.default_rng(1).normal(0, 1, 30)
    f = fit_demand(p, q, "linear")
    assert f.revenue_max_price is None or abs(f.revenue_max_price - 62.5) < 5  # outside range -> None
    assert f.elasticity < 0


@pytest.mark.parametrize("p,q", [([1, 2], [1, 2]), ([1, 2, 3], [1, -2, 3]), ([0, 1, 2], [1, 2, 3])])
def test_demand_rejects_bad_input(p, q):
    with pytest.raises(ValueError):
        fit_demand(p, q)


# ------------------------------------------------------------------ term sheets (untrusted input)
GOOD = {"issue_date": "2024-01-15", "maturity_date": "2030-01-15", "coupon_rate": "0.07"}


def test_term_sheet_round_trip_and_defaults():
    b = bond_from_dict(GOOD)
    assert b.frequency == 2 and b.day_count is DayCount.ACT_ACT_ICMA


@pytest.mark.parametrize("patch", [
    {"issue_date": "15/01/2024"}, {"coupon_rate": "seven"}, {"frequency": 5}, {"foo": 1},
    {"day_count": "ACT/999"}, {"stub": "MEDIUM"}, {"payment_convention": "SOMEDAY"},
    {"maturity_date": "2023-01-01"}, {"calls": [{"date": "2025-01-01"}]},
])
def test_malformed_term_sheets_fail_loudly(patch):
    with pytest.raises((ConventionError, ValueError)):
        bond_from_dict({**GOOD, **patch})


def test_missing_required_field():
    with pytest.raises(ConventionError):
        bond_from_dict({"issue_date": "2024-01-15"})


def test_bundled_sample_sheet_loads():
    items, doc = load_termsheets(DATA / "sample_bonds.json")
    assert len(items) >= 10 and doc["valuation_date"]


# ------------------------------------------------------------------ end-to-end
def test_cli_price_runs(capsys):
    main(["price"])
    out = capsys.readouterr().out
    assert "GOV-2032" in out and "YTW" in out


def test_demo_end_to_end_small(tmp_path):
    with pytest.raises(SystemExit) as e:
        main(["demo", "--out", str(tmp_path), "--bench-n", "1500", "--exact-sample", "60", "--parity-n", "10"])
    assert e.value.code == 0
    assert (tmp_path / "report.html").read_text().startswith("<!doctype html>")
    res = json.loads((tmp_path / "results.json").read_text())
    assert all(c["passed"] for c in res["selfchecks"])
    assert res["benchmark"]["differential"]["max_abs_clean_price_diff"] < 1e-8


def test_determinism_across_processes_and_hash_seeds():
    code = ("import sys; sys.path.insert(0,'src'); from bondengine.selfcheck import _fingerprint; "
            "print(_fingerprint(11, 80))")
    outs = set()
    for seed in ("0", "1", "4242"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        outs.add(subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True,
                                text=True, check=True).stdout.strip())
    assert len(outs) == 1
