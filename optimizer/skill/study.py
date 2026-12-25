"""Questions about a model: why there is no plan, what the rules cost, what noise does, trade-offs, and repairing a plan."""
import copy
import math
import random
import time
from fractions import Fraction

import check
import core
from core import E, Model, ModelError, Rel, Rule, add, bounds, constant, expr, mul, num, total, value
from templates import KINDS, clean, say


def variant(model, rules=None, goals=None):
    m = Model()
    m.vars, m.rules, m.goals, m.black, m.keys = list(model.vars), list(model.rules if rules is None else rules), list(model.goals if goals is None else goals), model.black, model.keys
    return m


# ---------- no plan keeps every rule ----------
def conflict(model, seconds=60, workers=8):
    """The smallest set of rules that can't hold together: take away any one and there is a plan. QuickXplain."""
    end, names, asked = time.monotonic() + seconds, list(model.names()), [0]
    def holds(active): # True: there is a plan. False: proven that there is none. None: not known in time
        asked[0] += 1
        r = core.solve(model, max(0.5, min(seconds / 4, end - time.monotonic())), active=set(active), feasible_only=True, workers=workers)
        return True if r.x is not None else False if r.status == "infeasible" else None
    if holds(names) is not False: return {"found": False, "why": "There is a plan that keeps every rule, or the time was too short to know."}
    if holds([]) is False: return {"found": True, "rules": [], "minimal": True, "solves": asked[0], "why": "The input itself leaves nothing to choose: even without any of the named rules there is no plan."}
    def search(base, new, rest):
        if new and holds(base) is False: return []
        if len(rest) == 1: return rest
        half = len(rest) // 2; a, b = rest[:half], rest[half:]
        second = search(base + a, a, b)
        return search(base + second, second, a) + second
    got = search([], [], names)
    sure = holds(got) is False
    needed = {r: holds([x for x in got if x != r]) for r in got}
    return {"found": sure, "rules": got, "minimal": sure and all(needed.values()), "solves": asked[0], "why": "" if sure else "The time was too short to find the exact set."}


def relax(model, seconds=30, workers=8):
    """The least that has to give: fewest rules first, then the smallest change relative to each limit."""
    whole = all(v.whole for v in model.vars)
    m, soft, stiff = variant(model, []), {}, []
    names = model.names()
    for rule, group in names.items():
        rels = [r for r in group if r.kind == "rel"]
        if not all(r.relax for r in group) or any(r.kind not in ("rel", "cumulative") for r in group): stiff.append(rule); continue
        nums = [Fraction(a) for r in rels for a in [*(r.rel.e.lin.values() if isinstance(r.rel.e, E) else []), r.rel.lo or 0, r.rel.hi or 0]] + [Fraction(a) for r in group if r.kind == "cumulative" for u in [*r.args[1], r.args[2]] for a in [*u.lin.values(), u.c]]
        far = max([0] + [model.span(r.rel) if model.span(r.rel) is not None else math.inf for r in rels] + [sum(float(bounds(u, model.vars)[1]) for u in r.args[1]) for r in group if r.kind == "cumulative"])
        ends = [abs(float(e)) for r in rels for e in (r.rel.lo, r.rel.hi) if e is not None] + [float(r.args[2].c) for r in group if r.kind == "cumulative"]
        if whole and not math.isinf(far):
            step = Fraction(1, math.lcm(1, *(a.denominator for a in nums)))
            s = m.int(f"give {rule}", 0, math.ceil(far / step)); give = s * step
        else:
            step, s = None, m.num(f"give {rule}", 0, None if math.isinf(far) else far); give = expr(s)
        hit = None
        if not math.isinf(far): hit = m.bool(f"touch {rule}"); m.rules.append(Rule("rel", None, core.rel(add(give, mul(hit, math.ceil(far) + 1), -1), None, 0)))
        price = next((r.relax for r in group if r.relax is not True), None)
        soft[rule] = (give, hit, max(ends, default=1) or 1, price)
    for r in model.rules:
        if r.rule not in soft: m.rules.append(r); continue
        give = soft[r.rule][0]
        if r.kind == "cumulative": m.rules.append(Rule("cumulative", None, args=(r.args[0], r.args[1], add(r.args[2], give, 1)))); continue
        if r.rel.lo is not None: m.rules.append(Rule("rel", None, core.rel(add(r.rel.e, give, 1), r.rel.lo, None), r.when))
        if r.rel.hi is not None: m.rules.append(Rule("rel", None, core.rel(add(r.rel.e, give, -1), None, r.rel.hi), r.when))
    m.goals = [["give", total([mul(hit, 100000) for g, hit, _, p in soft.values() if hit is not None and p is None] + [mul(g, num(p) * 1000 if p is not None else Fraction(max(1, round(1000 / size)))) for g, _, size, p in soft.values()]), "min", 1]]
    r = core.solve(m, seconds, workers=workers)
    if r.x is None: return {"found": False, "why": "Even with every limit loosened there is no plan. Rules about order, overlap and rounds were kept: " + ", ".join(stiff[:5]) if r.status == "infeasible" else "The time was too short."}
    out = []
    for rule, (give, *_) in soft.items():
        g = value(give, r.x)
        if float(g) <= 1e-7: continue
        group = names[rule]
        ends = {("lo" if r_.rel.hi is None else "hi", r_.rel.lo if r_.rel.hi is None else r_.rel.hi) for r_ in group if r_.kind == "rel"} | {("hi", r_.args[2].c) for r_ in group if r_.kind == "cumulative"}
        to = None
        if len(ends) == 1: (side, at), = ends; to = clean(at + g if side == "hi" else at - g)
        out.append({"rule": rule, "by": clean(g), "to": to})
    return {"found": True, "proven": r.status == "optimal", "give": out, "x": r.x[: len(model.vars)]}


# ---------- what each rule costs ----------
def loosen(model, rule, by):
    out = []
    for r in model.rules:
        if r.rule != rule or r.kind not in ("rel", "cumulative"): out.append(r); continue
        if r.kind == "cumulative": out.append(Rule(r.kind, rule, args=(r.args[0], r.args[1], add(r.args[2], by, 1)))); continue
        out.append(Rule("rel", rule, Rel(r.rel.e, None if r.rel.lo is None else r.rel.lo - by, None if r.rel.hi is None else r.rel.hi + by), r.when, r.relax))
    return variant(model, out)


def nearest(model, x):
    """The rules that give, those with the least room in this answer first. With whole numbers a rule can cost a lot and still leave some room."""
    room, names = {}, model.names()
    for r in model.rules:
        if not r.rule or (r.when is not None and x[r.when.i] != 1) or not any(g.relax for g in names[r.rule]): continue
        if r.kind != "rel": left = 0.0
        else:
            v, size = float(value(r.rel.e, x)), max(1.0, abs(float(r.rel.lo or 0)), abs(float(r.rel.hi or 0)))
            left = min([(v - float(r.rel.lo)) / size] if r.rel.lo is not None else [math.inf], [(float(r.rel.hi) - v) / size] if r.rel.hi is not None else [math.inf])[0]
        n, many = room.get(r.rule, (math.inf, 0)); room[r.rule] = (min(n, max(0.0, round(left, 6))), many + (left <= 1e-6))
    return sorted(room, key=lambda k: (room[k][0], -room[k][1]))


def costs(model, base, seconds=60, most=8, workers=8):
    """What the binding rules cost: solved again without each of them, and with each a little looser."""
    end, sign, out, prices = time.monotonic() + seconds, model.sign, [], {}
    for n, d in base.duals or []:
        r = model.rules[n]
        if r.rule: prices[r.rule] = prices.get(r.rule, 0) + d
    todo = sorted(prices, key=lambda k: -abs(prices[k]) * max(1, *(abs(float(e)) for r in model.names()[k] for e in (r.rel.lo, r.rel.hi) if e is not None))) if prices else nearest(model, base.x)
    every = set(model.names())
    done = 0
    for rule in todo:
        if done >= most or time.monotonic() > end: break
        left = max(0.5, (end - time.monotonic()) / max(1, min(most, len(todo)) - done) / 2); done += 1
        r = core.solve(model, left, active=every - {rule}, hint=dict(enumerate(base.x)), workers=workers)
        row = {"rule": rule}
        if r.status == "unbounded": row["without"] = None; row["endless"] = True
        elif r.value is None: continue
        else:
            row["without"] = float(max(0, sign * (base.value - r.value))); row["sure"] = r.status == "optimal" and base.status == "optimal"
            if row["without"] <= 1e-7 * max(1, abs(float(base.value))) and rule not in prices: continue
        group = model.names()[rule]
        if all(g.relax for g in group) and all(g.kind in ("rel", "cumulative") for g in group):
            ends = [abs(e) for g in group for e in ((g.rel.lo, g.rel.hi) if g.kind == "rel" else (g.args[2].c,)) if e is not None]
            size = max(ends, default=1); by = 1 if size >= 5 or all(Fraction(e).denominator == 1 for e in ends) else Fraction(size) / 10
            r = core.solve(loosen(model, rule, by), left, hint=dict(enumerate(base.x)), workers=workers)
            if r.value is not None: row["by"] = clean(by); row["looser"] = float(max(0, sign * (base.value - r.value)))
        if rule in prices: row["price"] = abs(prices[rule])
        out.append(row)
    out.sort(key=lambda r: -(math.inf if r.get("endless") else r["without"]))
    return {"rules": out, "looked": done, "of": len(todo)}


# ---------- noisy inputs ----------
def fields(data, kind, chosen=()):
    """(table, field, which way hurts: 1 more, -1 less, 0 only the goal)."""
    out = []
    for f in chosen or KINDS[kind].noise:
        table, _, name = f.partition(".")
        if table not in data and f == table and isinstance(data.get(f), (int, float)): out.append((None, f, 0)); continue
        t = data.get(table)
        if not isinstance(t, list): continue
        names = [k for k in dict.fromkeys(k for r in t for k in r) if k not in ("id", "min", "max", "count", "step", "job", "machine")] if name == "*" else [name]
        for k in names:
            if not any(isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool) for r in t): continue
            way = 0 if k in ("cost", "value", "distance") else -1 if k == "capacity" else 1
            if kind == "blend" and k != "cost": way = next((1 if l.get("max") is not None else -1 for l in data.get("limits") or [] if l["what"] == k), 0)
            out.append((table, k, way))
    return out


def shaken(data, where, pct, rng=None, margin=None):
    """The input with noise of up to `pct` either way, or with a margin on the side that hurts."""
    d = copy.deepcopy(data)
    for table, k, way in where:
        for r in [d] if table is None else d[table]:
            if not isinstance(r.get(k), (int, float)): continue
            f = 1 + rng.uniform(-pct, pct) if rng else 1 + way * margin
            r[k] = float(f"{r[k] * f:.4g}") if rng else clean(Fraction(math.ceil(Fraction(repr(r[k] * f)) * 1000 - Fraction(1, 1000)) if way >= 0 else math.floor(Fraction(repr(r[k] * f)) * 1000 + Fraction(1, 1000)), 1000))
    return d


def stands(data, plan, where, pct, tries, seed, kind):
    """How often the plan still keeps every rule, what it then comes to, and what breaks first."""
    rng, ok, vals, why = random.Random(seed), 0, [], {}
    for _ in range(tries):
        r = check.verify(shaken(data, where, pct, rng), plan, kind=kind)
        if r["verdict"] == "pass": ok += 1; vals.append(r["value"])
        else:
            for p in r["problems"][:3]: k = "".join(c for c in p if not c.isdigit()).replace(" .", " "); why.setdefault(k, [0, p]); why[k][0] += 1
    vals.sort()
    at = lambda s: vals[min(len(vals) - 1, int(s * len(vals)))] if vals else None
    return {"share": ok / tries, "tries": tries, "low": at(0.05), "middle": at(0.5), "high": at(0.95), "breaks": [[p, n / tries] for n, p in sorted(why.values(), key=lambda w: -w[0])[:4]]}


def least_share(k, n): # Wilson, 95%: what the true share is at least
    z, p = 1.96, k / n
    return max(0, (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n))


def noise(problem, plan, pct, chosen=(), target=0.95, seconds=60, tries=400, robust=True, seed=7):
    where = fields(problem.data, problem.kind, chosen)
    if not where: raise ModelError(f"no numbers to shake for {problem.kind}; name some with --fields, such as stops.load")
    now, out = stands(problem.data, plan, where, pct, tries, seed, problem.kind), {"fields": [f"{t}.{k}" if t else k for t, k, _ in where], "pct": pct}
    out["now"] = now
    if not robust: return out
    table, end = [], time.monotonic() + seconds
    for part in (0.25, 0.5, 0.75, 1.0):
        if now["share"] >= target or not any(w for *_, w in where): break
        d = shaken(problem.data, where, pct, margin=pct * part)
        r, new = problem.answer(max(1, (end - time.monotonic()) / 4), data=d)
        if new is None: table.append({"margin": pct * part, "share": None}); continue
        true = check.verify(problem.data, new, kind=problem.kind) # its value on the numbers as given
        s = stands(problem.data, new, where, pct, tries, seed + 1, problem.kind) # other noise than it was chosen with
        table.append({"margin": pct * part, "share": s["share"], "least": least_share(round(s["share"] * tries), tries), "value": true["value"], "plan": new, "proven": r.status == "optimal"})
        if s["share"] >= target: break
    out["margins"], out["target"] = table, target
    out["robust"] = next((t for t in table if t["share"] is not None and t["share"] >= target), None)
    return out


# ---------- trade-offs ----------
def tradeoff(problem, names, points=12, seconds=120, workers=8):
    """The plans of which no goal can get better without another getting worse. Epsilon-constraint, each point solved twice."""
    turned = dict(n.split(":", 1) for n in names if ":" in n); names = [n.split(":", 1)[0] for n in names] # protein:max
    if any(v not in ("min", "max") for v in turned.values()): raise ModelError("write :min or :max behind a goal, such as protein:max")
    model, h = problem.build(goals=names)
    if model.black: raise ModelError("a trade-off needs goals written as sums")
    have = {}
    for n, e, sense, w in model.goals: sense = turned.get(n, sense); have.setdefault(n, (e if sense == "min" else mul(e, -1), sense))
    missing = [n for n in names if n not in have]
    if missing: raise ModelError(f"no goal called {missing[0]!r} here; there are: {', '.join(have)}")
    G, senses, end, proven, solves = [have[n][0] for n in names], [have[n][1] for n in names], time.monotonic() + seconds, [True], [0]
    guess = 2 * (points + 2) if len(names) == 2 else 2 * (points + 3)
    def best(order, caps, hint=None):
        """Lexicographic: the first goal as good as it gets, then the next without losing any of it."""
        rules, x = [Rule("rel", None, core.rel(add(G[i], c, -1), None, 0)) for i, c in caps.items()], hint
        for i in order:
            left = end - time.monotonic()
            if left <= 0: proven[0] = False; return None
            r = core.solve(variant(model, model.rules + rules, [["g", G[i], "min", 1]]), max(0.5, min(left, 3 * seconds / guess)), hint=dict(enumerate(x)) if x else None, workers=workers); solves[0] += 1
            if r.x is None:
                if r.status != "infeasible": proven[0] = False
                return None
            if r.status != "optimal": proven[0] = False
            x = r.x; v = value(G[i], x)
            slack = 0 if isinstance(v, int) or isinstance(v, Fraction) else 1e-7 * max(1, abs(v))
            rules = rules + [Rule("rel", None, core.rel(add(G[i], num(v) + num(slack), -1), None, 0))]
        return x
    vals = lambda x: tuple(value(g, x) for g in G)
    found, complete = {}, False
    k = len(names)
    corners = [best([i] + [j for j in range(k) if j != i], {}) for i in range(k)]
    if any(c is None for c in corners): return {"points": [], "proven": False, "why": "no plan was found for one of the goals alone"}
    for c in corners: found[vals(c)] = c
    if k == 2:
        least, x = vals(corners[1])[1], corners[0]
        step = core._step(model, G[1]); wide = vals(x)[1] - least
        delta = max(step or 0, num(wide) / max(1, points - 1) if wide else 0)
        complete = bool(step) and delta == step
        while wide and vals(x)[1] - delta >= least - (0 if step else 1e-9):
            x = best([0, 1], {1: num(vals(x)[1]) - delta}, x)
            if x is None: complete = False; break
            found[vals(x)] = x
    else:
        lo, hi = [min(vals(c)[i] for c in corners) for i in range(k)], [max(vals(c)[i] for c in corners) for i in range(k)]
        n = max(2, round(math.sqrt(points)))
        for a in range(n):
            for b in range(n):
                caps = {i: num(lo[i]) + (num(hi[i]) - num(lo[i])) * Fraction(s, n - 1) for i, s in ((1, a), (2, b))}
                x = best([0, 1, 2], caps)
                if x is not None: found[vals(x)] = x
    keep = [v for v in found if not any(o != v and all(p <= q for p, q in zip(o, v)) for o in found)]
    keep.sort()
    out = [{"goals": [float(-v if s == "max" else v) for v, s in zip(p, senses)], "plan": problem.plan(h, found[p])} for p in keep]
    knee = None
    if len(keep) > 2: # the bend: where giving up a little of one still buys much of the other
        lo, hi = [min(p[i] for p in keep) for i in range(k)], [max(p[i] for p in keep) for i in range(k)]
        far = [sum(float(p[i] - lo[i]) / float(hi[i] - lo[i]) for i in range(k) if hi[i] > lo[i]) for p in keep]
        knee = far.index(min(far))
    return {"names": names, "senses": senses, "points": out, "proven": proven[0], "complete": complete and proven[0], "knee": knee, "solves": solves[0]}


# ---------- repairing a plan ----------
def repair(problem, old, most=None, seconds=60, workers=8, steps=4):
    """The fewest changes that make an old plan work again, and what every further change would buy."""
    model, h = problem.build(who=True)
    if not model.keys: raise ModelError("this kind has no separate choices to keep; solve it again instead")
    x0 = {i: v for i, v in problem.hints(h, old).items()}
    m, moved, count = variant(model), [], 0
    for v, text in model.keys:
        if v.i not in x0: continue
        was = int(x0[v.i])
        if v.kind == "b":
            if was: moved.append(1 - v); count += 1
        else:
            d = m.bool(f"moved {text}"); count += 1; moved.append(d)
            if v.hi - was > 0: m.rules.append(Rule("rel", None, v - was - (v.hi - was) * d <= 0))
            elif v.hi < was: m.rules.append(Rule("rel", None, d >= 1))
            if was - v.lo > 0: m.rules.append(Rule("rel", None, was - v - (was - v.lo) * d <= 0))
            elif v.lo > was: m.rules.append(Rule("rel", None, d >= 1))
    if not moved: raise ModelError("nothing of the old plan fits this input: are the names the same?")
    changes, end = total(moved), time.monotonic() + seconds
    first = core.solve(variant(m, goals=[["changes", changes, "min", 1]]), seconds * 0.4, hint=x0, workers=workers)
    if first.x is None: return {"status": first.status, "rows": []}
    least, rows = int(value(changes, first.x)), []
    todo = [most] if most is not None else list(dict.fromkeys([least, count, *(least + 2**k for k in range(steps - 2) if least + 2**k < count)]))
    if most is not None and most < least: return {"status": "infeasible", "least": least, "least_proven": first.status == "optimal", "rows": []}
    for n, k in enumerate(todo):
        r = core.solve(variant(m, m.rules + [Rule("rel", None, changes <= k)]), max(0.5, (end - time.monotonic()) / (len(todo) - n)), hint=dict(enumerate(first.x)), workers=workers)
        if r.x is None: continue
        c = int(value(changes, r.x))
        if len(rows) > 1 and r.value == rows[1]["value"] and rows[0]["value"] == rows[1]["value"]: break # more changes buy nothing
        rows.append({"allowed": k, "changes": c, "value": float(r.value), "proven": r.status == "optimal", "bound": None if r.bound is None else float(r.bound), "plan": problem.plan(h, r.x), "x": r.x})
    if not rows: return {"status": "unknown", "least": least, "rows": []}
    pick = rows[0]
    rows = [pick] + sorted((r for r in rows[1:] if r["value"] != pick["value"]), key=lambda r: r["allowed"])
    rows = [r for i, r in enumerate(rows) if all(q["value"] != r["value"] for q in rows[:i])] # the same value with more changes says nothing
    gone = [t for v, t in model.keys if v.kind == "b" and x0.get(v.i) == 1 and pick["x"][v.i] != 1] + [f"{t} (now {pick['x'][v.i]})" for v, t in model.keys if v.kind != "b" and v.i in x0 and pick["x"][v.i] != x0[v.i]]
    new = [t for v, t in model.keys if v.kind == "b" and x0.get(v.i) == 0 and pick["x"][v.i] == 1]
    for r in rows: r.pop("x")
    return {"status": "ok", "least": least, "least_proven": first.status == "optimal", "choices": count, "rows": rows, "gone": gone[:30], "new": new[:30]}


def search(problem, old, seconds=60, workers=8, watch=None, stop=None):
    """Large neighbourhood search from an existing plan, for problems too big to solve in one go."""
    model, h = problem.build()
    x0 = problem.hints(h, old)
    fixed = variant(model); fixed.vars = _hold(model, x0)
    first = core.solve(fixed, min(20, seconds / 3), hint=x0, workers=workers)
    if first.x is None: raise ModelError("the old plan breaks a rule; use `improve` without --search to repair it first")
    x, rounds, better, whole = core.neighbourhoods(model, first.x, seconds - first.seconds, watch=watch, stop=stop, workers=workers)
    s = model.sign
    return {"plan": problem.plan(h, x), "from": float(s * value(model.objective(), first.x)), "value": float(s * value(model.objective(), x)), "rounds": rounds, "better": better, "proven": whole}


def _hold(model, x0):
    keys = {v.i for v, _ in model.keys}
    return [core.Var(v.i, v.name, x0[v.i], x0[v.i], v.kind) if v.i in keys and v.i in x0 and (v.lo is None or v.lo <= x0[v.i]) and (v.hi is None or x0[v.i] <= v.hi) else v for v in model.vars]
