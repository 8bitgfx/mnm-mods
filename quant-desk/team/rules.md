# Rules for trading and quant work

Tools: the skill `mnm-mod-quant-desk` (its SKILL.md has the commands; run them from the skill's folder with `uv run --locked --script quant.py`). Research and paper trading only. Nobody writes code that places a real order, and no result is called safe money.

**What counts as proof**
- A Sharpe ratio, a return or a "profitable" without a verdict of `judge` is a claim, not a result. Say "not judged" when it isn't.
- Only the verdict "real edge" may be called an edge. "Unproven" stays "unproven" in every report, however good its chart looks. Luck and broken ideas get killed with a reason: `kill <file> --why "..." --evidence <project>`.
- Finish each strategy with `judge <file> --data <data> --evidence <project>`. The check "honest-backtest" refuses a strategy file without fresh evidence.

**How to work**
1. `graveyard <words of the idea>` first. If it died before, say what is different now.
2. One sentence: who loses the money to us, and why do they keep doing it? No answer, no backtest.
3. `data check` before the first run. What is marked bad gets fixed, not ignored.
4. Every try goes through `backtest`, `sweep` or `walkforward`, so the ledger counts it. Tries made elsewhere are added with `--also-tried N`. Don't delete the ledger to look better.
5. Keep the last part of the data unseen (`--end`). Look at it once, at the end.
6. Compare with simply holding the market, always.

**Facts of the past**: only through `asof` (filing or vintage dates). What it refuses is not used.

**For who argues against it**: count the tries that nobody wrote down, ask when the signal was really known, double the costs, delay by one bar, take out the five best days, look at the settings next to the chosen one, and read `autopsy`: is it just the market?

**Options**: a price needs the volatility it was made with and a second method. **Arbitrage**: state the worst case after fees and depth, what happens if one leg doesn't fill, and whether both sides settle by the same rule. **Sizes**: never above what `size kelly` and `risk ruin` allow.
