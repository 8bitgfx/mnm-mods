"""Ready models: from plain tables to a model and back to a plan. check.py works everything out again without this file.

Each kind has: build (model), plan (answer -> plan), hints (plan -> answer), levers (what-ifs worth asking), picture.
"""
import copy
import csv
import json
import math
import re
from fractions import Fraction
from pathlib import Path

from core import ModelError, num

KINDS = {}


def kind(cls):
    KINDS[cls.name] = cls()
    return cls


# ---------- reading ----------
def cell(text):
    t = text.strip()
    if t == "": return None
    if t.lower() in ("true", "false"): return t.lower() == "true"
    if re.fullmatch(r"[-+]?\d+", t): return int(t)
    if re.fullmatch(r"[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?", t): return float(t)
    return t


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        text = f.read()
    try: dialect = csv.Sniffer().sniff(text[:4000], ",;\t") if text.strip() else csv.excel
    except csv.Error: dialect = csv.excel
    if "," in text.split("\n")[0]: dialect = csv.excel # a ; inside a cell is a list
    return [{k.strip(): cell(v) for k, v in row.items() if k and v is not None and v.strip() != ""} for row in csv.DictReader(text.splitlines(), dialect=dialect)]


def load(source, tables=(), settings=()):
    """A JSON file, or a folder with a CSV for each table and settings.json or settings.csv (key,value)."""
    data = {}
    if source:
        p = Path(source)
        if p.is_dir():
            for f in sorted(p.glob("*.csv")):
                if f.stem == "settings": data.update({str(r["key"]): r.get("value") for r in read_csv(f)})
                else: data[f.stem] = read_csv(f)
            if (p / "settings.json").exists(): data.update(json.loads((p / "settings.json").read_text("utf-8-sig")))
        elif p.is_file():
            try: data = json.loads(p.read_text("utf-8-sig"))
            except json.JSONDecodeError as e: raise ModelError(f"{p.name} isn't valid JSON: {e}")
        else: raise ModelError(f"{source} isn't there")
    for t in tables:
        name, _, file = t.partition("=")
        if not Path(file).is_file(): raise ModelError(f"--table wants name=file.csv; {file or t} isn't there")
        data[name] = read_csv(file)
    for s in settings: put(data, s)
    if not isinstance(data, dict): raise ModelError("the input must be a JSON object with the tables in it")
    return data


def put(data, text):
    """capacity=50, vehicles.count=4, stops[Ann].load=7, budget+=10%, budget*=1.1"""
    m = re.fullmatch(r"\s*([^=+*-]+?)\s*(\+=|-=|\*=|=)\s*(.*)", text)
    if not m: raise ModelError(f"can't read the change {text!r}; write name=value, such as vehicles.count=4 or stops[Ann].load=7")
    path, op, raw = m.groups()
    parts = [p for p in re.findall(r"[^.\[\]]+|\[[^\]]*\]", path)]
    at = data
    def step(at, p, last=False):
        if p.startswith("["):
            k = p[1:-1]
            if not isinstance(at, list): raise ModelError(f"{path}: {p} needs a table")
            for n, row in enumerate(at):
                if isinstance(row, dict) and str(row.get("id")) == k: return n
            if k.isdigit() and int(k) < len(at): return int(k)
            raise ModelError(f"{path}: nothing with the id {k}")
        return p
    for p in parts[:-1]:
        k = step(at, p)
        if isinstance(at, dict): at = at.setdefault(k, {})
        else: at = at[k]
    k = step(at, parts[-1])
    pct = raw.strip().endswith("%")
    try: new = json.loads(raw) if not pct else float(raw.strip()[:-1]) / 100
    except json.JSONDecodeError: new = raw.strip()
    if op != "=":
        old = at.get(k) if isinstance(at, dict) else at[k]
        if not isinstance(old, (int, float)) or not isinstance(new, (int, float)): raise ModelError(f"{path} isn't a number")
        o, n = num(old), num(new)
        new = o * n if op == "*=" else o + (o * n if pct else n) * (1 if op == "+=" else -1)
        new = int(new) if Fraction(new).denominator == 1 else round(float(new), 9)
    at[k] = new


def rows(data, name, *need, empty=False):
    t = data.get(name)
    if not isinstance(t, list) or (not t and not empty):
        if empty and t in (None, []): return []
        raise ModelError(f"the table {name!r} is missing")
    seen = set()
    for n, r in enumerate(t):
        if not isinstance(r, dict): raise ModelError(f"{name}: row {n + 1} isn't an object")
        for k in need:
            if r.get(k) is None: raise ModelError(f"{name}: row {n + 1} has no {k}")
        if "id" in need:
            if str(r["id"]) in seen: raise ModelError(f"{name}: {r['id']} is there twice")
            seen.add(str(r["id"]))
    return t


def n_(r, k, default=0):
    v = r.get(k)
    if v is None: return default
    if not isinstance(v, (int, float)): raise ModelError(f"{k} of {r.get('id', 'a row')} should be a number, not {str(v)[:30]!r}")
    return num(v)


def many(v):
    """A list, or "a;b" from a CSV."""
    if v is None or v == "": return []
    return [str(x).strip() for x in (v if isinstance(v, list) else re.split(r"[;,|]", str(v))) if str(x).strip()]


def amounts(v):
    """{"crew": 2}, or "crew:2;crane:1" from a CSV."""
    if isinstance(v, dict): return {str(k): num(a) for k, a in v.items()}
    out = {}
    for part in many(v):
        k, _, a = part.partition(":")
        try: out[k.strip()] = num(cell(a) if a else 1)
        except ModelError: raise ModelError(f"can't read {part!r}; write name:amount")
    return out


def unit(values): return math.lcm(1, *(Fraction(v).denominator for v in values))
def clean(v):
    """A number for a file: whole when it is."""
    if isinstance(v, float): v = round(v, 9); return int(v) if v == int(v) else v
    return int(v) if Fraction(v).denominator == 1 else float(v)
def say(v): return f"{float(v):.10g}"
def hour(v):
    if isinstance(v, str) and ":" in v: h, m = v.split(":")[:2]; return num(int(h)) + Fraction(int(m), 60)
    return num(v)


class Kind:
    noise = ()
    def weight(s, data, name, default): return num((data.get("weights") or {}).get(name, default))
    def wants(s, data, name, opt): return s.weight(data, name, 0) != 0 or name in opt.get("goals", ())
    def levers(s, data): return []
    def picture(s, data, plan): return None
    def change(s, data, *puts):
        d = copy.deepcopy(data)
        for p in puts: put(d, p)
        return d
    def warm(s, data, seconds): return None


# ---------- routes ----------
def travel(data):
    """(names, distance, time) between the depot (0) and the stops."""
    stops, depot = rows(data, "stops", "id"), data.get("depot") or {}
    names = [str(depot.get("id", "depot"))] + [str(s["id"]) for s in stops]
    if len(set(names)) < len(names): raise ModelError("a stop has the same id as the depot")
    N, per = len(names), num(data.get("time_per_distance", 1))
    d, t = {}, {}
    if data.get("distances"):
        at = {n: i for i, n in enumerate(names)}
        for r in rows(data, "distances", "from", "to", "distance"):
            i, j = at.get(str(r["from"])), at.get(str(r["to"]))
            if i is None or j is None or i == j: continue
            d[i, j] = n_(r, "distance"); t[i, j] = n_(r, "time", d[i, j] * per)
        for (i, j) in list(d):
            if (j, i) not in d: d[j, i], t[j, i] = d[i, j], t[i, j]
        return names, d, t
    pts = [depot, *stops]
    for p, n in zip(pts, names):
        if p.get("x") is None or p.get("y") is None: raise ModelError(f"{n} needs x and y, or give a table distances with from, to, distance")
    k = 10 ** int(data.get("decimals", 2))
    for i in range(N):
        for j in range(N):
            if i != j:
                d[i, j] = num(Fraction(math.floor(math.hypot(pts[i]["x"] - pts[j]["x"], pts[i]["y"] - pts[j]["y"]) * k + 0.5), k))
                t[i, j] = num(d[i, j] * per)
    return names, d, t


def vans(data):
    v = data.get("vehicles")
    if isinstance(v, dict):
        if not isinstance(v.get("count"), int) or v["count"] < 1: raise ModelError("vehicles.count should be a whole number of 1 or more")
        return [{**v, "id": f"Van {k + 1}"} for k in range(v["count"])]
    return rows(data, "vehicles", "id")


@kind
class Routes(Kind):
    name, about = "routes", "Which van goes where, in which order: capacity, time windows, longest working time, stops that may be skipped at a price"
    noise = ("stops.load", "stops.service", "distances.distance", "distances.time")
    example = {"kind": "routes", "depot": {"x": 0, "y": 0, "open": 0, "close": 480}, "vehicles": {"count": 2, "capacity": 10, "cost": 20},
               "stops": [{"id": "Ann", "x": 10, "y": 5, "load": 4, "open": 0, "close": 120, "service": 10}, {"id": "Bo", "x": -6, "y": 9, "load": 5, "service": 10},
                         {"id": "Cy", "x": 3, "y": -8, "load": 3, "open": 60, "close": 200, "service": 5}, {"id": "Di", "x": 12, "y": 2, "load": 4, "service": 10}]}

    def build(s, data, m, **opt):
        names, d, t = travel(data)
        stops, depot, fleet = data["stops"], data.get("depot") or {}, vans(data)
        n, S = len(stops), range(1, len(stops) + 1)
        load = [0] + [n_(r, "load") for r in stops]
        serve = [0] + [n_(r, "service") for r in stops]
        start, shut = n_(depot, "open"), n_(depot, "close", None)
        timed = shut is not None or any(r.get("open") is not None or r.get("close") is not None for r in stops) or any(v.get("max_time") is not None for v in fleet) or s.wants(data, "longest", opt)
        same = len({(n_(v, "capacity", None), n_(v, "cost"), n_(v, "max_time", None)) for v in fleet}) == 1
        who = opt.get("who") or not same
        a = {(i, j): m.bool(f"{names[i]} > {names[j]}") for i, j in d}
        skip = {i: m.bool(f"skip {names[i]}") for i in S if stops[i - 1].get("skip_cost") is not None}
        m.circuit([(i, j, v) for (i, j), v in a.items()] + [(i, i, v) for i, v in skip.items()], many=True)
        out = m.sum(a[0, j] for j in S if (0, j) in a)
        K = len(fleet)
        m.add(out <= K, f"There {'is 1 van' if K == 1 else f'are {K} vans'}")
        y, f, l = {}, {}, {}
        if who:
            for k, v in enumerate(fleet):
                for i in S: y[i, k] = m.bool(f"{names[i]} with {v['id']}"); f[i, k] = m.bool(f"{v['id']} starts at {names[i]}"); l[i, k] = m.bool(f"{v['id']} ends at {names[i]}"); m.key(y[i, k])
                m.add(m.sum(f[i, k] for i in S) <= 1)
            for i in S:
                m.add(m.sum(y[i, k] for k in range(K)) == 1 - (skip.get(i, 0)))
                m.add(m.sum(f[i, k] for k in range(K)) == a.get((0, i), 0)); m.add(m.sum(l[i, k] for k in range(K)) == a.get((i, 0), 0))
                for k in range(K): m.add(f[i, k] <= y[i, k]); m.add(l[i, k] <= y[i, k])
            for (i, j), v in a.items():
                if i and j:
                    for k in range(K): m.add(y[i, k] - y[j, k] == 0, when=v)
        else:
            for v in a.values(): m.key(v)
        # loads
        for k, v in enumerate(fleet if who else fleet[:1]):
            q = n_(v, "capacity", None)
            if q is None: continue
            rule = f"{v['id'] if who else 'A van'} holds at most {say(q)}"
            if who: m.add(m.sum(load[i] * y[i, k] for i in S) <= q, rule)
            else:
                u = unit(load); most = sum(load) * u
                L = [None] + [m.int(f"load after {names[i]}", load[i] * u, most) for i in S]
                for (i, j), v2 in a.items():
                    if i and j: m.add(L[j] - L[i] >= load[j] * u, when=v2)
                for i in S: m.add(L[i] / u <= q, rule)
                if not skip and q > 0: m.add(out >= math.ceil(Fraction(sum(load)) / q), rule, relax=False)
        T = end = None
        if timed:
            u = unit([start, *([shut] if shut is not None else []), *serve, *t.values(), *(n_(r, k) for r in stops for k in ("open", "close"))])
            far = start + sum(serve) + sum(max((t[i, j] for j in range(n + 1) if (i, j) in t), default=0) for i in range(n + 1)) + max((n_(r, "open") for r in stops), default=0)
            T = [None] + [m.int(f"time at {names[i]}", math.ceil(max(start, 0) * u) if start >= 0 else math.floor(start * u), math.ceil(far * u)) for i in S]
            for (i, j), v in a.items():
                if i == 0: m.add(T[j] / u >= start + t[i, j], when=v)
                elif j: m.add(T[j] / u - T[i] / u >= serve[i] + t[i, j], when=v)
            for i, r in zip(S, stops):
                lo, hi = n_(r, "open", None), n_(r, "close", None)
                if lo is not None: m.add(T[i] / u >= lo, f"{names[i]} not before {say(lo)}")
                if hi is not None: m.add(T[i] / u <= hi + (skip[i] * far if i in skip else 0), f"{names[i]} no later than {say(hi)}")
                if (i, 0) in a:
                    back = T[i] / u + serve[i] + t[i, 0]
                    if shut is not None: m.add(back <= shut, f"Back at the {names[0]} by {say(shut)}", when=a[i, 0])
                    for k, v in enumerate(fleet if who else fleet[:1]):
                        if v.get("max_time") is not None: m.add(back <= start + n_(v, "max_time"), f"{v['id'] if who else 'A van'} works at most {say(n_(v, 'max_time'))}", when=l[i, k] if who else a[i, 0])
            if s.wants(data, "longest", opt):
                end = m.int("longest", 0, math.ceil((far + max(t.values())) * u))
                for i in S:
                    if (i, 0) in a: m.add(end / u >= T[i] / u + serve[i] + t[i, 0] - start, when=a[i, 0])
                m.minimize(end / u, "longest", s.weight(data, "longest", 0))
        m.minimize(m.sum(c * a[k] for k, c in d.items()), "distance", s.weight(data, "distance", 1))
        cost = m.sum(n_(v, "cost") * m.sum(f[i, k] for i in S) for k, v in enumerate(fleet)) if who else n_(fleet[0], "cost") * out
        if any(n_(v, "cost") for v in fleet): m.minimize(cost, "vans' cost", s.weight(data, "vans' cost", 1))
        if s.wants(data, "vans", opt): m.minimize(out, "vans", s.weight(data, "vans", 0))
        if skip: m.minimize(m.sum(n_(stops[i - 1], "skip_cost") * v for i, v in skip.items()), "skipped", s.weight(data, "skipped", 1))
        return dict(a=a, y=y, f=f, l=l, skip=skip, names=names, fleet=fleet, K=K, who=who)

    def plan(s, h, v, data):
        nxt, first, names = {}, [], h["names"]
        for (i, j), var in h["a"].items():
            if v(var) == 1:
                if i == 0: first.append(j)
                else: nxt[i] = j
        rounds = []
        for j in first:
            r = [j]
            while nxt.get(r[-1], 0): r.append(nxt[r[-1]])
            rounds.append(r)
        out = {str(x["id"]): [] for x in h["fleet"]}
        for n, r in enumerate(rounds):
            k = next(k for k in range(h["K"]) if v(h["y"][r[0], k]) == 1) if h["who"] else n
            out[str(h["fleet"][k]["id"])] = [names[i] for i in r]
        return {"routes": out, "skipped": [names[i] for i, x in h["skip"].items() if v(x) == 1]}

    def hints(s, h, plan, data):
        at, on, seen, x = {n: i for i, n in enumerate(h["names"])}, set(), set(), {}
        for k, v in enumerate(h["fleet"]):
            r = [at[str(i)] for i in plan.get("routes", {}).get(str(v["id"]), []) if str(i) in at]
            seen |= set(r)
            for i, j in zip([0, *r], [*r, 0]):
                if r: on.add((i, j))
            if h["who"]:
                for i in range(1, len(at)):
                    x[h["y"][i, k].i] = int(i in r); x[h["f"][i, k].i] = int(bool(r) and r[0] == i); x[h["l"][i, k].i] = int(bool(r) and r[-1] == i)
        x.update({var.i: int(k in on) for k, var in h["a"].items()})
        x.update({var.i: int(i not in seen) for i, var in h["skip"].items()})
        return x

    def warm(s, data, seconds):
        """A good first answer from OR-Tools' routing search, for the solver to start from."""
        from ortools.constraint_solver import pywrapcp, routing_enums_pb2 as enums
        names, d, t = travel(data)
        stops, fleet, depot = data["stops"], vans(data), data.get("depot") or {}
        N = len(names)
        if N < 9 or any((i, j) not in d for i in range(N) for j in range(N) if i != j): return None
        load, serve = [0] + [n_(r, "load") for r in stops], [0] + [n_(r, "service") for r in stops]
        caps, u, q = [n_(v, "capacity", None) for v in fleet], unit([*d.values(), *(n_(v, "cost") for v in fleet)]), unit(load)
        w = unit([*t.values(), *serve, *(n_(r, k) for r in [depot, *stops] for k in ("open", "close"))])
        man = pywrapcp.RoutingIndexManager(N, len(fleet), 0); r = pywrapcp.RoutingModel(man)
        cost = [[0 if i == j else int(d[i, j] * u) for j in range(N)] for i in range(N)]
        r.SetArcCostEvaluatorOfAllVehicles(r.RegisterTransitCallback(lambda a, b: cost[man.IndexToNode(a)][man.IndexToNode(b)]))
        for k, v in enumerate(fleet): r.SetFixedCostOfVehicle(int(n_(v, "cost") * u), k)
        if any(c is not None for c in caps):
            g = r.RegisterUnaryTransitCallback(lambda a: int(load[man.IndexToNode(a)] * q))
            r.AddDimensionWithVehicleCapacity(g, 0, [int((c if c is not None else sum(load)) * q) for c in caps], True, "load")
        if depot.get("close") is not None or any(x.get("close") is not None or x.get("open") is not None for x in stops) or any(v.get("max_time") is not None for v in fleet):
            hours = [[0 if i == j else int((t[i, j] + serve[i]) * w) for j in range(N)] for i in range(N)]
            g = r.RegisterTransitCallback(lambda a, b: hours[man.IndexToNode(a)][man.IndexToNode(b)])
            big, lo0 = 10**12, int(n_(depot, "open") * w)
            r.AddDimension(g, big, big, False, "time"); dim = r.GetDimensionOrDie("time")
            for i, x in enumerate(stops, 1): dim.CumulVar(man.NodeToIndex(i)).SetRange(max(0, int(n_(x, "open") * w)), int(n_(x, "close", Fraction(big, w)) * w))
            for k, v in enumerate(fleet):
                dim.CumulVar(r.Start(k)).SetRange(lo0, lo0)
                dim.CumulVar(r.End(k)).SetRange(0, int(min(n_(depot, "close", Fraction(big, w)), n_(depot, "open") + n_(v, "max_time", Fraction(big, w))) * w))
        for i, x in enumerate(stops, 1):
            if x.get("skip_cost") is not None: r.AddDisjunction([man.NodeToIndex(i)], int(n_(x, "skip_cost") * u))
        p = pywrapcp.DefaultRoutingSearchParameters()
        p.first_solution_strategy = enums.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
        p.local_search_metaheuristic = enums.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
        p.time_limit.FromMilliseconds(int(seconds * 1000))
        got = r.SolveWithParameters(p)
        if not got: return None
        out = {}
        for k, v in enumerate(fleet):
            i, trip = r.Start(k), []
            while not r.IsEnd(i):
                if man.IndexToNode(i): trip.append(names[man.IndexToNode(i)])
                i = got.Value(r.NextVar(i))
            out[str(v["id"])] = trip
        return {"routes": out}

    def levers(s, data):
        v, out = data.get("vehicles"), []
        if isinstance(v, dict):
            out.append(("One more van", s.change(data, "vehicles.count+=1")))
            if v["count"] > 1: out.append(("One van fewer", s.change(data, "vehicles.count-=1")))
            if v.get("capacity"): out.append(("Vans that hold 10% more", s.change(data, "vehicles.capacity+=10%")))
            if v.get("max_time"): out.append(("10% longer working time", s.change(data, "vehicles.max_time+=10%")))
        else:
            d = copy.deepcopy(data); d["vehicles"].append({**v[0], "id": f"{v[0]['id']} (second)"}); out.append((f"One more like {v[0]['id']}", d))
        if any(r.get("close") is not None for r in data["stops"]):
            d = copy.deepcopy(data)
            for r in d["stops"]: r.pop("open", None); r.pop("close", None)
            out.append(("No time windows at the stops", d))
        return out

    def picture(s, data, plan):
        depot, at = data.get("depot") or {}, {str(r["id"]): r for r in data["stops"]}
        if data.get("distances") or depot.get("x") is None: return {"type": "list", "rows": [[k, " > ".join(v) or "stays home"] for k, v in plan["routes"].items()]}
        return {"type": "routes", "depot": [depot["x"], depot["y"]], "routes": [{"name": k, "stops": [[i, at[i]["x"], at[i]["y"]] for i in r]} for k, r in plan["routes"].items() if r], "skipped": [[i, at[i]["x"], at[i]["y"]] for i in plan.get("skipped", [])]}


# ---------- rosters ----------
def day_names(data):
    d = data.get("days", 7)
    if isinstance(d, int): return ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][:d] if d <= 7 else [f"Day {i + 1}" for i in range(d)]
    return many(d)


def shift_times(r):
    a, b = (None if r.get(k) is None else hour(r[k]) for k in ("start", "end"))
    if a is not None and b is not None and b <= a: b += 24
    return a, b, n_(r, "hours", b - a if a is not None and b is not None else 0)


@kind
class Roster(Kind):
    name, about = "roster", "Who works which shift: needs, skills, days off, hours, rest, shifts in a row, wishes, fairness"
    example = {"kind": "roster", "days": 7, "shifts": [{"id": "Early", "start": 7, "end": 15, "need": 1}, {"id": "Late", "start": 15, "end": 23, "need": 1}],
               "people": [{"id": "Ann", "max_shifts": 5, "pay": 20, "skills": ["first aid"]}, {"id": "Bo", "max_shifts": 5, "pay": 18, "off": ["Sat"]}, {"id": "Cy", "max_shifts": 5, "pay": 22, "skills": ["first aid"]}],
               "rules": {"max_in_row": 5, "min_rest": 11}, "skill_needs": [{"skill": "first aid", "count": 1, "shift": "Early"}], "wishes": [{"person": "Ann", "day": "Sun", "weight": 30}]}

    def build(s, data, m, **opt):
        days, shifts, people = day_names(data), rows(data, "shifts", "id"), rows(data, "people", "id")
        P, D, S = range(len(people)), range(len(days)), range(len(shifts))
        x = {(p, d, k): m.bool(f"{people[p]['id']} {days[d]} {shifts[k]['id']}") for p in P for d in D for k in S}
        for v in x.values(): m.key(v)
        times = [shift_times(r) for r in shifts]
        for p in P:
            for d in D: m.add(m.sum(x[p, d, k] for k in S) <= 1)
        special = {(str(r.get("day")), str(r["shift"])): n_(r, "need") for r in rows(data, "needs", "shift", "need", empty=True)}
        for d in D:
            for k in S:
                need = special.get((days[d], str(shifts[k]["id"])), n_(shifts[k], "need"))
                got = m.sum(x[p, d, k] for p in P)
                m.add(got >= need, f"{days[d]} {shifts[k]['id']} needs {say(need)}")
                if shifts[k].get("most") is not None: m.add(got <= n_(shifts[k], "most"), f"At most {say(n_(shifts[k], 'most'))} on {shifts[k]['id']}")
        for r in rows(data, "skill_needs", "skill", "count", empty=True):
            who = [p for p in P if str(r["skill"]) in many(people[p].get("skills"))]
            for d in D:
                for k in S:
                    if r.get("day") not in (None, days[d]) or r.get("shift") not in (None, shifts[k]["id"]): continue
                    m.add(m.sum(x[p, d, k] for p in who) >= n_(r, "count"), f"{days[d]} {shifts[k]['id']} needs {say(n_(r, 'count'))} with {r['skill']}")
        rules = data.get("rules") or {}
        row, rest = rules.get("max_in_row"), rules.get("min_rest")
        for p, r in enumerate(people):
            all_ = m.sum(x[p, d, k] for d in D for k in S)
            if r.get("max_shifts") is not None: m.add(all_ <= n_(r, "max_shifts"), f"{r['id']} works at most {say(n_(r, 'max_shifts'))} shifts")
            if r.get("min_shifts") is not None: m.add(all_ >= n_(r, "min_shifts"), f"{r['id']} works at least {say(n_(r, 'min_shifts'))} shifts")
            if r.get("max_hours") is not None: m.add(m.sum(times[k][2] * x[p, d, k] for d in D for k in S) <= n_(r, "max_hours"), f"{r['id']} works at most {say(n_(r, 'max_hours'))} hours")
            for o in many(r.get("off")):
                day, _, sh = o.partition(":")
                if day not in days: raise ModelError(f"{r['id']} is off on {day!r}, which isn't one of the days")
                m.add(m.sum(x[p, days.index(day), k] for k in S if not sh or str(shifts[k]["id"]) == sh) <= 0, f"{r['id']} is off on {o}")
            if row is not None:
                for d in range(len(days) - int(row)): m.add(m.sum(x[p, e, k] for e in range(d, d + int(row) + 1) for k in S) <= int(row), f"Nobody works more than {row} days in a row")
            if rest is not None:
                for d in D[:-1]:
                    for k in S:
                        for q in S:
                            if times[k][1] is not None and times[q][0] is not None and times[q][0] + 24 - times[k][1] < num(rest): m.add(x[p, d, k] + x[p, d + 1, q] <= 1, f"At least {say(rest)} hours of rest between shifts", relax=False)
        m.minimize(m.sum(n_(people[p], "pay") * times[k][2] * v for (p, d, k), v in x.items()), "pay", s.weight(data, "pay", 1))
        at = {str(r["id"]): p for p, r in enumerate(people)}
        wish = []
        for r in rows(data, "wishes", "person", "day", empty=True):
            if str(r["person"]) not in at or str(r["day"]) not in days: raise ModelError(f"a wish of {r['person']} for {r['day']}: no such person or day")
            got = m.sum(x[at[str(r["person"])], days.index(str(r["day"])), k] for k in S if r.get("shift") in (None, shifts[k]["id"]))
            wish.append(n_(r, "weight", 1) * ((1 - got) if r.get("want") == "work" else got))
        if wish: m.minimize(m.sum(wish), "wishes", s.weight(data, "wishes", 1))
        if s.wants(data, "unfair", opt):
            hi, lo = m.int("most shifts", 0, len(days)), m.int("fewest shifts", 0, len(days))
            for p in P: t = m.sum(x[p, d, k] for d in D for k in S); m.add(hi - t >= 0); m.add(lo - t <= 0)
            m.minimize(hi - lo, "unfair", s.weight(data, "unfair", 0))
        return dict(x=x, days=days, shifts=[str(r["id"]) for r in shifts], people=[str(r["id"]) for r in people])

    def plan(s, h, v, data):
        out = {p: {} for p in h["people"]}
        for (p, d, k), var in h["x"].items():
            if v(var) == 1: out[h["people"][p]][h["days"][d]] = h["shifts"][k]
        return {"roster": out}

    def hints(s, h, plan, data): return {var.i: int(plan["roster"].get(h["people"][p], {}).get(h["days"][d]) == h["shifts"][k]) for (p, d, k), var in h["x"].items()}
    def levers(s, data):
        first = data["people"][0]; d = copy.deepcopy(data); d["people"].append({k: v for k, v in first.items() if k not in ("off", "id")} | {"id": f"Extra like {first['id']}"})
        out = [(f"One more person like {first['id']}", d)]
        if any(r.get("max_shifts") is not None for r in data["people"]):
            d = copy.deepcopy(data)
            for r in d["people"]:
                if r.get("max_shifts") is not None: r["max_shifts"] += 1
            out.append(("Everybody may work one shift more", d))
        if data.get("wishes"): out.append(("Without the wishes", {k: v for k, v in data.items() if k != "wishes"}))
        return out
    def picture(s, data, plan): return {"type": "roster", "days": day_names(data), "shifts": [str(r["id"]) for r in data["shifts"]], "people": [[p, [w.get(d) for d in day_names(data)]] for p, w in plan["roster"].items()]}


# ---------- schedules ----------
class Schedule(Kind):
    def times(s, h, v): return {k: Fraction(v(x)) / h["u"] for k, x in h["at"].items()}
    def hints(s, h, plan, data):
        got = {(r["job"], r["step"]) if "job" in r else r["task"]: num(r["start"]) for r in plan["starts"]}
        return {x.i: int(got[k] * h["u"]) for k, x in h["at"].items() if k in got}


@kind
class JobShop(Schedule):
    name, about = "jobshop", "Jobs whose steps go over machines in a fixed order; a machine does one thing at a time; releases and due times"
    noise = ("steps.time",)
    example = {"kind": "jobshop", "steps": [{"job": "Table", "machine": "Saw", "time": 3}, {"job": "Table", "machine": "Drill", "time": 2}, {"job": "Table", "machine": "Paint", "time": 2}, {"job": "Chair", "machine": "Saw", "time": 2}, {"job": "Chair", "machine": "Paint", "time": 1}, {"job": "Chair", "machine": "Drill", "time": 4}, {"job": "Shelf", "machine": "Drill", "time": 4}, {"job": "Shelf", "machine": "Paint", "time": 3}],
               "jobs": [{"id": "Table", "due": 12}]}

    def steps(s, data):
        out, count = [], {}
        for r in rows(data, "steps", "job", "machine", "time"):
            j = str(r["job"]); count[j] = count.get(j, 0) + 1
            out.append((j, count[j], str(r["machine"]), n_(r, "time")))
        return out

    def build(s, data, m, **opt):
        steps, jobs = s.steps(data), {str(r["id"]): r for r in rows(data, "jobs", "id", empty=True)}
        if any(t < 0 for *_, t in steps): raise ModelError("a step takes less than no time")
        u = unit([t for *_, t in steps] + [n_(r, k) for r in jobs.values() for k in ("release", "due")])
        far = sum(t for *_, t in steps) + max((n_(r, "release") for r in jobs.values()), default=0)
        at = {(j, n): m.int(f"{j} step {n}", 0, far * u) for j, n, _, _ in steps}
        end = m.int("end", 0, far * u); on = {}; last = {}
        for j, n, k, t in steps:
            on.setdefault(k, []).append(m.interval(at[j, n] / u, t))
            if n == 1: 
                if n_(jobs.get(j, {}), "release"): m.add(at[j, n] / u >= n_(jobs[j], "release"), f"{j} can't start before {say(n_(jobs[j], 'release'))}")
            else: m.add(at[j, n] / u - at[j, n - 1] / u >= last[j], f"The steps of {j} go in order", relax=False)
            last[j] = t; m.key(at[j, n]); m.add(end / u >= at[j, n] / u + t)
        for k, items in on.items(): m.no_overlap(items, f"{k} does one thing at a time")
        late = []
        for j, r in jobs.items():
            n = max((b for a, b in at if a == j), default=0)
            if r.get("due") is not None and n:
                if r.get("late_cost") is not None: w = m.int(f"{j} late", 0, far * u); m.add(w / u >= at[j, n] / u + last[j] - n_(r, "due")); late.append(n_(r, "late_cost") * w / u)
                else: m.add(at[j, n] / u + last[j] <= n_(r, "due"), f"{j} is due at {say(n_(r, 'due'))}")
        m.minimize(end / u, "end", s.weight(data, "end", 1))
        if late: m.minimize(m.sum(late), "late", s.weight(data, "late", 1))
        return dict(at=at, u=u, steps=steps)

    def plan(s, h, v, data):
        at = s.times(h, v)
        return {"starts": [{"job": j, "step": n, "machine": k, "start": clean(at[j, n]), "end": clean(at[j, n] + t)} for j, n, k, t in h["steps"]]}

    def levers(s, data):
        busy = {}
        for _, _, k, t in s.steps(data): busy[k] = busy.get(k, 0) + t
        out = []
        for k in sorted(busy, key=lambda k: -busy[k])[:3]:
            d = copy.deepcopy(data); d["steps"] = [{**r, "time": clean(Fraction(math.ceil(num(r["time"]) * 9), 10))} if str(r["machine"]) == k else r for r in d["steps"]]
            out.append((f"{k} 10% faster", d))
        return out
    def picture(s, data, plan): return {"type": "gantt", "rows": list(dict.fromkeys(r["machine"] for r in plan["starts"])), "bars": [[r["machine"], r["start"], r["end"], r["job"]] for r in plan["starts"]]}


@kind
class Project(Schedule):
    name, about = "project", "Tasks that wait for each other and share people or machines; earliest starts and deadlines"
    noise = ("tasks.time",)
    example = {"kind": "project", "resources": [{"id": "crew", "capacity": 3}], "tasks": [{"id": "Dig", "time": 3, "uses": {"crew": 2}}, {"id": "Pour", "time": 2, "after": ["Dig"], "uses": {"crew": 3}}, {"id": "Order windows", "time": 4, "uses": {"crew": 1}}, {"id": "Walls", "time": 5, "after": ["Pour"], "uses": {"crew": 2}}, {"id": "Windows", "time": 2, "after": ["Walls", "Order windows"], "uses": {"crew": 2}}, {"id": "Garden", "time": 4, "after": ["Dig"], "uses": {"crew": 1}}]}

    def build(s, data, m, **opt):
        tasks, res = rows(data, "tasks", "id", "time"), {str(r["id"]): n_(r, "capacity") for r in rows(data, "resources", "id", "capacity", empty=True)}
        T = {str(r["id"]): r for r in tasks}
        u = unit([n_(r, k) for r in tasks for k in ("time", "release", "due", "lag")])
        far = sum(n_(r, "time") for r in tasks) + max(n_(r, "release") for r in tasks)
        at = {i: m.int(f"{i} starts", 0, far * u) for i in T}
        end = m.int("end", 0, far * u); use = {}
        for i, r in T.items():
            t = n_(r, "time"); m.key(at[i]); m.add(end / u >= at[i] / u + t); iv = m.interval(at[i] / u, t)
            for a in many(r.get("after")):
                if a not in T: raise ModelError(f"{i} waits for {a!r}, which isn't one of the tasks")
                m.add(at[i] / u >= at[a] / u + n_(T[a], "time"), f"{i} waits for {a}", relax=False)
            if n_(r, "release"): m.add(at[i] / u >= n_(r, "release"), f"{i} can't start before {say(n_(r, 'release'))}")
            if r.get("due") is not None: m.add(at[i] / u + t <= n_(r, "due"), f"{i} is due at {say(n_(r, 'due'))}")
            for k, q in amounts(r.get("uses")).items():
                if k not in res: raise ModelError(f"{i} uses {k!r}, which isn't one of the resources")
                use.setdefault(k, []).append((iv, q))
        for k, items in use.items(): m.cumulative([i for i, _ in items], [q for _, q in items], res[k], f"There is only {say(res[k])} of {k}")
        m.minimize(end / u, "end", s.weight(data, "end", 1))
        return dict(at=at, u=u, T=T)

    def plan(s, h, v, data):
        at = s.times(h, v)
        return {"starts": [{"task": i, "start": clean(at[i]), "end": clean(at[i] + n_(h["T"][i], "time"))} for i in at]}
    def levers(s, data): return [(f"One more {r['id']}", s.change(data, f"resources[{r['id']}].capacity+=1")) for r in data.get("resources", [])[:4]]
    def picture(s, data, plan): return {"type": "gantt", "rows": [r["task"] for r in sorted(plan["starts"], key=lambda r: r["start"])], "bars": [[r["task"], r["start"], r["end"], r["task"]] for r in plan["starts"]]}


# ---------- choosing ----------
@kind
class Knapsack(Kind):
    name, about = "knapsack", "The most valuable choice that fits: one or more limits, several of an item"
    noise = ("items.weight", "items.value")
    example = {"kind": "knapsack", "limits": {"weight": 10}, "items": [{"id": "Tent", "value": 10, "weight": 5}, {"id": "Stove", "value": 6, "weight": 3}, {"id": "Rope", "value": 7, "weight": 4}, {"id": "Water", "value": 3, "weight": 1, "count": 3}]}

    def limits(s, data): return data.get("limits") or ({"weight": data["capacity"]} if data.get("capacity") is not None else {})
    def build(s, data, m, **opt):
        items, lim = rows(data, "items", "id", "value"), s.limits(data)
        if not lim: raise ModelError('say what fits: "limits": {"weight": 50}, or --set capacity=50')
        x = {str(r["id"]): m.int(str(r["id"]), 0, int(r.get("count", 1))) for r in items}
        for v in x.values(): m.key(v)
        for k, most in lim.items(): m.add(m.sum(n_(r, k) * x[str(r["id"])] for r in items) <= num(most), f"The {k} is at most {say(most)}")
        for r in items:
            if r.get("must"): m.add(x[str(r["id"])] >= 1, f"{r['id']} must come")
        m.maximize(m.sum(n_(r, "value") * x[str(r["id"])] for r in items), "value", s.weight(data, "value", 1))
        if opt.get("goals"):
            for k in lim: m.minimize(m.sum(n_(r, k) * x[str(r["id"])] for r in items), k, 0)
        return dict(x=x)
    def plan(s, h, v, data): return {"take": {i: v(x) for i, x in h["x"].items() if v(x)}}
    def hints(s, h, plan, data): return {x.i: int(plan["take"].get(i, 0)) for i, x in h["x"].items()}
    def levers(s, data): return [(f"10% more {k}", s.change(data, f"limits.{k}+=10%" if data.get("limits") else "capacity+=10%")) for k in list(s.limits(data))[:4]]
    def picture(s, data, plan):
        lim = s.limits(data); k = next(iter(lim)); at = {str(r["id"]): r for r in data["items"]}
        return {"type": "bars", "unit": k, "most": clean(num(lim[k])), "bars": [[f"{i}{f' x{n}' if n > 1 else ''}", clean(n_(at[i], k) * n), clean(n_(at[i], "value") * n)] for i, n in plan["take"].items()]}


@kind
class Bins(Kind):
    name, about = "bins", "Fewest or cheapest boxes for all items; also cutting pieces from bars or rolls, with the width of the saw"
    noise = ("items.size",)
    example = {"kind": "bins", "bin": {"size": 100}, "kerf": 0, "items": [{"id": "A", "size": 45, "count": 3}, {"id": "B", "size": 30, "count": 4}, {"id": "C", "size": 20, "count": 4}]}
    PATTERNS = 20000

    def types(s, data):
        if data.get("bins"): return rows(data, "bins", "id", "size")
        b = data.get("bin")
        if not isinstance(b, dict) or b.get("size") is None: raise ModelError('say how big a bin is: "bin": {"size": 100}, or --set bin.size=100')
        return [{"id": "Bin", **b}]

    def patterns(s, sizes, counts, most):
        """Every way to fill a bin to which nothing can be added. None when there are too many."""
        order, out = sorted(range(len(sizes)), key=lambda i: -sizes[i]), []
        def go(k, left, got):
            if len(out) > s.PATTERNS: return
            if k == len(order):
                if not any(got[i] < counts[i] and sizes[i] <= left for i in order): out.append(tuple(got))
                return
            i = order[k]
            top = counts[i] if sizes[i] == 0 else min(counts[i], int(left / sizes[i]))
            low = top if k == len(order) - 1 else 0
            for q in range(top, low - 1, -1): got[i] = q; go(k + 1, left - q * sizes[i], got)
            got[i] = 0
        go(0, most, [0] * len(sizes))
        return None if len(out) > s.PATTERNS else out

    def build(s, data, m, **opt):
        items, kerf, types = rows(data, "items", "id", "size"), num(data.get("kerf", 0)), s.types(data)
        size, count, ids = [n_(r, "size") + kerf for r in items], [int(r.get("count", 1)) for r in items], [str(r["id"]) for r in items]
        if any(v <= 0 for v in size): raise ModelError("every item needs a size above 0")
        use, cost, sold, short = [], [], {}, None
        for t in types:
            most = n_(t, "size") + kerf
            pats = s.patterns(size, count, most)
            if pats is None: short = True; break
            for p in pats:
                if not any(p): continue
                x = m.int(f"{t['id']} with {', '.join(f'{q} {ids[i]}' for i, q in enumerate(p) if q)}", 0, sum(count)); m.key(x); use.append((str(t["id"]), p, x))
        if short: # too many ways: give each item its place instead
            m.vars.clear(); m.rules.clear(); m.keys.clear(); use = []
            slots = []
            for t in types:
                most, left, n = n_(t, "size") + kerf, None, 0
                room = []
                for v in sorted((v for v, c in zip(size, count) for _ in range(c)), reverse=True): # first fit decreasing says how many are enough
                    if v > most: continue
                    k = next((k for k, r in enumerate(room) if r >= v), None)
                    if k is None: room.append(most - v)
                    else: room[k] -= v
                n = len(room) if len(types) == 1 else sum(count)
                if t.get("count") is not None: n = min(n, int(t["count"]))
                slots += [(t, k) for k in range(n)]
            y = [m.bool(f"{t['id']} {k + 1}") for t, k in slots]
            x = {(i, b): m.int(f"{ids[i]} in {t['id']} {k + 1}", 0, count[i]) for i in range(len(ids)) for b, (t, k) in enumerate(slots) if size[i] <= n_(t, "size") + kerf}
            for v in x.values(): m.key(v)
            for i, c in enumerate(count): m.add(m.sum(x[i, b] for b in range(len(slots)) if (i, b) in x) == c, f"All {c} of {ids[i]} get a place", relax=False)
            for b, (t, k) in enumerate(slots):
                m.add(m.sum(size[i] * x[i, b] for i in range(len(ids)) if (i, b) in x) - (n_(t, "size") + kerf) * y[b] <= 0)
                if k and slots[b - 1][0] is t: m.add(y[b] - y[b - 1] <= 0)
            m.minimize(m.sum(n_(t, "cost", 1) * y[b] for b, (t, k) in enumerate(slots)), "cost", s.weight(data, "cost", 1))
            m.add(m.sum((n_(t, "size") + kerf) * y[b] for b, (t, k) in enumerate(slots)) >= sum(v * c for v, c in zip(size, count))) # helps the limit
            return dict(slots=slots, x=x, y=y, ids=ids)
        for i, c in enumerate(count): m.add(m.sum(p[i] * x for _, p, x in use) >= c, f"All {c} of {ids[i]} get a place", relax=False)
        for t in types:
            if t.get("count") is not None: m.add(m.sum(x for k, _, x in use if k == str(t["id"])) <= int(t["count"]), f"There are only {t['count']} of {t['id']}")
        price = {str(t["id"]): n_(t, "cost", 1) for t in types}
        m.minimize(m.sum(price[k] * x for k, _, x in use), "cost", s.weight(data, "cost", 1))
        return dict(use=use, ids=ids, count=count)

    def plan(s, h, v, data):
        if "slots" in h:
            return {"bins": [{"bin": str(t["id"]), "items": {h["ids"][i]: v(x) for (i, q), x in h["x"].items() if q == b and v(x)}} for b, (t, k) in enumerate(h["slots"]) if v(h["y"][b]) == 1]}
        left, out = list(h["count"]), []
        for t, p, x in h["use"]:
            for _ in range(v(x)):
                got = {}
                for i, q in enumerate(p):
                    q = min(q, left[i]); left[i] -= q
                    if q: got[h["ids"][i]] = q
                if got: out.append({"bin": t, "items": got})
        return {"bins": out}
    def hints(s, h, plan, data):
        if "slots" in h: return {}
        full, x = {}, {v.i: 0 for *_, v in h["use"]}
        for b in plan["bins"]:
            p = [b["items"].get(i, 0) for i in h["ids"]]
            for t, q, v in h["use"]:
                if t == b["bin"] and all(a <= c for a, c in zip(p, q)): x[v.i] += 1; break
        return x
    def levers(s, data): return [("Bins that are 10% bigger", s.change(data, "bin.size+=10%"))] if data.get("bin") else [(f"One more {t['id']}", s.change(data, f"bins[{t['id']}].count+=1")) for t in data["bins"] if t.get("count") is not None][:4]
    def picture(s, data, plan):
        size, types = {str(r["id"]): r["size"] for r in data["items"]}, {str(t["id"]): t["size"] for t in s.types(data)}
        return {"type": "bins", "bins": [[b["bin"], types[b["bin"]], [[i, size[i], n] for i, n in b["items"].items()]] for b in plan["bins"]]}


@kind
class Assign(Kind):
    name, about = "assign", "Who does what: a cost or value for each pair, how much each can take, how many each task needs"
    noise = ("pairs.cost", "pairs.value")
    example = {"kind": "assign", "workers": [{"id": "Ann"}, {"id": "Bo"}, {"id": "Cy"}], "tasks": [{"id": "Paint"}, {"id": "Wire"}, {"id": "Tile"}], "pairs": [{"worker": "Ann", "task": "Paint", "cost": 9}, {"worker": "Ann", "task": "Wire", "cost": 2}, {"worker": "Ann", "task": "Tile", "cost": 7}, {"worker": "Bo", "task": "Paint", "cost": 6}, {"worker": "Bo", "task": "Wire", "cost": 4}, {"worker": "Bo", "task": "Tile", "cost": 3}, {"worker": "Cy", "task": "Paint", "cost": 5}, {"worker": "Cy", "task": "Wire", "cost": 8}, {"worker": "Cy", "task": "Tile", "cost": 1}]}

    def build(s, data, m, **opt):
        W, T, pairs = rows(data, "workers", "id"), rows(data, "tasks", "id"), rows(data, "pairs", "worker", "task")
        most = any(r.get("value") is not None for r in pairs)
        w, t = {str(r["id"]) for r in W}, {str(r["id"]) for r in T}
        x = {}
        for r in pairs:
            k = str(r["worker"]), str(r["task"])
            if k[0] not in w or k[1] not in t: raise ModelError(f"the pair {k[0]} and {k[1]} has a name that isn't in workers or tasks")
            x[k] = m.bool(f"{k[0]} does {k[1]}"); m.key(x[k])
        load = {(str(r["worker"]), str(r["task"])): n_(r, "load", 1) for r in pairs}
        for r in W: i = str(r["id"]); m.add(m.sum(load[k] * v for k, v in x.items() if k[0] == i) <= n_(r, "capacity", 1), f"{i} takes at most {say(n_(r, 'capacity', 1))}")
        for r in T:
            i, need = str(r["id"]), n_(r, "need", 1); got = m.sum(v for k, v in x.items() if k[1] == i)
            m.add(got <= need, f"{i} takes {say(need)}", relax=False)
            if not (most and data.get("optional")): m.add(got >= need, f"{i} needs {say(need)}")
        goal = m.sum(n_(r, "value" if most else "cost") * x[str(r["worker"]), str(r["task"])] for r in pairs)
        (m.maximize if most else m.minimize)(goal, "value" if most else "cost", s.weight(data, "value" if most else "cost", 1))
        return dict(x=x)
    def plan(s, h, v, data): return {"pairs": [list(k) for k, x in h["x"].items() if v(x) == 1]}
    def hints(s, h, plan, data): got = {tuple(map(str, p)) for p in plan["pairs"]}; return {x.i: int(k in got) for k, x in h["x"].items()}
    def levers(s, data): return [("Everybody takes one more", {**data, "workers": [{**r, "capacity": r.get("capacity", 1) + 1} for r in data["workers"]]})]
    def picture(s, data, plan): return {"type": "links", "links": plan["pairs"]}


@kind
class Match(Kind):
    name, about = "match", "The best pairs out of one group: each at most once, or everybody once"
    noise = ("pairs.value",)
    example = {"kind": "match", "all": False, "pairs": [{"a": "Ann", "b": "Bo", "value": 8}, {"a": "Bo", "b": "Cy", "value": 11}, {"a": "Cy", "b": "Di", "value": 7}, {"a": "Ann", "b": "Di", "value": 3}]}
    def build(s, data, m, **opt):
        pairs, x, who = rows(data, "pairs", "a", "b"), {}, {}
        for r in pairs:
            k = str(r["a"]), str(r["b"])
            if k[0] == k[1]: raise ModelError(f"{k[0]} can't be paired with itself")
            if k in x or k[::-1] in x: raise ModelError(f"the pair {k[0]} and {k[1]} is there twice")
            x[k] = m.bool(f"{k[0]} with {k[1]}"); m.key(x[k])
            for i in k: who.setdefault(i, []).append(x[k])
        for i, v in who.items():
            m.add(m.sum(v) <= 1, f"{i} is in one pair at most")
            if data.get("all"): m.add(m.sum(v) >= 1, f"{i} gets a partner", relax=False)
        m.maximize(m.sum(n_(r, "value", 1) * x[str(r["a"]), str(r["b"])] for r in pairs), "value", s.weight(data, "value", 1))
        return dict(x=x)
    def plan(s, h, v, data): return {"pairs": [list(k) for k, x in h["x"].items() if v(x) == 1]}
    def hints(s, h, plan, data): got = {frozenset(map(str, p)) for p in plan["pairs"]}; return {x.i: int(frozenset(k) in got) for k, x in h["x"].items()}
    def picture(s, data, plan): return {"type": "links", "links": plan["pairs"]}


@kind
class Facility(Kind):
    name, about = "facility", "Which sites to open and who is served from where: fixed costs, capacities, a largest number of sites"
    noise = ("customers.demand", "costs.cost")
    example = {"kind": "facility", "sites": [{"id": "North", "fixed": 100, "capacity": 80}, {"id": "South", "fixed": 120, "capacity": 100}, {"id": "East", "fixed": 90, "capacity": 60}], "customers": [{"id": "C1", "demand": 30}, {"id": "C2", "demand": 40}, {"id": "C3", "demand": 25}],
               "costs": [{"site": a, "customer": b, "cost": c} for a, b, c in [("North", "C1", 10), ("North", "C2", 40), ("North", "C3", 35), ("South", "C1", 45), ("South", "C2", 12), ("South", "C3", 20), ("East", "C1", 30), ("East", "C2", 25), ("East", "C3", 9)]]}
    def build(s, data, m, **opt):
        S, C, single = {str(r["id"]): r for r in rows(data, "sites", "id")}, {str(r["id"]): r for r in rows(data, "customers", "id")}, data.get("single", True)
        y = {i: m.bool(f"open {i}") for i in S}; x, price = {}, {}
        for v in y.values(): m.key(v)
        for r in rows(data, "costs", "site", "customer", "cost"):
            k = str(r["site"]), str(r["customer"])
            if k[0] not in S or k[1] not in C: raise ModelError(f"costs: {k[0]} to {k[1]} has a name that isn't in sites or customers")
            x[k] = m.bool(f"{k[0]} serves {k[1]}") if single else m.num(f"{k[0]} serves {k[1]}", 0, 1); price[k] = n_(r, "cost")
            if single: m.key(x[k])
            m.add(x[k] - y[k[0]] <= 0)
        for c in C: m.add(m.sum(v for k, v in x.items() if k[1] == c) == 1, f"{c} is served in full", relax=False)
        for i, r in S.items():
            if r.get("capacity") is not None: m.add(m.sum(n_(C[k[1]], "demand") * v for k, v in x.items() if k[0] == i) <= n_(r, "capacity"), f"{i} serves at most {say(n_(r, 'capacity'))}")
        if data.get("max_sites") is not None: m.add(m.sum(y.values()) <= int(data["max_sites"]), f"At most {data['max_sites']} sites")
        m.minimize(m.sum(n_(r, "fixed") * y[i] for i, r in S.items()) + m.sum(price[k] * v for k, v in x.items()), "cost", s.weight(data, "cost", 1))
        if s.wants(data, "sites", opt): m.minimize(m.sum(y.values()), "sites", s.weight(data, "sites", 0))
        return dict(x=x, y=y)
    def plan(s, h, v, data):
        serve = {}
        for (i, c), x in h["x"].items():
            if v(x) > 1e-9: serve.setdefault(c, {})[i] = clean(v(x))
        return {"open": [i for i, y in h["y"].items() if v(y) == 1], "serve": serve}
    def hints(s, h, plan, data): return {y.i: int(i in plan["open"]) for i, y in h["y"].items()} | {x.i: plan["serve"].get(c, {}).get(i, 0) for (i, c), x in h["x"].items()}
    def levers(s, data): return ([("One more site allowed", s.change(data, "max_sites+=1"))] if data.get("max_sites") is not None else []) + ([("Sites that serve 10% more", {**data, "sites": [{**r, **({"capacity": clean(num(r["capacity"]) * Fraction(11, 10))} if r.get("capacity") is not None else {})} for r in data["sites"]]})] if any(r.get("capacity") is not None for r in data["sites"]) else [])
    def picture(s, data, plan): return {"type": "links", "links": [[i, c, f if f < 1 else None] for c, w in plan["serve"].items() for i, f in w.items()], "off": [str(r["id"]) for r in data["sites"] if str(r["id"]) not in plan["open"]]}


@kind
class Blend(Kind):
    name, about = "blend", "The cheapest mix that keeps every limit: diet, feed, alloys, fuel"
    noise = ("ingredients.*",)
    example = {"kind": "blend", "amount": 100, "limits": [{"what": "protein", "min": 0.16}, {"what": "fibre", "max": 0.08}], "ingredients": [{"id": "Maize", "cost": 0.3, "protein": 0.09, "fibre": 0.02}, {"id": "Soya", "cost": 0.9, "protein": 0.48, "fibre": 0.06, "max": 40}, {"id": "Bran", "cost": 0.2, "protein": 0.15, "fibre": 0.11}]}
    def build(s, data, m, **opt):
        G, amount = rows(data, "ingredients", "id"), None if data.get("amount") is None else num(data["amount"])
        x = {str(r["id"]): m.num(str(r["id"]), n_(r, "min"), n_(r, "max", None)) for r in G}
        per = amount if amount is not None and data.get("per_unit", True) else 1
        if amount is not None: m.add(m.sum(x.values()) == amount, f"The mix is {say(amount)} in all")
        for r in rows(data, "limits", "what", empty=True):
            k = str(r["what"]); got = m.sum(n_(g, k) * x[str(g["id"])] for g in G)
            if r.get("min") is not None: m.add(got >= n_(r, "min") * per, f"At least {say(n_(r, 'min'))} {k}")
            if r.get("max") is not None: m.add(got <= n_(r, "max") * per, f"At most {say(n_(r, 'max'))} {k}")
        m.minimize(m.sum(n_(r, "cost") * x[str(r["id"])] for r in G), "cost", s.weight(data, "cost", 1))
        for w in opt.get("goals", ()):
            if w != "cost": m.minimize(m.sum(n_(g, w) * x[str(g["id"])] for g in G), w, 0)
        return dict(x=x)
    def plan(s, h, v, data): return {"amounts": {i: clean(v(x)) for i, x in h["x"].items() if abs(v(x)) > 1e-9}}
    def hints(s, h, plan, data): return {x.i: plan["amounts"].get(i, 0) for i, x in h["x"].items()}
    def picture(s, data, plan): cost = {str(r["id"]): r.get("cost", 0) for r in data["ingredients"]}; return {"type": "bars", "unit": "in all", "bars": [[i, a, clean(num(a) * num(cost[i]))] for i, a in plan["amounts"].items()]}


@kind
class Budget(Kind):
    name, about = "budget", "Where the money does the most good: options, groups with limits, options that need another"
    noise = ("options.value", "options.cost")
    example = {"kind": "budget", "budget": 100, "groups": [{"id": "ads", "max_pick": 1}], "options": [{"id": "Search ads", "cost": 40, "value": 90, "group": "ads"}, {"id": "TV", "cost": 70, "value": 120, "group": "ads"}, {"id": "New site", "cost": 35, "value": 60}, {"id": "Shop on site", "cost": 20, "value": 45, "needs": ["New site"]}, {"id": "Training", "cost": 15, "value": 20, "divisible": True}]}
    def build(s, data, m, **opt):
        if data.get("budget") is None: raise ModelError("say how much there is: --set budget=100")
        O = {str(r["id"]): r for r in rows(data, "options", "id", "cost", "value")}
        x = {i: m.num(i, 0, 1) if r.get("divisible") else m.bool(i) for i, r in O.items()}
        for i, v in x.items():
            if v.whole: m.key(v)
        spend = m.sum(n_(r, "cost") * x[i] for i, r in O.items())
        m.add(spend <= num(data["budget"]), f"The budget is {say(data['budget'])}")
        for i, r in O.items():
            for n in many(r.get("needs")):
                if n not in O: raise ModelError(f"{i} needs {n!r}, which isn't one of the options")
                m.add(x[i] - x[n] <= 0, f"{i} needs {n}", relax=False)
            if r.get("must"): m.add(x[i] >= 1, f"{i} must be done", relax=False)
        for g in rows(data, "groups", "id", empty=True):
            mine = [i for i, r in O.items() if str(r.get("group")) == str(g["id"])]; cost = m.sum(n_(O[i], "cost") * x[i] for i in mine)
            if g.get("max_pick") is not None: m.add(m.sum(x[i] for i in mine) <= n_(g, "max_pick"), f"At most {g['max_pick']} of {g['id']}")
            if g.get("min_spend") is not None: m.add(cost >= n_(g, "min_spend"), f"At least {say(n_(g, 'min_spend'))} on {g['id']}")
            if g.get("max_spend") is not None: m.add(cost <= n_(g, "max_spend"), f"At most {say(n_(g, 'max_spend'))} on {g['id']}")
        m.maximize(m.sum(n_(r, "value") * x[i] for i, r in O.items()), "value", s.weight(data, "value", 1))
        if s.wants(data, "spend", opt): m.minimize(spend, "spend", s.weight(data, "spend", 0))
        return dict(x=x)
    def plan(s, h, v, data): return {"fund": {i: clean(v(x)) for i, x in h["x"].items() if v(x) > 1e-9}}
    def hints(s, h, plan, data): return {x.i: plan["fund"].get(i, 0) for i, x in h["x"].items()}
    def levers(s, data): return [("10% more budget", s.change(data, "budget+=10%")), ("10% less budget", s.change(data, "budget-=10%"))]
    def picture(s, data, plan): at = {str(r["id"]): r for r in data["options"]}; return {"type": "bars", "unit": "spent", "most": data["budget"], "bars": [[i, clean(num(at[i]["cost"]) * num(f)), clean(num(at[i]["value"]) * num(f))] for i, f in plan["fund"].items()]}


@kind
class Flow(Kind):
    name, about = "flow", "Moving things through a network: cheapest flow, the most that fits through, or the shortest path"
    noise = ("arcs.cost", "arcs.capacity")
    example = {"kind": "flow", "mode": "cheapest", "nodes": [{"id": "Plant", "supply": 10}, {"id": "Hub", "supply": 0}, {"id": "Shop 1", "supply": -4}, {"id": "Shop 2", "supply": -6}], "arcs": [{"from": "Plant", "to": "Hub", "cost": 2, "capacity": 8}, {"from": "Hub", "to": "Shop 1", "cost": 1, "capacity": 5}, {"from": "Hub", "to": "Shop 2", "cost": 3, "capacity": 5}, {"from": "Plant", "to": "Shop 2", "cost": 6, "capacity": 5}]}
    def build(s, data, m, **opt):
        mode, arcs = data.get("mode", "cheapest"), rows(data, "arcs", "from", "to")
        if mode not in ("cheapest", "most", "path"): raise ModelError("mode is cheapest, most or path")
        ends = [(str(r["from"]), str(r["to"])) for r in arcs]
        nodes = list(dict.fromkeys([str(r["id"]) for r in rows(data, "nodes", "id", empty=True)] + [n for e in ends for n in e]))
        if mode == "path" and any(n_(r, "cost") < 0 for r in arcs): raise ModelError("a path can't have arcs with a cost below 0")
        x = [m.bool(f"{a} to {b} ({n})") if mode == "path" else m.num(f"{a} to {b} ({n})", 0) for n, (a, b) in enumerate(ends)]
        def net(i): return m.sum([v for v, e in zip(x, ends) if e[0] == i] + [-v for v, e in zip(x, ends) if e[1] == i])
        if mode != "path":
            for r, v, (a, b) in zip(arcs, x, ends):
                if r.get("capacity") is not None: m.add(v <= n_(r, "capacity"), f"{a} to {b} carries at most {say(n_(r, 'capacity'))}")
        cost = m.sum(n_(r, "cost") * v for r, v in zip(arcs, x))
        if mode == "cheapest":
            sup = {str(r["id"]): n_(r, "supply") for r in rows(data, "nodes", "id")}
            for i in nodes:
                q = sup.get(i, 0)
                if q > 0: m.add(net(i) <= q, f"{i} sends at most {say(q)}")
                elif q < 0: m.add(net(i) <= q, f"{i} needs {say(-q)}")
                else: m.add(net(i) == 0, f"What comes into {i} goes out", relax=False)
            m.minimize(cost, "cost", s.weight(data, "cost", 1))
        else:
            a, b = str(data.get("from")), str(data.get("to"))
            if a not in nodes or b not in nodes or a == b: raise ModelError("say where it starts and ends: from and to, both in the network")
            for i in nodes:
                if i not in (a, b): m.add(net(i) == 0)
            if mode == "path": m.add(net(a) == 1, f"The path leaves {a}", relax=False); m.add(net(b) == -1, f"The path comes to {b}", relax=False); m.minimize(cost, "cost", s.weight(data, "cost", 1))
            else: m.maximize(net(a), "flow", s.weight(data, "flow", 1)); m.minimize(cost, "cost", 0) if opt.get("goals") else None
        return dict(x=x, ends=ends)
    def plan(s, h, v, data):
        out = []
        for x, (a, b) in zip(h["x"], h["ends"]):
            q = v(x); q = round(q) if abs(q - round(q)) < 1e-7 else q
            out.append({"from": a, "to": b, "amount": clean(q)})
        return {"flow": out} # one row for each arc, in the order of the input
    def hints(s, h, plan, data): return {x.i: r["amount"] for x, r in zip(h["x"], plan["flow"])}
    def picture(s, data, plan): return {"type": "links", "links": [[r["from"], r["to"], r["amount"]] for r in plan["flow"] if r["amount"]]}


@kind
class Pack2D(Kind):
    name, about = "pack2d", "Rectangles on a sheet: the shortest strip for all of them, or the most value on a sheet of a given size"
    example = {"kind": "pack2d", "width": 10, "rotate": True, "items": [{"id": "A", "w": 6, "h": 4}, {"id": "B", "w": 4, "h": 4}, {"id": "C", "w": 5, "h": 3, "count": 2}, {"id": "D", "w": 3, "h": 2}]}
    def build(s, data, m, **opt):
        if data.get("width") is None: raise ModelError("say how wide the sheet is: --set width=10")
        items, W, H, turn = rows(data, "items", "id", "w", "h"), num(data["width"]), None if data.get("height") is None else num(data["height"]), bool(data.get("rotate"))
        pieces = [(str(r["id"]), n_(r, "w"), n_(r, "h"), n_(r, "value", 1), k) for r in items for k in range(int(r.get("count", 1)))]
        if any(w <= 0 or h <= 0 for _, w, h, _, _ in pieces): raise ModelError("every rectangle needs a width and a height above 0")
        u = unit([W, *([H] if H is not None else []), *(v for p in pieces for v in p[1:3])])
        choose = H is not None and any(r.get("value") is not None for r in items) and not data.get("all")
        far = H if H is not None else sum(max(w, h) if turn else h for _, w, h, _, _ in pieces)
        top = m.int("height", 0, far * u); xs, ys, h_ = [], [], []
        for i, w, h, val, k in pieces:
            x, y = m.int(f"x of {i} {k + 1}", 0, W * u), m.int(f"y of {i} {k + 1}", 0, far * u); m.key(x); m.key(y)
            r = m.bool(f"{i} {k + 1} turned") if turn and w != h else None
            a, b = (w + (h - w) * r, h + (w - h) * r) if r is not None else (w, h)
            t = m.bool(f"take {i} {k + 1}") if choose else None
            xs.append(m.interval(x / u, a, t)); ys.append(m.interval(y / u, b, t))
            m.add(x / u + a <= W, f"The sheet is {say(W)} wide", when=t); m.add(y / u + b <= top / u, when=t)
            h_.append((i, k, w, h, x, y, r, t, val))
        m.no_overlap_2d(xs, ys)
        if H is not None: m.add(top / u <= H, f"The sheet is {say(H)} high")
        if choose: m.maximize(m.sum(p[8] * p[7] for p in h_), "value", s.weight(data, "value", 1))
        else:
            m.add(top / u * W >= sum(w * h for _, w, h, _, _ in pieces)) # they can't be smaller than their area
            m.minimize(top / u, "height", s.weight(data, "height", 1))
        return dict(p=h_, u=u)
    def plan(s, h, v, data):
        out = []
        for i, k, w, hh, x, y, r, t, _ in h["p"]:
            if t is not None and v(t) != 1: continue
            a, b = (hh, w) if r is not None and v(r) == 1 else (w, hh)
            out.append({"id": i, "x": clean(Fraction(v(x)) / h["u"]), "y": clean(Fraction(v(y)) / h["u"]), "w": clean(a), "h": clean(b)})
        return {"places": out}
    def hints(s, h, plan, data):
        got, x = {}, {}
        for p in plan["places"]: got.setdefault(p["id"], []).append(p)
        for i, k, w, hh, xv, yv, r, t, _ in h["p"]:
            p = got.get(i, []).pop(0) if got.get(i) else None
            if t is not None: x[t.i] = int(p is not None)
            if p is None: continue
            x[xv.i], x[yv.i] = int(num(p["x"]) * h["u"]), int(num(p["y"]) * h["u"])
            if r is not None: x[r.i] = int(num(p["w"]) != w)
        return x
    def levers(s, data): return [("A sheet that is 10% wider", s.change(data, "width+=10%"))] + ([] if data.get("rotate") else [("Pieces may be turned", {**data, "rotate": True})])
    def picture(s, data, plan): return {"type": "boxes", "width": data["width"], "height": data.get("height") or max((p["y"] + p["h"] for p in plan["places"]), default=1), "boxes": [[p["id"], p["x"], p["y"], p["w"], p["h"]] for p in plan["places"]]}
