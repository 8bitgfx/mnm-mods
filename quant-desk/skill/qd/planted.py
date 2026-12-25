"""Planted cases for the judge: made-up markets where the truth is known. Says how often it catches what it must and how often it
raises a false alarm. The numbers in playbooks/limits.md come from here."""
import math, os, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import data as D, engine as E, judge as J, stats as Q, strategy as Y
from .util import say, table

COSTS = E.Costs(fee=2, half_spread=1, slippage=1, impact=0, borrow=0, financing=0)

SOURCE = {
    "average": '''"""Averages, with the trend or against it."""
PARAMS = {"fast": 5, "slow": 50, "side": 1}
def signal(d, fast, slow, side):
    return ((d.close.rolling(int(fast)).mean() > d.close.rolling(int(slow)).mean()) * 2.0 - 1) * (1 if side > 0 else -1)
''',
    "column": '''"""Follows one of many worthless columns."""
PARAMS = {"which": 0}
LABELS = ["which"]
def signal(d, which):
    return getattr(d, f"x{int(which) % 200}")
''',
    "real": '''"""Follows a column that says something about tomorrow."""
PARAMS = {"smooth": 3}
def signal(d, smooth):
    return d.hint.rolling(int(smooth), min_periods=1).mean().clip(-1.5, 1.5)
''',
    "costs": '''"""Buys yesterday's loser at daily turnover."""
PARAMS = {"size": 1.0}
def signal(d, size):
    return -np.sign(d.close.pct_change(fill_method=None)) * size
import numpy as np
''',
    "hold": '''"""Long, always."""
PARAMS = {"size": 1.0}
def signal(d, size):
    return d.close * 0 + size
''',
    "leak tomorrow": '''"""A little of tomorrow in it."""
PARAMS = {"look": 10}
def signal(d, look):
    r = d.close.pct_change(fill_method=None)
    return (r.rolling(look).mean() / r.rolling(look).std() + 0.1 * (r.shift(-1) / 0.01).fillna(0)).clip(-1, 1)
''',
    "leak whole history": '''"""Compares with the average of all of history."""
PARAMS = {"cut": 0.5}
def signal(d, cut):
    z = (d.close - d.close.mean()) / d.close.std()
    return (z < -cut) * 1.0 - (z > cut) * 1.0
''',
    "leak centred": '''"""A centred average."""
PARAMS = {"look": 9}
def signal(d, look):
    return (d.close.rolling(look, center=True, min_periods=1).mean() > d.close) * 2.0 - 1
''',
    "leak fill": '''"""Fills gaps from later."""
PARAMS = {"every": 5}
def signal(d, every):
    import numpy as np
    s = np.sign(d.close.pct_change(5, fill_method=None))
    return s[np.arange(len(d)) % every == 0].reindex(s.index).bfill().fillna(0)
''',
}


def market(rng, T, drift=0.0):
    """Daily returns with fat tails and calm and wild spells, 16% a year."""
    h = np.zeros(T); h[0] = 1e-4; z = rng.standard_t(5, T) / math.sqrt(5 / 3); r = np.zeros(T)
    for t in range(T):
        r[t] = math.sqrt(h[t]) * z[t]
        if t + 1 < T:
            h[t + 1] = 2e-6 + 0.08 * r[t] ** 2 + 0.90 * h[t]
    return r + drift


def world(r, cols=None):
    ix = pd.date_range("2012-01-02", periods=len(r), freq="B", tz="UTC"); c = pd.DataFrame({"A": 100 * np.cumprod(1 + r)}, index=ix)
    o = c.shift(1).fillna(100.0)
    return D.Panel({"close": c, "open": o, "high": np.maximum(c, o), "low": np.minimum(c, o), **{k: pd.DataFrame({"A": v}, index=ix) for k, v in (cols or {}).items()}})


def load(kind, folder):
    p = Path(folder) / f"{kind.replace(' ', '_')}.py"
    if not p.exists():
        p.write_text(SOURCE[kind], encoding="utf-8")
    return Y.Strategy(p)


def verdict(s, d, params, N=1, var=None, M=None, bench="equal", costs=COSTS):
    sig = Y.run(s, d, params, 60, cuts=60)
    return J.full(s, d, sig, params, costs, 1e5, N, var, M, bench, [], 60, lambda p: s.call(d, p))[0]


def pick(s, d, grid):
    """Tries everything and takes the best, as people do."""
    M, sr = [], []
    for p in grid:
        x = E.backtest(d, s.call(d, p), COSTS); go = J.first_trade(x["S"]); M.append(x["net"]); sr.append(Q.sharpe(x["net"][go:]) * math.sqrt(x["bpy"]))
    return grid[int(np.argmax(sr))], len(grid), float(np.var(sr, ddof=1)), np.column_stack(M), max(sr)


def case(job):
    kind, seed = job; rng = np.random.default_rng([seed, sum(map(ord, kind))]); T = 2520
    with tempfile.TemporaryDirectory() as f:
        if kind == "noise, best of 200 averages":
            s = load("average", f); d = world(market(rng, T)); grid = [{"fast": a, "slow": b, "side": c} for a in range(2, 22, 2) for b in range(25, 125, 10) for c in (1, -1)]
            p, N, var, M, sr = pick(s, d, grid); return kind, verdict(s, d, p, N, var, M)
        if kind == "noise, best of 200 columns":
            s = load("column", f); hold = rng.integers(2, 20, 200); cols = {f"x{i}": np.repeat(rng.choice([-1.0, 0.0, 1.0], T // hold[i] + 1), hold[i])[:T] for i in range(200)}; d = world(market(rng, T), cols)
            p, N, var, M, sr = pick(s, d, [{"which": i} for i in range(200)]); return kind, verdict(s, d, p, N, var, M)
        if kind == "noise, a single try":
            s = load("column", f); h = int(rng.integers(2, 20)); d = world(market(rng, T), {f"x{i}": np.repeat(rng.choice([-1.0, 0.0, 1.0], T // h + 1), h)[:T] for i in range(3)})
            return kind, verdict(s, d, {"which": 0})
        if kind.startswith("one real"):
            want = float(kind.split()[-1]); s = load("column", f); hold = rng.integers(2, 20, 200); cols = {f"x{i}": np.repeat(rng.choice([-1.0, 1.0], T // hold[i] + 1), hold[i])[:T] for i in range(200)}
            r = market(rng, T); r[1:] += cols["x77"][:-1] * (want * 0.01 / math.sqrt(252) + 0.0008 / hold[77]); d = world(r, cols)
            p, N, var, M, sr = pick(s, d, [{"which": i} for i in range(200)]); return kind, verdict(s, d, p, N, var, M) | {"found": p["which"] == 77}
        if kind.startswith("real edge"):
            want = float(kind.split()[-1]); x = np.zeros(T)
            for t in range(1, T):
                x[t] = 0.9 * x[t - 1] + math.sqrt(1 - 0.81) * rng.standard_normal()
            r = market(rng, T); r[1:] += x[:-1] * want * 1.12 * 0.01 / math.sqrt(252); s = load("real", f); d = world(r, {"hint": x})
            p, N, var, M, sr = pick(s, d, [{"smooth": k} for k in range(1, 11)]); return kind, verdict(s, d, p, N, var, M)
        if kind == "costs eat it":
            r = market(rng, T)
            for t in range(1, T):
                r[t] -= 0.001 * np.sign(r[t - 1])
            s = load("costs", f); return kind, verdict(s, world(r), s.params, costs=E.Costs(fee=10, half_spread=2, slippage=2, impact=0, borrow=0))
        if kind == "only the market":
            s = load("hold", f); return kind, verdict(s, world(market(rng, T, 0.0007)), s.params)
        s = load(kind, f); return kind, verdict(s, world(market(rng, T)), s.params)


TRAPS = ["noise, a single try", "noise, best of 200 averages", "noise, best of 200 columns", "leak tomorrow", "leak whole history", "leak centred", "leak fill", "costs eat it", "only the market"]
EDGES = ["real edge, true Sharpe 1.0", "real edge, true Sharpe 1.5", "real edge, true Sharpe 2.0", "real edge, true Sharpe 3.0", "one real among 200 tries, true Sharpe 1.5", "one real among 200 tries, true Sharpe 2.5"]


def main(a):
    jobs = [(k, a.seed + i) for k in TRAPS + EDGES for i in range(a.rounds)]; count, why = {}, {}
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        for k, v in pool.map(case, jobs, chunksize=4):
            count.setdefault(k, []).append(v["kind"]); why.setdefault(k, []).append(v["cause"])
    share = lambda k, *w: sum(x in w for x in count[k]) / len(count[k])
    rows = [[k, *(f"{share(k, w):.0%}" for w in ("real", "unproven", "luck", "broken"))] for k in TRAPS + EDGES]
    fooled = sum(x == "real" for k in TRAPS for x in count[k]) / sum(len(count[k]) for k in TRAPS); leaks = np.mean([share(k, "broken") for k in TRAPS if k.startswith("leak")]); wrong = {k: share(k, "luck", "broken") for k in EDGES}
    return say({"title": f"Planted cases, {a.rounds} of each, 10 years of daily bars", "lines": table(rows, ["truth", "called real", "unproven", "luck", "broken"]), "verdict": f"fooled in {fooled:.1%} of the traps, look-ahead caught in {leaks:.0%}, a true Sharpe of 2 called real in {share("real edge, true Sharpe 2.0", "real"):.0%}",
                "reasons": [f"{k}: wrongly called luck or broken in {v:.0%}" for k, v in wrong.items()], "next": "See playbooks/limits.md. A real but weak edge is often 'unproven': ten years can't show it. That is the price of not being fooled.", "counts": {k: {w: share(k, w) for w in ("real", "unproven", "luck", "broken")} for k in count}, "causes": {k: {c: v.count(c) for c in set(v) if c} for k, v in why.items()}, "fooled": fooled}, a.json, 0 if fooled < 0.05 and leaks > 0.99 else 1)
