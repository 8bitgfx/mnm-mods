# A plan that has to change

People have read yesterday's plan and arranged their lives around it. A new optimum that is 1% cheaper and moves everybody is a worse plan.

1. Put the change in the input: the sick driver out, the new order in. For one number: `--set 'people[Bo].off=["Sat","Mon"]'`.
2. `O improve new.json --plan old.json`. It says
   - which rules the old plan breaks now;
   - the fewest choices that have to change, with a proof;
   - what the best plan with that few changes costs, and what more changes would buy.
3. Show the user that list: "3 changes, 2,256. All free: 2,250." They pick; `--max-changes 5` makes that one. `--out repaired.json` keeps it.
4. It is checked like any other plan. For the team, solve the new input once with `--start repaired.json --evidence <project>`.

What counts as a change: a stop that goes to another van (the order in a van is free), a shift somebody had and loses, a step that starts at another time, an item or site that is dropped. In your own model: every variable you gave to `m.key()`.

- Part of the day has already happened? Then those choices can't change. In your own model fix them; in a ready kind give them windows that leave no room.
- "No plan keeps every rule": `O why new.json` for the least that has to give. Often that is overtime for one person, and the user can say yes to that.
- For a big plan that still works but could be better: `--search`. That one doesn't count changes.
