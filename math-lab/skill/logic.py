# /// script
# requires-python = ">=3.12,<3.15"
# dependencies = ["z3-solver==5.5.0.0"]
# ///
"""Logic and rules: written rules become exact statements for the Z3 solver, which finds contradictions, loopholes, needless rules, proofs and models."""
import sys
sys.dont_write_bytecode = True  # a mod's files have to stay as the user approved them
import ast, re, time
from fractions import Fraction
import z3
import mlab
from mlab import FAIL, OPEN, PASS, Problem, result

ABOUT = "Rules, proofs and word problems for a solver (Z3): contradictions with the fewest rules behind them, loopholes, unneeded assumptions, models, and two encodings of one puzzle against each other."
EPILOG = """a rules file, one statement a line (# starts a note):
  enum Person: ann, bob, cy
  bool rain, wet
  int age, year
  real x
  func boss(Person): Person          (also bool, int, real as a result)
  rule adults: age >= 18
  rule wet-floor: rain -> wet
  rule nobody-own-boss: all(boss(p) != p for p in Person)
  intent grown-ups-only: age >= 21   (what the rules are meant to guarantee)
  goal wet                           (for prove; or --goal)
  answer boss, age                   (for puzzle: what a solution is; all plain names if left out)
in formulas: and or not -> <-> == != < <= > >= + - * / // % , all(.. for p in Person if ..), any(..), sum(..), count(.. for ..), distinct(a,b,c), abs min max,
             a if c else b, range(1,6) in place of an enum. = means == here.

examples:
  logic.py check rules.txt           contradictions, needless rules, rules that can never bite
  logic.py loophole rules.txt        a case that keeps every rule and breaks an intent
  logic.py prove rules.txt --goal "wet"
  logic.py prove --var "x real" --given "x*x == 4" --goal "x == 2"
  logic.py models rules.txt --most 5
  logic.py puzzle first.txt second.txt     do two people's encodings of one puzzle mean the same?"""


# ---------- reading ----------

def arrows(t):
    """-> and <-> become calls, because Python has no such signs. They bind weaker than everything else and -> goes to the right."""
    out, i = "", 0
    while i < len(t):  # insides of brackets first
        if t[i] in "([":
            depth, j = 1, i + 1
            while j < len(t) and depth:
                depth += (t[j] in "([") - (t[j] in ")]")
                j += 1
            if depth:
                raise Problem(f"a bracket isn't closed: {mlab.cut(t, 80)}")
            out += t[i] + arrows(t[i + 1: j - 1]) + t[j - 1]
            i = j
        else:
            out += t[i]
            i += 1

    def parts(s, sign):
        found, depth, last, k = [], 0, 0, 0
        while k < len(s):
            depth += (s[k] in "([") - (s[k] in ")]")
            if depth == 0 and s.startswith(sign, k) and not (sign == "->" and k and s[k - 1] == "<"):
                found.append(s[last:k])
                last = k = k + len(sign)
                continue
            k += 1
        return [*found, s[last:]]

    done = []
    for piece in parts(out, ","):
        # "a -> b for p in P": the arrow belongs before the "for".
        head, *tail = parts(piece, " for ") if ("->" in piece) else [piece]
        sides = []
        for side in parts(head, "<->"):
            *a, b = parts(side, "->")
            for x in reversed(a):
                b = f" implies_({x}, {b})"
            sides.append(b)
        text = sides[0]
        for s in sides[1:]:
            text = f" same_({text}, {s})"
        done.append(" for ".join([text, *tail]))
    return ",".join(done)


class World:
    """Names and their meaning. Two files can share one, so that their enums are the same."""

    sorts = {}

    def __init__(self):
        self.names, self.funcs, self.enums, self.kinds = {}, {}, {}, {}
        self.rules, self.intents, self.goals, self.answer = [], [], [], None

    def sort(self, t):
        t = t.strip()
        if t in self.enums:
            return self.enums[t][0]
        s = {"bool": z3.BoolSort(), "int": z3.IntSort(), "real": z3.RealSort()}.get(t.lower())
        if s is None:
            raise Problem(f"unknown kind {t}: bool, int, real or an enum named before")
        return s

    def declare(self, kind, rest):
        for n in re.split(r"[,\s]+", rest.strip()):
            if not n.isidentifier():
                raise Problem(f"{n!r} can't be a name")
            self.free(n)
            self.names[n], self.kinds[n] = z3.Const(n, self.sort(kind)), kind

    def free(self, n):
        if n in self.names or n in self.funcs or n in self.enums or any(n in e[1] for e in self.enums.values()):
            raise Problem(f"{n} is declared twice")

    def read(self, text):
        for i, raw in enumerate(text.splitlines(), 1):
            line = raw.split("#")[0].strip()
            for bad, good in mlab.NAMES.items():
                line = line.replace(bad, good)
            if not line:
                continue
            try:
                word, _, rest = line.partition(" ")
                word = word.rstrip(":")
                if word == "enum":
                    name, _, vals = rest.partition(":")
                    name, vals = name.strip(), tuple(v for v in re.split(r"[,\s]+", vals.strip()) if v)
                    if not name.isidentifier() or len(vals) < 1 or not all(v.isidentifier() for v in vals) or len(set(vals)) != len(vals):
                        raise Problem("write an enum as  enum Person: ann, bob")
                    for n in (name, *vals):
                        self.free(n)
                    if (name, vals) not in World.sorts:
                        World.sorts[name, vals] = z3.EnumSort(f"{name}{len(World.sorts)}", vals)
                    s, consts = World.sorts[name, vals]
                    self.enums[name] = (s, dict(zip(vals, consts)))
                elif word in ("bool", "int", "real"):
                    self.declare(word, rest)
                elif word == "func":
                    m = re.fullmatch(r"(\w+)\s*\(([^)]*)\)\s*:\s*(\w+)", rest.strip())
                    if not m:
                        raise Problem("write a function as  func boss(Person): Person")
                    self.free(m[1])
                    args = [a.strip() for a in m[2].split(",")]
                    self.funcs[m[1]] = (z3.Function(m[1], *(self.sort(a) for a in args), self.sort(m[3])), args, m[3])
                elif word in ("rule", "intent"):
                    m = re.match(r"([\w.-]+)\s*:\s*(.+)", rest)
                    name, body = (m[1], m[2]) if m else (f"line-{i}", rest)
                    group = self.rules if word == "rule" else self.intents
                    if any(name == r[0] for r in group):
                        raise Problem(f"two {word}s are called {name}")
                    group.append((name, self.formula(body), body.strip()))
                elif word == "goal":
                    self.goals.append((rest.strip(), self.formula(rest)))
                elif word == "answer":
                    self.answer = [n for n in re.split(r"[,\s]+", rest.strip()) if n]
                    for n in self.answer:
                        if n not in self.names and n not in self.funcs:
                            raise Problem(f"answer names {n}, which isn't declared")
                else:
                    raise Problem(f"a line starts with enum, bool, int, real, func, rule, intent, goal or answer, not with {word!r}")
            except Problem as e:
                raise Problem(f"line {i}: {e}")
        return self

    def formula(self, text):
        t = re.sub(r"(?<![<>=!])=(?!=)", "==", text.strip())
        try:
            node = ast.parse(arrows(t).strip(), mode="eval").body
        except (SyntaxError, ValueError, RecursionError):
            raise Problem(f"can't read: {mlab.cut(text, 120)}")
        f = self.of(node, {})
        if isinstance(f, bool):
            f = z3.BoolVal(f)
        if not z3.is_bool(f):
            raise Problem(f"this is a value, no statement: {mlab.cut(text, 120)}")
        return f

    def of(self, n, bound):
        go = lambda x: self.of(x, bound)
        try:
            if isinstance(n, ast.Constant) and isinstance(n.value, (bool, int, float)):
                if isinstance(n.value, bool):
                    return z3.BoolVal(n.value)
                return z3.IntVal(n.value) if isinstance(n.value, int) else z3.RealVal(str(Fraction(str(n.value))))
            if isinstance(n, ast.Name):
                if n.id in bound:
                    return bound[n.id]
                if n.id in self.names:
                    return self.names[n.id]
                for _, vals in self.enums.values():
                    if n.id in vals:
                        return vals[n.id]
                if n.id in ("true", "false"):
                    return z3.BoolVal(n.id == "true")
                raise Problem(f"nobody declared {n.id}")
            if isinstance(n, ast.BoolOp):
                return (z3.And if isinstance(n.op, ast.And) else z3.Or)(*(self.truth(go(v)) for v in n.values))
            if isinstance(n, ast.UnaryOp):
                x = go(n.operand)
                return z3.Not(self.truth(x)) if isinstance(n.op, ast.Not) else -x if isinstance(n.op, ast.USub) else x
            if isinstance(n, ast.BinOp):
                a, b = go(n.left), go(n.right)
                if z3.is_bool(a) or z3.is_bool(b):
                    raise Problem("true and false can't be calculated with: use count(..)")
                op = type(n.op)
                if op is ast.Div:
                    return z3.ToReal(a) / b if z3.is_int(a) else a / (z3.ToReal(b) if z3.is_int(b) else b)
                if op in (ast.FloorDiv, ast.Mod):
                    if not (z3.is_int(a) and z3.is_int(b)):
                        raise Problem("// and % need whole numbers")
                    if not (z3.is_int_value(b) and b.as_long() > 0):
                        raise Problem("// and % need a positive number on the right")
                    return a / b if op is ast.FloorDiv else a % b
                if op is ast.Pow:
                    if not isinstance(n.right, ast.Constant) or not isinstance(n.right.value, int) or not 0 <= n.right.value <= 12:
                        raise Problem("powers need a whole number from 0 to 12")
                    out = z3.IntVal(1)
                    for _ in range(n.right.value):
                        out = out * a
                    return out
                return {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b}[op]()
            if isinstance(n, ast.Compare):
                left, out = go(n.left), []
                for op, r in zip(n.ops, n.comparators):
                    if isinstance(op, (ast.In, ast.NotIn)):
                        if not isinstance(r, (ast.Tuple, ast.List, ast.Set)):
                            raise Problem("after in comes a list: x in (a, b)")
                        x = z3.Or(*(left == go(e) for e in r.elts))
                        out.append(x if isinstance(op, ast.In) else z3.Not(x))
                        continue
                    right = go(r)
                    if left.sort() != right.sort() and not (z3.is_arith(left) and z3.is_arith(right)):
                        raise Problem(f"can't compare {left} with {right}: they are different kinds of things")
                    if not isinstance(op, (ast.Eq, ast.NotEq)) and not z3.is_arith(left):
                        raise Problem(f"{left} has no order")
                    out.append({ast.Eq: lambda: left == right, ast.NotEq: lambda: left != right, ast.Lt: lambda: left < right, ast.LtE: lambda: left <= right, ast.Gt: lambda: left > right, ast.GtE: lambda: left >= right}[type(op)]())
                    left = right
                return z3.And(*out) if len(out) > 1 else out[0]
            if isinstance(n, ast.IfExp):
                return z3.If(self.truth(go(n.test)), go(n.body), go(n.orelse))
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords:
                return self.call(n.func.id, n.args, bound)
        except (z3.Z3Exception, KeyError) as e:
            raise Problem(f"kinds don't fit together: {mlab.cut(e, 120)}")
        raise Problem(f"{n.__class__.__name__} can't be used here")

    def truth(self, x):
        if not z3.is_bool(x):
            raise Problem(f"{x} is a value, no statement")
        return x

    def call(self, f, args, bound):
        go = lambda x: self.of(x, bound)
        if f in self.funcs:
            fn, kinds, _ = self.funcs[f]
            if len(args) != len(kinds):
                raise Problem(f"{f} takes {len(kinds)} values")
            return fn(*(go(a) for a in args))
        if f in ("all", "any", "sum", "count", "distinct", "min", "max") and len(args) == 1 and isinstance(args[0], ast.GeneratorExp):
            cases = [(cond, x) for cond, x in self.each(args[0].generators, args[0].elt, bound)]
            if len(cases) > 200000:
                raise Problem("too many cases")
            if f == "all":
                return z3.And(*(z3.Implies(c, self.truth(x)) for c, x in cases))
            if f == "any":
                return z3.Or(*(z3.And(c, self.truth(x)) for c, x in cases))
            if f == "count":
                return z3.Sum(z3.IntVal(0), *(z3.If(z3.And(c, self.truth(x)), 1, 0) for c, x in cases))
            if f == "sum":
                return z3.Sum(z3.IntVal(0), *(z3.If(c, x, 0) for c, x in cases))
            if any(not z3.is_true(z3.simplify(c)) for c, _ in cases):
                raise Problem(f"{f} can't have an if that depends on unknowns")
            x = [x for _, x in cases]
        else:
            x = [go(a) for a in args]
        if f == "implies_":
            return z3.Implies(self.truth(x[0]), self.truth(x[1]))
        if f == "same_":
            return self.truth(x[0]) == self.truth(x[1])
        if f == "distinct":
            return z3.Distinct(*x) if len(x) > 1 else z3.BoolVal(True)
        if f == "abs" and len(x) == 1:
            return z3.If(x[0] >= 0, x[0], -x[0])
        if f in ("min", "max") and x:
            out = x[0]
            for y in x[1:]:
                out = z3.If(y < out if f == "min" else y > out, y, out)
            return out
        raise Problem(f"unknown function {f}")

    def each(self, gens, elt, bound):
        """Every case of the for parts, written out. Conditions that are plainly false are left out."""
        if not gens:
            yield z3.BoolVal(True), self.of(elt, bound)
            return
        g, *more = gens
        if not isinstance(g.target, ast.Name):
            raise Problem("write  for p in Person")
        if isinstance(g.iter, ast.Name) and g.iter.id in self.enums:
            values = self.enums[g.iter.id][1].values()
        elif isinstance(g.iter, ast.Call) and getattr(g.iter.func, "id", "") == "range" and 1 <= len(g.iter.args) <= 2:
            ends = [z3.simplify(self.of(a, bound)) for a in g.iter.args]
            if not all(z3.is_int_value(e) for e in ends):
                raise Problem("range needs plain numbers")
            ends = [e.as_long() for e in ends]
            values = [z3.IntVal(v) for v in range(*ends)]
            if len(values) > 5000:
                raise Problem("a range over 5000")
        elif isinstance(g.iter, (ast.Tuple, ast.List)):
            values = [self.of(e, bound) for e in g.iter.elts]
        else:
            raise Problem("after in comes an enum, range(a, b) or a list")
        for v in values:
            b = {**bound, g.target.id: v}
            conds = [z3.simplify(self.truth(self.of(c, b))) for c in g.ifs]
            if any(z3.is_false(c) for c in conds):
                continue
            conds = [c for c in conds if not z3.is_true(c)]
            for c, x in self.each(more, elt, b):
                yield (z3.And(*conds, c) if conds else c), x

    # ---------- showing a case ----------

    def shown(self, m, only=None):
        out = {}
        for n, c in self.names.items():
            if only is None or n in only:
                out[n] = say(m.eval(c, model_completion=True))
        for n, (fn, kinds, _) in self.funcs.items():
            if (only is None or n in only) and all(k in self.enums for k in kinds):
                for args in combos([list(self.enums[k][1].items()) for k in kinds]):
                    out[f"{n}({', '.join(a for a, _ in args)})"] = say(m.eval(fn(*(v for _, v in args)), model_completion=True))
        return out

    def atoms(self, only):
        """What makes one solution different from another."""
        out = {}
        for n in only:
            if n in self.names:
                out[n] = self.names[n]
            else:
                fn, kinds, _ = self.funcs[n]
                if not all(k in self.enums for k in kinds):
                    raise Problem(f"answer: {n} has endless arguments, so solutions can't be compared by it")
                for args in combos([list(self.enums[k][1].items()) for k in kinds]):
                    out[f"{n}({', '.join(a for a, _ in args)})"] = fn(*(v for _, v in args))
        return out


def combos(lists):
    out = [()]
    for x in lists:
        out = [(*o, v) for o in out for v in x]
    return out


def say(v):
    if z3.is_rational_value(v):
        return str(v.as_fraction())
    if z3.is_algebraic_value(v):
        return v.approx(10).as_decimal(8).rstrip("?") + "..."
    return str(v).lower() if z3.is_bool(v) else str(v)


def case(d, most=14):
    d = [f"{k} = {v}" for k, v in d.items()]
    return ", ".join(d[:most]) + (f" and {len(d) - most} more" if len(d) > most else "") or "any case at all"


# ---------- asking ----------

class Ask:
    def __init__(self, seconds):
        self.end, self.each = time.perf_counter() + seconds, seconds

    def solver(self, seed=None):
        s = z3.Solver()
        s.set("timeout", int(max(0.2, self.end - time.perf_counter()) * 1000))
        if seed is not None:
            s.set("random_seed", seed)
        return s

    def sat(self, fs):
        """(True, model), (False, None) or (None, None)."""
        s = self.solver()
        s.add(*fs)
        r = s.check()
        return (True, s.model()) if r == z3.sat else (False, None) if r == z3.unsat else (None, None)

    def core(self, named, extra=()):
        """The fewest names that clash, in the sense that none can be left out. None when it isn't settled that they clash."""
        s = self.solver()
        marks = {n: z3.Bool(f"mark!{i}") for i, (n, _) in enumerate(named)}
        s.add(*extra, *(z3.Implies(marks[n], f) for n, f in named))
        if s.check(*marks.values()) != z3.unsat:
            return None, False
        inside = {str(c) for c in s.unsat_core()}
        keep, sure = [(n, f) for n, f in named if str(marks[n]) in inside], True
        for x in list(keep):
            rest = [y for y in keep if y is not x]
            got = self.sat([f for _, f in rest] + list(extra))[0]
            if got is False:
                keep = rest
            elif got is None:
                sure = False
        return [n for n, _ in keep], sure


def load(req, key="path"):
    w = World()
    if req.get(key):
        w.read(req[key]["text"])
    for v in req.get("var") or []:
        *n, kind = v.replace(",", " ").split()
        w.declare(kind, " ".join(n))
    for i, g in enumerate(req.get("given") or [], 1):
        w.rules.append((f"given-{i}", w.formula(g), g))
    return w


def text_of(w, names):
    return [f"{n}: {mlab.cut(t, 140)}" for n, _, t in w.rules if n in names]


def title(req, what):
    return req.get("say") or f"{what} {req['path']['file']}" if req.get("path") else req.get("say") or what


def check(req):
    w, ask = load(req), Ask(req["seconds"])
    if not w.rules:
        raise Problem("the file has no rules")
    named, said = [(n, f) for n, f, _ in w.rules], title(req, "the rules in")
    ok, m = ask.sat([f for _, f in named])
    if ok is None:
        return result(OPEN, "none", "The solver couldn't decide whether these rules fit together.", [], "Give whole numbers bounds, avoid products of unknowns, or split the rules.", claim=said)
    if not ok:
        core, sure = ask.core(named)
        details = dict(core=core)
        return result(FAIL, "refutation", f"The rules contradict each other: {len(core)} of {len(named)} are enough for that.", text_of(w, core) + (["leave out any one of these and they fit together"] if sure else ["there may be a smaller group"]), "Decide which of these gives way. Then check again: there can be a second contradiction.",
                      f"all {len(named)} rules", claim=f"{said} fit together", details=details, records=[("found", dict(claim=mlab.cut(f"{said} fit together", 200), where=f"{len(named)} rules", at=mlab.cut("; ".join(core), 200), how="contradiction", exact=True, smallest=sure))], key=[FAIL, sorted(core)])
    needless, dead, lines = [], [], [f"for example {case(w.shown(m))}"]
    left = list(named)
    for n, f in reversed(named):  # later rules give way first
        rest = [(k, g) for k, g in left if k != n]
        if len(left) > 1 and ask.sat([g for _, g in rest] + [z3.Not(f)])[0] is False:
            needless.append(n)
            left = rest
    for n, f in named:
        if z3.is_implies(f) and ask.sat([g for k, g in named if k != n] + [f, f.arg(0)])[0] is False:
            dead.append(n)
    if needless:
        lines.append(f"follow from the others, so they add nothing: {', '.join(reversed(needless))}")
    if dead:
        lines.append(f"never bite, because their condition can't happen: {', '.join(dead)}")
    for n, f, _ in w.intents:
        if ask.sat([g for _, g in named] + [z3.Not(f)])[0]:
            lines.append(f"there is a loophole around the intent {n}: run loophole")
    return result(PASS, "proof", f"The {len(named)} rules fit together.", lines, "Fitting together says nothing about whether they do what you want: write intents and run loophole.", f"all {len(named)} rules", claim=f"{said} fit together", details=dict(example=w.shown(m), needless=needless[::-1], dead=dead), key=[PASS, sorted(needless), sorted(dead)])


def loophole(req):
    w, ask = load(req), Ask(req["seconds"])
    if not w.intents:
        raise Problem("write what the rules are meant to guarantee:  intent name: formula")
    named, said, lines, open_, holes = [f for _, f, _ in w.rules], title(req, "the rules in"), [], [], []
    if ask.sat(named)[0] is False:
        return result(FAIL, "refutation", "The rules contradict each other, so no case can keep them all.", [], "Run check first.", claim=said)
    for n, f, t in w.intents:
        ok, m = ask.sat([*named, z3.Not(f)])
        if ok is None:
            open_.append(n)
            lines.append(f"{n}: couldn't be decided")
        elif ok:
            holes.append((n, w.shown(m)))
            lines.append(f"{n}: broken by {case(holes[-1][1])}")
        else:
            lines.append(f"{n}: always kept")
    details, covers = dict(loopholes=[dict(intent=n, case=c) for n, c in holes]), f"{len(w.intents)} intents against {len(named)} rules, every possible case"
    if holes:
        return result(FAIL, "refutation", f"Loophole: a case keeps every rule and still breaks {holes[0][0]}.", lines, "Close it with a new rule, and run this again. Or the case is fine and the intent was too strict.", covers, claim=f"{said} guarantee their intents", details=details,
                      records=[("found", dict(claim=mlab.cut(f"{said} guarantee: {n}", 200), where=f"{len(named)} rules", at=mlab.cut(case(c), 200), how="loophole", exact=True, smallest=False)) for n, c in holes[:1]], key=[FAIL, sorted(n for n, _ in holes)])
    if open_:
        return result(OPEN, "none", "No loophole found, but the solver couldn't decide every intent.", lines, "Bound the numbers or split the intent.", covers, claim=said, details=details)
    return result(PASS, "proof", "No loophole: whoever keeps the rules keeps every intent.", lines, "That is about the rules as written here. Let a second reader compare them with the real text.", covers, ["the rules as written here say the same as the real ones"], claim=f"{said} guarantee their intents", details=details)


def prove(req):
    w, ask = load(req), Ask(req["seconds"])
    if req["goal"]:
        w.goals = [(req["goal"], w.formula(req["goal"]))]
    if len(w.goals) != 1:
        raise Problem('give one goal: --goal "formula", or a line  goal formula')
    text, goal = w.goals[0]
    named = [(n, f) for n, f, _ in w.rules]
    given = "; ".join(t for _, _, t in w.rules)
    said = req.get("say") or mlab.cut(f"{text}   given {given or 'nothing'}", 400)
    ok, m = ask.sat([*(f for _, f in named), z3.Not(goal)])
    if ok is None:
        return result(OPEN, "none", "The solver couldn't decide it.", [], "Help it: a lemma as an extra rule, bounds for numbers, a smaller case. For real functions use certify.py bound.", claim=said)
    if ok:
        at = case(w.shown(m))
        return result(FAIL, "refutation", f"It doesn't follow. In this case everything given is so and the goal is not: {at}", [], "Add the condition this case breaks, or give up the goal. Check first that the case is what you meant to allow.", "one case", claim=said, details=dict(case=w.shown(m)),
                      records=[("found", dict(claim=mlab.cut(text, 200), where=mlab.cut(f"given {given or 'nothing'}", 120), at=mlab.cut(at, 200), how="logic", exact=True, smallest=False))], key=[FAIL])
    if named and ask.sat([f for _, f in named])[0] is False:
        core, _ = ask.core(named)
        return result(FAIL, "none", "Worthless: what is given contradicts itself, so everything follows from it.", text_of(w, core), "Repair the assumptions first.", claim=said, details=dict(core=core), key=[FAIL, "vacuous"])
    core, sure = ask.core(named, [z3.Not(goal)]) if named else ([], True)
    idle = [n for n, _ in named if n not in (core or [])]
    lines = [f"needs: {', '.join(core) if core else 'nothing at all, it is always so'}"] + ([f"not needed: {', '.join(idle)}"] if idle else [])
    if not sure:
        lines.append("perhaps fewer would do")
    # A second run with other settings: two answers by one program are weak, but a wrong turn rarely happens twice.
    s = ask.solver(seed=7)
    s.set("arith.solver", 2)
    s.add(*(f for n, f in named if n in (core or [])), z3.Not(goal))
    if s.check() == z3.sat:
        return result(OPEN, "none", "The solver gave two different answers. Don't trust either.", lines, "Keep the file: this is a fault in the solver or in this tool.", claim=said)
    return result(PASS, "proof", f"It follows: {mlab.cut(text, 200)}", lines, "State the needed assumptions in the lemma. The unneeded ones can go: that makes it stronger." if idle else "Use it as evidence for the lemma.", "every case, by the Z3 solver", claim=said, details=dict(needs=core, idle=idle), key=[PASS, sorted(core or [])])


def solutions(w, ask, only, most, extra=()):
    """Solutions that differ in what counts, and whether that is all of them."""
    atoms, s, out = w.atoms(only), ask.solver(), []
    s.add(*(f for _, f, _ in w.rules), *extra)
    while len(out) <= most:
        r = s.check()
        if r != z3.sat:
            return out, r == z3.unsat
        m = s.model()
        vals = {k: m.eval(a, model_completion=True) for k, a in atoms.items()}
        out.append(vals)
        if not vals:
            return out, True
        s.add(z3.Or(*(atoms[k] != v for k, v in vals.items())))
    return out[:most], False


def answers(w):
    return w.answer or [*w.names, *(n for n, (_, kinds, _) in w.funcs.items() if all(k in w.enums for k in kinds))]


def models(req):
    w, ask = load(req), Ask(req["seconds"])
    got, every = solutions(w, ask, answers(w), req["most"])
    said, lines = title(req, "the solutions of"), [case({k: say(v) for k, v in g.items()}) for g in got]
    if not got:
        return result(FAIL if every else OPEN, "refutation" if every else "none", "There is no solution." if every else "The solver couldn't decide.", [], "Run check: it names the rules that clash." if every else "", claim=said)
    head = f"Exactly {len(got)} solution{'s' * (len(got) != 1)}." if every else f"At least {len(got)} solutions; there are more or it ran out of time."
    return result(PASS if every else OPEN, "proof" if every else "test", head, lines, "For a word problem let someone else encode it too and run puzzle: the solver can't see a misread sentence.", "every case" if every else f"the first {len(got)}", ["the rules as written here say the same as the problem"], dict(solutions=[{k: say(v) for k, v in g.items()} for g in got[:20]]), claim=said, key=[len(got), every])


def puzzle(req):
    a, b, ask = load(req, "first"), load(req, "second"), Ask(req["seconds"])
    na, nb = answers(a), answers(b)
    common = [n for n in na if n in nb]
    if a.answer and b.answer and set(na) != set(nb):
        raise Problem(f"the two files answer different things: {', '.join(sorted(set(na) ^ set(nb)))}")
    if not common:
        raise Problem("the two files share no names. Agree on the names of what is asked, with a line such as  answer age, boss")
    for n in common:
        ka, kb = (w.kinds.get(n) or str(w.funcs[n][0].range()) + str(w.funcs[n][1]) for w in (a, b))
        if ka != kb or (n in a.names and a.names[n].sort() != b.names[n].sort()):
            raise Problem(f"{n} is a different kind of thing in the two files (the same enum needs the same names in the same order)")
    said = req.get("say") or f"{req['first']['file']} and {req['second']['file']} say the same"
    names, diff, lines, counts, whole = (req["first"]["file"], req["second"]["file"]), None, [], [], True
    for i, (x, y) in enumerate(((a, b), (b, a))):
        got, every = solutions(x, ask, common, req["most"])
        counts.append(f"{len(got)}" + ("" if every else " or more"))
        whole &= every
        ya, xa = y.atoms(common), x.atoms(common)
        for g in got:
            pinned = [ya[k] == v for k, v in g.items()]
            ok = ask.sat([f for _, f, _ in y.rules] + pinned)[0]
            if ok is None:
                whole = False
            if ok is False:
                core, _ = ask.core([(n, f) for n, f, _ in y.rules], pinned)
                diff = diff or (i, {k: say(v) for k, v in g.items()}, core or [])
                break
        del xa
    lines.append(f"solutions: {counts[0]} in {names[0]}, {counts[1]} in {names[1]}, compared by {', '.join(common)}")
    if diff:
        i, g, core = diff
        lines.append(f"{names[1 - i]} forbids it by: " + "; ".join(text_of(b if i == 0 else a, core)))
        return result(FAIL, "refutation", f"They differ. {names[i]} allows this and {names[1 - i]} does not: {case(g)}", lines, "Read the sentence behind those rules once more: one of the two misread it, or it can be read in two ways.", f"solutions {counts[0]} and {counts[1]}", claim=said, details=dict(case=g, allowed_by=names[i], forbidden_by=core),
                      records=[("found", dict(claim=mlab.cut(said, 200), where="two encodings", at=mlab.cut(case(g), 200), how="two encodings compared", exact=True, smallest=False))], key=[FAIL])
    if not whole:
        return result(OPEN, "test", "No difference found, but not every solution was compared.", lines, "Raise --most, or bound the numbers.", f"solutions {counts[0]} and {counts[1]}", claim=said)
    if counts[0] == "0":
        return result(FAIL, "none", "Both encodings agree that there is no solution.", lines, "A real puzzle has one: run check on each to see which rules clash.", claim=said, key=[FAIL, 0])
    got = solutions(a, ask, common, 3)[0]
    return result(PASS, "proof", f"Both encodings have the same {counts[0]} solution{'s' * (counts[0] != '1')}.", lines + [case({k: say(v) for k, v in g.items()}) for g in got], "Two readers agree, which is good but no proof that both read it right." if counts[0] == "1" else "More than one solution: a puzzle with one answer has a sentence that neither wrote down.",
                  "every solution of both", ["both readers understood the problem"], claim=said, details=dict(solutions=[{k: say(v) for k, v in g.items()} for g in got]), key=[PASS, counts[0]])


# ---------- planted cases ----------

CLASH = [  # rules, the core
    ("int age\nrule a: age >= 18\nrule b: age < 16\nrule c: age != 17", {"a", "b"}),
    ("bool r, w, o\nrule a: r -> w\nrule b: w -> not o\nrule c: r\nrule d: o\nrule e: w or o", {"a", "b", "c", "d"}),
    ("enum P: ann, bob, cy\nenum D: mon, tue\nfunc day(P): D\nrule each: distinct(day(p) for p in P)\nrule x: day(ann) = mon", {"each"}),
    ("int a, b\nrule s: a + b = 10\nrule d: a - b = 3\nrule p: a > 0", {"s", "d"}),
    ("enum P: a1, b1, c1\nfunc likes(P, P): bool\nrule one: all(count(likes(p,q) for q in P) = 1 for p in P)\nrule self: all(not likes(p,p) for p in P)\nrule sym: all(likes(p,q) -> likes(q,p) for p in P for q in P)", {"one", "self", "sym"}),
    ("real x\nrule sq: x*x < 0", {"sq"}),
]
FINE = [
    "int age\nrule a: age >= 18\nrule b: age < 66\nrule c: age != 17", "bool r, w\nrule a: r -> w\nrule b: not w", "enum P: ann, bob\nfunc boss(P): P\nrule a: all(boss(p) != p for p in P)",
    "real x\nrule a: x*x = 2\nrule b: x < 0", "int a, b\nrule a: a + b = 10\nrule b: a - b = 4", "bool a, b\nrule x: (a <-> b) and (a -> b)\nrule y: a or b",
]
ZEBRA = """enum H: h1, h2, h3
enum C: red, green, blue
func colour(H): C
func pet(H): bool
answer colour
rule all: distinct(colour(h) for h in H)
rule red-first: colour(h1) = red
rule {}
"""


def selftest(req):
    bad, caught, alarms, base = [], 0, 0, dict(seconds=20, var=None, given=None, say=None, goal=None, most=1000)
    f = lambda t: dict(file="t", text=t)
    for t, core in CLASH:
        r = check({**base, "path": f(t)})
        ok = r["verdict"] == FAIL and set(r["details"]["core"]) == core
        caught += ok
        if not ok:
            bad.append(f"missed: {t!r}: {r['headline']} {r['details']}")
    for t in FINE:
        r = check({**base, "path": f(t)})
        if r["verdict"] != PASS:
            alarms += 1
            bad.append(f"false alarm: {t!r}: {r['headline']}")
    proofs = [(["x real"], ["x*x == 4"], "x == 2", FAIL), (["x real"], ["x*x == 4", "x > 0"], "x == 2", PASS), (["p q bool"], ["p -> q", "not q"], "not p", PASS), (["p q bool"], ["p -> q", "q"], "p", FAIL), (["n int"], [], "(n*n + n) % 2 == 0", None),
              (["a b real"], [], "a*a + b*b >= 2*a*b", PASS), (["a b c bool"], ["a -> b -> c"], "a and b -> c", PASS), (["a b c bool"], ["(a -> b) -> c"], "a -> (b -> c)", PASS), (["a b c bool"], ["a -> (b -> c)"], "(a -> b) -> c", FAIL), (["p bool"], ["p", "not p"], "p", FAIL), (["x y int"], ["x < y"], "x + 1 <= y", PASS), (["x y real"], ["x < y"], "x + 1 <= y", FAIL)]
    for var, given, goal, want in proofs:
        r = prove({**base, "var": var, "given": given, "goal": goal})
        if want and r["verdict"] != want:
            bad.append(f"prove {given} |- {goal}: {r['headline']}")
    r = prove({**base, "var": ["a b c bool"], "given": ["a", "a -> b", "c"], "goal": "b"})
    if r["details"].get("idle") != ["given-3"]:
        bad.append(f"the needless assumption wasn't named: {r['lines']}")
    r = check({**base, "path": f("int x\nrule a: x > 5\nrule b: x > 3\nrule c: x < 0 -> x = 7")})
    if r["details"]["needless"] != ["b", "c"] or r["details"]["dead"] != ["c"]:
        bad.append(f"needless or dead rules: {r['details']}")
    r = loophole({**base, "path": f("int days\nbool paid, member\nrule late: days > 14 -> paid\nrule m: member -> not paid\nintent late-pays: days > 14 -> paid\nintent members-late: member and days > 20 -> paid\nintent early-free: days < 5 -> not paid")})
    if r["key"] != [FAIL, ["early-free"]]:
        bad.append(f"loophole: {r['key']} {r['lines']}")
    same = puzzle({**base, "first": f(ZEBRA.format("g: colour(h2) = green")), "second": f(ZEBRA.format("g: colour(h3) != green"))})
    other = puzzle({**base, "first": f(ZEBRA.format("g: colour(h2) != red")), "second": f(ZEBRA.format("g: colour(h3) != green"))})
    if same["key"] != [PASS, "1"] or other["verdict"] != FAIL or other["details"]["case"].get("colour(h3)") != "green":
        bad.append(f"puzzle: {same['headline']} / {other['headline']}")
    queens = "\n".join(["int " + ", ".join(f"q{i}" for i in range(1, 7)), *(f"rule r{i}: 1 <= q{i} <= 6" for i in range(1, 7)), *(f"rule c{i}{j}: q{i} != q{j} and abs(q{i} - q{j}) != {j - i}" for i in range(1, 7) for j in range(i + 1, 7))])
    r = models({**base, "path": f(queens)})
    if r["key"] != [4, True]:  # A000170
        bad.append(f"6 queens have 4 solutions: {r['headline']}")
    return result(FAIL if bad else PASS, "none", "logic.py selftest: " + ("FAILED" if bad else "fine"), [f"contradictions found with their exact core: {caught} of {len(CLASH)}", f"sound rules called contradictory: {alarms} of {len(FINE)}", *bad])


if __name__ == "__main__":
    p = mlab.parser("logic.py", ABOUT, EPILOG)
    sub = p.add_subparsers(dest="cmd")
    for name, what in (("check", "do the rules fit together?"), ("loophole", "a case that keeps the rules and breaks an intent"), ("prove", "does the goal follow?"), ("models", "the solutions"), ("puzzle", "two encodings of one puzzle")):
        s = mlab.common(sub.add_parser(name, help=what))
        if name == "puzzle":
            s.add_argument("first")
            s.add_argument("second")
        else:
            s.add_argument("path", nargs="?" if name == "prove" else None)
        if name == "prove":
            s.add_argument("--var", action="append", help='"x y real"')
            s.add_argument("--given", action="append", help="an assumption, as often as you like")
            s.add_argument("--goal")
        if name in ("models", "puzzle"):
            s.add_argument("--most", type=int, default=10 if name == "models" else 2000)
        s.add_argument("--say", help="the claim in words, for the record")
        s.add_argument("--seconds", type=float, default=60)
    sub.add_parser("selftest", help="planted rules, contradictory and sound ones")
    raise SystemExit(mlab.main("logic.py", p, dict(check=check, loophole=loophole, prove=prove, models=models, puzzle=puzzle, selftest=selftest), files=["path", "first", "second"]))
