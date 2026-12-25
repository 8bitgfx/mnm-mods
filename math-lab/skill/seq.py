# /// script
# requires-python = ">=3.12,<3.15"
# dependencies = ["mpmath==1.3.0"]
# ///
"""Sequence and constant finder: what are these numbers? Asks OEIS, guesses rules and tests them on terms it held back, and finds relations for a constant with an estimate of chance hits."""
import sys
sys.dont_write_bytecode = True  # a mod's files have to stay as the user approved them
import hashlib, itertools, json, math, re, time, urllib.error, urllib.parse, urllib.request
from fractions import Fraction
from functools import reduce
try:
    import mpmath
except ImportError:
    mpmath = None  # terms needs only Python itself
import mlab
from mlab import FAIL, OPEN, PASS, Problem, result

ABOUT = "Names a sequence (OEIS, polynomial, linear recurrence with its generating function, recurrence with polynomial coefficients) or a constant (integer relations by PSLQ)."
EPILOG = """examples:
  seq.py terms "1,2,5,14,42,132,429,1430,4862"
  seq.py terms "0,1,1,2,3,5,8,13,21,34" --offline
  seq.py constant 1.6449340668482264364724151666460
  seq.py constant 2.6207363180055703 --basis "sqrt(2), log(2), pi"
A guess is made from the first terms only and then has to get the held-back ones right. It stays a guess: a proof has to come from elsewhere.
terms sends your numbers to oeis.org, a public site, and nothing else. --offline keeps them here."""


# ---------- rules for terms ----------

def surprise(terms):
    """Bits a wrong rule would need by luck to hit these terms."""
    return sum(math.log2(2 * abs(t) + 1) for t in terms)


def polynomial(a):
    """Coefficients in the binomial basis, from finite differences."""
    row, c = list(a), []
    while row and any(row):
        c.append(row[0])
        row = [y - x for x, y in zip(row, row[1:])]
    if not row or not c:
        return None if a and any(a) else dict(rule="always 0", used=1, next=[0, 0, 0])
    d, n = len(c) - 1, len(a)
    f = lambda i: sum(k * math.comb(i, j) for j, k in enumerate(c))
    poly = [Fraction(0)]
    for j, k in enumerate(c):  # C(n,j) written out in powers of n
        term = [Fraction(k, math.factorial(j))]
        for i in range(j):
            term = [(term[t - 1] if t else 0) - i * (term[t] if t < len(term) else 0) for t in range(len(term) + 1)]
        poly = [(poly[t] if t < len(poly) else 0) + (term[t] if t < len(term) else 0) for t in range(max(len(poly), len(term)))]
    return dict(rule="a(n) = " + written(poly, "n"), used=d + 1, next=[f(n + i) for i in range(3)])


def written(poly, v):
    """A polynomial for people, highest power first."""
    out = ""
    for p in range(len(poly) - 1, -1, -1):
        c = Fraction(poly[p])
        if c:
            size = "" if abs(c) == 1 and p else str(abs(c)) if c.denominator == 1 or not p else f"({abs(c)})"
            out += (" - " if c < 0 else " + ") + "*".join(x for x in (size, "" if not p else v if p == 1 else f"{v}^{p}") if x)
    return (out[3:] if out.startswith(" + ") else "-" + out[3:]) if out else "0"


def recurrence(a):
    """Shortest linear recurrence with constant coefficients (Berlekamp-Massey over the fractions)."""
    C, B, L, m, b = [Fraction(1)], [Fraction(1)], 0, 1, Fraction(1)
    for n, x in enumerate(a):
        d = x + sum((C[i] * a[n - i] for i in range(1, min(L, len(C) - 1) + 1)), Fraction(0))
        if d == 0:
            m += 1
            continue
        T, k = C, d / b
        C = [(C[i] if i < len(C) else 0) - (k * B[i - m] if 0 <= i - m < len(B) else 0) for i in range(max(len(C), len(B) + m))]
        if 2 * L <= n:
            L, B, b, m = n + 1 - L, T, d, 1
        else:
            m += 1
    if L == 0:
        return None
    C = (C + [Fraction(0)] * L)[: L + 1]
    more = [Fraction(x) for x in a]
    for _ in range(3):
        more.append(-sum(C[i] * more[-i] for i in range(1, L + 1)))
    top = [sum((C[j] * a[i - j] for j in range(i + 1)), Fraction(0)) for i in range(L)]
    scale = reduce(math.lcm, (c.denominator for c in C), 1)
    terms = " ".join(f"{'-' if -c < 0 else '+'} {'' if abs(c) == 1 else str(abs(c)) + '*'}a(n-{i})" for i, c in enumerate(C) if i and c)
    return dict(rule=f"a(n) = {terms.removeprefix('+ ')}", used=2 * L, next=[int(x) if x.denominator == 1 else str(x) for x in more[-3:]], gf=f"({written([c * scale for c in top], 'x')}) / ({written([c * scale for c in C], 'x')})")


def nullspace(rows, width):
    rows, pivots, r = [list(x) for x in rows], [], 0
    for c in range(width):
        p = next((i for i in range(r, len(rows)) if rows[i][c]), None)
        if p is None:
            continue
        rows[r], rows[p] = rows[p], rows[r]
        k = rows[r][c]
        rows[r] = [x / k for x in rows[r]]
        for i in range(len(rows)):
            if i != r and rows[i][c]:
                k = rows[i][c]
                rows[i] = [x - k * y for x, y in zip(rows[i], rows[r])]
        pivots.append(c)
        r += 1
    out = []
    for f in (c for c in range(width) if c not in pivots):
        v = [Fraction(0)] * width
        v[f] = Fraction(1)
        for i, c in enumerate(pivots):
            v[c] = -rows[i][f]
        out.append(v)
    return out


def holonomic(a, held):
    """p0(n) a(n) + p1(n) a(n+1) + ... = 0 with small polynomials: factorials, binomial sums, Catalan and their like."""
    n = len(a)
    for width, r, d in sorted(((r + 1) * (d + 1), r, d) for r in range(1, 5) for d in range(1, 6)):
        rows = [[Fraction(a[i + j]) * i**k for j in range(r + 1) for k in range(d + 1)] for i in range(n - r)]
        fit = rows[: len(rows) - held]
        if len(fit) < width:  # fewer equations than unknowns fit anything
            continue
        space = nullspace(fit, width)
        if not space:
            continue
        v = space[0]
        if any(sum(x * y for x, y in zip(row, v)) for row in rows[-held:]):
            continue
        scale = reduce(math.lcm, (x.denominator for x in v), 1)
        v = [int(x * scale) for x in v]
        g = reduce(math.gcd, v)
        v = [x // g for x in v]
        polys = [v[j * (d + 1): (j + 1) * (d + 1)] for j in range(r + 1)]
        if not any(polys[-1]):
            continue
        more = [Fraction(x) for x in a]
        for i in range(n - r, n - r + 3):
            top = sum(c * i**k for k, c in enumerate(polys[r]))
            if top == 0:
                break
            more.append(-sum(sum(c * i**k for k, c in enumerate(polys[j])) * more[i + j] for j in range(r)) / top)
        rule = " + ".join(f"({written(p, 'n')})*a(n{f'+{j}' if j else ''})" for j, p in enumerate(polys) if any(p)) + " = 0"
        return dict(rule=rule + ", n from 0", used=n - held, next=[int(x) if x.denominator == 1 else str(x) for x in more[n:]])
    return None


def guess(a, held):
    out = []
    for name, f in (("polynomial", polynomial), ("linear recurrence", recurrence)):
        fit = f(a[:-held]) if len(a) > held else None  # made without the last terms
        if fit and fit["next"] and len(a) - fit["used"] >= held:
            whole = f(a)
            if whole and whole["rule"] == fit["rule"]:
                out.append(dict(kind=name, held=len(a) - whole["used"], bits=surprise(a[whole["used"]:]), **whole))
    if not out:
        h = holonomic(a, held)
        if h:
            out.append(dict(kind="recurrence with polynomial coefficients", held=held, bits=surprise(a[-held:]), **h))
    return out


# ---------- OEIS ----------

def oeis(terms):
    """Entries that hold these terms in a row. None: the site couldn't be asked."""
    query = ",".join(map(str, terms))[:900].rsplit(",", 1)[0] if len(",".join(map(str, terms))) > 900 else ",".join(map(str, terms))
    file = mlab.data_root() / "cache" / f"oeis-{hashlib.sha256(query.encode()).hexdigest()[:20]}.json"
    try:
        if time.time() - file.stat().st_mtime < 30 * 86400:
            return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    try:
        ask = urllib.request.Request("https://oeis.org/search?" + urllib.parse.urlencode(dict(q=query, fmt="json")), headers={"User-Agent": "sequence-finder/1.0"})
        with urllib.request.urlopen(ask, timeout=20) as r:
            got = json.loads(r.read(5_000_000))
    except (OSError, ValueError, urllib.error.URLError):
        return None
    got = got.get("results") if isinstance(got, dict) else got  # it was an object with results before 2024
    out = []
    for e in got or []:
        try:
            data = [int(x) for x in str(e["data"]).split(",")]
            at = next((i for i in range(len(data)) if data[i: i + len(terms)] == list(terms)), None)
            if at is None:  # ours may go on where the entry stops
                at = next((i for i in range(len(data) - 3) if data[i:] == list(terms)[: len(data) - i]), None)
                if at is None:
                    continue
            out.append(dict(id=f"A{int(e['number']):06d}", name=mlab.cut(e.get("name", ""), 200), at=at, matched=min(len(terms), len(data) - at), offset=str(e.get("offset", "")).split(",")[0]))
        except (KeyError, ValueError, TypeError):
            continue
    try:
        mlab.write(file, json.dumps(out, ensure_ascii=False))
    except (Problem, OSError):
        pass
    return out


def changed(a):
    """Close relatives, for when the sequence itself isn't known."""
    g = reduce(math.gcd, a, 0)
    yield "without its first term", a[1:]
    if g > 1:
        yield f"divided by {g}", [x // g for x in a]
    yield "differences", [y - x for x, y in zip(a, a[1:])]
    yield "partial sums", list(itertools.accumulate(a))
    if any(x < 0 for x in a):
        yield "without signs", [abs(x) for x in a]
    yield "plus 1", [x + 1 for x in a]
    yield "minus 1", [x - 1 for x in a]


def terms(req):
    try:
        a = [int(x) for x in re.split(r"[,\s]+", req["terms"].strip().strip(",")) if x]
    except ValueError:
        raise Problem("terms are whole numbers with commas between them")
    if len(a) < 4 or len(a) > 2000:
        raise Problem("give 4 to 2000 terms")
    held = max(2, len(a) // 5)
    rules = guess(a, held)
    hits, via, asked = None, "", not req["offline"]
    if asked:
        hits = oeis(a)
        if hits == [] and len(a) >= 6:
            for name, b in changed(a):
                if len(b) >= 5 and surprise(b) > 20:
                    time.sleep(0.5)  # their site, their pace
                    hits = oeis(b)
                    if hits or hits is None:
                        via = name
                        break
    lines = []
    for h in (hits or [])[:5]:
        lines.append(f"OEIS {h['id']}{' (' + via + ')' if via else ''}: {h['name']} [{h['matched']} terms in a row, from its term {h['at'] + 1}]")
    if asked and hits is None:
        lines.append("OEIS couldn't be reached, so only rules were tried")
    elif asked and not hits:
        lines.append("OEIS doesn't know it, nor its differences, sums or neighbours")
    good = [r for r in rules if r["bits"] >= 16 and r["held"] >= 3 or r["bits"] >= 24]
    for r in rules:
        lines.append(f"{r['kind']}: {r['rule']}")
        lines.append(f"   made from {r['used']} terms, then {r['held']} held-back terms came out right; by luck that has a chance of about 1 in 2^{int(r['bits'])}. Next would be {', '.join(map(str, r['next']))}")
        if r.get("gf"):
            lines.append(f"   generating function {r['gf']}")
    said = ", ".join(map(str, a[:12])) + (", ..." if len(a) > 12 else "")
    details = dict(terms=a[:60], oeis=(hits or [])[:5], via=via, rules=rules)
    strong = [h for h in hits or [] if surprise(a[: h["matched"]]) > 25]
    rec = [("sequences", dict(terms=mlab.cut(said, 120), id=(hits or [{}])[0].get("id", ""), name=mlab.cut((hits or [{}])[0].get("name", ""), 140), via=via, rule=mlab.cut(rules[0]["rule"], 160) if rules else "", held=rules[0]["held"] if rules else 0))]
    covers = f"{len(a)} terms, {held} of them held back"
    if good or strong:
        many = f" It is one of {len(hits)} entries that fit: more terms tell them apart." if hits and len(hits) > 1 else ""
        head = f"Looks like {strong[0]['id']}{' (' + via + ')' if via else ''}: {strong[0]['name'].rstrip('.')}.{many}" if strong else f"Follows a {good[0]['kind']}: {good[0]['rule']}"
        return result(PASS, "test", mlab.cut(head, 400), lines, "Compute a few more terms and compare them with 'Next'. Then prove the rule: agreement on terms is no proof.", covers, details=details, claim=said, records=rec, key=[PASS])
    if rules or hits:
        return result(OPEN, "test", "Something fits, but on too few terms to mean much.", lines, "Compute more terms and ask again.", covers, details=details, claim=said, records=rec, key=[OPEN])
    return result(OPEN, "none", "Nothing known fits.", lines, "Compute more terms: a rule with many parts needs many. Check them by a second method; one wrong term hides everything.", covers, details=details, claim=said, key=[OPEN])


# ---------- constants ----------

class Num:
    """Formulas for a basis, as mpmath numbers."""

    def num(self, f):
        return mpmath.mpf(f.numerator) / f.denominator

    def name(self, n):
        c = dict(pi=mpmath.pi, e=mpmath.e, gamma_e=mpmath.euler, catalan=mpmath.catalan, phi=mpmath.phi)
        if n not in c:
            raise Problem(f"unknown constant {n}")
        return +c[n]

    def neg(self, x):
        return -x

    def bin(self, op, a, b):
        x, y = mlab.fold(a, self), mlab.fold(b, self)
        return x + y if op == "+" else x - y if op == "-" else x * y if op == "*" else x / y if op == "/" else x**y

    def call(self, f, args):
        x = [mlab.fold(a, self) for a in args]
        g = dict(sqrt=mpmath.sqrt, cbrt=mpmath.cbrt, log=mpmath.log, exp=mpmath.exp, zeta=mpmath.zeta, gamma=mpmath.gamma, sin=mpmath.sin, cos=mpmath.cos, atan=mpmath.atan).get(f)
        if g is None:
            raise Problem(f"unknown function {f}")
        return g(*x)


BASES = ["", "pi", "pi**2", "e", "log(2)", "sqrt(2)", "sqrt(3)", "sqrt(5)", "zeta(3)", "gamma_e", "catalan", "log(3)", "pi, log(2)", "pi**2, log(2)**2", "pi, sqrt(3)", "pi*sqrt(3), log(3)", "sqrt(2), sqrt(3), sqrt(6)", "pi**2, log(2), 1/pi", "zeta(3), pi**2, pi**2*log(2)", "exp(-1), 1/pi", "pi**3", "pi**4", "1/pi**2", "sqrt(pi)"]


def value(b):
    return mlab.fold(mlab.tree(b), Num())


def relation(vec, D, size):
    """An integer relation that holds to the given digits, or None. Precision equals what is known: more would chase noise."""
    with mpmath.workdps(max(17, D + 5)):
        try:
            r = mpmath.pslq(vec, tol=mpmath.mpf(10) ** (-(D - 1)) * size, maxcoeff=10 ** min(12, max(3, D // 2)), maxsteps=20000)
        except (ValueError, ZeroDivisionError):
            return None
    return r if r and r[0] else None


def constant(req):
    if mpmath is None:
        raise Problem("constant needs mpmath: run it as uv run --locked --script seq.py")
    m = re.fullmatch(r"\s*(-?)(\d*)\.(\d+)\s*", req["number"])
    if not m:
        raise Problem("write the number as decimals, all digits you are sure of: 1.6449340668482264")
    D = len((m[2] + m[3]).lstrip("0"))
    if D < 8:
        raise Problem("with fewer than 8 digits everything fits something. Compute more digits first (certify.py value or integral).")
    if D > 1000:
        raise Problem("at most 1000 digits")
    tried, found = 0, []
    with mpmath.workdps(D + 10):
        x = mpmath.mpf(req["number"].strip())
        own = [b.strip() for b in re.split(r",(?![^(]*\))", req["basis"])] if req["basis"] else None
        sets = [("linear", own)] if own else [("linear", [b.strip() for b in t.split(",") if b.strip()]) for t in BASES]
        jobs = [(["1", *b], [x, mpmath.mpf(1), *(value(v) for v in b)], "linear") for _, b in sets]
        if not own:
            jobs += [([f"x^{k}" if k else "1" for k in range(d + 1)], [x**k for k in range(d, -1, -1)], "algebraic") for d in range(2, 7)]
            if x > 0:
                jobs.append((["2", "3", "5", "7", "pi", "e"], [mpmath.log(x), *(mpmath.log(v) for v in (2, 3, 5, 7)), mpmath.log(mpmath.pi), mpmath.mpf(1)], "product"))
        for base, vec, kind in jobs:
            tried += 1
            r = relation(vec, D, max(1, abs(x)) if kind != "algebraic" else max(1, abs(x)) ** (len(vec) - 1))
            if not r:
                continue
            if r[0] < 0:
                r = [-c for c in r]
            H, k = max(map(abs, r)), sum(1 for c in r if c)
            # How many relations of this size and number of parts are expected by pure chance among D digits.
            luck = (k * mpmath.log10(2 * H + 1)) - D + mpmath.log10(len(jobs))
            if kind == "linear":
                top = " ".join(f"{'-' if -c < 0 else '+'} {abs(c) if b == '1' else b if abs(c) == 1 else f'{abs(c)}*{b}'}" for c, b in zip(r[1:], base) if c).removeprefix("+ ")
                top = "-" + top[2:] if top.startswith("- ") else top
                rule = f"x = {top}" if r[0] == 1 else f"x = ({top}) / {r[0]}"
            elif kind == "algebraic":
                rule = written(r[::-1], "x") + " = 0"
            else:
                rule = f"x = ({' * '.join(f'{b}^({-c})' for c, b in zip(r[1:], base) if c)})^(1/{r[0]})"
            found.append(dict(rule=rule, kind=kind, luck=float(luck), parts=k))
    found.sort(key=lambda f: (round(f["luck"], 1), f["parts"]))
    lines, seen = [], set()
    for f in found[:4]:
        if f["rule"] not in seen and (f is found[0] or f["luck"] < 0):
            seen.add(f["rule"])
            lines.append(f"{f['rule']}   (chance hits of this size expected: {'fewer than 1 in 10^' + str(int(-f['luck'])) if f['luck'] < -1 else 'about ' + mpmath.nstr(mpmath.mpf(10) ** f['luck'], 2)})")
    said, covers = f"x = {mlab.cut(req['number'], 60)}", f"{D} digits, {tried} families of constants"
    details = dict(found=[{**f, "luck": f"10^{f['luck']:.1f}"} for f in found[:4]], digits=D)
    if found and found[0]["luck"] < -4:
        rec = [("sequences", dict(terms=mlab.cut(req["number"], 60), id="", name="a constant", via="", rule=mlab.cut(found[0]["rule"], 160), held=0))]
        return result(PASS, "test", f"Very likely {found[0]['rule']}", lines, "Compute 15 more digits and check that it still holds: a true relation survives, a chance hit doesn't. Then prove it.", covers, details=details, claim=said, records=rec, key=[PASS, found[0]["rule"]])
    if found:
        return result(OPEN, "test", "Relations turned up, but they are what chance would give with so few digits.", lines, f"Get more digits: about {int(found[0]['luck'] + D + 8)} would settle the first one.", covers, details=details, claim=said, key=[OPEN])
    return result(OPEN, "none", "No relation with small whole numbers in any family tried.", [], "Give your own guess of the parts with --basis, or more digits.", covers, details=details, claim=said, key=[OPEN])


def selftest(req):
    bad, good, alarms = [], 0, 0
    def run(a):
        return terms(dict(terms=",".join(map(str, a)), offline=True))
    fib = [0, 1]
    while len(fib) < 14:
        fib.append(fib[-1] + fib[-2])
    cat = [math.comb(2 * n, n) // (n + 1) for n in range(18)]
    motzkin = [1, 1, 2, 4, 9, 21, 51, 127, 323, 835, 2188, 5798, 15511, 41835, 113634, 310572, 853467, 2356779]  # A001006
    known = [([n * n + n + 41 for n in range(10)], "a(n) = n^2 + n + 41", [151, 173, 197]), (fib, "a(n) = a(n-1) + a(n-2)", [377, 610, 987]), ([2**n - 1 for n in range(12)], None, [4095, 8191, 16383]), (cat, None, [math.comb(2 * n, n) // (n + 1) for n in (18, 19, 20)]),
             ([math.factorial(n) for n in range(12)], None, [math.factorial(n) for n in (12, 13, 14)]), (motzkin, None, [6536382, 18199284, 50852019]), ([n**3 // 1 - 2 * n for n in range(9)], "a(n) = n^3 - 2*n", [711, 980, 1309]), ([n * (n - 1) // 2 for n in range(9)], "a(n) = (1/2)*n^2 - (1/2)*n", [36, 45, 55])]
    for a, rule, nxt in known:
        r = run(a)["details"]["rules"]
        if r and r[0]["next"] == nxt and (rule is None or r[0]["rule"] == rule):
            good += 1
        else:
            bad.append(f"missed {a[:6]}: {r[:1]}")
    primes = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71]
    partitions = [1, 1, 2, 3, 5, 7, 11, 15, 22, 30, 42, 56, 77, 101, 135, 176, 231, 297, 385, 490]
    noise = [int(hashlib.sha256(str(i).encode()).hexdigest()[:4], 16) for i in range(20)]
    moser = [1, 2, 4, 8, 16]  # goes on with 31: too few terms for a verdict
    for a in (primes, partitions, noise, moser, [1, 2, 4, 8, 16, 31, 57, 99, 163, 256][:5]):
        if run(a)["verdict"] == PASS:
            alarms += 1
            bad.append(f"false alarm on {a[:6]}")
    if run([1, 2, 4, 8, 16, 31, 57, 99, 163, 256, 386])["details"]["rules"][0]["next"][0] != 562:
        bad.append("circle regions (A000127)")
    with mpmath.workdps(40):
        consts = [(mpmath.pi**2 / 6, "pi**2"), (mpmath.sqrt(2) + mpmath.sqrt(3), "sqrt(2) + sqrt(3)"), (mpmath.sqrt(7) + mpmath.sqrt(11), "x^4 - 36*x^2 + 16 = 0"), (mpmath.log(2) * 3 / 7 - mpmath.mpf(1) / 5, "log(2)"), (mpmath.phi, "x^2 - x - 1 = 0"), (2**mpmath.mpf("1.5") * mpmath.pi / 9, "pi^"), (mpmath.mpf(355) / 113, "355) / 113")]
        noise = [mpmath.cos(1) * mpmath.sqrt(mpmath.pi + 1), mpmath.gamma(mpmath.mpf(1) / 3), mpmath.mpf("0." + "".join(str(int(c, 16) % 10) for c in hashlib.sha256(b"noise").hexdigest()[:30])), mpmath.exp(mpmath.sin(2))]
        for x, part in consts:
            r = constant(dict(number=mpmath.nstr(x, 30, strip_zeros=False), basis=None))
            if r["verdict"] == PASS and part in r["headline"]:
                good += 1
            else:
                bad.append(f"missed {part}: {r['headline']} {r['lines'][:2]}")
        for x in noise:
            for digits in (30, 12):
                r = constant(dict(number=mpmath.nstr(x, digits, strip_zeros=False), basis=None))
                if r["verdict"] == PASS:
                    alarms += 1
                    bad.append(f"false alarm on a constant: {r['headline']}")
    return result(FAIL if bad else PASS, "none", "seq.py selftest: " + ("FAILED" if bad else "fine"), [f"known sequences and constants found: {good} of {len(known) + len(consts)}", f"named without reason: {alarms} of {5 + 2 * len(noise)}", *bad])


if __name__ == "__main__":
    p = mlab.parser("seq.py", ABOUT, EPILOG)
    sub = p.add_subparsers(dest="cmd")
    s = mlab.common(sub.add_parser("terms", help="a sequence of whole numbers"))
    s.add_argument("terms")
    s.add_argument("--offline", action="store_true", help="don't ask oeis.org")
    s = mlab.common(sub.add_parser("constant", help="a decimal number"))
    s.add_argument("number")
    s.add_argument("--basis", help='parts to build it from: "pi, sqrt(2), zeta(3)"')
    sub.add_parser("selftest", help="known sequences and constants, and noise")
    raise SystemExit(mlab.main("seq.py", p, dict(terms=terms, constant=constant, selftest=selftest)))
