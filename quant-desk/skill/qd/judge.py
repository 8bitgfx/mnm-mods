"""The judge: is it a real edge, unproven, luck, or broken? `decide` is pure, so it is tested on planted cases."""
import math

import numpy as np
from scipy import stats as st

from . import stats as Q
from .engine import backtest, benchmark, metrics

NAMES = {"real": "real edge", "unproven": "unproven", "luck": "luck", "broken": "broken"}


def neighbours(params, labels=()):
    """Each number moved a little up and down, one at a time. Whole numbers move by at least 1."""
    out = []
    for k, v in params.items():
        if k in labels or isinstance(v, bool) or not isinstance(v, (int, float)) or v == 0:
            continue
        for f in (0.8, 0.9, 1.1, 1.2):
            x = v * f
            if isinstance(v, int):
                x = int(round(x)) if abs(v) >= 10 else v + {0.8: -2, 0.9: -1, 1.1: 1, 1.2: 2}[f]
                if x == v or (v > 0 and x < 1):
                    continue
            p = {**params, k: x}
            if p not in out:
                out.append(p)
    return out[:40]


def regimes(net, bench, bpy):
    """Equal quarters of time, and calm or wild, rising or falling markets. The regime is known before the bar."""
    T, a = len(net), math.sqrt(bpy)
    quarters = [Q.sharpe(x) * a for x in np.array_split(net, 4)]
    c = np.concatenate([[0], np.cumsum(bench)]); c2 = np.concatenate([[0], np.cumsum(bench ** 2)])
    w = max(20, min(int(bpy / 4), T // 5)); at = np.arange(w, T)
    trail, wild = c[at] - c[at - w], c2[at] - c2[at - w]
    med = np.median(wild); r = net[w:]
    part = lambda m: {"sharpe": Q.sharpe(r[m]) * a if m.sum() > 20 else None, "share": float(m.mean()), "profit": float(r[m].sum())}
    return {"quarters": quarters, "regimes": {"rising market": part(trail > 0), "falling market": part(trail <= 0), "calm market": part(wild <= med), "wild market": part(wild > med)}}


def measure(net, bpy, N, var_year, bench=None, S=None, R=None, M=None, quick=False):
    """Everything that comes from the returns. var_year: variance of the yearly Sharpes of the N tries."""
    net = np.asarray(net, float); T = len(net); sr = Q.sharpe(net); sk, ku = Q.moments(net); ratio = Q.variance_ratio(net)
    spread = var_year / bpy if var_year is not None and np.isfinite(var_year) else None
    var = Q.try_variance(spread, T, N, ratio)
    hurdle = Q.expected_max(N, var)
    out = {"bars": T, "bpy": bpy, "sharpe": sr * math.sqrt(bpy), "trials": int(N), "psr": Q.psr(sr, 0, T, sk, ku, ratio), "dsr": Q.psr(sr, hurdle, T, sk, ku, ratio), "hurdle": hurdle * math.sqrt(bpy), "dsr_published": Q.psr(sr, Q.expected_max(N, spread), T, sk, ku, ratio) if spread and N >= 10 else None,
           "min_years": Q.min_track(sr, hurdle, sk, ku, ratio) / bpy, "years": T / bpy, "autocorrelation": ratio}
    b, block = Q.boot_sharpe(net, 500 if quick else 2000)
    out["interval"] = [float(x) * math.sqrt(bpy) for x in np.percentile(b, [5, 95])]; out["block"] = block
    out["overfit"] = Q.pbo(M) if M is not None and M.shape[1] >= 5 else None
    if bench is not None and np.std(bench) > 1e-12:
        co, t, r2, _ = Q.ols(net, np.asarray(bench, float)[:, None])
        out["alpha"] = {"year": float(co[0] * bpy), "t": float(t[0]), "beta": float(co[1]), "r2": r2, "benchmark_sharpe": Q.sharpe(bench) * math.sqrt(bpy)}
        out |= regimes(net, np.asarray(bench, float), bpy)
    if S is not None:
        out["timing"] = Q.shift_test(S, R, 200 if quick else 400)
    k = 5; order = np.sort(net)
    out["best_days"] = {"n": k, "profit": float(net.sum()), "without": float(net.sum() - order[-k:].sum())}
    return out


def decide(m, gross_sharpe=None, leak=None, data=(), smells=(), neigh=None, delay=None, cost2=None, bets=None, survivor_ok=False, long_bias=True):
    """The verdict with its reasons. Order matters: first what makes the number meaningless, then luck, then what is missing."""
    bad, luck, miss, good = [], [], [], []
    leak = leak or {}
    if leak.get("leak"):
        bad.append(("look-ahead", f"It looks into the future: with later bars removed, {leak['mismatch']} of {leak['bars']} checked signals change (first at {leak.get('first')})."))
    if leak.get("repeatable") is False:
        bad.append(("not repeatable", "Two runs on the same data give different signals, so nothing can be checked. Give its random numbers a fixed seed."))
    for p in data:
        if p["level"] == "bad":
            bad.append(("bad data", f"The data is not fit for it. {p['text']}."))
    if gross_sharpe is not None and m["sharpe"] <= 0 and not bad:
        bad.append(("costs", f"Costs eat it: Sharpe {gross_sharpe:.2f} before costs, {m['sharpe']:.2f} after.") if gross_sharpe > 0.2 else ("loses", f"It loses money even before costs matter (Sharpe {m['sharpe']:.2f})."))
    N = m["trials"]
    if m["psr"] >= 0.95 and m["dsr"] < 0.80 and N > 1:
        luck.append(("tries", f"The best of {N} worthless tries is expected to show Sharpe {m['hurdle']:.2f}; this shows {m['sharpe']:.2f}. The confidence that it is truly above that is {m['dsr']:.0%}, wanted 95%."))
    o = m.get("overfit")
    # On a plateau all settings are equally good, their ranks are chance and PBO is near a half. That is no overfitting as long as the
    # chosen one still earns outside, so the chance to lose there counts too.
    if o and o["pbo"] >= 0.5 and o["loss"] >= 0.25:
        luck.append(("overfit", f"The best settings in one half of the time land in the worse half of the settings in the other half in {o['pbo']:.0%} of {o['splits']} splits, and lose money there in {o['loss']:.0%}."))
    d = m["best_days"]
    if m["bars"] > 250 and d["profit"] > 0 >= d["without"]:
        luck.append(("lucky days", f"Without its {d['n']} best bars of {m['bars']} there is no profit."))
    if m["psr"] < 0.95:
        miss.append(("weak", f"Even as a single try it isn't clear: the chance that its true Sharpe is above zero is {m['psr']:.0%}, wanted 95%."))
    elif m["dsr"] < 0.95 and not luck:
        miss.append(("tries", f"After counting {N} tries the confidence is {m['dsr']:.0%}, wanted 95%."))
    elif m["dsr"] >= 0.95:
        good.append(f"Confidence that it is better than {'nothing' if N == 1 else f'the best of {N} worthless tries'}: {m['dsr']:.1%}.")
    if m["interval"][0] <= 0:
        miss.append(("interval", f"The 90% range of its Sharpe is {m['interval'][0]:.2f} to {m['interval'][1]:.2f}, which includes zero."))
    else:
        good.append(f"Sharpe {m['sharpe']:.2f}, 90% range {m['interval'][0]:.2f} to {m['interval'][1]:.2f}.")
    if o is None and N >= 10:
        miss.append(("overfit unknown", f"There were {N} tries, but too few of their returns fit together to test for overfitting. Run a sweep on this data."))
    elif o and o["pbo"] >= 0.3 and o["loss"] >= 0.1:
        miss.append(("overfit", f"The chance that its settings are overfitted is {o['pbo']:.0%} and the chosen ones lose outside in {o['loss']:.0%}, wanted under 30% and 10%."))
    elif o:
        good.append(f"Settings chosen on half of the time lose money in the other half in {o['loss']:.0%} of the splits (PBO {o['pbo']:.0%}, {o['configs']} tries).")
    a = m.get("alpha")
    if a:
        if a["t"] < 2:
            miss.append(("benchmark", f"Against just holding the market it isn't proven: extra return {a['year']:.1%} a year, t = {a['t']:.1f}, wanted 2. Beta is {a['beta']:.2f}."))
        else:
            good.append(f"Beyond the market it earned {a['year']:.1%} a year (t = {a['t']:.1f}, beta {a['beta']:.2f}).")
    t = m.get("timing")
    if t:
        if t["p"] > 0.05:
            miss.append(("timing", f"The same positions at random other times do as well in {t['p']:.0%} of the cases. It holds a tilt; it doesn't time."))
        else:
            good.append(f"The same positions at random other times do as well in only {t['p']:.1%} of the cases.")
    qs = m.get("quarters")
    if qs:
        lost = sum(x <= 0 for x in qs)
        (miss.append(("periods", f"It lost money in {lost} of 4 equal periods.")) if lost > 1 else good.append(f"It made money in {4 - lost} of 4 equal periods."))
    if neigh:
        keep = float(np.mean([x >= 0.5 * m["sharpe"] for x in neigh])) if m["sharpe"] > 0 else 0
        (miss.append(("fragile settings", f"Only {keep:.0%} of the settings close to these keep half its Sharpe. It is a peak, not a plateau.")) if keep < 0.6 else good.append(f"{keep:.0%} of the settings close to these keep at least half its Sharpe."))
    if cost2 is not None:
        (miss.append(("thin", f"With twice the costs the Sharpe is {cost2:.2f}.")) if cost2 <= 0 else good.append(f"With twice the costs the Sharpe is still {cost2:.2f}."))
    if bets is not None and bets < 30:
        miss.append(("few bets", f"Only {bets} bets. Under 30 there is hardly anything to judge."))
    if any(s.get("date") for s in smells):
        miss.append(("dates", "Dates are written in the code. It may know history by heart, and no test here can see that."))
    if any(p["kind"] == "survivorship" for p in data) and long_bias and not survivor_ok:
        miss.append(("survivorship", "Only symbols that survived are in the data, and it is long on balance. Add the dead ones, or say why it doesn't matter with --survivors-ok."))
    fragile = delay is not None and m["sharpe"] > 0 and delay < 0.5 * m["sharpe"]
    notes = [f"One bar later the Sharpe is {delay:.2f}: the edge is short-lived, so it depends on fast, cheap fills."] if fragile else []
    kind = "broken" if bad else "luck" if luck else "unproven" if miss else "real"
    why = {"broken": bad, "luck": luck + miss, "unproven": miss, "real": []}[kind]
    return {"kind": kind, "verdict": NAMES[kind], "cause": why[0][0] if why else "", "reasons": [t for _, t in why] or good, "good": good if why else [], "notes": notes, "change": change(kind, why, m)}


def change(kind, why, m):
    """What would change the verdict."""
    say = {
        "look-ahead": "Make each signal from bars up to its own close only, then judge again.", "not repeatable": "Fix the seed, then judge again.", "bad data": "Fix or replace the data, then judge again.",
        "costs": "Trade less often, or show from real fills that your costs are lower.", "loses": "Nothing here. Kill it and write down why.",
        "tries": "Fresh data it has never seen. More tries on the same data only raise the bar.", "overfit": "Fewer settings, and data that no try has touched.", "overfit unknown": "A sweep of its GRID on this dataset.",
        "lucky days": "Many more independent bets, on more symbols or a longer time.", "benchmark": "Show it against the market: a hedged version, or a longer time.", "timing": "Compare with simply holding its average position. If that is as good, hold that.",
        "periods": "A reason, known beforehand, why it should fail in those periods.", "fragile settings": "Settings from the middle of a plateau instead of the peak.", "thin": "Lower turnover.", "few bets": "More symbols or a longer time.",
        "dates": "Take the dates out.", "survivorship": "Data with the symbols that died.",
    }
    if kind == "real":
        return "Trade it on paper. Real fills that fall behind this expectation will show as edge decay on the dashboard."
    first = why[0][0]
    if first in ("weak", "interval"):
        y = m["min_years"]
        return f"At this Sharpe about {y:.0f} years of data would settle it; there are {m['years']:.1f}." if np.isfinite(y) and y < 200 else "A stronger effect. At this Sharpe no realistic amount of data settles it."
    return say.get(first, "")


def full(s, d, sig, params, costs, capital, N, var_year, M, bench_name, data, budget, runner, survivor_ok=False):
    """Judges one strategy. `runner(params)` gives the signals of the same strategy with other settings."""
    x = backtest(d, sig[0], costs, capital); go = first_trade(x["S"]); bpy = x["bpy"]
    bench = None if bench_name == "none" else benchmark(d, bench_name)
    net = x["net"][go:]
    m = measure(net, bpy, N, var_year, None if bench is None else bench[go:], x["S"][go:], x["oo"][go:], None if M is None else M[go:])
    g = Q.sharpe(x["gross"][go:]) * math.sqrt(bpy)
    neigh = []
    for p in neighbours(params, s.labels):
        try:
            y = backtest(d, runner(p), costs, capital); neigh.append(Q.sharpe(y["net"][go:]) * math.sqrt(bpy))
        except Exception:
            neigh.append(-9.0)  # settings a little off that crash are a weakness too
    stress = {}
    for name, c, k in (("costs x2", costs.times(2), 0), ("costs x3", costs.times(3), 0), ("one bar late", costs, 1), ("two bars late", costs, 2)):
        stress[name] = Q.sharpe(backtest(d, sig[0], c, capital, k)["net"][go:]) * math.sqrt(bpy)
    turn = float(x["turnover"][go:].sum())
    m["breakeven_bp"] = float((x["gross"][go:].sum() - x["parts"]["carry"]) / turn * 1e4) if turn > 0 else None
    v = decide(m, g, sig[1], data, s.smells(), neigh, stress["one bar late"], stress["costs x2"], x["bets"], survivor_ok, float(x["S"].sum(1).mean()) > 0.2)
    if s.labels:
        v["notes"].append(f"Not tried close by, as it is said to be a name and no amount: {', '.join(s.labels)}.")
    return v, m, x, {"neighbours": neigh, "stress": stress, "gross_sharpe": g, "start": go, "metrics": metrics(net, bpy, {k: (w[go:] if isinstance(w, np.ndarray) else w) for k, w in x.items()}), "bench": None if bench is None else bench[go:]}


def first_trade(S):
    """Bars before the first position are waiting time, not a result."""
    on = np.abs(S).sum(1) > 1e-9
    return int(on.argmax()) if on.any() else 0


def autopsy(net, gross, cost, X, names, k=5):
    """Where the profit came from. Parts add up: market and factors by regression, then the rest, of which the k best and k worst
    bars together are the lucky (or unlucky) days, and what is left is what the strategy earned on ordinary days."""
    b, t, r2, e = Q.ols(gross, X) if X is not None else (np.array([gross.mean()]), np.array([np.nan]), 0.0, gross - gross.mean())
    parts = [{"name": n, "profit": float(b[i + 1] * X[:, i].sum()), "beta": float(b[i + 1]), "t": float(t[i + 1])} for i, n in enumerate(names)]
    rest = b[0] + e; order = np.argsort(rest); ends = np.concatenate([order[:k], order[-k:]]); lucky = float(rest[ends].sum())
    typical = rest[np.setdiff1d(np.arange(len(rest)), ends)]
    ta = float(typical.mean() / (typical.std(ddof=1) / math.sqrt(len(typical)) * math.sqrt(Q.variance_ratio(typical)))) if typical.std() > 0 else 0.0
    return {"parts": parts, "lucky": lucky, "rest": float(typical.sum()), "rest_t": ta, "costs": -float(cost.sum()), "gross": float(gross.sum()), "net": float(gross.sum() - cost.sum()), "alpha_t": float(t[0]), "r2": r2, "k": k,
            "best": np.argsort(net)[::-1][:k].tolist(), "without_best": float(net.sum() - np.sort(net)[-k:].sum())}


# ---- choosing settings honestly
def _best(M, rows):
    x = M[rows]; s = x.std(0)
    return int(np.argmax(np.where(s > 1e-14, x.mean(0) / np.where(s > 0, s, 1), -9)))


def walk_forward(M, folds=6, embargo=5, train=None):
    """Settings picked on the past only, traded on the next stretch. Embargo: bars left out in between."""
    T = len(M); size = T // (folds + 2); out, picks = [], []
    for f in range(folds):
        a = 2 * size + f * size; b = T if f == folds - 1 else a + size
        lo = 0 if train is None else max(0, a - embargo - train)
        j = _best(M, np.arange(lo, a - embargo)); picks.append(j)
        out.append((np.arange(a, b), M[a:b, j], Q.sharpe(M[lo:a - embargo, j])))
    return np.concatenate([o[0] for o in out]), np.concatenate([o[1] for o in out]), picks, float(np.mean([o[2] for o in out]))


def purged_cv(M, groups=6, test=2, horizon=1, embargo=5):
    """Combinatorial purged cross-validation. Around each test stretch the training bars whose trades reach into it (horizon) and
    the ones just after it (embargo) are left out."""
    import itertools
    T = len(M); cut = np.array_split(np.arange(T), groups); res = []
    for c in itertools.combinations(range(groups), test):
        inside = np.concatenate([cut[g] for g in c]); keep = np.ones(T, bool); keep[inside] = False
        for g in c:
            a, b = cut[g][0], cut[g][-1]
            keep[max(0, a - horizon):a] = False; keep[b + 1:b + 1 + horizon + embargo] = False
        rows = np.where(keep)[0]; j = _best(M, rows)
        res.append((Q.sharpe(M[rows, j]), Q.sharpe(M[inside, j]), j))
    return {"in": float(np.mean([r[0] for r in res])), "out": float(np.mean([r[1] for r in res])), "low": float(np.percentile([r[1] for r in res], 10)), "lost": float(np.mean([r[1] <= 0 for r in res])), "splits": len(res), "picks": [r[2] for r in res], "outs": [r[1] for r in res]}
