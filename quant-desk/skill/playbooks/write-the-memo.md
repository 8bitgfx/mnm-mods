# Write the memo

One page. The user decides on it, so the answer comes first and nothing is hidden at the end.

```
# <Strategy>: <do it on paper | don't | not yet>

**Verdict of the judge:** <real edge / unproven / luck / broken>. <The first reason, word for word.>

**The idea:** <one sentence: what it buys and sells, and who loses the money to us>

| | |
| :--- | :--- |
| Sharpe after costs, 90% range | 1.1 (0.4 to 1.8) |
| Tries on this data | 38; the best of so many worthless ones shows 0.9 |
| Beyond the market | 6% a year, t = 2.3, beta 0.2 |
| Worst drawdown | -14%, expect about -20% |
| Breaks even at | 31 bp a trade; we pay about 13 |
| Size | up to 200,000; the Sharpe halves at 5 million |

**Where the profit came from:** <the autopsy in one sentence>
**What speaks against it:** <the three strongest points, the worst first>
**What we could not test:** <survivors, fills, borrow, a crisis like ...>
**Size and limits:** <x% of the capital because ...; stop when ...>
**What would change our mind:** <a number and a date>
**To repeat it:** <the exact command>, data <name>, <from> to <to>
```

- All numbers come from the last `judge` run (`--json` gives them). None from memory, none rounded up.
- "Unproven" goes in the first line, not in the footnotes. Never write "promising", "robust" or "strong results" in its place.
- No advice to put in real money. The most a memo recommends is paper trading; the rest is the user's decision.
- If it is dead, write three lines: the idea, what killed it, what it taught. `kill` keeps them.
