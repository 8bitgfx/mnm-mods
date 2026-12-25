# A/B tests

**Before**: `D power --base 0.05 --change 0.01 --per-day 2000` (shares) or `--change 2 --sd 15` (means). Write down the metric, the smallest change worth having, the number of rows and the last day. Whole weeks.

**After**: `D ab results.csv --variant variant --metric revenue --unit user_id --pre revenue_before --matters 0.5`

1. **SPLIT** comes first. If the groups don't have the sizes they were meant to have (`--expected 50/50`), somebody is missing on one side. The experiment is broken, and no number from it counts, however good it looks. Look at redirects, bots, logging, crashes.
2. `--unit` is what was drawn by lot. Rows are added up for each (`--per avg` or `max` for others), and units that saw both variants are left out and counted.
3. `--pre` takes noise away with what was known before the start (CUPED). It must be measured before, or it hides part of the effect.
4. Read the interval, not only the verdict. "0.2 to 1.9 EUR" is the answer; "significant" isn't.

**Looking early**: with a fixed end look once. If it must be watched, use `--running` from the first day on: its p allows for looking every day, and pays for it with less power. Looking daily at the usual p (20 looks) finds an "effect" in one of four experiments that have none.

**Several metrics or segments**: each is a try and is counted. Choose one that decides; the others explain.

**Not an A/B test**: this week against last week, users who chose the new version, one city against another. That is `D test` without `--experiment`, or [cause](cause.md).

More than two variants: two at a time, `--where "variant IN ('control', 'b')"`.
