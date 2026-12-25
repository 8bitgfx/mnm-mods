"""The statistics of backtests. All pure functions of arrays. Sharpe ratios are per bar unless a name says annual.

Sources: Bailey & Lopez de Prado, "The Sharpe Ratio Efficient Frontier" (2012, PSR and minimum track record) and "The Deflated
Sharpe Ratio" (2014); Bailey, Borwein, Lopez de Prado & Zhu, "The Probability of Backtest Overfitting" (2015, CSCV);
Politis & Romano (1994, stationary bootstrap); Politis & White (2004) with Patton's correction (2009, block length); Newey & West (1987).
"""
import itertools, math

import numpy as np
from scipy import stats as st

EULER = 0.5772156649015329


def sharpe(r):
    r = np.asarray(r, float)
    s = r.std(ddof=1) if len(r) > 1 else 0.0
    return float(r.mean() / s) if s > 1e-14 else 0.0


def moments(r):
    r = np.asarray(r, float)
    if len(r) < 4 or r.std() < 1e-14:
        return 0.0, 3.0
    return float(st.skew(r)), float(st.kurtosis(r, fisher=False))


def lags(T):
    return max(1, int(4 * (T / 100) ** (2 / 9)))


def variance_ratio(r):
    """How much wider the error of the mean is because returns hang together over time (Newey-West over plain). Never below 1."""
    x = np.asarray(r, float) - np.mean(r)
    T, g0 = len(x), float(np.mean(x * x))
    if g0 < 1e-28 or T < 20:
        return 1.0
    L = lags(T)
    v = g0 + 2 * sum((1 - k / (L + 1)) * float(np.mean(x[k:] * x[:-k])) * (T - k) / T for k in range(1, L + 1))
    return max(1.0, v / g0)


def psr(sr, sr0, T, skew=0.0, kurt=3.0, ratio=1.0):
    """The chance that the true Sharpe is above sr0. `ratio`: from variance_ratio, 1 is the formula as published."""
    d = 1 - skew * sr + (kurt - 1) / 4 * sr * sr
    return float(st.norm.cdf((sr - sr0) * math.sqrt(max(1, T - 1)) / math.sqrt(max(1e-12, d) * ratio)))


def expected_max(N, var):
    """The Sharpe that the best of N worthless tries is expected to show. var: the variance of the tries' Sharpes."""
    if N <= 1:
        return 0.0
    return math.sqrt(var) * ((1 - EULER) * st.norm.ppf(1 - 1 / N) + EULER * st.norm.ppf(1 - 1 / (N * math.e)))


def try_variance(var, T, N, ratio=1.0):
    """The variance (per bar) to put in expected_max. The published formula takes the spread of the tries' Sharpes as it is. But that
    spread holds real differences too, such as costs or being long against short, and a worthless try can't stray further than its own
    error of measuring, ratio / T. So the spread counts up to that and no more; with under 10 tries it says little and the error is used."""
    noise = ratio / max(2, T - 1)
    return noise if N < 10 or var is None or not np.isfinite(var) else min(var, noise)


def dsr(r, N, var):
    r = np.asarray(r, float)
    sk, ku = moments(r)
    hurdle = expected_max(N, var)
    return psr(sharpe(r), hurdle, len(r), sk, ku, variance_ratio(r)), hurdle


def min_track(sr, sr0, skew, kurt, ratio=1.0, conf=0.95):
    """Bars needed until this Sharpe would be proven against sr0. Infinite when it isn't above it."""
    if sr <= sr0:
        return math.inf
    return 1 + ratio * (1 - skew * sr + (kurt - 1) / 4 * sr * sr) * (st.norm.ppf(conf) / (sr - sr0)) ** 2


def pbo(M, S=16):
    """Probability of backtest overfitting. M: bars down, one column for each configuration.
    For every way to halve the S blocks: the best one in-sample, and where it ranks out of sample."""
    M = np.asarray(M, float)
    T, N = M.shape
    M = M[:, M.std(axis=0) > 1e-14]
    N = M.shape[1]
    if N < 2 or T < 8 * 10:
        return None
    S = min(S, 2 * (T // 20))
    S -= S % 2
    size = T // S
    B = M[T - S * size:].reshape(S, size, N)
    s1, s2 = B.sum(1), (B * B).sum(1)
    combos = np.array(list(itertools.combinations(range(S), S // 2)))
    if len(combos) > 4000:
        combos = combos[np.random.default_rng(0).choice(len(combos), 4000, replace=False)]
    pick = np.zeros((len(combos), S)); np.put_along_axis(pick, combos, 1, 1)
    n = size * S // 2

    def sr(p):
        a, b = p @ s1, p @ s2
        v = b / n - (a / n) ** 2
        return a / n / np.sqrt(np.maximum(v, 1e-20))
    ins, out = sr(pick), sr(1 - pick)
    best = ins.argmax(1); row = np.arange(len(best))
    got = out[row, best]
    rank = (out < got[:, None]).sum(1) + 0.5 * ((out == got[:, None]).sum(1) + 1)
    logit = np.log(rank / (N + 1) / (1 - rank / (N + 1)))
    slope = np.polyfit(ins[row, best], got, 1)[0] if np.ptp(ins[row, best]) > 1e-12 else 0.0
    return {"pbo": float((logit <= 0).mean()), "loss": float((got < 0).mean()), "slope": float(slope), "configs": N, "splits": len(combos)}


def block_length(x):
    """Politis-White automatic block length for the stationary bootstrap."""
    x = np.asarray(x, float); T = len(x)
    if T < 30 or x.std() < 1e-14:
        return 1.0
    x = x - x.mean()
    K = max(5, int(math.sqrt(math.log10(T)))); mmax = int(math.ceil(math.sqrt(T))) + K
    acv = np.array([np.dot(x[k:], x[:T - k]) / T for k in range(mmax + 1)])
    rho = np.abs(acv / acv[0]); c = 2 * math.sqrt(math.log10(T) / T)
    m = next((k for k in range(1, mmax - K + 1) if (rho[k:k + K] < c).all()), None)
    if m is None:
        big = np.where(rho[1:] > c)[0]
        m = int(big[-1]) + 1 if len(big) else 1
    m = max(1, m - 1) if m > 1 else 1
    M = min(2 * m, mmax)
    k = np.arange(-M, M + 1); lam = np.minimum(1, 2 * (1 - np.abs(k) / M)); R = acv[np.abs(k)]
    G, g0 = float((lam * np.abs(k) * R).sum()), float((lam * R).sum())
    if g0 <= 0:
        return 1.0
    return float(min(max(1.0, (2 * G * G / (2 * g0 * g0)) ** (1 / 3) * T ** (1 / 3)), math.ceil(min(3 * math.sqrt(T), T / 3))))


def boot_index(T, reps, block, rng, length=None):
    """Rows of the stationary bootstrap: blocks of random length that go round at the end."""
    n = length or T
    start = rng.integers(0, T, (reps, n)); new = rng.random((reps, n)) < 1 / max(1.0, block)
    new[:, 0] = True
    at = np.maximum.accumulate(np.where(new, np.arange(n), 0), axis=1)
    return (np.take_along_axis(start, at, 1) + np.arange(n) - at) % T


def boot_sharpe(r, reps=2000, seed=0):
    r = np.asarray(r, float); rng = np.random.default_rng(seed); b = block_length(r); out = []
    for k in range(0, reps, 250):
        x = r[boot_index(len(r), min(250, reps - k), b, rng)]
        s = x.std(1, ddof=1)
        out.append(np.where(s > 1e-14, x.mean(1) / np.where(s > 0, s, 1), 0))
    return np.concatenate(out), b


def drawdown(r):
    e = np.cumprod(1 + np.asarray(r, float)); top = np.maximum.accumulate(np.concatenate([[1.0], e]))[1:]
    return e / top - 1


def ols(y, X):
    """Regression with a constant; errors by Newey-West. Returns coefficients (constant first), t values, R2, residuals."""
    y = np.asarray(y, float); X = np.column_stack([np.ones(len(y)), X]); T = len(y)
    XX = np.linalg.pinv(X.T @ X); b = XX @ X.T @ y; e = y - X @ b; u = X * e[:, None]; S = u.T @ u
    for k in range(1, lags(T) + 1):
        G = u[k:].T @ u[:-k]; S += (1 - k / (lags(T) + 1)) * (G + G.T)
    V = XX @ S @ XX * T / max(1, T - X.shape[1]); se = np.sqrt(np.maximum(np.diag(V), 1e-30)); v = y.var()
    return b, b / se, float(1 - e.var() / v) if v > 0 else 0.0, e


def shift_test(S, R, reps=400, seed=0):
    """Were the moves timed, or would the same positions at other times have done as well? The positions are turned round
    in time by a random stretch, which keeps their size, turnover and memory. Returns the p-value and the usual Sharpe."""
    T = len(S); rng = np.random.default_rng(seed); low = max(5, T // 50)
    if T < 60:
        return None
    real = sharpe((S * R).sum(1)); ks = rng.integers(low, T - low, reps)
    other = np.array([sharpe((np.roll(S, int(k), 0) * R).sum(1)) for k in ks])
    return {"p": float((1 + (other >= real - 1e-12).sum()) / (reps + 1)), "usual": float(np.median(other)), "real": real}
