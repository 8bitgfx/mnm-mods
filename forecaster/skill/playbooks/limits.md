# What this can and can't show

Measured with made-up forecasters whose true quality is known (`test/simulate.mjs` in the mod's folder, 1000 records each).

| Verdict of `score` | 20 resolved | 40 | 80 | 160 |
| :--- | ---: | ---: | ---: | ---: |
| No real skill, still called better or worse (should be 5%) | 6.5% | 5.5% | 5.1% | 4.5% |
| Perfect forecaster called better than the base rate | 29% | 49% | 75% | 95% |
| Good but noisy forecaster called better | 17% | 23% | 36% | 58% |
| Calibrated forecaster called off | too few | 5.9% | 5.4% | 4.9% |
| Far too sure (says 97% for 80%), caught | too few | 74% | 95% | 100% |
| Somewhat too sure (says 89% for 80%), caught | too few | 22% | 30% | 53% |

So: "unclear" is the normal answer for the first hundred questions, also for good forecasters.

**The correction** (`recalibrate`), 400 records each, tried on new questions. At 80 resolved: far too sure: given in 91%, never made it worse. Calibrated: given by mistake in 5%, cost 0.0014 in log score on average. At 160: 99% and 4%. Under 40 it always refuses.

**The warning that calibration slips** looks at the last 40 again after each answer: 7% of steady forecasters were accused at some point in 100 more questions; 71% of those that turned far too sure were found within 60.

**Unclear questions** (`ask`): on 307 live Polymarket questions 3 were sent back, one of them no question at all; 20 of 20 fresh loose ones were sent back, all with rules that name nothing to look up. An earlier set of 20 with other loose words had 9 of 20 caught, before that rule existed. It reads words, not meaning: a well-worded question with a hole in it passes. On markets named as statements ("Judge: 425+ home runs") it asks for a question.

**Time series**, 80% range, 40 made-up series of each kind: 

| | A model used instead of the baseline | New values inside the range |
| :--- | ---: | ---: |
| Random walk (the baseline is right) | 2% | 85% |
| Random walk, heavy tails | 5% | 70% |
| Weekly pattern and noise | 100% | 84% |
| Trend and season | 100% | 80% |

With 40 series these shares swing by about 4 points either way. For the two random walks 4000 series were run a second way: 80.5% and 80.8%.
On real CO2 data the range covered 70% in its check. Sudden breaks, holidays and outside causes are not seen. Errors must go on as they were.

## What no number here can fix
- **The book proves order, not honesty.** Changed, removed or inserted lines are seen. A book rewritten from the start isn't, unless you kept a head hash elsewhere (`verify`, then `--head`). The times are this computer's clock. Names are what the writer typed.
- **Sealed numbers** are hidden from accidents, not from somebody who opens the file on purpose.
- **Which questions you ask** shapes the score. Easy ones give low Brier scores; look at the gain over the baseline instead. Without `--base` the baseline is how often such questions ended in yes before, and that is weak at first.
- **Questions that move together** count as one only when they share a `--group`. Without it, ten bets on one event look like ten proofs.
- **Looking many times**: slicing by topic until something is "better" will find something. The list of forecasters is corrected for its length, your own slicing isn't.
- Quantile loss is taken at 10, 50 and 90%. That is close to the CRPS, not the same.
- Models may know the answer already when the event lies before the end of their training. Ask about the future.
- **Markets**: Polymarket and Manifold can be searched, Kalshi only by link. PredictIt refuses programs and Metaculus shows its community number only with a key, so neither is read. Manifold is play money.
- **The team's check** reads "42% chance [Q3]" in reports. It can't find a forecast that is written without a number, and can't stop faked files. Write quarters as "Q1 2027", never as [Q1].
