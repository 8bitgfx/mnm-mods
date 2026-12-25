# How far to trust it

## Measured

100 made-up datasets each, with a planted truth (`D selftest --rates`, about a quarter of an hour). The makers of the data and of the tool are the same, and a few thresholds were set while looking at such data, so expect somewhat worse on real files.

| Referee | Caught | False alarms |
| :--- | ---: | ---: |
| `look`: 9 planted defects in 3,000 orders, each of them | 100 | 3 (days with odd counts) |
| `test`: true effect of 0.17 standard deviations, 4,000 rows / none | 100 | 4 |
| `test`: 300 people with 20 rows each, nobody told it so / no effect | 99 | 7 |
| `test --screen`: 40 columns of noise, anything that "holds" | | 4 (2.0 of 40 looked "significant" each time) |
| Simpson's reversal / a confounded effect without one | 100 | 0 |
| Regression to the mean in rows picked for a low score | 100 | 0 |
| `ab`: 12% of one side missing, 4,000 users | 81 | 0 |
| `ab` with CUPED: true effect / none | 100 | 3 |
| `cause`: true effect / only confounded, still "fits a cause" | 100 | 3 |
| `cause`: hidden cause, seen by a negative control / no hidden cause | 100 | 0 |
| `cause --did`: true effect / none | 97 | 4 |
| `cause --did`: other trend before / same trend refused | 100 | 5 |
| `leak`: rows, near copies, people, time, proxy, gaps, order, future | 100 each | 0 on clean splits |
| `contract`: prices up by a third / a normal new version | 100 | 0 |

A test at 5% is wrong in about 5 of 100 cases without an effect. That is by design, not a fault. The p that allows looking every day gave under 8% false alarms in 20 looks (the usual one: about 25%).

Formulas are held against published values or a second method: Newcombe's and Fisher's examples, G*Power, Fleiss, VanderWeele and Ding, Pearl's figure 3.4, SciPy, a jackknife, a regression with all dummies.

## What it can't do

- **`look` finds what looks odd, not what is wrong.** A price that is off by 10% or a customer missing from the file leaves no trace. "Clean enough" means: none of the usual traps.
- Guesses of meaning, units and personal data go by names and patterns. A column called `f7` with names in it isn't recognised. Names of people are only found by the column's name.
- **The ledger counts only tries made with this tool.** Looking at charts, `ask`, or another program are tries as well: add them with `--looks`, or say so.
- Holm's correction is strict. With many real effects among many tries it misses some; `fdr` in `--json` is the milder one.
- Small groups: with fewer than 15 rows a group, or long tails, it permutes. With fewer than 20 clusters intervals are too narrow.
- Clusters nobody named are only suspected in columns that sound like people or places. If you know better, `--cluster`.
- Simpson's paradox is looked for in one column at a time, among those in the file with at most 25 values.
- **Cause: everything hangs on the graph.** A missing arrow can't be seen unless the data contradicts it, and most wrong graphs don't. Checks can refute, never prove. The strength of a hidden cause is a rough scale for outcomes that aren't yes or no.
- Difference in differences: one common start. The interval is by unit; other shocks at the same time are invisible.
- `leak` holds at most 200,000 rows for near copies, and near copies of texts by shared words, not meaning. Images aren't looked at.
- Numbers above 3 million rows: tests work on a random part and say so. `ask` always uses all rows.
- Excel: values only, no formulas or colours; `.xls` must be saved as `.xlsx`. A time zone in the data is turned into UTC.
- Nested JSON stays text; use `json_extract` in SQL.
- Hashes, seals and tags find old data and slips. They don't stop somebody who wants to cheat: whoever can run the tool can write a proof.
- Changed files above 2 GB may show as "changed" without a comparison of their content. Contracts of files above 1 GB aren't checked by the dashboard by itself.
