# Report

A number only goes in when a command gives it:

`D finding add --say "Orders bring {value} EUR on average" -- ask orders.csv --sql "SELECT avg(amount) FROM orders"`
`D finding add --say "The new page brings {value} more ({low} to {high})" -- ab tests.csv --variant v --metric spend --unit user_id`

- After `--` comes any `ask`, `test`, `ab`, `cause`, `leak` or `contract check`. Quote the SQL as usual.
- A sentence with another number in it than the one worked out is refused.
- Trust is set by rules: health of the data, warnings, design. **strong**: counted on healthy data, or an experiment that holds. **fair**: usable, with the reason beside it. **weak**: chance or bad data isn't ruled out. **not supported**: don't say it.
- `--rejected` keeps an idea that didn't hold. A report that shows what was tried is worth more.
- In a project: `--evidence <project>` writes the proof to `mnm-evidence/data-detective/`. Put `[dd:<id>]` right after the number in the text. The team's check then compares text, proof and data, and works the numbers out again.

`D chart orders.csv --kind bar --title "Average order by country" --unit EUR --sql "SELECT country, avg(amount), avg(amount) - 1.96*stddev(amount)/sqrt(count(*)), avg(amount) + 1.96*stddev(amount)/sqrt(count(*)) FROM orders GROUP BY 1 ORDER BY 2 DESC" --out orders.svg`
Kinds: `bar` (name, number), `line` (time, number), `dots` (two numbers), `hist` (one number). Columns 3 and 4 are low and high. Bars start at zero, gaps stay gaps, the number of rows is written below.

`D report build --title "Spring sales" --out report.html --charts orders.svg` (or `.md`). It refuses findings whose data changed. `D rederive` shows which numbers don't come out any more.

How to write it: the answer in the first sentence. Then size and interval, what it rests on, what could make it wrong, what to do next. Link or cause: choose the word on purpose. Say what is missing from the data.
