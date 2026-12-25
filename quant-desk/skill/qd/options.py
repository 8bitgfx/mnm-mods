"""Options: Black-Scholes-Merton, Black-76, Greeks, implied volatility, American by binomial tree, Monte Carlo as a second method, and
whether a table of quotes allows arbitrage. T in years, rates and volatility as fractions, continuous compounding."""
import math

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.stats import norm

from .util import Problem


def _need(S, K, T, vol):
    if not (S > 0 and K > 0 and T > 0 and vol > 0):
        raise Problem("price, strike, time and volatility must all be above zero")


def bsm(S, K, T, r, vol, q=0.0, kind="call"):
    """q: dividend yield. Black-76 is this with S = futures price and q = r."""
    _need(S, K, T, vol)
    s = 1 if kind == "call" else -1; sq = vol * math.sqrt(T)
    d1 = (math.log(S / K) + (r - q + vol * vol / 2) * T) / sq; d2 = d1 - sq
    return s * (S * math.exp(-q * T) * norm.cdf(s * d1) - K * math.exp(-r * T) * norm.cdf(s * d2))


def greeks(S, K, T, r, vol, q=0.0, kind="call", future=False):
    """delta, gamma per unit of price; vega per 1 point of volatility; theta per calendar day; rho per 1 point of rate."""
    _need(S, K, T, vol)
    s = 1 if kind == "call" else -1; sq = vol * math.sqrt(T); b = 0.0 if future else r - q; q = r if future else q
    d1 = (math.log(S / K) + (b + vol * vol / 2) * T) / sq; d2 = d1 - sq; dq, dr, n = math.exp(-q * T), math.exp(-r * T), norm.pdf(d1)
    price = s * (S * dq * norm.cdf(s * d1) - K * dr * norm.cdf(s * d2))
    theta = -S * dq * n * vol / (2 * math.sqrt(T)) - s * r * K * dr * norm.cdf(s * d2) + s * q * S * dq * norm.cdf(s * d1)
    rho = -T * price if future else s * K * T * dr * norm.cdf(s * d2)
    return {"price": price, "delta": s * dq * norm.cdf(s * d1), "gamma": dq * n / (S * sq), "vega": S * dq * n * math.sqrt(T) / 100, "theta": theta / 365, "rho": rho / 100,
            "vanna": -dq * n * d2 / vol / 100, "volga": S * dq * n * math.sqrt(T) * d1 * d2 / vol / 1e4, "chance_in_the_money": norm.cdf(s * d2)}


def implied(price, S, K, T, r, q=0.0, kind="call"):
    _need(S, K, T, 1)
    a, b = S * math.exp(-q * T), K * math.exp(-r * T)
    low, high = (max(0.0, a - b), a) if kind == "call" else (max(0.0, b - a), b)
    if not low < price < high:
        raise Problem(f"no volatility gives {price:g}: a {kind} here is worth between {low:.6g} and {high:.6g}. The quote is stale or an arbitrage")
    f = lambda v: bsm(S, K, T, r, v, q, kind) - price
    try:
        return brentq(f, 1e-6, 20, xtol=1e-12, rtol=1e-12)
    except ValueError:
        raise Problem("no volatility between 0 and 2000% gives that price") from None


def _tree(S, K, T, r, vol, q, kind, n, american):
    dt = T / n; u = math.exp(vol * math.sqrt(dt)); p = (math.exp((r - q) * dt) - 1 / u) / (u - 1 / u)
    if not 0 < p < 1:
        raise Problem("the tree needs more steps for this rate and volatility")
    s, disc = (1 if kind == "call" else -1), math.exp(-r * dt)
    x = S * u ** (2.0 * np.arange(n + 1) - n); v = np.maximum(s * (x - K), 0); keep = None
    for i in range(n - 1, -1, -1):
        v = disc * (p * v[1:] + (1 - p) * v[:-1])
        if american:
            x = S * u ** (2.0 * np.arange(i + 1) - i); v = np.maximum(v, s * (x - K))
    return float(v[0])


def american(S, K, T, r, vol, q=0.0, kind="put", steps=1000):
    """Binomial, two step counts averaged against the odd-even swing, with the European tree's known error taken off."""
    _need(S, K, T, vol)
    a = (_tree(S, K, T, r, vol, q, kind, steps, True) + _tree(S, K, T, r, vol, q, kind, steps + 1, True)) / 2
    e = (_tree(S, K, T, r, vol, q, kind, steps, False) + _tree(S, K, T, r, vol, q, kind, steps + 1, False)) / 2
    exact = bsm(S, K, T, r, vol, q, kind); intrinsic = max(0.0, (S - K) if kind == "call" else (K - S))
    price = max(a + exact - e, exact, intrinsic)
    return {"price": price, "european": exact, "early_exercise": price - exact, "error": abs(exact - e)}


def monte_carlo(S, K, T, r, vol, q=0.0, kind="call", paths=200_000, seed=1, american=False, steps=50):
    """The second method. European: antithetic, with the share price as control. American: Longstaff-Schwartz, which lands a little low."""
    _need(S, K, T, vol)
    rng = np.random.default_rng(seed); s = 1 if kind == "call" else -1
    if not american:
        z = rng.standard_normal(paths // 2); m = (r - q - vol * vol / 2) * T
        x = S * np.exp(m + vol * math.sqrt(T) * np.vstack([z, -z])); disc = math.exp(-r * T)
        y = (disc * np.maximum(s * (x - K), 0)).mean(0); c = (disc * x).mean(0)
        beta = np.cov(y, c)[0, 1] / c.var(ddof=1); v = y - beta * (c - S * math.exp(-q * T))
        return {"price": float(v.mean()), "error": float(v.std(ddof=1) / math.sqrt(len(v)))}
    n = min(paths, 60_000) // 2; dt = T / steps; z = rng.standard_normal((n, steps)); z = np.vstack([z, -z])
    x = S * np.exp(np.cumsum((r - q - vol * vol / 2) * dt + vol * math.sqrt(dt) * z, 1)); disc = math.exp(-r * dt)
    cash = np.maximum(s * (x[:, -1] - K), 0)
    for i in range(steps - 2, -1, -1):
        cash *= disc; pay = s * (x[:, i] - K); on = pay > 0
        if on.sum() > 50:
            u = x[on, i] / K; A = np.column_stack([np.ones_like(u), u, u * u, u ** 3])
            stay = A @ np.linalg.lstsq(A, cash[on], rcond=None)[0]; go = pay[on] > stay; at = np.where(on)[0][go]; cash[at] = pay[on][go]
    cash *= disc; pair = (cash[:n] + cash[n:]) / 2
    return {"price": float(max(pair.mean(), s * (S - K), 0)), "error": float(pair.std(ddof=1) / math.sqrt(n))}


def surface(f, S, r=0.0, q=0.0, american_style=False):
    """f: kind, strike, T, and bid + ask (or price). Only what can be dealt at the quotes counts: buy at ask, sell at bid."""
    f = f.rename(columns=lambda c: str(c).strip().lower()).rename(columns={"type": "kind", "k": "strike", "t": "T", "years": "T", "expiry_years": "T"})
    if "T" not in f and "expiry" in f and "date" in f:
        f["T"] = (pd.to_datetime(f["expiry"]) - pd.to_datetime(f["date"])).dt.days / 365
    if "bid" not in f and "price" in f:
        f["bid"] = f["ask"] = f["price"]
    lack = {"kind", "strike", "T", "bid", "ask"} - set(f.columns)
    if lack:
        raise Problem(f"the quotes lack {', '.join(sorted(lack))}. Wanted: kind (call or put), strike, T (years), bid, ask")
    f = f.assign(kind=f["kind"].astype(str).str.lower().str[0].map({"c": "call", "p": "put"}))
    f = f.dropna(subset=["kind", "strike", "T", "bid", "ask"]).sort_values(["T", "kind", "strike"])
    out = []; tol = 1e-9
    add = lambda what, T, profit, do: out.append({"kind": what, "T": float(T), "profit": float(profit), "trade": do})
    for x in f[f["bid"] > f["ask"] + tol].itertuples():
        add("crossed", x.T, x.bid - x.ask, f"{x.kind} {x.strike:g}: bid above ask, probably a stale quote")
    f = f[f["bid"] <= f["ask"] + tol]
    for (T, kind), g in f.groupby(["T", "kind"]):
        K, b, a = g["strike"].to_numpy(float), g["bid"].to_numpy(float), g["ask"].to_numpy(float); D = 1.0 if american_style else math.exp(-r * T)
        for i in range(len(K)):
            for j in range(i + 1, len(K)):
                lo, hi = (j, i) if kind == "call" else (i, j)  # hi must cost at least as much as lo
                if b[lo] - a[hi] > tol:
                    add("vertical", T, b[lo] - a[hi], f"buy {kind} {K[hi]:g} at {a[hi]:g}, sell {kind} {K[lo]:g} at {b[lo]:g}")
                if b[hi] - a[lo] > (K[j] - K[i]) * D + tol:
                    add("vertical", T, b[hi] - a[lo] - (K[j] - K[i]) * D, f"sell {kind} {K[hi]:g} at {b[hi]:g}, buy {kind} {K[lo]:g} at {a[lo]:g}: more than the strikes are apart")
        for i in range(1, len(K) - 1):
            w = (K[i + 1] - K[i]) / (K[i + 1] - K[i - 1]); profit = b[i] - (w * a[i - 1] + (1 - w) * a[i + 1])
            if profit > tol:
                add("butterfly", T, profit, f"sell 1 {kind} {K[i]:g} at {b[i]:g}, buy {w:.3g} of {K[i - 1]:g} at {a[i - 1]:g} and {1 - w:.3g} of {K[i + 1]:g} at {a[i + 1]:g}")
    if not american_style:
        for (T, K), g in f.groupby(["T", "strike"]):
            c, p = g[g["kind"] == "call"], g[g["kind"] == "put"]
            if len(c) and len(p) and S:
                fair = S * math.exp(-q * T) - K * math.exp(-r * T); c, p = c.iloc[0], p.iloc[0]
                if c.bid - p.ask - fair > tol:
                    add("parity", T, c.bid - p.ask - fair, f"sell call, buy put, buy the share, borrow, at {K:g}")
                if fair - (c.ask - p.bid) > tol:
                    add("parity", T, fair - (c.ask - p.bid), f"buy call, sell put, short the share, lend, at {K:g}")
    for kind, g in f.groupby("kind"):  # calendar at the same forward moneyness: the longer one must hold at least as much total variance
        Ts = sorted(g["T"].unique())
        for t1, t2 in zip(Ts, Ts[1:]):
            near, far = g[g["T"] == t1], g[g["T"] == t2]; F1, F2 = S * math.exp((r - q) * t1), S * math.exp((r - q) * t2)
            FK, FA = far["strike"].to_numpy(float), far["ask"].to_numpy(float)
            for x in near.itertuples():
                k2 = x.strike * F2 / F1
                if len(FK) < 1 or k2 < FK[0] - 1e-9 or k2 > FK[-1] + 1e-9:
                    continue
                far_ask = float(np.interp(k2, FK, FA))  # prices are convex in the strike, so this pair of options costs at least the one between
                scale = math.exp(-q * (t2 - t1)); profit = x.bid - far_ask / scale
                if profit > tol:
                    add("calendar", t1, profit, f"sell {kind} {x.strike:g} of T={t1:.3g} at {x.bid:g}, buy {1 / scale:.4g} of {kind} {k2:.6g} of T={t2:.3g} at {far_ask:g}")
    return sorted(out, key=lambda x: -x["profit"]), len(f)
