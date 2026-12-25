"""The backtest. Weights decided at a close are traded at the next bar's open, and every trade pays.

Per bar: the old position earns the gap from the last close to this open; the trade to the new weights pays fee, half spread, slippage
and square-root impact; the new position earns open to close. Weights drift with prices, so keeping a weight constant costs trades too.
"""
from dataclasses import asdict, dataclass, replace

import numpy as np

from .data import bars_per_year
from .stats import drawdown, moments, sharpe


@dataclass(frozen=True)
class Costs:
    fee: float = 1.0          # all in basis points of what is traded
    half_spread: float = 2.0
    slippage: float = 1.0
    impact: float = 1.0       # Y in: cost = Y * daily volatility * sqrt(order / daily volume)
    borrow: float = 1.0       # percent a year on what is short
    financing: float = 6.0    # percent a year on what is long beyond the capital
    delist: float = -0.3      # what a held position loses when its prices end for good (Shumway 1997 found -30% for US shares)

    def times(self, k):
        return replace(self, fee=self.fee * k, half_spread=self.half_spread * k, slippage=self.slippage * k, impact=self.impact * k)

    def text(self):
        return f"fee {self.fee:g} + half spread {self.half_spread:g} + slippage {self.slippage:g} bp a trade, impact {self.impact:g}, borrow {self.borrow:g}%, financing {self.financing:g}% a year"


CRYPTO = Costs(fee=10, half_spread=1, slippage=2, borrow=8, financing=10, delist=-0.5)
SHARES = Costs()


def default_costs(meta):
    return CRYPTO if meta.get("source") in ("binance", "coinbase") else SHARES


def backtest(d, W, costs, capital=100_000.0, delay=0):
    C0, O0 = d.close.to_numpy(float), d.open.to_numpy(float)
    T, N = C0.shape
    live = np.isfinite(C0) & np.isfinite(O0) & (C0 > 0) & (O0 > 0)
    C = d.close.where(d.close > 0).ffill().to_numpy(float)
    O = np.where(live, O0, C)
    prev = np.vstack([np.full(N, np.nan), C[:-1]])
    with np.errstate(all="ignore"):
        gap = np.nan_to_num(O / prev - 1, nan=0.0, posinf=0.0)
        day = np.nan_to_num(C / O - 1, nan=0.0, posinf=0.0)
    lag = 1 + delay
    S = np.zeros((T, N)); S[lag:] = W[:-lag]
    seen = np.maximum.accumulate(live, 0)
    S = np.where(seen, S, 0.0)
    # On a bar where a symbol doesn't trade its position stays.
    if (~live & seen).any():
        at = np.maximum.accumulate(np.where(live, np.arange(T)[:, None], 0), 0)
        S = np.where(live, S, np.take_along_axis(S, at, 0))
    # Prices that end for good: the position is lost in part and gone.
    end = T - 1 - live[::-1].argmax(0); vanished = 0
    for j in np.where(live.any(0) & (end < T - 2))[0]:
        e = end[j] + 1
        if abs(S[e - 1, j]) > 1e-9:
            gap[e, j] = costs.delist if S[e - 1, j] > 0 else 0.0  # a short gets nothing for it: careful both ways
            vanished += 1
        S[e:, j] = 0.0
    P2 = (S * day).sum(1)
    after = S * (1 + day) / np.maximum(1 + P2, 1e-9)[:, None]
    held = np.vstack([np.zeros(N), after[:-1]])
    P1 = (held * gap).sum(1)
    drift = held * (1 + gap) / np.maximum(1 + P1, 1e-9)[:, None]
    trade = np.abs(S - drift) * live
    bp = 1e-4
    fee, spread, slip = trade.sum(1) * costs.fee * bp, trade.sum(1) * costs.half_spread * bp, trade.sum(1) * costs.slippage * bp
    bpy = bars_per_year(d.index)
    days = max(1, len(d.index.normalize().unique())); per_day = max(1.0, T / days)
    impact, part, no_volume = np.zeros(T), np.zeros(T), True
    if d.has("volume") and costs.impact > 0:
        dollars = (d.volume * d.close).rolling(max(5, int(20 * per_day)), min_periods=5).mean().shift(1).to_numpy(float) * per_day
        vol = d.close.pct_change(fill_method=None).rolling(max(20, int(20 * per_day)), min_periods=10).std().shift(1).to_numpy(float) * np.sqrt(per_day)
        ok = np.isfinite(dollars) & (dollars > 0) & np.isfinite(vol)
        no_volume = not ok.any()
        share = np.where(ok, trade * capital / np.where(ok, dollars, 1), 0.0)
        impact = (trade * costs.impact * np.where(ok, vol, 0) * np.sqrt(share)).sum(1)
        part = share.max(1)
    year = np.concatenate([[1 / bpy], np.diff(d.index.asi8) / _unit(d.index) / (365.25 * 86400)])
    carry = np.clip(-S, 0, None).sum(1) * costs.borrow / 100 * year + np.clip(np.clip(S, 0, None).sum(1) - 1, 0, None) * costs.financing / 100 * year
    if d.has("funding"):
        carry = carry + (S * np.nan_to_num(d.funding.to_numpy(float))).sum(1)
    gross = (1 + P1) * (1 + P2) - 1
    cost = fee + spread + slip + impact + carry
    net = (1 + P1) * (1 - fee - spread - slip - impact) * (1 + P2) - 1 - carry
    dead = np.where(np.cumprod(1 + np.maximum(net, -1)) <= 1e-9)[0]
    if len(dead):
        net = net.copy(); net[dead[0]] = -1.0; net[dead[0] + 1:] = 0.0
    nxt = np.vstack([O[1:], C[-1:]])
    with np.errstate(all="ignore"):
        oo = np.nan_to_num(nxt / O - 1, nan=0.0, posinf=0.0)
    sign = np.sign(np.round(S, 9))
    bets = int(((sign != np.vstack([np.zeros(N), sign[:-1]])) & (sign != 0)).sum())
    return {"net": net, "gross": gross, "cost": cost, "turnover": trade.sum(1), "S": S, "oo": oo, "bpy": bpy, "ruined": bool(len(dead)), "vanished": vanished, "bets": bets, "no_volume": bool(no_volume),
            "participation": float(np.max(part)) if T else 0.0, "parts": {"fee": fee.sum(), "spread": spread.sum(), "slippage": slip.sum(), "impact": impact.sum(), "carry": carry.sum()}}


def _unit(index):
    return {"s": 1, "ms": 1e3, "us": 1e6, "ns": 1e9}[index.unit]


def metrics(r, bpy, extra=None):
    r = np.asarray(r, float); T = len(r); years = T / bpy; total = float(np.prod(1 + r) - 1)
    sk, ku = moments(r); dd = drawdown(r)
    m = {"sharpe": sharpe(r) * np.sqrt(bpy), "cagr": float((1 + total) ** (1 / years) - 1) if total > -1 and years > 0 else -1.0, "total": total, "vol": float(r.std(ddof=1) * np.sqrt(bpy)),
         "max_drawdown": float(dd.min()), "skew": sk, "kurtosis": ku, "bars": T, "years": years, "hit": float((r[r != 0] > 0).mean()) if (r != 0).any() else 0.0}
    if extra:
        S = extra["S"]
        m |= {"turnover": float(extra["turnover"].sum() / years), "cost_drag": float(extra["cost"].sum() / years), "gross_sharpe": sharpe(extra["gross"]) * np.sqrt(bpy), "gross_exposure": float(np.abs(S).sum(1).mean()),
              "net_exposure": float(S.sum(1).mean()), "bets": extra["bets"], "in_market": float((np.abs(S).sum(1) > 1e-9).mean()), "max_participation": extra["participation"]}
    return m


def benchmark(d, which="equal"):
    """Close to close, without costs. equal: the same amount in each symbol that trades that bar."""
    r = d.close.pct_change(fill_method=None)
    if which in d.symbols:
        return r[which].fillna(0).to_numpy(float)
    return r.mean(axis=1).fillna(0).to_numpy(float)


def capacity(d, W, costs, sizes=(1e4, 1e5, 1e6, 1e7, 1e8, 1e9, 1e10)):
    """What is left at each size. The dollars a year peak where more money no longer helps."""
    rows = []
    for c in sizes:
        x = backtest(d, W, costs, c); m = metrics(x["net"], x["bpy"])
        rows.append({"capital": c, "sharpe": m["sharpe"], "cagr": m["cagr"], "dollars": float(x["net"].mean() * x["bpy"] * c), "participation": x["participation"], "no_volume": x["no_volume"]})
    first = rows[0]["sharpe"]
    half = next((r["capital"] for r in rows if r["sharpe"] < first / 2), None)
    return {"rows": rows, "halves_at": half, "best_dollars_at": max(rows, key=lambda r: r["dollars"])["capital"] if max(r["dollars"] for r in rows) > 0 else None, "measured": not rows[0]["no_volume"]}


__all__ = ["Costs", "CRYPTO", "SHARES", "asdict", "backtest", "benchmark", "capacity", "default_costs", "metrics"]
