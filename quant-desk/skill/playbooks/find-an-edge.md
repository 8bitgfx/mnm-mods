# Find an edge

An edge is somebody else's reason to trade at a bad price. Start there, not with indicators.

**Places where someone pays you**
| Who pays | Why they keep doing it | How it shows | What kills it |
| :--- | :--- | :--- | :--- |
| Hedgers, forced sellers | They must: margin calls, index changes, fund outflows, month end | Price overshoots, then comes back in days | Your loss while it goes further |
| People in a hurry | They pay for speed | Short reversals, wide spreads | Costs. Most of it is the spread itself |
| Slow believers | News and flows are digested over weeks | Trend, drift after results | Sudden turns, crowding |
| Buyers of insurance and lottery tickets | Fear and hope | Options dearer than what happens; high funding | One bad day takes years of profit |
| Leverage seekers | Can't borrow cheaply elsewhere | Perpetual funding, futures basis | Funding turns, the venue fails |

If your idea fits no row, say who the loser is. "The pattern works" is not an answer.

**Steps**
1. `graveyard <words>`. Then write the idea in one sentence, with the loser, the holding time and what would prove it wrong. Do this before you see any result: `journal "<sentence>" --about <name>`.
2. Choose the data for the question. Include symbols that died. Decide now which last stretch stays unseen (at least a fifth, `--end`).
3. The simplest version first: one rule, one or two parameters, round numbers. `backtest`.
4. Gross Sharpe (before costs) under about 0.5? Stop. No setting will save it. Gross good and net bad: hold longer, trade only on strong signals, or drop it.
5. `sweep` with a coarse GRID that covers a wide range, about 10 to 40 settings. You look for a plateau. Take its middle, never the peak.
6. `walkforward`: does choosing settings on the past work on the time after?
7. `judge` up to `--end`. Then once, and only once, on the unseen part: `judge ... --start <that date>`. If you change something after that, the unseen part is used up.
8. Write the result down, also when it is no: `kill` with the reason.

**Tests worth more than another indicator**
- The same rule, unchanged, on other symbols or another market. An edge with a reason travels.
- Does the effect grow with the cause (more forced selling, more reversal)? Sort into fifths and look for a staircase.
- Does it disappear where the reason is missing?

**Time**: a Sharpe of 1 needs about 3 years to be told from zero, 0.5 needs about 11, and more after many tries. If you have less data, more symbols with separate bets help; more bars of the same bet don't.
