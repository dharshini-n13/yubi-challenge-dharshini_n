"""Differential testing of the exact engine against QuantLib (independent oracle)."""
from __future__ import annotations

import random
from collections import defaultdict

from .daycount import DayCount
from .pricing import clean_price, risk_metrics, yield_to_maturity
from .synthetic import CONVENTIONS, random_bond, random_settlement, random_yield

METRICS = ("clean", "accrued", "ytm", "modified", "macaulay", "convexity")


def run_parity(n_per_convention: int = 300, seed: int = 2024, adjusted: bool = False) -> dict:
    from .oracle import OracleBond  # imported lazily: QuantLib is a dev dependency

    rng = random.Random(seed)
    convs = [c for c in CONVENTIONS if not (adjusted and c is DayCount.ACT_ACT_ICMA)]
    out = {}
    for dc in convs:
        worst = defaultdict(float)
        for i in range(n_per_convention):
            b = random_bond(rng, convention=dc, adjusted=adjusted, allow_stub=(i % 2 == 0))
            while dc is DayCount.ACT_ACT_ICMA and len(b.periods) == 1 and b.periods[0].is_stub:
                # Known oracle divergence: QuantLib cannot infer the notional coupon period when the
                # whole bond life is one stub shorter than a regular period (it falls back to a
                # months*30-day approximation). We follow the ICMA rule instead; see test_icma_single_stub.
                b = random_bond(rng, convention=dc, adjusted=adjusted, allow_stub=True)
            s = random_settlement(rng, b)
            y = random_yield(rng)
            o = OracleBond(b, s)
            c = clean_price(b, s, y)
            r = risk_metrics(b, s, y)
            yy = yield_to_maturity(b, s, clean=c)
            pairs = {
                "clean": (float(c), o.clean(float(y))),
                "accrued": (float(b.accrued_interest(s)), o.accrued()),
                "ytm": (float(yy), o.ytm(float(c))),
                "modified": (float(r.modified_duration), o.modified_duration(float(y))),
                "macaulay": (float(r.macaulay_duration), o.macaulay_duration(float(y))),
                "convexity": (float(r.convexity), o.convexity(float(y))),
            }
            for k, (mine, ref) in pairs.items():
                worst[k] = max(worst[k], abs(mine - ref))
        out[dc.value] = {"n": n_per_convention, **{k: worst[k] for k in METRICS}}
    return out
