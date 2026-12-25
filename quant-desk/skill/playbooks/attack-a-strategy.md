# Attack a strategy

Be the one who wants it to fail. Go down the list; stop at the first thing that kills it, and say so plainly.

1. **When was it known?** For each input: the moment it became public, against the moment of the trade. Closing prices are known after the close. Company figures come weeks after the quarter, economic figures get revised: `asof`. Rebuild the signal as a file for `backtest`; the truncation test finds look-ahead in the code, not in the data you were given.
2. **What is missing in the data?** Dead symbols, delisted shares, failed exchanges, days without trading. `data check`. Ask how the symbols were picked, and when.
3. **How many tries?** Ask for all of them, also those in a notebook, a chat or someone's head. Put them in: `judge --also-tried 150`. A best-of-many without the number is worth nothing.
4. **Costs.** Look at "breaks even at N bp" in `judge` and compare with what this market really costs this user: fee tier, spread at that hour, borrow for shorts, funding. Under twice the real costs is thin.
5. **Could it be filled?** `backtest --capacity`. A limit order that "always fills" at the best price is a leak: it fills when you're wrong. Prices at the open or close of thin symbols aren't yours.
6. **Is it just the market?** `autopsy`, for US shares with `--factors french`. Short options, carry and "buy the dip" hide the market in the tails: compare its worst days with the market's worst days.
7. **A few days?** `autopsy` lists the best days. Look up what happened. Could you have been in it, with that size?
8. **Peak or plateau?** The neighbours in `judge`, and the whole table of `sweep`.
9. **One time only?** Equal periods and regimes in `judge`. An edge from 2017 that ended in 2021 is history.
10. **Too good?** On daily bars a Sharpe above 3 after costs is a bug until proven otherwise. Look for: a leak in the data itself, prices of two venues at different hours, bid and ask bounce taken for reversal, stale prices that "predict" fresh ones.

**Say it like this**: "It fails at step 4: it breaks even at 9 bp and you pay 14." Not: "costs may be a concern". If it survives everything, say what you could not test.
