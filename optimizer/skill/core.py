"""The model language and the solvers behind it. A model is written once; a router picks who solves it.

Coefficients are kept as exact fractions. An answer is only called optimal when a solver's bound meets
the value that this file worked out again from the variables.
"""
import heapq
import math
import random
import threading
import time
from fractions import Fraction

INF = math.inf
TOL = 1e-6


class ModelError(Exception):
    """The model or the data can't be used as given. The message is for a person."""


def num(v):
    """An exact number: 0.1 means one tenth, not the nearest double."""
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int):
        return v
    if isinstance(v, Fraction):
        return int(v) if v.denominator == 1 else v
    if hasattr(v, "item"):
        return num(v.item())
    if isinstance(v, float):
        if not math.isfinite(v):
            raise ModelError(f"{v} is no usable number")
        f = Fraction(repr(v))
        return int(f) if f.denominator == 1 else f
    raise ModelError(f"expected a number, got {type(v).__name__}")


# ---------- expressions ----------
class Term:
    def __add__(s, o): return add(s, o, 1)
    def __radd__(s, o): return add(s, o, 1)
    def __sub__(s, o): return add(s, o, -1)
    def __rsub__(s, o): return add(mul(s, -1), o, 1)
    def __neg__(s): return mul(s, -1)
    def __mul__(s, o): return mul(s, o)
    def __rmul__(s, o): return mul(s, o)
    def __truediv__(s, o): return div(s, o)
    def __rtruediv__(s, o): return div(o, s)
    def __pow__(s, p): return power(s, p)
    def __le__(s, o): return rel(add(s, o, -1), None, 0)
    def __ge__(s, o): return rel(add(s, o, -1), 0, None)
    def __eq__(s, o): return rel(add(s, o, -1), 0, 0)
    def __ne__(s, o): raise ModelError("!= isn't a rule a solver can use; use all_different or a yes/no variable")
    __hash__ = object.__hash__


class Var(Term):
    __slots__ = ("i", "name", "lo", "hi", "kind")

    def __init__(s, i, name, lo, hi, kind):
        s.i, s.name, s.lo, s.hi, s.kind = i, name, lo, hi, kind

    @property
    def whole(s): return s.kind != "c"


class E(Term):
    """A sum of variables, products of two variables and a constant. Variables are known by their index."""
    __slots__ = ("lin", "quad", "c")

    def __init__(s, lin=None, quad=None, c=0):
        s.lin, s.quad, s.c = lin or {}, quad or {}, c


class Fn(Term):
    __slots__ = ("op", "args")

    def __init__(s, op, *args):
        s.op, s.args = op, args


def expr(v):
    if isinstance(v, (E, Fn)):
        return v
    return E({v.i: 1}) if isinstance(v, Var) else E(c=num(v))


def total(items):
    """The sum of many terms without copying at each step."""
    out, rest = E(), []
    for t in items:
        t = expr(t)
        if isinstance(t, Fn):
            rest.append(t)
            continue
        _into(out, t, 1)
    return Fn("add", *( [out] + rest)) if rest else out


def _into(out, e, k):
    for i, a in e.lin.items():
        v = out.lin.get(i, 0) + a * k
        if v: out.lin[i] = v
        else: out.lin.pop(i, None)
    for i, a in e.quad.items():
        v = out.quad.get(i, 0) + a * k
        if v: out.quad[i] = v
        else: out.quad.pop(i, None)
    out.c += e.c * k


def add(a, b, k):
    a, b = expr(a), expr(b)
    if isinstance(a, Fn) or isinstance(b, Fn):
        return Fn("add", a, mul(b, k))
    out = E(dict(a.lin), dict(a.quad), a.c)
    _into(out, b, k)
    return out


def constant(e): return isinstance(e, E) and not e.lin and not e.quad


def mul(a, b):
    a, b = expr(a), expr(b)
    if constant(a): a, b = b, a
    if constant(b):
        k = b.c
        if isinstance(a, Fn): return a if k == 1 else Fn("scale", a, E(c=k))
        return E({i: v * k for i, v in a.lin.items()} if k else {}, {i: v * k for i, v in a.quad.items()} if k else {}, a.c * k)
    if isinstance(a, Fn) or isinstance(b, Fn) or a.quad or b.quad:
        return Fn("mul", a, b)
    out = E(c=a.c * b.c)
    for i, x in a.lin.items():
        for j, y in b.lin.items():
            key = (min(i, j), max(i, j))
            out.quad[key] = out.quad.get(key, 0) + x * y
    for i, x in a.lin.items(): out.lin[i] = out.lin.get(i, 0) + x * b.c
    for j, y in b.lin.items(): out.lin[j] = out.lin.get(j, 0) + y * a.c
    out.lin = {i: v for i, v in out.lin.items() if v}
    return out


def div(a, b):
    b = expr(b)
    if constant(b):
        if not b.c: raise ModelError("a division by zero in the model")
        return mul(a, Fraction(1) / b.c)
    return Fn("div", expr(a), b)


def power(a, p):
    p, a = num(p), expr(a)
    if p == 1: return a
    if p == 2 and isinstance(a, E) and not a.quad: return mul(a, a)
    return Fn("pow", a, E(c=p))


FUNCS = {"exp": math.exp, "log": math.log, "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "abs": abs}
def _fn(op): return lambda v: Fn(op, expr(v))
exp, log, sqrt, sin, cos, absolute = (_fn(o) for o in ("exp", "log", "sqrt", "sin", "cos", "abs"))


def value(e, x):
    """The number an expression stands for. Exact when the variables are whole numbers."""
    if isinstance(e, Var): return x[e.i]
    if isinstance(e, E):
        s = e.c
        for i, a in e.lin.items():
            v = x[i]
            s += (float(a) * v if isinstance(v, float) else a * v)
        for (i, j), a in e.quad.items():
            v = x[i] * x[j]
            s += (float(a) * v if isinstance(v, float) else a * v)
        return s
    v = [value(a, x) for a in e.args]
    if e.op == "add": return sum(v)
    if e.op in ("mul", "scale"): return float(v[0]) * float(v[1])
    if e.op == "div": return float(v[0]) / float(v[1])
    if e.op == "pow": return float(v[0]) ** float(v[1])
    return FUNCS[e.op](float(v[0]))


class Rel:
    """lo <= e <= hi."""
    def __init__(s, e, lo, hi): s.e, s.lo, s.hi = e, lo, hi
    def __bool__(s): raise ModelError("a rule can't be used as yes or no: write a <= x <= b as two rules, and don't use `if` on a rule")


def rel(e, lo, hi):
    if isinstance(e, E) and e.c:
        lo, hi = (None if v is None else v - e.c for v in (lo, hi))
        e = E(e.lin, e.quad, 0)
    return Rel(e, lo, hi)


class Rule:
    """One thing that must hold. `rule` is its name in plain words; constraints with the same name go together."""
    __slots__ = ("kind", "rel", "rule", "when", "relax", "args")

    def __init__(s, kind, rule, rel=None, when=None, relax=True, args=None):
        s.kind, s.rule, s.rel, s.when, s.relax, s.args = kind, rule, rel, when, relax, args


class Interval:
    def __init__(s, start, size, when): s.start, s.size, s.when = expr(start), expr(size), when


class Model:
    def __init__(s):
        s.vars, s.rules, s.goals, s.black, s.keys = [], [], [], None, []

    # variables
    def _var(s, name, lo, hi, kind):
        lo, hi = (None if v is None or (isinstance(v, float) and math.isinf(v)) else num(v) for v in (lo, hi))
        if kind != "c":
            lo, hi = lo if lo is None else math.ceil(lo), hi if hi is None else math.floor(hi)
        if lo is not None and hi is not None and lo > hi:
            raise ModelError(f"{name} would have to be at least {lo} and at most {hi}")
        v = Var(len(s.vars), str(name), lo, hi, kind)
        s.vars.append(v)
        return v

    def num(s, name, lo=0, hi=None): return s._var(name, lo, hi, "c")
    def int(s, name, lo=0, hi=None): return s._var(name, lo, hi, "i")
    def bool(s, name): return s._var(name, 0, 1, "b")

    # rules
    def add(s, r, rule=None, when=None, soft=None, relax=True):
        """`when`: only counts if this yes/no variable is 1. `soft`: may be broken at this price for each unit."""
        if isinstance(r, bool): 
            if r: return
            raise ModelError(f"this rule can never hold: {rule or 'without a name'}")
        if not isinstance(r, Rel): raise ModelError("add() wants a rule such as x + y <= 10")
        if constant(r.e):
            if (r.lo is None or r.lo <= 0) and (r.hi is None or r.hi >= 0): return
            if when is not None:
                return s.add(expr(when) <= 0, rule, relax=False)
            r = Rel(E({}, {}, 0), r.lo, r.hi) # never holds; kept, so that `why` can name it
        if soft is not None:
            extra = s.num(f"broken: {rule or len(s.rules)}") if not s.whole(r.e) else s.int(f"broken: {rule or len(s.rules)}", 0, s.span(r))
            if r.lo is not None: s.rules.append(Rule("rel", None, rel(add(r.e, extra, 1), r.lo, None), when))
            if r.hi is not None: s.rules.append(Rule("rel", None, rel(add(r.e, extra, -1), None, r.hi), when))
            s.goals.append(["broken: " + (rule or "a wish"), mul(extra, soft), "min", 1])
            return extra
        s.rules.append(Rule("rel", rule, r, when, relax))

    def whole(s, e): return isinstance(e, E) and all(s.vars[i].whole and isinstance(a, int) for i, a in e.lin.items()) and not e.quad
    def span(s, r):
        lo, hi = bounds(r.e, s.vars)
        far = max(0 if r.lo is None else r.lo - lo, 0 if r.hi is None else hi - r.hi)
        return None if math.isinf(far) else max(0, math.ceil(far))

    def interval(s, start, size, when=None): return Interval(start, size, when)
    def no_overlap(s, items, rule=None): s.rules.append(Rule("no_overlap", rule, args=list(items)))
    def no_overlap_2d(s, xs, ys, rule=None): s.rules.append(Rule("no_overlap_2d", rule, args=(list(xs), list(ys))))
    def cumulative(s, items, uses, most, rule=None): s.rules.append(Rule("cumulative", rule, args=(list(items), [expr(u) for u in uses], expr(most))))
    def all_different(s, items, rule=None): s.rules.append(Rule("all_different", rule, args=[expr(e) for e in items]))
    def circuit(s, arcs, rule=None, many=False): s.rules.append(Rule("circuits" if many else "circuit", rule, args=list(arcs)))

    # goals
    def minimize(s, e, name="cost", weight=1): s.goals.append([name, expr(e), "min", num(weight)])
    def maximize(s, e, name="value", weight=1): s.goals.append([name, expr(e), "max", num(weight)])
    def score(s, func, sense="min", name="score", expensive=True):
        """A score only a program can work out. `func` gets {variable name: value}."""
        s.black = (func, sense, name, expensive)

    def key(s, var, text=None): s.keys.append((var, text or var.name))
    sum = staticmethod(total)
    exp, log, sqrt, sin, cos, abs = (staticmethod(f) for f in (exp, log, sqrt, sin, cos, absolute))

    @property
    def sign(s):
        """-1 when the goal is to get as much as possible. Inside, everything is made as small as possible."""
        if s.black: return -1 if s.black[1] == "max" else 1
        real = [g for g in s.goals if g[3]]
        return -1 if real and all(g[2] == "max" for g in real) else 1

    def objective(s): return total(mul(e, w if sense == "min" else -w) for _, e, sense, w in s.goals if w)

    def names(s):
        seen = {}
        for r in s.rules:
            if r.rule: seen.setdefault(r.rule, []).append(r)
        return seen

    def broken(s, x, tol=TOL, active=None):
        """Which rules this answer breaks, worked out again without a solver."""
        out = []
        for v in s.vars:
            if (v.lo is not None and x[v.i] < v.lo - tol) or (v.hi is not None and x[v.i] > v.hi + tol) or (v.whole and x[v.i] != round(x[v.i])):
                out.append(f"{v.name} = {float(x[v.i]):g} is outside its limits")
        for r in s.rules:
            if active is not None and r.rule and r.rule not in active: continue
            if r.when is not None and x[r.when.i] != 1: continue
            bad = None
            if r.kind == "rel":
                v = value(r.rel.e, x)
                size = tol * max(1, abs(float(r.rel.lo or 0)), abs(float(r.rel.hi or 0)))
                if r.rel.lo is not None and v < r.rel.lo - size: bad = f"{float(v):g} is less than {float(r.rel.lo):g}"
                if r.rel.hi is not None and v > r.rel.hi + size: bad = f"{float(v):g} is more than {float(r.rel.hi):g}"
            elif r.kind == "all_different":
                got = [value(e, x) for e in r.args]
                if len(set(got)) < len(got): bad = "two are the same"
            elif r.kind in ("no_overlap", "cumulative"):
                items, uses, most = (r.args, [E(c=1)] * len(r.args), E(c=1)) if r.kind == "no_overlap" else r.args
                at, most = [], value(most, x)
                for it, u in zip(items, uses):
                    if it.when is not None and x[it.when.i] != 1: continue
                    a, d, u = value(it.start, x), value(it.size, x), value(u, x)
                    if d > 0: at += [(a, 1, u), (a + d, 0, -u)]
                level = 0
                for _, _, u in sorted(at, key=lambda p: (p[0], p[1])):
                    level += u
                    if level > most: bad = f"{float(level):g} at once, {float(most):g} allowed"
            elif r.kind == "no_overlap_2d":
                boxes = [(value(a.start, x), value(a.size, x), value(b.start, x), value(b.size, x)) for a, b in zip(*r.args) if a.when is None or x[a.when.i] == 1]
                if any(a[0] < b[0] + b[1] and b[0] < a[0] + a[1] and a[2] < b[2] + b[3] and b[2] < a[2] + a[3] for k, a in enumerate(boxes) for b in boxes[:k]): bad = "two overlap"
            else:
                bad = _circuit(r, x)
            if bad: out.append(f"{r.rule or 'a rule of the model'}: {bad}")
        return out


def _circuit(r, x):
    go = {}
    nodes = {n for i, j, _ in r.args for n in (i, j)}
    outs = {}
    for i, j, lit in r.args:
        if x[lit.i] == 1: outs.setdefault(i, []).append(j)
    seen = {n for n in nodes if outs.get(n) == [n]}
    if r.kind == "circuit":
        if any(len(outs.get(n, [])) != 1 for n in nodes): return "a place without exactly one way out"
        rest = nodes - seen
        if not rest: return None
        at = start = next(iter(rest)); n = 0
        while True:
            at = outs[at][0]; n += 1
            if at == start or n > len(rest): break
        return None if at == start and n == len(rest) else "it falls apart in more than one round"
    for first in outs.get(0, []):
        at, n = first, 0
        while at != 0:
            if at in seen or len(outs.get(at, [])) != 1: return "a round that doesn't come back"
            seen.add(at); at = outs[at][0]
    return None if nodes - {0} <= seen else "a place no round comes to"


# ---------- the limits an expression can reach (interval arithmetic) ----------
def bounds(e, vars, box=None):
    def var(i):
        if box: return box[i]
        v = vars[i]
        return (-INF if v.lo is None else v.lo, INF if v.hi is None else v.hi)
    def times(a, b):
        p = [0 if (u == 0 or w == 0) else u * w for u in a for w in b]
        return min(p), max(p)
    if isinstance(e, Var): return var(e.i)
    if isinstance(e, E):
        lo = hi = e.c
        for i, a in e.lin.items():
            if (i, i) in e.quad: continue
            u, w = times((a, a), var(i)); lo += u; hi += w
        for (i, j), a in e.quad.items():
            if i == j: # a x^2 + b x together: much tighter than one by one
                b, (u, w) = e.lin.get(i, 0), var(i)
                at = [a * p * p + b * p if not math.isinf(p) else (INF if a > 0 else -INF) for p in (u, w)]
                top = -b / (2 * a) if not isinstance(a, int) or isinstance(b, float) else Fraction(-b) / (2 * a)
                if u <= top <= w: at.append(a * top * top + b * top)
                lo += min(at); hi += max(at)
            else:
                u, w = times((a, a), times(var(i), var(j))); lo += u; hi += w
        return lo, hi
    v = [bounds(a, vars, box) for a in e.args]
    out = _reach(e, v)
    pad = 1e-12 * max((abs(float(o)) for o in out if not math.isinf(o)), default=0) # doubles round; stay on the safe side
    return float(out[0]) - pad, float(out[1]) + pad


def _reach(e, v):
    a = tuple(float(p) for p in v[0])
    def times(a, b):
        p = [0.0 if (u == 0 or w == 0) else float(u) * float(w) for u in a for w in b]
        return min(p), max(p)
    if e.op == "add": return sum(float(p[0]) for p in v), sum(float(p[1]) for p in v)
    if e.op in ("mul", "scale"): return times(a, v[1])
    if e.op == "div":
        b = v[1]
        return (-INF, INF) if b[0] <= 0 <= b[1] else times(a, (1 / float(b[1]), 1 / float(b[0])))
    if e.op == "abs": return (0.0 if a[0] <= 0 <= a[1] else min(abs(a[0]), abs(a[1])), max(abs(a[0]), abs(a[1])))
    if e.op == "exp": return (math.exp(min(a[0], 700)), math.exp(a[1]) if a[1] < 700 else INF)
    if e.op == "log": return (math.log(a[0]) if a[0] > 0 else -INF, math.log(a[1]) if a[1] > 0 else INF) if a[1] < INF else (math.log(a[0]) if a[0] > 0 else -INF, INF)
    if e.op == "sqrt": return (math.sqrt(max(0, a[0])), math.sqrt(max(0, a[1])))
    if e.op in ("sin", "cos"):
        if math.isinf(a[0]) or math.isinf(a[1]): return -1.0, 1.0
        s = 0 if e.op == "sin" else math.pi / 2
        u, w = a[0] + s, a[1] + s
        top = math.ceil((u - math.pi / 2) / (2 * math.pi)) * 2 * math.pi + math.pi / 2 <= w
        low = math.ceil((u + math.pi / 2) / (2 * math.pi)) * 2 * math.pi - math.pi / 2 <= w
        return (-1.0 if low else min(math.sin(u), math.sin(w)), 1.0 if top else max(math.sin(u), math.sin(w)))
    p = float(v[1][0])
    if p == int(p) and p > 0:
        try: ends = (a[0] ** int(p), a[1] ** int(p))
        except OverflowError: return -INF, INF
        return (0.0 if int(p) % 2 == 0 and a[0] <= 0 <= a[1] else min(ends), max(ends))
    if a[0] > 0: 
        ends = (a[0] ** p, a[1] ** p if not math.isinf(a[1]) else (INF if p > 0 else 0.0))
        return min(ends), max(ends)
    return (0.0, a[1] ** p) if p > 0 and a[0] >= 0 else (-INF, INF)


# ---------- one solve, shared by the solvers that race on it ----------
class Run:
    """Best answer and best proven limit so far. All values in here are of the goal made as small as possible."""
    def __init__(s, model, seconds, active=None, watch=None, stop=None, feasible_only=False):
        s.model, s.active, s.watch, s.asked_stop = model, active, watch, stop
        s.obj = E() if feasible_only or model.black else model.objective()
        s.start, s.end = time.monotonic(), time.monotonic() + seconds
        s.x, s.best, s.bound, s.by, s.bound_by = None, None, -INF, None, None
        s.history, s.lock, s.over = [], threading.RLock(), threading.Event()
        s.infeasible = s.unbounded = s.stopped = False
        s.notes, s.starts, s.duals = [], None, None
        s.step = _step(model, s.obj)
        s.exact = False

    def left(s): return max(0.05, s.end - time.monotonic())
    def halt(s):
        if s.asked_stop and not s.stopped and s.asked_stop(): s.stopped = True
        return s.over.is_set() or s.stopped or time.monotonic() > s.end

    def offer(s, who, x, clean=False):
        """`clean`: the same answer with better digits; it takes the place of one that used the solver's tolerance."""
        x = [int(round(v)) if var.whole else float(v) for v, var in zip(x, s.model.vars)]
        if s.model.broken(x, active=s.active):
            return False
        v = value(s.obj, x)
        with s.lock:
            if s.best is None or v < s.best or (clean and abs(v - s.best) <= TOL * max(1, abs(float(v)))):
                s.best, s.x, s.by = v, x, who
                s.mark(True)
            s.close()
        return True

    def limit(s, who, b):
        if b is None or math.isnan(b) or math.isinf(b): return
        if s.step: # the goal only takes steps of this size, so the limit moves up to the next one
            n = (Fraction(b) - s.obj.c) / s.step
            b = s.obj.c + s.step * math.ceil(n - Fraction(1, 10**6) * max(1, abs(n) / 1000))
        with s.lock:
            if b > s.bound:
                s.bound, s.bound_by = b, who
                s.mark(False)
                s.close()

    def gap(s): return None if s.best is None or math.isinf(s.bound) else max(0.0, float(s.best - s.bound))
    def close(s):
        g = s.gap()
        if g is not None and g <= TOL * max(1, abs(float(s.best))): s.over.set()

    def mark(s, better):
        s.history.append((round(time.monotonic() - s.start, 2), None if s.best is None else float(s.best), None if math.isinf(s.bound) else float(s.bound)))
        if len(s.history) > 400: s.history = s.history[::2] + s.history[-1:]
        if s.watch: s.watch(s, better)


def _step(model, obj):
    if not isinstance(obj, E) or any(not model.vars[i].whole for i in obj.lin) or any(not model.vars[i].whole for k in obj.quad for i in k): return None
    k = [Fraction(a) for a in [*obj.lin.values(), *obj.quad.values()]]
    if not k: return None
    d = math.lcm(*(a.denominator for a in k))
    return Fraction(math.gcd(*(int(a * d) for a in k)), d)


def rules_of(model, active):
    return [r for r in model.rules if active is None or not r.rule or r.rule in active]


# ---------- CP-SAT ----------
def _scale(e, *ends, most=10**6):
    d = math.lcm(*(Fraction(a).denominator for a in [*e.lin.values(), *e.quad.values(), e.c, *(v for v in ends if v is not None)]))
    return d if d <= most else None


def cpsat_no(model, active=None):
    """Why CP-SAT can't take this model, or None."""
    if model.black: return "the score is a program"
    for v in model.vars:
        if not v.whole: return "it has variables that aren't whole numbers"
        if v.lo is None or v.hi is None: return f"{v.name} has no largest or smallest value"
        if max(abs(v.lo), abs(v.hi)) > 2**40: return f"{v.name} can get too big"
    for r in rules_of(model, active):
        if r.kind == "rel" and (not isinstance(r.rel.e, E) or _scale(r.rel.e, r.rel.lo, r.rel.hi) is None): return "a rule it can't write in whole numbers"
        if r.kind == "cumulative" and _scale(r.args[2]) is None: return "a limit it can't write in whole numbers"
    o = model.objective()
    if not isinstance(o, E): return "the goal isn't a sum"
    if _scale(o, most=10**9) is None: return "the goal has numbers with too many decimals"
    return None


def cpsat(run, hint=None, workers=8, seed=1):
    from ortools.sat.python import cp_model as cp
    model, c = run.model, cp.CpModel()
    X = [c.new_int_var(v.lo, v.hi, f"v{v.i}") for v in model.vars]
    squares = {}
    def lin(e, k=1):
        if isinstance(e, Var): e = expr(e)
        terms, coefs = [X[i] for i in e.lin], [int(a * k) for a in e.lin.values()]
        for (i, j), a in e.quad.items():
            if (i, j) not in squares:
                lo, hi = bounds(E({}, {(i, j): 1}), model.vars)
                p = squares[i, j] = c.new_int_var(int(lo), int(hi), f"p{i}_{j}")
                c.add_multiplication_equality(p, [X[i], X[j]])
            terms.append(squares[i, j]); coefs.append(int(a * k))
        return cp.LinearExpr.weighted_sum(terms, coefs) + int(e.c * k)
    def one(e, k):
        """CP-SAT wants at most one variable in each end of an interval."""
        if len(e.lin) + len(e.quad) < 2: return lin(e, k)
        lo, hi = bounds(e, model.vars); v = c.new_int_var(math.floor(lo * k), math.ceil(hi * k), "end"); c.add(v == lin(e, k)); return v
    def ival(it, k=1):
        s, d, end = one(it.start, k), one(it.size, k), one(add(it.start, it.size, 1), k)
        return c.new_interval_var(s, d, end, "t") if it.when is None else c.new_optional_interval_var(s, d, end, X[it.when.i], "t")
    def timescale(items): return math.lcm(1, *(_scale(e, most=10**9) or 1 for it in items for e in (it.start, it.size)))
    BIG = 2**60
    for r in rules_of(model, run.active):
        if r.kind == "rel":
            e, k = r.rel.e, _scale(r.rel.e, r.rel.lo, r.rel.hi)
            lo, hi = -BIG if r.rel.lo is None else int(r.rel.lo * k), BIG if r.rel.hi is None else int(r.rel.hi * k)
            if constant(e): con = c.add_bool_or([]) # holds never
            else: con = c.add_linear_constraint(lin(e, k), lo, hi)
            if r.when is not None: con.only_enforce_if(X[r.when.i])
        elif r.kind == "no_overlap":
            k = timescale(r.args); c.add_no_overlap([ival(i, k) for i in r.args])
        elif r.kind == "no_overlap_2d":
            k, q = timescale(r.args[0]), timescale(r.args[1]); c.add_no_overlap_2d([ival(i, k) for i in r.args[0]], [ival(i, q) for i in r.args[1]])
        elif r.kind == "cumulative":
            items, uses, most = r.args
            k, q = timescale(items), math.lcm(_scale(most), *(_scale(u) or 1 for u in uses))
            c.add_cumulative([ival(i, k) for i in items], [lin(u, q) for u in uses], lin(most, q))
        elif r.kind == "all_different": c.add_all_different([lin(e) for e in r.args])
        elif r.kind == "circuit": c.add_circuit([(i, j, X[l.i]) for i, j, l in r.args])
        else: c.add_multiple_circuit([(i, j, X[l.i]) for i, j, l in r.args])
    k = _scale(run.obj, most=10**9)
    goal = not constant(run.obj)
    if goal: c.minimize(lin(run.obj, k))
    if hint:
        for i, v in hint.items(): c.add_hint(X[i], int(v))
    s = cp.CpSolver()
    p = s.parameters
    p.max_time_in_seconds, p.num_workers, p.random_seed, p.relative_gap_limit, p.absolute_gap_limit = run.left(), workers, seed, 0.0, 0.0
    bad = c.validate()
    if bad: raise ModelError(f"CP-SAT refuses the model: {bad.strip()[:200]}")

    class Seen(cp.CpSolverSolutionCallback):
        def on_solution_callback(self):
            run.offer("CP-SAT", [self.value(v) for v in X])
            if run.halt(): self.stop_search()
    if goal: s.best_bound_callback = lambda b: run.limit("CP-SAT", b / k)
    ended = threading.Event()
    def guard():
        while not ended.wait(0.1):
            if run.halt(): s.stop_search()
    threading.Thread(target=guard, daemon=True).start()
    try: status = s.solve(c, Seen())
    finally: ended.set()
    if status in (cp.OPTIMAL, cp.FEASIBLE):
        fine = run.offer("CP-SAT", [s.value(v) for v in X])
        if not fine: run.notes.append("CP-SAT's answer broke a rule when it was worked out again; it was thrown away")
        elif goal: run.limit("CP-SAT", s.best_objective_bound / k)
        elif status == cp.OPTIMAL: run.limit("CP-SAT", float(run.obj.c)); run.over.set()
    elif status == cp.INFEASIBLE:
        run.infeasible = True; run.over.set()
    elif status == cp.MODEL_INVALID: raise ModelError("CP-SAT says the model isn't valid")


# ---------- HiGHS ----------
def highs_no(model, active=None):
    if model.black: return "the score is a program"
    o = model.objective()
    if not isinstance(o, E) or o.quad: return "the goal isn't a plain sum"
    for r in rules_of(model, active):
        if r.kind != "rel": return "it has rules about order, overlap or rounds"
        if not isinstance(r.rel.e, E) or r.rel.e.quad: return "a rule multiplies variables or bends"
        if r.when is not None:
            lo, hi = bounds(r.rel.e, model.vars)
            if (r.rel.hi is not None and math.isinf(hi)) or (r.rel.lo is not None and math.isinf(lo)): return "a rule that counts only sometimes has no largest value"
    return None


def _rows(run):
    """Rows as (terms, low, high, rule). A rule that counts only sometimes becomes a row with a big enough number."""
    rows = []
    for n, r in enumerate(run.model.rules):
        if run.active is not None and r.rule and r.rule not in run.active: continue
        e, lo, hi = r.rel.e, r.rel.lo, r.rel.hi
        if r.when is None: rows.append((e.lin, lo, hi, n)); continue
        least, most = bounds(e, run.model.vars)
        w = r.when.i
        if hi is not None and most > hi:
            t = dict(e.lin); t[w] = t.get(w, 0) + (most - hi); rows.append((t, None, most, n))
        if lo is not None and least < lo:
            t = dict(e.lin); t[w] = t.get(w, 0) - (lo - least); rows.append((t, least, None, n))
    return rows


def highs(run, hint=None, workers=4, seed=1):
    import numpy as np
    model, rows = run.model, _rows(run)
    n, m = len(model.vars), len(rows)
    cost = np.zeros(n)
    for i, a in run.obj.lin.items(): cost[i] = float(a)
    lo = np.array([-INF if v.lo is None else float(v.lo) for v in model.vars]); hi = np.array([INF if v.hi is None else float(v.hi) for v in model.vars])
    start, index, coef = [0], [], []
    for t, *_ in rows:
        index += t.keys(); coef += map(float, t.values()); start.append(len(index))
    rlo = np.array([-INF if r[1] is None else float(r[1]) for r in rows]); rhi = np.array([INF if r[2] is None else float(r[2]) for r in rows])
    whole = [v.whole for v in model.vars]
    offset = float(run.obj.c)
    try:
        import highspy
    except ImportError as e: # some computers block its file; scipy brings the same solver
        run.notes.append(f"highspy can't load here ({str(e)[:80]}); used the HiGHS inside scipy, which shows no progress")
        return _scipy_highs(run, cost, lo, hi, (start, index, coef), rlo, rhi, whole, offset)
    lp = highspy.HighsLp()
    lp.num_col_, lp.num_row_, lp.col_cost_, lp.col_lower_, lp.col_upper_, lp.row_lower_, lp.row_upper_, lp.offset_ = n, m, cost, lo, hi, rlo, rhi, offset
    lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
    lp.a_matrix_.start_, lp.a_matrix_.index_, lp.a_matrix_.value_ = np.array(start, dtype=np.int32), np.array(index, dtype=np.int32), np.array(coef, dtype=float)
    if any(whole): lp.integrality_ = [highspy.HighsVarType.kInteger if w else highspy.HighsVarType.kContinuous for w in whole]

    def fresh(lp):
        h = highspy.Highs(); h.silent(); h.HandleKeyboardInterrupt = False
        for key, v in (("mip_rel_gap", 0.0), ("mip_abs_gap", 1e-9), ("primal_feasibility_tolerance", 1e-9), ("dual_feasibility_tolerance", 1e-9), ("mip_feasibility_tolerance", 1e-9), ("random_seed", seed), ("time_limit", run.left())): h.setOptionValue(key, v)
        if h.passModel(lp) == highspy.HighsStatus.kError: raise ModelError("HiGHS refuses the model")
        def quit(e):
            if run.halt(): e.data_in.user_interrupt = True
        h.cbSimplexInterrupt += quit; h.cbIpmInterrupt += quit; h.cbMipInterrupt += quit
        return h
    h = fresh(lp)
    if any(whole):
        def better(e):
            if len(e.data_out.mip_solution): run.offer("HiGHS", e.data_out.mip_solution)
        def tell(e): run.limit("HiGHS", e.data_out.mip_dual_bound)
        h.cbMipImprovingSolution += better; h.cbMipInterrupt += tell
        if hint:
            s = highspy.HighsSolution(); s.col_value = [float(hint.get(i, max(lo[i], min(hi[i], 0.0)))) for i in range(n)]
            h.setSolution(s)
    h.run()
    S, status = highspy.HighsModelStatus, h.getModelStatus()
    if status == S.kUnboundedOrInfeasible: # ask again without a goal, to know which of the two
        h2 = fresh(lp); h2.changeColsCost(n, np.arange(n, dtype=np.int32), np.zeros(n)); h2.run()
        status = S.kInfeasible if h2.getModelStatus() == S.kInfeasible else S.kUnbounded
    if status == S.kInfeasible: run.infeasible = True; run.over.set(); return
    if status == S.kUnbounded: run.unbounded = True; run.over.set(); return
    info = h.getInfo()
    if info.primal_solution_status != 2: return
    x = list(h.getSolution().col_value)
    if any(whole) and not all(whole): # clean numbers for the rest, once the whole ones are truly whole
        for i, w in enumerate(whole):
            if w: lo[i] = hi[i] = round(x[i])
        lp.col_lower_, lp.col_upper_, lp.integrality_ = lo, hi, []
        h3 = fresh(lp); h3.run()
        if h3.getModelStatus() == S.kOptimal: x = list(h3.getSolution().col_value)
    if not run.offer("HiGHS", x, clean=True): run.notes.append("HiGHS's answer broke a rule when it was worked out again; it was thrown away")
    if any(whole): run.limit("HiGHS", info.mip_dual_bound)
    elif status == S.kOptimal:
        sol = h.getSolution()
        run.duals = [(rows[k][3], float(d)) for k, d in enumerate(sol.row_dual) if abs(d) > 1e-9]
        run.limit("HiGHS", _dual_limit(rows, sol.row_dual, cost, lo, hi, offset))


def _dual_limit(rows, y, cost, lo, hi, offset):
    """The limit that the prices of the rows prove, worked out here: whatever the plan, it can't cost less than this."""
    rest, out = list(map(float, cost)), offset
    def push(d, a, b, size=1):
        if abs(d) < 1e-9 * size: return 0.0
        end = a if d > 0 else b
        return -INF if end is None or math.isinf(end) else d * float(end)
    for (t, a, b, _), d in zip(rows, y):
        if not d: continue
        out += push(d, a, b)
        for i, k in t.items(): rest[i] -= d * float(k)
    big = max(1.0, *(abs(float(c)) for c in cost)) if len(cost) else 1.0
    return out + sum(push(d, a, b, big) for d, a, b in zip(rest, lo, hi))


def _scipy_highs(run, cost, lo, hi, a, rlo, rhi, whole, offset):
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp
    from scipy.sparse import csr_matrix
    A = csr_matrix((a[2], a[1], a[0]), shape=(len(rlo), len(cost)))
    r = milp(cost, integrality=np.array(whole, dtype=int), bounds=Bounds(lo, hi), constraints=[LinearConstraint(A, rlo, rhi)] if len(rlo) else [], options={"time_limit": run.left(), "mip_rel_gap": 0.0})
    if r.status == 2: run.infeasible = True; run.over.set(); return
    if r.status == 3: run.unbounded = True; run.over.set(); return
    if r.x is not None:
        run.offer("HiGHS", list(r.x))
        b = getattr(r, "mip_dual_bound", None)
        if b is not None: run.limit("HiGHS", b + offset)
        elif r.status == 0: run.limit("HiGHS", r.fun + offset)


# ---------- convex ----------
def to_cvx(e, x, cp):
    import numpy as np
    if isinstance(e, E):
        out = float(e.c)
        if e.lin:
            i = list(e.lin); out = out + np.array([float(a) for a in e.lin.values()]) @ x[i]
        if e.quad:
            ids = sorted({i for k in e.quad for i in k}); at = {i: n for n, i in enumerate(ids)}
            Q = np.zeros((len(ids),) * 2)
            for (i, j), a in e.quad.items(): Q[at[i], at[j]] += float(a) / 2; Q[at[j], at[i]] += float(a) / 2
            out = out + cp.quad_form(x[ids], Q)
        return out
    v = [to_cvx(a, x, cp) for a in e.args]
    if e.op == "add": return sum(v)
    if e.op in ("mul", "scale"): return v[0] * v[1]
    if e.op == "div": return v[0] * cp.inv_pos(v[1]) if constant(e.args[0]) else v[0] / v[1]
    if e.op == "pow": return cp.power(v[0], v[1])
    f = getattr(cp, e.op, None)
    if f is None or e.op in ("sin", "cos"): raise ValueError("not convex")
    return f(v[0])


def convex(run, **_):
    """True when the problem was convex and got its answer with a proof. The dual value is the limit."""
    import warnings
    warnings.filterwarnings("ignore")
    import cvxpy as cp
    model = run.model
    x = cp.Variable(len(model.vars))
    try:
        cons = []
        for v in model.vars:
            if v.lo is not None: cons.append(x[v.i] >= float(v.lo))
            if v.hi is not None: cons.append(x[v.i] <= float(v.hi))
        for r in rules_of(model, run.active):
            e = to_cvx(r.rel.e, x, cp)
            if r.rel.lo is not None and r.rel.lo == r.rel.hi: cons.append(e == float(r.rel.lo)); continue
            if r.rel.lo is not None: cons.append(e >= float(r.rel.lo))
            if r.rel.hi is not None: cons.append(e <= float(r.rel.hi))
        p = cp.Problem(cp.Minimize(to_cvx(run.obj, x, cp)), cons)
        if not p.is_dcp(): return False
    except (ValueError, TypeError, cp.error.DCPError): return False
    try:
        data, chain, inverse = p.get_problem_data(cp.CLARABEL, solver_opts={})
        raw = chain.solve_via_data(p, data, solver_opts={})
        p.unpack_results(raw, chain, inverse)
    except cp.error.SolverError as e:
        run.notes.append(f"Clarabel gave up: {str(e)[:100]}"); return False
    if p.status == "infeasible": run.infeasible = True; run.over.set(); return True
    if p.status == "unbounded": run.unbounded = True; run.over.set(); return True
    if p.status not in ("optimal", "optimal_inaccurate") or x.value is None: return False
    fine = run.offer("Clarabel", list(x.value))
    if not fine: run.notes.append("Clarabel's answer broke a rule by more than a millionth; it was thrown away"); return False
    run.limit("Clarabel", float(run.best) - abs(raw.obj_val - raw.obj_val_dual))
    return True


# ---------- smooth but not convex, and scores from a program ----------
def _box(model, wide=1e3):
    return [(float(-wide if v.lo is None else v.lo), float(wide if v.hi is None else v.hi)) for v in model.vars]


def smooth(run, seed=1, starts=40, **_):
    import numpy as np
    from scipy.optimize import minimize
    from scipy.stats import qmc
    model, box = run.model, _box(run.model)
    if any(v.lo is None or v.hi is None for v in model.vars): run.notes.append("a variable without limits was only searched between -1000 and 1000")
    def f(z):
        try: return float(value(run.obj, [float(v) for v in z]))
        except (ValueError, OverflowError, ZeroDivisionError): return 1e30
    cons = []
    for r in rules_of(model, run.active):
        def g(z, r=r, s=1, b=0):
            try: return s * (float(value(r.rel.e, [float(v) for v in z])) - b)
            except (ValueError, OverflowError, ZeroDivisionError): return -1e6
        if r.rel.lo is not None and r.rel.lo == r.rel.hi: cons.append({"type": "eq", "fun": lambda z, g=g, b=float(r.rel.lo): g(z, b=b)}); continue
        if r.rel.lo is not None: cons.append({"type": "ineq", "fun": lambda z, g=g, b=float(r.rel.lo): g(z, b=b)})
        if r.rel.hi is not None: cons.append({"type": "ineq", "fun": lambda z, g=g, b=float(r.rel.hi): g(z, s=-1, b=b)})
    pts = qmc.scale(qmc.Sobol(len(box), seed=seed).random(64), [b[0] for b in box], [b[1] + (1e-9 if b[0] == b[1] else 0) for b in box])
    ends = []
    for z in pts[:starts]:
        if run.halt() or time.monotonic() > (run.start + run.end) / 2: break
        r = minimize(f, z, method="SLSQP", bounds=box, constraints=cons, options={"maxiter": 300, "ftol": 1e-12})
        z = np.clip(r.x, [b[0] for b in box], [b[1] for b in box])
        if run.offer("many starts", list(z)): ends.append(f(z))
    if ends:
        best = min(ends); run.starts = (sum(e <= best + 1e-5 * max(1, abs(best)) for e in ends), len(ends))


def boxes(run, seconds):
    """A proven limit for a goal that bends: cut the space in boxes, and drop those that can't be better or break a rule."""
    model = run.model
    if any(v.lo is None or v.hi is None for v in model.vars): return
    rules = [r for r in rules_of(model, run.active) if r.kind == "rel" and r.when is None]
    flat = _flatten(run, rules) if any(isinstance(e, E) and e.quad for e in [run.obj, *(r.rel.e for r in rules)]) and all(isinstance(e, E) for e in [run.obj, *(r.rel.e for r in rules)]) and len(model.vars) <= 60 else None
    def low(box):
        for r in rules:
            lo, hi = bounds(r.rel.e, model.vars, box)
            if (r.rel.lo is not None and hi < r.rel.lo - TOL) or (r.rel.hi is not None and lo > r.rel.hi + TOL): return None
        least = float(bounds(run.obj, model.vars, box)[0])
        if not flat: return least
        better = flat(box)
        return None if better is None else max(least, better)
    end, root = time.monotonic() + seconds, [(float(v.lo), float(v.hi)) for v in model.vars]
    wide = [max(b[1] - b[0], 1e-12) for b in root]
    first = low(root)
    if first is None: run.infeasible = True; run.over.set(); return
    heap, n, floor = [(first, 0, root)], 1, INF # floor: the lowest limit of boxes too small to cut
    while heap and time.monotonic() < end and not run.halt():
        b, _, box = heapq.heappop(heap)
        reach = min(b, floor)
        if n % 50 < 2: run.limit("boxes", min(reach, float(run.best) if run.best is not None else INF))
        if run.best is not None and b >= float(run.best) - 1e-9 * max(1, abs(float(run.best))): heap.clear(); floor = min(floor, float(run.best) - 1e-9 * max(1, abs(float(run.best)))); break
        k = max(range(len(box)), key=lambda i: (box[i][1] - box[i][0]) / wide[i])
        u, w = box[k]
        if (w - u) / wide[k] < 1e-9 or (model.vars[k].whole and w - u < 1): floor = min(floor, b); continue
        mid = (u + w) / 2
        for part in ((u, math.floor(mid)), (math.floor(mid) + 1, w)) if model.vars[k].whole else ((u, mid), (mid, w)):
            nb = [*box[:k], tuple(map(float, part)), *box[k + 1:]]
            l = low(nb)
            if l is None: continue
            n += 1; heapq.heappush(heap, (max(l, b), n, nb))
    least = min(floor, heap[0][0] if heap else INF)
    if math.isinf(least):
        if run.best is None: run.infeasible = True; run.over.set()
        else: run.limit("boxes", float(run.best))
    else: run.limit("boxes", least if run.best is None else min(least, float(run.best)))


def _flatten(run, rules):
    """For goals and rules with products only: a linear problem that contains the real one (McCormick), solved for each box."""
    import numpy as np
    from scipy.optimize import linprog
    n, pairs = len(run.model.vars), sorted({k for e in [run.obj, *(r.rel.e for r in rules)] for k in e.quad})
    at = {k: n + i for i, k in enumerate(pairs)}
    def row(e):
        v = np.zeros(n + len(pairs))
        for i, a in e.lin.items(): v[i] = float(a)
        for k, a in e.quad.items(): v[at[k]] = float(a)
        return v
    cost, up, top, same, equal = row(run.obj), [], [], [], []
    for r in rules:
        v = row(r.rel.e)
        if r.rel.lo is not None and r.rel.lo == r.rel.hi: same.append(v); equal.append(float(r.rel.lo)); continue
        if r.rel.hi is not None: up.append(v); top.append(float(r.rel.hi))
        if r.rel.lo is not None: up.append(-v); top.append(-float(r.rel.lo))
    def low(box):
        A, b = list(up), list(top)
        def put(w, i, j, ci, cj, cw, end):
            v = np.zeros(len(cost)); v[w] = cw; v[i] += ci; v[j] += cj; A.append(v); b.append(end)
        for (i, j), w in at.items():
            (a, c), (d, e) = box[i], box[j]
            if i == j:
                put(w, i, i, -(a + c), 0, 1, -a * c) # under the line between the ends, above the tangents
                for t in (a, (a + c) / 2, c): put(w, i, i, 2 * t, 0, -1, t * t)
                continue
            put(w, i, j, d, a, -1, a * d); put(w, i, j, e, c, -1, c * e); put(w, i, j, -e, -a, 1, -a * e); put(w, i, j, -d, -c, 1, -c * d)
        r = linprog(cost, A_ub=np.array(A) if A else None, b_ub=b or None, A_eq=np.array(same) if same else None, b_eq=equal or None, bounds=[*box, *[(None, None)] * len(pairs)], method="highs")
        if r.status == 2: return None
        return r.fun + float(run.obj.c) - 1e-7 * max(1, abs(r.fun)) if r.status == 0 else -INF
    return low


def black(run, seed=1, tries=None, expensive=None, **_):
    """No proof is possible here: the score is a program. A surrogate when a try is dear, evolution when it is cheap."""
    import numpy as np
    model, box = run.model, _box(run.model)
    if any(v.lo is None or v.hi is None for v in model.vars): raise ModelError("give every variable a smallest and a largest value: a score from a program is searched inside them")
    func = model.black[0] if model.black else None
    sign, dear = model.sign, expensive if expensive is not None else bool(model.black and model.black[3])
    lo, hi = np.array(box).T
    whole = np.array([v.whole for v in model.vars])
    seen, count = {}, [0]
    def fix(z):
        z = np.clip(z, lo, hi); z = np.where(whole, np.round(z), z)
        return [int(v) if w else float(v) for v, w in zip(z, whole)]
    def f(z):
        x = fix(z); key = tuple(x)
        if key in seen: return seen[key]
        if model.broken(x, active=run.active):
            miss = 0.0
            for r in rules_of(model, run.active):
                if r.kind == "rel":
                    v = float(value(r.rel.e, x)); miss += max(0, float(r.rel.lo) - v if r.rel.lo is not None else 0) + max(0, v - float(r.rel.hi) if r.rel.hi is not None else 0)
            return 1e15 * (1 + miss)
        count[0] += 1
        if func:
            got = float(func({v.name: k for v, k in zip(model.vars, x)}))
            if not math.isfinite(got): got = sign * 1e15
        else: got = float(value(run.obj, x))
        v = sign * got if func else got
        seen[key] = v
        with run.lock:
            if v < 1e14 and (run.best is None or v < run.best):
                run.best, run.x, run.by = v, x, "surrogate" if dear else "evolution"; run.mark(True)
        return v
    if dear: _surrogate(run, f, lo, hi, tries or 60, seed)
    else:
        from scipy.optimize import differential_evolution
        differential_evolution(f, list(zip(lo, hi)), integrality=whole, seed=seed, maxiter=2000, tol=1e-10, popsize=20, polish=False, callback=lambda *a, **k: run.halt() or bool(tries and count[0] >= tries))
    run.notes.append(f"{count[0]} tries of the score")


def _surrogate(run, f, lo, hi, tries, seed):
    """A Gaussian process guesses the score between the tries and says where a better one is most likely."""
    import numpy as np
    from scipy.linalg import cho_factor, cho_solve
    from scipy.stats import norm, qmc
    rng, d, wide = np.random.default_rng(seed), len(lo), np.where(hi > lo, hi - lo, 1)
    n0 = min(tries, max(6, 2 * d + 2))
    X = list(qmc.Sobol(d, seed=seed).random(64)[:n0]); Y = []
    for z in X:
        if run.halt() and Y: break
        Y.append(f(lo + z * wide))
    X = X[: len(Y)]
    def kernel(a, b, s): # Matern 5/2
        r = np.sqrt(np.maximum(((a[:, None] - b[None]) ** 2 / s**2).sum(-1), 0)) * math.sqrt(5)
        return (1 + r + r * r / 3) * np.exp(-r)
    while len(Y) < tries and not run.halt():
        A, y = np.array(X), np.array(Y)
        ok = y < 1e14
        if ok.sum() < 2: z = rng.random(d); X.append(z); Y.append(f(lo + z * wide)); continue
        y = np.where(ok, y, y[ok].max()); mean, dev = y.mean(), y.std() or 1; t = (y - mean) / dev
        best = None
        for s in (0.05, 0.1, 0.2, 0.4, 0.8, 1.6): # the reach that explains the tries best
            try: c = cho_factor(kernel(A, A, s) + 1e-8 * np.eye(len(A)), lower=True)
            except np.linalg.LinAlgError: continue
            a = cho_solve(c, t); like = -0.5 * t @ a - np.log(np.diag(c[0])).sum()
            if best is None or like > best[0]: best = (like, s, c, a)
        if best is None: z = rng.random(d); X.append(z); Y.append(f(lo + z * wide)); continue
        _, s, c, a = best
        top = A[int(np.argmin(np.where(ok, t, np.inf)))]
        C = np.vstack([rng.random((1500, d)), np.clip(top + rng.normal(0, 0.1, (400, d)), 0, 1), np.clip(top + rng.normal(0, 0.01, (300, d)), 0, 1)])
        K = kernel(C, A, s); mu = K @ a
        sd = np.sqrt(np.maximum(1 - (K * cho_solve(c, K.T).T).sum(1), 1e-12)); u = (t.min() - mu) / sd
        z = C[int(np.argmax(sd * (u * norm.cdf(u) + norm.pdf(u))))]
        X.append(z); Y.append(f(lo + z * wide))


# ---------- the router ----------
SOLVERS = {"highs": "HiGHS", "cpsat": "CP-SAT", "convex": "Clarabel through cvxpy", "smooth": "many starts", "blackbox": "a search without proof"}


def route(model, active=None, want="auto"):
    """(solvers, why). Several solvers run side by side and share what they find."""
    if model.black:
        return ["blackbox"], "The score comes from a program, so nothing can be proven about it: " + ("each try is dear, so a surrogate picks the tries." if model.black[3] else "tries are cheap, so evolution makes many.")
    no = {"cpsat": cpsat_no(model, active), "highs": highs_no(model, active)}
    can = [k for k in no if no[k] is None]
    if want in no:
        if no[want]: raise ModelError(f"{SOLVERS[want]} can't take this model: {no[want]}")
        return [want], "You chose it."
    if want in ("convex", "smooth", "blackbox"):
        if any(r.kind != "rel" or r.when is not None for r in rules_of(model, active)): raise ModelError(f"{SOLVERS[want]} can't take rules about order, overlap, rounds or yes/no variables")
        return [want], "You chose it."
    if can:
        whole = any(v.whole for v in model.vars)
        if want == "race" and len(can) > 1 and whole: return can, "CP-SAT and HiGHS race side by side: the better answer of one is tested against the better limit of the other."
        if not whole: return ["highs"], "Only sums and no whole numbers, so this is a linear program: HiGHS solves it with a proof."
        if can == ["cpsat"]: return can, f"CP-SAT, because {no['highs']}, which HiGHS can't take."
        if can == ["highs"]: return can, f"HiGHS, because {no['cpsat']}, which CP-SAT can't take."
        yes = sum(v.kind == "b" for v in model.vars) / len(model.vars)
        small = all(abs(a) <= 10**4 and isinstance(a, int) for r in rules_of(model, active) for a in r.rel.e.lin.values())
        if small and (yes > 0.5 or any(r.when is not None for r in model.rules)): return ["cpsat"], "Mostly yes/no choices with small whole numbers: CP-SAT is usually the fastest there. --solver race tries HiGHS as well."
        return ["highs"], "Sums with whole numbers and larger amounts: HiGHS is usually the fastest there. --solver race tries CP-SAT as well."
    if any(r.kind != "rel" or r.when is not None for r in rules_of(model, active)):
        raise ModelError(f"no solver here takes this mix. CP-SAT: {no['cpsat']}. HiGHS: {no['highs']}. Make every variable whole (count in smaller units), or drop the rules about order and overlap")
    if any(v.whole for v in model.vars): return ["blackbox"], "Whole numbers together with a goal or rule that bends: evolution searches, and boxes give a proven limit."
    return ["convex", "smooth"], "Sums that bend and no whole numbers: first tried as a convex problem, which gives a proof; if it isn't convex, many starts and a limit from boxes."


def solve(model, seconds=60, want="auto", active=None, hint=None, watch=None, stop=None, feasible_only=False, workers=8, seed=1, tries=None):
    if not model.vars: raise ModelError("the model has no variables")
    if feasible_only and model.black: raise ModelError("nothing to test: the score is a program")
    who, why = route(model, active, want)
    run = Run(model, seconds, active, watch, stop, feasible_only)
    run.who, run.why, errors = who, why, []
    if who[0] in ("highs", "cpsat"):
        def one(name):
            try: (cpsat if name == "cpsat" else highs)(run, hint=hint, workers=max(1, workers // len(who)), seed=seed)
            except Exception as e: errors.append((name, e))
        threads = [threading.Thread(target=one, args=(n,), daemon=True) for n in who]
        for t in threads: t.start()
        for t in threads:
            while t.is_alive(): t.join(0.2)
        if len(errors) == len(who): raise errors[0][1]
        run.notes += [f"{SOLVERS[n]} failed: {str(e)[:120]}" for n, e in errors]
        run.who = who
    elif who[0] == "convex" or who[0] == "smooth":
        if who[0] == "convex" and convex(run): run.who = ["convex"]
        elif len(who) > 1 or who[0] == "smooth":
            run.who = ["smooth"]; smooth(run, seed=seed); 
            if not run.halt(): boxes(run, min(run.left(), max(5, seconds / 2)))
        else: run.notes.append("this isn't convex as written, so there is no proof this way")
    else:
        run.who = ["blackbox"]; black(run, seed=seed, tries=tries, expensive=None if model.black else False)
        if not model.black and not run.stopped: run.over.clear(); run.end = max(run.end, time.monotonic() + 5); boxes(run, 20)
    return Result(run)


class Result:
    """status: optimal (proven), feasible (an answer; `bound` says how much better one could be), infeasible, unbounded, unknown."""
    def __init__(s, run):
        g, sign = run.gap(), run.model.sign
        s.run, s.x, s.seconds, s.notes, s.why, s.starts = run, run.x, round(time.monotonic() - run.start, 2), run.notes, run.why, run.starts
        s.solver = " and ".join(SOLVERS[w] for w in run.who)
        s.stopped = run.stopped
        s.value = None if run.best is None else sign * run.best
        s.bound = None if math.isinf(run.bound) else sign * run.bound
        if s.value is not None and s.bound is not None and sign * s.bound > sign * s.value: s.bound = s.value # rounding in the last digit
        s.gap = g
        s.gap_share = None if g is None else (0.0 if g == 0 else g / max(abs(float(run.best)), 1e-9))
        if run.x is not None: s.status = "optimal" if g is not None and g <= TOL * max(1, abs(float(run.best))) else "feasible"
        else: s.status = "infeasible" if run.infeasible else "unbounded" if run.unbounded else "unknown"
        if run.infeasible and run.x is not None: s.notes.append("one solver found an answer and another says there is none: don't trust this model until you know why")
        s.duals = run.duals


# ---------- a better answer from an existing one ----------
def neighbourhoods(model, x, seconds, seed=1, watch=None, stop=None, workers=8, more=None):
    """Large neighbourhood search: hold most key choices as they are, solve the rest exactly, keep what is better, again."""
    rng, keys = random.Random(seed), [v for v, _ in model.keys] or [v for v in model.vars if v.whole]
    end, best, rounds, better = time.monotonic() + seconds, list(x), 0, 0
    links = {} # variables that share a rule belong together
    for r in model.rules:
        if r.kind == "rel" and isinstance(r.rel.e, E) and len(r.rel.e.lin) < 60:
            ids = list(r.rel.e.lin)
            for i in ids: links.setdefault(i, []).append(ids)
    share, at = 0.3, value(model.objective(), best)
    while time.monotonic() < end and not (stop and stop()):
        free, size = set(), max(2, int(len(keys) * share))
        if rounds % 2 and links:
            todo = [rng.choice(keys).i]
            while todo and len(free) < size:
                i = todo.pop(0)
                if i in free: continue
                free.add(i)
                near = links.get(i, [])
                if near: todo += rng.choice(near)
        while len(free) < size: free.add(rng.choice(keys).i)
        sub = Model(); sub.rules, sub.goals = model.rules, model.goals
        sub.vars = _hold(model, keys, free, best)
        r = solve(sub, min(5, max(0.5, end - time.monotonic())), hint=dict(enumerate(best)), stop=stop, workers=workers, seed=seed + rounds)
        rounds += 1
        if r.x is not None and value(model.objective(), r.x) < at:
            best, at, better = r.x, value(model.objective(), r.x), better + 1
            if watch: watch(best, at)
        elif r.status == "optimal": share = min(1, share * 1.3)
        else: share = max(0.05, share * 0.8)
        if r.status == "optimal" and all(k.i in free for k in keys): return best, rounds, better, True # nothing was held, so this is the best there is
    return best, rounds, better, False


def _hold(model, keys, free, x):
    held = {v.i for v in keys if v.kind != "b" or x[v.i] == 1} - free # a choice not made may still be made
    return [Var(v.i, v.name, x[v.i], x[v.i], v.kind) if v.i in held else v for v in model.vars]
