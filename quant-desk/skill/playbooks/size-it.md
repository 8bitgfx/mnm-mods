# Size it

Only for a strategy that was judged. An unproven one gets paper money.

1. `size kelly run:<strategy>`. "At most" is the smallest of half Kelly, Kelly pulled down for how unsure the average is, and the size that still grows in 90% of the resamples. It is a ceiling, not a goal.
2. `size vol run:<strategy> --target 0.10`: the size for the volatility the user can live with. Ask them in money: "Would you keep going after losing 12,000 of 100,000?" A strategy's bad drawdown is often 2 to 3 times its yearly volatility over some years.
3. `risk ruin run:<strategy> --size <x> --loss 0.3 --accept 0.05`. Too big? Halve.
4. Take the **smallest** of these.
5. Capacity: stay under a tenth of the size where `judge` says the Sharpe halves.

**Several strategies**: `size parity` (each the same risk) is a hard one to beat. `size minvar --most-each 0.3` when they are alike. Never optimise for the past return: that is the least certain number you have. Correlations rise in a crisis, so check the sum with `risk stress` and `risk shock`.

**Limits before the first trade**: `limits --max-drawdown 0.15 --max-gross 1.5 --max-position 0.3 --max-day-loss 0.03`. The dashboard warns. Write down beforehand what happens when one is hit: cut to half, or stop and judge again.

**Bets**: `size bet --chance --odds --error`. The error is your honest doubt about the chance. If one error lower has no edge, don't bet.

Say to the user: these numbers resample the past. What never happened in it isn't counted.
