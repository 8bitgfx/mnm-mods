# The ready kinds: what goes in

One JSON file with `"kind"`, or a folder with one CSV for each table and `settings.json` for the rest. In a CSV a list is `a;b` and amounts are `crew:2;crane:1`. Every `id` is the name in the plan. Leave out what doesn't apply. Units are yours; keep one unit for time and one for money. Times are numbers (minutes, hours or days); rosters also read `"07:30"`.

`"weights": {"longest": 2}` says how much each goal counts. The goals and their usual weight stand behind each kind; what you name there counts in the total.

| Kind | Tables and fields | Goals (weight) |
| :--- | :--- | :--- |
| **routes** | `depot {x, y, open, close, id}`; `vehicles {count, capacity, cost, max_time}` or a table with `id` when they differ; `stops: id, x, y, load, open, close, service, skip_cost` | distance 1, vans' cost 1, skipped 1, vans 0, longest 0 |
| | Distances: straight lines from x and y, rounded to `decimals` (2); or a table `distances: from, to, distance, time` from a map service. `time_per_distance` (1) turns distance into time. A pair in one direction counts for both. A van may wait. Everybody leaves at `open` | |
| **roster** | `days` (7, or a list of names); `shifts: id, start, end, hours, need, most`; `people: id, pay` (per hour)`, max_shifts, min_shifts, max_hours, skills, off` (`"Sat"` or `"Sat:Late"`); `needs: day, shift, need` for special days; `skill_needs: skill, count, day, shift`; `rules {max_in_row, min_rest}`; `wishes: person, day, shift, weight, want` (`off`, or `work`) | pay 1, wishes 1, unfair 0 (most minus fewest shifts) |
| **jobshop** | `steps: job, machine, time`, in the order of each job; `jobs: id, release, due, late_cost` (with `late_cost` being late is allowed at that price per unit of time) | end 1, late 1 |
| **project** | `tasks: id, time, after, uses, release, due`; `resources: id, capacity` | end 1 |
| **knapsack** | `items: id, value, weight, count, must` and any other amount; `capacity`, or `limits {weight, volume}` | value 1 |
| **bins** | `items: id, size, count`; `bin {size, cost}` or `bins: id, size, cost, count`; `kerf`: width of the saw | cost 1 (1 for each bin) |
| **assign** | `workers: id, capacity`; `tasks: id, need`; `pairs: worker, task, cost` or `value`, `load`. A pair that isn't there isn't allowed. `optional: true` with values: tasks may stay undone | cost or value 1 |
| **match** | `pairs: a, b, value`; `all: true`: everybody gets a partner | value 1 |
| **facility** | `sites: id, fixed, capacity`; `customers: id, demand`; `costs: site, customer, cost` (for all of that customer); `max_sites`; `single: false` lets several sites share a customer | cost 1, sites 0 |
| **blend** | `ingredients: id, cost, min, max` and what is in one unit; `limits: what, min, max`; `amount`. With an amount the limits are per unit of the mix; `per_unit: false` makes them totals | cost 1 |
| **budget** | `budget`; `options: id, cost, value, group, needs, must, divisible`; `groups: id, max_pick, min_spend, max_spend` | value 1, spend 0 |
| **flow** | `arcs: from, to, cost, capacity`; `mode`: `cheapest` with `nodes: id, supply` (below 0: needs), `most` or `path` with `from`, `to` | cost or flow 1 |
| **pack2d** | `width`; `items: id, w, h, count, value`; `rotate`; without `height`: the shortest strip; with `height` and values: the most value that fits; `all: true`: everything must fit | height or value 1 |

## Plans, for `check`, `--start` and `improve`
```
routes    {"routes": {"Van 1": ["Ann", "Bo"]}, "skipped": []}
roster    {"roster": {"Ann": {"Mon": "Early"}}}
jobshop   {"starts": [{"job": "Table", "step": 1, "start": 0}]}
project   {"starts": [{"task": "Dig", "start": 0}]}
knapsack  {"take": {"Tent": 1}}                 budget  {"fund": {"TV": 1}}
bins      {"bins": [{"bin": "Bin", "items": {"A": 2}}]}
assign    {"pairs": [["Ann", "Paint"]]}         match   {"pairs": [["Ann", "Bo"]]}
facility  {"open": ["North"], "serve": {"C1": {"North": 1}}}
blend     {"amounts": {"Maize": 28.7}}          pack2d  {"places": [{"id": "A", "x": 0, "y": 0, "w": 6, "h": 4}]}
flow      {"flow": [{"from": "a", "to": "b", "amount": 3}]}   one row for each arc, in the input's order
```

## What a kind doesn't have
No breaks for drivers, no pickup and delivery pairs, no several depots or second trips; no setup times or a choice of machines in a job shop; no preemption, no lags in projects; one shift a day per person. Don't bend the input until it seems to fit: write a model.
