# /// script
# requires-python = ">=3.12,<3.15"
# dependencies = ["python-flint==0.9.0"]
# ///
"""Certified numbers: ball arithmetic (Arb, through python-flint). Every number comes with a bound on its error that is guaranteed, not hoped for."""
import sys
sys.dont_write_bytecode = True  # a mod's files have to stay as the user approved them
import heapq, re, time
from fractions import Fraction
from flint import acb, arb, arb_series, ctx, fmpq, fmpq_poly
import mlab
from mlab import FAIL, OPEN, PASS, Problem, result

ABOUT = "Numbers with guaranteed error bounds: values, comparisons, all roots on an interval, integrals, and the least and greatest value on a box."
EPILOG = """examples:
  certify.py value "exp(pi*sqrt(163))" --digits 40
  certify.py compare "exp(pi*sqrt(163))" "<" "262537412640768744"
  certify.py roots "cos(x) - x" --on x=0..1
  certify.py integral "exp(-x**2)" --on x=0..1 --digits 30
  certify.py bound "x*exp(-x)" --on x=0..10
  certify.py bound "x**4 + y**4 - 4*x*y + 3" --on x=-2..2 --on y=-2..2 --show ">= 0.9"
functions: sqrt cbrt exp log(x) log(x,base) sin cos tan cot asin acos atan sinh cosh tanh asinh acosh atanh abs sign floor ceil min max gamma erf zeta. Constants: pi e gamma_e. 0.1 is exactly one tenth."""


def q(f):
    return arb(fmpq(f.numerator, f.denominator))


class Real:
    """Formulas over real balls. A place where a function has no value gives nan, never a wrong number."""

    def __init__(self, put):
        self.put = put

    def num(self, f):
        return q(f)

    def name(self, n):
        if n in self.put:
            return self.put[n]
        if n not in ("pi", "e", "E", "gamma_e"):
            raise Problem(f"nobody said what {n} is. Give its range with --on {n}=0..1")
        return self.constant(n)

    def constant(self, n):
        return arb.pi() if n == "pi" else arb.const_e() if n in ("e", "E") else arb.const_euler()

    def neg(self, x):
        return -x

    def bin(self, op, a, b):
        x = mlab.fold(a, self)
        if op == "**":
            p = exact(b)
            if p is not None and p.denominator == 1 and abs(p) <= 100000:
                return self.whole(x, int(p))
            if p == Fraction(1, 2):
                return self.fn("sqrt", x)
            return self.fn("exp", mlab.fold(b, self) * self.fn("log", x))
        y = mlab.fold(b, self)
        if op == "%":
            raise Problem("% can't be used here")
        return x + y if op == "+" else x - y if op == "-" else x * y if op == "*" else x / y

    def whole(self, x, n):
        y = x ** abs(n)
        if n % 2 == 0 and isinstance(y, arb):
            y = y.nonnegative_part()
        return y if n >= 0 else 1 / y

    def call(self, f, args):
        x = [mlab.fold(a, self) for a in args]
        if f in ("log", "ln"):
            return self.fn("log", x[0]) / self.fn("log", x[1]) if len(x) == 2 else self.fn("log", x[0])
        if f in ("min", "max") and len(x) >= 2:
            out = x[0]
            for y in x[1:]:
                out = self.two(f, out, y)
            return out
        if len(x) != 1:
            raise Problem(f"{f} takes one value")
        return self.fn(f, x[0])

    def two(self, f, x, y):
        return x.min(y) if f == "min" else x.max(y)

    def fn(self, f, x):
        f = {"arcsin": "asin", "arccos": "acos", "arctan": "atan", "Abs": "abs"}.get(f, f)
        if f == "abs":
            return abs(x)
        if f == "sign":
            return x.sgn()
        if f == "cbrt":
            return x.root(3) if x >= 0 else -((-x).root(3)) if x <= 0 else abs(x).upper().root(3).union(-abs(x).upper().root(3))
        if f in ("exp", "log", "sqrt", "sin", "cos", "tan", "cot", "asin", "acos", "atan", "sinh", "cosh", "tanh", "asinh", "acosh", "atanh", "floor", "ceil", "gamma", "erf", "zeta"):
            return getattr(x, f)()
        raise Problem(f"unknown function {f}")


class Complex(Real):
    """For integrals: near a branch cut it has to answer nan when asked for an analytic function, or the integral would be wrong."""

    def __init__(self, put, analytic):
        self.put, self.a = put, analytic

    def num(self, f):
        return acb(q(f))

    def constant(self, n):
        return acb(super().constant(n))

    def two(self, f, x, y):
        return (x.real_min if f == "min" else x.real_max)(y, analytic=self.a)

    def fn(self, f, x):
        f = {"arcsin": "asin", "arccos": "acos", "arctan": "atan", "Abs": "abs"}.get(f, f)
        a, i = self.a, acb(0, 1)
        log, sqrt = (lambda z: z.log(analytic=a)), (lambda z: z.sqrt(analytic=a))
        if f in ("log", "sqrt"):
            return dict(log=log, sqrt=sqrt)[f](x)
        if f in ("abs", "floor", "ceil", "sign"):
            return getattr(x, {"abs": "real_abs", "floor": "real_floor", "ceil": "real_ceil", "sign": "real_sgn"}[f])(analytic=a)
        if f == "cbrt":
            return x.real_sgn(analytic=a) * (log(x.real_abs(analytic=a)) / 3).exp()
        if f in ("asin", "acos", "atan", "asinh", "acosh", "atanh"):
            if not a:
                return getattr(x, f)()
            # Written with log and sqrt, which know their cuts.
            s = lambda z: -i * log(i * z + sqrt(1 - z * z))
            return dict(asin=lambda: s(x), acos=lambda: acb.pi() / 2 - s(x), atan=lambda: (log(1 + i * x) - log(1 - i * x)) / (2 * i), asinh=lambda: log(x + sqrt(x * x + 1)),
                        acosh=lambda: log(x + sqrt(x + 1) * sqrt(x - 1)), atanh=lambda: (log(1 + x) - log(1 - x)) / 2)[f]()
        if f in ("exp", "sin", "cos", "tan", "cot", "sinh", "cosh", "tanh", "gamma", "erf", "zeta"):
            return getattr(x, f)()
        raise Problem(f"unknown function {f}")


class Rough(Exception):
    """This formula has no derivative here that we can bound."""


class Slope(Real):
    """Value and derivative together, as pairs of balls (forward differentiation)."""

    def num(self, f):
        return (q(f), arb(0))

    def constant(self, n):
        return (super().constant(n), arb(0))

    def neg(self, x):
        return (-x[0], -x[1])

    def bin(self, op, a, b):
        x = mlab.fold(a, self)
        if op == "**":
            p = exact(b)
            if p is not None and p.denominator == 1 and abs(p) <= 100000:
                n = int(p)
                return (self.whole(x[0], n), n * self.whole(x[0], n - 1) * x[1]) if n else (arb(1), arb(0))
            if p == Fraction(1, 2):
                return self.fn("sqrt", x)
            y, l = mlab.fold(b, self), self.fn("log", x)
            return self.fn("exp", (y[0] * l[0], y[1] * l[0] + y[0] * l[1]))
        y = mlab.fold(b, self)
        if op == "+":
            return (x[0] + y[0], x[1] + y[1])
        if op == "-":
            return (x[0] - y[0], x[1] - y[1])
        if op == "*":
            return (x[0] * y[0], x[1] * y[0] + x[0] * y[1])
        if op == "/":
            return (x[0] / y[0], (x[1] * y[0] - x[0] * y[1]) / (y[0] * y[0]))
        raise Rough

    def call(self, f, args):
        if f in ("log", "ln") and len(args) == 2:
            x, y = (self.fn("log", mlab.fold(a, self)) for a in args)
            return (x[0] / y[0], (x[1] * y[0] - x[0] * y[1]) / (y[0] * y[0]))
        if f in ("min", "max", "floor", "ceil", "sign", "cbrt", "zeta"):
            raise Rough
        return super().call(f, args)

    def fn(self, f, x):
        v, d = x
        f = {"arcsin": "asin", "arccos": "acos", "arctan": "atan", "Abs": "abs"}.get(f, f)
        if f == "abs":
            if v > 0:
                return (v, d)
            if v < 0:
                return (-v, -d)
            raise Rough
        y = Real({}).fn(f, v)
        by = dict(exp=lambda: y, log=lambda: 1 / v, sqrt=lambda: 1 / (2 * y), sin=lambda: v.cos(), cos=lambda: -v.sin(), tan=lambda: 1 + y * y, cot=lambda: -1 - y * y, asin=lambda: 1 / (1 - v * v).sqrt(), acos=lambda: -1 / (1 - v * v).sqrt(),
                  atan=lambda: 1 / (1 + v * v), sinh=lambda: v.cosh(), cosh=lambda: v.sinh(), tanh=lambda: 1 - y * y, asinh=lambda: 1 / (1 + v * v).sqrt(), acosh=lambda: 1 / (v * v - 1).sqrt(), atanh=lambda: 1 / (1 - v * v),
                  gamma=lambda: y * v.digamma(), erf=lambda: 2 / arb.pi().sqrt() * (-(v * v)).exp())
        if f not in by:
            raise Rough
        return (y, by[f]() * d)


class Poly(Real):
    """An exact polynomial with rational coefficients, or Rough."""

    def __init__(self, var):
        self.var = var

    def num(self, f):
        return fmpq_poly([fmpq(f.numerator, f.denominator)])

    def name(self, n):
        if n != self.var:
            raise Rough
        return fmpq_poly([0, 1])

    def bin(self, op, a, b):
        x = mlab.fold(a, self)
        if op == "**":
            p = exact(b)
            if p is None or p.denominator != 1 or not 0 <= p <= 500 or x.degree() * p > 500:
                raise Rough
            return x ** int(p)
        y = mlab.fold(b, self)
        if op == "/":
            if y.degree() != 0:
                raise Rough
            return x / y[0]
        if op == "%":
            raise Rough
        return x + y if op == "+" else x - y if op == "-" else x * y

    def call(self, f, args):
        raise Rough


class Exact(Real):
    def num(self, f):
        return f

    def name(self, n):
        raise Rough

    def bin(self, op, a, b):
        x, y = mlab.fold(a, self), mlab.fold(b, self)
        if op == "**":
            if y.denominator != 1 or abs(y) > 10000 or (x == 0 and y < 0):
                raise Rough
            return x ** int(y)
        if op == "%" or (op == "/" and y == 0):
            raise Rough
        return x + y if op == "+" else x - y if op == "-" else x * y if op == "*" else x / y

    def call(self, f, args):
        raise Rough


def exact(node):
    """The rational number a formula is, when that is plain arithmetic."""
    try:
        return Fraction(mlab.fold(node, Exact({})))
    except Rough:
        return None


def show(x, digits):
    if not x.is_finite():
        return "no value"
    return x.str(digits)


def ends(req, need=None):
    """{name: (lo, hi)} as exact fractions, each widened by a hair when an end isn't rational."""
    out, inner = {}, {}
    for t in req["on"] or []:
        m = re.fullmatch(r"\s*(\w+)\s*=\s*(.+?)\s*\.\.\s*(.+?)\s*", t)
        if not m:
            raise Problem(f'--on "{t}": write it as x=0..1')
        pair, wide = [], []
        for text, side in ((m[2], -1), (m[3], 1)):
            node = mlab.tree(text)
            v = exact(node)
            if v is None:
                ctx.prec = 200
                b = mlab.fold(node, Real({}))
                if not b.is_finite():
                    raise Problem(f"{text} is no number. An endless range has to be cut: bound the tail by hand.")
                pair.append(frac(b.upper() if side > 0 else b.lower()))
                wide.append(frac(b.lower() if side > 0 else b.upper()))
            else:
                pair.append(v)
                wide.append(v)
        if pair[0] >= pair[1]:
            raise Problem(f'--on "{t}": the end has to be after the start')
        out[m[1]], inner[m[1]] = tuple(pair), tuple(wide)
    if need and len(out) != need:
        raise Problem("give exactly one range, as --on x=0..1")
    return out, inner


def frac(x):
    m, e = x.man_exp()
    return Fraction(int(m)) * Fraction(2) ** int(e)


def ball(lo, hi):
    return q(lo).union(q(hi))


def is_value(req):
    node, digits = mlab.tree(req["formula"]), req["digits"]
    if mlab.names(node) - {"pi", "e", "E", "gamma_e"}:
        raise Problem("a value has no variables. For a range use bound.")
    prec = max(64, int(digits * 3.4) + 32)
    while True:
        ctx.prec = prec
        x = mlab.fold(node, Real({}))
        if x.is_finite() and x.rel_accuracy_bits() >= digits * 3.33 or x.is_exact() and x.is_finite():
            return x
        prec *= 2
        if prec > 60000:
            return x


def value(req):
    if not 1 <= req["digits"] <= 5000:
        raise Problem("--digits: from 1 to 5000")
    x = is_value(req)
    if not x.is_finite():
        return result(OPEN, "none", "This formula has no finite value that could be certified.", ["a division by something that may be zero, a log or root of something that may be negative, or a pole"], "Look at the parts one by one.", claim=req["formula"])
    n = x.unique_fmpz()
    lines = [f"guaranteed: {show(x, req['digits'])}"]
    if n is not None and x.is_exact():
        lines.append(f"it is exactly {n}")
    elif not x.contains_integer():
        lines.append(f"it is certainly no whole number (between {int(x.floor().unique_fmpz() or 0)} and {int(x.ceil().unique_fmpz() or 0)})")
    said = f"{req['formula']} = {show(x, min(req['digits'], 40))}"
    return result(PASS, "proof", said, lines, "To compare two numbers: certify.py compare.", f"one number, error at most {x.rad().str(3, radius=False)}", claim=said, details=dict(value=show(x, min(req["digits"], 200))), key=[PASS, "proof", show(x, 15)])


def compare(req):
    a, b, op = mlab.tree(req["left"]), mlab.tree(req["right"]), req["relation"]
    said = f"{req['left']} {op} {req['right']}"
    ea, eb = exact(a), exact(b)
    sign, prec = None, 64
    if ea is not None and eb is not None:
        sign = (ea > eb) - (ea < eb)
        line = "both sides are fractions, compared exactly"
    else:
        while prec <= 40000 and sign is None:
            ctx.prec = prec
            d = mlab.fold(a, Real({})) - mlab.fold(b, Real({}))
            sign = 1 if d > 0 else -1 if d < 0 else None
            prec *= 2
        if not d.is_finite():
            return result(OPEN, "none", "One side has no value that could be certified.", claim=said)
        if sign is None:
            return result(OPEN, "test", f"The two agree to about {int(prec / 2 * 0.3)} digits, so no comparison can decide it.", [], "If they are equal, that needs algebra: duel.py step. Ball arithmetic can never prove two numbers equal.", claim=said)
        line = f"left minus right is {show(d, 12)}"
    ok = {"<": sign < 0, "<=": sign <= 0, ">": sign > 0, ">=": sign >= 0, "=": sign == 0, "!=": sign != 0}[op]
    if ok:
        return result(PASS, "proof", f"Certain: {said}", [line], "Use it as evidence for the lemma.", "this one comparison", claim=said)
    return result(FAIL, "refutation", f"Wrong: {said}", [line], "Turn the sign round, or look for the mistake before it.", "this one comparison", claim=said,
                  records=[("found", dict(claim=mlab.cut(said, 200), where="two numbers", at=line, how="certified numbers", exact=True, smallest=False))])


def one_var(req):
    node = mlab.tree(req["formula"])
    (rng, inner) = ends(req, 1)
    var = next(iter(rng))
    if mlab.names(node) - {var, "pi", "e", "E", "gamma_e"}:
        raise Problem(f"the formula has other variables than {var}")
    return node, var, rng[var], inner[var]


def roots(req):
    node, var, (lo, hi), inner = one_var(req)
    digits, said = req["digits"], f"the roots of {req['formula']} for {req['on'][0]}"
    ctx.prec = max(80, int(digits * 3.4) + 40)
    try:
        poly = mlab.fold(node, Poly(var))
    except Rough:
        poly = None
    if poly is not None and inner == (lo, hi):
        if poly.degree() < 0:
            return result(OPEN, "none", "The formula is zero everywhere.", claim=said)
        found, whole = [], poly.numer()
        for r, m in whole.complex_roots() if whole.degree() > 0 else []:
            if r.imag.is_zero():
                x = r.real
                inside = x > q(lo) and x < q(hi)
                if not inside and not (x < q(lo) or x > q(hi)):  # it touches an end: decide there exactly
                    inside = any(poly(fmpq(v.numerator, v.denominator)) == 0 and x.contains(q(v)) for v in (lo, hi))
                if inside:
                    found.append((x, m))
        found.sort(key=lambda p: frac(p[0].mid()))
        lines = [f"{var} = {show(x, digits)}" + (f", {m} times" if m > 1 else "") for x, m in found[:50]]
        return result(PASS, "proof", f"Exactly {len(found)} real root{'s' * (len(found) != 1)} there. None is missing.", lines, "", f"the whole range {req['on'][0]}, the polynomial treated exactly", claim=said, details=dict(roots=[show(x, min(digits, 40)) for x, _ in found[:50]], times=[int(m) for _, m in found[:50]]), key=[PASS, len(found)])
    todo, found, unsure, end = [(lo, hi)], [], [], time.perf_counter() + req["seconds"]
    smallest = (hi - lo) / 2**60
    steps = 0
    while todo:
        a, b = todo.pop()
        steps += 1
        if time.perf_counter() > end or steps > 400000:
            unsure += [(a, b), *todo]
            break
        x = ball(a, b)
        y = mlab.fold(node, Real({var: x}))
        if y.is_finite() and not y.contains(0):
            continue
        slope = None
        try:
            v, slope = mlab.fold(node, Slope({var: (x, arb(1))}))
            mid = (a + b) / 2
            z = mlab.fold(node, Real({var: q(mid)})) + slope * (x - q(mid))
            if z.is_finite() and not z.contains(0):
                continue
        except Rough:
            pass
        if slope is not None and slope.is_finite() and not slope.contains(0):
            u, w = (sign_at(node, var, v) for v in (a, b))
            if u and w:
                if u != w:
                    found.append(refine(node, var, a, b, u, digits))
                continue
            if u == 0 or w == 0:  # exactly at a cut: that is the only root here
                found.append(q(a if u == 0 else b))
                continue
        if b - a < smallest:
            unsure.append((a, b))
            continue
        cut = a + (b - a) * Fraction(503, 1009)  # an odd place, so that a root is rarely right on the cut
        todo += [(cut, b), (a, cut)]
    joined = []
    for a, b in sorted(unsure):
        if joined and a <= joined[-1][1]:
            joined[-1] = (joined[-1][0], max(b, joined[-1][1]))
        else:
            joined.append((a, b))
    seen = []
    for x in sorted(found, key=lambda x: frac(x.mid())):
        if not (seen and x.is_exact() and seen[-1].overlaps(x)):  # a root on a cut is met from both sides
            seen.append(x)
    lines = [f"{var} = {show(x, digits)}, the only one near there" for x in seen[:50]]
    lines += [f"can't tell between {show(q(a), 15)} and {show(q(b), 15)}: a double root, a jump, a pole or a place without a value" for a, b in joined[:10]]
    details = dict(roots=[show(x, min(digits, 40)) for x in seen[:50]], unsure=len(joined))
    if joined:
        return result(OPEN, "test", f"{len(seen)} certain root{'s' * (len(seen) != 1)}, and {len(joined)} place{'s' * (len(joined) != 1)} it can't decide.", lines, "Look at those places: factor the double root out, or leave out the pole.", f"the rest of {req['on'][0]}", claim=said, details=details, key=[OPEN, len(seen)])
    return result(PASS, "proof", f"Exactly {len(seen)} root{'s' * (len(seen) != 1)} there. None is missing.", lines, "", f"the whole range {req['on'][0]}, in {steps} pieces", claim=said, details=details, key=[PASS, len(seen)])


def sign_at(node, var, v):
    """1, -1, 0 for certainly zero, None when it can't tell."""
    keep = ctx.prec
    try:
        for p in (keep, keep * 4):
            ctx.prec = p
            y = mlab.fold(node, Real({var: q(v)}))
            if y > 0 or y < 0:
                return 1 if y > 0 else -1
        return 0 if y.is_zero() else None
    finally:
        ctx.prec = keep


def refine(node, var, a, b, left, digits):
    goal = Fraction(1, 10 ** (digits + 2)) * max(abs(a), abs(b), Fraction(1, 10**6))
    while b - a > goal:
        m = (a + b) / 2
        s = sign_at(node, var, m)
        if s == 0:
            return q(m)
        if s is None:
            break
        a, b = (m, b) if s == left else (a, m)
        if m.denominator > 1 << (ctx.prec + 64):
            break
    return ball(a, b)


def integral(req):
    node, var, _, _ = one_var(req)
    m = re.fullmatch(r"\s*\w+\s*=\s*(.+?)\s*\.\.\s*(.+?)\s*", req["on"][0])
    digits, prec, x = req["digits"], max(64, int(req["digits"] * 3.4) + 30), None
    said, end = f"the integral of {req['formula']} for {req['on'][0]}", time.perf_counter() + req["seconds"]
    while time.perf_counter() < end and prec < 20000:
        ctx.prec = prec
        a, b = (mlab.fold(mlab.tree(t), Real({})) for t in (m[1], m[2]))
        x = acb.integral(lambda z, an: mlab.fold(node, Complex({var: z}, an)), acb(a), acb(b), eval_limit=200000)
        if x.real.is_finite() and (x.real.rel_accuracy_bits() >= digits * 3.3 or x.real.rad() < arb(10) ** -digits):
            break
        if not x.real.is_finite() and prec > 500:
            break
        prec *= 2
    if x is None or not x.real.is_finite():
        return result(OPEN, "none", "No bound could be certified.", ["the function has no bounded value somewhere on the range, often at an end"], "Cut the bad end off and bound that piece by hand, or change the variable.", claim=said)
    if not x.imag.contains(0):
        return result(OPEN, "none", "The function isn't real on the whole range.", claim=said)
    x = x.real
    good = x.rel_accuracy_bits() >= digits * 3.3 or x.rad() < arb(10) ** -digits
    return result(PASS, "proof", f"The integral is {show(x, min(digits, 40))}", [f"guaranteed: {show(x, digits)}"] + ([] if good else ["fewer digits than asked for: more --seconds, or split it where the function has a corner"]), "", f"the whole range {req['on'][0]}, error at most {x.rad().str(3, radius=False)}",
                  claim=f"{said} is {show(x, min(digits, 40))}", details=dict(value=show(x, min(digits, 200))), key=[PASS, show(x, 8)])


def bound(req):
    node = mlab.tree(req["formula"])
    rng, inner = ends(req)
    loose = mlab.names(node) - set(rng) - {"pi", "e", "E", "gamma_e"}
    if not rng or loose:
        raise Problem(f"give a range for each variable: --on {next(iter(loose), 'x')}=0..1")
    ctx.prec = 80
    where, said = ", ".join(req["on"]), None
    goal = None
    if req["show"]:
        m = re.fullmatch(r"\s*(<=|>=|<|>)\s*(.+)", req["show"])
        if not m:
            raise Problem('--show takes ">= 0" or the like')
        c = mlab.fold(mlab.tree(m[2]), Real({}))
        goal, said = (m[1], c, m[2]), f"{req['formula']} {m[1]} {m[2]} for {where}"
        low = search(node, rng, inner, m[1][0] == "<", req["seconds"], c, m[1])
        if low["state"] == "proved":
            return result(PASS, "proof", f"Certain: {said}", [f"split into {low['boxes']} boxes, each bounded"], "Use it as evidence for the lemma.", f"the whole box {where}", claim=said, key=[PASS, "proof"])
        if low["state"] == "broken":
            at = ", ".join(f"{k} = {v}" for k, v in low["at"].items())
            return result(FAIL, "refutation", f"Wrong: at {at} it is {show(low['value'], 12)}", [said], "Tighten the box, or weaken the bound to what is true: run bound without --show.", "one point, certified", claim=said, details=dict(counterexample=low["at"]),
                          records=[("found", dict(claim=mlab.cut(said, 200), where=mlab.cut(where, 120), at=at, how="certified numbers", exact=True, smallest=False))], key=[FAIL, "refutation"])
        return result(OPEN, "test", "Not settled: the function comes so near the bound that boxes can't decide.", [f"still open near {low['near']}", f"{low['boxes']} boxes"], "If it touches the bound there, factor that out by hand (a square, say), or prove it outside a small box and treat the point itself.", f"most of {where}", claim=said, key=[OPEN])
    a = search(node, rng, inner, False, req["seconds"] / 2)
    b = search(node, rng, inner, True, req["seconds"] / 2)
    lines, details = [], {}
    for name, r in (("least", a), ("greatest", b)):
        if r["state"] == "none":
            return result(OPEN, "none", "No bound could be certified: the function has no bounded value somewhere on the box.", [f"near {r['near']}"], "Cut that place out of the box.", claim=f"bounds of {req['formula']} for {where}")
        lines.append(f"{name} value: between {down(r['low'], 12)} and {up(r['high'], 12)}, near {', '.join(f'{k} = {float(v):.6g}' for k, v in r['at'].items())}")
        details[name] = [down(r["low"], 12), up(r["high"], 12)]
    said = f"{details['least'][0]} <= {req['formula']} <= {details['greatest'][1]} for {where}"
    return result(PASS, "proof", f"Certain: {said}", lines, "", f"the whole box {where}, {a['boxes'] + b['boxes']} boxes", claim=said, details=details)


def rounded(x, digits, up_):
    """A decimal on the safe side of a ball."""
    f = frac(x.upper() if up_ else x.lower())
    if f == 0:
        return "0"
    e = digits - 1 - len(str(int(abs(f)))) if abs(f) >= 1 else digits
    n = f * Fraction(10) ** e
    n = -((-n.numerator) // n.denominator) if up_ else n.numerator // n.denominator
    s = str(abs(n)).rjust(e + 1, "0") if e > 0 else str(abs(n) * 10 ** (-e))
    s = (s[:-e] + "." + s[-e:]).rstrip("0").rstrip(".") if e > 0 else s
    return ("-" if n < 0 else "") + s


def down(x, d):
    return rounded(x, d, False)


def up(x, d):
    return rounded(x, d, True)


def search(node, rng, inner, flip, seconds, c=None, rel=None):
    """Branch and bound for the least value of f (of -f with flip). With c: shows f rel c on the whole box, or finds a point where it fails."""
    names, end = list(rng), time.perf_counter() + seconds

    def f(box):
        """A certain lower bound on the box, or None."""
        put = {k: ball(*box[i]) for i, k in enumerate(names)}
        y = mlab.fold(node, Real(put))
        lows = [frac((-y if flip else y).lower())] if y.is_finite() else []
        # The mean value form is far tighter on small boxes.
        try:
            mid = [(a + b) / 2 for a, b in box]
            z = mlab.fold(node, Real({k: q(m) for k, m in zip(names, mid)}))
            for i, k in enumerate(names):
                s = mlab.fold(node, Slope({n: (put[n], arb(1 if n == k else 0)) for n in names}))[1]
                z += s * (put[k] - q(mid[i]))
            if z.is_finite() and lows:  # without lows the function may have no value somewhere
                lows.append(frac((-z if flip else z).lower()))
        except (Rough, ValueError):
            pass
        return max(lows, default=None)

    def point(box):
        p = [min(max((a + b) / 2, inner[k][0]), inner[k][1]) for k, (a, b) in zip(names, box)]
        p = [Fraction(v).limit_denominator(10**9) if inner[k][0] <= Fraction(v).limit_denominator(10**9) <= inner[k][1] else v for k, v in zip(names, p)]
        y = mlab.fold(node, Real(dict(zip(names, map(q, p)))))
        return p, (-y if flip else y)

    if c is not None:
        c = -c if flip else c
        strict = rel in ("<", ">")
    n, best, heap, done, low_done = 0, None, [], 0, None
    first = [rng[k] for k in names]

    def corners():
        yield first
        for i in range(1 << min(len(names), 6)):
            yield [(inner[k][i >> min(j, 5) & 1],) * 2 for j, k in enumerate(names)]

    def seen(box):
        nonlocal best
        p, y = point(box)
        if y.is_finite() and (best is None or frac(y.upper()) < best[0]):
            best = (frac(y.upper()), p, y)

    for b in corners():
        seen(b)
    low = f(first)
    heap = [(low is not None, low or 0, n, first)]  # boxes without a value come first
    width0 = [b - a for a, b in first]
    while heap:
        ok, low, _, box = heapq.heappop(heap)
        if c is not None:
            if best and frac(best[2].upper()) < frac(c.lower()) or (strict and best and best[2].is_exact() and c.is_exact() and frac(best[2]) == frac(c)):
                return dict(state="broken", at={k: str(v) for k, v in zip(names, best[1])}, value=-best[2] if flip else best[2], boxes=done)
            if ok and (low > frac(c.upper()) or (low == frac(c.upper()) and not strict)):
                return dict(state="proved", boxes=done + len(heap) + 1)
        elif ok and best and best[0] - low <= Fraction(1, 10**9) * max(1, abs(low)):
            heapq.heappush(heap, (ok, low, -1, box))
            break
        done += 1
        rel_w = [(b - a) / w for (a, b), w in zip(box, width0)]
        i = rel_w.index(max(rel_w))
        if time.perf_counter() > end or done > 300000 or rel_w[i] < Fraction(1, 2**50):
            heapq.heappush(heap, (ok, low, -1, box))
            break
        a, b = box[i]
        m = (a + b) / 2
        for part in ((a, m), (m, b)):
            new = [*box[:i], part, *box[i + 1:]]
            low = f(new)
            seen(new)
            n += 1
            heapq.heappush(heap, (low is not None, low or 0, n, new))
    ok, low, _, box = heap[0]
    near = ", ".join(f"{k} = {float((a + b) / 2):.6g}" for k, (a, b) in zip(names, box))
    if c is not None:
        return dict(state="open", near=near, boxes=done)
    if not ok or best is None:
        return dict(state="none", near=near, boxes=done)
    lo, hi = ball(low, low), best[2]
    if flip:
        lo, hi = -hi, -lo
    return dict(state="ok", low=lo, high=hi, at=dict(zip(names, best[1])), boxes=done)


def selftest(req):
    bad, d = [], dict(digits=20, seconds=15)
    # published digits: OEIS A060295, A001620, A072449-like values worked out by hand or from tables
    for f, want in (("exp(pi*sqrt(163))", "262537412640768743.99999999999925007"), ("gamma_e", "0.57721566490153286060651209"), ("zeta(3)", "1.20205690315959428539973816"), ("0.1+0.2-0.3", "0"),
                    ("333.75*33096^6 + 77617^2*(11*77617^2*33096^2 - 33096^6 - 121*33096^4 - 2) + 5.5*33096^8 + 77617/(2*33096)", "-0.82739605994682136814116509547981629")):  # Rump's trap: ordinary floats give 1.17
        x = is_value(dict(formula=f, digits=25))
        if not (abs(x - q(Fraction(want))) < arb("1e-17") * (1 + abs(x))):
            bad.append(f"value {f}: {x}")
    right = [("exp(pi*sqrt(163))", "<", "262537412640768744"), ("pi", ">", "223/71"), ("pi", "<", "22/7"), ("e**pi", ">", "pi**e"), ("sqrt(2)+sqrt(3)", ">", "pi"), ("0.1+0.2", "=", "0.3")]
    wrong = [("exp(pi*sqrt(163))", "=", "262537412640768744"), ("pi", "=", "355/113"), ("pi", ">", "22/7"), ("0.1+0.2", ">", "0.3"), ("sqrt(10)", "<", "3.16227766016837933")]
    got = sum(compare(dict(left=a, relation=r, right=b))["verdict"] == PASS for a, r, b in right)
    caught = sum(compare(dict(left=a, relation=r, right=b))["verdict"] == FAIL for a, r, b in wrong)
    if compare(dict(left="sqrt(2)*sqrt(3)", relation="=", right="sqrt(6)"))["verdict"] != OPEN:
        bad.append("equal surds have to stay undecided")
    for f, on, n in (("cos(x)-x", "x=0..1", 1), ("sin(x)", "x=1..10", 3), ("x**5-x-1", "x=-2..2", 1), ("(x-1)**2*(x+1/3)", "x=-1..1", 2), ("exp(x)-3*x", "x=0..2", 2), ("x**2+1", "x=-9..9", 0), ("sin(1/x)", "x=0.01..1", 31), ("exp(-x)-x**2+x", "x=-1..3", 1), ("sin(pi*x)", "x=0.5..5.5", 5)):
        r = roots({**d, "formula": f, "on": [on]})
        if r["verdict"] != PASS or r["key"][1] != n:
            bad.append(f"roots {f}: {r['headline']} {r['lines']}")
    for f, on in (("(sin(x)-1)", "x=0..3"), ("1/x", "x=-1..1")):
        r = roots({**d, "formula": f, "on": [on], "seconds": 3})
        if r["verdict"] != OPEN:
            bad.append(f"roots {f} has to stay open: {r['headline']}")
    for f, on, want in (("exp(-x**2)", "x=0..1", "0.746824132812427025399467436131"), ("sqrt(x)", "x=0..1", "0.6666666666666666666666667"), ("4/(1+x**2)", "x=0..1", "3.14159265358979323846264338"), ("abs(x)", "x=-1..2", "2.5"), ("atan(x)", "x=0..1", "0.43882457311747565490704478"),
                        ("asin(x)", "x=0..1", "0.57079632679489661923132169"), ("log(x)", "x=1..2", "0.38629436111989061883446424"), ("sin(x)", "x=0..pi", "2"), ("acosh(x)", "x=1..2", "0.90186498628075680")):
        r = integral({**d, "formula": f, "on": [on]})
        if r["verdict"] != PASS or not abs(arb(r["details"]["value"]) - arb(want)) < arb("1e-12"):
            bad.append(f"integral {f}: {r['headline']}")
    if integral({**d, "formula": "1/x", "on": ["x=-1..1"]})["verdict"] == PASS:
        bad.append("1/x has no integral over 0")
    for f, on, rel, want in (("x**4+y**4-4*x*y+3", ["x=-2..2", "y=-2..2"], ">= 0.9", PASS), ("x**4+y**4-4*x*y+3", ["x=-2..2", "y=-2..2"], ">= 1.01", FAIL), ("sin(x)", ["x=0.1..3"], "<= x", None), ("x*exp(-x)", ["x=0..10"], "< 0.368", PASS), ("x*exp(-x)", ["x=0..10"], "< 0.367", FAIL),
                             ("log(x)-x", ["x=0.01..9"], "< -0.99", PASS), ("x**2", ["x=-1..1"], "> 0", FAIL), ("x**2", ["x=-1..1"], ">= 0", PASS), ("(x-1/3)**2*(x+2)", ["x=0..1"], ">= -0.000001", PASS)):
        if want is None:
            continue
        r = bound({**d, "formula": f, "on": on, "show": rel})
        got += r["verdict"] == want == PASS
        caught += r["verdict"] == want == FAIL
        if r["verdict"] != want:
            bad.append(f"bound {f} {rel}: {r['headline']}")
    r = bound({**d, "formula": "x*exp(-x)", "on": ["x=0..10"], "show": None})
    lo, hi = (Fraction(v) for v in r["details"]["greatest"])
    if not lo <= Fraction("0.36787944117144232") <= hi or hi - lo > Fraction(1, 10**6):
        bad.append(f"greatest value: {r['details']}")
    return result(FAIL if bad or got < 11 or caught < 8 else PASS, "none", "certify.py selftest: " + ("FAILED" if bad else "fine"), [f"wrong inequalities caught: {caught} of 8", f"right ones certified: {got} of 11", *bad])


if __name__ == "__main__":
    p = mlab.parser("certify.py", ABOUT, EPILOG)
    sub = p.add_subparsers(dest="cmd")
    for name, what in (("value", "one number"), ("compare", "two numbers"), ("roots", "all real roots on a range"), ("integral", "an integral over a range"), ("bound", "least and greatest value on a box, or --show an inequality")):
        s = mlab.common(sub.add_parser(name, help=what))
        if name == "compare":
            s.add_argument("left")
            s.add_argument("relation", choices=["<", "<=", ">", ">=", "=", "!="])
            s.add_argument("right")
        else:
            s.add_argument("formula")
        if name in ("roots", "integral", "bound"):
            s.add_argument("--on", action="append", required=True, help="x=0..1")
            s.add_argument("--seconds", type=float, default=30)
        if name == "bound":
            s.add_argument("--show", help='">= 0": prove it on the whole box, or find where it fails')
        elif name != "compare":
            s.add_argument("--digits", type=int, default=20)
    sub.add_parser("selftest", help="against published numbers, and planted wrong claims")
    raise SystemExit(mlab.main("certify.py", p, dict(value=value, compare=compare, roots=roots, integral=integral, bound=bound, selftest=selftest)))
