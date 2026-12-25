# Options

**Price or volatility?** `option price ... --vol 0.3` gives the price; `--price 5.2` gives the implied volatility. The volatility is the whole opinion. Set it beside what the asset really did (`size vol <data>` shows it) and beside its neighbours on the surface.

**Which model**
- European, on a share or index: the default, with `--div` as yearly yield.
- On a future: `--future`, and the spot is the futures price (Black-76).
- American: `--american`. Early exercise matters for puts with high rates and for calls just before a dividend. A yield only approximates single dividends; with a big one before expiry the result is off, so say so.
- Rates and yield are continuous, as fractions. Time is in years: calendar days / 365.

**The second method** is always printed: Monte Carlo with its error. If they disagree the command says so and exits with 1.

**Before you use a table of quotes**: `option surface quotes.csv --spot`. Columns: kind, strike, T, bid, ask. It counts only what can be dealt: buying at ask, selling at bid. Breaks nearly always mean quotes taken at different times, or a strike nobody trades. Drop those before you fit or compare anything. With `--american` it leaves out parity and calendars, which don't hold exactly there. For parity and calendars `--rate` and `--div` must be right; a wrong dividend looks like an arbitrage in all strikes at once.

**Greeks**: vega for 1 point of volatility, theta for a calendar day, rho for 1 point of rate, each for one unit of the asset. Multiply by the contract size (often 100).

**Selling options** earns small sums often and loses big ones seldom, so its Sharpe ratio flatters. Ask for: the loss if the asset moves 20% overnight, the margin at that moment, and the worst week in history on today's position (`risk stress`). A backtest without a crash in it says nothing.

The backtester here trades shares, coins and currencies, not options. An options strategy has to come in as its own daily prices or returns (`data import`); the judge then works as usual, but it can't check how those prices were made.
