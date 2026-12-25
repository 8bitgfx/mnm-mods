# Cause or coincidence

Data alone never shows a cause. A graph says what you believe; the tool says what follows from it, and tries to break it.

**1. Draw it.** For treatment x and outcome y, ask: what moves both? What does x change on its way to y? What do x or y change afterwards? Write everything down, also what isn't in the data:

`D cause sales.csv --treatment coupon --outcome spend --graph "past_spend -> coupon, past_spend -> spend, income -> coupon, income -> spend, coupon -> visits -> spend, coupon -> spend"`

`income` isn't a column: it counts as unmeasured. `a <-> b` stands for something unnamed that moves both. The user knows the business: go through the arrows with them. Decide the graph before you see an estimate; changing it until the result is nice is a try like any other.

**2. Read it.**
- HOLD: the smallest set of columns that closes every back door. NOT: columns that must stay out, and why (a step on the way, a result, a collider).
- RAW against ESTIMATE: what was coincidence.
- ESTIMATE by regression, weighting and both together (doubly robust). They should agree.
- FAIL lines: hardly comparable rows (overlap), a shuffled treatment that still "works", halves that disagree, a negative control that moved.
- CONFLICT: the data contradicts the graph.
- HIDDEN: how strong something unmeasured would have to be to explain it all away, against the strongest thing that was measured.

**3. Give it a chance to fail.** `--negative <column>` is something x can't change but the same hidden causes would (shoe size, sales of last year). It is the best check there is; look for one.

**4. Say it with its condition.** "Fits a cause, if the graph is right: ..., and it would take a hidden cause of strength ... to undo it." Or "association only": then say what would settle it, an experiment or a column to collect.

**Something started at a known time**, for some and not for others:
`D cause shops.csv --did --treatment new_till --outcome sales --unit shop --time month --start 2024-08-01`
It compares the change of the treated with the change of the others, and checks that both moved alike before. Fewer than 3 times before, or a different trend: association only. Units that start at different times are refused; compare one group of starters at a time with those never treated.

Not covered: instruments, discontinuities, synthetic controls, effects of one unit on another, treatments that change over time. Say so and use a package made for it.
