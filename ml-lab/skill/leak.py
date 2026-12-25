# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.3.5", "pillow==12.0.0", "pyarrow==22.0.0"]
# ///
"""Does the test set tell the truth? Looks for test data in the training data, and for a pipeline that knows the answers.

  leak.py data --train train.csv --test test.csv [--label y] [--group patient] [--time date] [--ignore id,name]
      Tables (csv, tsv, jsonl, parquet, npz with x and y), lines of text (txt), or folders of pictures or other files.
  leak.py shuffled --metric val_acc --chance 0.1 [--runs 3] [--goal max] -- python train.py --shuffle-labels {shuffle} --seed {seed}
      Trains with shuffled TRAINING labels. {shuffle} becomes 1. A score over chance then means that answers leak.
  leak.py selftest

Options for all: --json, --evidence <project>. Exit codes: 0 clean, 2 a leak or a doubt, 1 it couldn't look.
"""
import argparse, csv, hashlib, json, math, os, re, subprocess, sys

import numpy as np

PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff")
MOST = 2_000_000


def finding(id_, level, text, evidence="", fix=""):
    return {"id": id_, "level": level, "text": text, "evidence": evidence, "fix": fix}


# ---- reading

def read(path):
    """{ kind: "table", columns: {name: list} } or { kind: "files", paths: [...] }"""
    if os.path.isdir(path):
        files = sorted(os.path.join(d, f) for d, _, fs in os.walk(path) for f in fs if not f.startswith("."))
        return {"kind": "files", "paths": files[:MOST], "root": path}
    end = os.path.splitext(path)[1].lower()
    if not os.path.isfile(path):
        raise SystemExit(f"There is no {path}")
    if end in (".csv", ".tsv"):
        csv.field_size_limit(10_000_000)
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
            rows = csv.reader(f, delimiter="\t" if end == ".tsv" else ",")
            head = next(rows, None)
            if not head:
                raise SystemExit(f"{path} is empty")
            data = [r for _, r in zip(range(MOST), rows) if r]
        return {"kind": "table", "columns": {h: [r[i] if i < len(r) else "" for r in data] for i, h in enumerate(head)}}
    if end in (".jsonl", ".ndjson", ".json"):
        with open(path, encoding="utf-8") as f:
            rows = json.load(f) if end == ".json" else [json.loads(line) for _, line in zip(range(MOST), f) if line.strip()]
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            raise SystemExit(f"{path} has to be a list of objects")
        names = list(dict.fromkeys(k for r in rows for k in r))
        return {"kind": "table", "columns": {n: [flat(r.get(n)) for r in rows] for n in names}}
    if end == ".parquet":
        import pyarrow.parquet as pq
        t = pq.read_table(path)
        return {"kind": "table", "columns": {n: [flat(v) for v in t.column(n).to_pylist()[:MOST]] for n in t.column_names}}
    if end == ".npz":
        z = np.load(path, allow_pickle=False)
        out = {}
        for n in z.files:
            a = z[n]
            if a.ndim > 1:
                a = a.reshape(len(a), -1)
                out.update({f"{n}[{i}]": a[:, i] for i in range(a.shape[1])})
            else:
                out[n] = a
        return {"kind": "table", "columns": out}
    if end == ".txt":
        with open(path, encoding="utf-8", errors="replace") as f:
            return {"kind": "table", "columns": {"text": [line.strip() for _, line in zip(range(MOST), f) if line.strip()]}}
    raise SystemExit(f"{path}: this tool reads csv, tsv, json, jsonl, parquet, npz, txt and folders")


def flat(v):
    return "" if v is None else v if isinstance(v, (str, int, float)) else json.dumps(v, sort_keys=True, default=str)


def numbers(values):
    """As floats, or None when it isn't a column of numbers. Empty ones are nan."""
    if isinstance(values, np.ndarray) and values.dtype.kind in "fiub":
        return values.astype(float)
    out, bad = np.empty(len(values)), 0
    for i, v in enumerate(values):
        try:
            out[i] = float(v)
        except (TypeError, ValueError):
            out[i] = np.nan
            bad += str(v).strip().lower() not in ("", "nan", "na", "null", "none")
            if bad:
                return None
    return out if np.isfinite(out).any() else None


def keys(columns, names):
    cols = []
    for n in names:
        x = numbers(columns[n])
        # The same number may be written as 1, 1.0 or 1.00; text without its spaces and capitals.
        cols.append([f"{v:.9g}" for v in x] if x is not None else [re.sub(r"\s+", " ", str(v)).strip().lower() for v in columns[n]])
    return [hashlib.md5("\x1f".join(r).encode()).digest() for r in zip(*cols)]


# ---- near duplicates

def shingles(text):
    w = re.findall(r"\w+", text.lower())
    return {" ".join(w[i:i + 3]) for i in range(max(1, len(w) - 2))} if len(w) >= 5 else set()


def near_text(train, test, least=0.7):
    """Test rows whose text shares at least `least` of its three-word pieces with one training text. Candidates by MinHash, then counted exactly."""
    bands, rows = 32, 3
    rng = np.random.default_rng(0)
    prime = (1 << 31) - 1
    a, b = rng.integers(1, prime, bands * rows, dtype=np.uint64), rng.integers(0, prime, bands * rows, dtype=np.uint64)

    def sign(s):
        h = np.array([int.from_bytes(hashlib.blake2b(x.encode(), digest_size=4).digest(), "big") % prime for x in s], dtype=np.uint64)
        m = ((h[:, None] * a + b) % prime).min(0).reshape(bands, rows)
        return [(i, m[i].tobytes()) for i in range(bands)]
    table, sets = {}, [shingles(t) for t in train]
    for i, s in enumerate(sets):
        for k in sign(s) if s else ():
            table.setdefault(k, []).append(i)
    hits = []
    for j, t in enumerate(test):
        s = shingles(t)
        seen = {i for k in (sign(s) if s else ()) for i in table.get(k, ())[:50]}
        best = max(((len(s & sets[i]) / len(s | sets[i]), i) for i in seen), default=(0, 0))
        if best[0] >= least:
            hits.append((j, best[1], best[0]))
    return hits


def near_numbers(train, test, most=4000):
    """Test rows that lie far closer to a training row than training rows lie to each other."""
    rng = np.random.default_rng(0)
    keep = np.nanstd(train, 0) > 0
    if keep.sum() < 3:
        return []
    mid, wide = np.nanmean(train[:, keep], 0), np.nanstd(train[:, keep], 0)
    T, E = (np.nan_to_num((v[:, keep] - mid) / wide) for v in (train, test))
    T, pick = T[rng.permutation(len(T))[:20000]], rng.permutation(len(E))[:most]
    E = E[pick]

    def nearest(q, skip=False):
        out = []
        for i in range(0, len(q), 256):
            d = (q[i:i + 256] ** 2).sum(1)[:, None] + (T ** 2).sum(1)[None] - 2 * q[i:i + 256] @ T.T
            d = np.sqrt(np.maximum(d, 0))
            if skip:
                d[d < 1e-6] = np.inf
            out.append(d.min(1))
        return np.concatenate(out)
    usual = np.median(nearest(T[:1000], True))
    d = nearest(E)
    return [int(pick[i]) for i in np.flatnonzero((d < 0.03 * usual) & (d > 1e-5))] if np.isfinite(usual) else []


def picture(path):
    """Two 64-bit prints, of the picture and of its mirror image, and a small copy to be sure with."""
    from PIL import Image
    try:
        with Image.open(path) as im:
            g = im.convert("L")
            small = np.asarray(g.resize((9, 8), Image.BILINEAR), dtype=np.int16)
            tiny = np.asarray(g.resize((16, 16), Image.BILINEAR), dtype=float).ravel()
    except Exception:  # noqa: BLE001 - a broken picture is no reason to stop
        return None
    bits = lambda s: np.packbits((s[:, 1:] > s[:, :-1]).ravel()).tobytes()  # noqa: E731
    return bits(small), bits(small[:, ::-1]), tiny


def near_pictures(train, test):
    A = [(p, h) for p in train if (h := picture(p))]
    if not A:
        return []
    table = np.unpackbits(np.frombuffer(b"".join(h[0] for _, h in A), np.uint8).reshape(-1, 8), axis=1).astype(np.int8)
    hits = []
    for p in test:
        h = picture(p)
        if not h:
            continue
        for k, side in enumerate(h[:2]):
            far = (table != np.unpackbits(np.frombuffer(side, np.uint8))).sum(1)
            found = None
            for i in np.argsort(far)[:3]:
                if far[i] > 6:
                    break
                a, b = A[i][1][2], h[2] if k == 0 else h[2].reshape(16, 16)[:, ::-1].ravel()
                if a.std() > 1 and b.std() > 1 and np.corrcoef(a, b)[0, 1] > 0.985:
                    found = (p, A[i][0])
                    break
            if found:
                hits.append(found)
                break
    return hits


# ---- the checks

def share(n, of):
    return f"{n} of {of} ({n / max(1, of):.1%})"


def tables(train, test, label, group, when, ignore):
    out, a, b = [], train["columns"], test["columns"]
    names = [n for n in a if n in b]
    for n in filter(None, (label, group, when)):
        if n not in a or (n not in b):
            raise SystemExit(f"There is no column \"{n}\" in both files. There are: {', '.join(names[:20])}")
    if not names:
        raise SystemExit("The two files have no column in common")
    aside = {label, group, when, *ignore}
    features = [n for n in names if n not in aside]
    na, nb = len(a[names[0]]), len(b[names[0]])
    if features:
        ka, kb = keys(a, features), keys(b, features)
        known = {}
        for i, k in enumerate(ka):
            known.setdefault(k, i)
        same = [(j, known[k]) for j, k in enumerate(kb) if k in known]
        distinct = len(known) / max(1, na)
        if same:
            # Few possible rows, such as three yes-or-no columns, repeat by nature.
            natural = distinct < 0.5
            tell = f"for example test row {same[0][0] + 1} is training row {same[0][1] + 1}"
            out.append(finding("same", "warn" if natural or len(same) < max(2, 0.001 * nb) else "bad", f"{share(len(same), nb)} test rows are in the training data", tell + (f"; only {distinct:.0%} of the training rows are distinct, so some repeat by nature" if natural else ""), "Remove duplicates before splitting, then split again"))
            if label:
                clash = sum(str(a[label][i]) != str(b[label][j]) for j, i in same)
                if clash > 0.1 * len(same) and clash >= 3:
                    out.append(finding("conflict", "warn", f"{share(clash, len(same))} of those have another label in the test set", "", "The labels are noisy: that caps the score anybody can reach"))
        copies = {j for j, _ in same}
        text = [n for n in features if numbers(a[n]) is None and np.mean([len(str(v)) for v in a[n][:200]]) > 25]
        for n in text[:2]:
            hits = [h for h in near_text([str(v) for v in a[n]], [str(v) for v in b[n]]) if h[0] not in copies]
            if len(hits) >= max(1, 0.002 * nb):
                j, i, s = hits[0]
                out.append(finding("near", "bad" if len(hits) > 0.01 * nb else "warn", f"{share(len(hits), nb)} test texts nearly repeat a training text", f"{n}: test row {j + 1} and training row {i + 1} share {s:.0%}", "Group near-duplicates and keep each group on one side"))
        num = [n for n in features if numbers(a[n]) is not None and numbers(b[n]) is not None]
        if len(num) >= 3:
            near = [j for j in near_numbers(np.stack([numbers(a[n]) for n in num], 1), np.stack([numbers(b[n]) for n in num], 1)) if j not in copies]
            if len(near) >= max(2, 0.005 * min(nb, 4000)):
                out.append(finding("near", "bad", f"{len(near)} test rows are almost the same as a training row", f"for example test row {near[0] + 1}", "Copies with noise, or measurements of the same thing: keep them on one side"))
        if label:
            out += telling(a, b, label, features)
    if group:
        both = set(map(str, a[group])) & set(map(str, b[group])) - {""}
        if both:
            rows = sum(str(v) in both for v in b[group])
            out.append(finding("group", "bad", f"{len(both)} of the same \"{group}\" are on both sides", f"{share(rows, nb)} test rows, such as {sorted(both)[0][:30]}", f"Split by {group}, not by row (GroupKFold)"))
    if when:
        ta, tb = stamps(a[when]), stamps(b[when])
        if ta is None or tb is None:
            out.append(finding("time", "skip", f"\"{when}\" holds no dates or numbers this tool can read"))
        else:
            late = int((ta >= np.nanmin(tb)).sum())
            if late:
                out.append(finding("time", "bad", f"{share(late, na)} training rows are from the test period or later", "", "Train on the past and test on the future, with a gap when features look back"))
    return out


def stamps(values):
    x = numbers(values)
    if x is not None:
        return x
    try:
        t = np.array([str(v).strip().replace("Z", "")[:26] for v in values], dtype="datetime64[us]").astype("int64").astype(float)
        return t
    except ValueError:
        return None


def telling(a, b, label, features):
    """One column that gives the answer away by itself."""
    out, y, z = [], a[label], b[label]
    ny, nz = numbers(y), numbers(z)
    real = ny is not None and len(np.unique(ny[np.isfinite(ny)])) > 20
    ys, zs = np.array([str(v) for v in y]), np.array([str(v) for v in z])
    common = max(np.unique(zs, return_counts=True)[1]) / len(zs)
    for n in features[:2000]:
        x, w = numbers(a[n]), numbers(b[n])
        if real:
            if x is not None and w is not None and nz is not None:
                ok = np.isfinite(w) & np.isfinite(nz)
                if ok.sum() > 20 and np.std(w[ok]) > 0 and abs(np.corrcoef(w[ok], nz[ok])[0, 1]) > 0.999:
                    out.append(finding("answer", "bad", f"the column \"{n}\" is the target in another form", "correlation over 0.999", "Remove it, or show that it is known at prediction time"))
            continue
        if common > 0.95 or len(zs) < 30:
            continue
        if x is not None and w is not None:
            o = np.argsort(x, kind="stable")
            i = np.clip(np.searchsorted(x[o], w), 1, len(x) - 1)
            near = np.where(np.abs(w - x[o][i - 1]) <= np.abs(w - x[o][i]), i - 1, i)
            right = float((ys[o][near] == zs).mean())
        else:
            best = {}
            for v, t in zip(map(str, a[n]), ys):
                best.setdefault(v, {}).setdefault(t, 0)
                best[v][t] += 1
            if len(best) > 0.5 * len(ys):
                continue
            guess = {v: max(c, key=c.get) for v, c in best.items()}
            right = float(np.mean([guess.get(str(v)) == t for v, t in zip(b[n], zs)]))
        if right >= max(0.985, common + 0.03):
            out.append(finding("answer", "warn" if right < 0.999 else "bad", f"the column \"{n}\" alone gives {right:.1%} of the labels", f"always guessing the most common one gives {common:.1%}", "Ask whether it is known before the label is. If not, remove it"))
    return out[:5]


def files(train, test):
    out = []

    def print_of(p):
        with open(p, "rb") as f:
            return hashlib.file_digest(f, "sha256").digest() if hasattr(hashlib, "file_digest") else hashlib.sha256(f.read()).digest()
    known = {}
    for p in train["paths"]:
        known.setdefault(print_of(p), p)
    same = [(p, known[h]) for p in test["paths"] if (h := print_of(p)) in known]
    n = len(test["paths"])
    name = lambda p, r: os.path.relpath(p, r).replace(os.sep, "/")  # noqa: E731
    if same:
        out.append(finding("same", "bad", f"{share(len(same), n)} test files are in the training folder", f"{name(same[0][0], test['root'])} is {name(same[0][1], train['root'])}", "Remove duplicates before splitting"))
    copies = {p for p, _ in same}
    pics = [[p for p in s["paths"] if p.lower().endswith(PICTURES)] for s in (train, test)]
    if pics[0] and pics[1]:
        hits = near_pictures(pics[0], [p for p in pics[1] if p not in copies])
        if hits:
            out.append(finding("near", "bad" if len(hits) > 0.01 * n else "warn", f"{share(len(hits), n)} test pictures are a copy of a training picture: scaled, compressed or mirrored", f"{name(hits[0][0], test['root'])} and {name(hits[0][1], train['root'])}", "Look at a few pairs, then keep such groups on one side"))
    return out


def data(train, test, label=None, group=None, when=None, ignore=()):
    a, b = read(train), read(test)
    if a["kind"] != b["kind"]:
        raise SystemExit("One is a folder and the other a file")
    return files(a, b) if a["kind"] == "files" else tables(a, b, label, group, when, ignore)


# ---- shuffled labels

def last(text, metric):
    found = re.findall(rf"(?<![\w/]){re.escape(metric)}[\"']?\s*[:=]\s*(?:tensor\()?[\"']?([-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)", text, re.I)
    return float(found[-1]) if found else None


# Two-sided 95% points of Student's t.
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262}


def judge_shuffled(scores, chance, goal="max", slack=None):
    """Chance itself wobbles from seed to seed, so the scores have to be over it surely and by more than `slack`."""
    s = 1 if goal == "max" else -1
    d = [s * (x - chance) for x in scores]
    m = sum(d) / len(d)
    slack = abs(chance) * 0.05 if slack is None else slack
    if len(d) == 1:
        return ("doubt" if m > 2 * slack else "clean"), m, None
    sd = math.sqrt(sum((x - m) ** 2 for x in d) / (len(d) - 1))
    low = m - T95.get(len(d) - 1, 2.0) * sd / math.sqrt(len(d))
    return ("leak" if low > slack else "doubt" if m > 2 * slack else "clean"), m, low


def shuffled(a, command):
    if not any("{shuffle}" in c for c in command):
        raise SystemExit("The command needs {shuffle}, which becomes 1: your training then has to shuffle its training labels, and only those")
    scores = []
    for seed in range(1, a.runs + 1):
        run = subprocess.run([c.replace("{shuffle}", "1").replace("{seed}", str(seed)) for c in command], capture_output=True, text=True, encoding="utf-8", errors="replace")
        v = last(run.stdout + "\n" + run.stderr, a.metric)
        if run.returncode or v is None:
            raise SystemExit(f"Run {seed} {'ended with exit code ' + str(run.returncode) if run.returncode else 'never printed ' + a.metric + ': <number>'}\n" + "\n".join((run.stderr or run.stdout).splitlines()[-5:]))
        print(f"  seed {seed}: {a.metric} {v:.4g}", file=sys.stderr)
        scores.append(v)
    verdict, m, low = judge_shuffled(scores, a.chance, a.goal)
    tell = f"{', '.join(f'{s:.4g}' for s in scores)} against {a.chance:g} by chance"
    if verdict == "clean":
        return []
    return [finding("shuffled", "bad" if verdict == "leak" else "warn", f"with shuffled training labels the score is still over chance by {m:.3g}", tell, "Answers reach the model another way: test rows in the training, features made with the label, or preprocessing fitted on everything" if verdict == "leak" else "Run it with more seeds: --runs 5")]


# ---- selftest

def selftest():
    import tempfile
    from PIL import Image
    rng = np.random.default_rng(0)
    words = [f"w{i}" for i in range(4000)]
    bad = 0

    def table(n, seed, k=6):
        r = np.random.default_rng(seed)
        y = r.integers(0, 2, n)
        c = {f"f{i}": list(r.normal(size=n) + 0.6 * y * (i < 2)) for i in range(k)}
        return {**c, "y": list(y), "who": [f"p{seed}-{i // 5}" for i in range(n)], "day": [f"2025-0{seed}-{1 + i % 28:02d}" for i in range(n)]}

    def write(d, name, c):
        p = os.path.join(d, name)
        with open(p, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(c)
            w.writerows(zip(*c.values()))
        return p

    def texts(n, seed):
        r = np.random.default_rng(seed)
        return [" ".join(r.choice(words, 30)) for _ in range(n)]

    def pictures(d, n, seed):
        os.makedirs(d)
        r = np.random.default_rng(seed)
        for i in range(n):
            small = r.integers(0, 255, (6, 6, 3), dtype=np.uint8)
            Image.fromarray(small).resize((96, 96), Image.BICUBIC).save(os.path.join(d, f"{i}.png"))

    def case(name, want, found):
        nonlocal bad
        ids = [f["id"] for f in found if f["level"] in ("bad", "warn")]
        good = want in ids if want else not ids
        bad += not good
        print(f"{'ok   ' if good else 'WRONG'} {'planted' if want else 'clean  '} {name}: {', '.join(ids) or 'nothing'}")
        return good
    planted = clean = hit = false = 0
    with tempfile.TemporaryDirectory() as d:
        full = dict(label="y", group="who", when="day")
        for s in range(3):  # sound splits, each with other numbers
            a, b = table(800, 1 + s), table(300, 5 + s)
            clean += 1
            false += not case(f"table {s}", None, data(write(d, "a.csv", a), write(d, "b.csv", b), **full))
        a, b = table(800, 1), table(300, 5)

        def with_(change, **more):
            x, y = {k: list(v) for k, v in a.items()}, {k: list(v) for k, v in b.items()}
            change(x, y)
            return data(write(d, "a.csv", x), write(d, "b.csv", y), **{**full, **more})

        def copy(x, y, noise=0.0, n=20):
            for k in [k for k in x if k.startswith("f")]:
                y[k][:n] = [v + noise * rng.normal() for v in x[k][:n]]
        plant = {
            "same rows": ("same", lambda x, y: copy(x, y)),
            "copies with noise": ("near", lambda x, y: copy(x, y, 0.002)),
            "same person on both sides": ("group", lambda x, y: y["who"].__setitem__(slice(0, 9), x["who"][:9])),
            "training after the test": ("time", lambda x, y: x["day"].__setitem__(slice(0, 30), ["2025-08-01"] * 30)),
            "a column made from the label": ("answer", lambda x, y: (x.update(paid=[v * 3.0 + 0.1 * rng.random() for v in x["y"]]), y.update(paid=[v * 3.0 + 0.1 * rng.random() for v in y["y"]]))),
            "a word that gives the label": ("answer", lambda x, y: (x.update(state=["closed" if v else "open" for v in x["y"]]), y.update(state=["closed" if v else "open" for v in y["y"]]))),
        }
        for name, (want, change) in plant.items():
            planted += 1
            hit += case(name, want, with_(change))
        t, e = texts(600, 1), texts(200, 2)
        put = lambda n, v: write(d, n, {"text": v, "y": [i % 2 for i in range(len(v))]})  # noqa: E731
        clean += 1
        false += not case("texts", None, data(put("a.csv", t), put("b.csv", e), label="y"))
        near = [" ".join(w if rng.random() > 0.04 else "changed" for w in x.split()) for x in t[:12]] + e[12:]
        planted += 1
        hit += case("texts with a few words changed", "near", data(put("a.csv", t), put("b.csv", near), label="y"))
        pictures(os.path.join(d, "pa"), 80, 1)
        pictures(os.path.join(d, "pb"), 40, 2)
        clean += 1
        false += not case("pictures", None, data(os.path.join(d, "pa"), os.path.join(d, "pb")))
        im = Image.open(os.path.join(d, "pa", "3.png"))
        im.resize((70, 70)).save(os.path.join(d, "pb", "s.jpg"), quality=60)
        planted += 1
        hit += case("a smaller, compressed picture", "near", data(os.path.join(d, "pa"), os.path.join(d, "pb")))
        os.remove(os.path.join(d, "pb", "s.jpg"))
        im.transpose(Image.FLIP_LEFT_RIGHT).save(os.path.join(d, "pb", "m.png"))
        planted += 1
        hit += case("a mirrored picture", "near", data(os.path.join(d, "pa"), os.path.join(d, "pb")))
    rng = np.random.default_rng(1)
    luck = np.mean([judge_shuffled(list(rng.normal(0.1, 0.01, 3)), 0.1)[0] == "leak" for _ in range(4000)])
    caught = np.mean([judge_shuffled(list(rng.normal(0.2, 0.01, 3)), 0.1)[0] == "leak" for _ in range(4000)])
    print(f"\nData: {hit} of {planted} planted leaks found, {false} of {clean} clean splits blamed.")
    print(f"Shuffled labels, 3 seeds: {luck:.1%} false alarms at chance, {caught:.1%} caught at twice chance.")
    return 0 if not bad and luck < 0.05 and caught > 0.9 else 1


def main():
    args = sys.argv[1:]
    command = args[args.index("--") + 1:] if "--" in args else []
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["data", "shuffled", "selftest"])
    for o in ("--train", "--test", "--label", "--group", "--time", "--ignore", "--metric", "--evidence"):
        p.add_argument(o)
    p.add_argument("--chance", type=float)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--goal", choices=["max", "min"], default="max")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(args[: args.index("--")] if "--" in args else args)
    if a.what == "selftest":
        return selftest()
    if a.what == "data":
        if not a.train or not a.test:
            p.error("--train and --test")
        found, inputs, name = data(a.train, a.test, a.label, a.group, a.time, tuple((a.ignore or "").split(","))), [a.train, a.test], os.path.basename(os.path.normpath(a.test))
        looked = ["the same and nearly the same rows", *(["columns that give the label away"] if a.label else []), *(["groups"] if a.group else []), *(["time"] if a.time else [])]
        missing = [x for x, v in (("--label", a.label), ("--group", a.group), ("--time", a.time)) if not v] if os.path.isfile(a.train) else []
    else:
        if not a.metric or a.chance is None or not command:
            p.error("--metric, --chance and a command after --")
        found, inputs, name, looked, missing = shuffled(a, command), [], a.metric, ["training with shuffled labels"], []
    bad = [f for f in found if f["level"] == "bad"]
    verdict = "leak" if bad else "doubt" if any(f["level"] == "warn" for f in found) else "clean"
    file = None
    if a.evidence:
        from mnm_evidence import save
        file = save(a.evidence, "leak", f"{a.what} {name}", verdict, not bad, " ".join(["leak.py", *args]), inputs, found=found)
    if a.json:
        print(json.dumps({"verdict": verdict, "found": found, "looked": looked, "evidence": file}))
    else:
        print({"leak": "LEAK: the score on this test set can't be trusted", "doubt": "DOUBT: look at this before you trust the score", "clean": "CLEAN: no leak found"}[verdict] + f". Looked for {', '.join(looked)}.")
        for f in found:
            print(f"\n{f['level'].upper():5} {f['id']}: {f['text']}" + (f" ({f['evidence']})" if f["evidence"] else "") + (f"\n      Fix: {f['fix']}" if f["fix"] else ""))
        if missing:
            print(f"\nNot looked at, because nobody named the column: {', '.join(missing)}.")
        if file:
            print(f"\nEvidence: {file}")
        print("\nNext: " + ("fix the split, throw the old scores away and train again." if bad else "leak.py shuffled finds leaks in the pipeline, which the files alone don't show." if a.what == "data" else "count each look at the test set: lab.mjs heldout touch."))
    return 0 if verdict == "clean" else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
            sys.exit(1)
        raise
    except (ValueError, OSError, UnicodeError) as e:
        print(f"It couldn't look: {type(e).__name__}: {str(e)[:300]}", file=sys.stderr)
        sys.exit(1)
