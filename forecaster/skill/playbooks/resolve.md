# Resolve what is due

`list --due` shows what needs an answer. The dashboard warns as well.

1. `show Q3`: read the rules again, not only the question. The rules decide, even when they feel unfair now.
2. Open the source that the question names, today. Search results and memory are no source.
3. `resolve Q3 --answer yes --source "<page>" --saw "<its words>" --by <who> --known 2027-01-20`
   `--known`: the day the answer was out. Forecasts made after it don't count.
   Answers: `yes`, `no`, an option, a number, a date, `after` (a date question that hadn't happened by its close), `void`.
4. The answer is certain before its day: add `--early` and `--known`.
5. The source is silent: use what the question says under "Otherwise". Really unclear: ask the user, and write "the user said: ..." under `--saw`. Never pick the likelier one.
6. `void` is for questions that broke (a wrong premise, a thing that no longer exists), never for ones that went badly.
7. A wrong answer is corrected with `--correct "<why>"`. The old one stays in the book.

Best is somebody who didn't forecast on it. If a forecaster resolves, the book notes it.

Then look at `score`. One result says nothing about skill, so don't rewrite your method after one. Look for the reason only in big surprises: was the base rate wrong, was news missed, or was it simply the 10% that happens?
