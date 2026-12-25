# /// script
# requires-python = ">=3.12,<3.15"
# dependencies = ["sympy==1.14.0", "mpmath==1.3.0"]
# ///
"""Formula duel: checks a derivation step by step, by algebra and at exact points of the stated domain, and names the first step that breaks."""
import sys
sys.dont_write_bytecode = True  # a mod's files have to stay as the user approved them
import ast, itertools, multiprocessing as mp, random, re
from fractions import Fraction
import mlab
from mlab import FAIL, OPEN, PASS, Problem, result

ABOUT = "Checks every step of a derivation: by algebra (SymPy) and at many points of the domain with 50 digits (mpmath). Names the first broken step and a point where it breaks."
EPILOG = """a derivation file:
  var x real
  var n integer
  where x > 0          (conditions, as many as you like; joined with "and")
  log(x**2)/2
  = log(x)
  <= x - 1             (=, <, <=, >, >= start a step; # starts a note)

examples:
  duel.py check steps.txt
  duel.py step "sqrt(x**2)" "x" --var "x real"
kinds of variable: real, positive, nonnegative, integer, natural (from 0), rational, complex. Everything is principal branch, cbrt(x) is the real cube root.
functions: sqrt cbrt exp log(x) log(x,base) sin cos tan cot asin acos atan atan2 sinh cosh tanh asinh acosh atanh abs sign floor ceil factorial binomial
gamma zeta erf re im conj min max, and diff(f,x) integrate(f,x) integrate(f,x,a,b) sum(f,k,a,b) prod(f,k,a,b) limit(f,x,a). Constants: pi e i oo gamma_e.
A step between equations (from x*x == 4 to x == 2) is a question of logic: logic.py prove shows lost and gained solutions."""

KINDS = {"real": dict(real=True), "positive": dict(positive=True), "nonnegative": dict(nonnegative=True), "integer": dict(integer=True), "natural": dict(integer=True, nonnegative=True), "rational": dict(rational=True), "complex": dict(complex=True)}
RELATIONS = ("<=", ">=", "=", "<", ">")
DIGITS = 50


def sympy():
    import sympy as s
    return s


class Build:
    """Turns a formula into SymPy, and remembers what is divided by."""

    def __init__(self, kinds, assume=()):
        s = self.s = sympy()
        self.symbols, self.below = {}, []
        for v, kind in kinds.items():
            facts = dict(KINDS[kind])
            for a in assume:
                if a[0] == v:
                    facts.update(a[1])
            facts.pop("real", None) if facts.get("positive") or facts.get("negative") else None
            self.symbols[v] = s.Symbol(v, **facts)
        self.bound = {}
        self.fn = dict(sqrt=s.sqrt, exp=s.exp, sin=s.sin, cos=s.cos, tan=s.tan, cot=s.cot, asin=s.asin, acos=s.acos, atan=s.atan, atan2=s.atan2, arcsin=s.asin, arccos=s.acos, arctan=s.atan, sinh=s.sinh, cosh=s.cosh, tanh=s.tanh, asinh=s.asinh,
                       acosh=s.acosh, atanh=s.atanh, abs=s.Abs, Abs=s.Abs, sign=s.sign, floor=s.floor, ceil=s.ceiling, factorial=s.factorial, binomial=s.binomial, gamma=s.gamma, zeta=s.zeta, erf=s.erf, re=s.re, im=s.im, conj=s.conjugate,
                       min=s.Min, max=s.Max, sec=s.sec, csc=s.csc)

    def of(self, text):
        return mlab.fold(mlab.tree(text), self)

    def num(self, q):
        return self.s.Rational(q.numerator, q.denominator)

    def name(self, n):
        if n in self.bound:
            return self.bound[n]
        if n in self.symbols:
            return self.symbols[n]
        c = dict(pi=self.s.pi, e=self.s.E, E=self.s.E, i=self.s.I, I=self.s.I, oo=self.s.oo, inf=self.s.oo, gamma_e=self.s.EulerGamma).get(n)
        if c is None:
            raise Problem(f"nobody said what {n} is. Add a line: var {n} real")
        return c

    def neg(self, x):
        return -x

    def bin(self, op, a, b):
        a, b = mlab.fold(a, self), mlab.fold(b, self)
        if op == "/":
            if b.is_zero:
                raise Problem("a formula divides by zero")
            if b.free_symbols:
                self.below.append(b)
            return a / b
        if op == "**" and b.is_negative and a.free_symbols:
            self.below.append(a)
        if op == "**" and b.is_Integer and abs(b) > 10000:
            raise Problem("a power over 10000")
        return {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "**": lambda: a**b, "%": lambda: a % b}[op]()

    def call(self, f, args):
        s = self.s
        if f in ("diff", "integrate", "sum", "prod", "limit"):
            if len(args) < 2 or not isinstance(args[1], ast.Name):
                raise Problem(f"write {f}(formula, variable, ...)")
            v = args[1].id
            sym = self.symbols.get(v) or self.bound.get(v) or s.Symbol(v, integer=True) if f in ("sum", "prod") else self.symbols.get(v) or s.Symbol(v, real=True)
            old = self.bound.get(v)
            rest = [mlab.fold(a, self) for a in args[2:]]
            self.bound[v] = sym
            keep = len(self.below)
            body = mlab.fold(args[0], self)
            if f in ("sum", "prod") or (f == "integrate" and rest):
                del self.below[keep:]  # what it divides by belongs to the bound variable
            self.bound.pop(v) if old is None else self.bound.__setitem__(v, old)
            want = dict(diff=(0, 1), integrate=(0, 2), sum=(2,), prod=(2,), limit=(1,))[f]
            if len(rest) not in want:
                raise Problem(f"{f} has the wrong number of arguments")
            if f == "diff":
                return s.diff(body, sym, *(rest or [1]))
            if f == "integrate":
                return s.Integral(body, (sym, *rest) if rest else sym)
            if f == "limit":
                return s.Limit(body, sym, rest[0])
            return (s.Sum if f == "sum" else s.Product)(body, (sym, *rest))
        x = [mlab.fold(a, self) for a in args]
        if f in ("log", "ln"):
            return s.log(x[0]) / s.log(x[1]) if len(x) == 2 else s.log(x[0])
        if f == "cbrt":
            return s.sign(x[0]) * s.Abs(x[0]) ** s.Rational(1, 3)
        if f not in self.fn:
            raise Problem(f"unknown function {f}")
        try:
            return self.fn[f](*x)
        except TypeError:
            raise Problem(f"{f} has the wrong number of arguments")


def conditions(texts):
    """[(left, relation, right)] as text, from lines such as 0 < x <= 1 and y != 0."""
    out = []
    for t in texts:
        for part in re.split(r"\band\b|,(?![^(]*\))", t):
            bits = re.split(r"(<=|>=|==|!=|<|>|=)", part.strip())
            if len(bits) < 3 or len(bits) % 2 == 0:
                raise Problem(f"can't read the condition: {mlab.cut(part, 80)}")
            for i in range(0, len(bits) - 2, 2):
                out.append((bits[i].strip(), {"=": "=="}.get(bits[i + 1], bits[i + 1]), bits[i + 2].strip()))
    return out


def facts(conds, kinds):
    """What the conditions say plainly about one variable, so that SymPy can use it."""
    out = []
    for a, r, b in conds:
        if a not in kinds:
            a, b, r = b, a, {"<": ">", ">": "<", "<=": ">=", ">=": "<="}.get(r, r)
        if a in kinds and kinds[a] != "complex":
            try:
                c = Fraction(b)
            except ValueError:
                continue
            if r in (">", ">=") and (c > 0 or (c == 0 and r == ">")):
                out.append((a, dict(positive=True)))
            elif r == ">=" and c == 0:
                out.append((a, dict(nonnegative=True)))
            elif r in ("<", "<=") and (c < 0 or (c == 0 and r == "<")):
                out.append((a, dict(negative=True)))
            elif r == "!=" and c == 0:
                out.append((a, dict(nonzero=True)))
    return out


def read(req):
    kinds, where, steps = {}, [], []
    if req["cmd"] == "step":
        lines = [f"var {v}" for v in req["var"] or []] + [f"where {w}" for w in req["where"] or []] + [req["left"], f"{req['relation']} {req['right']}"]
    else:
        lines = req["path"]["text"].splitlines()
    for i, raw in enumerate(lines, 1):
        line = raw.split("#")[0].strip()
        for bad, good in mlab.NAMES.items():
            line = line.replace(bad, good)
        if not line:
            continue
        word, _, rest = line.partition(" ")
        if word == "var":
            *vs, kind = rest.replace(",", " ").split()
            if kind not in KINDS:
                vs, kind = [*vs, kind], "real"
            for v in vs:
                if not v.isidentifier():
                    raise Problem(f"line {i}: {v} can't be a variable's name")
                kinds[v] = kind
        elif word == "where":
            where.append(rest)
        else:
            rel = next((r for r in RELATIONS if line.startswith(r)), None)
            if not steps and rel:
                raise Problem(f"line {i}: the first line is a formula without a sign before it")
            if steps and not rel:
                raise Problem(f"line {i}: start a step with =, <, <=, > or >=")
            steps.append((i, rel, line[len(rel):].strip() if rel else line))
    if len(steps) < 2:
        raise Problem("a derivation needs at least two lines")
    return kinds, where, steps


# ---------- points ----------

def samples(kinds, conds, extra, rng, how_many):
    """Exact points inside the domain. Mixes easy, big, tiny and negative ones, and those next to the bounds."""
    s = sympy()
    plain_build = Build(kinds)
    tests = [(plain_build.of(a), r, plain_build.of(b)) for a, r, b in conds]
    special = [Fraction(b) for a, r, b in conds for b in (a, b) if re.fullmatch(r"-?\d+(\.\d+)?(/\d+)?", b)]

    def one(kind, n):
        if kind == "complex":
            return (one("real", n), one("real", n + 1))
        if kind in ("integer", "natural"):
            v = rng.choice((n % 7 - 3, rng.randint(-12, 12), rng.randint(-60, 60)))
            return Fraction(abs(v) if kind == "natural" else v)
        v = rng.choice((lambda: Fraction(rng.randint(-40, 40), rng.randint(1, 12)), lambda: Fraction(rng.randint(-10**6, 10**6), 10**6 + 3), lambda: Fraction(rng.randint(-300, 300), 7), lambda: Fraction(rng.choice((-1, 1)), rng.randint(50, 5000))))()
        if special and rng.random() < 0.5:
            v = rng.choice(special) + rng.choice((-1, 1)) * abs(v) / rng.choice((1, 10, 1000))
        if len(special) > 1 and rng.random() < 0.4:
            a, b = rng.sample(special, 2)
            v = a + (b - a) * Fraction(rng.randint(1, 99), 100)
        return abs(v) if kind == "nonnegative" else abs(v) or Fraction(1) if kind == "positive" else v

    def inside(p):
        put = {plain_build.symbols[k]: number(v) for k, v in p.items()}
        for a, r, b in tests:
            d = s.N((a - b).subs(put), 30)
            if not d.is_real and r not in ("==", "!="):
                return False
            if not (d.is_number and {"<": lambda: d < 0, "<=": lambda: d <= 0, ">": lambda: d > 0, ">=": lambda: d >= 0, "==": lambda: d == 0, "!=": lambda: d != 0}[r]()):
                return False
        return True

    def number(v):
        return s.Rational(v[0].numerator, v[0].denominator) + s.I * s.Rational(v[1].numerator, v[1].denominator) if isinstance(v, tuple) else s.Rational(v.numerator, v.denominator)

    def fits(kind, v):
        if isinstance(v, tuple):
            return kind == "complex"
        return not (kind in ("integer", "natural") and v.denominator != 1) and not (kind in ("natural", "nonnegative") and v < 0) and not (kind == "positive" and v <= 0)

    out, seen = [], set()
    for p in [*extra, *({k: one(kind, n) for k, kind in kinds.items()} for n in range(how_many * 60))]:
        key = tuple(sorted(p.items()))
        if key in seen or not all(fits(kinds[k], v) for k, v in p.items()):
            continue
        seen.add(key)
        if inside(p):
            out.append((p, {plain_build.symbols[k]: number(v) for k, v in p.items()}))
        if len(out) >= how_many:
            break
        if not kinds:
            break
    return out


def value(f, at, digits):
    """A number, or None where the formula has no value. Never trusts a sum or an integral that didn't settle."""
    s = sympy()
    import mpmath
    try:
        x = f.subs(at)
        if x.has(s.zoo, s.nan) or x in (s.oo, -s.oo):
            return None
        x = s.N(x, digits, maxn=400)
        if x.has(s.zoo, s.nan, s.oo) or not x.is_number:
            return None
        if x.free_symbols or x.has(s.Integral, s.Sum, s.Product, s.Limit, s.Derivative):
            return NotImplemented
        re_, im_ = x.as_real_imag()
        with mpmath.workdps(digits):
            return mpmath.mpc(mpmath.mpf(str(re_)), mpmath.mpf(str(im_)))
    except (ZeroDivisionError, OverflowError):
        return None
    except (TypeError, ValueError, NotImplementedError, AttributeError, ArithmeticError):
        return NotImplemented


def compare(a, b, rel, digits):
    """True, False or None (too close to say)."""
    import mpmath
    with mpmath.workdps(digits):
        d, size = a - b, max(abs(a), abs(b), mpmath.mpf(1))
        close = abs(d) <= size * mpmath.mpf(10) ** (12 - digits)
        if rel == "=":
            return bool(close)
        if abs(a.imag) > size * mpmath.mpf(10) ** (12 - digits) or abs(b.imag) > size * mpmath.mpf(10) ** (12 - digits):
            return False
        if close:
            return True if rel in ("<=", ">=") else None
        return bool(d.real < 0) if rel in ("<", "<=") else bool(d.real > 0)


# ---------- algebra, in a process of its own because SymPy can think for ever ----------

def algebra(pipe, kinds, conds):
    s = sympy()
    b = Build(kinds, facts(conds, kinds))
    while True:
        try:
            x, rel, y = pipe.recv()
        except (EOFError, OSError):
            return
        try:
            pipe.send(prove(s, b, x, rel, y, conds))
        except Exception:
            pipe.send(None)


def prove(s, b, x, rel, y, conds):
    """'exact': decided by a procedure that can't be wrong about it. 'symbolic': SymPy rewrote it to zero. None: neither."""
    d = b.of(x) - b.of(y)
    v = sorted(d.free_symbols, key=str)
    d0 = d.doit() if d.has(s.Integral, s.Sum, s.Product, s.Limit) else d
    if rel == "=":
        if d0 == 0 and d0 is d:
            return "exact" if plain_rational(s, b, x, y) else "symbolic"
        if d.is_rational_function(*v) and not d.atoms(s.Function) and d.free_symbols and all(c.is_Rational for c in d.atoms(s.Number)) and not d.atoms(s.NumberSymbol):
            return "exact" if s.cancel(s.together(d)) == 0 else None
        for way in (lambda e: s.simplify(e), lambda e: s.simplify(s.expand_log(s.expand_trig(e))), lambda e: s.simplify(e.rewrite(s.exp)), lambda e: s.simplify(s.gammasimp(e.rewrite(s.gamma))), lambda e: s.radsimp(s.simplify(e))):
            try:
                if way(d0) == 0:
                    return "symbolic"
            except Exception:
                pass
        return None
    # One variable, polynomial over the rationals: count its real roots between the bounds. That settles the sign.
    if rel in (">", ">="):
        d = -d
    d = s.expand(d)
    if len(v) == 1 and d.is_polynomial(*v) and all(c.is_Rational for c in s.Poly(d, *v).all_coeffs()) and str(b.symbols[str(v[0])]) == str(v[0]):
        lo, hi, inlo, inhi, other = None, None, True, True, False
        for a, r, c in conds:
            if a != str(v[0]):
                a, c, r = c, a, {"<": ">", ">": "<", "<=": ">=", ">=": "<="}.get(r, r)
            try:
                c = s.Rational(c)
            except (TypeError, ValueError):
                continue
            if a != str(v[0]) or r in ("==", "!="):
                continue
            if r[0] == ">" and (lo is None or c > lo or (c == lo and r == ">")):
                lo, inlo = c, r == ">="
            if r[0] == "<" and (hi is None or c < hi or (c == hi and r == "<")):
                hi, inhi = c, r == "<="
        if lo is None and (v[0].is_positive or v[0].is_nonnegative):
            lo, inlo = s.Integer(0), not v[0].is_positive
        p = s.Poly(d, v[0])
        low, high = lo if lo is not None else -s.oo, hi if hi is not None else s.oo
        # sign changes only at roots of odd multiplicity: strip the even ones for <=
        q = s.Poly(1, v[0])
        for f, m in p.factor_list()[1]:
            if rel in ("<", ">") or m % 2:
                q *= f
        roots = q.count_roots(low, high) if q.degree() > 0 else 0
        for end, in_ in ((lo, inlo), (hi, inhi)):
            if end is not None and q.degree() > 0 and q.eval(end) == 0 and (not in_ or rel in ("<=", ">=")):
                roots -= 1  # a root at the edge does no harm
        if roots == 0:
            mid = (low + high) / 2 if lo is not None and hi is not None else lo + 1 if lo is not None else hi - 1 if hi is not None else s.Integer(0)
            at = p.eval(mid)
            if at == 0:
                at = p.eval(mid + s.Rational(1, 1009))
            if at < 0:
                return "exact"
    return None


def plain_rational(s, b, x, y):
    """Both sides are built from rational numbers and + - * / and whole powers only, so SymPy's zero is a matter of arithmetic."""
    for t in (x, y):
        for n in ast.walk(mlab.tree(t)):
            if isinstance(n, ast.Call) or (isinstance(n, ast.Name) and n.id not in b.symbols):
                return False
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow) and not re.fullmatch(r"-?\d+", ast.unparse(n.right).strip("()")):
                return False
    return True


class Algebra:
    def __init__(self, kinds, conds):
        self.args, self.p = (kinds, conds), None

    def ask(self, x, rel, y, seconds):
        if self.p is None:
            self.pipe, theirs = mp.Pipe()
            self.p = mp.Process(target=algebra, args=(theirs, *self.args), daemon=True)
            self.p.start()
        self.pipe.send((x, rel, y))
        if self.pipe.poll(seconds):
            try:
                return self.pipe.recv()
            except EOFError:
                pass
        self.stop()
        return None

    def stop(self):
        if self.p:
            self.p.terminate()
            self.p.join(5)
            self.p = None


# ---------- the duel ----------

def holes(b, kinds, conds):
    """Points where something that is divided by is zero, for formulas in one variable."""
    s, out = b.s, []
    for f in b.below:
        v = list(f.free_symbols)
        if len(v) != 1 or str(v[0]) not in kinds:
            continue
        try:
            for r in s.Poly(f, v[0]).ground_roots() if f.is_polynomial(v[0]) else []:
                out.append({str(v[0]): Fraction(int(r.p), int(r.q))})
        except (s.PolynomialError, AttributeError, ValueError):
            pass
    return out


def tell(p):
    return ", ".join(f"{k} = {v[0]} + {v[1]}i" if isinstance(v, tuple) else f"{k} = {v}" for k, v in p.items()) or "the numbers themselves"


def apart(x, y):
    """Both values with enough digits to see that they differ."""
    for n in (12, 20, 35, 60, 95):
        if short(x, n) != short(y, n):
            break
    return short(x, n), short(y, n)


def short(z, n=12):
    import mpmath
    if z is None:
        return "no value"
    return mpmath.nstr(z.real, n) if abs(z.imag) < abs(z) * mpmath.mpf(10) ** -25 or z.imag == 0 else mpmath.nstr(z, n)


def duel(kinds, where, steps, points=60, think=12, seed=1):
    """One entry for each step: how it was settled, or where it breaks."""
    s = sympy()
    conds = conditions(where)
    for a, _, c in conds:
        for t in (a, c):
            for n in mlab.names(mlab.tree(t)):
                if n not in kinds and n not in ("pi", "e", "E", "oo"):
                    raise Problem(f"the condition uses {n}, which is no variable")
    b = Build(kinds)
    forms, below = [], []
    for i, rel, t in steps:
        b.below = []
        try:
            forms.append(b.of(t))
        except Problem as e:
            raise Problem(f"line {i}: {e}")
        below.append(list(b.below))
    b.below = [f for fs in below for f in fs]
    single = len(kinds) == 1
    near = holes(b, kinds, conds) if single else []
    if single:  # a strict sign breaks where both sides meet, and random points never land there
        for (_, rel, _), x, y in zip(steps[1:], forms, forms[1:]):
            if rel in ("<", ">"):
                b.below = [x - y]
                near += holes(b, kinds, conds)
        b.below = [f for fs in below for f in fs]
    if 0 < len(kinds) <= 3:
        near += [dict(zip(kinds, map(Fraction, p))) for p in itertools.product((0, 1, -1), repeat=len(kinds)) if "complex" not in kinds.values()]
    pts = samples(kinds, conds, near, random.Random(seed), points if kinds else 1)
    if not pts:
        raise Problem("no point found that meets the conditions. Do they contradict each other?")
    engine, out, gaps = Algebra(kinds, conds), [], set()
    try:
        for n in range(1, len(steps)):
            line, rel, text = steps[n]
            before = steps[n - 1][2]
            left, right = forms[n - 1], forms[n]
            tested, broke, unsure, holds_at = 0, None, 0, []
            for p, at in pts:
                x, y = value(left, at, DIGITS), value(right, at, DIGITS)
                if x is NotImplemented or y is NotImplemented:
                    unsure += 1
                    if unsure > 6 and not tested:
                        break
                    continue
                if x is None and y is None:
                    gaps.add(tell(p))
                    continue
                if x is None or y is None:
                    gaps.add(tell(p))
                    continue
                tested += 1
                ok = compare(x, y, rel, DIGITS)
                if ok is None and s.simplify((left - right).subs(at)) == 0:
                    broke = (0, p, short(x), short(y))  # a strict sign between equal numbers
                if ok is False:
                    # Once more with twice the digits: a real difference stays.
                    x, y = value(left, at, 2 * DIGITS), value(right, at, 2 * DIGITS)
                    if x not in (None, NotImplemented) and y not in (None, NotImplemented) and compare(x, y, rel, 2 * DIGITS) is False:
                        simple = sum(abs(v.numerator) + v.denominator for v in p.values() if not isinstance(v, tuple)) if kinds else 0
                        if broke is None or simple < broke[0]:
                            broke = (simple, p, *apart(x, y))
                elif ok:
                    holds_at.append(p)
            step = dict(line=line, text=mlab.cut(f"{before} {rel} {text}", 300), points=tested)
            if broke:
                step |= dict(state="broken", at=tell(broke[1]), left=broke[2], right=broke[3], hint=hint(holds_at, pts, left, right, value, rel))
            else:
                how = engine.ask(before, rel, text, think)
                step["state"] = how or ("numeric" if tested >= min(5, len(pts)) else "unknown")
                if rel != "=" and how is None and tested >= min(5, len(pts)):
                    step["state"] = "numeric"
            out.append(step)
    finally:
        engine.stop()
    below = sorted({str(f) for f in b.below if not divides_safely(s, f, kinds, conds, pts)})
    return out, sorted(gaps)[:5], below


def divides_safely(s, f, kinds, conds, pts):
    """Whether what is divided by is never zero on the domain, as far as SymPy's plain sign rules can say."""
    b = Build(kinds, facts(conds, kinds))
    return bool(f.subs({s.Symbol(k, **KINDS[v]): b.symbols[k] for k, v in kinds.items()}).is_nonzero)


def hint(good, pts, left, right, value, rel):
    """A plain condition under which the step seems fine."""
    if not good:
        return "it holds at none of the tried points"
    if len(pts[0][0]) == 1:
        k = next(iter(pts[0][0]))
        good = [p[k] for p in good if not isinstance(p[k], tuple)]
        bad = [p[k] for p, at in pts if not isinstance(p[k], tuple) and p[k] not in good and value(left, at, 30) not in (None, NotImplemented) and value(right, at, 30) not in (None, NotImplemented)]
        if good and bad:
            for name, test in (("> 0", lambda v: v > 0), (">= 0", lambda v: v >= 0), ("< 0", lambda v: v < 0), ("<= 0", lambda v: v <= 0), (">= 1", lambda v: v >= 1), ("<= 1", lambda v: v <= 1)):
                if all(map(test, good)) and not any(map(test, bad)):
                    return f"at the tried points it holds just when {k} {name}"
    return f"it holds at {len(good)} of {len(pts)} tried points: a condition is missing, or it is wrong"


def run(req):
    kinds, where, steps = read(req)
    out, gaps, below = duel(kinds, where, steps, req["points"], req["think"], req["seed"])
    first = next((x for x in out if x["state"] == "broken"), None)
    said = req.get("say") or mlab.cut(f"{steps[0][2]} {chain([r for _, r, _ in steps[1:]])} {steps[-1][2]}", 300)
    domain = ", ".join([f"{k} {v}" for k, v in kinds.items()] + where) or "numbers only"
    lines = []
    for n, x in enumerate(out, 1):
        lines.append(f"step {n} (line {x['line']}): {dict(broken='BROKEN', exact='exact, by arithmetic', symbolic='yes, by algebra', numeric='only at points', unknown='could not tell')[x['state']]}"
                     + (f" at {x['at']}: {x['left']} against {x['right']}; {x['hint']}" if x["state"] == "broken" else f", {x['points']} points") + f"   {mlab.cut(x['text'], 110)}")
    details = dict(steps=out, domain=domain, undefined_at=gaps)
    assumes = [f"{f} is not 0" for f in below[:6]]
    covers = f"{len(out)} steps, up to {req['points']} points each with {DIGITS} digits, domain: {domain}"
    title = f"{said}   for {domain}"
    if gaps:
        lines.append(f"no value on one side at {gaps[0]}" + (f" and {len(gaps) - 1} more points" if len(gaps) > 1 else "") + ": leave it out of the domain or treat it by itself")
    states = {x["state"] for x in out}
    if first:
        n = out.index(first) + 1
        rec = [("found", dict(claim=mlab.cut(first["text"], 200), where=mlab.cut(domain, 120), at=mlab.cut(f"{first['at']}: {first['left']} against {first['right']}", 200), how="formula duel", exact=True, smallest=False))]
        return result(FAIL, "refutation", f"Step {n} is wrong (line {first['line']}): {mlab.cut(first['text'], 160)}", lines, f"Repair step {n} first: {first['hint']}. Later steps are checked by themselves, each from the line before it.", covers, assumes, details, rec, title, key=[FAIL, n])
    if "unknown" in states:
        return result(OPEN, "none", "At least one step could not be checked either way.", lines, "Split that step, or write its sum or integral in closed form.", covers, assumes, details, claim=title)
    if states == {"exact"}:
        return result(PASS, "proof", "Every step holds, by exact arithmetic.", lines, "Name what it divides by as conditions." if assumes else "Use it as evidence for the lemma.", covers, assumes, details, claim=title)
    if "numeric" in states:
        return result(PASS, "test", "No step breaks at any tried point, but not every step is proved.", lines, "Steps marked 'only at points' need an argument. For an inequality on a box: certify.py bound.", covers, assumes, details, claim=title)
    return result(PASS, "argument", "Every step holds by algebra and at every tried point.", lines, "SymPy's rewriting is strong evidence, no formal proof. Give the reason for each step in the lemma's argument.", covers, assumes, details, claim=title)


def chain(rels):
    """What a row of relations says about its two ends."""
    kinds = {r[0] for r in rels if r != "="}
    if not kinds:
        return "="
    if len(kinds) > 1:
        return "?"
    k = kinds.pop()
    return k if k in rels else k + "="


# ---------- planted cases ----------

WRONG = [  # derivation, the first wrong step
    ("var x real\nsqrt(x**2)\n= x", 1), ("var x real\nwhere x != 0\natan(x) + atan(1/x)\n= pi/2", 1), ("var x y complex\nlog(x*y)\n= log(x) + log(y)", 1),
    ("var a b real\n(a+b)**3\n= a**3 + 3*a**2*b + 3*a*b**2 + b**3\n= a**3 + 3*a*b*(a - b) + b**3", 2), ("var x real\n(x**2)**(1/2)\n= abs(x)\n= x", 2),
    ("var x real\nwhere x > 0\nlog(x**2)\n= 2*log(x)\n= log(2*x)", 2), ("var n natural\nwhere n >= 1\nsum(k**2,k,1,n)\n= n*(n+1)*(2*n+1)/6\n= (2*n**3 + 3*n**2 + 1)/6", 2),
    ("var x real\ndiff(x*sin(x),x)\n= sin(x) + x*cos(x)\n= sin(x) - x*cos(x)", 2), ("var x real\nsin(x)**2\n<= 1\n< 1", 2), ("var x complex\nsqrt(x**2)\n= x", 1), ("var x real\nexp(x)\n>= 1 + x\n>= 1", 2),
    ("var x real\nasin(sin(x))\n= x", 1), ("var x y real\nsqrt(x**2 + y**2)\n>= (x + y)/2\n>= sqrt(x*y)", 2), ("var x real\nwhere x > 0\nx\n>= log(x)\n>= 1 - 1/x\n>= log(x)", 3),
    ("var x real\n(x - 1/3)**2\n> 0", 1), ("var x y real\n(x+y)**2\n>= 0\n> -x**2 - y**2", 2), ("exp(pi*sqrt(163))\n= 262537412640768744", 1), ("var x real\nwhere x > 0\nx**(1/2)*x**(1/3)\n= x**(5/6)\n= x**(1/6)", 2),
]
RIGHT = [
    ("var x real\nsqrt(x**2)\n= abs(x)", "argument"), ("var x real\nwhere x > 0\natan(x) + atan(1/x)\n= pi/2", None), ("var x real\nwhere x < 0\natan(x) + atan(1/x)\n= -pi/2", None), ("var x real\nwhere x != 0\nlog(x**2)\n= 2*log(abs(x))", None),
    ("var a b real\n(a+b)**3\n= a**3 + b**3 + 3*a*b*(a+b)", "proof"), ("var n natural\nwhere n >= 1\nsum(k**3,k,1,n)\n= (n*(n+1)/2)**2", None), ("var x real\nwhere x > 0, x < 1\nlog(x)\n<= x - 1\n< 0", None),
    ("var x real\nwhere x != 1\n(x**2-1)/(x-1)\n= x + 1", "proof"), ("var x real\nsin(x)**2 + cos(x)**2\n= 1", "argument"), ("var x real\nwhere -1 <= x <= 1\ncos(asin(x))\n= sqrt(1 - x**2)", None), ("var z complex\nabs(z)**2\n= z*conj(z)", None),
    ("var x y positive\nlog(x*y)\n= log(x) + log(y)", None), ("var x real\nx**2 + 1\n>= 2*x", "proof"), ("var x real\nwhere 0 < x < 1\nx**3\n< x**2\n< x", "proof"), ("var x real\ntanh(x)\n= (exp(2*x)-1)/(exp(2*x)+1)", None), ("integrate(1/(1+t**2),t,0,1)\n= pi/4", None),
    ("var x real\nwhere x >= 1\nacosh(x)\n= log(x + sqrt(x**2-1))", None), ("var x real\nexp(x)\n>= 1 + x", "test"),
]


def selftest(req):
    bad, caught, alarms = [], 0, 0
    base = dict(cmd="check", points=24, think=10, seed=2)
    for text, step in WRONG:
        r = run({**base, "path": dict(file="t", text=text)})
        ok = r["key"] == [FAIL, step]
        caught += ok
        if not ok:
            bad.append(f"missed: {text!r} -> {r['headline']} {r['key']}")
    for text, strength in RIGHT:
        r = run({**base, "path": dict(file="t", text=text)})
        alarms += r["verdict"] == FAIL
        if r["verdict"] != PASS or (strength and r["strength"] != strength):
            bad.append(f"wrong about: {text!r} -> {r['headline']} ({r['strength']})")
    for text in ("x.y", "__import__('os')", "[1]", "'a'", "f(x=1)", "lambda: 1", "1 if 1 else 2"):
        try:
            Build({"x": "real"}).of(text)
            bad.append(f"let in: {text}")
        except Problem:
            pass
    r = run({**base, "path": dict(file="t", text="var x real\n(x**2-1)/(x-1)\n= x + 1")})
    if not r["assumes"] or not r["details"]["undefined_at"]:
        bad.append("a hole at x = 1 wasn't named")
    return result(FAIL if bad else PASS, "none", "duel.py selftest: " + ("FAILED" if bad else "fine"), [f"wrong derivations caught at the right step: {caught} of {len(WRONG)}", f"right ones called wrong: {alarms} of {len(RIGHT)}", *bad])


if __name__ == "__main__":
    p = mlab.parser("duel.py", ABOUT, EPILOG)
    sub = p.add_subparsers(dest="cmd")
    c = mlab.common(sub.add_parser("check", help="a derivation in a file"))
    c.add_argument("path")
    s = mlab.common(sub.add_parser("step", help="one step"))
    s.add_argument("left")
    s.add_argument("right")
    s.add_argument("--relation", default="=", choices=RELATIONS)
    s.add_argument("--var", action="append", help='"x real", "n natural"')
    s.add_argument("--where", action="append", help='"x > 0"')
    for q in (c, s):
        q.add_argument("--say", help="the claim in words, for the record")
        q.add_argument("--points", type=int, default=60)
        q.add_argument("--think", type=float, default=15, help="seconds of algebra for a step")
        q.add_argument("--seed", type=int, default=1)
    sub.add_parser("selftest", help="planted derivations, wrong and right ones")
    raise SystemExit(mlab.main("duel.py", p, dict(check=run, step=run, selftest=selftest), files=["path"]))
