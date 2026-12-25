"""How much, and what can go wrong. Pure functions of arrays; returns are per bar."""
import math

import numpy as np
from scipy import stats as st
from scipy.optimize import minimize

from . import stats as Q
from .util import Problem


def kelly(r, bpy, reps=2000, seed=0):
    """Kelly for returns, and what is left of it when the average is only an estimate.
    shrunk: Baker & McHale's factor SR^2 / (SR^2 + 1/T). safe: the largest share whose growth is still positive in 90% of the resamples."""
    r = np.asarray(r, float); T = len(r); mu, v = r.mean(), r.var(ddof=1)
    if v < 1e-18:
        raise Problem("the returns don't move")
    full = mu / v; sr2 = mu * mu / v; shrink = sr2 / (sr2 + Q.variance_ratio(r) / T)
    rng = np.random.default_rng(seed); x = r[Q.boot_index(T, reps, Q.block_length(r), rng)] if T * reps < 2e7 else r[Q.boot_index(T, 400, Q.block_length(r), rng)]
    f = np.linspace(0, max(0.01, min(20, max(0, full) * 1.5)), 40)
    worst = -r.min(); f = f[f * worst < 0.99]
    low = np.array([np.percentile(np.log1p(k * x).mean(1), 10) for k in f])
    safe = float(f[np.where(low > 0)[0][-1]]) if (low > 0).any() else 0.0
    grow = lambda k: float((np.log1p(k * r).mean()) * bpy) if k * worst < 1 else -math.inf
    best = max(0.0, min(full * shrink, safe, full / 2)) if mu > 0 else 0.0
    return {"full": float(full), "half": float(full / 2), "shrunk": float(full * shrink) if mu > 0 else 0.0, "safe": safe, "use": float(best), "growth_full": grow(full), "growth_use": grow(best), "vol_at_use": float(best * math.sqrt(v * bpy))}


def kelly_bet(p, odds, error=0.0):
    """A bet with decimal odds. error: standard error of p; the stake uses p one error lower and never less than nothing."""
    if not (0 < p < 1 and odds > 1):
        raise Problem("a chance is between 0 and 1 and decimal odds are above 1")
    f = lambda x: max(0.0, (x * odds - 1) / (odds - 1))
    return {"full": f(p), "half": f(p) / 2, "careful": min(f(p) / 2, f(max(0.0, p - error))), "edge": p * odds - 1}


def shrink_cov(X):
    """Ledoit & Wolf (2004), towards the scaled identity. Returns the matrix and how far it was pulled."""
    X = np.asarray(X, float); X = X - X.mean(0); T, n = X.shape; S = X.T @ X / T; m = np.trace(S) / n
    d2 = ((S - m * np.eye(n)) ** 2).sum() / n; b2 = min(d2, ((X ** 2).T @ (X ** 2) / T - S ** 2).sum() / n / T); k = b2 / d2 if d2 > 0 else 1.0
    return k * m * np.eye(n) + (1 - k) * S, float(k)


def min_variance(cov, most=1.0):
    n = len(cov)
    if most * n < 1:
        raise Problem("with that cap the weights can't add up to 1")
    s = np.trace(cov) / n
    res = minimize(lambda w: w @ cov @ w / s, np.full(n, 1 / n), jac=lambda w: 2 * cov @ w / s, bounds=[(0, most)] * n, constraints={"type": "eq", "fun": lambda w: w.sum() - 1, "jac": lambda w: np.ones(n)}, method="SLSQP", options={"ftol": 1e-14, "maxiter": 1000})
    return np.maximum(res.x, 0) / np.maximum(res.x, 0).sum()


def risk_parity(cov):
    """Every asset carries the same share of the risk (Spinu's convex form, solved coordinate by coordinate)."""
    n = len(cov); x = 1 / np.sqrt(np.diag(cov)); b = 1 / n
    for _ in range(2000):
        old = x.copy()
        for i in range(n):
            c = cov[i] @ x - cov[i, i] * x[i]
            x[i] = (-c + math.sqrt(c * c + 4 * cov[i, i] * b)) / (2 * cov[i, i])
        if np.abs(x / old - 1).max() < 1e-12:
            break
    return x / x.sum()


def contributions(w, cov):
    v = float(w @ cov @ w)
    return w * (cov @ w) / v if v > 0 else w * 0


def value_at_risk(r, level=0.95):
    """Loss for one bar as positive numbers, by three methods, and whether the past had the promised number of breaches (Kupiec 1995)."""
    r = np.asarray(r, float); q = 1 - level; T = len(r); mu, s = r.mean(), r.std(ddof=1); z = st.norm.ppf(q); sk, ku = Q.moments(r); k = ku - 3
    cut = np.quantile(r, q); tail = r[r <= cut]
    cf = z + (z * z - 1) * sk / 6 + (z ** 3 - 3 * z) * k / 24 - (2 * z ** 3 - 5 * z) * sk * sk / 36
    out = {"historical": {"var": -float(cut), "es": -float(tail.mean())}, "normal": {"var": -(mu + z * s), "es": -(mu - s * st.norm.pdf(z) / q)}, "cornish_fisher": {"var": -(mu + cf * s)}}
    # Honest check: each day's number made from the 250 before it.
    w = 250
    if T > w + 100:
        lim = np.quantile(np.lib.stride_tricks.sliding_window_view(r[:-1], w), q, axis=1); hit = int((r[w:] < lim).sum()); n = T - w; p = hit / n
        ll = lambda a: (hit * math.log(a) if hit else 0) + ((n - hit) * math.log(1 - a) if n - hit else 0)
        lr = -2 * (ll(q) - ll(min(max(p, 1e-12), 1 - 1e-12))); out["backtest"] = {"breaches": hit, "expected": n * q, "p": float(1 - st.chi2.cdf(lr, 1))}
    return out


def ruin(r, bpy, loss=0.3, years=3, size=1.0, reps=3000, seed=0):
    """The chance to be down `loss` from the start, and from a peak, within these years. Resampled in blocks, and the formula for ever after."""
    r = np.asarray(r, float) * size; T = len(r); n = int(min(years * bpy, 5000)); rng = np.random.default_rng(seed); b = Q.block_length(r); lo = pk = 0; dd = []
    for k in range(0, reps, 250):
        m = min(250, reps - k); e = np.cumprod(1 + np.maximum(r[Q.boot_index(T, m, b, rng, n)], -1), 1); top = np.maximum(np.maximum.accumulate(e, 1), 1); low = (e / top - 1).min(1)
        lo += (e.min(1) <= 1 - loss).sum(); pk += (low <= -loss).sum(); dd.append(low)
    mu, v = r.mean(), r.var(ddof=1); g = mu - v / 2
    ever = min(1.0, math.exp(2 * g * math.log(1 - loss) / v)) if g > 0 else 1.0
    return {"from_start": lo / reps, "from_peak": pk / reps, "ever": float(ever), "years": n / bpy, "typical_worst": float(-np.median(np.concatenate(dd))), "bad_worst": float(-np.percentile(np.concatenate(dd), 5)), "loss": loss}


def smallest_shock(w, cov, limit):
    """The likeliest move of all assets together that loses `limit`: straight along Sigma w. How many standard deviations, and the move."""
    v = float(w @ cov @ w)
    if v <= 0:
        return None
    return {"sigmas": limit / math.sqrt(v), "moves": -(cov @ w) * limit / v}


def drawdown_table(r, lengths=(20, 60, 120, 250, 500), reps=1500, seed=0):
    """How deep a drawdown a healthy version of this strategy shows after so many bars, 99 times of 100. The dashboard alarms beyond it."""
    r = np.asarray(r, float); rng = np.random.default_rng(seed); b = Q.block_length(r); out = []
    for n in lengths:
        e = np.cumprod(1 + np.maximum(r[Q.boot_index(len(r), reps, b, rng, n)], -1), 1); top = np.maximum(np.maximum.accumulate(e, 1), 1)
        out.append([n, float(np.percentile((e / top - 1).min(1), 1))])
    return out


CRISES = {"covid": ("2020-02-19", "2020-03-23"), "china-ban": ("2021-05-08", "2021-05-24"), "rates-2022": ("2022-01-03", "2022-10-12"), "luna": ("2022-05-05", "2022-05-13"), "ftx": ("2022-11-05", "2022-11-10"), "svb": ("2023-03-08", "2023-03-13"), "yen-2024": ("2024-07-31", "2024-08-05"), "tariffs-2025": ("2025-04-02", "2025-04-08")}
