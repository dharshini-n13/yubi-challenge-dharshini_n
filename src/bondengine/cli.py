"""Command line interface:  python -m bondengine {demo,price,bench,parity,check}"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

from .benchmark import run_benchmark
from .demand import fit_demand
from .selfcheck import run_selfchecks
from .termsheet import load_termsheets
from .valuation import value

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


def _price_sheet(path: Path):
    items, doc = load_termsheets(path)
    settle = date.fromisoformat(doc["valuation_date"])
    out = []
    for bond, raw in items:
        s = date.fromisoformat(raw["settlement"]) if "settlement" in raw else settle
        out.append(value(bond, s, clean=raw.get("clean_price"), yld=raw.get("yield")))
    return out, settle


def _print_valuations(vals):
    hdr = f'{"bond":38}{"clean":>12}{"accrued":>11}{"ytm %":>10}{"mod dur":>9}{"convexity":>11}{"dv01":>10}'
    print(hdr)
    print("-" * len(hdr))
    for v in vals:
        extra = f"  YTW {float(v.ytw)*100:.4f}% ({v.workout})" if v.ytw is not None else ""
        print(f'{v.bond.name[:37]:38}{float(v.clean):12.6f}{float(v.accrued):11.6f}{float(v.ytm)*100:10.4f}'
              f'{float(v.risk.modified_duration):9.4f}{float(v.risk.convexity):11.3f}{float(v.risk.dv01):10.5f}{extra}')


def _demand():
    p, q = [], []
    with open(DATA / "sample_bids.csv", newline="") as fh:
        for r in csv.DictReader(fh):
            p.append(float(r["price"]))
            q.append(float(r["quantity"]))
    f = fit_demand(p, q, "loglog")
    return {"model": f.model, "elasticity": f.elasticity, "ci95": f.ci95, "r2": f.r2}


def cmd_price(a):
    vals, settle = _price_sheet(Path(a.termsheet))
    print(f"Valuation date {settle}\n")
    _print_valuations(vals)


def cmd_bench(a):
    r = run_benchmark(n=a.n)
    print(json.dumps(r, indent=2, default=str))


def cmd_parity(a):
    from .parity import run_parity
    for adj in (False, True):
        print(f"adjusted payment dates: {adj}")
        for k, v in run_parity(a.n, adjusted=adj).items():
            print(f"  {k:14} n={v['n']}  " + "  ".join(f"{m}={v[m]:.1e}" for m in ("clean", "accrued", "ytm", "modified", "convexity")))


def cmd_check(a):
    bad = 0
    for c in run_selfchecks():
        print(("PASS " if c["passed"] else "FAIL ") + c["name"] + f"  [{c['detail']}]")
        bad += not c["passed"]
    sys.exit(1 if bad else 0)


def cmd_demo(a):
    t0 = time.time()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    print("== 1/5  Pricing sample term sheets (exact decimal engine) ==")
    vals, settle = _price_sheet(DATA / "sample_bonds.json")
    _print_valuations(vals)

    print("\n== 2/5  Differential test vs QuantLib ==")
    try:
        from .parity import run_parity
        parity = run_parity(a.parity_n)
        for k, v in parity.items():
            print(f"  {k:14} n={v['n']}  max|Δclean|={v['clean']:.1e}  max|Δytm|={v['ytm']:.1e}  max|Δmoddur|={v['modified']:.1e}")
    except ImportError:
        parity = {}
        print("  QuantLib not installed -> skipped (pip install -r requirements.txt)")

    print("\n== 3/5  Invariant self-checks ==")
    checks = run_selfchecks()
    for c in checks:
        print(("  PASS " if c["passed"] else "  FAIL ") + c["name"] + f"  [{c['detail']}]")

    print(f"\n== 4/5  Benchmark ({a.bench_n:,} seeded synthetic bonds) ==")
    bench = run_benchmark(n=a.bench_n, exact_sample=a.exact_sample)
    print(f"  vectorised price : {bench['batch']['price_bonds_per_sec']:,.0f} bonds/s")
    print(f"  vectorised YTM   : {bench['batch']['ytm_bonds_per_sec']:,.0f} bonds/s")
    print(f"  exact price p50/p99 : {bench['exact']['price_latency_us']['p50']:.0f} / {bench['exact']['price_latency_us']['p99']:.0f} µs")
    print(f"  max |vectorised - exact| price diff: {bench['differential']['max_abs_clean_price_diff']:.1e}")

    print("\n== 5/5  Demand elasticity + report ==")
    demand = _demand()
    print(f"  fitted elasticity {demand['elasticity']:.3f}  CI95 [{demand['ci95'][0]:.3f}, {demand['ci95'][1]:.3f}]")
    from .report import render
    (out / "report.html").write_text(render(vals, parity, checks, bench, demand, settle), encoding="utf-8")
    (out / "results.json").write_text(json.dumps({"benchmark": bench, "parity": parity, "selfchecks": checks,
                                                  "demand": demand}, indent=2, default=str))
    print(f"\nWrote {out/'report.html'} and {out/'results.json'}  ({time.time()-t0:.0f}s total)")
    sys.exit(0 if all(c["passed"] for c in checks) else 1)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bondengine", description=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    d = sub.add_parser("demo", help="run everything end-to-end on bundled sample data")
    d.add_argument("--out", default="out")
    d.add_argument("--bench-n", type=int, default=10_000)
    d.add_argument("--exact-sample", type=int, default=600)
    d.add_argument("--parity-n", type=int, default=150, help="random bonds per day-count convention")
    d.set_defaults(fn=cmd_demo)
    p = sub.add_parser("price", help="price a JSON term-sheet file")
    p.add_argument("termsheet", nargs="?", default=str(DATA / "sample_bonds.json"))
    p.set_defaults(fn=cmd_price)
    b = sub.add_parser("bench", help="throughput / latency benchmark")
    b.add_argument("--n", type=int, default=100_000)
    b.set_defaults(fn=cmd_bench)
    q = sub.add_parser("parity", help="QuantLib differential test")
    q.add_argument("--n", type=int, default=500)
    q.set_defaults(fn=cmd_parity)
    c = sub.add_parser("check", help="runtime invariant self-checks")
    c.set_defaults(fn=cmd_check)
    args = ap.parse_args(argv)
    if not args.cmd:
        args = ap.parse_args(["demo"])
    args.fn(args)
