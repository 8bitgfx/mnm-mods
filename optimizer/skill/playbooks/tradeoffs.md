# Two or three goals, and numbers that aren't sure

## Trade-offs
`O tradeoff <name> --goals distance,longest --points 12`. The names are the goals of the kind (see templates.md) or those of your `m.minimize(e, "name", weight=0)`. For knapsack the limits count too (`value,weight`), for blend everything that is in an ingredient (`cost,protein:max`; `:max` or `:min` turns a goal round).

It gives the plans where no goal gets better without another getting worse. Each one is solved twice, so none is beaten by a neighbour; "all there are, proven" means the list is complete. With three goals it is a grid, so there are more in between.

- Bring the user three plans, not twelve: both ends and the bend. Say it as a price: "the longest round gets 40 minutes shorter for 12 km more".
- A curve that is flat at first is the find: something for nearly nothing.
- Then solve the one they choose with a rule or `weights`, so that it has its own check and evidence.
- Don't add goals up with weights you made up and call the result the best.

## Noise
`O noise <name> --by 15 --fields stops.load,stops.service`. It shakes each number on its own, evenly within the limit, 400 times, and lets the independent checker say whether the plan still holds.
- A plan that is proven best has no room to spare, so it often breaks at the first setback. That isn't a fault, it is what "best" means on paper.
- The safer plan is made with a margin on what hurts (longer, heavier, less capacity), and tested on other noise than it was made for. Its extra cost is the price of being sure. Say both.
- For schedules the start times count as promises. If people simply start later when something runs late, the plan is better than the number says.
- Noise that hits everything at once (snow, a price shock) is worse than this. Make that a `whatif` of its own: `--set time_per_distance=1.3`.

## What helps
`O why <name>`: solved again without each rule, and with the usual changes (one more van, 10% more budget). "Or more" and "not proven" mean that a solve ran out of time. For linear problems it also gives the price of one unit: true for small changes, not for doubling.
Rules cost something together, too. Two of them can each cost nothing on their own and a lot as a pair.
