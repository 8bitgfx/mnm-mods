# How far to trust it

Measured by `O selftest` (about a minute; `known`, `plans`, `clash`, `study` or `models` for one part).

| What | Result |
| :--- | :--- |
| Published problems with a known best | 13 of 13 values right: job shops ft06 (55) and la01 (666), eil51 (426), P-n16-k8 (450), PSPLIB j301_1 (43), a knapsack, cutting stock (73 rolls), assignment, largest flow, strip packing C1P1 (20), Hock-Schittkowski 43, Haverly's pooling (400), six-hump camel. 12 proven, the camel to within 0.1% |
| Wrong plans given to the checker | 47 of 47 caught, with the right reason. Right plans flagged: 0 of 13 |
| Wrong models (one rule forgotten, one unit too loose or tight, a wrong price), found on tiny cases alone | 184 of 215 (86%) with 20 cases, the usual number; about 75% with 6, 90% with 60 |
| Right models flagged on tiny cases | 0 of 600 |
| Clashes with a known smallest set | 5 of 5 exact, each with the least that has to give |
| Trade-off, repair, prices, noise | Same as trying everything or as the textbook, on one case each |

About ten of the 31 wrong models that slip through are no mistake in effect: the rule follows from the others. The rest are rules that seldom bite in small cases, mostly late in the day or one unit off. That is why the check of the real plan comes on top, and why `check --cases 200` is worth it for something important.

## What it can't promise
- **It proves things about the model.** A rule nobody mentioned is in neither the model nor the checker. Say which rules you used.
- **The checker and the models were written by the same maker.** They share no code, but a misreading of a field (see templates.md) could be in both.
- **Precision.** Whole-number problems in CP-SAT are exact. HiGHS and Clarabel work with doubles: an answer counts as proven when value and limit meet within a millionth, and rules may be off by a millionth. HiGHS's limit is trusted for whole numbers; for linear problems it is worked out again here from the prices. The limit from boxes rounds to the safe side, but isn't a formal proof in exact arithmetic.
- **Tiny cases** exist for single-sourced locations and for budgets with one divisible option at a time. `single: false` and mixes with several divisible options are only checked as plans. Tiny cases are up to 4 stops, 3 days, 8 steps, 5 tasks, 6 items.
- **Own models** without a checker: only the arithmetic. With one: as good as the checker.
- **A program as the score** gives no limit, ever. A surrogate is for up to some ten variables and a hundred tries.
- **"Without it"** costs are per rule, and only the rules with the least room are looked at.
- **Noise** is even and independent for each number. Real noise isn't.
- **The team's check** stops mistakes: old inputs, failed checks, "optimal" without a limit. Somebody who wants to fake evidence can.
- Distances from x and y are straight lines. For roads give a table with real times; this tool doesn't fetch them, and sends nothing anywhere.
- Windows' Smart App Control sometimes blocks a program file that was just downloaded. If it is highspy, the HiGHS inside scipy takes over (without progress and prices); if it is Python itself, wait a minute and try again.
