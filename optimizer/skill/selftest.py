"""Known best answers from published problems, planted mistakes the checks must catch, and right ones they must leave alone.

Run it with: optimizer.py selftest [known|models|plans|clash|study]
"""
import json
import random
import re
import tempfile
import time
from pathlib import Path

import check
import core
import study
from core import Model, Rule
from optimizer import Problem, audit, tiny
from templates import KINDS

# ---------- published problems and their proven best ----------
FT06 = "2 1 0 3 1 6 3 7 5 3 4 6 1 8 2 5 4 10 5 10 0 10 3 4 2 5 3 4 5 8 0 9 1 1 4 7 1 5 0 5 2 5 3 3 4 8 5 9 2 9 1 3 4 5 5 4 0 3 3 1 1 3 3 3 5 9 0 10 4 4 2 1"
LA01 = "1 21 0 53 4 95 3 55 2 34 0 21 3 52 4 16 2 26 1 71 3 39 4 98 1 42 2 31 0 12 1 77 0 55 4 79 2 66 3 77 0 83 3 34 2 64 1 19 4 37 1 54 2 43 4 79 0 92 3 62 3 69 4 77 1 87 2 87 0 93 2 38 0 60 1 41 3 24 4 83 3 17 1 49 4 25 0 44 2 98 4 77 3 79 2 43 1 75 0 96"
EIL51 = "37 52,49 49,52 64,20 26,40 30,21 47,17 63,31 62,52 33,51 21,42 41,31 32,5 25,12 42,36 16,52 41,27 23,17 33,13 13,57 58,62 42,42 57,16 57,8 52,7 38,27 68,30 48,43 67,58 48,58 27,37 69,38 46,46 10,61 33,62 63,63 69,32 22,45 35,59 15,5 6,10 17,21 10,5 64,30 15,39 10,32 39,25 32,25 55,48 28,56 37,30 40"
PN16 = ("30 40", "37 52 19,49 49 30,52 64 16,31 62 23,52 33 11,42 41 31,52 41 15,57 58 28,62 42 8,42 57 8,27 68 7,43 67 14,58 48 6,58 27 19,37 69 11")
J301_1 = [[0,[0,0,0,0],[2,3,4]],[8,[4,0,0,0],[6,11,15]],[4,[10,0,0,0],[7,8,13]],[6,[0,0,0,3],[5,9,10]],[3,[3,0,0,0],[20]],[8,[0,0,0,8],[30]],[5,[4,0,0,0],[27]],[9,[0,1,0,0],[12,19,27]],[2,[6,0,0,0],[14]],[7,[0,0,0,1],[16,25]],[9,[0,5,0,0],[20,26]],[2,[0,7,0,0],[14]],[6,[4,0,0,0],[17,18]],[3,[0,8,0,0],[17]],[9,[3,0,0,0],[25]],[10,[0,0,0,5],[21,22]],[6,[0,0,0,8],[22]],[5,[0,0,0,7],[20,22]],[3,[0,1,0,0],[24,29]],[7,[0,10,0,0],[23,25]],[2,[0,0,0,6],[28]],[7,[2,0,0,0],[23]],[2,[3,0,0,0],[24]],[3,[0,9,0,0],[30]],[3,[4,0,0,0],[30]],[7,[0,0,4,0],[31]],[8,[0,0,0,7],[28]],[3,[0,8,0,0],[31]],[7,[0,7,0,0],[32]],[2,[0,7,0,0],[32]],[2,[0,0,2,0],[32]],[0,[0,0,0,0],[]]]


def shop(text, machines):
    n = list(map(int, text.split()))
    return {"kind": "jobshop", "steps": [{"job": f"J{k // machines + 1}", "machine": f"M{n[2 * k]}", "time": n[2 * k + 1]} for k in range(len(n) // 2)]}
def points(text): return [list(map(int, p.split())) for p in text.split(",")]


def known():
    eil, (home, pn) = points(EIL51), PN16
    return [
        ("Job shop ft06 (Fisher and Thompson)", 55, shop(FT06, 6)),
        ("Job shop la01 (Lawrence)", 666, shop(LA01, 5)),
        ("Travelling salesman eil51 (TSPLIB)", 426, {"kind": "routes", "decimals": 0, "depot": {"x": eil[0][0], "y": eil[0][1]}, "vehicles": {"count": 1}, "stops": [{"id": f"s{i}", "x": x, "y": y} for i, (x, y) in enumerate(eil[1:], 2)]}),
        ("Vehicle routes P-n16-k8 (CVRPLIB)", 450, {"kind": "routes", "decimals": 0, "depot": dict(zip("xy", map(int, home.split()))), "vehicles": {"count": 8, "capacity": 35}, "stops": [{"id": f"s{i}", "x": x, "y": y, "load": d} for i, (x, y, d) in enumerate(points(pn), 2)]}),
        ("Project j301_1 (PSPLIB)", 43, {"kind": "project", "resources": [{"id": f"R{k + 1}", "capacity": c} for k, c in enumerate((12, 13, 4, 12))], "tasks": [{"id": str(i), "time": t, "uses": {f"R{k + 1}": u for k, u in enumerate(use) if u}, "after": [str(j) for j, r in enumerate(J301_1, 1) if i in r[2]]} for i, (t, use, _) in enumerate(J301_1, 1)]}),
        ("Knapsack p07 (Burkardt)", 1458, {"kind": "knapsack", "capacity": 750, "items": [{"id": f"i{n}", "weight": w, "value": v} for n, (w, v) in enumerate(zip([70, 73, 77, 80, 82, 87, 90, 94, 98, 106, 110, 113, 115, 118, 120], [135, 139, 149, 150, 156, 163, 173, 184, 192, 201, 210, 214, 221, 229, 240]))]}),
        ("Cutting stock, 5600 mm rolls (Wikipedia)", 73, {"kind": "bins", "bin": {"size": 5600}, "items": [{"id": str(w), "size": w, "count": n} for w, n in ((1380, 22), (1520, 25), (1560, 12), (1710, 14), (1820, 18), (1880, 18), (1930, 20), (2000, 10), (2050, 12), (2100, 14), (2140, 16), (2150, 18), (2200, 20))]}),
        ("Assignment (SciPy's example)", 5, {"kind": "assign", "workers": [{"id": w} for w in "ABC"], "tasks": [{"id": t} for t in "123"], "pairs": [{"worker": w, "task": t, "cost": c} for w, r in zip("ABC", ((4, 1, 3), (2, 0, 5), (3, 2, 2))) for t, c in zip("123", r)]}),
        ("Largest flow (Cormen and others)", 23, {"kind": "flow", "mode": "most", "from": "s", "to": "t", "arcs": [{"from": a, "to": b, "capacity": c} for a, b, c in (("s", "v1", 16), ("s", "v2", 13), ("v1", "v3", 12), ("v2", "v1", 4), ("v2", "v4", 14), ("v3", "v2", 9), ("v3", "t", 20), ("v4", "v3", 7), ("v4", "t", 4))]}),
        ("Strip packing C1P1 (Hopper and Turton)", 20, {"kind": "pack2d", "width": 20, "rotate": False, "items": [{"id": f"p{i}", "w": w, "h": h} for i, (w, h) in enumerate(points("2 12,7 12,8 6,3 6,3 5,5 5,3 12,3 7,5 7,2 6,3 2,4 2,3 4,4 4,9 2,11 2"))]}),
        ("Hock-Schittkowski 43 (convex)", -44, {"vars": {k: "num -10 10" for k in "abcd"}, "rules": {"r1": "a**2+b**2+c**2+d**2+a-b+c-d<=8", "r2": "a**2+2*b**2+c**2+2*d**2-a-d<=10", "r3": "2*a**2+b**2+c**2+2*a-b-d<=5"}, "minimize": "a**2+b**2+2*c**2+d**2-5*a-5*b-21*c+7*d"}),
        ("Haverly's pooling problem (not convex)", 400, {"vars": {"a": "num 0 300", "b": "num 0 300", "cx": "num 0 100", "cy": "num 0 200", "px": "num 0 100", "py": "num 0 200", "p": "num 1 3"}, "rules": {"pool": "px+py-a-b==0", "sulphur in the pool": "p*(px+py)-3*a-b==0", "x": "p*px+2*cx-2.5*(px+cx)<=0", "y": "p*py+2*cy-1.5*(py+cy)<=0", "sales x": "px+cx<=100", "sales y": "py+cy<=200"}, "maximize": "9*(px+cx)+15*(py+cy)-6*a-16*b-10*(cx+cy)"}),
        ("Six-hump camel (not convex)", -1.031628453, {"vars": {"x": "num -3 3", "y": "num -2 2"}, "minimize": "(4-2.1*x**2+x**4/3)*x**2+x*y+(4*y**2-4)*y**2"}),
    ]


# ---------- one rich input for each kind, to plant mistakes in ----------
RICH = {
    "routes": [{"kind": "routes", "depot": {"x": 0, "y": 0, "open": 0, "close": 90}, "vehicles": {"count": 2, "capacity": 10, "cost": 5, "max_time": 60}, "stops": [{"id": f"S{i}", "x": x, "y": y, "load": l, "service": 3, **w} for i, (x, y, l, w) in enumerate([(5, 9, 4, {"close": 20}), (-7, 3, 3, {}), (8, -4, 5, {"open": 30}), (2, 11, 2, {"skip_cost": 9}), (-3, -9, 4, {"close": 35}), (9, 6, 3, {"open": 25, "close": 50}), (-8, -6, 5, {"skip_cost": 20})])]},
               {"kind": "routes", "depot": {"x": 0, "y": 0}, "vehicles": [{"id": "Big", "capacity": 12, "cost": 9, "max_time": 70}, {"id": "Small", "capacity": 6, "cost": 2, "max_time": 40}], "stops": [{"id": f"S{i}", "x": x, "y": y, "load": l, "service": 2} for i, (x, y, l) in enumerate([(5, 9, 4), (-7, 3, 3), (8, -4, 5), (2, 11, 2), (-3, -9, 4)])]}],
    "roster": [{"kind": "roster", "days": 7, "shifts": [{"id": "E", "start": 6, "end": 14, "need": 1, "most": 1}, {"id": "L", "start": 14, "end": 22, "need": 1}, {"id": "N", "start": 22, "end": 6, "need": 1}], "people": [{"id": "Ann", "pay": 20, "max_shifts": 4, "skills": ["k"], "min_shifts": 1}, {"id": "Bo", "pay": 15, "max_hours": 32, "off": ["Tue", "Fri:E"]}, {"id": "Cy", "pay": 18, "max_shifts": 5, "skills": ["k"], "off": ["Mon"]}, {"id": "Di", "pay": 25}], "rules": {"max_in_row": 3, "min_rest": 11}, "skill_needs": [{"skill": "k", "count": 1, "shift": "L"}], "wishes": [{"person": "Bo", "day": "Wed", "weight": 200}, {"person": "Di", "day": "Mon", "want": "work", "weight": 400}, {"person": "Ann", "day": "Thu", "shift": "E", "weight": 150}], "weights": {"unfair": 30}}],
    "jobshop": [{"kind": "jobshop", "steps": [{"job": j, "machine": m, "time": t} for j, m, t in [("A", "x", 3), ("A", "y", 2), ("A", "z", 2.5), ("B", "x", 2), ("B", "z", 1), ("B", "y", 4), ("C", "y", 4), ("C", "z", 3), ("D", "z", 2), ("D", "x", 4), ("D", "y", 1)]], "jobs": [{"id": "A", "due": 12}, {"id": "B", "release": 2, "due": 9, "late_cost": 3}, {"id": "D", "release": 1, "due": 14}]}],
    "project": [{"kind": "project", "resources": [{"id": "crew", "capacity": 3}, {"id": "crane", "capacity": 1}], "tasks": [{"id": i, "time": t, "after": a, "uses": u, **w} for i, t, a, u, w in [("a", 3, [], {"crew": 2}, {}), ("b", 2, ["a"], {"crew": 2, "crane": 1}, {}), ("c", 4, [], {"crew": 1, "crane": 1}, {"release": 2}), ("d", 3, ["b"], {"crew": 2}, {}), ("e", 2, ["c"], {"crew": 2}, {"due": 12}), ("f", 1.5, [], {"crane": 1}, {}), ("g", 3, ["a", "c"], {"crew": 1}, {})]]}],
    "knapsack": [{"kind": "knapsack", "limits": {"weight": 20, "volume": 15}, "items": [{"id": f"i{n}", "value": v, "weight": w, "volume": q, "count": c, **m} for n, (v, w, q, c, m) in enumerate([(10, 5, 4, 1, {}), (6, 3, 2, 2, {}), (7, 4, 5, 1, {}), (3, 1.5, 1, 3, {}), (12, 7, 3, 1, {}), (2, 3, 2, 1, {"must": True}), (9, 4, 6, 2, {})])]}],
    "bins": [{"kind": "bins", "kerf": 2, "bin": {"size": 100}, "items": [{"id": i, "size": s, "count": c} for i, s, c in (("A", 49, 3), ("B", 32, 4), ("C", 24, 4), ("D", 61, 2))]}, {"kind": "bins", "bins": [{"id": "small", "size": 60, "cost": 5, "count": 2}, {"id": "large", "size": 100, "cost": 8}], "items": [{"id": i, "size": s, "count": c} for i, s, c in (("A", 45, 2), ("B", 30, 3), ("C", 20, 3), ("D", 55, 1))]}],
    "assign": [{"kind": "assign", "workers": [{"id": w, "capacity": c} for w, c in (("A", 3), ("B", 2), ("C", 2), ("D", 1))], "tasks": [{"id": t, "need": n} for t, n in (("1", 1), ("2", 2), ("3", 1), ("4", 1))], "pairs": [{"worker": w, "task": t, "cost": (i * 7 + j * 5) % 11 + 1, "load": 1 + (i + j) % 2} for i, w in enumerate("ABCD") for j, t in enumerate("1234")]},
               {"kind": "assign", "optional": True, "workers": [{"id": w} for w in "ABC"], "tasks": [{"id": t} for t in "1234"], "pairs": [{"worker": w, "task": t, "value": (i * 7 + j * 5) % 11 - 2} for i, w in enumerate("ABC") for j, t in enumerate("1234")]}],
    "match": [{"kind": "match", "all": a, "pairs": [{"a": x, "b": y, "value": (i * 7 + j * 3) % 10 + 1} for i, x in enumerate("ABCDEF") for j, y in enumerate("ABCDEF") if i < j]} for a in (False, True)],
    "facility": [{"kind": "facility", "max_sites": 2, "sites": [{"id": s, "fixed": f, "capacity": c} for s, f, c in (("N", 30, 60), ("S", 25, 50), ("E", 40, 90), ("W", 10, 30))], "customers": [{"id": f"c{i}", "demand": d} for i, d in enumerate((20, 25, 15, 30, 10))], "costs": [{"site": s, "customer": f"c{j}", "cost": (i * 13 + j * 7) % 23 + 3} for i, s in enumerate("NSEW") for j in range(5)]}],
    "blend": [{"kind": "blend", "amount": 100, "limits": [{"what": "protein", "min": 0.16}, {"what": "fibre", "max": 0.08}, {"what": "fat", "min": 0.02, "max": 0.06}], "ingredients": [{"id": i, "cost": c, "protein": p, "fibre": f, "fat": t, **m} for i, c, p, f, t, m in (("Maize", .3, .09, .02, .04, {}), ("Soya", .9, .48, .06, .02, {"max": 30}), ("Bran", .2, .15, .11, .04, {}), ("Oil", 1.2, 0, 0, 1, {}), ("Peas", .5, .23, .06, .01, {"min": 5}))]}],
    "budget": [{"kind": "budget", "budget": 100, "weights": {"spend": 0}, "groups": [{"id": "ads", "max_pick": 1, "max_spend": 60}, {"id": "it", "min_spend": 20}], "options": [{"id": i, "cost": c, "value": v, **m} for i, c, v, m in (("a", 40, 90, {"group": "ads"}), ("b", 70, 150, {"group": "ads"}), ("c", 35, 40, {"group": "it"}), ("d", 20, 45, {"needs": ["c"], "group": "it"}), ("e", 15, 20, {"divisible": True}), ("f", 25, 30, {}), ("g", 10, 5, {"must": True}))]}],
    "flow": [{"kind": "flow", "nodes": [{"id": "P", "supply": 9}, {"id": "Q", "supply": 5}, {"id": "H"}, {"id": "X", "supply": -4}, {"id": "Y", "supply": -6}], "arcs": [{"from": a, "to": b, "cost": c, "capacity": k} for a, b, c, k in (("P", "H", 2, 3), ("Q", "H", 1, 2), ("H", "X", 1, 3), ("H", "Y", 3, 3), ("P", "Y", 7, 3), ("P", "X", 6, 2), ("Q", "Y", 5, 3))]}] + [{"kind": "flow", "mode": m, "from": "s", "to": "t", "arcs": [{"from": a, "to": b, "cost": c, "capacity": k} for a, b, c, k in (("s", "a", 3, 3), ("s", "b", 1, 2), ("a", "t", 2, 2), ("b", "a", 1, 1), ("b", "t", 7, 3), ("a", "b", 1, 2))]} for m in ("most", "path")],
    "pack2d": [{"kind": "pack2d", "width": 9, "rotate": True, "items": [{"id": i, "w": w, "h": h} for i, w, h in (("A", 6, 4), ("B", 4, 4), ("C", 5, 3), ("D", 3, 2), ("E", 2, 5))]}, {"kind": "pack2d", "width": 9, "height": 6, "items": [{"id": i, "w": w, "h": h, "value": v} for i, w, h, v in (("A", 6, 4, 9), ("B", 4, 4, 7), ("C", 5, 3, 6), ("D", 3, 2, 3), ("E", 2, 5, 4))]}],
}


def family(rule): return re.sub(r"\d+(\.\d+)?", "#", rule or "")


class Planted(Model):
    """A model with one mistake in it, as somebody would make it when writing it down."""
    kind = target = None

    def add(s, r, rule=None, when=None, soft=None, relax=True):
        if s.kind == "drop" and rule and s.hit(rule): return
        if rule and s.hit(rule) and s.kind in ("looser", "tighter") and isinstance(r, core.Rel):
            d = (1 if s.kind == "looser" else -1) * (1 if all(abs(v) >= 1 or v == 0 for v in (r.lo, r.hi) if v is not None) and s.kind else 1)
            if not (r.lo is not None and r.lo == r.hi): r = core.Rel(r.e, None if r.lo is None else r.lo - d, None if r.hi is None else r.hi + d)
        return super().add(r, rule, when, soft, relax)
    def hit(s, rule): return any(re.search(p, family(rule)) for p in s.target)
    def no_overlap(s, items, rule=None):
        if not (s.kind == "drop" and s.hit(rule)): super().no_overlap(items, rule)
    def no_overlap_2d(s, xs, ys, rule=None):
        if s.kind != "drop overlap": super().no_overlap_2d(xs, ys, rule)
    def cumulative(s, items, uses, most, rule=None):
        if s.kind == "drop" and s.hit(rule): return
        super().cumulative(items, uses, most + (1 if s.kind == "looser" and s.hit(rule) else -1 if s.kind == "tighter" and s.hit(rule) else 0), rule)
    def _goal(s, e, name): # a wrong goal: one price counted double, or a part of the goal forgotten
        e = core.expr(e)
        if s.kind == "forget goal" and name == s.target[0]: return core.E()
        if s.kind == "wrong price" and name == s.target[0] and isinstance(e, core.E) and e.lin:
            k = sorted(e.lin)[0]; return core.E({**e.lin, k: e.lin[k] * 2}, e.quad, e.c)
        return e
    def minimize(s, e, name="cost", weight=1): super().minimize(s._goal(e, name), name, weight)
    def maximize(s, e, name="value", weight=1): super().maximize(s._goal(e, name), name, weight)


def planted(kind, data):
    """Every single mistake to plant: each family of rules forgotten, one unit too loose, one unit too tight; the goal wrong."""
    m = Model(); KINDS[kind].build(data, m)
    out = []
    if kind == "pack2d": out.append(("drop overlap", ("",)))
    words = {"routes": ["holds at most", "vans?$", "not before", "no later", "Back at", "works at most"], "roster": ["needs # with", " (E|L|N) needs #$", "at most # shifts", "at least", "# hours$", "off on", "in a row", "rest", "At most # on"], "jobshop": ["in order", "one thing", "start before", "due at"], "project": ["waits for", "start before", "due at", "only #"],
             "knapsack": ["weight", "volume", "must come"], "bins": ["get a place", "only # of"], "assign": ["takes at most", r"^#? ?needs|needs #$", r"takes #$"], "match": ["one pair", "partner"], "facility": ["serves at most", "sites", "in full"], "blend": ["in all", "protein", "fibre", "fat"], "budget": ["budget", "At most # of", "At most # on", "At least", "must be done", " needs "], "flow": ["carries", "sends", " needs #", "goes out", "leaves", "comes to"], "pack2d": ["wide", "high"]}[kind]
    have = {family(r.rule) for r in m.rules if r.rule}
    for w in words:
        if any(re.search(w, f) for f in have):
            out.append(("drop", (w,)))
            if kind not in ("blend",) and w not in ("rest", "vans?$", "partner", "leaves", "comes to", "one thing", "off on"): out += [("looser", (w,)), ("tighter", (w,))]
    out += [(k, (g[0],)) for g in m.goals if g[3] and isinstance(g[1], core.E) and g[1].lin for k in ("forget goal", "wrong price")]
    return out


def models(report, cases=20):
    """Wrong models: does testing them on tiny cases find it? Right models: are they left alone?"""
    caught, missed, wrong, right, known_, brute = 0, [], [], 0, {}, check.brute
    def once(d, kind=None): # the same tiny cases come back for every mistake
        k = json.dumps(d)
        if k not in known_: known_[k] = brute(d, kind)
        return known_[k]
    check.brute = once
    for kind, inputs in RICH.items():
        for n, data in enumerate(inputs):
            p = _problem(data)
            r = tiny(p, 30, 25); right += r["cases"]
            if r.get("wrong"): wrong.append(f"{kind}: {r['wrong']}"); report(f"False alarm: {kind} {n}: {r['wrong']}\n{json.dumps(r['case'])}")
            for what, target in planted(kind, data):
                def bad(what=what, target=target): m = Planted(); m.kind, m.target = what, target; return m
                if written_as(kind, data, bad()) == written_as(kind, data, Model()): continue # no mistake at all: the rule was an equation, or not in there
                t = tiny(p, cases, 25, model=bad)
                if t.get("wrong"): caught += 1
                else: missed.append(f"{kind} {n}: {what} {target[0]!r}")
    return {"planted": caught + len(missed), "caught": caught, "missed": missed, "right cases": right, "false alarms": wrong}


def written_as(kind, data, m):
    KINDS[kind].build(data, m)
    line = lambda e: str(sorted(e.lin.items())) + str(e.c) if isinstance(e, core.E) else str(e)
    return [(r.kind, r.rule, (line(r.rel.e), r.rel.lo, r.rel.hi) if r.rel is not None else line(r.args[2]) if r.kind == "cumulative" else None) for r in m.rules] + [line(g[1]) for g in m.goals]


def _problem(data):
    p = Problem.__new__(Problem); p.model_file = p.source = p.mod = p.saved = p.checker = None; p.files, p.changed = [], True
    p.data = json.loads(json.dumps(data)); p.kind = p.data.get("kind", "written")
    return p


# ---------- wrong plans ----------
def plans():
    """(kind, plan, claim, what the checker must say; None when the plan is right)."""
    ex = {k: v.example for k, v in KINDS.items()}
    good = {"routes": {"routes": {"Van 1": ["Cy", "Bo"], "Van 2": ["Di", "Ann"]}}, "jobshop": {"starts": [{"job": j, "step": n, "start": s} for j, n, s in (("Table", 1, 0), ("Table", 2, 4), ("Table", 3, 6), ("Chair", 1, 3), ("Chair", 2, 5), ("Chair", 3, 6), ("Shelf", 1, 0), ("Shelf", 2, 8))]},
            "knapsack": {"take": {"Stove": 1, "Rope": 1, "Water": 3}}, "bins": {"bins": [{"bin": "Bin", "items": {"A": 1, "B": 1, "C": 1}}] * 3 + [{"bin": "Bin", "items": {"B": 1, "C": 1}}]}, "assign": {"pairs": [["Ann", "Wire"], ["Bo", "Paint"], ["Cy", "Tile"]]}, "match": {"pairs": [["Ann", "Bo"], ["Cy", "Di"]]},
            "budget": {"fund": {"Search ads": 1, "New site": 1, "Shop on site": 1}}, "facility": {"open": ["South"], "serve": {c: {"South": 1} for c in ("C1", "C2", "C3")}}, "blend": {"amounts": {"Maize": 28.746177370, "Soya": 8.256880734, "Bran": 62.996941896}}, "pack2d": {"places": [{"id": i, "x": x, "y": y, "w": w, "h": h} for i, x, y, w, h in (("A", 0, 0, 6, 4), ("B", 6, 0, 4, 4), ("C", 0, 4, 5, 3), ("C", 5, 4, 5, 3), ("D", 0, 7, 3, 2))]},
            "project": {"starts": [{"task": t, "start": s} for t, s in (("Dig", 0), ("Order windows", 0), ("Pour", 4), ("Walls", 6), ("Garden", 6), ("Windows", 11))]}, "flow": {"flow": [{"from": a, "to": b, "amount": v} for a, b, v in (("Plant", "Hub", 8), ("Hub", "Shop 1", 4), ("Hub", "Shop 2", 4), ("Plant", "Shop 2", 2))]},
            "roster": {"roster": {"Ann": {"Mon": "Early", "Tue": "Early", "Wed": "Early", "Thu": "Early", "Sat": "Late"}, "Bo": {"Mon": "Late", "Tue": "Late", "Thu": "Late", "Fri": "Late", "Sun": "Late"}, "Cy": {"Wed": "Late", "Fri": "Early", "Sat": "Early", "Sun": "Early"}}}}
    worth = {"routes": 105.56, "jobshop": 11, "knapsack": 22, "bins": 4, "assign": 9, "match": 15, "budget": 195, "facility": 197, "blend": 28.654434251, "pack2d": 9, "project": 13, "flow": 44, "roster": 2224}
    def but(k, f): p = json.loads(json.dumps(good[k])); f(p); return p
    def start(who, at): return lambda p: next(r for r in p["starts"] if (r.get("job"), r.get("step")) == who or r.get("task") == who).update(start=at)
    out = [(k, good[k], worth[k], None) for k in good] + [(k, good[k], worth[k] * 0.99, "said to come to") for k in good]
    out += [(k, but(k, f), None, w) for k, f, w in (
        ("routes", lambda p: p["routes"]["Van 1"].append("Ann"), "visited 2 times"), ("routes", lambda p: p["routes"]["Van 1"].pop(), "nobody goes to Bo"), ("routes", lambda p: p["routes"].update({"Van 1": ["Cy", "Bo", "Ann"], "Van 2": ["Di"]}), "carries 12"), ("routes", lambda p: p["routes"].update({"Van 3": ["Cy"], "Van 1": ["Bo"]}), "isn't one of the vehicles"),
        ("jobshop", start(("Chair", 1), 2), "at the same time"), ("jobshop", start(("Table", 2), 2), "could start at 3"), ("jobshop", start(("Table", 3), 11), "is due at 12"), ("jobshop", lambda p: p["starts"].pop(), "is missing"),
        ("project", start("Pour", 3), "of crew in use"), ("project", start("Walls", 5), "before Pour ends"), ("project", lambda p: p["starts"].pop(), "is missing"),
        ("knapsack", lambda p: p["take"].update(Water=4), "there is 3"), ("knapsack", lambda p: p["take"].update(Tent=1), "at most 10"), ("bins", lambda p: p["bins"][0]["items"].update(B=2), "its size is 100"), ("bins", lambda p: p["bins"].pop(), "have a place"),
        ("assign", lambda p: p["pairs"].append(["Ann", "Paint"]), "needs 1"), ("assign", lambda p: p["pairs"].__setitem__(1, ["Ann", "Paint"]), "Ann takes 2"), ("match", lambda p: p["pairs"].append(["Bo", "Cy"]), "in 2 pairs"), ("match", lambda p: p["pairs"].append(["Ann", "Cy"]), "can't be a pair"),
        ("budget", lambda p: p["fund"].pop("New site"), "New site isn't"), ("budget", lambda p: p["fund"].update(TV=1), "the budget is 100"), ("budget", lambda p: p["fund"].update({"New site": 0.5}), "isn't possible"), ("facility", lambda p: p.update(open=["North"]), "isn't open"), ("facility", lambda p: p["serve"].pop("C1"), "served for 0%"),
        ("blend", lambda p: p["amounts"].update(Soya=8.2), "protein"), ("blend", lambda p: p["amounts"].update(Soya=50, Maize=0, Bran=50), "Soya is 50"), ("pack2d", lambda p: p["places"][2].update(y=3), "lies over"), ("pack2d", lambda p: p["places"][1].update(x=7), "sticks out"), ("pack2d", lambda p: p["places"][0].update(w=5), "should be 6 by 4"),
        ("flow", lambda p: p["flow"][0].update(amount=9), "at most 8"), ("flow", lambda p: p["flow"][1].update(amount=3), "gets 3"), ("roster", lambda p: p["roster"]["Bo"].update(Sat="Late"), "off on Sat"), ("roster", lambda p: p["roster"]["Cy"].pop("Sun"), "Sun Early has 0"), ("roster", lambda p: p["roster"]["Cy"].update(Thu="Early"), "hours of rest"))]
    return ex, out


# ---------- clashes whose smallest set is known ----------
def clashes():
    base = KINDS["routes"].example
    return [
        ("one van, too much to carry", {**base, "vehicles": {"count": 1, "capacity": 10}}, {"There is 1 van", "A van holds at most 10"}, [("There is 1 van", 1)]),
        ("two people for three shifts", {"kind": "roster", "days": 1, "shifts": [{"id": "A", "need": 1}, {"id": "B", "need": 1}], "people": [{"id": "Ann", "off": ["Mon"]}, {"id": "Bo"}, {"id": "Cy", "max_shifts": 0}]}, {"Mon A needs 1", "Mon B needs 1", "Ann is off on Mon", "Cy works at most 0 shifts"}, None),
        ("a deadline shorter than the work", {"kind": "project", "tasks": [{"id": "a", "time": 3}, {"id": "b", "time": 4, "after": ["a"], "due": 6}, {"id": "c", "time": 9}]}, {"b waits for a", "b is due at 6"}, [("b is due at 6", 1)]),
        ("a mix that can't be", {"kind": "blend", "amount": 10, "limits": [{"what": "p", "min": 0.5}, {"what": "q", "max": 9}], "ingredients": [{"id": "a", "cost": 1, "p": 0.4, "q": 1}, {"id": "b", "cost": 2, "p": 0.3, "q": 2}]}, {"The mix is 10 in all", "At least 0.5 p"}, None),
        ("three written rules, one innocent", {"vars": {"x": "int 0 10", "y": "int 0 10"}, "rules": {"together": "x+y>=12", "x small": "x<=4", "y small": "y<=5", "innocent": "x-y<=9"}, "minimize": "x"}, {"together", "x small", "y small"}, None),
    ]


def main(only=None, as_json=False):
    out, bad, t0 = {}, [], time.monotonic()
    def report(t):
        if not as_json: print(t, flush=True)
    def test(name, fine, text=""):
        if not fine: bad.append(f"{name} {text}")
        if not as_json and (not fine or text): report(f"{'ok  ' if fine else 'FAIL'} {name} {text}")
    if only in (None, "known"):
        n = 0
        for name, best, data in known():
            t = time.monotonic(); p = _problem(data); start = None
            if p.kind == "routes": start = KINDS["routes"].warm(p.data, 1)
            r, plan = p.answer(20 if p.kind == "written" else 60, hint_plan=start)
            c = check.verify(p.data, plan, r.value) if p.kind in KINDS and plan else None
            fine = r.value is not None and abs(float(r.value) - best) <= 1e-5 * max(1, abs(best)) and (c is None or c["verdict"] == "pass")
            proof = "proven" if r.status == "optimal" else f"proven to within {r.gap_share:.2%}" if r.gap_share is not None else "no proof"
            if r.status != "optimal" and not ("not convex" in name and r.gap_share is not None and r.gap_share < 0.01): fine = False
            n += fine; test(name, fine, f"{float(r.value):.10g}, known {best}, {proof}, {r.solver}, {time.monotonic() - t:.1f} s")
        r = core.solve(_scored(), 20, tries=60); test("Branin by a surrogate", r.x is not None and float(r.value) < 0.45 and r.status == "feasible" and r.bound is None, f"{float(r.value):.4f}, known 0.3979, and it says that it isn't proven")
        out["known"] = [n, len(known())]
    if only in (None, "plans"):
        ex, all_ = plans(); hit = false = 0
        for k, plan, claim, want in all_:
            r = check.verify(ex[k], plan, claim, k)
            if want is None: false += r["verdict"] != "pass"; test(f"right plan for {k}", r["verdict"] == "pass", "" if r["verdict"] == "pass" else str(r["problems"]))
            else: ok = any(want in p for p in r["problems"]); hit += ok; test(f"wrong plan for {k}: {want}", ok, "" if ok else str(r["problems"]))
        n = sum(w is not None for *_, w in all_); out["wrong plans caught"], out["right plans flagged"] = [hit, n], [false, len(all_) - n]
        report(f"ok   Wrong plans caught: {hit} of {n}. Right plans flagged: {false} of {len(all_) - n}")
    if only in (None, "clash"):
        for name, data, want, gives in clashes():
            p = _problem(data); m, _ = p.build(); c = study.conflict(m, 30)
            test(f"Clash: {name}", c["found"] and c["minimal"] and set(c["rules"]) == want, f"{len(c['rules'])} rules, {c['solves']} solves" if set(c["rules"]) == want else str(c["rules"]))
            g = study.relax(m, 20); test(f"  gives way: {name}", g["found"] and g["proven"] and (gives is None or [(r["rule"], r["by"]) for r in g["give"]] == gives), ", ".join(f"{r['rule']} by {r['by']}" for r in g.get("give", [])))
        ok = study.conflict(_problem(KINDS["routes"].example).build()[0], 20); test("No clash where there is a plan", not ok["found"])
    if only in (None, "study"): _study(test)
    if only in (None, "models"):
        r = models(report); out["wrong models caught"], out["right models flagged"], out["missed"] = [r["caught"], r["planted"]], [len(r["false alarms"]), r["right cases"]], r["missed"]
        test("Wrong models", r["caught"] >= 0.8 * r["planted"] and not r["false alarms"], f"caught {r['caught']} of {r['planted']}; right models flagged on {len(r['false alarms'])} of {r['right cases']} tiny cases")
        for x in r["missed"]: report(f"     not caught: {x}")
    out.update(failed=bad, seconds=round(time.monotonic() - t0, 1))
    print(json.dumps(out) if as_json else f"{'All fine' if not bad else f'{len(bad)} FAILED'}, {out['seconds']} s")
    return 1 if bad else 0


def _scored():
    import math
    m = Model(); m.num("a", -5, 10); m.num("b", 0, 15)
    m.score(lambda v: (v["b"] - 5.1 / (4 * math.pi**2) * v["a"] ** 2 + 5 / math.pi * v["a"] - 6) ** 2 + 10 * (1 - 1 / (8 * math.pi)) * math.cos(v["a"]) + 10)
    return m


def _study(test):
    # prices of a linear program, against a textbook answer: Wyndor Glass, 36000 with prices 0, 1.5 and 1
    p = _problem({"vars": {"x": "num 0 inf", "y": "num 0 inf"}, "rules": {"plant 1": "x<=4", "plant 2": "2*y<=12", "plant 3": "3*x+2*y<=18"}, "maximize": "3*x+5*y"})
    m, _ = p.build(); r = core.solve(m, 10); c = {x["rule"]: x["price"] for x in study.costs(m, r, 10)["rules"]}
    test("Shadow prices (Wyndor Glass)", float(r.value) == 36 and abs(c.get("plant 2", 0) - 1.5) < 1e-9 and abs(c.get("plant 3", 0) - 1) < 1e-9 and not c.get("plant 1"), str(c))
    # every point of a trade-off, against trying every choice
    data = {"kind": "knapsack", "capacity": 100, "items": [{"id": f"i{k}", "value": v, "weight": w} for k, (v, w) in enumerate(((10, 5), (6, 3), (7, 4), (3, 1), (9, 6), (4, 3), (8, 7)))]}
    t = study.tradeoff(_problem(data), ["value", "weight"], points=200, seconds=40)
    all_ = {(sum(i["value"] * b for i, b in zip(data["items"], pick)), sum(i["weight"] * b for i, b in zip(data["items"], pick))) for pick in __import__("itertools").product((0, 1), repeat=7)}
    front = {a for a in all_ if not any(b != a and b[0] >= a[0] and b[1] <= a[1] for b in all_)}
    test("Trade-off", t["complete"] and {tuple(q["goals"]) for q in t["points"]} == front, f"all {len(front)} points, the same as trying {len(all_)} outcomes")
    # the fewest changes, against trying every roster
    p = _problem({"kind": "roster", "days": 3, "shifts": [{"id": "A", "need": 1}], "people": [{"id": "Ann", "pay": 0}, {"id": "Bo", "off": ["Tue"]}, {"id": "Cy"}]}); old = {"roster": {"Ann": {"Mon": "A"}, "Bo": {"Tue": "A", "Wed": "A"}, "Cy": {}}}
    r = study.repair(p, old, seconds=15); test("Repair", r["least"] == 1 and r["least_proven"] and r["gone"] == ["Bo Tue A"], f"{r['least']} change")
    # noise: a plan with no room to spare falls, the safe one stands, and the share is right for a case that can be worked out
    p = _problem({"kind": "knapsack", "capacity": 10, "items": [{"id": "a", "value": 5, "weight": 10}]})
    s = study.stands(p.data, {"take": {"a": 1}}, [("items", "weight", 1)], 0.1, 2000, 3, "knapsack"); test("Noise", abs(s["share"] - 0.5) < 0.04, f"holds in {s['share']:.1%}, 50% by hand")
    # a large neighbourhood search gets a bad tour to a much better one
    rng = random.Random(5); d = {"kind": "routes", "decimals": 0, "depot": {"x": 50, "y": 50}, "vehicles": {"count": 1}, "stops": [{"id": f"s{i}", "x": rng.randrange(100), "y": rng.randrange(100)} for i in range(14)]}
    p = _problem(d); best, _ = p.answer(20); s = study.search(p, {"routes": {"Van 1": [r["id"] for r in d["stops"]]}}, 12)
    test("Neighbourhood search", s["value"] <= float(best.value) * 1.05 and s["from"] > s["value"] and (not s["proven"] or s["value"] == best.value), f"from {s['from']:g} to {s['value']:g}, best {float(best.value):g}")
    # both solvers and the race agree
    for k in ("knapsack", "facility", "assign"):
        v = {w: float(_problem(RICH[k][0]).answer(20, want=w)[0].value) for w in ("highs", "cpsat", "race")}; test(f"Solvers agree on {k}", len({round(x, 6) for x in v.values()}) == 1, "" if len(set(v.values())) == 1 else str(v))
    # where highspy is blocked, the HiGHS inside scipy says the same
    import sys
    real = sys.modules.pop("highspy", None); sys.modules["highspy"] = None
    try: got = [(r.status, round(float(r.value), 6)) for r in (_problem(RICH[k][0]).answer(20, want="highs")[0] for k in ("knapsack", "blend"))]
    finally:
        del sys.modules["highspy"]
        if real: sys.modules["highspy"] = real
    want = [(r.status, round(float(r.value), 6)) for r in (_problem(RICH[k][0]).answer(20, want="highs")[0] for k in ("knapsack", "blend"))]
    test("Without highspy", got == want and got[0][0] == "optimal", str(got))
    # a limit from boxes is never above the true best
    m = Model(); x = m.num("x", 0, 10); m.minimize(m.sin(x) + m.sin(3.333333 * x)); r = core.solve(m, 8); true = min(__import__("math").sin(k / 1e4) + __import__("math").sin(3.333333 * k / 1e4) for k in range(100001))
    test("Limit from boxes", float(r.bound) <= true + 1e-7 and abs(float(r.value) - true) < 1e-4, f"{float(r.value):.6f}, limit {float(r.bound):.6f}, tried every step: {true:.6f}")
    # a model written wrong is found by a checker written apart from it
    with tempfile.TemporaryDirectory() as d:
        Path(d, "own_model.py").write_text('def build(m, data):\n    x = [m.bool(f"x{i}") for i in range(4)]\n    m.add(m.sum(w * v for w, v in zip((3, 4, 5, 6), x)) <= 9, "fits")\n    m.maximize(m.sum(w * v for w, v in zip((4, 5, 6, 9), x)))\n', "utf-8")
        text = 'def check(data, plan):\n    x = [plan["values"][f"x{i}"] for i in range(4)]\n    return ([] if sum(a * b for a, b in zip((3, 4, 5, 6), x)) <= %d else ["too heavy"]), sum(a * b for a, b in zip((4, 5, 6, 9), x))\n'
        for most, want in ((9, "pass"), (8, "fail"), (10, "fail")):
            Path(d, "own_check.py").write_text(text % most, "utf-8"); p = Problem(str(Path(d, "own_model.py")), checker=str(Path(d, "own_check.py"))); r, plan = p.answer(10); c = audit(p, plan, r.value)
            test(f"Own checker, limit {most}", c["verdict"] == want and c["independent"], "; ".join(c["problems"]))
        Path(d, "own_check.py").write_text("import own_model\n" + text % 9, "utf-8"); test("A checker that uses the model isn't independent", not audit(Problem(str(Path(d, "own_model.py")), checker=str(Path(d, "own_check.py"))), plan, r.value)["independent"])
