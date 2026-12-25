# Answer a question

1. **Write it down first**: what is counted, for whom, when, compared with what, and what size would matter. Ask the user if "customer", "active" or "revenue" can mean two things here.
2. `D look` if nobody did.
3. **A count or total**: `D ask <files> --sql "..."`. Read-only DuckDB SQL, one SELECT, 50 rows shown. Read the warnings:
   - `counted-twice`, `join-multiplies`: aggregate one side to one row per key before joining.
   - `join-drops`, `filter-drops-empty`: rows left silently. Decide, then say which.
   - `not-in-empty`: gives nothing at all; use NOT EXISTS.
   Then check it against something known: a total from elsewhere, or a second query that gets there another way.
4. **A difference or a link**: `D test <file> --outcome y --by x`
   - It picks the test from the shape of the data, never from the p-value. TEST says which and why.
   - `--where` narrows the question, `--cluster user_id` when rows belong together, `--after y2` for the same rows measured twice, `--sql` for a table of your own, `--experiment` only when the groups were drawn by lot.
   - `--matters 2`: differences below 2 don't matter. Only with it can the answer be "no effect that matters".
   - `--screen` tries every column at once, all of them counted. What holds is a hint to test on new data.
5. **Give the answer** with size and interval first, then the doubt: "New customers spend 4.10 EUR more (2.80 to 5.40). It is a link, not a cause: they also come from other countries."

| It says | Means |
| :--- | :--- |
| holds | Survives the correction for all tries on this data |
| suggestive | Below 0.05 alone, not after counting. New data, this one question |
| can't tell | Too few rows for the size in the interval. Not "no effect" |
| no effect that matters | The interval lies inside `--matters`. That is a finding |
| misleading, not shown | A trap explains it. Don't report the number |

- `turns-round`: inside groups the effect points the other way. Which number is right depends on what came first; draw it: [cause](cause.md).
- `rows-not-independent`: 100 rows of one person are one person. The numbers are already worked out per person.
- `back-to-the-middle`: rows picked for being extreme move back by themselves. Compare with rows picked the same way and left alone.
- `both-drift`: two things that both follow time. Compare their changes.

## Before a model

`D leak train.csv --test test.csv --target y --time <moment of prediction>`, or `D leak all.csv --split part --target y`. It finds rows and near copies on both sides, shared people, a training set from after the exam, columns that tell the target alone, dates later than the prediction, and labels in sorted order. Then judge each remaining column by one question: is it known at the moment of prediction?
