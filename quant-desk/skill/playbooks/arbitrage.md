# Arbitrage

"Free of risk" is a claim about every possible case. Go through them.

**All outcomes of one event**: `arb example > book.json`, fill it in, `arb outcomes book.json --budget 1000`.
- `pays`: which outcome the contract pays on. `not`: a NO contract, which pays on everything else. Several offers of the same contract are the depth of the book.
- Fees: `stake` (share of what you pay), `curve` (rate x price x (1 - price), as Polymarket and Kalshi charge takers; look up today's rate), `winnings` (share of the profit, as betting exchanges do).
- `exhaustive: true` only when exactly one of the outcomes must happen. Otherwise "none of these" counts as a case, and then only NO contracts can carry an arbitrage.
- It returns the stakes that make the worst case as good as possible, in whole contracts, within the depth and after fees.

**Live on Polymarket**: `arb polymarket <event slug>`. Read only. It refuses events where several answers can be true at once.

**Loops through currencies**: `arb triangular --live --assets USDT,BTC,ETH,BNB --fee 0.001`, or a JSON list of quotes with `base, quote, bid, ask, bid_size, ask_size, fee`, or `bids` and `asks` as `[[price, size], ...]`. It finds loops of any length at once and says how small a price move ends it.

**Before anybody believes it**
1. Do all sides settle by the same words, the same source and the same day? Read both rule texts. Most "arbitrage" between venues is two different questions.
2. What happens on a tie, a cancelled event, a dispute?
3. Legs fill one after the other. Work out the loss when the last one is gone. Start with the leg that is hardest to fill.
4. Money is locked until it settles: 2% in ten months is less than a savings account.
5. Withdrawal limits, currency, the venue itself failing. That is the real risk you are paid for.
6. Quotes in one snapshot must be from the same second.

Report the worst case, never the average, and the time until the money is back. If nothing is found, say how far away it was.
