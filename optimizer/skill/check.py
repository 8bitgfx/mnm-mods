# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""The independent checker. It reads the raw input and a plan, and works out every rule and the goal again.

It shares no code with the models (core.py, templates.py) on purpose: a mistake there can't hide here.
Exact fractions, no solver. `brute` finds the true best of tiny cases by trying everything, which catches
a wrong model and not only a wrong answer.
  check.py verify <input.json|folder> <plan.json> [--claim 123] [--json]
  check.py brute <small input.json>
"""
import argparse
import csv
import hashlib
import itertools
import json
import math
import random
import re
import sys
from collections import defaultdict
from fractions import Fraction as F
from pathlib import Path


class Wrong(Exception):
    """The plan or input can't be read as what it should be."""


def q(v, default=None):
    if v is None:
        if default is None: raise Wrong("a number is missing")
        return F(default)
    if isinstance(v, bool): return F(int(v))
    if isinstance(v, str) and ":" in v:
        h, m = v.split(":")[:2]
        return F(int(h)) + F(int(m), 60)
    try: return F(str(v))
    except (ValueError, ZeroDivisionError): raise Wrong(f"{str(v)[:40]!r} is no number")


def opt(row, key): return None if row.get(key) is None else q(row[key])
def show(v): return f"{float(v):.10g}"
def words(v): return [] if v in (None, "") else [str(x).strip() for x in v] if isinstance(v, list) else [x.strip() for x in re.split("[;,|]", str(v)) if x.strip()]
def by_id(data, table): return {str(r["id"]): r for r in data.get(table) or []}


# ---------- its own reader ----------
def read(path):
    p = Path(path)
    if p.is_file(): return json.loads(p.read_text("utf-8-sig"))
    if not p.is_dir(): raise Wrong(f"{path} isn't there")
    def table(f):
        lines = f.read_text("utf-8-sig").splitlines()
        cut = "," if lines and "," in lines[0] else ";" if lines and ";" in lines[0] else "\t" if lines and "\t" in lines[0] else ","
        out = []
        for row in csv.reader(lines, delimiter=cut):
            out.append(row)
        head = [h.strip() for h in out[0]] if out else []
        return [{h: typed(v) for h, v in zip(head, r) if h and v.strip()} for r in out[1:] if any(v.strip() for v in r)]
    def typed(v):
        v = v.strip()
        if v.lower() in ("true", "false"): return v.lower() == "true"
        try: return int(v)
        except ValueError: pass
        try: x = float(v); return x if math.isfinite(x) else v
        except ValueError: return v
    data = {}
    for f in sorted(p.glob("*.csv")):
        t = table(f)
        if f.stem == "settings": data.update({str(r["key"]): r.get("value") for r in t})
        else: data[f.stem] = t
    s = p / "settings.json"
    if s.exists(): data.update(json.loads(s.read_text("utf-8-sig")))
    return data


def canonical(data): return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


# ---------- each kind: the problems found, and what each goal comes to ----------
def nearest(dx, dy, places):
    """The distance rounded to `places` decimals, halves up, without ever taking a square root in floating point."""
    k = 10**places
    four = 4 * (dx * dx + dy * dy) * k * k
    return F((math.isqrt(four.numerator // four.denominator) + 1) // 2, k)


def routes(data, plan):
    bad, stops, depot = [], by_id(data, "stops"), data.get("depot") or {}
    home, per = str(depot.get("id", "depot")), q(data.get("time_per_distance"), 1)
    table = {}
    for r in data.get("distances") or []: table[str(r["from"]), str(r["to"])] = (q(r["distance"]), opt(r, "time"))
    def leg(a, b):
        if table:
            got = table.get((a, b)) or table.get((b, a))
            if got is None: return None
            return got[0], got[1] if got[1] is not None else got[0] * per
        p, r = (depot if n == home else stops[n] for n in (a, b))
        d = nearest(q(p["x"]) - q(r["x"]), q(p["y"]) - q(r["y"]), int(data.get("decimals", 2)))
        return d, d * per
    v = data["vehicles"]
    fleet = {f"Van {n}": v for n in range(1, v["count"] + 1)} if isinstance(v, dict) else {str(r["id"]): r for r in v}
    begin, seen = q(depot.get("open"), 0), defaultdict(int)
    far = cost = used = F(0); longest = F(0)
    for who, trip in plan["routes"].items():
        if who not in fleet: bad.append(f"{who} isn't one of the vehicles"); continue
        if not trip: continue
        car, load, now, at = fleet[who], F(0), begin, home
        used += 1; cost += q(car.get("cost"), 0)
        for name in [*map(str, trip), home]:
            if name != home and name not in stops: bad.append(f"{who} goes to {name}, which isn't a stop"); break
            go = leg(at, name)
            if go is None: bad.append(f"{who} goes from {at} to {name}, and there is no such way"); break
            far += go[0]; now += go[1]; at = name
            if name == home: break
            s = stops[name]; seen[name] += 1; load += q(s.get("load"), 0)
            now = max(now, q(s.get("open"), now))
            if s.get("close") is not None and now > q(s["close"]): bad.append(f"{who} comes to {name} at {show(now)}, after it closes at {s['close']}")
            now += q(s.get("service"), 0)
        if car.get("capacity") is not None and load > q(car["capacity"]): bad.append(f"{who} carries {show(load)}, and holds {car['capacity']}")
        if depot.get("close") is not None and now > q(depot["close"]): bad.append(f"{who} is back at {show(now)}, after {depot['close']}")
        if car.get("max_time") is not None and now - begin > q(car["max_time"]): bad.append(f"{who} is out for {show(now - begin)}, at most {car['max_time']} allowed")
        longest = max(longest, now - begin)
    skipped = F(0)
    for n, s in stops.items():
        if seen[n] > 1: bad.append(f"{n} is visited {seen[n]} times")
        if not seen[n]:
            if s.get("skip_cost") is None: bad.append(f"nobody goes to {n}")
            else: skipped += q(s["skip_cost"])
    return bad, {"distance": (far, 1), "vans' cost": (cost, 1), "vans": (used, 0), "longest": (longest, 0), "skipped": (skipped, 1)}


def the_days(data):
    d = data.get("days", 7)
    return (["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][:d] if d <= 7 else [f"Day {i}" for i in range(1, d + 1)]) if isinstance(d, int) else words(d)


def roster(data, plan):
    bad, days, shifts, people, got = [], the_days(data), by_id(data, "shifts"), by_id(data, "people"), plan["roster"]
    rules, clock = data.get("rules") or {}, {}
    for n, s in shifts.items():
        a, b = opt(s, "start"), opt(s, "end")
        if a is not None and b is not None and b <= a: b += 24
        clock[n] = a, b, q(s["hours"]) if s.get("hours") is not None else b - a if a is not None and b is not None else F(0)
    for p, w in got.items():
        if p not in people: bad.append(f"{p} isn't one of the people")
        for d, s in w.items():
            if d not in days or s not in shifts: bad.append(f"{p} has {s} on {d}, and there is no such shift or day")
    if bad: return bad, {}
    works = lambda p, d: got.get(p, {}).get(d)
    special = {(str(r.get("day")), str(r["shift"])): r["need"] for r in data.get("needs") or []}
    for d in days:
        for n, s in shifts.items():
            here = [p for p in people if works(p, d) == n]; need = q(special.get((d, n), s.get("need")), 0)
            if len(here) < need: bad.append(f"{d} {n} has {len(here)}, and needs {show(need)}")
            if s.get("most") is not None and len(here) > q(s["most"]): bad.append(f"{d} {n} has {len(here)}, at most {s['most']} allowed")
            for r in data.get("skill_needs") or []:
                if r.get("day") in (None, d) and r.get("shift") in (None, s["id"]):
                    k = sum(str(r["skill"]) in words(people[p].get("skills")) for p in here)
                    if k < q(r["count"]): bad.append(f"{d} {n} has {k} with {r['skill']}, and needs {r['count']}")
    pay, tally = F(0), []
    for p, r in people.items():
        mine = [works(p, d) for d in days]; n = sum(x is not None for x in mine); hours = sum((clock[x][2] for x in mine if x), F(0)); tally.append(n)
        pay += hours * q(r.get("pay"), 0)
        if r.get("max_shifts") is not None and n > q(r["max_shifts"]): bad.append(f"{p} works {n} shifts, at most {r['max_shifts']}")
        if r.get("min_shifts") is not None and n < q(r["min_shifts"]): bad.append(f"{p} works {n} shifts, at least {r['min_shifts']}")
        if r.get("max_hours") is not None and hours > q(r["max_hours"]): bad.append(f"{p} works {show(hours)} hours, at most {r['max_hours']}")
        for o in words(r.get("off")):
            d, _, s = o.partition(":")
            if works(p, d) and s in ("", works(p, d)): bad.append(f"{p} works on {d}, and is off on {o}")
        run = 0
        for d, x in zip(days, mine):
            run = run + 1 if x else 0
            if rules.get("max_in_row") is not None and run > rules["max_in_row"]: bad.append(f"{p} works {run} days in a row up to {d}, at most {rules['max_in_row']}")
        if rules.get("min_rest") is not None:
            for i, (x, y) in enumerate(zip(mine, mine[1:])):
                if x and y and clock[x][1] is not None and clock[y][0] is not None and clock[y][0] + 24 - clock[x][1] < q(rules["min_rest"]): bad.append(f"{p} has {show(clock[y][0] + 24 - clock[x][1])} hours of rest after {days[i]}, at least {rules['min_rest']}")
    wish = F(0)
    for r in data.get("wishes") or []:
        w = works(str(r["person"]), str(r["day"])); on = w is not None and (r.get("shift") is None or w == str(r["shift"]))
        if on != (r.get("want") == "work"): wish += q(r.get("weight"), 1)
    return bad, {"pay": (pay, 1), "wishes": (wish, 1), "unfair": (F(max(tally) - min(tally)), 0)}


def jobshop(data, plan):
    bad, want, jobs, got = [], defaultdict(list), by_id(data, "jobs"), {}
    for r in data["steps"]: want[str(r["job"])].append((str(r["machine"]), q(r["time"])))
    for r in plan["starts"]:
        k = str(r["job"]), int(r["step"])
        if k in got: bad.append(f"{k[0]} step {k[1]} is there twice")
        got[k] = q(r["start"])
    busy, last, late = defaultdict(list), F(0), F(0)
    for j, steps in want.items():
        free = q(jobs.get(j, {}).get("release"), 0)
        for n, (k, t) in enumerate(steps, 1):
            if (j, n) not in got: bad.append(f"{j} step {n} is missing"); break
            s = got.pop((j, n))
            if s < free: bad.append(f"{j} step {n} starts at {show(s)}, and could start at {show(free)}")
            free = s + t; last = max(last, free)
            if t: busy[k].append((s, free, f"{j} step {n}"))
        else:
            due = opt(jobs.get(j, {}), "due")
            if due is not None and free > due:
                if jobs[j].get("late_cost") is None: bad.append(f"{j} ends at {show(free)}, and is due at {show(due)}")
                else: late += (free - due) * q(jobs[j]["late_cost"])
    bad += [f"{j} has no step {n}" for j, n in got]
    for k, spans in busy.items():
        spans.sort()
        bad += [f"{k} does {a[2]} and {b[2]} at the same time" for a, b in zip(spans, spans[1:]) if b[0] < a[1]]
    return bad, {"end": (last, 1), "late": (late, 1)}


def named_amounts(v): return {str(k): q(a) for k, a in v.items()} if isinstance(v, dict) else {p.partition(":")[0].strip(): q(p.partition(":")[2].strip() or 1) for p in words(v)}


def project(data, plan):
    bad, tasks, at = [], by_id(data, "tasks"), {str(r["task"]): q(r["start"]) for r in plan["starts"]}
    for t in tasks:
        if t not in at: bad.append(f"{t} is missing")
    bad += [f"{t} isn't one of the tasks" for t in at if t not in tasks]
    if bad: return bad, {}
    end = {t: at[t] + q(r["time"]) for t, r in tasks.items()}
    for t, r in tasks.items():
        for a in words(r.get("after")):
            if at[t] < end[a]: bad.append(f"{t} starts at {show(at[t])}, before {a} ends at {show(end[a])}")
        if at[t] < q(r.get("release"), 0): bad.append(f"{t} starts at {show(at[t])}, before {r.get('release', 0)}")
        if r.get("due") is not None and end[t] > q(r["due"]): bad.append(f"{t} ends at {show(end[t])}, and is due at {r['due']}")
    for k, r in by_id(data, "resources").items():
        for now in sorted(set(at.values())):
            use = sum((named_amounts(x.get("uses")).get(k, F(0)) for t, x in tasks.items() if at[t] <= now < end[t]), F(0))
            if use > q(r["capacity"]): bad.append(f"{show(use)} of {k} in use at {show(now)}, there is {r['capacity']}"); break
    return bad, {"end": (max(end.values()), 1)}


def knapsack(data, plan):
    bad, items, take = [], by_id(data, "items"), {str(k): q(n) for k, n in plan["take"].items()}
    for i, n in take.items():
        if i not in items: return [f"{i} isn't one of the items"], {}
        if n < 0 or n.denominator != 1 or n > q(items[i].get("count"), 1): bad.append(f"{show(n)} of {i}, there is {items[i].get('count', 1)}")
    for k, most in (data.get("limits") or {"weight": data.get("capacity")}).items():
        w = sum((q(items[i].get(k), 0) * n for i, n in take.items()), F(0))
        if w > q(most): bad.append(f"the {k} is {show(w)}, at most {most}")
    bad += [f"{i} must come" for i, r in items.items() if r.get("must") and take.get(i, 0) < 1]
    return bad, {"value": (sum((q(items[i]["value"]) * n for i, n in take.items()), F(0)), 1, "max")}


def bins(data, plan):
    bad, items, kerf, count, cost = [], by_id(data, "items"), q(data.get("kerf"), 0), defaultdict(int), F(0)
    types = by_id(data, "bins") if data.get("bins") else {"Bin": data["bin"]}
    used = defaultdict(int)
    for n, b in enumerate(plan["bins"], 1):
        if b["bin"] not in types: return [f"there is no bin {b['bin']}"], {}
        t = types[b["bin"]]; used[b["bin"]] += 1; cost += q(t.get("cost"), 1); full, pieces = F(0), 0
        for i, k in b["items"].items():
            if i not in items or int(k) != k or k < 0: return [f"bin {n}: {k} of {i} isn't possible"], {}
            count[i] += k; full += q(items[i]["size"]) * k; pieces += k
        full += kerf * max(0, pieces - 1) # one cut less than pieces, when they fill the bar to the end
        if full > q(t["size"]): bad.append(f"bin {n} holds {show(full)}, and its size is {t['size']}")
    for i, r in items.items():
        if count[i] != int(r.get("count", 1)): bad.append(f"{count[i]} of {i} have a place, there are {r.get('count', 1)}")
    bad += [f"{k} of {t} are used, there are {types[t]['count']}" for t, k in used.items() if types[t].get("count") is not None and k > types[t]["count"]]
    return bad, {"cost": (cost, 1)}


def assign(data, plan):
    pairs, bad, done, busy, gain = {(str(r["worker"]), str(r["task"])): r for r in data["pairs"]}, [], defaultdict(int), defaultdict(F), F(0)
    most = any(r.get("value") is not None for r in data["pairs"]); seen = set()
    for w, t in (map(str, p) for p in plan["pairs"]):
        if (w, t) not in pairs: bad.append(f"{w} can't do {t}"); continue
        if (w, t) in seen: bad.append(f"{w} does {t} twice")
        seen.add((w, t)); r = pairs[w, t]; done[t] += 1; busy[w] += q(r.get("load"), 1); gain += q(r.get("value" if most else "cost"), 0)
    for t, r in by_id(data, "tasks").items():
        need = q(r.get("need"), 1)
        if done[t] > need or (done[t] < need and not (most and data.get("optional"))): bad.append(f"{t} has {done[t]}, and needs {show(need)}")
    for w, r in by_id(data, "workers").items():
        if busy[w] > q(r.get("capacity"), 1): bad.append(f"{w} takes {show(busy[w])}, at most {r.get('capacity', 1)}")
    return bad, {"value": (gain, 1, "max")} if most else {"cost": (gain, 1)}


def match(data, plan):
    worth, bad, seen, gain = {frozenset((str(r["a"]), str(r["b"]))): q(r.get("value"), 1) for r in data["pairs"]}, [], defaultdict(int), F(0)
    for p in plan["pairs"]:
        k = frozenset(map(str, p))
        if k not in worth: bad.append(f"{' and '.join(map(str, p))} can't be a pair"); continue
        gain += worth[k]
        for i in k: seen[i] += 1
    bad += [f"{i} is in {n} pairs" for i, n in seen.items() if n > 1]
    if data.get("all"): bad += [f"{i} has no partner" for i in {i for k in worth for i in k} if not seen[i]]
    return bad, {"value": (gain, 1, "max")}


SMALL = F(1, 10**6) # for answers that aren't whole numbers


def facility(data, plan):
    bad, S, C = [], by_id(data, "sites"), by_id(data, "customers")
    price = {(str(r["site"]), str(r["customer"])): q(r["cost"]) for r in data["costs"]}
    open_, load = set(map(str, plan["open"])), defaultdict(F)
    cost = sum((q(S[i].get("fixed"), 0) for i in open_ if i in S), F(0))
    bad += [f"{i} isn't one of the sites" for i in open_ if i not in S]
    for c, r in C.items():
        w = {i: q(f) for i, f in plan["serve"].get(c, {}).items()}
        if abs(sum(w.values()) - 1) > SMALL: bad.append(f"{c} is served for {show(100 * sum(w.values()))}%")
        if data.get("single", True) and len(w) > 1: bad.append(f"{c} is served from {len(w)} sites")
        for i, f in w.items():
            if (i, c) not in price: bad.append(f"{i} can't serve {c}"); continue
            if i not in open_: bad.append(f"{i} serves {c}, and isn't open")
            cost += price[i, c] * f; load[i] += q(r.get("demand"), 0) * f
    for i, r in S.items():
        if r.get("capacity") is not None and load[i] > q(r["capacity"]) + SMALL * max(1, q(r["capacity"])): bad.append(f"{i} serves {show(load[i])}, at most {r['capacity']}")
    if data.get("max_sites") is not None and len(open_) > data["max_sites"]: bad.append(f"{len(open_)} sites are open, at most {data['max_sites']}")
    return bad, {"cost": (cost, 1), "sites": (F(len(open_)), 0)}


def blend(data, plan):
    bad, G, a = [], by_id(data, "ingredients"), {str(i): q(v) for i, v in plan["amounts"].items()}
    if any(i not in G for i in a): return [f"{i} isn't one of the ingredients" for i in a if i not in G], {}
    every = sum(a.values(), F(0)); whole = opt(data, "amount")
    def far(got, lo, hi, what):
        for end, over in ((lo, False), (hi, True)):
            if end is not None and (got - end if over else end - got) > SMALL * max(1, abs(end)): bad.append(f"{what} is {show(got)}, at {'most' if over else 'least'} {show(end)}")
    far(every, whole, whole, "the mix")
    for i, r in G.items(): far(a.get(i, F(0)), q(r.get("min"), 0), opt(r, "max"), i)
    for r in data.get("limits") or []:
        per = whole if whole is not None and data.get("per_unit", True) else F(1)
        far(sum((q(G[i].get(r["what"]), 0) * v for i, v in a.items()), F(0)), *(None if r.get(k) is None else q(r[k]) * per for k in ("min", "max")), r["what"])
    return bad, {"cost": (sum((q(G[i].get("cost"), 0) * v for i, v in a.items()), F(0)), 1)}


def budget(data, plan):
    bad, O, f = [], by_id(data, "options"), {str(i): q(v) for i, v in plan["fund"].items()}
    if any(i not in O for i in f): return [f"{i} isn't one of the options" for i in f if i not in O], {}
    spend = lambda who: sum((q(O[i]["cost"]) * v for i, v in f.items() if i in who), F(0))
    for i, v in f.items():
        if v < 0 or v > 1 + SMALL or (v.denominator != 1 and not O[i].get("divisible")): bad.append(f"{show(v)} of {i} isn't possible")
        bad += [f"{i} is chosen, and {n} isn't" for n in words(O[i].get("needs")) if f.get(n, 0) < v - SMALL]
    bad += [f"{i} must be done" for i, r in O.items() if r.get("must") and f.get(i, 0) < 1 - SMALL]
    if spend(O) > q(data["budget"]) * (1 + SMALL): bad.append(f"it costs {show(spend(O))}, the budget is {data['budget']}")
    for g in data.get("groups") or []:
        mine = {i for i, r in O.items() if str(r.get("group")) == str(g["id"])}
        if g.get("max_pick") is not None and sum((f.get(i, F(0)) for i in mine), F(0)) > q(g["max_pick"]) + SMALL: bad.append(f"more than {g['max_pick']} of {g['id']}")
        if g.get("min_spend") is not None and spend(mine) < q(g["min_spend"]) * (1 - SMALL): bad.append(f"{show(spend(mine))} on {g['id']}, at least {g['min_spend']}")
        if g.get("max_spend") is not None and spend(mine) > q(g["max_spend"]) * (1 + SMALL): bad.append(f"{show(spend(mine))} on {g['id']}, at most {g['max_spend']}")
    return bad, {"value": (sum((q(O[i]["value"]) * v for i, v in f.items()), F(0)), 1, "max"), "spend": (spend(O), 0)}


def flow(data, plan):
    bad, net, cost, mode, got = [], defaultdict(F), F(0), data.get("mode", "cheapest"), plan["flow"]
    if len(got) != len(data["arcs"]): return ["the flow has another number of arcs than the network"], {}
    for r, g in zip(data["arcs"], got):
        a, b, v = str(r["from"]), str(r["to"]), q(g["amount"])
        if (str(g["from"]), str(g["to"])) != (a, b): return [f"the arc {g['from']} to {g['to']} isn't in its place"], {}
        if v < 0 or (mode != "path" and r.get("capacity") is not None and v > q(r["capacity"]) + SMALL): bad.append(f"{a} to {b} carries {show(v)}, at most {r.get('capacity')}")
        if mode == "path" and v not in (0, 1): bad.append(f"{a} to {b} is used {show(v)} times")
        net[a] += v; net[b] -= v; cost += q(r.get("cost"), 0) * v
    if mode == "cheapest":
        sup = {n: q(r.get("supply"), 0) for n, r in by_id(data, "nodes").items()}
        for n in {*sup, *net}:
            s = sup.get(n, F(0))
            if s > 0 and net[n] > s + SMALL: bad.append(f"{n} sends {show(net[n])}, at most {show(s)}")
            if s < 0 and net[n] > s + SMALL: bad.append(f"{n} gets {show(-net[n])}, and needs {show(-s)}")
            if s == 0 and abs(net[n]) > SMALL: bad.append(f"{show(abs(net[n]))} gets lost or appears in {n}")
        return bad, {"cost": (cost, 1)}
    a, b = str(data["from"]), str(data["to"])
    bad += [f"{show(abs(v))} gets lost or appears in {n}" for n, v in net.items() if n not in (a, b) and abs(v) > SMALL]
    if mode == "path":
        at, legs, seen = a, [(str(g["from"]), str(g["to"])) for g in got if q(g["amount"]) == 1], 0
        while at != b and seen <= len(legs):
            step = next((e for e in legs if e[0] == at), None)
            if step is None: bad.append(f"the path stops in {at}"); break
            legs.remove(step); at = step[1]; seen += 1
        return bad, {"cost": (cost, 1)}
    return bad, {"flow": (net[a], 1, "max")}


def pack2d(data, plan):
    bad, items, W, H, count, value = [], by_id(data, "items"), q(data["width"]), opt(data, "height"), defaultdict(int), F(0)
    boxes = []
    for p in plan["places"]:
        i, x, y, w, h = str(p["id"]), *(q(p[k]) for k in "xywh")
        if i not in items: return [f"{i} isn't one of the items"], {}
        r = items[i]; own = q(r["w"]), q(r["h"])
        if (w, h) != own and not (data.get("rotate") and (h, w) == own): bad.append(f"{i} is {show(w)} by {show(h)}, and should be {show(own[0])} by {show(own[1])}")
        if x < 0 or y < 0 or x + w > W or (H is not None and y + h > H): bad.append(f"{i} sticks out of the sheet")
        bad += [f"{i} lies over {o[0]}" for o in boxes if x < o[1] + o[3] and o[1] < x + w and y < o[2] + o[4] and o[2] < y + h]
        boxes.append((i, x, y, w, h)); count[i] += 1; value += q(r.get("value"), 1)
    choose = H is not None and any(r.get("value") is not None for r in items.values()) and not data.get("all")
    for i, r in items.items():
        n = int(r.get("count", 1))
        if count[i] > n or (count[i] < n and not choose): bad.append(f"{count[i]} of {i} are on the sheet, there are {n}")
    return bad, {"value": (value, 1, "max")} if choose else {"height": (max((b[2] + b[4] for b in boxes), default=F(0)), 1)}


CHECKS = {f.__name__: f for f in (routes, roster, jobshop, project, knapsack, bins, assign, match, facility, blend, budget, flow, pack2d)}


def verify(data, plan, claim=None, kind=None):
    """{"verdict": "pass" or "fail", "problems", "value", "goals"}. `claim`: the value somebody says it has."""
    kind = kind or data.get("kind")
    if kind not in CHECKS: raise Wrong(f"no independent check for the kind {kind!r}")
    try: bad, goals = CHECKS[kind](data, plan)
    except (KeyError, TypeError, AttributeError) as e: bad, goals = [f"the plan can't be read: {type(e).__name__} {e}"], {}
    value, w = None, {k: q(v) for k, v in (data.get("weights") or {}).items()}
    if goals:
        parts = {k: (g[0], w.get(k, F(g[1])), g[2] if len(g) > 2 else "min") for k, g in goals.items()}
        live = [p for k, p in parts.items() if p[1] and (p[0] or p[2] == "max" or k in w)]
        up = bool(live) and all(p[2] == "max" for p in live)
        value = sum((v * k * (1 if (s == "max") == up else -1) for v, k, s in parts.values()), F(0))
        if claim is not None and abs(value - q(claim)) > SMALL * max(1, abs(value)): bad = bad + [f"it was said to come to {show(q(claim))}, and comes to {show(value)}"]
    return {"verdict": "fail" if bad else "pass", "problems": bad[:40], "value": None if value is None else float(value), "exact": None if value is None else str(value), "goals": {k: float(g[0]) for k, g in goals.items()}}


# ---------- the true best of tiny cases, by trying everything ----------
def every(kind, data):
    """Every plan worth looking at. For schedules: every order, each step as early as it can."""
    P = itertools.product
    if kind == "routes":
        names, v = list(by_id(data, "stops")), data["vehicles"]
        cars = [f"Van {n}" for n in range(1, v["count"] + 1)] if isinstance(v, dict) else [str(r["id"]) for r in v]
        may = [n for n in names if by_id(data, "stops")[n].get("skip_cost") is not None]
        for k in range(len(may) + 1):
            for out in itertools.combinations(may, k):
                rest = [n for n in names if n not in out]
                for order in itertools.permutations(rest):
                    for cuts in itertools.combinations_with_replacement(range(len(rest) + 1), len(cars) - 1):
                        c = [0, *cuts, len(rest)]
                        yield {"routes": {car: list(order[c[i]: c[i + 1]]) for i, car in enumerate(cars)}}
    elif kind == "roster":
        people, days = list(by_id(data, "people")), the_days(data)
        for pick in P([None, *by_id(data, "shifts")], repeat=len(people) * len(days)):
            yield {"roster": {p: {d: s for d, s in zip(days, pick[i * len(days):]) if s} for i, p in enumerate(people)}}
    elif kind == "jobshop":
        steps, jobs = defaultdict(list), by_id(data, "jobs")
        for r in data["steps"]: steps[str(r["job"])].append((str(r["machine"]), q(r["time"])))
        for order in set(itertools.permutations([j for j, s in steps.items() for _ in s])):
            n, free, ready, out = defaultdict(int), defaultdict(F), {j: q(jobs.get(j, {}).get("release"), 0) for j in steps}, []
            for j in order:
                k, t = steps[j][n[j]]; n[j] += 1; s = max(free[k], ready[j]); free[k] = ready[j] = s + t; out.append({"job": j, "step": n[j], "start": s})
            yield {"starts": out}
    elif kind == "project":
        tasks, cap = by_id(data, "tasks"), {k: q(r["capacity"]) for k, r in by_id(data, "resources").items()}
        for order in itertools.permutations(tasks):
            at = {}
            for t in order:
                r = tasks[t]
                if any(a not in at for a in words(r.get("after"))): break
                need, long = named_amounts(r.get("uses")), q(r["time"])
                first = max([q(r.get("release"), 0), *(at[a][1] for a in words(r.get("after")))])
                def fits(s): return all(sum((named_amounts(tasks[o].get("uses")).get(k, F(0)) for o, (a, b) in at.items() if a <= p < b), F(0)) + v <= cap[k] for k, v in need.items() for p in {s, *(a for a, _ in at.values() if s < a < s + long)})
                s = next((s for s in sorted({first, *(b for _, b in at.values() if b > first)}) if fits(s)), None)
                if s is None: break
                at[t] = s, s + long
            else: yield {"starts": [{"task": t, "start": s} for t, (s, _) in at.items()]}
    elif kind == "knapsack":
        items = by_id(data, "items")
        for n in P(*(range(int(r.get("count", 1)) + 1) for r in items.values())): yield {"take": dict(zip(items, n))}
    elif kind == "bins":
        units, types = [i for i, r in by_id(data, "items").items() for _ in range(int(r.get("count", 1)))], list(by_id(data, "bins")) if data.get("bins") else ["Bin"]
        def parts(k, groups):
            if k == len(units): yield groups; return
            for g in range(len(groups)): yield from parts(k + 1, [*groups[:g], groups[g] + [units[k]], *groups[g + 1:]])
            yield from parts(k + 1, [*groups, [units[k]]])
        for g in parts(0, []):
            for t in P(types, repeat=len(g)): yield {"bins": [{"bin": b, "items": {i: x.count(i) for i in x}} for b, x in zip(t, g)]}
    elif kind in ("assign", "match"):
        a, b = ("worker", "task") if kind == "assign" else ("a", "b")
        for pick in P((0, 1), repeat=len(data["pairs"])): yield {"pairs": [[r[a], r[b]] for r, on in zip(data["pairs"], pick) if on]}
    elif kind == "facility":
        S, C = list(by_id(data, "sites")), list(by_id(data, "customers"))
        for on in P((0, 1), repeat=len(S)):
            up = [s for s, o in zip(S, on) if o]
            for who in P(up, repeat=len(C)): yield {"open": up, "serve": {c: {s: 1} for c, s in zip(C, who)}}
    elif kind == "blend":
        G = by_id(data, "ingredients"); ids = list(G); whole = opt(data, "amount"); per = whole if whole is not None and data.get("per_unit", True) else F(1)
        walls = [([F(i == j) for j in ids], e) for i in ids for e in (q(G[i].get("min"), 0), opt(G[i], "max")) if e is not None]
        if whole is not None: walls.append(([F(1)] * len(ids), whole))
        for r in data.get("limits") or []: walls += [([q(G[i].get(r["what"]), 0) for i in ids], q(r[k]) * per) for k in ("min", "max") if r.get(k) is not None]
        for pick in itertools.combinations(walls, len(ids)): # the best corner is where that many limits meet
            x = corner([w[0] for w in pick], [w[1] for w in pick])
            if x: yield {"amounts": dict(zip(ids, x))}
    elif kind == "budget":
        O = by_id(data, "options"); part = next((i for i, r in O.items() if r.get("divisible")), None); whole = [i for i in O if i != part]
        for on in P((0, 1), repeat=len(whole)):
            f = {i: 1 for i, o in zip(whole, on) if o}
            if part is None: yield {"fund": f}; continue
            c, own = q(O[part]["cost"]), str(O[part].get("group")); spent = lambda g=None: sum((q(O[i]["cost"]) for i in f if g is None or str(O[i].get("group")) == g), F(0))
            ends = {F(0), F(1)} # the best share is where a limit is reached
            if c: ends |= {(q(data["budget"]) - spent()) / c} | {(q(g[k]) - spent(own)) / c for g in data.get("groups") or [] if str(g["id"]) == own for k in ("min_spend", "max_spend") if g.get(k) is not None}
            for g in data.get("groups") or []:
                if str(g["id"]) == own and g.get("max_pick") is not None: ends.add(q(g["max_pick"]) - sum(str(O[i].get("group")) == own for i in f))
            for e in ends:
                if 0 <= e <= 1: yield {"fund": {**f, part: e} if e else f}
    elif kind == "flow":
        top = [1 if data.get("mode") == "path" else int(q(r.get("capacity"), 3)) for r in data["arcs"]]
        for f in P(*(range(t + 1) for t in top)): yield {"flow": [{"from": r["from"], "to": r["to"], "amount": v} for r, v in zip(data["arcs"], f)]}
    elif kind == "pack2d":
        W, H = q(data["width"]), opt(data, "height")
        all_ = [(i, q(r["w"]), q(r["h"])) for i, r in by_id(data, "items").items() for _ in range(int(r.get("count", 1)))]
        choose = H is not None and any(r.get("value") is not None for r in data["items"]) and not data.get("all")
        low = [math.inf] # a strip that is already higher than the best one so far needs no more looking at
        for n in range(0 if choose else len(all_), len(all_) + 1):
            for some in itertools.combinations(all_, n):
                for turn in P((0, 1) if data.get("rotate") else (0,), repeat=n):
                    ps = [(i, h, w) if t else (i, w, h) for (i, w, h), t in zip(some, turn)]
                    sums = lambda k: sorted({sum((p[k] for p in c), F(0)) for m in range(n) for c in itertools.combinations(ps, m)}) # pushed left and down
                    xs, ys = sums(1), sums(2)
                    def go(k, put):
                        if k == n and H is None: low[0] = min(low[0], max(p[2] + p[4] for p in put))
                        if k == n: yield {"places": [dict(zip(("id", "x", "y", "w", "h"), p)) for p in put]}; return
                        i, w, h = ps[k]
                        for x in xs:
                            if x + w > W: break
                            for y in ys:
                                if (H is not None and y + h > H) or (H is None and y + h >= low[0]): break
                                if all(x >= p[1] + p[3] or p[1] >= x + w or y >= p[2] + p[4] or p[2] >= y + h for p in put): yield from go(k + 1, [*put, (i, x, y, w, h)])
                    yield from go(0, [])


def corner(A, b):
    """The point where the limits meet, exactly; None when there isn't one."""
    n, M = len(A), [list(r) + [e] for r, e in zip(A, b)]
    for c in range(n):
        p = next((r for r in range(c, n) if M[r][c]), None)
        if p is None: return None
        M[c], M[p] = M[p], M[c]; M[c] = [v / M[c][c] for v in M[c]]
        for r in range(n):
            if r != c and M[r][c]: M[r] = [v - M[r][c] * w for v, w in zip(M[r], M[c])]
    return [r[n] for r in M]


def brute(data, kind=None):
    """(best value, a plan that has it), or (None, None) when no plan keeps every rule."""
    kind, best, top = kind or data["kind"], None, None
    for plan in every(kind, data):
        r = verify(data, plan, kind=kind)
        if r["verdict"] == "fail": continue
        v = F(r["exact"]); up = kind in ("knapsack", "match") or (kind in ("assign", "budget", "pack2d", "flow") and goes_up(kind, data))
        if best is None or (v > best if up else v < best): best, top = v, plan
    return best, top


def goes_up(kind, data):
    w = data.get("weights") or {}
    if kind == "assign": return any(r.get("value") is not None for r in data["pairs"])
    if kind == "budget": return not w.get("spend")
    if kind == "flow": return data.get("mode") == "most"
    return data.get("height") is not None and any(r.get("value") is not None for r in data["items"]) and not data.get("all")


def shrink(data, seed, kind=None):
    """A tiny case cut out of the real one, with limits tight enough to matter. None when it can't be cut."""
    kind, rng, d = kind or data["kind"], random.Random(seed), json.loads(json.dumps(data))
    d["kind"] = kind
    some = lambda t, n: rng.sample(t, min(n, len(t)))
    keep = lambda t, n: [r for r in d.get(t) or [] if r in pick] if (pick := some(d.get(t) or [], n)) else []
    if kind == "routes":
        d["stops"] = keep("stops", 4); v = d["vehicles"]; load = [float(s.get("load") or 0) for s in d["stops"]]
        n = rng.choice([1, 2, 2])
        if isinstance(v, dict): v["count"] = min(n, v["count"]); cars = [v]
        else: d["vehicles"] = cars = keep("vehicles", 2)
        for c in cars:
            if c.get("capacity") is not None and sum(load): c["capacity"] = rng.choice([c["capacity"], math.ceil(max(sum(load) * rng.uniform(.45, 1.05), min(load)))])
        squeeze = lambda r, k, lo, hi: r.update({k: round(r[k] * rng.uniform(lo, hi), 0 if isinstance(r[k], int) else 3)}) if isinstance(r.get(k), (int, float)) and rng.random() < .6 else None
        for r, k in [(d.get("depot") or {}, "close"), *((c, "max_time") for c in cars), *((s, "close") for s in d["stops"])]: squeeze(r, k, .4, 1)
        for s in d["stops"]: squeeze(s, "open", .5, 1.6)
        ids = {str(s["id"]) for s in d["stops"]} | {str((d.get("depot") or {}).get("id", "depot"))}
        if d.get("distances"): d["distances"] = [r for r in d["distances"] if str(r["from"]) in ids and str(r["to"]) in ids]
        if sum(s.get("skip_cost") is not None for s in d["stops"]) > 2: d["stops"] = d["stops"][:3]
    elif kind == "roster":
        days = the_days(d); n = rng.choice([2, 3]); at = rng.randrange(max(1, len(days) - n + 1)); d["days"] = days[at: at + n]
        d["people"], d["shifts"] = keep("people", 5 - n), keep("shifts", 2)
        who, sh = {str(r["id"]) for r in d["people"]}, {str(r["id"]) for r in d["shifts"]}
        for r in d["people"]:
            r["off"] = [o for o in words(r.get("off")) if o.partition(":")[0] in d["days"]]
            if r.get("max_shifts") is not None: r["max_shifts"] = min(r["max_shifts"], rng.choice([1, 2, 3]))
            if r.get("min_shifts") is not None: r["min_shifts"] = rng.choice([1, 1, 2])
            if r.get("max_hours") is not None: r["max_hours"] = min(r["max_hours"], rng.choice([8, 16, 24]))
        for s in d["shifts"]: s["need"] = min(int(s.get("need") or 0), rng.choice([0, 1, 1]))
        for t, cap in (("needs", 1), ("skill_needs", 1)):
            d[t] = [{**r, ("need" if t == "needs" else "count"): min(r["need" if t == "needs" else "count"], cap)} for r in d.get(t) or [] if r.get("shift") in (None, *(s["id"] for s in d["shifts"])) and r.get("day") in (None, *d["days"])]
        d["wishes"] = [r for r in d.get("wishes") or [] if str(r["person"]) in who and r["day"] in d["days"] and (r.get("shift") is None or str(r["shift"]) in sh)]
        if (d.get("rules") or {}).get("max_in_row") is not None: d["rules"]["max_in_row"] = min(d["rules"]["max_in_row"], rng.choice([1, 2]))
    elif kind == "jobshop":
        jobs = some(sorted({str(r["job"]) for r in d["steps"]}), 3); n, out = defaultdict(int), []
        for r in d["steps"]:
            if str(r["job"]) in jobs and n[str(r["job"])] < 3 and len(out) < 8: n[str(r["job"])] += 1; out.append(r)
        d["steps"] = out; d["jobs"] = [r for r in d.get("jobs") or [] if str(r["id"]) in n]
        long = sum(float(r["time"]) for r in out)
        for r in d["jobs"]:
            if r.get("due") is not None: r["due"] = min(r["due"], math.ceil(long * rng.uniform(.4, 1)))
            if r.get("release"): r["release"] = min(r["release"], math.ceil(long * .3))
    elif kind == "project":
        d["tasks"] = keep("tasks", 5); ids = {str(r["id"]) for r in d["tasks"]}
        long = sum(float(r["time"]) for r in d["tasks"])
        for r in d["tasks"]:
            r["after"] = [a for a in words(r.get("after")) if a in ids]
            if r.get("due") is not None: r["due"] = min(r["due"], math.ceil(long * rng.uniform(.5, 1)))
            if r.get("release"): r["release"] = min(r["release"], math.ceil(long * .3))
    elif kind == "knapsack":
        d["items"] = keep("items", 6); lim = d["limits"] if d.get("limits") else d
        for r in d["items"]: r["count"] = min(int(r.get("count", 1)), 2)
        for k in d["limits"] if d.get("limits") else ["capacity"]:
            w = sum(float(r.get(k if d.get("limits") else "weight") or 0) * r["count"] for r in d["items"]); lim[k] = min(lim[k], round(w * rng.uniform(.3, .8), 6)) if w else lim[k]
    elif kind == "bins":
        d["items"] = keep("items", 5); left = 6
        for r in d["items"]: r["count"] = min(int(r.get("count", 1)), rng.choice([1, 2]), max(1, left)); left -= r["count"]
        d["items"] = d["items"][:5]
        if d.get("bins"):
            d["bins"] = keep("bins", 2)
            for b in d["bins"]:
                if b.get("count") is not None: b["count"] = min(b["count"], rng.choice([0, 1, 2]))
    elif kind in ("assign", "match"):
        if kind == "assign":
            d["workers"], d["tasks"] = keep("workers", 3), keep("tasks", 3); w, t = {str(r["id"]) for r in d["workers"]}, {str(r["id"]) for r in d["tasks"]}
            d["pairs"] = [r for r in d["pairs"] if str(r["worker"]) in w and str(r["task"]) in t]
            for r in d["tasks"]: r["need"] = min(int(r.get("need") or 1), 2) if r.get("need") != 0 else 0
        else:
            who = set(some(sorted({str(r[k]) for r in d["pairs"] for k in "ab"}), 4 if d.get("all") else 5)); d["pairs"] = [r for r in d["pairs"] if str(r["a"]) in who and str(r["b"]) in who]
        if not d["pairs"]: return None
    elif kind == "facility":
        d["sites"], d["customers"], d["single"] = keep("sites", 3), keep("customers", 4), True
        s, c = {str(r["id"]) for r in d["sites"]}, {str(r["id"]) for r in d["customers"]}; d["costs"] = [r for r in d["costs"] if str(r["site"]) in s and str(r["customer"]) in c]
        w = sum(float(r.get("demand") or 0) for r in d["customers"])
        for r in d["sites"]:
            if r.get("capacity") is not None and w: r["capacity"] = min(r["capacity"], math.ceil(w * rng.uniform(.4, 1)))
        if d.get("max_sites") is not None: d["max_sites"] = min(d["max_sites"], rng.choice([1, 2]))
        if not d["costs"]: return None
    elif kind == "blend":
        d["ingredients"] = keep("ingredients", 4)
        if any(float(r.get("cost") or 0) < 0 for r in d["ingredients"]) and d.get("amount") is None: return None
    elif kind == "budget":
        d["options"] = keep("options", 6); ids, part = {str(r["id"]) for r in d["options"]}, 0
        for r in d["options"]:
            r["needs"] = [n for n in words(r.get("needs")) if n in ids]
            if r.get("divisible"): part += 1; r["divisible"] = part == 1 and not r["needs"] and not any(str(r["id"]) in words(o.get("needs")) for o in d["options"])
        full = sum(float(r["cost"]) for r in d["options"]); before = d["budget"]
        if full: d["budget"] = min(d["budget"], round(full * rng.uniform(.3, .8), 6))
        for g in d.get("groups") or []:
            if g.get("max_spend") is not None: g["max_spend"] = min(g["max_spend"], round(sum(float(r["cost"]) for r in d["options"] if str(r.get("group")) == str(g["id"])) * rng.uniform(.5, 1), 6))
            if g.get("min_spend") is not None and before: g["min_spend"] = round(g["min_spend"] * d["budget"] / before, 6)
    elif kind == "flow":
        near, mode = defaultdict(list), d.get("mode", "cheapest")
        for r in d["arcs"]: near[str(r["from"])].append(r)
        start = str(d["from"]) if mode != "cheapest" else str(next((r["id"] for r in d["nodes"] if float(r.get("supply") or 0) > 0), d["nodes"][0]["id"]))
        got, at = [], start
        for _ in range(12): # walk from the start, so that something can flow
            if not near[at] or len(got) >= 6: at = start; 
            if not near[at]: break
            r = rng.choice(near[at])
            if r not in got and len(got) < 6: got.append(r)
            at = str(r["to"])
        if not got: return None
        d["arcs"] = [r for r in d["arcs"] if r in got]; ends = {str(r[k]) for r in got for k in ("from", "to")}
        for r in d["arcs"]:
            if mode != "path": r["capacity"] = min(3, max(1, math.floor(float(r["capacity"] if r.get("capacity") is not None else 3))))
        if mode == "cheapest":
            if any(float(r.get("cost") or 0) < 0 for r in d["arcs"]): return None
            d["nodes"] = [{**r, "supply": rng.choice([1, 2, 4]) if float(r.get("supply") or 0) > 0 else rng.choice([0, -1, -1, -2]) if float(r.get("supply") or 0) < 0 else 0} for r in d["nodes"] if str(r["id"]) in ends]
        elif str(d["to"]) not in ends or str(d["to"]) == str(d["from"]): d["to"] = got[-1]["to"] if str(got[-1]["to"]) != str(d["from"]) else got[0]["to"]
        if mode != "cheapest" and str(d["to"]) == str(d["from"]): return None
    elif kind == "pack2d":
        d["items"] = [{**r, "count": 1} for r in keep("items", 3)]
        if d.get("height") is not None: d["height"] = rng.choice([d["height"], math.ceil(max(float(r["h"]) for r in d["items"]) * 1.3)])
        d["width"] = rng.choice([d["width"], min(d["width"], math.ceil(max(float(r["w"]) for r in d["items"]) * 1.6))])
    return d


def main():
    for s in (sys.stdout, sys.stderr): s.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="do", required=True)
    a = sub.add_parser("verify", help="does this plan keep every rule, and what does it come to?")
    a.add_argument("input"); a.add_argument("plan"); a.add_argument("--claim", help="the value it was said to have"); a.add_argument("--kind"); a.add_argument("--json", action="store_true")
    a = sub.add_parser("brute", help="the true best of a tiny case, by trying everything"); a.add_argument("input"); a.add_argument("--kind"); a.add_argument("--json", action="store_true")
    o = p.parse_args()
    try:
        data = read(o.input)
        if o.do == "brute":
            v, plan = brute(data, o.kind)
            print(json.dumps({"value": None if v is None else float(v), "plan": plan}, default=str) if o.json else "No plan keeps every rule." if v is None else f"The true best is {show(v)}: {json.dumps(plan, default=str)}")
            return 0
        plan = json.loads(Path(o.plan).read_text("utf-8-sig")); r = verify(data, plan.get("plan", plan), o.claim, o.kind)
    except (Wrong, OSError, json.JSONDecodeError) as e:
        print(json.dumps({"verdict": "error", "problems": [str(e)]}) if o.json else f"Can't check: {e}"); return 2
    if o.json: print(json.dumps(r))
    else: print("PASS: every rule holds" + (f", and it comes to {show(q(r['value']))}." if r["value"] is not None else ".") if r["verdict"] == "pass" else "FAIL: " + "; ".join(r["problems"]))
    return 0 if r["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
