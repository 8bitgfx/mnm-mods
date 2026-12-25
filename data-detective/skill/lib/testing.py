"""Chooses a test from the shape and design of the data, says how big the effect is, and looks for the reasons it could be false.
The choice is made from shape alone, before any p-value is seen."""
import math, re
import numpy as np
from scipy import stats as st
from . import stats
from .common import Trouble, answer, num, pct, plain, pval, short_id, writer
from .files import Workspace, check_select, q
from .records import count_try, family

MOST = 3_000_000
OWNER = re.compile(r"(user|customer|client|patient|subject|person|participant|student|pupil|school|class|household|family|store|shop|site|clinic|hospital|device|account|session|visitor|team|city|region|cluster|machine|player|employee|company|member)([_\s-]?(id|key|uuid|nr|no|number|code|name))?$", re.I)
BEFORE = re.compile(r"before|baseline|\bpre\b|^pre_|_pre$|_t0$|_0$", re.I)


def main(args):
    with Workspace(args.files, tables=[args.table] if args.table and not args.sql else None) as ws:
        t = ws.derive(args.sql) if args.sql else ws.table(args.table)
        files = ws.hashes()
        if args.screen:
            return screen(ws, t, files, args)
        if not args.by and not args.after:
            raise Trouble("Say what to compare: --by <column>, or --after <column> for before and after of the same rows, or --screen to try all columns")
        return one(ws, t, files, args, args.outcome, args.by)


def pull(ws, t, names, where):
    """The columns as arrays, without rows where one is empty, and how many that cost."""
    cols = [t.col(n) for n in names if n]
    if where:
        check_select(ws.con, f"SELECT 1 FROM {q(t.name)} WHERE ({where})")
    cond = f"WHERE ({where})" if where else ""
    total = ws.one(f"SELECT count(*) FROM {q(t.name)} {cond}")[0]
    if not total:
        raise Trouble("The filter leaves no rows")
    sel = ", ".join((f"epoch({q(c.name)})" if c.time else f"CAST({q(c.name)} AS {'DOUBLE' if c.number else 'INTEGER' if c.type == 'BOOLEAN' else 'VARCHAR'})") + f" AS c{i}" for i, c in enumerate(cols))
    full = " AND ".join([f"c{i} IS NOT NULL" + (f" AND isfinite(c{i})" if c.number else "") for i, c in enumerate(cols)])
    sample = f" USING SAMPLE reservoir({MOST} ROWS) REPEATABLE (7)" if total > MOST else ""
    got = ws.con.execute(f"SELECT * FROM (SELECT {sel} FROM {q(t.name)} {cond}) WHERE {full}{sample}").fetchnumpy()
    out = {c.name: np.asarray(got[f"c{i}"].filled() if hasattr(got[f"c{i}"], "filled") else got[f"c{i}"]) for i, c in enumerate(cols)}
    n = len(next(iter(out.values())))
    return out, total, total - n if not sample else 0, bool(sample)


def shape(c, v):
    """number, two (two values) or names (more than two groups)."""
    k = len(np.unique(v[:200000]))
    return "two" if k == 2 else "number" if (c.number or c.time) and k > 2 else "names" if k > 2 else "one"


def yes(values, wanted):
    """0/1 out of a column with two values, and which one counts as 1."""
    u = np.unique(values)
    top = next((x for x in u if str(x).lower() == str(wanted).lower() or (wanted is not None and num_or(x) == num_or(wanted))), None) if wanted is not None else None
    if wanted is not None and top is None:
        raise Trouble(f"--success {wanted!r} isn't one of {', '.join(plain(x, 20) for x in u)}")
    if top is None:
        top = next((x for x in u if str(x).lower() in ("1", "1.0", "true", "yes", "y", "converted", "success")), u[-1])
    return (values == top).astype(float), top


def num_or(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def label(x):
    v = num_or(x)
    return num(v) if v is not None else plain(x, 24)


def one(ws, t, files, args, outcome, by, save=None):
    save = (not args.no_record) if save is None else save
    if args.after:
        return paired(ws, t, files, args, save)
    y_c, x_c = t.col(outcome), t.col(by)
    if y_c.name == x_c.name:
        raise Trouble("The outcome and --by are the same column")
    cl = t.col(args.cluster).name if args.cluster else None
    d, total, lost, sampled = pull(ws, t, list(dict.fromkeys([y_c.name, x_c.name, *([cl] if cl else [])])), args.where)
    y, x = d[y_c.name], d[x_c.name]
    if len(y) < 6:
        raise Trouble(f"Only {len(y)} rows have both values")
    ys, xs = shape(y_c, y), shape(x_c, x)
    if ys == "one" or xs == "one":
        raise Trouble(f"{y_c.name if ys == 'one' else x_c.name} has only one value here, so there is nothing to compare")
    r = {"warnings": [], "notes": [], "n": len(y)}
    warn = lambda level, code, text: r["warnings"].append({"level": level, "code": code, "text": plain(text, 300)})
    if ys == "names" and y_c.number is False and xs in ("number",):
        raise Trouble(f"{y_c.name} is a set of names. Turn it round: --outcome {x_c.name} --by {y_c.name}")
    if ys == "two":
        y, r["success"] = yes(y, args.success)
        r["success"] = label(r["success"])
    if xs == "two" and x_c.number is False and args.first:
        if args.first not in set(map(str, x)):
            raise Trouble(f"--first {args.first!r} isn't in {x_c.name}")
    if xs == "number" and ys in ("number", "two"):
        numbers(r, x, y, x_c, y_c)
    elif xs in ("two", "names"):
        u, code = np.unique(x, return_inverse=True)
        if len(u) > 200:
            raise Trouble(f"{x_c.name} has {len(u):,} different values. That is a label, not a group")
        if args.first and xs == "two" and str(u[1]) == args.first:
            u, code = u[::-1], 1 - code
        sizes = np.bincount(code)
        if ys == "names":
            table(r, y, code, y_c, x_c)
        else:
            small = [label(u[i]) for i, n in enumerate(sizes) if n < 2]
            if small and len(u) == 2:
                raise Trouble(f"Group {small[0]} of {x_c.name} has only one row")
            keep = [i for i, n in enumerate(sizes) if n >= 2]
            if len(u) == 2:
                (shares2 if ys == "two" else means2)(r, y[code == 0], y[code == 1], u, x_c, y_c)
            else:
                many(r, [y[code == i] for i in keep], [label(u[i]) for i in keep], ys, y, code, y_c, x_c)
        r["groups"] = [{"name": label(u[i]), "n": int(sizes[i]), "mean": float(y[code == i].mean()) if ys != "names" else None} for i in np.argsort(-sizes)[:12]] if len(u) <= 200 else None
    else:
        raise Trouble(f"No fitting test for {y_c.name} ({ys}) by {x_c.name} ({xs})")
    if sampled:
        r["notes"].append(f"Worked on a random {MOST:,} of {total:,} rows")
    if lost:
        r["notes"].append(f"{lost:,} of {total:,} rows left out, because a value is empty")
        if lost > 0.05 * total and xs != "number":
            uneven_holes(ws, t, args.where, y_c.name, x_c.name, warn)
    if ys != "names":
        clustered(ws, t, args, d, y, x, x_c, y_c, xs, r, warn, cl)
        if not args.experiment and xs in ("two", "number"):
            simpson(ws, t, args.where, y_c, x_c, ys, r, warn, args)
        if xs == "number":
            trends(ws, t, args.where, y_c, x_c, warn)
    if args.outcome and args.where and BEFORE.search(args.where) and not args.experiment:
        warn("note", "picked", "The filter picks rows by an earlier value: compare with rows picked the same way")
    question = f"{y_c.name} by {x_c.name}" + (f", per {cl}" if cl else "") + (f", where {args.where}" if args.where else "") + (" (own query)" if args.sql else "")
    return judge(r, files, args, question, y_c.name, x_c.name, save)


# ---- the tests

def means2(r, a, b, u, x_c, y_c):
    w, g = stats.welch(a, b), stats.hedges(a, b)
    rough = stats.needs_robust(a, b)
    names = f"{label(u[1])} minus {label(u[0])}"
    if rough and len(a) + len(b) <= 20000:
        p, how = stats.permute_welch(a, b)
        ci = stats.boot_t(a, b) if min(len(a), len(b)) >= 8 else w["ci"]
        r.update(test="permutation test of the difference in means", why=f"a group is small or lopsided for its size (n {rough[0][0]:,}, skew {rough[0][1]:.1f}), so the usual t-test isn't safe" + ("; every way to split was tried" if how == "exact" else ""))
    else:
        p, ci = w["p"], w["ci"]
        r.update(test="Welch's t-test", why="two groups of numbers, enough rows for their skew; it doesn't assume equal spread")
    r.update(p=p, effect=w["diff"], ci=ci, effect_name=f"difference in mean {y_c.name}, {names}", size=g["g"], size_ci=g["ci"], size_name="standard deviations", sd=abs(w["diff"] / g["g"]) if g["g"] else float(np.concatenate([a, b]).std()), base=float(a.mean()), n1=len(a), n2=len(b), se=w["se"])
    if min(len(a), len(b)) >= 5:
        if len(a) + len(b) <= 2_000_000 and len(np.unique(np.concatenate([a[:1000], b[:1000]]))) > 1:
            with np.errstate(all="ignore"):
                bm = st.brunnermunzel(a, b)
            r["second"] = {"test": "Brunner-Munzel on ranks (one extreme value can't move it)", "p": float(bm.pvalue) if np.isfinite(bm.pvalue) else 0.0}


def shares2(r, a, b, u, x_c, y_c):
    s = stats.two_shares(a.sum(), len(a), b.sum(), len(b))
    pool = np.concatenate([a, b]).mean()
    sd = math.sqrt(max(pool * (1 - pool), 1e-12))
    r.update(test=s["how"], why="two groups, a yes or no outcome" + (", few cases" if "Fisher" in s["how"] else ""), p=s["p"], effect=s["diff"], ci=s["ci"], share=True, show="points", effect_name=f"difference in the share with {y_c.name} = {r['success']}, {label(u[1])} minus {label(u[0])}",
             size=s["diff"] / sd, size_ci=(s["ci"][0] / sd, s["ci"][1] / sd), size_name="standard deviations", sd=sd, base=s["p1"], n1=len(a), n2=len(b), rr=s["rr"], se=(s["ci"][1] - s["ci"][0]) / 3.92)


def many(r, groups, names, ys, y, code, y_c, x_c):
    if ys == "two":
        table(r, y.astype(int), code, y_c, x_c)
        return
    rough = stats.needs_robust(*groups)
    if rough and len(y) < 200000:
        k = st.kruskal(*groups)
        h, n = float(k.statistic), sum(map(len, groups))
        r.update(test="Kruskal-Wallis on ranks", why=f"{len(groups)} groups, some small or lopsided for their size", p=float(k.pvalue), effect=max(0.0, (h - len(groups) + 1) / (n - len(groups))), effect_name="share of the rank spread that the groups explain")
    else:
        w = stats.welch_anova(groups)
        r.update(test=w["how"], why=f"{len(groups)} groups of numbers with enough rows", p=w["p"], effect=w["omega"], effect_name="share of the spread that the groups explain")
    r.update(ci=None, share=True, show="share")
    if len(groups) <= 12:
        pairs = [(i, j, stats.welch(groups[i], groups[j])) for i in range(len(groups)) for j in range(i + 1, len(groups))]
        adj = stats.holm([p[2]["p"] for p in pairs])
        r["pairs"] = [{"pair": f"{names[j]} minus {names[i]}", "diff": w["diff"], "ci": w["ci"], "p": float(a)} for a, (i, j, w) in sorted(zip(adj, pairs), key=lambda x: x[0])[:6]]


def table(r, y, code, y_c, x_c):
    yu, yc = np.unique(y, return_inverse=True)
    if len(yu) > 100 or len(yu) * (code.max() + 1) > 0.2 * len(y):
        raise Trouble(f"{y_c.name} has too many different values for {len(y):,} rows")
    tab = np.zeros((code.max() + 1, len(yu)))
    np.add.at(tab, (code, yc), 1)
    tab = tab[tab.sum(axis=1) > 0]
    e = np.outer(tab.sum(axis=1), tab.sum(axis=0)) / tab.sum()
    thin = (e < 5).mean() > 0.2 or e.min() < 1
    p = stats.permute_table(np.unique(code, return_inverse=True)[1], yc) if thin and len(y) < 200000 else float(st.chi2_contingency(tab, correction=False)[1])
    r.update(test="permutation test of the table" if thin else "chi-square test", why="names against names" + (", some cells nearly empty" if thin else ""), p=p, effect=stats.cramers_v(tab), ci=None, show="three", effect_name="strength of the link, 0 to 1 (Cramer's V, corrected)")


def numbers(r, x, y, x_c, y_c):
    n = len(x)
    rp = float(np.corrcoef(x, y)[0, 1])
    rs = float(st.spearmanr(x, y).statistic)
    heavy = max(abs(float(st.skew(x))), abs(float(st.skew(y)))) > 2 or max(float(st.kurtosis(x)), float(st.kurtosis(y))) > 7
    v, name = (rs, "rank correlation (Spearman)") if heavy else (rp, "correlation (Pearson)")
    p, ci = stats.correlation(v, n)
    if n < 25:
        a, b = (st.rankdata(x), st.rankdata(y)) if heavy else (x, y)
        p = stats.permute_r(a, b)
    slope = float(np.polyfit(x - x.mean(), y, 1)[0])
    r.update(test=name + (", by permutation" if n < 25 else ""), why="two columns of numbers" + (", with long tails, so by rank" if heavy else ""), p=p, effect=v, ci=ci, share=True, show="three", effect_name=f"{name} of {y_c.name} and {x_c.name}", slope=slope)
    if abs(rp - rs) > 0.2:
        r["warnings"].append({"level": "warn", "code": "few-points", "text": f"By value the correlation is {rp:.2f}, by rank {rs:.2f}: a few points, or a curve, make the difference. Look at a plot"})


def paired(ws, t, files, args, save):
    b_c, a_c = t.col(args.outcome), t.col(args.after)
    d, total, lost, _ = pull(ws, t, [b_c.name, a_c.name], args.where)
    b, a = d[b_c.name].astype(float), d[a_c.name].astype(float)
    if len(a) < 6:
        raise Trouble("Fewer than 6 rows have both values")
    r = {"warnings": [], "notes": [f"{lost:,} of {total:,} rows left out, because a value is empty"] if lost else [], "n": len(a)}
    warn = lambda level, code, text: r["warnings"].append({"level": level, "code": code, "text": plain(text, 300)})
    diff = a - b
    if set(np.unique(np.concatenate([a, b]))) <= {0.0, 1.0}:
        up, down = int((diff > 0).sum()), int((diff < 0).sum())
        p = float(st.binomtest(up, up + down).pvalue) if up + down else 1.0
        se = math.sqrt(max(diff.var(ddof=1), 1e-12) / len(a))
        r.update(test="McNemar's exact test", why="yes or no, twice for the same row", p=p, effect=float(diff.mean()), ci=(diff.mean() - 1.96 * se, diff.mean() + 1.96 * se), share=True, show="points", effect_name=f"change in share, {a_c.name} minus {b_c.name}", size=None)
    else:
        rough = stats.needs_robust(diff)
        se = float(diff.std(ddof=1)) / math.sqrt(len(diff))
        k = st.t.ppf(0.975, len(diff) - 1)
        if rough:
            w = st.wilcoxon(diff) if (diff != 0).any() else None
            r.update(test="Wilcoxon's signed-rank test", why="the same rows twice, few or lopsided changes", p=float(w.pvalue) if w else 1.0)
        else:
            r.update(test="paired t-test", why="the same rows twice", p=float(st.ttest_rel(a, b).pvalue) if se else 1.0)
        r.update(effect=float(diff.mean()), ci=(diff.mean() - k * se, diff.mean() + k * se), effect_name=f"mean change, {a_c.name} minus {b_c.name}", size=float(diff.mean() / (diff.std(ddof=1) or 1)), size_ci=None, size_name="standard deviations of the change", sd=float(diff.std(ddof=1)), base=float(b.mean()))
    if not args.experiment:
        warn("warn", "no-control", "Before and after without a comparison group: time, season or being picked could have done it")
    # Picked because the first value was extreme? Then the second one moves back to the middle by itself.
    if args.where and re.search(rf"\b{re.escape(b_c.name)}\b", args.where, re.I):
        everyone, *_ = pull(ws, t, [b_c.name, a_c.name], None)
        B, A = everyone[b_c.name].astype(float), everyone[a_c.name].astype(float)
        if len(B) > len(b) and B.std() > 0:
            rest = float(np.corrcoef(B, A)[0, 1]) * A.std() / B.std()
            alone = (A.mean() + rest * (b.mean() - B.mean())) - b.mean() - (A.mean() - B.mean())
            r["by_itself"] = alone
            beyond = r["effect"] - alone
            warn("bad", "back-to-the-middle", f"These rows were picked for their {b_c.name}. Values that far out move by {num(alone)} by themselves next time (regression to the mean); beyond that and beyond what everybody did, {num(beyond - (A.mean() - B.mean()))} is left")
    elif args.selected:
        warn("bad", "back-to-the-middle", "The rows were picked for an extreme first value, so part of the change comes by itself. Compare with everybody, or with a group picked the same way and left alone")
    return judge(r, files, args, f"change from {b_c.name} to {a_c.name}" + (f", where {args.where}" if args.where else ""), a_c.name, b_c.name, save)


# ---- what makes a small p-value lie

def uneven_holes(ws, t, where, y, x, warn):
    got = ws.rows(f"SELECT {q(x)}, avg(({q(y)} IS NULL)::INT), count(*) FROM {q(t.name)} WHERE {q(x)} IS NOT NULL{f' AND ({where})' if where else ''} GROUP BY 1 HAVING count(*) >= 20 ORDER BY 3 DESC LIMIT 30")
    if len(got) > 1:
        lo, hi = min(got, key=lambda r: r[1]), max(got, key=lambda r: r[1])
        if hi[1] - lo[1] > 0.1:
            warn("warn", "uneven-gaps", f"{y} is empty in {pct(hi[1])} of {label(hi[0])}, but {pct(lo[1])} of {label(lo[0])}: those who are left may not be comparable")


def clustered(ws, t, args, d, y, x, x_c, y_c, xs, r, warn, cl):
    """Several rows of one person are not several people."""
    cands = [cl] if cl else [c.name for c in t.cols if OWNER.search(c.name.strip()) and c.name not in (x_c.name, y_c.name) and not c.type.startswith(("DOUBLE", "FLOAT"))][:4]
    worst = None
    for name in cands:
        c = d.get(name)
        if c is None:
            both, *_ = pull(ws, t, [y_c.name, x_c.name, name], args.where)
            c, yy, xx = both[name], both[y_c.name], both[x_c.name]
            if r.get("success") is not None:
                yy = np.array([label(v) == r["success"] for v in yy], float)
        else:
            yy, xx = y, x
        k = len(np.unique(c))
        if k < 2 or k > 0.8 * len(yy) or (not cl and k < 8):
            continue
        yy = yy.astype(float)
        if xs == "number":
            res = yy - np.polyval(np.polyfit(xx, yy, 1), xx)
        else:
            _, g = np.unique(xx, return_inverse=True)
            res = yy - (np.bincount(g, yy) / np.bincount(g))[g]
        rho, size = stats.icc(res, c)
        swell = 1 + (size - 1) * max(0.0, rho)
        if (cl or swell > 1.3) and (worst is None or swell > worst[1]):
            worst = (name, swell, k, rho, c, yy, xx)
    if not worst:
        return
    name, swell, k, rho, c, yy, xx = worst
    if xs in ("two", "number"):
        r.update(by_cluster(yy, xx, c, xs, r, k))
    elif xs == "names":
        # Several groups: one mean for each cluster in each group, then the same test on those.
        u, g = np.unique(xx, return_inverse=True)
        _, ci = np.unique(c, return_inverse=True)
        cells, idx = np.unique(np.stack([g, ci]), axis=1, return_inverse=True)
        m = np.bincount(idx, yy) / np.bincount(idx)
        groups = [m[cells[0] == i] for i in range(len(u))]
        if all(len(z) >= 2 for z in groups):
            w = stats.welch_anova(groups)
            r.update(p=max(w["p"], r["p"]), test=f"{w['how']} on one mean per {name}")
    r["notes"].append(f"Worked out per {name} ({k:,} of them)")
    if not cl:
        warn("warn", "rows-not-independent", f"{len(yy):,} rows come from only {k:,} different {name}, and rows of one are alike ({pct(max(0, rho))} of the spread sits between them). Counted as single rows it would look {num(swell ** 0.5, 2)} times too sure; this is worked out per {name}")


def by_cluster(y, x, c, xs, r, k):
    if xs == "number":
        X = np.column_stack([np.ones(len(x)), (x - x.mean()) / (x.std() or 1)])
        b, cov, df = stats.ols(X, (y - y.mean()) / (y.std() or 1), c)
        se, tq = math.sqrt(cov[1, 1]), st.t.ppf(0.975, df)
        return dict(p=float(2 * st.t.sf(abs(b[1]) / se, df)), effect=float(b[1]), ci=(b[1] - tq * se, b[1] + tq * se), test="regression with clustered errors", effect_name="correlation (Pearson), clustered", second=None)
    u, g = np.unique(x, return_inverse=True)
    _, ci = np.unique(c, return_inverse=True)
    n = np.zeros((k, 2)); s = np.zeros((k, 2))
    np.add.at(n, (ci, g), 1); np.add.at(s, (ci, g), y)
    flip = -1 if r["effect"] * (y[g == 1].mean() - y[g == 0].mean()) < 0 else 1
    mixed = (n > 0).all(axis=1)
    if mixed.mean() > 0.5 and mixed.sum() >= 5:  # each cluster has both: compare inside each
        m = s[mixed] / n[mixed]
        w = 1 / (1 / n[mixed]).sum(axis=1)
        diff = m[:, 1] - m[:, 0]
        e = float((w * diff).sum() / w.sum())
        se, df = math.sqrt((w**2 * (diff - e) ** 2).sum()) / w.sum() * math.sqrt(len(w) / (len(w) - 1)), len(w) - 1
        how = "comparison inside each cluster"
    elif min((n[:, 0] > 0).sum(), (n[:, 1] > 0).sum()) < 2:
        return dict(p=1.0, ci=(-math.inf, math.inf), test="none: too few clusters in a group", second=None)
    elif k < 40:  # few clusters: one mean for each is the honest number of cases
        m = [(s[:, i] / np.maximum(n[:, i], 1))[n[:, i] > 0] for i in (0, 1)]
        w = stats.welch(*m)
        e, se, df, how = w["diff"], w["se"], w["df"], "Welch's t-test on one mean per cluster"
    else:
        b, cov, df = stats.ols(np.column_stack([np.ones(len(y)), g]), y, c)
        e, se, how = float(b[1]), math.sqrt(cov[1, 1]), "comparison with clustered errors"
    tq = st.t.ppf(0.975, df)
    e *= flip
    sd = r.get("sd") or 1
    return dict(p=float(2 * st.t.sf(abs(e) / se, df)) if se else 1.0, effect=e, ci=(e - tq * se, e + tq * se), test=how, size=e / sd, size_ci=((e - tq * se) / sd, (e + tq * se) / sd), second=None, se=se)


def simpson(ws, t, where, y_c, x_c, ys, r, warn, args):
    """Does the effect turn round, or vanish, inside the groups of another column? Both directions must be clear of chance."""
    if not r.get("ci") or (r["ci"][0] <= 0 <= r["ci"][1]):
        lone = False
    else:
        lone = True
    k, x, n = [], q(x_c.name), q(t.name)
    yexpr = f"CASE WHEN CAST({q(y_c.name)} AS VARCHAR) IS NOT NULL THEN ({same_as(y_c, r['success'], ws, t)})::INT::DOUBLE END" if r.get("success") is not None else f"CAST({q(y_c.name)} AS DOUBLE)"
    cands = []
    for c in t.cols:
        if c.name in (x_c.name, y_c.name) or c.time or c.type in ("DOUBLE", "FLOAT"):
            continue
        d = ws.one(f"SELECT approx_count_distinct({q(c.name)}) FROM {n}")[0]
        if 2 <= d <= 25:
            cands.append(c.name)
    w = f"WHERE ({where})" if where else ""
    for name in cands[:15]:
        two = r.get("groups") and len(r["groups"]) == 2
        if two:
            got = ws.rows(f"SELECT {q(name)}, CAST({x} AS VARCHAR), count(v), avg(v), coalesce(var_samp(v), 0) FROM (SELECT {q(name)}, {x}, {yexpr} v FROM {n} {w}) WHERE {q(name)} IS NOT NULL AND {x} IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 2")
            by = {}
            for g, xv, m, mean, var in got:
                if m >= 2:
                    by.setdefault(g, {})[xv] = (m, mean, var)
            arms = sorted({xv for g in by.values() for xv in g})
            if len(arms) != 2:
                continue
            parts = []
            for g, v in by.items():
                if len(v) == 2:
                    (n0, m0, v0), (n1, m1, v1) = v[arms[0]], v[arms[1]]
                    parts.append((g, n0 * n1 / (n0 + n1), m1 - m0, v0 / n0 + v1 / n1))
            al = {a: sum(v[a][0] for v in by.values() if a in v) for a in arms}
            crude = sum(v[arms[1]][0] * v[arms[1]][1] for v in by.values() if arms[1] in v) / al[arms[1]] - sum(v[arms[0]][0] * v[arms[0]][1] for v in by.values() if arms[0] in v) / al[arms[0]]
            crude_z = crude / (r.get("se") or math.inf)
        else:
            got = ws.rows(f"SELECT {q(name)}, count(*), corr(v, {x}::DOUBLE) FROM (SELECT {q(name)}, {x}, {yexpr} v FROM {n} {w}) WHERE {q(name)} IS NOT NULL AND v IS NOT NULL AND {x} IS NOT NULL GROUP BY 1")
            parts = [(g, m - 3, math.atanh(max(-0.999999, min(0.999999, c))), 1 / (m - 3)) for g, m, c in got if m >= 10 and c is not None and math.isfinite(c)]
            crude, crude_z = r["effect"], math.atanh(max(-0.999999, min(0.999999, r["effect"]))) * math.sqrt(max(1, r["n"] - 3))
        if len(parts) < 2:
            continue
        W = sum(p[1] for p in parts)
        inside = sum(p[1] * p[2] for p in parts) / W
        se = math.sqrt(sum(p[1] ** 2 * p[3] for p in parts)) / W
        z = inside / se if se > 0 else 0
        k.append((name, crude, inside, crude_z, z, len(parts), sum(p[2] * inside > 0 for p in parts), se))
    # A column that says the same as the outcome ("alive" next to "survived") leaves nothing to compare inside its groups.
    k = [m for m in k if not echo(ws, t, m[0], yexpr, w)]
    turned = [m for m in k if m[1] * m[2] < 0 and abs(m[3]) > 2.5 and abs(m[4]) > 2.5]
    gone = [m for m in k if lone and m not in turned and abs(m[2]) < 0.4 * abs(m[1]) and abs(m[3]) > 3 and abs(m[1] - m[2]) > 3 * m[7]]
    fmt = writer(r.get("show"))
    sign = 1 if k and k[0][1] * r["effect"] >= 0 else -1
    if turned:
        m = max(turned, key=lambda m: abs(m[4]))
        warn("bad", "turns-round", f"Inside the groups of {m[0]} the effect points the OTHER way: {fmt(sign * m[2])} instead of {fmt(sign * m[1])}, in {m[6]} of {m[5]} groups (Simpson's paradox). If {m[0]} came before {x_c.name}, the inside number is the right one; if {x_c.name} changes {m[0]}, it isn't. Draw it with cause")
        r["inside"] = {"column": m[0], "effect": sign * m[2]}
    elif gone:
        m = min(gone, key=lambda m: abs(m[2]))
        warn("warn", "explained-by", f"Inside the groups of {m[0]} little of the effect is left ({fmt(sign * m[2])} instead of {fmt(sign * m[1])}): {m[0]} goes with both {x_c.name} and {y_c.name}")
        r["inside"] = {"column": m[0], "effect": sign * m[2]}


def echo(ws, t, name, yexpr, w):
    a, b = ws.one(f"SELECT sum(m * s), any_value(total) FROM (SELECT count(v) m, coalesce(var_pop(v), 0) s FROM (SELECT {q(name)} g, {yexpr} v FROM {q(t.name)} {w}) WHERE g IS NOT NULL GROUP BY g), (SELECT count(v) * var_pop(v) total FROM (SELECT {yexpr} v FROM {q(t.name)} {w}))")
    return not b or a < 0.02 * b


def same_as(c, shown, ws, t):
    for (v,) in ws.rows(f"SELECT DISTINCT {'CAST(' + q(c.name) + ' AS INTEGER)' if c.type == 'BOOLEAN' else q(c.name)} FROM {q(t.name)} WHERE {q(c.name)} IS NOT NULL LIMIT 3"):
        if label(v) == shown:
            return f"{q(c.name)}::INTEGER = {v}" if c.type == "BOOLEAN" else f"CAST({q(c.name)} AS VARCHAR) = '{str(v).replace(chr(39), chr(39) * 2)}'"
    return "false"


def trends(ws, t, where, y_c, x_c, warn):
    """Two things that both grow over time correlate, whatever they are."""
    when = next((c for c in t.cols if c.time and c.name not in (x_c.name, y_c.name)), None)
    if not when:
        return
    got = ws.con.execute(f"SELECT {q(x_c.name)}::DOUBLE x, {q(y_c.name)}::DOUBLE y FROM {q(t.name)} WHERE {q(x_c.name)} IS NOT NULL AND {q(y_c.name)} IS NOT NULL AND {q(when.name)} IS NOT NULL{f' AND ({where})' if where else ''} ORDER BY {q(when.name)} LIMIT 100000").fetchnumpy() if y_c.number else None
    if not got or len(got["x"]) < 20:
        return
    x, y = np.asarray(got["x"], float), np.asarray(got["y"], float)
    lag = lambda v: float(np.corrcoef(v[:-1], v[1:])[0, 1]) if v.std() > 0 else 0
    a, b = lag(x), lag(y)
    if a > 0.5 and b > 0.5:
        dx, dy = np.diff(x), np.diff(y)
        rd = float(np.corrcoef(dx, dy)[0, 1]) if dx.std() > 0 and dy.std() > 0 else 0
        p, _ = stats.correlation(rd, len(dx))
        n = len(x) * (1 - a * b) / (1 + a * b)
        warn("bad" if p > 0.05 else "warn", "both-drift", f"Both follow their own last value over {when.name} (about {num(max(2, n), 2)} independent points, not {len(x):,}). Their changes from one row to the next correlate at {rd:.2f} ({pval(p)})" + (": nothing is left" if p > 0.05 else ""))


# ---- the verdict

def judge(r, files, args, question, outcome, by, save):
    fam, sha = family(files), short_id("+".join(f["sha256"] for f in files))
    key = short_id("|".join(map(str, (outcome, by, args.where or "", args.cluster or "", args.after or "", args.sql or "", getattr(args, "kind", "test")))))
    matters = args.matters
    warn = r["warnings"]
    c = count_try(fam, sha, key, float(r["p"]), {"question": plain(question, 160), "test": r["test"], "effect": r["effect"], "effect_name": plain(r["effect_name"], 120), "n": r["n"], "share": bool(r.get("share")),
                                               "flags": [w["code"] for w in warn if w["level"] == "bad"], "experiment": bool(args.experiment)}, save)
    if c["looks"] > 1 or (args.looks or 1) > 1:
        n = max(c["looks"], args.looks or 1)
        warn.append({"level": "warn", "code": "looked-before", "text": f"This is look {n} at a growing dataset. Stopping when it looks good finds effects that aren't there" + ("; each look counts as a try here" if c["looks"] > 1 else "") + ". Fix the size beforehand (power), or use ab, whose p stays honest"})
        if c["looks"] < n:  # looks the ledger didn't see still count
            c["holm"], c["tries"] = min(1.0, max(c["holm"], r["p"] * (c["tries"] + n - c["looks"]))), c["tries"] + n - c["looks"]
    if r.get("second") and r["p"] < 0.05 and r["second"]["p"] > 0.2 and not r.get("share"):
        warn.append({"level": "warn", "code": "a-few-values", "text": f"By ranks there is no difference ({pval(r['second']['p'])}): it hangs on a few large values"})
    worst = max((w["level"] for w in warn), key=["note", "warn", "bad"].index, default="note")
    ci, tiny = r.get("ci"), None
    if matters is not None and ci:
        tiny = -matters < ci[0] and ci[1] < matters
    fmt = writer(r.get("show"))
    if "back-to-the-middle" in [w["code"] for w in warn] and worst == "bad":
        level, state, verdict = "bad", "not shown", "Not shown: these rows were picked for being extreme, and such rows move back by themselves"
    elif worst == "bad" and r["p"] < 0.05:
        level, state, verdict = "bad", "misleading", "Don't use this number: " + next(w["text"] for w in warn if w["level"] == "bad")
    elif c["holm"] < 0.05:
        if tiny:
            level, state, verdict = "ok", "too small", f"There is a difference, but too small to matter: it is surely below {fmt(matters)}"
        else:
            level, state = "warn" if worst == "warn" else "ok", "holds"
            verdict = "It holds up" + (f", also after counting all {c['tries']} tries on this data" if c["tries"] > 1 else "") + (". It shows a link, not a cause" if not args.experiment else "") + (". Read the warnings" if worst == "warn" else "")
    elif r["p"] < 0.05:
        level, state, verdict = "warn", "suggestive", f"Not enough: {pval(r['p'])} alone, but this is one of {c['tries']} tries on this data, and with so many one like it comes by chance (corrected {pval(c['holm'])}). Confirm it on new data"
    elif tiny:
        level, state, verdict = "ok", "no effect that matters", f"No effect that matters: whatever there is, is surely below {fmt(matters)}"
    else:
        level, state = "warn", "can't tell"
        verdict = "Nothing found, which isn't the same as no effect" + (f": it could still be anywhere from {fmt(ci[0])} to {fmt(ci[1])}" if ci and np.isfinite(ci).all() else "")
    lines = [f"QUESTION  {question}", f"TEST      {r['test']}: {r['why']}" if r.get("why") else f"TEST      {r['test']}", f"EFFECT    {fmt(r['effect'])}" + (f" (95% interval {fmt(ci[0])} to {fmt(ci[1])})" if ci else "") + f", {r['effect_name']}"]
    if r.get("base") is not None and r["base"] and not r.get("share"):
        lines.append(f"          that is {pct(r['effect'] / abs(r['base']))} of {num(r['base'])}")
    if r.get("size") is not None:
        lines.append(f"SIZE      {abs(r['size']):.2f} {r['size_name']}: {'tiny' if abs(r['size']) < 0.1 else 'small' if abs(r['size']) < 0.35 else 'medium' if abs(r['size']) < 0.65 else 'large'} as such things go")
    lines.append(f"CHANCE    {pval(r['p'])}; after {c['tries']} {'try' if c['tries'] == 1 else 'tries'} on this data {pval(c['holm'])}")
    if r.get("second"):
        lines.append(f"CHECK     {r['second']['test']}: {pval(r['second']['p'])}")
    if r.get("groups"):
        lines.append("GROUPS    " + "; ".join(f"{g['name']}: n {g['n']:,}" + (f", {'share' if r.get('success') is not None else 'mean'} {pct(g['mean']) if r.get('success') is not None else num(g['mean'])}" if g["mean"] is not None else "") for g in r["groups"][:8]))
    for p in r.get("pairs", [])[:4]:
        lines.append(f"PAIR      {p['pair']}: {num(p['diff'])} ({num(p['ci'][0])} to {num(p['ci'][1])}), {pval(p['p'])} corrected")
    if r.get("n1"):
        seen = stats.smallest_seen(r["n1"], r["n2"]) * (r["se"] / (r["sd"] * math.sqrt(1 / r["n1"] + 1 / r["n2"])) if r.get("se") and r.get("sd") else 1)
        r["smallest"] = seen * r["sd"]
        lines.append(f"POWER     this data finds a difference of {fmt(r['smallest'])} or more in 8 of 10 cases")
    lines += [f"NOTE      {x}" for x in r["notes"]] + [f"{w['level'].upper():<9} {w['text']}  [{w['code']}]" for w in warn]
    nxt = {"holds": "To report it: finding add with the same arguments. Is it a cause? cause <file> --graph ...", "suggestive": "Collect new data and ask only this question", "misleading": "cause <file> --graph \"...\" to choose what to hold fixed", "not shown": "Compare with a group picked the same way and left alone",
           "can't tell": "Say what size matters with --matters, then power tells how many rows it takes", "too small": "Report the interval, not 'significant'", "no effect that matters": "Report the interval: that is a finding too"}[state]
    keep = {k: v for k, v in r.items() if k not in ("warnings", "notes")}
    return answer("test", level, verdict, lines, nxt, state=state, question=question, tries=c["tries"], p=r["p"], p_corrected=c["holm"], fdr=c["bh"], effect=r["effect"], ci=ci, warnings=warn, notes=r["notes"], result=keep, files=files, family=fam, experiment=bool(args.experiment))


def screen(ws, t, files, args):
    """Every column against the outcome, all of them counted as tries."""
    y = t.col(args.outcome)
    rows, skipped = [], []
    for c in t.cols:
        if c.name == y.name:
            continue
        d = ws.one(f"SELECT approx_count_distinct({q(c.name)}), count({q(c.name)}) FROM {q(t.name)}")
        if d[0] < 2 or (c.type == "VARCHAR" and (d[0] > 50 or d[0] > 0.3 * d[1])) or c.time or (OWNER.search(c.name) and d[0] > 50) or re.search(r"(^|_)id$", c.name, re.I):
            skipped.append(c.name)
            continue
        try:
            rows.append((c.name, one(ws, t, files, args, y.name, c.name)))
        except Trouble as e:
            skipped.append(f"{c.name} ({e})"[:80])
    if not rows:
        raise Trouble("No column to try")
    from .records import tries
    # The last one counted all tries; judge every one against that same number.
    fam = family(files)
    last, shas = tries(fam)
    ps = [r["p"] for _, r in rows]
    others = [v["p"] for v in last.values()] if not args.no_record else ps
    extra = sum(len(v) - 1 for v in shas.values()) if not args.no_record else 0
    rest = list(others)
    for p in ps:  # own ones first, then whatever else the ledger holds
        if p in rest:
            rest.remove(p)
    everything = [*ps, *rest, *[1.0] * extra]
    holm, bh = stats.holm(everything)[:len(ps)], stats.bh(everything)[:len(ps)]
    order = np.argsort(ps)
    lines = [f"{y.name} against {len(rows)} columns; {len(everything)} tries on this data so far", "", "COLUMN | EFFECT | P | CORRECTED | SAYS"]
    out = []
    for i in order:
        name, r = rows[i]
        bad = next((w["code"] for w in r["warnings"] if w["level"] == "bad"), None)
        state = "misleading: " + bad if bad and ps[i] < 0.05 else "holds" if holm[i] < 0.05 else "maybe, confirm on new data" if bh[i] < 0.1 else "nothing"
        out.append({"column": name, "effect": r["effect"], "effect_name": r["result"]["effect_name"], "p": ps[i], "p_corrected": float(holm[i]), "fdr": float(bh[i]), "state": state.split(":")[0], "warnings": [w["code"] for w in r["warnings"]]})
        if len(lines) < 3 + args.most:
            lines.append(f"{plain(name, 30)} | {writer(r['result'].get('show') or 'three')(r['effect'])} {r['result']['effect_name'][:60]} | {ps[i]:.2g} | {holm[i]:.2g} | {state}")
    held, raw = sum(o["state"] == "holds" for o in out), sum(p < 0.05 for p in ps)
    if skipped:
        lines += ["", f"Not tried: {plain(', '.join(skipped), 200)}"]
    return answer("test", "ok" if held else "warn", f"{held} of {len(rows)} hold up. {raw} would have looked 'significant' without counting the tries" + (f", about {num(0.05 * len(rows), 2)} do by chance alone" if len(rows) >= 10 else ""), lines, "Look at those that hold one by one, with test --by" if held else "Don't report the best one of many. New data, one question", screen=out, tries=len(everything), files=files)


# ---- A/B tests

def ab(args):
    """An experiment: is the split right, one row per unit, less noise by CUPED, and a p that survives looking early."""
    with Workspace(args.files, tables=[args.table] if args.table and not args.sql else None) as ws:
        t = ws.derive(args.sql) if args.sql else ws.table(args.table)
        files = ws.hashes()
        v_c, m_c, u_c, p_c = t.col(args.variant), t.col(args.metric), t.col(args.unit) if args.unit else None, t.col(args.pre) if args.pre else None
        if not m_c.number and m_c.type != "BOOLEAN" and not args.success:
            raise Trouble(f"{m_c.name} is text. Say which value counts with --success")
        metric = f"({same_as(m_c, args.success, ws, t)})::INT" if args.success else q(m_c.name)
        cond = f"WHERE {q(v_c.name)} IS NOT NULL" + (f" AND ({args.where})" if args.where else "")
        if args.where:
            check_select(ws.con, f"SELECT 1 FROM {q(t.name)} WHERE ({args.where})")
        warn, notes, units, rows = [], [], None, ws.one(f"SELECT count(*) FROM {q(t.name)} {cond}")[0]
        say = lambda level, code, text: warn.append({"level": level, "code": code, "text": plain(text, 300)})
        if u_c:
            units, both = ws.one(f"SELECT count(*), count(*) FILTER (k > 1) FROM (SELECT count(DISTINCT {q(v_c.name)}) k FROM {q(t.name)} {cond} AND {q(u_c.name)} IS NOT NULL GROUP BY {q(u_c.name)})")
            if both:
                say("bad" if both > 0.01 * units else "warn", "in-both", f"{both:,} of {units:,} {u_c.name} saw both variants. They are left out, but the split is leaking")
            how = args.per or ("max" if ws.one(f"SELECT count(DISTINCT {metric}) FROM {q(t.name)}")[0] <= 2 else "sum")
            src = f"(SELECT any_value({q(v_c.name)}) v, {how}({metric})::DOUBLE m{f', any_value({q(p_c.name)})::DOUBLE pre' if p_c else ''} FROM {q(t.name)} {cond} AND {q(u_c.name)} IS NOT NULL GROUP BY {q(u_c.name)} HAVING count(DISTINCT {q(v_c.name)}) = 1)"
            notes.append(f"{rows:,} rows became {units - both:,} {u_c.name} ({how} of {m_c.name} for each)")
        else:
            src = f"(SELECT {q(v_c.name)} v, {metric}::DOUBLE m{f', {q(p_c.name)}::DOUBLE pre' if p_c else ''} FROM {q(t.name)} {cond})"
            owner = next((c.name for c in t.cols if OWNER.search(c.name.strip()) and c.name not in (v_c.name, m_c.name)), None)
            if owner:
                k = ws.one(f"SELECT count(DISTINCT {q(owner)}) FROM {q(t.name)} {cond}")[0]
                if k < 0.98 * rows:
                    say("bad", "rows-not-independent", f"{rows:,} rows, but only {k:,} different {owner}. Say --unit {owner}")
        holes = ws.one(f"SELECT count(*) FILTER (m IS NULL), count(*) FROM {src}")
        if holes[0]:
            by = ws.rows(f"SELECT avg((m IS NULL)::INT) FROM {src} GROUP BY v")
            say("bad" if max(b[0] for b in by) - min(b[0] for b in by) > 0.02 else "warn", "metric-empty", f"{m_c.name} is empty for {holes[0]:,} units, which fall out of the comparison but not out of the split")
        sizes = dict(ws.rows(f"SELECT CAST(v AS VARCHAR), count(*) FROM {src} GROUP BY 1 ORDER BY 1"))
        if len(sizes) != 2:
            raise Trouble(f"{v_c.name} has {len(sizes)} values ({', '.join(plain(s, 20) for s in list(sizes)[:6])}). Two are compared at a time: --where \"{v_c.name} IN ('A', 'B')\"")
        names = list(sizes)
        control = args.control or next((n for n in names if re.search(r"control|^a$|^0$|false|old|baseline", n, re.I)), names[0])
        if control not in names:
            raise Trouble(f"--control must be one of {', '.join(names)}")
        treat = next(n for n in names if n != control)
        want = [float(x) for x in re.split(r"[/:]", args.expected)]
        if len(want) != 2 or min(want) <= 0:
            raise Trouble("--expected is control/treatment, such as 50/50")
        n0, n1 = sizes[control], sizes[treat]
        srm = float(st.chisquare([n0, n1], [(n0 + n1) * w / sum(want) for w in want]).pvalue)
        if srm < 0.001:
            say("bad", "wrong-split", f"The split is {n0:,} to {n1:,}, and {args.expected} was meant ({pval(srm)}). Somebody is missing on one side, so the groups can't be compared. Find the bug first")
        got = ws.con.execute(f"SELECT CAST(v AS VARCHAR) v, m{', pre' if p_c else ''} FROM {src} WHERE m IS NOT NULL").fetchnumpy()
        full = lambda a: np.ma.filled(np.ma.asarray(a, dtype=float), np.nan)
        g, m = np.asarray(got["v"]) == treat, full(got["m"])
        if min(g.sum(), (~g).sum()) < 10:
            raise Trouble("Fewer than 10 units in a variant")
        plain_ = stats.welch(m[~g], m[g])
        used, cut = m, 0.0
        if p_c:
            pre = full(got["pre"])
            hole = np.isnan(pre)
            pre = np.where(hole, np.nanmean(pre), pre)
            shift = stats.welch(pre[~g], pre[g])
            if shift["p"] < 0.001:
                say("bad", "different-before", f"The groups already differed in {p_c.name} before the start ({pval(shift['p'])}): the split wasn't random, or {p_c.name} was measured too late")
            res = lambda i: (pre[i] - pre[i].mean(), m[i] - m[i].mean())
            (a0, b0), (a1, b1) = res(~g), res(g)
            theta = (a0 @ b0 + a1 @ b1) / max(a0 @ a0 + a1 @ a1, 1e-12)  # inside each group, so the effect itself doesn't leak in
            used = m - theta * (pre - pre.mean())
        w = stats.welch(used[~g], used[g])
        if p_c:
            cut = 1 - (w["se"] / plain_["se"]) ** 2 if plain_["se"] else 0
            notes.append(f"CUPED with {p_c.name} took {pct(max(0, cut))} of the noise away" + ("" if cut > 0.02 else ": it doesn't help here"))
        base = float(m[~g].mean())
        sd = float(m.std()) or 1.0
        mde = args.matters if args.matters is not None else 0.1 * sd
        live = stats.always_valid(w["diff"], w["se"], mde)
        early = bool(args.running)
        yesno = set(np.unique(m)) <= {0.0, 1.0}
        r = {"warnings": warn, "notes": notes, "n": int(len(m)), "test": "always-valid sequential test" if early else "Welch's t-test" + (" after CUPED" if p_c else ""), "why": "the experiment is still running, so p allows for looking every day" if early else "an experiment with a fixed end",
             "p": live if early else w["p"], "effect": w["diff"], "ci": w["ci"], "effect_name": f"difference in {'share' if yesno else 'mean'} of {m_c.name}, {plain(treat, 24)} minus {plain(control, 24)}", "share": yesno, "show": "points" if yesno else None, "sd": sd, "base": base, "size": w["diff"] / sd, "size_ci": None, "size_name": "standard deviations", "se": w["se"], "n1": n0, "n2": n1,
             "groups": [{"name": plain(control, 24), "n": n0, "mean": base}, {"name": plain(treat, 24), "n": n1, "mean": float(m[g].mean())}], "srm_p": srm, "cuped": cut, "lift": w["diff"] / base if base else None, "always_valid_p": live, "without_cuped": {"effect": plain_["diff"], "ci": plain_["ci"]}}
        if yesno:
            r["success"] = "1"
        args.experiment, args.after, args.cluster, args.first, args.kind = True, None, args.unit, None, "ab"
        args.looks = 1 if early else args.looks
        out = judge(r, files, args, f"{m_c.name} by {v_c.name}, experiment" + (f", where {args.where}" if args.where else ""), m_c.name, v_c.name, not args.no_record)
        broken = any(x["code"] in ("wrong-split", "different-before") for x in warn) or any(x["level"] == "bad" for x in warn)
        if broken:
            out.update(level="bad", state="invalid", verdict="The experiment is broken, so its numbers mean nothing yet: " + next(x["text"] for x in warn if x["level"] == "bad"), next="Repair the split or the logging and run it again")
        if r["lift"] is not None and yesno:  # a mean has this line already
            out["lines"].insert(3, f"          that is {'+' if r['lift'] >= 0 else ''}{pct(r['lift']) if r['lift'] >= 0 else '-' + pct(-r['lift'])} on {pct(base) if yesno else num(base)}")
        out["lines"].insert(1, f"SPLIT     {n0:,} to {n1:,}, {args.expected} meant: {'fine' if srm >= 0.001 else 'BROKEN'} ({pval(srm)})")
        out["tool"] = "ab"
        return out


def power(args):
    if args.base is not None:
        if args.change is None or not 0 < args.base < 1 or not 0 < args.base + args.change < 1:
            raise Trouble("For shares: --base 0.05 --change 0.01, both between 0 and 1")
        n = stats.rows_needed_shares(args.base, args.base + args.change, args.power)
        what = f"from {pct(args.base)} to {pct(args.base + args.change)}"
    else:
        if not args.change or not args.sd or args.sd <= 0:
            raise Trouble("For means: --change <difference that matters> --sd <standard deviation>. For shares: --base <share now> --change <difference>")
        n = stats.rows_needed(abs(args.change) / args.sd, args.power)
        what = f"a difference of {num(args.change)} with a standard deviation of {num(args.sd)}"
    if args.icc:
        n = math.ceil(n * (1 + (args.rows_each - 1) * args.icc))
    lines = [f"To see {what} in {pct(args.power)} of cases: {n:,} rows in each of two groups"]
    if args.per_day:
        lines.append(f"At {num(args.per_day)} a day for both together: {math.ceil(2 * n / args.per_day):,} days. Run whole weeks")
    return answer("power", "ok", f"{n:,} in each group, {2 * n:,} in all", lines, "Write the number down before you start, and look at the result once", each=n, all=2 * n)
