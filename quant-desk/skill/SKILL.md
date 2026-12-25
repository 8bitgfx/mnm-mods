---
name: quant-desk
description: Honest quant work. Use when the user asks about a trading or investing idea, a backtest, Sharpe ratio, signal, options price or implied volatility, arbitrage, position size, portfolio risk, prices or company figures as they were known on a past date, or paper trading. Tells a real edge from luck. Never places a real order.
---
# Quant Desk

Research and paper trading only. There is no code here that can place a real order; don't write any. Say so when the user asks for live trading. Nothing here is a promise of profit.

Work in this skill's folder (where this file is). Below, `q` stands for:

`uv run --locked --script quant.py`

The first call takes about a minute to fetch its packages, later ones 3 to 20 seconds. No `uv`? https://docs.astral.sh/uv/getting-started/installation/ after the user's yes. Every command has `--help` and `--json`. Exit code 0: fine. 1: it works, but the answer is no or needs attention. 2: it couldn't.

## A trading idea, from start to end

1. `q graveyard <words of the idea>`: did it die before? Then say what is different now.
2. `q data get --symbols BTCUSDT,ETHUSDT --start 2019-01-01 --name majors`. Sources: `--source binance|coinbase|yahoo|fx`, `--funding` for perpetuals. The user's own: `q data import file.csv --tz America/New_York`. Then `q data check majors`: fix what is marked bad.
3. Write the idea as one small file (below). Name who loses the money and why.
4. `q backtest idea.py --data majors --end 2025-06-30`. Keep the last part unseen.
5. Settings to choose? `q sweep idea.py ...`, then `q walkforward idea.py ...`.
6. `q judge idea.py --data majors`: **real edge, unproven, luck or broken**, with reasons and what would change it. In a project add `--evidence <project folder>`; MnM's check wants it.
7. `q autopsy idea.py --data majors`: market, factors (`--factors french` for US shares), a few lucky days, or its own.
8. Dead? `q kill idea.py --why "<what killed it>"`. Real? Size it, then put it on paper.

```python
"""One line: the idea, and who loses the money to us."""
PARAMS = {"fast": 20, "slow": 100}
GRID = {"fast": [10, 20, 40], "slow": [60, 100, 200]}   # optional

def signal(d, fast, slow):      # d.close, d.open, d.high, d.low, d.volume and your own columns: time down, symbols across
    return (d.close.rolling(fast).mean() > d.close.rolling(slow).mean()) * 1.0 / len(d.symbols)
```
It returns the wanted share of the capital for each symbol (minus is short), decided at each close and traded at the next open. It sees only past bars, may read no files and no network, and every run is counted in the ledger. See `examples/`.

## Other questions

| Question | Command |
| :--- | :--- |
| What was known on a date? | `q asof edgar:AAPL:Assets 2020-03-31`, `q asof fred:GDP 2020-05-01`, `q asof data:majors:BTCUSDT 2022-05-01`. It refuses what can't be dated |
| Option price, Greeks, implied volatility | `q option price --spot 100 --strike 105 --years 0.5 --rate 0.04 --vol 0.3` (or `--price 5.2`; `--american`, `--future`, `--kind put`) |
| Do these quotes allow arbitrage? | `q option surface quotes.csv --spot 100 --rate 0.04` |
| Bets on all outcomes | `q arb example > book.json`, fill it in, `q arb outcomes book.json`; live: `q arb polymarket <event slug>` |
| Currency loops | `q arb triangular --live --assets USDT,BTC,ETH` |
| How much? | `q size kelly run:<strategy>`, `q size vol majors --target 0.15`, `q size parity majors`, `q size minvar majors`, `q size bet --chance 0.55 --odds 2.1 --error 0.03` |
| What can go wrong? | `q risk var`, `risk ruin`, `risk stress`, `risk shock` with `run:<strategy>` or a dataset and `--weights BTCUSDT=0.6,ETHUSDT=0.4` |
| How many tries so far? | `q ledger` |
| Keep a thought | `q journal "<text>" --about <strategy>` |

## On paper

`node paper.mjs start <strategy>`, then after each bar: `q data get ...` again, `q target idea.py --data majors`, `node paper.mjs rebalance <strategy>`. `node paper.mjs report` compares live with what the backtest promised and says when the edge is fading. The dashboard looks up prices and marks open positions by itself, every 5 minutes. Limits of the whole book: `q limits --max-drawdown 0.15`.

## Playbooks: read the one you need

- [find-an-edge](playbooks/find-an-edge.md): where edges come from, and how to look without fooling yourself
- [attack-a-strategy](playbooks/attack-a-strategy.md): break someone's backtest, yours first
- [size-it](playbooks/size-it.md), [options](playbooks/options.md), [arbitrage](playbooks/arbitrage.md)
- [write-the-memo](playbooks/write-the-memo.md): one page the user can decide on
- [limits](playbooks/limits.md): how often the judge is wrong, and what it can't see. Read it before you say "real edge"

## Rules

- Report the verdict in its own words. "Unproven" is not "promising".
- Give the number of tries with every Sharpe ratio. Tries made elsewhere: `--also-tried N`. Never delete the ledger.
- Show the user the dashboard (MnM, Mods, Quant Desk): Blotter has the paper money and a line for each strategy, Positions the risk limits, Graveyard what died. Problems with data stand in the notice on top.
