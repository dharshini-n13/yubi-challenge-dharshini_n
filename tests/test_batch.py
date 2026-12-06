import random
from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from bondengine import DayCount, FixedRateBond, clean_price, risk_metrics
from bondengine.batch import BondBook, Portfolio
from bondengine.synthetic import random_bond, random_settlement, random_yield


@pytest.fixture(scope="module")
def universe():
    rng = random.Random(123)
    bonds = [random_bond(rng, allow_stub=i % 2 == 0) for i in range(400)]
    setts = [random_settlement(rng, b) for b in bonds]
    ys = [random_yield(rng) for _ in bonds]
    return bonds, setts, ys


def test_vectorised_matches_exact_price_and_risk(universe):
    bonds, setts, ys = universe
    pf = Portfolio.compile(bonds, setts)
    y = np.array([float(v) for v in ys])
    ex = np.array([float(clean_price(b, s, v)) for b, s, v in zip(bonds, setts, ys)])
    np.testing.assert_allclose(pf.clean(y), ex, rtol=0, atol=1e-8)
    r = pf.risk(y)
    mod = np.array([float(risk_metrics(b, s, v).modified_duration) for b, s, v in zip(bonds, setts, ys)])
    cvx = np.array([float(risk_metrics(b, s, v).convexity) for b, s, v in zip(bonds, setts, ys)])
    np.testing.assert_allclose(r["modified"], mod, atol=1e-9)
    np.testing.assert_allclose(r["convexity"], cvx, atol=1e-8)


def test_vectorised_ytm_roundtrip_and_convergence_flags(universe):
    bonds, setts, ys = universe
    pf = Portfolio.compile(bonds, setts)
    y = np.array([float(v) for v in ys])
    solved, ok = pf.ytm(pf.clean(y))
    assert ok.all()
    np.testing.assert_allclose(solved, y, atol=1e-10)


def test_infeasible_prices_are_flagged_not_silently_wrong(universe):
    bonds, setts, _ = universe
    book = BondBook.compile(bonds[:5], setts[:5])
    solved, ok = book.ytm(np.array([-1e9, -1e6, 100.0, np.nan, 50.0]))
    assert not ok[0] and not ok[1] and not ok[3]
    assert np.isnan(solved[0]) and np.isnan(solved[1]) and np.isnan(solved[3])
    assert ok[2] and ok[4]


def test_results_returned_in_input_order(universe):
    bonds, setts, ys = universe
    pf = Portfolio.compile(bonds, setts)
    y = np.array([float(v) for v in ys])
    full = pf.clean(y)
    perm = list(range(len(bonds)))[::-1]
    pf2 = Portfolio.compile([bonds[i] for i in perm], [setts[i] for i in perm])
    np.testing.assert_allclose(pf2.clean(y[perm]), full[perm], atol=1e-12)


def test_bucketing_bounds_padding_waste(universe):
    bonds, setts, _ = universe
    pf = Portfolio.compile(bonds, setts)
    for _, blk in pf.blocks:
        lens = (blk.cf != 0).sum(axis=1)
        assert blk.cf.shape[1] < 2 * max(lens.max(), 1) + 1


def test_scalar_yield_broadcasts():
    b = FixedRateBond(date(2020, 1, 1), date(2030, 1, 1), Decimal("0.05"), 2, DayCount.THIRTY_360)
    pf = Portfolio.compile([b, b], date(2020, 1, 1))
    np.testing.assert_allclose(pf.clean(0.06), [92.5612625698] * 2, atol=1e-8)
