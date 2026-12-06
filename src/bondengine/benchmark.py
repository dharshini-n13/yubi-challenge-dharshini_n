"""Reproducible benchmark + differential check (seeded; no external data)."""
from __future__ import annotations

import os
import platform
import random
import statistics
import time
from datetime import date

import numpy as np

from .batch import Portfolio
from .pricing import clean_price, yield_to_maturity
from .synthetic import random_bond, random_settlement, random_yield


def _cpu_name() -> str:
    try:
        with open("/proc/cpuinfo") as fh:
            for line in fh:
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def _pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def environment() -> dict:
    return {"python": platform.python_version(), "numpy": np.__version__, "cpu": _cpu_name(),
            "logical_cores": os.cpu_count(), "os": f"{platform.system()} {platform.release()}"}


def run_benchmark(n: int = 20_000, seed: int = 42, exact_sample: int = 1_500) -> dict:
    rng = random.Random(seed)
    t0 = time.perf_counter()
    bonds, setts, ys = [], [], []
    for _ in range(n):
        b = random_bond(rng)
        bonds.append(b)
        setts.append(random_settlement(rng, b))
        ys.append(float(random_yield(rng)))
    y = np.array(ys)
    t_gen = time.perf_counter() - t0

    t0 = time.perf_counter()
    book = Portfolio.compile(bonds, setts)
    t_compile = time.perf_counter() - t0

    def best_of(fn, reps=5):
        ts = []
        for _ in range(reps):
            t = time.perf_counter()
            out = fn()
            ts.append(time.perf_counter() - t)
        return min(ts), statistics.median(ts), out

    tp_min, tp_med, clean = best_of(lambda: book.clean(y))
    ty_min, ty_med, (ysolved, ok) = best_of(lambda: book.ytm(clean), reps=3)
    tr_min, tr_med, _ = best_of(lambda: book.risk(y))

    # exact (Decimal) engine: per-bond latency distribution on a sample
    sample = list(range(0, n, max(1, n // exact_sample)))[:exact_sample]
    lat_price, lat_ytm, exact_clean = [], [], []
    for i in sample:
        t = time.perf_counter_ns()
        c = clean_price(bonds[i], setts[i], ys[i])
        lat_price.append((time.perf_counter_ns() - t) / 1e3)
        exact_clean.append(float(c))
        t = time.perf_counter_ns()
        yield_to_maturity(bonds[i], setts[i], clean=c)
        lat_ytm.append((time.perf_counter_ns() - t) / 1e3)
    exact_tp = len(sample) / (sum(lat_price) / 1e6)

    # differential check: vectorised vs exact
    max_price_diff = float(np.max(np.abs(clean[sample] - np.array(exact_clean))))
    max_yield_diff = float(np.nanmax(np.abs(ysolved - y)))

    # small-book refresh latency (what a live risk screen would call)
    small = Portfolio.compile(bonds[:1000], setts[:1000])
    ys1 = y[:1000]
    lat_small = []
    for _ in range(200):
        t = time.perf_counter_ns()
        small.clean(ys1)
        lat_small.append((time.perf_counter_ns() - t) / 1e6)

    batch_tp = n / tp_min
    return {
        "environment": environment(),
        "parameters": {"n_bonds": n, "seed": seed, "exact_sample": len(sample)},
        "build": {"generate_seconds": t_gen, "compile_seconds": t_compile,
                  "compile_bonds_per_sec": n / t_compile},
        "batch": {
            "price_bonds_per_sec": batch_tp, "price_seconds_best": tp_min,
            "ytm_bonds_per_sec": n / ty_min, "risk_bonds_per_sec": n / tr_min,
            "ytm_converged_fraction": float(ok.mean()),
            "refresh_1000_bonds_ms": {"p50": _pct(lat_small, 0.5), "p95": _pct(lat_small, 0.95),
                                       "p99": _pct(lat_small, 0.99)},
        },
        "exact": {
            "price_bonds_per_sec": exact_tp,
            "price_latency_us": {"p50": _pct(lat_price, 0.5), "p95": _pct(lat_price, 0.95), "p99": _pct(lat_price, 0.99)},
            "ytm_latency_us": {"p50": _pct(lat_ytm, 0.5), "p95": _pct(lat_ytm, 0.95), "p99": _pct(lat_ytm, 0.99)},
        },
        "speedup_batch_vs_exact_price": batch_tp / exact_tp,
        "differential": {"max_abs_clean_price_diff": max_price_diff, "max_abs_yield_roundtrip_error": max_yield_diff},
        "blocks": [{"padded_cashflows": blk.cf.shape[1], "bonds": blk.size} for _, blk in book.blocks],
    }
