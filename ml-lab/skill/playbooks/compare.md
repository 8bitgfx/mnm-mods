# Is B really better than A?

`LAB compare <A> <B>` with two experiments of the ledger, A the baseline. By hand: `LAB compare --a 0.81,0.80,0.82 --b 0.83,0.84,0.82 --goal max`, the same place meaning the same seed.

| It says | Do |
| :--- | :--- |
| REAL | Better by more than luck. Report the mean and interval: "82.1%, 1.1 points better (0.4 to 1.8), 5 seeds" |
| REAL BUT SMALL | Better, but less than you said would be useful. Keep the simpler one |
| WORSE | Reject it, and write down why |
| NOISE | No useful gain, or one so small that it would take over 50 seeds. Keep the simpler one, and don't say "slightly better" |
| NEEDS MORE SEEDS | It says how many. Fewer than that and you are guessing |

**Before you run**
- Same seeds for both sides. A seed then cancels what both share, and you need fewer.
- Same data, steps, evaluation and `--take`. One difference only.
- `--useful`: the smallest gain worth having, fixed before. Without it 1% of A is assumed.
- 5 seeds are the usual start. 3 only find big gains (about half of those twice as big as the spread of a run).

**What it corrects by itself**
- Versions: every experiment in the ledger with the same baseline and metric counts as a try. By hand say `--variants 8`, honestly, the discarded ones too.
- Looks: each time the same pair is judged with more seeds it gets stricter. So plan the seeds, and don't add one at a time until it says yes.

**It can't correct** a leak, a test set used for choosing, a baseline that was tuned less than yours, or seeds that only change the start values while the data split is the luck. Several datasets? Compare on each and report all.

`--evidence <project folder>` keeps the numbers, so a team can check the claim later.
