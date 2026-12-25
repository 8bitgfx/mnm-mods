"""Does the test set, or a column, already know the answer? Finds what makes a model look better than it will be."""
import re
import numpy as np
from scipy import stats as st
from scipy.spatial import cKDTree
from . import look
from .common import Trouble, answer, pct, plain, short_id
from .files import Workspace, q
from .testing import OWNER

LATER = re.compile(r"clos(ed|ing)|resol|outcome|result|refund|cancel|churn|paid_?(at|date)|final|ended|discharg|death|won|lost|settled|charged_?off|recover|last_?(pay|seen|login)|_after|post_", re.I)
ROWS = 200_000


def main(args):
    files = [*args.files, *([args.test] if args.test else [])]
    with Workspace(files, tables=None) as ws:
        if args.test:
            if len(ws.tables) != 2:
                raise Trouble("Give one training file and one --test file with one table each")
            tr, te = ws.tables
            cols = [c for c in tr.cols if c.name in {x.name for x in te.cols}]
            if not cols:
                raise Trouble("The two files have no column in common")
            odd = [c.name for c in cols if c.type != te.col(c.name).type]
            pick = lambda t, s: f"SELECT {s} AS _part, " + ", ".join(f"CAST({q(c.name)} AS VARCHAR) AS {q(c.name)}" if c.name in odd else q(c.name) for c in cols) + f" FROM {q(t.name)}"
            t = ws.derive(f"{pick(tr, 0)} UNION ALL {pick(te, 1)}", "sides")
        elif args.split:
            src = ws.table(args.table)
            s = src.col(args.split)
            values = [v[0] for v in ws.rows(f"SELECT CAST({q(s.name)} AS VARCHAR) v FROM {q(src.name)} WHERE {q(s.name)} IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC LIMIT 10")]
            held = args.held or next((v for v in values if re.fullmatch(r"test(ing)?|holdout|1|true", v, re.I)), None)
            if held not in values or len(values) < 2:
                raise Trouble(f"Which value of {s.name} is the test set? --held one of {', '.join(plain(v, 20) for v in values)}")
            t = ws.derive(f"SELECT (CAST({q(s.name)} AS VARCHAR) = '{held.replace(chr(39), chr(39) * 2)}')::INT AS _part, * EXCLUDE ({q(s.name)}) FROM {q(src.name)} WHERE {q(s.name)} IS NOT NULL", "sides")
        else:
            src = ws.table(args.table)
            t = ws.derive(f"SELECT 0 AS _part, * FROM {q(src.name)}", "sides")
        two = bool(args.test or args.split)
        target = t.col(args.target).name if args.target else None
        found = []

        def say(level, code, text, **more):
            found.append({"level": level, "code": code, "text": plain(text, 300), **more})
        s = look.Seen(t)
        look.basics(ws, t, s)
        n = dict(ws.rows("SELECT _part, count(*) FROM sides GROUP BY 1"))
        ids = [c.name for c in t.cols if c.name not in ("_part", target) and is_id(ws, t, c, s)]
        groups = [t.col(args.group).name] if args.group else [c.name for c in t.cols if c.name not in ids and c.name not in ("_part", target) and OWNER.search(c.name.strip()) and s.stats[c.name]["different"] >= 8]
        feats = [c for c in t.cols if c.name not in ("_part", target, *ids)]
        if two:
            if not n.get(0) or not n.get(1):
                raise Trouble("One side of the split is empty")
            same_rows(ws, t, s, feats, target, n, say)
            near_rows(ws, t, s, [c for c in feats if c.name not in groups], target, n, say)
            for g in groups:
                sameness(ws, g, n, say, asked=bool(args.group), target=target, t=t, s=s)
            overlap_time(ws, t, args, say)
        if target:
            proxies(ws, t, s, target, feats, groups, say, args)
            for i in ids:
                order_tells(ws, t, i, target, say)
        if args.time:
            future(ws, t, args.time, target, say)
        for c in feats:
            if c.name != args.time and LATER.search(c.name) and not any(f.get("column") == c.name for f in found):
                say("warn", "name-from-later", f"{c.name} sounds like something known only afterwards. Is it there at the moment you predict?", column=c.name)
        if ids:
            say("note", "id-column", f"Labels, not features: {', '.join(ids[:6])}. Leave them out of the model")
        found.sort(key=lambda f: -{"bad": 2, "warn": 1, "note": 0}[f["level"]])
        level = next((l for l in ("bad", "warn") if any(f["level"] == l for f in found)), "ok")
        lines = [f"{'Train ' + format(n.get(0, 0), ',') + ' rows, test ' + format(n.get(1, 0), ',') + ' rows' if two else format(t.rows, ',') + ' rows, no split given'}, {len(feats)} columns looked at" + (f", target {target}" if target else ", no --target given: columns weren't held against it")]
        lines += [f"{f['level'].upper():<5}{f['text']}  [{f['code']}]" for f in found]
        bad = sum(f["level"] == "bad" for f in found)
        verdict = f"Leaks: {bad} way(s) for the model to know the answer. A score on this split means nothing" if bad else "Perhaps: check what is listed before you believe a score" if level == "warn" else "No leak found. That rules out the usual ones, not all of them"
        nxt = {"bad": "Split again by group and time, drop the columns named above, and train again", "warn": "Settle each question above", "ok": "Report the score with this check"}[level]
        return answer("leak", level, verdict, lines, nxt, findings=found, files=ws.hashes(), id=short_id(str(files)), state={"bad": "leaks", "warn": "perhaps", "ok": "clean"}[level], question="does the split leak?", effect=None, p=None, warnings=[])


def is_id(ws, t, c, s):
    st_ = s.stats[c.name]
    if c.type in ("DOUBLE", "BOOLEAN") or c.time or not st_["filled"] or st_["different"] < 0.85 * st_["filled"]:
        return False
    if not (look.ID.search(c.name) or c.number and re.search(r"index|row|unnamed|column_1$|^n$", c.name, re.I)):
        return False
    exact = ws.one(f"SELECT count(DISTINCT {q(c.name)}) FROM sides")[0]
    return exact >= 0.9 * st_["filled"]


def same_rows(ws, t, s, feats, target, n, say):
    """Exact copies on both sides. With few, coarse columns copies are normal, so they are held against how often rows repeat inside the training set."""
    if not feats:
        return
    use = [c.name for c in feats] + ([target] if target else [])
    h = f"hash({', '.join(map(q, use))})"
    both, own = ws.one(f"WITH a AS (SELECT {h} h, count(*) n FROM sides WHERE _part = 0 GROUP BY 1), b AS (SELECT {h} h FROM sides WHERE _part = 1) SELECT (SELECT count(*) FROM b WHERE h IN (SELECT h FROM a)), (SELECT coalesce(sum(n) FILTER (n > 1), 0) FROM a)")
    if not both:
        return
    share, usual = both / n[1], float(own) / n[0]
    room = np.prod([min(1e6, max(1, s.stats[c]["different"])) for c in use])
    coarse = room < 100 * sum(n.values())
    if coarse:
        say("note", "same-rows", f"{both:,} test rows ({pct(share)}) equal a training row, but the columns are so coarse that this happens by itself ({pct(usual)} repeat inside the training set)")
    else:
        say("bad" if share > 0.001 else "warn", "same-rows", f"{both:,} test rows ({pct(share)}) are in the training set as well, all values equal")
    if target:
        f = f"hash({', '.join(q(c.name) for c in feats)})"
        torn = ws.one(f"SELECT count(*) FROM (SELECT 1 FROM sides GROUP BY {f} HAVING count(DISTINCT {q(target)}) > 1)")[0]
        if torn and not coarse:
            say("warn", "torn-labels", f"{torn:,} group(s) of equal rows have different targets: wrong labels, or the target can't be told from these columns")


def near_rows(ws, t, s, feats, target, n, say):
    nums = [c for c in feats if c.number and s.stats[c.name]["different"] > 20][:30]
    texts = [c for c in feats if c.type == "VARCHAR" and s.stats[c.name]["different"] > 0.3 * s.stats[c.name]["filled"] and s.stats[c.name]["filled"] > 20]
    for c in texts[:4]:
        length = ws.one(f"SELECT avg(length({q(c.name)})) FROM sides")[0]
        if length and length >= 20:
            near_text(ws, c, n, say)
    if len(nums) < 3:
        return
    get = lambda part, most: np.column_stack([np.ma.filled(np.ma.asarray(v, float), np.nan) for v in ws.con.execute(f"SELECT {', '.join(f'{q(c.name)}::DOUBLE AS c{i}' for i, c in enumerate(nums))} FROM sides WHERE _part = {part} USING SAMPLE reservoir({most} ROWS) REPEATABLE (3)").fetchnumpy().values()])
    a, b = get(0, ROWS), get(1, 5000)
    a, b = a[np.isfinite(a).all(axis=1)], b[np.isfinite(b).all(axis=1)]
    if len(a) < 50 or len(b) < 10:
        return
    mid, sd = np.median(a, axis=0), a.std(axis=0)
    a, b = (a - mid) / np.where(sd > 0, sd, 1), (b - mid) / np.where(sd > 0, sd, 1)
    tree = cKDTree(a)
    rng = np.random.default_rng(5)
    own = tree.query(a[rng.choice(len(a), min(3000, len(a)), replace=False)], k=2)[0][:, 1]
    d = tree.query(b, k=1)[0]
    cut = 0.05 * np.median(own)  # twenty times closer than neighbours usually are
    close, normal = (d < cut) & (d > 1e-12), np.mean((own < cut) & (own > 1e-12))
    if close.sum() >= 3 and close.mean() > 0.002 and close.mean() > 3 * normal + 0.002 or (close.mean() > 0.02 and close.sum() >= 3):
        say("bad" if close.mean() > 0.01 else "warn", "nearly-same-rows", f"About {pct(close.mean())} of the test rows are nearly a training row (at least 20 times closer than neighbours usually are): copies with small changes, or augmented data split after augmenting")


def near_text(ws, c, n, say):
    """Texts that share most of their words' pieces, by MinHash with bands, then checked for real."""
    a = [r[0] for r in ws.rows(f"SELECT {q(c.name)} FROM sides WHERE _part = 0 AND {q(c.name)} IS NOT NULL USING SAMPLE reservoir(40000 ROWS) REPEATABLE (3)")]
    b = [r[0] for r in ws.rows(f"SELECT {q(c.name)} FROM sides WHERE _part = 1 AND {q(c.name)} IS NOT NULL USING SAMPLE reservoir(4000 ROWS) REPEATABLE (3)")]
    norm = lambda x: re.sub(r"\W+", " ", x.lower()).strip()[:2000]
    A, B = [norm(x) for x in a], [norm(x) for x in b]
    exact = set(a)
    rng = np.random.default_rng(6)
    mul, add = rng.integers(1, 2**31 - 1, 48, dtype=np.uint64) | np.uint64(1), rng.integers(0, 2**31 - 1, 48, dtype=np.uint64)

    def pieces(x):
        w = x.split()
        return {" ".join(w[i:i + 3]) for i in range(max(1, len(w) - 2))}

    def sign(x):
        import zlib
        h = np.fromiter((zlib.crc32(p.encode()) for p in pieces(x)), np.uint64)
        return ((h[:, None] * mul + add) % np.uint64(4294967311)).min(axis=0)
    book = {}
    for i, x in enumerate(A):
        if x:
            m = sign(x)
            for k in range(16):
                book.setdefault((k, m[3 * k:3 * k + 3].tobytes()), []).append(i)
    near = 0
    for raw, x in zip(b, B):
        if not x or raw in exact:
            continue
        m, px, hits = sign(x), pieces(x), set()
        for k in range(16):
            hits.update(book.get((k, m[3 * k:3 * k + 3].tobytes()), [])[:20])
        near += any(len(px & pieces(A[i])) >= 0.7 * len(px | pieces(A[i])) for i in list(hits)[:60])
    same = sum(x in exact for x in b)
    if same > 0.01 * len(b) and same >= 3:
        say("bad", "same-text", f"{c.name}: {pct(same / len(b))} of the test texts are word for word in the training set")
    if near > 0.01 * len(b) and near >= 3:
        say("bad", "nearly-same-text", f"{c.name}: {pct(near / len(b))} of the test texts are nearly a training text (70% or more of it the same)")


def sameness(ws, g, n, say, asked, target, t, s):
    shared, of, rows = ws.one(f"WITH a AS (SELECT DISTINCT {q(g)} g FROM sides WHERE _part = 0), b AS (SELECT {q(g)} g, count(*) n FROM sides WHERE _part = 1 AND {q(g)} IS NOT NULL GROUP BY 1) SELECT count(*) FILTER (g IN (SELECT g FROM a WHERE g IS NOT NULL)), count(*), coalesce(sum(n) FILTER (g IN (SELECT g FROM a WHERE g IS NOT NULL)), 0) FROM b")
    size = s.stats[g]["filled"] / max(1, s.stats[g]["different"])
    if not shared or size < 1.2:
        return
    broad = s.stats[g]["different"] < 100 and not asked and size > 30  # every shop is on both sides, and will be in real life
    say("note" if broad else "bad", "shared-groups", f"{shared:,} of {of:,} {g} in the test set are also in the training set ({pct(int(rows) / n[1])} of the test rows)" + (". Fine if the model will only see known ones" if broad else ": the model can recognise them. Split by " + g))


def overlap_time(ws, t, args, say):
    when = t.col(args.time) if args.time else next((c for c in t.cols if c.time), None)
    if not when:
        return
    k = q(when.name)
    end, start, late = ws.one(f"SELECT max({k}) FILTER (_part = 0), min({k}) FILTER (_part = 1), count(*) FILTER (_part = 0 AND {k} >= (SELECT min({k}) FROM sides WHERE _part = 1)) FROM sides")
    if end is None or start is None or end < start:
        return
    total = ws.one("SELECT count(*) FROM sides WHERE _part = 0")[0]
    if late / total > 0.01:
        say("bad" if args.time else "warn", "time-overlap", f"{pct(late / total)} of the training rows are from after the test set starts ({str(start)[:10]}): the model learns from the future of its exam." + ("" if args.time else " Fine only if time plays no part"))


def proxies(ws, t, s, target, feats, groups, say, args):
    """How well does one column alone tell the target? Learnt on one half, measured on the other, so a label can't pass as knowledge."""
    y_c = t.col(target)
    rows = ws.con.execute(f"SELECT {', '.join([f'{q(target)} AS y'] + [(f'epoch({q(c.name)})' if c.time else f'{q(c.name)}::INT' if c.type == 'BOOLEAN' else q(c.name)) + f' AS c{i}' for i, c in enumerate(feats)])} FROM sides WHERE {q(target)} IS NOT NULL AND _part = 0 USING SAMPLE reservoir({ROWS} ROWS) REPEATABLE (4)").fetchnumpy()
    y = np.ma.getdata(rows["y"])
    kinds = len(np.unique(y.astype(str) if y.dtype.kind == "O" else y))
    if len(y) < 40 or kinds < 2:
        return
    binary = kinds == 2
    if not binary and not y_c.number:
        return say("note", "many-classes", f"{target} has {kinds} classes; columns were not held against it one by one. Make it yes or no with a query for that")
    Y = (y == np.unique(y.astype(str) if y.dtype.kind == "O" else y)[-1]).astype(float) if binary and y.dtype.kind not in "O" else (y.astype(str) == np.unique(y.astype(str))[-1]).astype(float) if binary else y.astype(float)
    half = np.random.default_rng(9).random(len(Y)) < 0.5
    scores = []
    for i, c in enumerate(feats):
        v = np.ma.asarray(rows[f"c{i}"])
        hole = np.ma.getmaskarray(v) | (np.isnan(np.ma.getdata(v).astype(float)) if v.dtype.kind == "f" else False)
        raw = np.ma.getdata(v)
        if 0.01 < hole.mean() < 0.99:
            e = power(hole.astype(float), Y, binary)
            if e > (0.95 if binary else 0.85):
                say("bad", "gaps-tell", f"Whether {c.name} is empty gives {target} away ({how(e, binary)}): it is filled in afterwards", column=c.name)
                continue
        if (~hole).sum() < 40:
            continue
        if raw.dtype.kind == "O" or c.type == "VARCHAR":
            if s.stats[c.name]["different"] > 0.5 * s.stats[c.name]["filled"]:
                continue
            u, code = np.unique(np.where(hole, "\0", raw).astype(str), return_inverse=True)
            tot, cnt = np.bincount(code[half], Y[half], len(u)), np.bincount(code[half], minlength=len(u))
            x = ((tot + Y.mean() * 2) / (cnt + 2))[code]
            e = power(x[~half], Y[~half], binary)
        else:
            x = raw.astype(float)
            ok = ~hole & np.isfinite(x)
            e = power(x[ok], Y[ok], binary)
            if not binary and len(np.unique(x[ok][:5000])) > 20:
                # a bend counts too: means in 50 slices, learnt on one half
                edges = np.unique(np.quantile(x[ok & half], np.linspace(0, 1, 51)[1:-1]))
                b = np.digitize(x, edges)
                m = np.bincount(b[ok & half], Y[ok & half], len(edges) + 1) / np.maximum(1, np.bincount(b[ok & half], minlength=len(edges) + 1))
                e = max(e, power(m[b][ok & ~half], Y[ok & ~half], False))
        scores.append((e, c.name))
    scores.sort(reverse=True)
    rest = [e for e, _ in scores]
    for i, (e, name) in enumerate(scores[:5]):
        lone = e - (np.median(rest) if len(rest) > 2 else 0.5 if binary else 0)
        if e > (0.985 if binary else 0.98):
            say("bad", "tells-the-target", f"{name} alone gives {target} away ({how(e, binary)}): it is the target in another form, or was written down after it", column=name, score=e)
        elif e > (0.93 if binary else 0.9) and lone > 0.2:
            say("warn", "suspiciously-good", f"{name} alone is very good at {target} ({how(e, binary)}). Too good? Check when it is written down", column=name, score=e)


def power(x, y, binary):
    if x.std() == 0 or y.std() == 0:
        return 0.5 if binary else 0.0
    if binary:
        r = st.rankdata(x)
        n1 = y.sum()
        a = (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * (len(y) - n1))
        return float(max(a, 1 - a))
    return float(max(np.corrcoef(x, y)[0, 1] ** 2, np.corrcoef(st.rankdata(x), st.rankdata(y))[0, 1] ** 2))


def how(e, binary):
    return f"AUC {e:.3f}" if binary else f"explains {pct(e)} of it"


def order_tells(ws, t, name, target, say):
    """An id that grows with the target: the file was sorted, or one class was added later."""
    c = t.col(name)
    if not c.number:
        return
    got = ws.con.execute(f"SELECT {q(name)}::DOUBLE x, CAST({q(target)} AS VARCHAR) y FROM sides WHERE {q(name)} IS NOT NULL AND {q(target)} IS NOT NULL USING SAMPLE reservoir({ROWS} ROWS) REPEATABLE (4)").fetchnumpy()
    y = np.asarray(got["y"]).astype(str)
    u = np.unique(y)
    if len(u) == 2 and len(y) > 40:
        e = power(np.asarray(got["x"]), (y == u[1]).astype(float), True)
        if e > 0.65:
            say("bad" if e > 0.8 else "warn", "order-tells", f"{name}, only a label, tells {target} (AUC {e:.2f}): the rows were sorted or collected class by class. Never give it to a model", column=name)


def future(ws, t, moment, target, say):
    m = t.col(moment)
    if not m.time:
        raise Trouble(f"{m.name} isn't a date or time here ({m.type})")
    for c in t.cols:
        if c.time and c.name not in (m.name, target):
            late, n = ws.one(f"SELECT count(*) FILTER ({q(c.name)} > {q(m.name)}), count(*) FROM sides WHERE {q(c.name)} IS NOT NULL AND {q(m.name)} IS NOT NULL")
            if n and late > 0.01 * n:
                say("bad", "from-the-future", f"{c.name} is later than {m.name} in {pct(late / n)} of the rows: it isn't known yet when you predict", column=c.name)


