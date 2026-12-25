"""Loads a strategy file and runs it so that it can't see the future, and finds out when it tried.

A strategy file:
    '''One line: the idea and why somebody would lose money to you.'''
    PARAMS = {"fast": 10, "slow": 50}
    GRID = {"fast": [5, 10, 20], "slow": [50, 100]}     # optional, for sweep and walkforward
    LABELS = ["which"]                                  # optional: parameters whose number is a name, so 4 isn't close to 5
    def signal(d, fast, slow):                          # d.close, d.open, d.high, d.low, d.volume: time down, symbols across
        return (d.close.rolling(fast).mean() > d.close.rolling(slow).mean()) * 1.0
It returns the wanted weights (1 is all capital, -0.5 is half of it short), decided at each bar's close. They are traded at the next bar.
"""
import ast, itertools, os, re, sys, sysconfig, time
from pathlib import Path

import numpy as np
import pandas as pd

from .util import Problem, sha

_guard = {"on": False, "seen": set()}
_free = tuple({os.path.normcase(os.path.realpath(p)) for p in [sys.prefix, sys.base_prefix, sysconfig.get_paths()["stdlib"], str(Path(__file__).parent)]})


class Outside(Exception):
    pass


def _hook(event, args):
    """While a strategy runs it may read no file and no network: the truncation test could not see what comes in that way."""
    if not _guard["on"]:
        return
    if event == "open" and isinstance(args[0], (str, bytes)):
        p = os.path.normcase(os.path.realpath(os.fsdecode(args[0])))
        if p.startswith(_free) or p in (os.path.normcase(os.path.realpath(os.devnull)),):
            return
        _guard["seen"].add("a file")
        raise Outside("it opens a file of its own")
    if event in ("socket.connect", "socket.getaddrinfo"):
        _guard["seen"].add("the network")
        raise Outside("it goes to the network")
    if event in ("subprocess.Popen", "os.system"):
        _guard["seen"].add("another program")
        raise Outside("it starts another program")


sys.addaudithook(_hook)


class Strategy:
    def __init__(self, path):
        self.path = Path(path)
        if not self.path.exists():
            raise Problem(f"there is no strategy file {self.path.name}")
        self.source = self.path.read_text(encoding="utf-8-sig")
        try:
            self.tree = ast.parse(self.source)
        except SyntaxError as e:
            raise Problem(f"{self.path.name} line {e.lineno}: {e.msg}") from None
        self.name = self.path.stem
        self.idea = (ast.get_docstring(self.tree) or "").strip()
        self.code = sha(ast.dump(self.tree))  # comments and spacing don't make it another strategy
        env = self.fresh()
        self.params, self.grid = dict(env.get("PARAMS") or {}), dict(env.get("GRID") or {})
        self.labels = [str(x) for x in env.get("LABELS") or []]
        self.name = str(env.get("NAME") or self.name)[:60]
        if set(self.grid) - set(self.params):
            raise Problem(f"GRID has {', '.join(set(self.grid) - set(self.params))}, which PARAMS doesn't")

    def fresh(self):
        """Its own new namespace each time, so nothing learnt from a longer run is left in it."""
        env = {"__name__": "strategy", "__file__": str(self.path)}
        _guard["on"] = True
        try:
            exec(compile(self.source, str(self.path), "exec"), env)
        except Outside as e:
            raise Problem(f"{self.path.name} can't be judged: {e}. Bring the data in as columns of the dataset") from None
        except Exception as e:
            raise Problem(f"{self.path.name} doesn't load: {type(e).__name__}: {str(e)[:160]}") from None
        finally:
            _guard["on"] = False
        if not callable(env.get("signal")):
            raise Problem(f"{self.path.name} has no function signal(d, ...)")
        return env

    def smells(self):
        """What reads like a look into the future, or like knowing history by heart."""
        out = []
        for n in ast.walk(self.tree):
            if isinstance(n, ast.Call):
                f = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
                values = [*n.args, *[k.value for k in n.keywords]]
                if f in ("shift", "diff", "pct_change", "roll") and any(isinstance(a, ast.UnaryOp) and isinstance(a.op, ast.USub) for a in values):
                    out.append((n.lineno, f"{f}() with a negative number takes from later bars"))
                if f in ("bfill", "backfill"):
                    out.append((n.lineno, f"{f}() fills with later values"))
                if any(k.arg == "center" and getattr(k.value, "value", False) for k in n.keywords):
                    out.append((n.lineno, "center=True uses later bars"))
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.search(r"\b(19|20)\d\d-[01]\d", n.value) and n.value.strip() != self.idea:
                out.append((n.lineno, "a date is written in the code: it may know history by heart"))
        return [{"line": a, "text": b, "date": "by heart" in b} for a, b in sorted(set(out))]

    def call(self, d, params, env=None):
        env = env or self.fresh()
        _guard["on"] = True
        try:
            w = env["signal"](d, **params)
        except Outside as e:
            raise Problem(f"{self.name} can't be judged: {e}. Bring the data in as columns of the dataset") from None
        finally:
            _guard["on"] = False
        n, k = len(d), len(d.symbols)
        if isinstance(w, pd.Series):
            w = w.to_frame() if k == 1 or len(w) == n else w
        if isinstance(w, pd.DataFrame):
            if w.shape[1] == k and set(w.columns) == set(d.symbols):
                w = w[d.symbols]
            elif w.shape[1] == 1 and k == 1:
                pass
            else:
                raise Problem(f"signal() returned columns {list(w.columns)[:5]}, wanted the symbols")
            if not w.index.equals(d.index):
                w = w.reindex(d.index)
        a = np.asarray(w, float)
        if a.ndim == 1 and k == 1:
            a = a[:, None]
        if a.shape != (n, k):
            raise Problem(f"signal() returned a table of {a.shape}, wanted {(n, k)}: one row a bar, one column a symbol")
        if np.isinf(a).any():
            raise Problem("signal() returned an infinite weight; it divides by zero somewhere")
        return np.nan_to_num(a, nan=0.0)


def variants(grid, params, most=None, seed=0):
    keys = list(grid)
    rows = [dict(zip(keys, v)) for v in itertools.product(*[grid[k] for k in keys])]
    if most and len(rows) > most:
        pick = sorted(np.random.default_rng(seed).choice(len(rows), most, replace=False)); rows = [rows[i] for i in pick]
    return [{**params, **r} for r in rows] or [dict(params)]


def run(s, d, params, budget=20.0, cuts=None):
    """The signals, and a report on the future. When there is time each bar's signal comes from a call that got only the bars
    up to it, so looking ahead is impossible. Otherwise the whole-history signals are used and checked at many cuts."""
    n = len(d)
    if n < 30:
        raise Problem(f"only {n} bars; that shows nothing")
    # Time it on half the data, before the strategy ever sees the rest.
    half, t0 = d.upto(n // 2), time.perf_counter()
    try:
        a = s.call(half, params)
        cost = time.perf_counter() - t0
        b = s.call(d.upto(n // 2), params)
    except Problem:
        raise
    except Exception as e:
        raise Problem(f"signal() failed on {n // 2} bars: {type(e).__name__}: {str(e)[:200]}") from None
    if not np.allclose(a, b, atol=1e-9):
        return a, {"mode": "none", "repeatable": False, "leak": False, "bars": 0, "mismatch": 0}
    every = cuts is None and cost * n * 1.2 <= budget
    if every:
        at = range(1, n + 1)
    else:
        k = min(n - 2, cuts or max(40, int(budget / max(cost, 1e-4) / 1.2)))
        rng = np.random.default_rng(7)
        at = sorted({n - 1, n - 2, *(int(x) for x in rng.choice(np.arange(max(2, n // 10), n), min(k, n - max(2, n // 10)), replace=False))})
    last, started, env = {}, False, s.fresh()
    for c in at:
        try:
            last[c] = s.call(d.upto(c), params, env)[-1]
            started = True
        except Problem:
            raise
        except Exception as e:
            if started and c > n // 10:
                raise Problem(f"signal() failed at bar {c} ({d.index[c - 1]:%Y-%m-%d}): {type(e).__name__}: {str(e)[:160]}") from None
            last[c] = np.zeros(len(d.symbols))  # not enough history yet
    full = s.call(d.upto(n), params)
    off = [c for c in last if not np.allclose(last[c], full[c - 1], atol=1e-6, rtol=1e-6) and c > 1]
    # A strategy that merely starts later on short history isn't looking ahead: only judge bars where the short run had begun.
    begun = next((c for c in sorted(last) if np.abs(last[c]).sum() > 0), n)
    real = [c for c in off if c >= begun or c > n // 3]
    report = {"mode": "every bar" if every else "cuts", "repeatable": True, "bars": len(last), "mismatch": len(real), "leak": bool(real),
              "first": str(d.index[real[0] - 1])[:16] if real else None, "outside": sorted(_guard["seen"])}
    honest = np.array([last[c] for c in range(1, n + 1)]) if every else full
    return honest, {**report, "full": full}
