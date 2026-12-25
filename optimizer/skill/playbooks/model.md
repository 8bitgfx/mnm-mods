# From words to a model

## 1. Ask, once
Read the user's files first. Then send one message:
- **What I'll make as good as possible:** one goal, in their unit. If they name two, ask how much of one is worth a unit of the other, or offer `tradeoff`.
- **Must:** every hard rule, one line each, with its number and where you found it.
- **Wishes:** what may be broken, and at what price ("a missed day off: 40 euro, or never?").
- **Not told:** what a planner in that trade would ask. Routes: loading time, breaks, start and end place. Rosters: rest, legal limits, skills, last week's end. Schedules: setup, holidays, who is allowed to do it. Packing: this side up, weight on top.
"As few as possible" is a goal. "No more than 5" is a rule. "Preferably" is a wish. "Everybody equally" needs a measure: most minus fewest.

## 2. Small models: JSON, without code
```json
{"vars": {"tables": "int 0 40", "chairs": "int 0 inf", "hours": "num 0 80", "nights": "bool"},
 "rules": {"wood": "8*tables + 5*chairs <= 400", "working hours": "3*tables + 2*chairs <= hours", "nights only for more than 60 hours": "hours <= 60 + 20*nights"},
 "maximize": "45*tables + 30*chairs - 12*hours - 90*nights"}
```
Reads `+ - * / **`, `exp log sqrt sin cos abs`, and `<= >= ==`, also `2 <= x + y <= 9`. A rule's name is what the user sees when it clashes, so write it in their words.

## 3. Bigger ones: model.py, with `--data input.json`
```python
def build(m, data):
    on = {(p["id"], d): m.bool(f"{p['id']} on {d}") for p in data["people"] for d in data["days"]}
    for d in data["days"]:
        m.add(m.sum(on[p["id"], d] for p in data["people"]) >= data["need"], f"{d} needs {data['need']}")
    for p in data["people"]:
        m.add(m.sum(on[p["id"], d] for d in data["days"]) <= p["most"], f"{p['id']} works at most {p['most']} days")
    m.minimize(m.sum(p["pay"] * on[p["id"], d] for p in data["people"] for d in data["days"]))
    for (p, d), v in on.items(): m.key(v)          # the choices that `improve` counts as a change
    return on

def plan(on, value, data):                          # what the user gets; leave out for the plain variables
    return {p["id"]: [d for d in data["days"] if value(on[p["id"], d])] for p in data["people"]}
```
| | |
| :--- | :--- |
| Variables | `m.bool(name)`, `m.int(name, low, high)`, `m.num(name, low, high)`. Give whole numbers a real largest value |
| Rules | `m.add(x + y <= 10, "in plain words")`. `when=b`: only if b is 1. `soft=3`: may be broken for 3 a unit. `relax=False`: a law of nature, never offered as something that can give; `relax=5`: giving costs 5 a unit |
| Goals | `m.minimize(e, "cost")`, `m.maximize(e, "value", weight=2)`. Several add up; `weight=0` only for `tradeoff` |
| Time | `t = m.interval(start, length, when=b)`, `m.no_overlap([t, ...], rule)`, `m.cumulative([t, ...], [2, ...], capacity, rule)` |
| Order, space | `m.circuit([(i, j, b), ...])`, with `many=True` rounds from place 0; `m.all_different([...])`; `m.no_overlap_2d(xs, ys)` |
| Curves | `m.exp(x)`, `x**2`, `m.sqrt(x)`, `x/y`. Convex ones get a proof |
| A program as the score | `m.score(lambda v: simulate(v["speed"], v["load"]), "max", expensive=True)`, all variables with limits, `--tries 80` |
Optional: `hints(handles, plan, data)` gives pairs of variable and value for `--start` and `improve`; `picture(data, plan)` draws in the panel (the shapes are those of `picture` in templates.py).

## 4. Traps
- **Units.** Minutes with hours, cents with euros, a pallet with a kilo. Count in the smallest unit that matters, as whole numbers: exact and faster.
- **Big numbers instead of a price.** `99999 * broken` hides the real goal. Take a real price, or make it a rule.
- **Not linear by accident.** `x*y` with both unknown, or "the average". `sum(x) <= 0.3 * total` is linear, `sum(x)/total <= 0.3` isn't.
- **Mirror images.** Ten equal vans can be swapped in 3.6 million ways. Use a count, or say that van 1 goes at least as far as van 2.
- **"If ... then".** `m.add(rule, when=b)`, and make sure that b is forced to 1 when it should be.
- **Too good.** If the answer beats today's plan by half, a rule is missing. Check the user's own plan with your checker first: if that fails, you misunderstood something.
