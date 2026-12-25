# How often it is wrong, and what it can't see

**Planted cases**: made-up markets where the truth is known, 200 of each, 10 years of daily bars with fat tails and calm and wild spells. Repeat it: `planted --rounds 200 --seed 1000` (about 10 minutes).

| The truth | Real edge | Unproven | Luck | Broken |
| :--- | ---: | ---: | ---: | ---: |
| Noise, a single try | **2%** | 21% | 20% | 58% |
| Noise, the best of 200 averages | 0% | 6% | 94% | 0% |
| Noise, the best of 200 columns | 0% | 1% | 99% | 0% |
| Look-ahead, four kinds | 0% | 0% | 0% | 100% |
| Costs eat it | 0% | 0% | 0% | 100% |
| Only the market | 0% | 100% | 0% | 0% |
| Real, true Sharpe 1.0 | 84% | 14% | 2% | 0% |
| Real, true Sharpe 1.5 | 99% | 0% | 0% | 0% |
| Real, true Sharpe 2.0 or 3.0 | 100% | 0% | 0% | 0% |
| One real among 200 tries, Sharpe 1.5 | 72% | 17% | 11% | 0% |
| One real among 200 tries, Sharpe 2.5 | 98% | 2% | 0% | 0% |

Read it so: a "real edge" can still be nothing, more so when few ideas are any good. If 1 idea in 50 is real, even a 2% error makes about half of the "real" ones false. A real edge is sometimes called luck, mostly when it was found among many tries. Real markets are worse than these: they change, and the edge here stayed the same for ten years. With 3 years instead of 10, expect far more "unproven".

**The edge alarm on paper**, 1000 made-up runs each, alarm within 1 / 2 / 3 years:

| Promised Sharpe | Healthy (false alarm) | Edge gone | Edge turned round |
| ---: | ---: | ---: | ---: |
| 1.0 | 0 / 0 / 0% | 0 / 4 / 15% | 1 / 32 / 74% |
| 1.5 | 0 / 1 / 3% | 7 / 39 / 65% | 42 / 95 / 99% |
| 2.0 | 1 / 4 / 7% | 31 / 76 / 91% | 92 / 100 / 100% |
| 3.0 | 4 / 10 / 15% | 80 / 99 / 100% | 100 / 100 / 100% |

So for a weak edge the alarm comes late. That is arithmetic, not laziness: use the drawdown limit too.

**What the judge can't see**
- Look-ahead that sits in the data: restated figures, an index list of today, a column computed with hindsight. The test removes later bars; it can't know when a number was published. Use `asof`.
- With too many bars to hide the future at each one, it checks thousands of random cuts instead. Output says which. A leak in single rare bars could slip through then.
- Tries nobody told it about. `--also-tried`.
- Whether you would have been filled. It trades at the next open plus fee, spread, slippage and a square-root impact. No order book, no queue, no partial fills, no taxes. Default costs are guesses for a small account: put in your own with `--fee`, `--half-spread`, `--slippage`, `--borrow`.
- Knowledge of history in your own head, or an AI's. Any model that has read about 2020 "discovers" what worked in 2020. Only data from after the idea is free of that.
- It guards against mistakes, not against a strategy written to deceive it.

**Where it departs from the literature**
- Deflated Sharpe: the spread of the tries counts only up to the error of measuring a worthless one. The published formula takes all of it, and calls a good strategy luck when the other tries were very different, such as long against short. Both numbers are printed.
- The error of the Sharpe is widened when returns hang together over time.
- Overfitting (PBO) condemns only when the chosen settings also lose money outside: on a plateau their ranks are chance.

**Data**: Yahoo and Binance are used through public pages without a contract; they can change or be wrong. Yahoo has no dead shares. SEC data starts around 2009. Nothing here is advice.
