# Prove it

Two different things can be wrong, and a solver only sees one of them.
1. **The answer** isn't the best for the model. The proven limit settles that: when value and limit meet, nothing better exists.
2. **The model** isn't the user's problem. No solver can see that. The independent check looks for it.

## What `solve` checks by itself
- The value and every constraint again in exact fractions, from the variables the solver gave.
- For the ready kinds, `check.py`: another program, that shares no code with the models, reads the raw input and the plan, and works out every rule and the value.
- Twenty tiny cases cut out of the real input, with tight limits. The checker finds their true best by trying everything. If the model finds another best, the model is wrong, and the case is saved (`wrong-case.json`) for you to look at. More of them: `O check <name> --cases 200 --time 120`.

## Your own model needs your own checker
Without one the tool says so, and the team's check refuses the evidence. Write it from the **user's words**, not from the model; better still, let another agent write it that hasn't seen the model.
```python
# check_lorry.py: no import of the model, or of a solver
def check(data, plan):
    on = [p for p in data["pallets"] if plan["values"][p["id"]]]
    bad = []
    if sum(p["weight"] for p in on) > data["payload"]: bad.append("too heavy")
    if len(on) > data["places"]: bad.append(f"{len(on)} pallets, and {data['places']} places")
    return bad, sum(p["value"] for p in on)

def small(data):                       # optional: tiny inputs, on which everything can be tried
    for n in range(8):
        yield {**data, "pallets": data["pallets"][n:n + 6], "payload": 8 + n, "places": 3}
```
`O solve model.py --data in.json --checker check_lorry.py`. On the small ones it tries every value of the variables (200,000 combinations at most); with many helper variables give `def every(data)`, which yields all plans worth trying.

## Two more tests that find a lot
- **The plan they use today.** `O check in.json --plan today.json`. If a plan that works in real life breaks a rule, the rule is wrong. If it is better than the "proven best", something is missing in one of the two.
- **Push it.** `whatif` with twice the money, no demand, one vehicle. You know which way the answer has to go.

## How to say it
| The tool | You |
| :--- | :--- |
| PROVEN BEST: 644 | "644 is the lowest possible with these rules: (list)" |
| BEST FOUND 972, limit 875 | "972. At best a plan of 875 exists, probably less far. Shall I let it search on?" |
| Best found, nothing known | "The best of 60 tries. I can't say how much better it could be" |
| No plan, with a clash | "These three can't go together. The smallest change: Lars works 3 shifts instead of 2" |

`--evidence <project>` writes the input, plan, value, limit and hashes to `mnm-evidence/optimizer/`. The team's check runs the checker again. A changed input makes the evidence out of date: solve again. An answer you don't use: `O reject <name> --evidence <project> --reason "..."`.
