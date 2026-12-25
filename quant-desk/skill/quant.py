# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.1", "pandas==2.3.3", "scipy==1.17.0", "pyarrow==22.0.0"]
# ///
"""Quant Desk: honest research on trading ideas. Research and paper trading only: nothing here can place a real order.

  uv run --locked --script quant.py <command> --help
"""
import argparse, json, math, os, re, sys
sys.dont_write_bytecode = True  # the skill's folder must stay as it was approved
from pathlib import Path

import numpy as np
import pandas as pd

from qd import arb as A, asof as F, data as D, engine as E, judge as J, ledger as L, options as O, risk as R, stats as Q, strategy as Y
from qd.util import Problem, clean, file_sha, folder, home, now_iso, num, pct, read_json, say, sha, slug, table, warn, write_bytes, write_json

ALWAYS = "Research only: this desk has no way to place a real order."


# ---- what the backtest commands share
def value(text):
    for t in (int, float):
        try:
            return t(text)
        except ValueError:
            pass
    return {"true": True, "false": False}.get(text.lower(), text)


def setup(a):
    s = Y.Strategy(a.strategy)
    for p in a.param or []:
        k, _, v = p.partition("=")
        if k not in s.params:
            raise Problem(f"{s.name} has no parameter {k}; it has {', '.join(s.params) or 'none'}")
        s.params[k] = value(v)
    f, meta = D.get(a.data)
    if a.symbols:
        want = a.symbols.split(","); lack = set(want) - set(meta["symbols"])
        if lack:
            raise Problem(f"{meta['name']} has no {', '.join(sorted(lack))}")
        f = f[f["symbol"].isin(want)]; meta = {**meta, "symbols": sorted(want)}
    if a.start or a.end:
        t0 = f["time"].min() if not a.start else pd.Timestamp(a.start, tz="UTC"); t1 = f["time"].max() if not a.end else pd.Timestamp(a.end, tz="UTC")
        f = f[(f["time"] >= t0) & (f["time"] <= t1)]
        if not len(f):
            raise Problem("no bars in that period")
    if a.start or a.end or a.symbols:
        meta["problems"] = D.check(f, meta)
    d = D.panel(f, meta); c = E.default_costs(meta); c = E.Costs(**{k: getattr(a, k) if getattr(a, k, None) is not None else v for k, v in E.asdict(c).items()})
    return s, d, meta, c, f"{a.start or ''}..{a.end or ''}"


def look_back(s):
    """The graveyard is asked before every new idea, not only when somebody remembers to."""
    dead = L.search(f"{s.name} {s.idea}", s.code)
    return dead, [f"[graveyard] {'this very code was' if g['same_code'] else 'a similar idea,'} {g['name']!r}{'' if g['same_code'] else ', was'} killed on {g['at'][:10]}: {g['why']}" for g in dead[:3]]


def leak_text(r):
    if r.get("repeatable") is False:
        return "NOT REPEATABLE: two runs on the same bars differ"
    if r["leak"]:
        return f"LOOKS INTO THE FUTURE: {r['mismatch']} of {r['bars']} signals change when later bars are removed (first at {r['first']})"
    return f"no look-ahead: {'every one of' if r['mode'] == 'every bar' else 'at'} {r['bars']} {'signals was made without seeing later bars' if r['mode'] == 'every bar' else 'cuts the signal is the same without the later bars'}"


def one_run(s, d, meta, costs, a, params=None):
    params = params or s.params; sig = Y.run(s, d, params, a.budget); x = E.backtest(d, sig[0], costs, a.capital, getattr(a, "delay", 0) or 0); go = J.first_trade(x["S"])
    return sig, x, go, E.metrics(x["net"][go:], x["bpy"], {k: (v[go:] if isinstance(v, np.ndarray) else v) for k, v in x.items()})


def bench_name(a, d):
    if a.benchmark not in ("equal", "none") and a.benchmark not in d.symbols:
        raise Problem(f"the benchmark is equal, none or a symbol of the data ({', '.join(d.symbols[:8])})")
    return a.benchmark


def tries(meta, own, also):
    """The number of tries, the spread of their yearly Sharpes, and the tries."""
    t = L.tried(meta["symbols"], meta["interval"]); sr = [x["sharpe"] for x in t.values() if isinstance(x.get("sharpe"), (int, float))]
    return max(1, len(t)) + also, float(np.var(sr, ddof=1)) if len(sr) > 1 else None, t


def cmd_backtest(a):
    s, d, meta, costs, window = setup(a); dead, lines = look_back(s); sig, x, go, m = one_run(s, d, meta, costs, a)
    L.log("backtest", s, meta, window, [{"params": s.params, "sharpe": m["sharpe"], "bars": m["bars"], "note": "delay" if a.delay else ""}], d.index.asi8, x["net"][:, None])
    n, var, _ = tries(meta, 1, a.also_tried); b = None if bench_name(a, d) == "none" else E.benchmark(d, a.benchmark)[go:]
    lines += [f"{d.index[go]:%Y-%m-%d} to {d.index[-1]:%Y-%m-%d}, {m['bars']} bars, {len(d.symbols)} symbols, settings {s.params}", leak_text(sig[1]),
              f"after costs: {pct(m['cagr'])} a year, volatility {pct(m['vol'])}, Sharpe {num(m['sharpe'])}, worst drawdown {pct(m['max_drawdown'])}",
              f"before costs: Sharpe {num(m['gross_sharpe'])}. Costs take {pct(m['cost_drag'])} a year at {num(m['turnover'], 1)} times the capital traded a year",
              f"costs: {costs.text()}", f"bets: {m['bets']}, in the market {pct(m['in_market'], 0)} of the time, on average {pct(m['net_exposure'], 0)} net and {pct(m['gross_exposure'], 0)} gross"]
    if b is not None:
        bm = E.metrics(b, x["bpy"]); lines.append(f"just holding ({a.benchmark}): {pct(bm['cagr'])} a year, Sharpe {num(bm['sharpe'])}, worst drawdown {pct(bm['max_drawdown'])}")
    if x["no_volume"]:
        lines.append("note: no volume in the data, so market impact is not counted")
    if meta.get("no_open"):
        lines.append("note: no opens in the data, so orders fill at the NEXT bar's close")
    if x["participation"] > 0.1:
        lines.append(f"note: at {a.capital:g} it once trades {pct(x['participation'], 0)} of a day's volume. That isn't doable")
    if x["vanished"]:
        lines.append(f"note: {x['vanished']} held positions ended with their prices; each lost {pct(-costs.delist, 0)}")
    if x["ruined"]:
        lines.append("note: it lost all its capital")
    lines += [f"[{p['level']}] {p['text']}" for p in meta["problems"]] + [f"line {z['line']}: {z['text']}" for z in s.smells()]
    cap = None
    if a.capacity:
        cap = E.capacity(d, sig[0], costs)
        lines += ["", *table([[f"{r['capital']:.0e}", num(r["sharpe"]), pct(r["cagr"]), f"{r['dollars']:,.0f}", pct(r["participation"], 2)] for r in cap["rows"]], ["capital", "Sharpe", "a year", "made a year", "most of a day's volume"])]
        lines.append((f"The Sharpe halves at about {cap['halves_at']:.0e}. " if cap["halves_at"] else "The Sharpe holds over this range. ") + (f"More than {cap['best_dollars_at']:.0e} earns no more money." if cap["best_dollars_at"] else "It earns nothing at any size.") if cap["measured"] else "Capacity can't be told without volume.")
    broken = sig[1]["leak"] or not sig[1]["repeatable"]
    return say({"title": f"{s.name} on {meta['name']}", "lines": lines, "verdict": "broken: " + leak_text(sig[1]) if broken else f"not judged yet. This was try {n} on this data; a backtest alone proves nothing",
                "next": "Take the future out of the signal." if broken else f"judge {a.strategy} --data {a.data}", "metrics": m, "leak": {k: v for k, v in sig[1].items() if k != "full"}, "trials": n, "graveyard": dead, "capacity": cap, "problems": meta["problems"]}, a.json, 1 if broken else 0)


def grid_runs(s, d, costs, a, most):
    rows = Y.variants(s.grid, s.params, most, a.seed)
    out, bad, leak = [], 0, None
    for p in rows:
        try:
            sig = Y.run(s, d, p, a.budget / max(1, len(rows)), cuts=None if len(rows) < 5 else 12); x = E.backtest(d, sig[0], costs, a.capital); go = J.first_trade(x["S"])
            leak = leak or (sig[1] if sig[1]["leak"] or not sig[1]["repeatable"] else None)
            out.append((p, x["net"], Q.sharpe(x["net"][go:]) * math.sqrt(x["bpy"]), x["bpy"]))
        except Problem as e:
            bad += 1; warn(f"{p}: {e}")
    if not out:
        raise Problem("no settings could be run")
    return out, bad, leak


def cmd_sweep(a):
    s, d, meta, costs, window = setup(a)
    if not s.grid:
        raise Problem(f"{a.strategy} has no GRID, such as GRID = {{\"fast\": [5, 10, 20]}}")
    dead, lines = look_back(s); out, bad, leak = grid_runs(s, d, costs, a, a.most); M = np.column_stack([o[1] for o in out]); bpy = out[0][3]
    L.log("sweep", s, meta, window, [{"params": p, "sharpe": sr, "bars": len(M)} for p, _, sr, _ in out], d.index.asi8, M)
    n, var, t = tries(meta, len(out), a.also_tried); best = max(out, key=lambda o: o[2]); o = Q.pbo(M) if M.shape[1] > 1 else None; hurdle = Q.expected_max(n, Q.try_variance(None if var is None else var / bpy, len(M), n)) * math.sqrt(bpy)
    top = sorted(out, key=lambda o: -o[2])[:8]
    lines += [f"{len(out)} settings run and written in the ledger" + (f", {bad} failed" if bad else ""), *table([[json.dumps({k: p[k] for k in s.grid}), num(sr)] for p, _, sr, _ in top], ["settings", "Sharpe"]),
              f"middle of all: {num(float(np.median([x[2] for x in out])))}, {pct(float(np.mean([x[2] > 0 for x in out])), 0)} above zero", f"tries on this data so far: {n}. The best of so many worthless ones is expected to show {num(hurdle)}"]
    if o:
        lines.append(f"chance that the best is overfitted (PBO): {pct(o['pbo'], 0)}")
    if leak:
        v, nx = "broken: " + leak_text(leak), "Take the future out of the signal."
    elif best[2] <= hurdle:
        v, nx = "luck: the best one is no better than chance picks from so many tries", f"kill it, and say why: kill {a.strategy} --why \"...\""
    else:
        v, nx = "the best is above what chance gives; not judged yet", "judge " + a.strategy + f" --data {a.data} " + " ".join(f"--param {k}={best[0][k]}" for k in s.grid)
    return say({"title": f"Sweep of {s.name} on {meta['name']}", "lines": lines, "verdict": v, "next": nx, "best": best[0], "best_sharpe": best[2], "hurdle": hurdle, "trials": n, "overfit": o}, a.json, 1 if leak else 0)


def cmd_walk(a):
    s, d, meta, costs, window = setup(a)
    if not s.grid:
        raise Problem("walk-forward picks among settings, so the strategy needs a GRID")
    out, bad, leak = grid_runs(s, d, costs, a, a.most); M = np.column_stack([o[1] for o in out]); bpy = out[0][3]; r = math.sqrt(bpy)
    L.log("walkforward", s, meta, window, [{"params": p, "sharpe": sr, "bars": len(M)} for p, _, sr, _ in out], d.index.asi8, M)
    if len(M) < 40 * (a.folds + 2):
        raise Problem(f"{len(M)} bars are too few for {a.folds} folds")
    at, oos, picks, ins = J.walk_forward(M, a.folds, a.embargo); cv = J.purged_cv(M, 6, 2, a.horizon, a.embargo); m = E.metrics(oos, bpy)
    keep = m["sharpe"] / (ins * r) if ins > 0 else 0
    lines = [f"{len(out)} settings, {a.folds} steps. Each time the best on the past was traded on the next stretch, {a.embargo} bars left out in between", f"chosen on the past: Sharpe {num(ins * r)}. On the stretch after: {num(m['sharpe'])}, {pct(m['cagr'])} a year, worst drawdown {pct(m['max_drawdown'])}",
             "picked: " + "; ".join(json.dumps({k: out[j][0][k] for k in s.grid}) for j in picks), f"purged cross-validation, {cv['splits']} splits: {num(cv['in'] * r)} in training, {num(cv['out'] * r)} in the test, {pct(cv['lost'], 0)} of the tests lost money"]
    ok = m["sharpe"] > 0.5 * ins * r > 0 and cv["lost"] < 0.35 and not leak
    return say({"title": f"Walk-forward of {s.name} on {meta['name']}", "lines": lines, "verdict": "broken: " + leak_text(leak) if leak else "choosing its settings works outside the time they were chosen on" if ok else f"choosing its settings doesn't carry over: {pct(max(0, keep), 0)} of the Sharpe is left outside",
                "next": f"judge {a.strategy} --data {a.data}" if ok else "Fewer settings or a simpler rule, or kill it.", "oos": m, "in_sample": ins * r, "picks": [out[j][0] for j in picks], "cv": {k: (v * r if k in ("in", "out", "low") else v) for k, v in cv.items() if k not in ("picks", "outs")}}, a.json, 0 if ok else 1)


# ---- the judge
def thin(x, most=120):
    x = np.asarray(x, float)
    return x[np.unique(np.linspace(0, len(x) - 1, min(most, len(x))).astype(int))].tolist()


def daily(net, index):
    """By calendar day, nights and weekends at zero, as the paper book marks it."""
    r = pd.Series(np.log1p(np.maximum(net, -0.999999)), index=index).groupby(index.normalize()).sum()
    return np.expm1(r.reindex(pd.date_range(r.index[0], r.index[-1], freq="D"), fill_value=0.0).to_numpy(float))


def evidence_dir(project):
    p = Path(project)
    if not p.is_dir():
        raise Problem("--evidence wants the project's folder")
    return p.resolve(), p.resolve() / "mnm-evidence" / "quant-desk"


def seal(row):
    """A hash over the file's own text, so an edit by hand shows. It stops mistakes, not a determined cheat: whoever can run this can also forge it."""
    text = json.dumps(clean({**row, "seal": ""}), indent=1, ensure_ascii=False) + "\n"
    return text.replace('"seal": ""', f'"seal": "{sha(text)}"')


def write_evidence(project, a, s, meta, v, m, params, costs):
    root, out = evidence_dir(project); inside = lambda p: Path(p).resolve().is_relative_to(root); rel = lambda p: Path(p).resolve().relative_to(root).as_posix()
    if not inside(s.path):
        raise Problem("the strategy file isn't in that project, so the evidence would point nowhere")
    inputs = [{"file": rel(s.path), "sha256": file_sha(s.path)}]
    if meta.get("path"):
        inputs.append({"file": rel(meta["path"]), "sha256": file_sha(meta["path"])} if inside(meta["path"]) else {"outside": Path(meta["path"]).name, "sha256": file_sha(meta["path"])})
    else:
        inputs.append({"dataset": meta["name"], "sha256": meta["sha256"]})
    name = slug(f"{s.name}-{sha(json.dumps(clean(params), sort_keys=True))[:6]}")
    line = ["judge", rel(s.path), "--data", rel(meta["path"]) if meta.get("path") and inside(meta["path"]) else Path(a.data).name, *[f"--param {k}={x}" for k, x in params.items()], *[f"--{k} {getattr(a, k)}" for k in ("start", "end", "symbols") if getattr(a, k)]]
    row = {"mod": "quant-desk", "made": now_iso(), "strategy": s.name, "verdict": v["kind"], "cause": v["cause"], "reasons": v["reasons"], "rejected": False, "sharpe": m["sharpe"], "trials": m["trials"], "chance": m["dsr"], "costs": costs.text(), "inputs": inputs, "command": " ".join(line)}
    write_bytes(out / f"{name}.json", seal(row).encode("utf-8"))
    return f"mnm-evidence/quant-desk/{name}.json"


def cmd_judge(a):
    s, d, meta, costs, window = setup(a); bn = bench_name(a, d); dead, lines = look_back(s); sig = Y.run(s, d, s.params, a.budget)
    x = E.backtest(d, sig[0], costs, a.capital); go = J.first_trade(x["S"])
    if x["bets"] == 0:
        raise Problem("the strategy never takes a position on this data")
    L.log("judge", s, meta, window, [{"params": s.params, "sharpe": Q.sharpe(x["net"][go:]) * math.sqrt(x["bpy"]), "bars": len(d) - go}], d.index.asi8, x["net"][:, None])
    n, var, t = tries(meta, 1, a.also_tried); M = L.matrix(t, d.index.asi8)
    v, m, x, more = J.full(s, d, sig, s.params, costs, a.capital, n, var, M, bn, meta["problems"], a.budget, lambda p: s.call(d.upto(len(d)), p), a.survivors_ok is not None)
    if sig[1]["leak"] and sig[1]["mode"] == "every bar":
        fake = E.backtest(d, sig[1]["full"], costs, a.capital); v["notes"].append(f"With the future in it the Sharpe looked like {num(Q.sharpe(fake['net'][go:]) * math.sqrt(x['bpy']))}; made from the past only it is {num(m['sharpe'])}.")
    if a.survivors_ok:
        v["notes"].append(f"Survivorship was waved through: {a.survivors_ok[:150]}")
    if a.also_tried:
        v["notes"].append(f"{a.also_tried} tries made elsewhere are counted.")
    cap = E.capacity(d, sig[0], costs); net = x["net"][go:]; bench = more["bench"]; index = d.index[go:]; day = daily(net, index); sr = Q.sharpe(day); shrink = sr * sr / (sr * sr + 1 / len(day))
    name = slug(a.name or s.name)
    row = {"id": name, "name": a.name or s.name, "at": now_iso(), "idea": s.idea[:300], "kind": v["kind"], "cause": v["cause"], "reasons": v["reasons"], "good": v["good"], "notes": v["notes"], "change": v["change"], "data": meta["name"], "symbols": meta["symbols"][:40], "source": meta.get("source"), "interval": meta["interval"],
           "params": s.params, "code": s.code, "from": str(index[0])[:10], "to": str(index[-1])[:10], "measures": m, "metrics": more["metrics"], "stress": more["stress"], "gross_sharpe": more["gross_sharpe"], "neighbours": more["neighbours"], "capacity": cap, "costs": E.asdict(costs),
           "equity": thin(np.cumprod(1 + net)), "bench": thin(np.cumprod(1 + bench)) if bench is not None else None, "drawdown": thin(Q.drawdown(net)),
           # What paper trading is held against. The average is pulled towards zero by how uncertain it is.
           "expect": {"mean": float(day.mean() * shrink), "sd": float(day.std(ddof=1)), "backtest_mean": float(day.mean()), "drawdowns": R.drawdown_table(day), "cost_bp": costs.fee + costs.half_spread + costs.slippage, "turnover_day": float(x["turnover"][go:].sum() / len(day))}}
    write_json(folder("verdicts") / f"{name}.json", row)
    lines += [f"{row['from']} to {row['to']}, {m['bars']} bars, settings {s.params}", leak_text(sig[1]), f"Sharpe {num(m['sharpe'])} after costs ({num(more['gross_sharpe'])} before), {pct(more['metrics']['cagr'])} a year, worst drawdown {pct(more['metrics']['max_drawdown'])}",
              (f"{n} tries on this data: the best of so many worthless ones is expected to show {num(m['hurdle'])}" if n > 1 else "the first try on this data") + f". Deflated Sharpe {pct(m['dsr'])}" + (f" ({pct(m['dsr_published'])} with the spread of the tries as published)" if m["dsr_published"] is not None else "") + f", as a single try {pct(m['psr'])}",
              f"90% range of the Sharpe {num(m['interval'][0])} to {num(m['interval'][1])}" + (f", PBO {pct(m['overfit']['pbo'], 0)}" if m["overfit"] else ""),
              "stress: " + ", ".join(f"{k} {num(z)}" for k, z in more["stress"].items()) + (f", breaks even at {m['breakeven_bp']:.0f} bp a trade" if m["breakeven_bp"] else "")]
    if "quarters" in m:
        lines += ["equal periods: " + ", ".join(num(q) for q in m["quarters"]), "markets: " + ", ".join(f"{k} {num(z['sharpe'])}" for k, z in m["regimes"].items())]
    if cap["measured"]:
        lines.append(f"size: {'Sharpe halves at about ' + format(cap['halves_at'], '.0e') if cap['halves_at'] else 'Sharpe holds up to 1e10'}" + (f", most money made with {cap['best_dollars_at']:.0e}" if cap["best_dollars_at"] else ""))
    lines += [f"[{p['level']}] {p['text']}" for p in meta["problems"] if p["level"] != "bad"] + [f"line {z['line']}: {z['text']}" for z in s.smells()]
    ev = write_evidence(a.evidence, a, s, meta, v, m, s.params, costs) if a.evidence else None
    if ev:
        lines.append(f"evidence: {ev}")
    nx = v["change"] + (f" Then: node paper.mjs start {name}" if v["kind"] == "real" else "")
    return say({"title": f"Judging {row['name']} on {meta['name']}", "lines": lines, "verdict": v["verdict"].upper(), "kind": v["kind"], "cause": v["cause"], "reasons": v["reasons"] + v["notes"] + [f"for it: {g}" for g in v["good"]], "next": nx, "measures": m, "stress": more["stress"], "capacity": cap, "graveyard": dead, "evidence": ev, "note": ALWAYS}, a.json, 0 if v["kind"] == "real" else 1)


def cmd_autopsy(a):
    s, d, meta, costs, window = setup(a); sig, x, go, m = one_run(s, d, meta, costs, a); index = d.index[go:]; cols, names = [], []
    L.log("autopsy", s, meta, window, [{"params": s.params, "sharpe": m["sharpe"], "bars": m["bars"]}], d.index.asi8, x["net"][:, None])
    if bench_name(a, d) != "none":
        cols.append(E.benchmark(d, a.benchmark)[go:]); names.append("market")
    for f in a.factors or []:
        if f == "french":
            if meta["interval"] != "1d":
                raise Problem("the French factors are daily; this data isn't")
            t = D.french_factors().reindex(index); have = t["SMB"].notna().mean()
            if have < 0.8:
                raise Problem(f"the French factors cover only {pct(have, 0)} of these days (they end {D.french_factors().index[-1]:%Y-%m-%d}); shorten the period with --end")
            for c in ("SMB", "HML", "RMW", "CMA"):
                cols.append(t[c].fillna(0).to_numpy(float)); names.append(c)
            continue
        g, gm = D.get(f); p = g.pivot_table(index="time", columns="symbol", values="close"); r = p.pct_change(fill_method=None) if (p.abs() > 1).any().any() and not a.factor_returns else p
        for c in r:
            cols.append(r[c].reindex(index).fillna(0).to_numpy(float)); names.append(str(c))
    z = J.autopsy(x["net"][go:], x["gross"][go:], (x["gross"] - x["net"])[go:], np.column_stack(cols) if cols else None, names); z["best"] = [str(index[i])[:10] for i in z["best"]]; y = m["years"]; tot = z["net"]
    rows = [[p["name"], pct(p["profit"] / y), f"beta {p['beta']:.2f}", f"t {p['t']:.1f}"] for p in z["parts"]] + [[f"{2 * z['k']} most extreme days", pct(z["lucky"] / y), "", ""], ["the rest: ordinary days", pct(z["rest"] / y), "", f"t {z['rest_t']:.1f}"], ["costs", pct(z["costs"] / y), "", ""], ["profit after costs", pct(tot / y), "", ""]]
    own = z["rest"] + z["costs"]; market = sum(p["profit"] for p in z["parts"])
    if tot <= 0:
        v = "there is no profit to explain" + ("; costs took it" if z["gross"] > 0 else "")
    elif market > 0.6 * z["gross"]:
        v = f"mostly the market and factors ({pct(market / z['gross'], 0)} of the profit before costs). You can buy that cheaper"
    elif z["lucky"] > 0.5 * z["gross"] or z["without_best"] <= 0:
        v = "mostly a few extreme days"
    elif z["rest_t"] >= 2 and own > 0:
        v = "mostly its own, spread over ordinary days"
    else:
        v = "its own part is too small or too noisy to tell from nothing"
    return say({"title": f"Where {s.name} made its money, a year, of the capital (simple sums, without compounding)", "lines": table(rows, ["part", "a year", "", ""]) + [f"best days: {', '.join(z['best'])}. Without them: {pct(z['without_best'] / y)} a year", leak_text(sig[1])], "verdict": v, "next": "If it is the market: hedge it and judge what is left. If it is a few days: ask what happened on them.", "autopsy": z}, a.json)


# ---- data
def cmd_data(a):
    if a.do == "get":
        frames, extra = [], {}
        syms = a.symbols.split(",")
        for sym in syms:
            f, m = D.SOURCES[a.source](sym, a.interval, a.start, a.end or pd.Timestamp.now("UTC").strftime("%Y-%m-%dT%H:%M:%S"))
            if not len(f):
                raise Problem(f"{a.source} has nothing for {sym} in that time")
            f = f.assign(symbol=sym)
            if a.source != "fx" and not a.keep_open_bar:  # the bar still being made would change later
                f = f[f["time"] + pd.Timedelta(seconds=D.STEP[a.interval]) <= pd.Timestamp.now("UTC")]
            if a.funding:
                g = D.funding(sym, a.start, a.end or pd.Timestamp.now("UTC")); step = f"{D.STEP[a.interval]}s"
                f = f.merge(g.assign(time=g["time"].dt.floor(step)).groupby("time", as_index=False)["funding"].sum(), on="time", how="left"); f["funding"] = f["funding"].fillna(0)
            extra.setdefault("splits", []).extend(m.pop("splits", [])); extra |= m; frames.append(f)
        name = a.name or f"{a.source}-{'-'.join(syms[:3])}{f'-and-{len(syms) - 3}' if len(syms) > 3 else ''}-{a.interval}"
        meta = D.save(name, pd.concat(frames), {"source": a.source, "interval": a.interval, **extra})
    elif a.do == "import":
        f, notes = D.load_file(a.file, a.symbol, a.tz); meta = D.save(a.name or Path(a.file).stem, f, {"source": "import", "interval": a.interval or D.guess_interval(f), "original": Path(a.file).name, **notes, **({"split_adjusted": True} if a.split_adjusted else {})})
    elif a.do == "check":
        _, meta = D.get(a.name)
        meta.setdefault("rows", len(_)); meta.setdefault("from", str(_["time"].min())); meta.setdefault("to", str(_["time"].max()))
    else:
        rows = [read_json(p) for p in sorted(folder("data").glob("*.json"))]
        return say({"title": f"{len(rows)} datasets", "lines": table([[r["name"], len(r["symbols"]), r["interval"], r["from"][:10], r["to"][:10], ", ".join(sorted({p["kind"] for p in r["problems"]})) or "clean"] for r in rows if r], ["name", "symbols", "bars", "from", "to", "problems"]) if rows else ["none yet"], "verdict": "ready" if rows else "nothing saved yet",
                    "next": "backtest <strategy.py> --data <name>" if rows else "data get --source binance --symbols BTCUSDT --start 2019-01-01", "datasets": [r["name"] for r in rows if r]}, a.json)
    r = D.describe(meta); r["next"] = "Fix or drop what is marked bad." if r["level"] == "bad" else f"backtest <strategy.py> --data {meta['name'] if a.do != 'check' else a.name}"
    return say(r, a.json, 1 if r["level"] == "bad" else 0)


def cmd_asof(a):
    return say(F.ask(a.what, a.date, a.unit), a.json)


# ---- options
def cmd_option(a):
    if a.do == "surface":
        p = Path(a.quotes)
        if not p.exists():
            raise Problem(f"there is no file {p.name}")
        got, n = O.surface(pd.read_csv(p), a.spot, a.rate, a.div, a.american)
        kinds = {k: sum(g["kind"] == k for g in got) for k in dict.fromkeys(g["kind"] for g in got)}
        return say({"title": f"{n} quotes checked at what can be dealt (buy at ask, sell at bid)", "lines": [f"[{g['kind']}] T={g['T']:.3g}: {g['profit']:.4g} a share. {g['trade']}" for g in got[:20]] or ["no butterfly, vertical, calendar or parity arbitrage"], "verdict": f"{len(got)} breaks: {', '.join(f'{v} {k}' for k, v in kinds.items())}" if got else "free of static arbitrage at these quotes",
                    "next": "Most are stale or unlike quotes: check that all were taken at the same second, then fees and size. Don't fit a model through them." if got else "The surface can be used.", "breaks": got}, a.json, 1 if got else 0)
    q = a.rate if a.future else a.div; S, K, T, r, k = a.spot, a.strike, a.years, a.rate, a.kind; lines, res = [], {}
    if a.price is not None:
        if a.american:
            from scipy.optimize import brentq
            try:
                vol = brentq(lambda v: O.american(S, K, T, r, v, q, k, 200)["price"] - a.price, 0.01, 5, xtol=1e-6)
            except ValueError:
                raise Problem("no volatility between 1% and 500% gives that price: it is stale or below what exercising pays") from None
        else:
            vol = O.implied(a.price, S, K, T, r, q, k)
        lines.append(f"implied volatility: {pct(vol, 2)}"); res["implied"] = vol
    elif a.vol is None:
        raise Problem("give --vol for a price, or --price for the implied volatility")
    else:
        vol = a.vol
    g = O.greeks(S, K, T, r, vol, a.div, k, a.future); mc = O.monte_carlo(S, K, T, r, vol, q, k, american=a.american); res |= g; price = g["price"]
    if a.american:
        am = O.american(S, K, T, r, vol, q, k); price = am["price"]; res |= {"american": am}; lines.append(f"American, by a tree of 1000 steps: {price:.6g} (early exercise is worth {am['early_exercise']:.4g})")
    lines += [f"{'Black-76' if a.future else 'Black-Scholes-Merton'}, European: {g['price']:.6g}", f"Monte Carlo{' (American, a lower bound)' if a.american else ''}: {mc['price']:.6g} +- {mc['error']:.2g}", *(f"{n}: {g[n]:.6g}" for n in ("delta", "gamma")), f"vega: {g['vega']:.6g} for 1 point of volatility", f"theta: {g['theta']:.6g} a day", f"rho: {g['rho']:.6g} for 1 point of rate", f"chance to end in the money, in a world without risk premium: {pct(g['chance_in_the_money'])}"]
    off = abs(mc["price"] - price); ok = off <= 4 * mc["error"] + (0.01 * price if a.american else 1e-9); res |= {"price": price, "monte_carlo": mc}
    return say({"title": f"{'American' if a.american else 'European'} {k}, price {S:g}, strike {K:g}, {T:g} years, volatility {pct(vol)}", "lines": lines, "verdict": f"worth {price:.6g}" + (", and a second method agrees" if ok else ". WARNING: the second method disagrees"), "next": "The volatility is the opinion here. Compare it with what the asset has really done and with the quotes' own.", "result": res}, a.json, 0 if ok else 1)


# ---- arbitrage
def cmd_arb(a):
    if a.do in ("outcomes", "polymarket"):
        book = A.polymarket_event(a.what) if a.do == "polymarket" else read_json(a.what)
        if not book:
            raise Problem("that isn't a JSON file with outcomes and offers. Example: arb example")
        z = A.outcomes(book, a.budget); lines = [f"{x['venue']}: buy {x['contracts']:g} of {x['buy']} at {x['price']:.4g}, {x['cost']:.2f} with fees" for x in z["legs"][:30]] if z["found"] else []
        if z["sum_of_best"]:
            lines.append(f"one of each outcome costs {z['sum_of_best']:.4f} after fees; under 1 is an arbitrage")
        if not book.get("exhaustive"):
            lines.append("These outcomes aren't said to be all there can be, so 'none of these' is counted as a case too")
        if z["found"]:
            lines += ["after each outcome: " + ", ".join(f"{k} {v:+.2f}" for k, v in list(z["by_outcome"].items())[:12])] + (["stopped by the size on offer of: " + ", ".join(z["limited_by"][:6])] if z["limited_by"] else [])
        if z["unlimited"]:
            lines.append("some offers have no size, so the stakes are only as good as that assumption")
        return say({"title": str(book.get("title", "Outcome set"))[:100], "lines": lines, "verdict": f"arbitrage: worst case {z['worst']:+.2f} on {z['spent']:.2f} ({pct(z['return'], 2)})" if z["found"] else "no arbitrage after fees at these quotes",
                    "next": "Before anything: do all venues settle by the same rule and source? When does the money come back? Legs fill one after another: work out the loss if the last one is gone." if z["found"] else "Nothing to do. Quotes move; look again when there is news.", "result": z, "note": ALWAYS}, a.json, 0 if z["found"] else 1)
    if a.do == "example":
        print(json.dumps({"outcomes": ["A", "B", "draw"], "exhaustive": True, "offers": [{"venue": "x", "pays": "A", "odds": 2.9, "size": 500, "fee_model": "winnings", "fee": 0.02}, {"venue": "y", "pays": "B", "price": 0.33, "size": 300, "fee_model": "curve", "fee": 0.05}, {"venue": "z", "not": "A", "price": 0.62, "size": 900}, {"venue": "z", "pays": "draw", "price": 0.29, "size": 400}]}, indent=1)); return 0
    qs = A.binance_quotes(a.assets.split(","), a.fee) if a.live else read_json(a.what or "")
    if not qs:
        raise Problem("give a JSON file with quotes, or --live --assets USDT,BTC,ETH")
    z = A.conversions(qs, a.home, a.budget); b = z["best_loop"]
    lines = [f"{x['do']}: {x['amount']:.8g} {x['of']}" for x in z["legs"]] if z["found"] else []
    if b["steps"]:
        lines.append(f"best loop: {' -> '.join(b['steps'])}. 1 {a.home} becomes {b['rate']:.6f} after fees")
        if z["found"]:
            lines.append(f"it is gone when prices move {pct(b['per_leg_move'], 3)} against you on each leg")
    return say({"title": f"{len(qs)} pairs, starting and ending in {a.home}", "lines": lines, "verdict": f"arbitrage: {z['profit']:.6g} {a.home} on {z['used']:.6g} ({pct(z['return'], 3)}). Worst case if every leg fills at these quotes; a leg that doesn't leaves you holding that currency" if z["found"] else f"no arbitrage: the best loop loses {pct(1 - b['rate'], 3)}" if b["steps"] else "no loop back",
                "next": "A quote is gone in milliseconds, and others are faster. Record how long such gaps live before believing in them." if z["found"] else "Nothing to do at these fees.", "result": z, "note": ALWAYS}, a.json, 0 if z["found"] else 1)


# ---- sizing and risk
def returns_of(a):
    """Returns of the assets in a dataset, or the net returns of a judged strategy: verdict:<name>."""
    if a.data.startswith("run:"):
        want = a.data[4:]; r = [x for x in L.runs() if slug(x["strategy"]) == slug(want) and len(x["trials"]) == 1]
        if not r:
            raise Problem(f"the ledger has no single run of {want}; backtest or judge it first")
        with np.load(folder("ledger") / f"{r[-1]['id']}.npz") as z:
            ix, x = pd.to_datetime(z["index"], utc=True, unit=z_unit(z["index"])), z["r"][:, 0].astype(float)
        go = int((np.abs(x) > 0).argmax()); return pd.DataFrame({want: x[go:]}, index=ix[go:]), {"name": want, "problems": []}
    f, meta = D.get(a.data); d = D.panel(f, meta); r = d.close.pct_change(fill_method=None)
    if getattr(a, "symbols", None):
        lack = set(a.symbols.split(",")) - set(r)
        if lack:
            raise Problem(f"{meta['name']} has no {', '.join(lack)}")
        r = r[a.symbols.split(",")]
    r = r.dropna()
    if len(r) < 30:
        raise Problem("fewer than 30 bars where all have a price")
    return r, meta


def z_unit(ix):
    x = abs(int(ix[-1])); return "ns" if x > 1e17 else "us" if x > 1e14 else "ms" if x > 1e11 else "s"


def weights_of(a, names):
    if not a.weights:
        return np.full(len(names), 1 / len(names))
    w = {k: float(v) for k, v in (p.split("=") for p in a.weights.split(","))}
    if set(w) - set(names):
        raise Problem(f"no prices for {', '.join(set(w) - set(names))}")
    return np.array([w.get(n, 0.0) for n in names])


def cmd_size(a):
    if a.do == "bet":
        z = R.kelly_bet(a.chance, a.odds, a.error); v = "don't bet: at these odds it loses on average" if z["edge"] <= 0 else "too uncertain to bet: one error lower and the edge is gone" if z["careful"] <= 0 else f"at most {pct(z['careful'])} of the capital"
        return say({"title": f"Chance {pct(a.chance)} +- {pct(a.error)}, odds {a.odds:g}", "lines": [f"edge {pct(z['edge'])}, full Kelly {pct(z['full'])}, half {pct(z['half'])}"], "verdict": v, "next": "The chance is the whole question. Where does it come from, and how good were your last 50?", "result": z}, a.json)
    r, meta = returns_of(a); bpy = E.bars_per_year(r.index); names = list(r)
    if a.do in ("kelly", "vol"):
        w = weights_of(a, names); x = r.to_numpy(float) @ w; vol = x.std(ddof=1) * math.sqrt(bpy)
        if a.do == "vol":
            fast = r.iloc[-max(20, int(bpy / 12)):].to_numpy(float) @ w; now = fast.std(ddof=1) * math.sqrt(bpy); use = min(a.most, a.target / max(now, vol * 0.5))
            return say({"title": f"{meta['name']} for a volatility of {pct(a.target)}", "lines": [f"volatility over all: {pct(vol)}, over the last month: {pct(now)}"], "verdict": f"hold {num(use)} times the capital" + (" (the most allowed)" if use == a.most else ""), "next": "Set it again each week. A calm month doesn't promise a calm one after it: the size never assumes less than half the long-run volatility.", "result": {"size": use, "vol": vol, "vol_now": now}}, a.json)
        z = R.kelly(x, bpy)
        return say({"title": f"Kelly for {meta['name']}", "lines": [f"full Kelly {num(z['full'])} times the capital, half {num(z['half'])}", f"pulled down for how uncertain the average is: {num(z['shrunk'])}", f"largest size that still grows in 90% of the resamples: {num(z['safe'])}", f"volatility at the size below: {pct(z['vol_at_use'])}"], "verdict": f"at most {num(z['use'])} times the capital" if z["use"] > 0 else "nothing: the average isn't surely above zero",
                    "next": "This assumes the past goes on. Take the smaller of this and your volatility target, and look at: risk ruin", "result": z}, a.json)
    X = r.to_numpy(float); cov, k = R.shrink_cov(X)
    if len(names) < 2:
        raise Problem("needs at least two symbols")
    w = R.risk_parity(cov) if a.do == "parity" else R.min_variance(cov, a.most_each); c = R.contributions(w, cov); vol = math.sqrt(w @ cov @ w * bpy); eq = np.full(len(w), 1 / len(w))
    return say({"title": f"{'Risk parity' if a.do == 'parity' else 'Smallest variance'} over {len(names)} symbols, covariances pulled {pct(k, 0)} to the middle", "lines": table([[n, pct(a_), pct(b)] for n, a_, b in zip(names, w, c)], ["symbol", "weight", "share of the risk"]) + [f"volatility {pct(vol)}; with equal weights {pct(math.sqrt(eq @ cov @ eq * bpy))}"],
                "verdict": "weights by risk alone; they say nothing about return", "next": "Judge them as a strategy that sets them again each month, from past bars only, before trusting them.", "weights": dict(zip(names, w)), "shrinkage": k}, a.json)


def cmd_risk(a):
    r, meta = returns_of(a); bpy = E.bars_per_year(r.index); names = list(r); w = weights_of(a, names); x = r.to_numpy(float) @ w; head = f"{meta['name']}, {len(r)} bars" + (f", weights {dict(zip(names, w.round(3).tolist()))}" if len(names) > 1 and len(names) < 9 else "")
    if a.do == "var":
        z = R.value_at_risk(x, a.level); b = z.get("backtest"); ok = not b or b["p"] > 0.05
        lines = [f"{k.replace('_', '-')}: loses more than {pct(v['var'], 2)} in {pct(1 - a.level, 0)} of the bars" + (f", then {pct(v['es'], 2)} on average" if "es" in v else "") for k, v in z.items() if k != "backtest"] + ([f"check: {b['breaches']} breaches, {b['expected']:.0f} expected (p = {b['p']:.2f})"] if b else ["too short to check it on the past"])
        return say({"title": head, "lines": lines, "verdict": f"expected shortfall {pct(z['historical']['es'], 2)} a bar" + ("" if ok else ". The number was wrong too often in the past: don't rely on it"), "next": "Use the shortfall, not the VaR, for limits. Then: risk stress, risk shock", "result": z}, a.json, 0 if ok else 1)
    if a.do == "ruin":
        z = R.ruin(x, bpy, a.loss, a.horizon, a.size)
        return say({"title": f"{head}, at {a.size:g} times", "lines": [f"down {pct(a.loss, 0)} from the start within {num(z['years'], 1)} years: {pct(z['from_start'])}", f"down {pct(a.loss, 0)} from a peak: {pct(z['from_peak'])}", f"ever, by the formula for a steady drift: {pct(z['ever'])}", f"worst drawdown: typically {pct(z['typical_worst'])}, one time in twenty {pct(z['bad_worst'])}"], "verdict": "too big" if z["from_peak"] > a.accept else "within what you accept", "next": f"Halve the size and look again." if z["from_peak"] > a.accept else "This resamples the past. A thing that never happened in it isn't in here: risk stress", "result": z}, a.json, 1 if z["from_peak"] > a.accept else 0)
    if a.do == "stress":
        rows, res = [], {}
        for n, (f, t) in R.CRISES.items():
            p = r.loc[f:t + " 23:59:59"].to_numpy(float)
            if len(p) >= 2:
                held = (np.cumprod(1 + p, 0) - 1) @ w; v = float(held[-1]); low = float(min(0, held.min())); res[n] = {"end": v, "low": low}; rows.append([n, f, t, pct(v), pct(low)])
        worst = pd.Series(x, index=r.index).rolling(max(2, int(bpy / 52))).sum(); rows.append(["worst week in this data", str(worst.idxmin())[:10], "", pct(float(worst.min())), ""]); res["worst_week"] = float(worst.min())
        lo = min([z["low"] for k, z in res.items() if isinstance(z, dict)] + [res["worst_week"]])
        missing = [n for n in R.CRISES if n not in res]
        return say({"title": f"{head}: today's positions through old crises, held without a change", "lines": table(rows, ["what", "from", "to", "end", "lowest"]) + ([f"not in this data: {', '.join(missing)}"] if missing else []), "verdict": f"the worst was {pct(lo)}" + (f", over your limit of {pct(a.limit)}" if lo < -a.limit else f", within your limit of {pct(a.limit)}"), "next": "Next time won't look like these. risk shock finds the likeliest move that breaks your limit.", "result": res}, a.json, 1 if lo < -a.limit else 0)
    cov, _ = R.shrink_cov(r.to_numpy(float)); z = R.smallest_shock(w, cov, a.limit)
    if not z:
        raise Problem("these positions carry no risk")
    p = float((x <= -a.limit).mean()); alone = [[n, pct(m, 1), pct(-a.limit / q, 0) if abs(q) > 1e-9 else "never"] for n, m, q in zip(names, z["moves"], w)]
    return say({"title": f"{head}: the smallest shock that loses {pct(a.limit)}", "lines": table(alone, ["symbol", "move in the likeliest case", "or this one alone"]) + [f"that is {num(z['sigmas'], 1)} standard deviations of one bar; it happened in {pct(p, 2)} of the past bars"], "verdict": "close: less than 3 deviations in one bar" if z["sigmas"] < 3 else "a move that is rare, but fat tails make it less rare than it sounds" if z["sigmas"] < 8 else "far away for one bar", "next": "If you can imagine that move, make the position smaller now, not then.", "result": z}, a.json, 1 if z["sigmas"] < 3 else 0)


# ---- records
def cmd_target(a):
    s, d, meta, costs, window = setup(a); w = s.call(d.upto(len(d)), s.params)[-1]; end = d.index[-1] + pd.Timedelta(seconds=D.STEP[meta["interval"]]); late = (pd.Timestamp.now("UTC") - end).total_seconds() / D.STEP[meta["interval"]]; name = slug(a.name or s.name)
    row = {"strategy": name, "at": now_iso(), "bar_end": end.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": meta.get("source"), "interval": meta["interval"], "weights": dict(zip(d.symbols, w.tolist()))}
    write_json(folder("targets") / f"{name}.json", row); old = late > (4 if meta["interval"] == "1d" and meta.get("source") == "yahoo" else 1)
    return say({"title": f"{name}: wanted weights after the bar that ended {row['bar_end']}", "lines": [f"{k}: {v:+.3f}" for k, v in row["weights"].items() if abs(v) > 1e-9] or ["flat"], "verdict": f"old: {late:.1f} bars have passed since. Get the data again" if old else "fresh", "next": "data get ... again, then target" if old else f"node paper.mjs rebalance {name}", "target": row}, a.json, 1 if old else 0)


def cmd_kill(a):
    p = Path(a.what); s = Y.Strategy(p) if p.suffix == ".py" and p.exists() else None; v = read_json(folder("verdicts") / f"{slug(a.name or (s.name if s else a.what))}.json") or {}
    g = L.bury(a.name or (s.name if s else a.what), a.idea or (s.idea if s else "") or v.get("idea", ""), a.why, v.get("cause", ""), s.code if s else v.get("code", ""), v.get("symbols", []), {"sharpe": (v.get("measures") or {}).get("sharpe"), "kind": v.get("kind")})
    if v:
        write_json(folder("verdicts") / f"{v['id']}.json", {**v, "killed": g["at"]})
    marked = 0
    if a.evidence and s:
        for f in evidence_dir(a.evidence)[1].glob("*.json"):
            e = read_json(f)
            if e and any(i.get("sha256") == file_sha(s.path) for i in e.get("inputs", [])):
                write_bytes(f, seal({**e, "rejected": True, "why": a.why[:300]}).encode("utf-8")); marked += 1
    return say({"title": f"{g['name']} is in the graveyard", "lines": [g["why"]] + ([f"evidence marked as rejected: {marked}"] if a.evidence else []), "verdict": "killed", "next": "The next idea like it will be shown this.", "grave": g}, a.json)


def cmd_graveyard(a):
    if a.words:
        got = L.search(" ".join(a.words)); return say({"title": f"Dead ideas like '{' '.join(a.words)}'", "lines": [f"{g['at'][:10]} {g['name']} ({pct(g['match'], 0)} alike): {g['why']}" for g in got], "verdict": f"{len(got)} tried before" if got else "nothing like it was tried here", "next": "Say what is different this time before you try it." if got else "Write the idea down in one sentence, with who loses the money, then backtest.", "graves": got}, a.json)
    g = L.graves(); return say({"title": f"{len(g)} dead ideas", "lines": [f"{x['at'][:10]} {x['name']}: {x['why']}" for x in g[-40:]], "verdict": "a good place to look first" if g else "empty", "graves": g[-100:]}, a.json)


def cmd_journal(a):
    if a.text:
        n = L.note(" ".join(a.text), a.about or ""); return say({"title": "Noted", "lines": [n["text"]], "verdict": "kept"}, a.json)
    n = [x for x in L.notes() if not a.about or slug(x["about"]) == slug(a.about)]; return say({"title": f"{len(n)} notes", "lines": [f"{x['at'][:16]} {x['about']}: {x['text']}" for x in n[-30:]], "verdict": "the journal"}, a.json)


def cmd_ledger(a):
    r = L.runs(); keys = {t["key"] for x in r for t in x["trials"]}; by = {}
    for x in r:
        by.setdefault(x["strategy"], set()).update(t["key"] for t in x["trials"])
    top = {x["strategy"]: max([t["sharpe"] for y in r if y["strategy"] == x["strategy"] for t in y["trials"] if t.get("sharpe") is not None], default=None) for x in r}
    return say({"title": f"{len(keys)} different tries in {len(r)} runs", "lines": table([[k, len(v), num(top[k])] for k, v in sorted(by.items(), key=lambda z: -len(z[1]))[:30]], ["strategy", "tries", "best Sharpe"]) if by else [], "verdict": "every try counts against the next result on the same data", "trials": len(keys)}, a.json)


def cmd_limits(a):
    f = home() / "limits.json"; now = read_json(f, {}) or {}; new = {k: getattr(a, k) for k in ("max_drawdown", "max_gross", "max_net", "max_position", "max_day_loss", "stale_hours") if getattr(a, k) is not None}
    if new:
        for k, v in new.items():
            if v <= 0:
                raise Problem("a limit is above zero")
        now = {**now, **new, "at": now_iso()}; write_json(f, now)
    full = {"max_drawdown": 0.2, "max_gross": 2.0, "max_net": 1.5, "max_position": 1.0, "max_day_loss": 0.05, "stale_hours": 36, **now}
    return say({"title": "Limits for the whole paper book, as shares of its capital", "lines": [f"{k.replace('_', ' ')}: {v}" for k, v in full.items() if k != "at"], "verdict": "changed" if new else "in force (0.2 is 20%)", "limits": full, "next": "The watch warns on the dashboard when one is broken."}, a.json)


def cmd_selftest(a):
    from qd import selftest
    return selftest.main(a)


def cmd_planted(a):
    from qd import planted
    return planted.main(a)


def main():
    p = argparse.ArgumentParser(prog="quant.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); sub = p.add_subparsers(dest="cmd", required=True, metavar="command")

    def add(name, fn, help_, to=sub):
        q = to.add_parser(name, help=help_, description=help_); q.add_argument("--json", action="store_true", help="one line of JSON"); q.set_defaults(fn=fn); return q

    def common(q):
        q.add_argument("strategy", help="the strategy's .py file (see examples/)"); q.add_argument("--data", required=True, help="a saved dataset, or a .csv or .parquet file"); q.add_argument("--param", action="append", help="name=value, again for more"); q.add_argument("--symbols"); q.add_argument("--start"); q.add_argument("--end")
        q.add_argument("--capital", type=float, default=100_000); q.add_argument("--benchmark", default="equal", help="equal (all symbols), a symbol, or none"); q.add_argument("--also-tried", type=int, default=0, help="tries made elsewhere that the ledger can't know"); q.add_argument("--budget", type=float, default=15, help="seconds to spend on hiding the future bar by bar"); q.add_argument("--name")
        for k, h in (("fee", "bp a trade"), ("half-spread", "bp"), ("slippage", "bp"), ("impact", "Y of the square-root law"), ("borrow", "%% a year on shorts"), ("financing", "%% a year on more than the capital"), ("delist", "return of a held position whose prices end")):
            q.add_argument(f"--{k}", type=float, help=h)
        return q
    q = add("data", cmd_data, "get, import, check or list prices"); w = q.add_subparsers(dest="do", required=True)
    g = add("get", cmd_data, "from a free public source", w); g.add_argument("--source", choices=list(D.SOURCES), default="binance"); g.add_argument("--symbols", required=True, help="BTCUSDT,ETHUSDT / BTC-USD / AAPL,SPY / EURUSD"); g.add_argument("--interval", default="1d"); g.add_argument("--start", default="2019-01-01"); g.add_argument("--end"); g.add_argument("--name"); g.add_argument("--funding", action="store_true", help="add Binance perpetual funding"); g.add_argument("--keep-open-bar", action="store_true")
    g = add("import", cmd_data, "your own CSV or Parquet", w); g.add_argument("file"); g.add_argument("--name"); g.add_argument("--symbol"); g.add_argument("--tz", help="the time zone of its times, such as America/New_York"); g.add_argument("--interval", choices=list(D.STEP)); g.add_argument("--split-adjusted", action="store_true")
    add("check", cmd_data, "find what is wrong with it", w).add_argument("name"); add("list", cmd_data, "what is saved", w)
    q = add("asof", cmd_asof, "what was known on a date: edgar:AAPL:Assets, fred:GDP, data:<name>[:SYMBOL]"); q.add_argument("what"); q.add_argument("date"); q.add_argument("--unit")
    q = common(add("backtest", cmd_backtest, "one honest run")); q.add_argument("--delay", type=int, default=0, help="extra bars of delay"); q.add_argument("--capacity", action="store_true")
    q = common(add("sweep", cmd_sweep, "all settings of its GRID, all written down")); q.add_argument("--most", type=int, default=200); q.add_argument("--seed", type=int, default=0)
    q = common(add("walkforward", cmd_walk, "choose settings on the past, trade the next stretch")); q.add_argument("--most", type=int, default=100); q.add_argument("--seed", type=int, default=0); q.add_argument("--folds", type=int, default=6); q.add_argument("--embargo", type=int, default=5); q.add_argument("--horizon", type=int, default=1, help="bars a trade lasts")
    q = common(add("judge", cmd_judge, "real edge, unproven, luck or broken")); q.add_argument("--evidence", metavar="PROJECT", help="write the verdict into this project for MnM's check"); q.add_argument("--survivors-ok", metavar="WHY")
    q = common(add("autopsy", cmd_autopsy, "where the profit came from")); q.add_argument("--factors", nargs="*", help="french, or datasets"); q.add_argument("--factor-returns", action="store_true", help="the factor files hold returns, not prices")
    q = add("option", cmd_option, "price, Greeks, implied volatility, surface checks"); w = q.add_subparsers(dest="do", required=True)
    g = add("price", cmd_option, "one option; with --price its implied volatility", w); [g.add_argument(f"--{k}", type=float, required=True) for k in ("spot", "strike", "years")]; g.add_argument("--rate", type=float, default=0.0); g.add_argument("--div", type=float, default=0.0); g.add_argument("--vol", type=float); g.add_argument("--price", type=float); g.add_argument("--kind", choices=["call", "put"], default="call"); g.add_argument("--american", action="store_true"); g.add_argument("--future", action="store_true", help="spot is a futures price: Black-76")
    g = add("surface", cmd_option, "arbitrage in a CSV of kind,strike,T,bid,ask", w); g.add_argument("quotes"); g.add_argument("--spot", type=float, required=True); g.add_argument("--rate", type=float, default=0.0); g.add_argument("--div", type=float, default=0.0); g.add_argument("--american", action="store_true")
    q = add("arb", cmd_arb, "stakes for outcome sets and currency loops"); w = q.add_subparsers(dest="do", required=True)
    for n, h in (("outcomes", "a JSON file with outcomes and offers"), ("polymarket", "a live event by its slug, read only")):
        g = add(n, cmd_arb, h, w); g.add_argument("what"); g.add_argument("--budget", type=float, default=10_000)
    g = add("triangular", cmd_arb, "loops through currencies", w); g.add_argument("what", nargs="?"); g.add_argument("--live", action="store_true", help="Binance's top of the book"); g.add_argument("--assets", default="USDT,BTC,ETH,BNB,SOL"); g.add_argument("--home", default="USDT"); g.add_argument("--fee", type=float, default=0.001); g.add_argument("--budget", type=float, default=10_000); add("example", cmd_arb, "an example file", w)
    q = add("size", cmd_size, "how much"); w = q.add_subparsers(dest="do", required=True)
    for n, h in (("kelly", "Kelly for a strategy (run:<name>) or a dataset"), ("vol", "for a target volatility"), ("parity", "equal shares of the risk"), ("minvar", "smallest variance")):
        g = add(n, cmd_size, h, w); g.add_argument("data"); g.add_argument("--symbols"); g.add_argument("--weights", help="AAPL=0.5,SPY=0.5"); g.add_argument("--target", type=float, default=0.1); g.add_argument("--most", type=float, default=2.0); g.add_argument("--most-each", type=float, default=1.0)
    g = add("bet", cmd_size, "one bet", w); g.add_argument("--chance", type=float, required=True); g.add_argument("--odds", type=float, required=True, help="decimal"); g.add_argument("--error", type=float, default=0.03)
    q = add("risk", cmd_risk, "what can go wrong"); w = q.add_subparsers(dest="do", required=True)
    for n, h in (("var", "value at risk and expected shortfall"), ("ruin", "the chance of a big loss"), ("stress", "old crises"), ("shock", "the smallest shock that breaks a limit")):
        g = add(n, cmd_risk, h, w); g.add_argument("data", help="a dataset, or run:<strategy>"); g.add_argument("--symbols"); g.add_argument("--weights"); g.add_argument("--level", type=float, default=0.95); g.add_argument("--loss", type=float, default=0.3); g.add_argument("--horizon", type=float, default=3); g.add_argument("--size", type=float, default=1); g.add_argument("--accept", type=float, default=0.05); g.add_argument("--limit", type=float, default=0.1)
    common(add("target", cmd_target, "today's wanted weights, for the paper book"))
    q = add("kill", cmd_kill, "bury an idea and say why"); q.add_argument("what", help="its file or name"); q.add_argument("--why", required=True); q.add_argument("--idea"); q.add_argument("--name"); q.add_argument("--evidence", metavar="PROJECT")
    add("graveyard", cmd_graveyard, "dead ideas; with words, those like yours").add_argument("words", nargs="*")
    q = add("journal", cmd_journal, "keep or read notes"); q.add_argument("text", nargs="*"); q.add_argument("--about")
    add("ledger", cmd_ledger, "how many tries there were")
    q = add("limits", cmd_limits, "limits of the paper book"); [q.add_argument(f"--{k}", type=float) for k in ("max-drawdown", "max-gross", "max-net", "max-position", "max-day-loss", "stale-hours")]
    add("selftest", cmd_selftest, "checks the maths against known answers")
    q = add("planted", cmd_planted, "how often the judge catches planted cases"); q.add_argument("--rounds", type=int, default=20); q.add_argument("--seed", type=int, default=0)
    a = p.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        return a.fn(a)
    except Problem as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False) if a.json else f"Can't: {e}", file=sys.stdout if a.json else sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
