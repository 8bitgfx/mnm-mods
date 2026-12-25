"""Cause or coincidence: from a graph the caller stands for to an estimate, and to the tests that try to break it.
No method here proves a cause. It says what follows if the graph is right, and says 'association only' when even that is too much."""
import math
import numpy as np
from scipy import special, stats as st
from . import stats
from .common import Trouble, answer, num, pct, plain, pval, short_id, writer
from .files import Workspace, check_select, q
from .graph import Graph
from .records import count_try, family
from .testing import label, yes

MOST = 500_000


def main(args):
    if args.did:
        return did(args)
    if not args.graph:
        raise Trouble('A cause needs a graph: --graph "age -> dose, age -> health, dose -> health". Write down what could move both, also what isn\'t in the data')
    g = Graph(args.graph)
    x, y = args.treatment, args.outcome
    for n in (x, y):
        if n not in g.children:
            raise Trouble(f"{n} isn't in the graph")
    with Workspace(args.files, tables=[args.table] if args.table and not args.sql else None) as ws:
        t = ws.derive(args.sql) if args.sql else ws.table(args.table)
        files = ws.hashes()
        cols = {c.name for c in t.cols}
        for n in (x, y):
            if n not in cols:
                raise Trouble(f"{n} isn't a column. There are: {', '.join(sorted(cols)[:30])}")
        absent = [n for n in g.nodes if n not in cols and n not in g.hidden]
        lines = [f"QUESTION  does {x} change {y}?"]
        if absent:
            lines.append(f"UNSEEN    not in the data, so taken as unmeasured: {', '.join(absent)}")
        use = g.adjust(x, y, cols)
        crude = effect_of(ws, t, args, x, y, [], quick=True)
        if y not in g.descendants(x):
            lines.append(f"NOTE      your graph has no path from {x} to {y}: it says the effect is zero")
        if use is None:
            loose = [n for n in absent if n in g.ancestors(x) and n in g.ancestors(y)] or [h for h in g.hidden if g.ancestors(x) & {h}]
            lines += [f"RAW       {crude['text']}", "GRAPH     no set of measured columns closes every back door"]
            nxt = f"Measure {', '.join(loose[:3])}" if loose else "Measure what moves both"
            return finish(args, files, ws, crude, [], "association only", "bad", f"Association only: something unmeasured ({', '.join(loose[:3]) or 'see the graph'}) can move both {x} and {y}, and nothing in this data can rule it out", lines, f"{nxt}, run an experiment, or find a change that came from outside and use --did", crude, g)
        avoid = g.why_not(x, y, use)
        lines.append("HOLD      " + (", ".join(use) if use else "nothing needs to be held fixed") + "  (closes every back door in your graph)")
        lines += [f"NOT       {n}: {why}" for n, why in avoid.items() if not why.startswith("not needed")]
        checks, contradictions = [], graph_against_data(ws, t, args, g, cols)
        est = effect_of(ws, t, args, x, y, use)
        lines += [f"RAW       {crude['text']}  (nothing held fixed)"]
        lines += [f"ESTIMATE  {m['how']}: {est['fmt'](m['effect'])} ({est['fmt'](m['ci'][0])} to {est['fmt'](m['ci'][1])}), {pval(m['p'])}" for m in est["methods"]]
        # ---- try to break it
        spread = [m["effect"] for m in est["methods"]]
        main_ = est["methods"][-1]
        if len(spread) > 1:
            off = max(abs(e - main_["effect"]) for e in spread) / max(main_["se"], 1e-12)
            checks.append(("methods agree", off < 2, "the ways to estimate agree" if off < 2 else "the ways to estimate disagree by more than their uncertainty: a model is wrong"))
        if est.get("overlap") is not None:
            ok = est["overlap"] < 0.1
            checks.append(("overlap", ok, f"{pct(est['overlap'])} of the rows have hardly any counterpart in the other group" + ("" if ok else ": for them the effect is a guess of the model")))
            ok = est["balance"][1] < 0.1
            checks.append(("balance", ok, f"the held columns differ by at most {est['balance'][0]:.2f} standard deviations before weighting and {est['balance'][1]:.2f} after" + ("" if ok else ": still uneven")))
        fake = placebo(est)
        checks.append(("placebo treatment", fake["ok"], f"with a shuffled {x} the estimate is {est['fmt'](fake['mean'])} on average, and as large as the real one in {fake['hits']} of {fake['tries']} tries"))
        half = halves(est)
        checks.append(("halves", half["ok"], "both random halves say the same" if half["ok"] else "two random halves of the data disagree"))
        for n in args.negative or []:
            if n in g.children and n in g.descendants(x):
                raise Trouble(f"{n} can't be a negative control: in your graph {x} moves it")
            e = effect_of(ws, t, args, x, n, use, quick=True)
            ok = e["p"] > 0.01 or abs(e["size"]) < 0.02
            checks.append(("negative control", ok, f"{x} 'changes' {n} by {e['fmt'](e['effect'])} ({pval(e['p'])})" + (", so close to nothing, as it should" if ok else ", which it can't do. The same hidden cause is likely in your estimate too")))
        rr, low = est["rr"], est["rr_low"]
        ev, ev_low = stats.e_value(rr), 1.0 if low is None else stats.e_value(low)
        strongest = est.get("strongest")
        if main_["ci"][0] > 0 or main_["ci"][1] < 0:
            lines.append(f"HIDDEN    to explain it all away, something unmeasured must raise both {x} and {y} by a factor of {ev:.2f} (to make it uncertain: {ev_low:.2f})" + (f". The strongest measured one, {strongest[0]}, has {strongest[1]:.2f}" if strongest else ""))
        lines += [f"{'PASS' if ok else 'FAIL':<9} {name}: {text}" for name, ok, text in checks]
        lines += [f"CONFLICT  {c}" for c in contradictions]
        failed = [n for n, ok, _ in checks if not ok]
        # ---- what may be said
        hard = [n for n in failed if n in ("negative control", "placebo treatment", "methods agree", "overlap")]
        sure = main_["ci"][0] > 0 or main_["ci"][1] < 0
        fragile = strongest and ev_low <= strongest[1] and sure
        if args.matters is not None and -args.matters < main_["ci"][0] and main_["ci"][1] < args.matters:
            state, level, verdict = "no effect that matters", "ok", f"No effect that matters, if the graph is right: surely below {est['fmt'](args.matters)}"
        elif not sure:
            was = crude["ci"][0] > 0 or crude["ci"][1] < 0
            state, level = "no effect shown", "warn"
            verdict = f"Coincidence, most likely: the raw link is explained by {', '.join(use)}. What is left ({est['fmt'](main_['effect'])}) can't be told from zero" if was and use else f"No effect shown: it can be anywhere from {est['fmt'](main_['ci'][0])} to {est['fmt'](main_['ci'][1])}"
        elif hard or contradictions:
            state, level = "association only", "bad"
            verdict = "Association only: " + (f"it failed {', '.join(hard)}" if hard else "the data contradicts the graph")
        else:
            state, level = "fits a cause", "warn" if fragile or failed or not args.randomized else "ok"
            verdict = f"Fits a cause, if the graph is right: {x} changes {y} by {est['fmt'](main_['effect'])} ({est['fmt'](main_['ci'][0])} to {est['fmt'](main_['ci'][1])})"
            if fragile:
                verdict += f". Fragile: a hidden cause no stronger than {strongest[0]} would undo it"
        nxt = {"fits a cause": "Name in the report what could still be hidden. Give a --negative control if you can" if not args.negative else "Name in the report what could still be hidden", "association only": "Look at what failed, repair the graph, or run an experiment"}.get(state, "Report the interval")
        return finish(args, files, ws, {**main_, "n": est["n"], "test": main_["how"]}, use, state, level, verdict, lines, nxt, crude, g, checks=[{"name": n, "ok": ok, "text": x_} for n, ok, x_ in checks], contradictions=contradictions, avoid=avoid, e_value=ev, e_value_low=ev_low, methods=[{k: v for k, v in m.items()} for m in est["methods"]], fmt=est["fmt"])


def finish(args, files, ws, main_, use, state, level, verdict, lines, nxt, crude, g, **more):
    more.pop("fmt", None)
    fam, sha = family(files), short_id("+".join(f["sha256"] for f in files))
    key = short_id("|".join(["cause", args.treatment, args.outcome, args.where or "", ",".join(use), args.sql or ""]))
    c = count_try(fam, sha, key, float(main_["p"]), {"question": plain(f"does {args.treatment} change {args.outcome}?", 160), "test": main_.get("how") or "raw link", "effect": main_["effect"], "effect_name": f"change of {args.outcome}", "n": main_.get("n"), "flags": [] if state == "fits a cause" else [state], "experiment": bool(args.randomized), "share": False}, not args.no_record)
    lines.append(f"CHANCE    {pval(main_['p'])}; after {c['tries']} {'try' if c['tries'] == 1 else 'tries'} on this data {pval(c['holm'])}")
    if state == "fits a cause" and c["holm"] >= 0.05:
        state, level, verdict = "suggestive", "warn", f"Not enough: after {c['tries']} tries on this data the estimate can be chance (corrected {pval(c['holm'])})"
    return answer("cause", level, verdict, lines, nxt, state=state, question=f"does {args.treatment} change {args.outcome}?", show=crude.get("show"), hold=use, effect=main_["effect"], ci=main_["ci"], p=main_["p"], p_corrected=c["holm"], tries=c["tries"], raw={"effect": crude["effect"], "ci": crude["ci"]}, files=files, family=fam, experiment=bool(args.randomized), warnings=[], **more)


# ---- estimates

def matrix(ws, t, args, names):
    """Rows without a gap: numbers as they are, names as yes/no columns."""
    if args.where:
        check_select(ws.con, f"SELECT 1 FROM {q(t.name)} WHERE ({args.where})")
    cols = [t.col(n) for n in names]
    sel = ", ".join((f"epoch({q(c.name)})::DOUBLE" if c.time else f"{q(c.name)}::INTEGER::DOUBLE" if c.type == "BOOLEAN" else f"CAST({q(c.name)} AS {'DOUBLE' if c.number else 'VARCHAR'})") + f" AS c{i}" for i, c in enumerate(cols))
    n = ws.one(f"SELECT count(*) FROM {q(t.name)}{f' WHERE ({args.where})' if args.where else ''}")[0]
    full = " AND ".join(f"c{i} IS NOT NULL" for i in range(len(cols)))
    got = ws.con.execute(f"SELECT * FROM (SELECT {sel} FROM {q(t.name)}{f' WHERE ({args.where})' if args.where else ''}) WHERE {full}" + (f" USING SAMPLE reservoir({MOST} ROWS) REPEATABLE (7)" if n > MOST else "")).fetchnumpy()
    return [np.ma.getdata(got[f"c{i}"]) for i in range(len(cols))]


def design(values, names):
    """Held columns as numbers, standardised, with a bend (square) for real numbers so that a curve isn't missed."""
    out, tags = [], []
    for v, n in zip(values, names):
        if v.dtype.kind in "fiu":
            u = np.unique(v[:50000])
            if len(u) > 1:
                s = (v - v.mean()) / (v.std() or 1)
                out.append(s), tags.append(n)
                if len(u) > 5:
                    out.append(np.clip(s, -4, 4) ** 2), tags.append(n)
        else:
            u, c = np.unique(v, return_inverse=True)
            if len(u) > 60:
                raise Trouble(f"{n} has {len(u)} different names, too many to hold fixed. Group them first")
            for i in np.argsort(-np.bincount(c))[1:]:
                out.append((c == i).astype(float)), tags.append(n)
    return (np.column_stack(out) if out else np.zeros((len(values[0]) if values else 0, 0))), tags


def effect_of(ws, t, args, x, y, use, quick=False):
    data = matrix(ws, t, args, [y, x, *use])
    Y, X, Z = data[0], data[1], data[2:]
    if len(Y) < 30:
        raise Trouble(f"Only {len(Y)} rows without a gap in {', '.join([y, x, *use])}")
    yes_y = len(np.unique(Y[:200000])) == 2
    if yes_y:
        Y, top = yes(Y, args.success if y == args.outcome else None)
    elif Y.dtype.kind not in "fiu":
        raise Trouble(f"{y} must be a number or have two values")
    two = len(np.unique(X[:200000])) == 2
    if two:
        X, on = yes(X, args.treated)
    elif X.dtype.kind not in "fiu":
        raise Trouble(f"{x} must be a number or have two values. Compare two at a time with --where")
    Z, tags = design(Z, use) if use else (np.zeros((len(Y), 0)), [])
    cluster = None
    if args.cluster:
        cluster = matrix(ws, t, args, [y, x, *use, args.cluster])[-1]
        if len(cluster) != len(Y):
            raise Trouble(f"{args.cluster} is empty in some rows")
    out = estimate(X, Y, Z, two, cluster, quick)
    sd = float(Y.std()) or 1
    fmt = writer("points" if yes_y else None)
    m = out["methods"][-1]
    out.update(n=len(Y), fmt=fmt, show="points" if yes_y else None, X=X, Y=Y, Z=Z, two=two, cluster=cluster, effect=m["effect"], ci=m["ci"], p=m["p"], se=m["se"], size=m["effect"] / sd,
               text=f"{fmt(m['effect'])} ({fmt(m['ci'][0])} to {fmt(m['ci'][1])}), {'treated' if two else 'one more ' + x} against {'not' if two else 'as is'}")
    if quick:
        return out
    # As a risk ratio, for the question how strong a hidden cause would have to be.
    if yes_y:
        base = max(1e-6, float(Y[X == 0].mean() if two else Y.mean()))
        near = m["ci"][0] if m["effect"] > 0 else m["ci"][1]
        r = lambda e: min(max(base + e, 1e-6), 1) / base if two else math.exp(e * float(X.std()) / base)
        out["rr"], edge = r(m["effect"]), r(near)
    else:
        step = 1 if two else float(X.std())
        near = m["ci"][0] if m["effect"] > 0 else m["ci"][1]
        out["rr"], edge = math.exp(max(-20, min(20, 0.91 * m["effect"] * step / sd))), math.exp(max(-20, min(20, 0.91 * near * step / sd)))
    out["rr_low"] = edge if (m["ci"][0] > 0 or m["ci"][1] < 0) else None
    best = None
    for n in dict.fromkeys(tags):  # how strong is each measured one, on the same scale: its weaker link of the two
        zi = Z[:, tags.index(n)]
        if zi.std() == 0:
            continue
        a, b = abs(np.corrcoef(zi, X)[0, 1]), abs(np.corrcoef(zi, Y)[0, 1])
        r = math.exp(0.91 * 2 * min(a, b) / math.sqrt(max(1e-9, 1 - min(a, b) ** 2)))
        if best is None or r > best[1]:
            best = (n, r)
    out["strongest"] = best
    return out


def method(how, e, se, df=np.inf):
    k = st.t.ppf(0.975, df) if np.isfinite(df) else 1.959964
    p = 1.0 if se <= 0 and e == 0 else 0.0 if se <= 0 else float(2 * (st.t.sf(abs(e) / se, df) if np.isfinite(df) else st.norm.sf(abs(e) / se)))
    return dict(how=how, effect=float(e), se=float(se), ci=(float(e - k * se), float(e + k * se)), p=p)


def influence(psi, cluster):
    """Standard error of a mean of influence values, by cluster if rows belong together."""
    n = len(psi)
    if cluster is None:
        return float(psi.std(ddof=1)) / math.sqrt(n)
    _, c = np.unique(cluster, return_inverse=True)
    s = np.bincount(c, psi - psi.mean())
    return math.sqrt((s**2).sum() * len(s) / (len(s) - 1)) / n


def estimate(X, Y, Z, two, cluster=None, quick=False):
    _n, one_ = len(Y), np.ones(len(Y))
    if not two:
        b, cov, df = stats.ols(np.column_stack([one_, X - X.mean(), Z]), Y, cluster)
        return {"methods": [method("regression, per unit", b[1], math.sqrt(cov[1, 1]), df)]}
    zc = Z - Z.mean(axis=0) if Z.shape[1] else Z
    b, cov, df = stats.ols(np.column_stack([one_, X, zc, zc * X[:, None]]), Y, cluster)  # each group its own slopes (Lin 2013)
    out = [method("regression", b[1], math.sqrt(cov[1, 1]), df)]
    if quick or not Z.shape[1]:
        return {"methods": out}
    e = special.expit(np.column_stack([one_, Z]) @ stats.logit(np.column_stack([one_, Z]), X))
    edge = ((e < 0.02) | (e > 0.98)).mean()
    e = np.clip(e, 0.01, 0.99)
    w1, w0 = X / e, (1 - X) / (1 - e)
    m1, m0 = (w1 @ Y) / w1.sum(), (w0 @ Y) / w0.sum()
    out.append(method("weighting by the chance to be treated", m1 - m0, influence(w1 * (Y - m1) / w1.mean() - w0 * (Y - m0) / w0.mean(), cluster)))
    A = np.column_stack([one_, Z])
    f1, f0 = A @ np.linalg.lstsq(A[X == 1], Y[X == 1], rcond=None)[0], A @ np.linalg.lstsq(A[X == 0], Y[X == 0], rcond=None)[0]
    psi = f1 - f0 + w1 * (Y - f1) - w0 * (Y - f0)
    out.append(method("doubly robust, right if either model is", psi.mean(), influence(psi, cluster)))
    smd = lambda a, b: np.abs((Z.T @ a) / a.sum() - (Z.T @ b) / b.sum()) / np.maximum(1e-9, np.sqrt((Z[X == 1].var(axis=0) + Z[X == 0].var(axis=0)) / 2))
    return {"methods": out, "overlap": float(edge), "balance": (float(smd(X, 1 - X).max()), float(smd(w1, w0).max()))}


def placebo(est, tries=60):
    rng, real = np.random.default_rng(11), abs(est["effect"])
    n = min(len(est["Y"]), 20000)
    pick = rng.choice(len(est["Y"]), n, replace=False) if n < len(est["Y"]) else np.arange(n)
    X, Y, Z = est["X"][pick], est["Y"][pick], est["Z"][pick]
    got = []
    for _ in range(tries):
        e = estimate(rng.permutation(X), Y, Z, est["two"], quick=True)["methods"][0]
        got.append((e["effect"], e["se"]))
    v, se = np.array(got).T
    hits = int((np.abs(v) >= real).sum())
    return {"mean": float(v.mean()), "hits": hits, "tries": tries, "ok": bool(abs(v.mean()) < 4 * se.mean() / math.sqrt(tries))}


def halves(est):
    rng = np.random.default_rng(12)
    side = rng.random(len(est["Y"])) < 0.5
    try:
        a, b = (estimate(est["X"][s], est["Y"][s], est["Z"][s], est["two"], quick=True)["methods"][0] for s in (side, ~side))
    except np.linalg.LinAlgError:
        return {"ok": True}
    return {"ok": bool(abs(a["effect"] - b["effect"]) < 3.3 * math.hypot(a["se"], b["se"]))}


def graph_against_data(ws, t, args, g, cols):
    """Two columns the graph calls unrelated, and that clearly are related, contradict it."""
    out = []
    for a, b, given in g.claims(cols)[:40]:
        try:
            data = matrix(ws, t, args, [a, b, *given])
        except Trouble:
            continue
        va, vb = (v if v.dtype.kind in "fiu" else (yes(v, None)[0] if len(np.unique(v)) == 2 else None) for v in data[:2])
        if va is None or vb is None or len(va) < 50:
            continue
        Z = design(data[2:], given)[0] if given else np.zeros((len(va), 0))
        A = np.column_stack([np.ones(len(va)), Z])
        ra, rb = (v - A @ np.linalg.lstsq(A, v, rcond=None)[0] for v in (va.astype(float), vb.astype(float)))
        if ra.std() < 1e-9 or rb.std() < 1e-9:
            continue
        r = float(np.corrcoef(ra, rb)[0, 1])
        if abs(r) > 0.1 and stats.correlation(r, len(va) - Z.shape[1])[0] < 1e-4:
            out.append(f"your graph says {a} and {b} have nothing to do with each other" + (f" once {', '.join(given)} is known" if given else "") + f", but they correlate at {r:.2f}")
    return out[:5]


# ---- before and after, with and without

def did(args):
    """Difference in differences: did the treated move more than the others, and did both move alike before?"""
    for need, flag in ((args.time, "--time"), (args.start, "--start"), (args.unit, "--unit"), (args.treatment, "--treatment")):
        if need is None:
            raise Trouble(f"--did needs --treatment <column: treated or not>, --unit, --time and --start <first treated time>; {flag} is missing")
    with Workspace(args.files, tables=[args.table] if args.table and not args.sql else None) as ws:
        t = ws.derive(args.sql) if args.sql else ws.table(args.table)
        files = ws.hashes()
        y, d, u, tm = (t.col(n) for n in (args.outcome, args.treatment, args.unit, args.time))
        if not y.number:
            raise Trouble(f"{y.name} must be a number")
        start = args.start
        try:
            cmp = f"{q(tm.name)} >= {float(start)!r}" if tm.number else f"{q(tm.name)} >= CAST('{str(start).replace(chr(39), '')}' AS {tm.type})"
            ws.rows(f"SELECT {cmp} FROM {q(t.name)} LIMIT 1")
        except (ValueError, Trouble):
            raise Trouble(f"--start {start!r} isn't a value of {tm.name} ({tm.type})") from None
        got = ws.con.execute(f"SELECT {q(y.name)}::DOUBLE y, CAST({q(d.name)} AS VARCHAR) d, CAST({q(u.name)} AS VARCHAR) u, ({cmp})::INT post, dense_rank() OVER (ORDER BY {q(tm.name)}) k FROM {q(t.name)} WHERE {q(y.name)} IS NOT NULL AND {q(d.name)} IS NOT NULL AND {q(u.name)} IS NOT NULL AND {q(tm.name)} IS NOT NULL").fetchnumpy()
        Y, post, k = np.asarray(got["y"], float), np.asarray(got["post"], float), np.asarray(got["k"])
        if len(np.unique(got["d"])) != 2 or post.min() == post.max():
            raise Trouble(f"{d.name} needs two values, and there must be rows before and after {start}")
        D, on = yes(np.asarray(got["d"]).astype(str), args.treated)
        _, unit = np.unique(np.asarray(got["u"]).astype(str), return_inverse=True)
        lines, checks = [f"QUESTION  did {y.name} of the treated ({d.name} = {label(on)}) change more after {start}?"], []
        own = np.bincount(unit, D) / np.bincount(unit)
        varies = (own > 0) & (own < 1)
        if varies.any():
            first = {i: int(k[(unit == i) & (D == 1)].min()) for i in np.flatnonzero(varies)[:5000]}
            if len(set(first.values())) > 1:
                return answer("cause", "bad", "Not estimated: units start at different times, and the usual estimate can then even get the sign wrong", lines, "Give one start at a time: use --sql to pick each group of starters against those never treated", state="association only", effect=None, ci=None, p=1.0, files=files, warnings=[], question=lines[0][10:], experiment=False, tries=0)
            D = (own > 0).astype(float)[unit]  # treated or not is a trait of the unit here
        n1, n0 = len(np.unique(unit[D == 1])), len(np.unique(unit[D == 0]))
        if min(n1, n0) < 2:
            raise Trouble("At least 2 treated and 2 untreated units are needed")
        fit = lambda mask, aft: within(Y[mask], D[mask] * aft[mask], unit[mask], k[mask])
        everything = np.ones(len(Y), bool)
        m = method("difference in differences, units and times held fixed", *fit(everything, post))
        cell = {(a, b): float(Y[(D == a) & (post == b)].mean()) for a in (0, 1) for b in (0, 1)}
        lines += [f"TREATED   {num(cell[1, 0])} before, {num(cell[1, 1])} after ({n1:,} units)", f"OTHERS    {num(cell[0, 0])} before, {num(cell[0, 1])} after ({n0:,} units)", f"EFFECT    {num(m['effect'])} ({num(m['ci'][0])} to {num(m['ci'][1])}), {pval(m['p'])}"]
        before = np.unique(k[post == 0])
        trend = None
        if len(before) >= 3:
            mask = post == 0
            slope = within(Y[mask], D[mask] * (k[mask] - before.mean()), unit[mask], k[mask])
            trend = method("", *slope)
            reach = abs(trend["effect"]) * (k[post == 1].mean() - k[post == 0].mean())
            ok = trend["p"] > 0.02 or reach < 0.1 * abs(m["effect"])
            checks.append(("same trend before", ok, f"before {start} the treated moved {num(trend['effect'])} a step differently ({pval(trend['p'])})" + ("" if ok else f": going on like that explains about {num(trend['effect'] * (k[post == 1].mean() - k[post == 0].mean()))} of the effect")))
            mid = before[len(before) // 2]
            fake = method("", *fit(mask, (k >= mid).astype(float)))
            ok = fake["p"] > 0.02 or abs(fake["effect"]) < 0.1 * abs(m["effect"])
            checks.append(("placebo start", ok, f"with a made-up start halfway through the time before, the 'effect' is {num(fake['effect'])} ({pval(fake['p'])})"))
            power_ = 1.96 * trend["se"] * (k[post == 1].mean() - k[post == 0].mean())
            if ok and power_ > abs(m["effect"]):
                checks.append(("enough times before", False, "the time before is too noisy to notice a different trend as large as the effect"))
        else:
            checks.append(("same trend before", False, "fewer than 3 times before the start, so nobody can see whether both moved alike"))
        if min(n1, n0) < 8 or n1 + n0 < 20:
            checks.append(("enough units", False, f"only {n1} treated and {n0} other units: the interval is too narrow with so few"))
        for name in args.negative or []:
            z = t.col(name)
            v = np.ma.filled(np.ma.asarray(ws.con.execute(f"SELECT {q(z.name)}::DOUBLE v FROM {q(t.name)} WHERE {q(y.name)} IS NOT NULL AND {q(d.name)} IS NOT NULL AND {q(u.name)} IS NOT NULL AND {q(tm.name)} IS NOT NULL").fetchnumpy()["v"], float), np.nan)
            mask = np.isfinite(v)
            e = method("", *within(v[mask], (D * post)[mask], unit[mask], k[mask]))
            checks.append(("negative control", e["p"] > 0.01, f"{name}, which can't have changed, 'changed' by {num(e['effect'])} ({pval(e['p'])})"))
        lines += [f"{'PASS' if ok else 'FAIL':<9} {n}: {x}" for n, ok, x in checks]
        failed = [n for n, ok, _ in checks if not ok]
        hard = [n for n in failed if n in ("same trend before", "placebo start", "negative control")]
        sure = m["ci"][0] > 0 or m["ci"][1] < 0
        if not sure:
            state, level, verdict = "no effect shown", "warn", f"No effect shown: it can be anywhere from {num(m['ci'][0])} to {num(m['ci'][1])}"
        elif hard:
            state, level, verdict = "association only", "bad", f"Association only: it failed {', '.join(hard)}, so the others don't show what would have happened anyway"
        else:
            state, level, verdict = "fits a cause", "warn", f"Fits a cause, if nothing else hit only the treated at {start}: {num(m['effect'])} ({num(m['ci'][0])} to {num(m['ci'][1])})"
        args.treatment, args.where, args.randomized = f"{d.name} from {start}", None, False
        return finish(args, files, ws, {**m, "n": len(Y), "test": m["how"]}, [], state, level, verdict, lines, "Say in the report what else happened at that time", m, None, checks=[{"name": n, "ok": ok, "text": x} for n, ok, x in checks])


def within(y, x, unit, time):
    """The slope of y on x with every unit and every time held fixed, and its standard error by unit."""
    _, u = np.unique(unit, return_inverse=True)
    _, t = np.unique(time, return_inverse=True)

    def flat(v):
        v = v.astype(float).copy()
        for _ in range(500):  # taking turns until both averages are gone; needed when some units miss some times
            a = np.bincount(u, v) / np.bincount(u)
            v -= a[u]
            b = np.bincount(t, v) / np.bincount(t)
            v -= b[t]
            if max(np.abs(b).max(), 0) < 1e-10 * (np.abs(v).max() + 1e-300):
                break
        return v
    X, Y = flat(x), flat(y)
    xx = X @ X
    if xx < 1e-12:
        raise Trouble("The treatment can't be told apart from the units or times")
    b = X @ Y / xx
    e = Y - b * X
    s = np.bincount(u, X * e)
    g, n, k = u.max() + 1, len(y), t.max() + 2
    return b, math.sqrt((s**2).sum()) / xx * math.sqrt(g / (g - 1) * (n - 1) / max(1, n - k)), g - 1
