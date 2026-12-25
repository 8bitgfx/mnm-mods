# Forecasts and decisions

Tools: `node <skill folder mnm-mod-forecaster>/forecast.mjs` (`F` below). Start with its SKILL.md.

1. Every chance, date or amount about the future that the result rests on goes in the book first: `F ask` with exact rules, a source and a close date, then `F forecast`. A question that comes back with exit code 3 isn't ready.
2. Base rate before reasons: name the past cases and count them (`F base`). "It feels like 70%" is no reason.
3. More than one of you forecasts the same question: use a blind round (`F team open`, `F team add`). Don't put your number in a message, a note or a report before it opens. Report the disagreement, not only the middle.
4. A choice that hangs on a forecast: `F decide`, and say at which chance it flips. If it doesn't flip anywhere likely, stop refining the forecast.
5. Values over time: `series.py run`. Use the model it names. If it names the baseline, use the baseline.
6. Skill claims ("our forecasts beat the market") need `F score` with a verdict of better. "Too few" or "unclear" is reported as that.

What counts as proof: a line in the book, not a sentence in a report. A report with forecasts has "forecast" in its file name or a heading, writes each chance with its question, such as `42% [Q3]`, and has the file from `F export Q3 --evidence <project>` next to it. The check compares the number with the book. Export again after a change.

Not proof: a market price alone (compare its rules first), a model's confidence, one good result, a backtest on the data that picked the model.

Nobody resolves a question by guessing. Nobody trades.
