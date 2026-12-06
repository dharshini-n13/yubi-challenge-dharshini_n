"""Self-contained HTML report (no network, no JS, no external fonts)."""
from __future__ import annotations

import html
from datetime import date
from decimal import Decimal

from .pricing import dirty_price
from .valuation import Valuation

CSS = """
:root{--bg:#eef1f4;--surface:#fff;--ink:#14232f;--muted:#5b6b78;--rule:#d3dae0;--teal:#0b6e6e;--amber:#b4690e;
--good:#1e7b4b;--bad:#b3261e;--wash:#e3f0ef}
@media (prefers-color-scheme:dark){:root{--bg:#0f1a22;--surface:#16252f;--ink:#e6edf2;--muted:#93a4b1;--rule:#2a3c48;
--teal:#4fc3c0;--amber:#e2a04a;--good:#58c98a;--bad:#ff8a80;--wash:#12333a}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1060px;margin:0 auto;padding:40px 20px 80px}
h1{font:600 2.1rem/1.15 Georgia,"Iowan Old Style",Palatino,serif;margin:0 0 6px;letter-spacing:-.01em}
h2{font:600 1.35rem/1.2 Georgia,"Iowan Old Style",Palatino,serif;margin:46px 0 12px}
p.lede{color:var(--muted);margin:0 0 28px;max-width:66ch}
.num,td.n,th.n{font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}
.panel{background:var(--surface);border:1px solid var(--rule);border-radius:6px;padding:20px}
.hero{display:grid;grid-template-columns:minmax(0,1.9fr) minmax(0,1fr);gap:20px;align-items:start}
@media(max-width:820px){.hero{grid-template-columns:1fr}}
svg{width:100%;height:auto;display:block}
svg text{fill:var(--muted);font:14px ui-sans-serif,system-ui,sans-serif}
svg .axis{stroke:var(--rule)} svg .grid{stroke:var(--rule);stroke-dasharray:2 4}
dl{margin:0;display:grid;grid-template-columns:1fr auto;gap:6px 14px}
dt{color:var(--muted)} dd{margin:0;font-variant-numeric:tabular-nums;text-align:right}
.tablewrap{overflow-x:auto;border:1px solid var(--rule);border-radius:6px;background:var(--surface)}
table{border-collapse:collapse;width:100%;font-size:.92rem}
th,td{padding:8px 12px;border-bottom:1px solid var(--rule);text-align:left}
th{font-weight:600;color:var(--muted);background:var(--bg);white-space:nowrap}
td:first-child{min-width:230px}
tr:last-child td{border-bottom:0}
.ok{color:var(--good);font-weight:600}.fail{color:var(--bad);font-weight:600}
.small{color:var(--muted);font-size:.88rem}
code{font:.88em ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--wash);padding:1px 5px;border-radius:3px}
"""


def _e(x) -> str:
    return html.escape(str(x))


def _f(x, places=4) -> str:
    return f"{float(x):,.{places}f}"


def _table(headers, rows, num_cols=()) -> str:
    th = "".join(f'<th class="{"n" if i in num_cols else ""}">{_e(h)}</th>' for i, h in enumerate(headers))
    body = "".join(
        "<tr>" + "".join(f'<td class="{"n" if i in num_cols else ""}">{c}</td>' for i, c in enumerate(r)) + "</tr>"
        for r in rows)
    return f'<div class="tablewrap"><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def price_yield_svg(v: Valuation) -> str:
    """Exact price-yield curve with the duration tangent and the duration+convexity parabola."""
    b, s, y0 = v.bond, v.settlement, float(v.ytm)
    lo, hi = max(y0 - 0.05, -0.01), y0 + 0.05
    ys = [lo + (hi - lo) * i / 60 for i in range(61)]
    ps = [float(dirty_price(b, s, Decimal(repr(y)))) for y in ys]
    p0, dur, cvx = float(v.risk.dirty_price), float(v.risk.modified_duration), float(v.risk.convexity)
    tang = [p0 * (1 - dur * (y - y0)) for y in ys]
    quad = [p0 * (1 - dur * (y - y0) + 0.5 * cvx * (y - y0) ** 2) for y in ys]
    W, H, L, R, T, B = 760, 380, 58, 16, 16, 44
    pmin, pmax = min(min(ps), min(tang)), max(max(ps), max(tang))
    pmin, pmax = (pmin // 10) * 10, -(-pmax // 10) * 10
    X = lambda y: L + (y - lo) / (hi - lo) * (W - L - R)
    Y = lambda p: T + (pmax - p) / (pmax - pmin) * (H - T - B)
    pts = lambda xs, vals: " ".join(f"{X(a):.1f},{Y(c):.1f}" for a, c in zip(xs, vals))
    grid = ""
    for k in range(5):
        pv = pmin + (pmax - pmin) * k / 4
        grid += f'<line class="grid" x1="{L}" x2="{W-R}" y1="{Y(pv):.1f}" y2="{Y(pv):.1f}"/><text x="{L-8}" y="{Y(pv)+4:.1f}" text-anchor="end">{pv:.0f}</text>'
    for k in range(6):
        yv = lo + (hi - lo) * k / 5
        grid += f'<text x="{X(yv):.1f}" y="{H-B+20}" text-anchor="middle">{yv*100:.1f}%</text>'
    return f"""<svg viewBox="0 0 {W} {H}" role="img" aria-label="Price versus yield for {_e(b.name)} with duration tangent and convexity approximation">
{grid}<line class="axis" x1="{L}" x2="{W-R}" y1="{H-B}" y2="{H-B}"/><line class="axis" x1="{L}" x2="{L}" y1="{T}" y2="{H-B}"/>
<polyline points="{pts(ys,tang)}" fill="none" stroke="var(--amber)" stroke-width="1.6" stroke-dasharray="6 4"/>
<polyline points="{pts(ys,quad)}" fill="none" stroke="var(--muted)" stroke-width="1.4"/>
<polyline points="{pts(ys,ps)}" fill="none" stroke="var(--teal)" stroke-width="3"/>
<circle cx="{X(y0):.1f}" cy="{Y(p0):.1f}" r="5.5" fill="var(--surface)" stroke="var(--ink)" stroke-width="2"/>
<text x="{X(y0)+10:.1f}" y="{Y(p0)-10:.1f}" style="fill:var(--ink)">{y0*100:.3f}% / {p0:.3f}</text>
<text x="{W-R}" y="{T+12}" text-anchor="end" style="fill:var(--teal)">exact price</text>
<text x="{W-R}" y="{T+28}" text-anchor="end" style="fill:var(--amber)">duration tangent</text>
<text x="{W-R}" y="{T+44}" text-anchor="end">duration + convexity</text>
<text x="{(L+W-R)/2:.0f}" y="{H-6}" text-anchor="middle">yield (compounded at coupon frequency)</text>
<text x="14" y="{(T+H-B)/2:.0f}" transform="rotate(-90 14 {(T+H-B)/2:.0f})" text-anchor="middle">dirty price per 100</text></svg>"""


def render(valuations: list[Valuation], parity: dict, selfchecks: list[dict], bench: dict,
           demand: dict | None, valuation_date: date, hero_index: int = 0) -> str:
    hero = valuations[hero_index]
    b, r = hero.bond, hero.risk
    rows = []
    for v in valuations:
        ytw = f"{float(v.ytw)*100:.4f}% ({_e(v.workout)})" if v.ytw is not None else "–"
        rows.append([_e(v.bond.name), _e(v.bond.day_count.value), f"{v.bond.frequency}", _f(v.clean),
                     _f(v.accrued), _f(v.dirty), f"{float(v.ytm)*100:.4f}%", ytw, _f(v.risk.modified_duration, 3),
                     _f(v.risk.convexity, 2), _f(v.risk.dv01, 5), _f(v.risk.elasticity, 4)])
    t_val = _table(["Bond", "Day count", "Freq", "Clean", "Accrued", "Dirty", "YTM", "Yield to worst",
                    "Mod. dur.", "Convexity", "DV01", "Elasticity"], rows, num_cols=(2, 3, 4, 5, 6, 8, 9, 10, 11))
    cf = [[str(d), _f(a, 6)] for d, a in b.cashflow_table(hero.settlement)]
    t_cf = _table(["Payment date", "Cash flow per 100"], cf, num_cols=(1,))
    prow = [[_e(k), f'{v["n"]}'] + [f"{v[m]:.1e}" for m in ("clean", "accrued", "ytm", "modified", "macaulay", "convexity")]
            for k, v in parity.items()] if parity else []
    t_par = _table(["Convention", "Bonds", "|Δ clean|", "|Δ accrued|", "|Δ YTM|", "|Δ mod dur|", "|Δ Macaulay|",
                    "|Δ convexity|"], prow, num_cols=range(1, 8)) if prow else '<p class="small">QuantLib not installed: parity skipped.</p>'
    t_chk = _table(["Invariant", "Result", "Detail"],
                   [[_e(c["name"]), '<span class="ok">pass</span>' if c["passed"] else '<span class="fail">FAIL</span>', _e(c["detail"])]
                   for c in selfchecks])
    be, bb = bench["exact"], bench["batch"]
    env = bench["environment"]
    bench_rows = [
        ["Exact Decimal engine: clean price", f'{be["price_bonds_per_sec"]:,.0f} bonds/s',
         f'p50 {be["price_latency_us"]["p50"]:,.0f} µs · p99 {be["price_latency_us"]["p99"]:,.0f} µs'],
        ["Exact Decimal engine: yield solve", "–", f'p50 {be["ytm_latency_us"]["p50"]/1e3:,.1f} ms · p99 {be["ytm_latency_us"]["p99"]/1e3:,.1f} ms'],
        ["Vectorised: clean price", f'{bb["price_bonds_per_sec"]:,.0f} bonds/s', f'speed-up {bench["speedup_batch_vs_exact_price"]:,.0f}× vs exact'],
        ["Vectorised: yield solve", f'{bb["ytm_bonds_per_sec"]:,.0f} bonds/s', f'converged {bb["ytm_converged_fraction"]*100:.2f}%'],
        ["Vectorised: full risk", f'{bb["risk_bonds_per_sec"]:,.0f} bonds/s', "duration, convexity, DV01, elasticity"],
        ["Book refresh, 1,000 bonds", "–", f'p50 {bb["refresh_1000_bonds_ms"]["p50"]:.3f} ms · p99 {bb["refresh_1000_bonds_ms"]["p99"]:.3f} ms'],
        ["Compile (dates → arrays)", f'{bench["build"]["compile_bonds_per_sec"]:,.0f} bonds/s', "one-off per settlement date"],
    ]
    t_bench = _table(["Operation", "Throughput", "Latency / note"], bench_rows)
    dem = ""
    if demand:
        dem = (f'<h2>Price elasticity of demand</h2><p class="lede">Fitted to the sample order book '
               f'(<code>{_e(demand["model"])}</code> model): elasticity <b class="num">{demand["elasticity"]:.3f}</b>, '
               f'95% bootstrap interval [{demand["ci95"][0]:.3f}, {demand["ci95"][1]:.3f}], R² {demand["r2"]:.3f}. '
               f'The data were generated with a true elasticity of −1.8.</p>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bond engine report – {valuation_date}</title><style>{CSS}</style></head><body><main>
<h1>Bond pricing engine</h1>
<p class="lede">Valuation date {valuation_date}. Every figure below was computed by the engine in this run; prices use exact decimal arithmetic and are cross-checked against QuantLib.</p>
<section class="hero"><div class="panel">{price_yield_svg(hero)}</div>
<div class="panel"><b>{_e(b.name)}</b><p class="small">{_e(b.day_count.value)}, {b.frequency}×/year, coupon {float(b.coupon_rate)*100:.3f}%</p>
<dl><dt>Clean price</dt><dd>{_f(hero.clean,6)}</dd><dt>Accrued</dt><dd>{_f(hero.accrued,6)}</dd><dt>Dirty price</dt><dd>{_f(hero.dirty,6)}</dd>
<dt>Yield</dt><dd>{float(hero.ytm)*100:.5f}%</dd><dt>Macaulay duration</dt><dd>{_f(r.macaulay_duration,4)} yrs</dd>
<dt>Modified duration</dt><dd>{_f(r.modified_duration,4)}</dd><dt>Convexity</dt><dd>{_f(r.convexity,3)}</dd>
<dt>DV01 (per 100)</dt><dd>{_f(r.dv01,5)}</dd><dt>Yield elasticity</dt><dd>{_f(r.elasticity,4)}</dd></dl>
<p class="small">Yield elasticity is (dP/P)/(dy/y) = −modified duration × yield: a 1% relative rise in yield moves price by about {abs(float(r.elasticity)):.2f}%.</p></div></section>
<h2>Sample portfolio</h2>{t_val}
<h2>Cash flows: {_e(b.name)}</h2>{t_cf}
{dem}
<h2>Agreement with QuantLib</h2><p class="lede">Randomised bonds (unadjusted dates, seeded). Entries are the largest absolute difference seen.</p>{t_par}
<h2>Invariant checks</h2>{t_chk}
<h2>Performance</h2><p class="lede">{bench["parameters"]["n_bonds"]:,} seeded synthetic bonds · {_e(env["cpu"])} · {env["logical_cores"]} logical core(s) · Python {env["python"]} · NumPy {env["numpy"]}. Vectorised vs exact agree to {bench["differential"]["max_abs_clean_price_diff"]:.1e} in price.</p>{t_bench}
</main></body></html>"""
