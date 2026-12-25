# Forecast a CSV of values over time

`uv run --locked --script <skill folder>/series.py run sales.csv --horizon 30 --save "Daily sales" --out forecast.json --csv forecast.csv`

Needs [uv](https://docs.astral.sh/uv/); the first run downloads about 70 MB. One row for each time, dates as 2027-01-31, plain numbers. A row that is missing and one that is zero are different things: write the zeros.

What it does:
1. Finds the rhythm (hours, days, workdays, weeks, months, quarters, years) and the usual season. Change it with `--season`, or 1 for none.
2. From many moments in the past it forecasts what came next, with the last value, last season's values, drift, ETS, ARIMA, Theta and a linear model.
3. The first third of those moments picks a model. The others judge it. It has to beat the better plain baseline beyond chance, **or the baseline is used**. A tie goes to the baseline.
4. The range comes from the errors made in that test (conformal), and is checked on the latest moments. `Range check` says what share really fell inside.

How to read it:
- "baseline" is a real result: nothing in the past values helps more than that. Look for outside causes instead of a cleverer model.
- `too narrow`: something changed lately. Tell the user that the range is too small; use less history, or a higher `--level`.
- Exit code 2: too little history. It says how much is needed.
- It knows only the past values. A price change, a holiday or a launch ahead isn't in it. Say so, and adjust in a question of the book.
- `--floor 0` for things that can't be negative.

`--evidence <project>` writes what a team's check wants: the result with the hash of the CSV. When the CSV changes, run it again.
To get a score later, keep one value as a question: `ask --type number`, with the range as `--quantiles`.
