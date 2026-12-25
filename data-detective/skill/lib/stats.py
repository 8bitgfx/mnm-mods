"""The mathematics, on plain arrays. No files and no words, so each formula can be held against a known answer (selftest)."""
import math
import numpy as np
from scipy import special, stats as st


# ---- two groups of numbers

def welch(a, b):
    """Difference of means b - a with a 95% interval, without assuming equal spread."""
    na, nb, va, vb = len(a), len(b), a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
    diff, se = b.mean() - a.mean(), math.sqrt(va + vb)
    if se == 0:
        return dict(diff=diff, se=0.0, df=na + nb - 2.0, t=0.0 if diff == 0 else math.inf, p=1.0 if diff == 0 else 0.0, ci=(diff, diff))
    df = (va + vb) ** 2 / (va**2 / (na - 1) + vb**2 / (nb - 1))
    t, k = diff / se, st.t.ppf(0.975, df)
    return dict(diff=diff, se=se, df=df, t=t, p=2 * st.t.sf(abs(t), df), ci=(diff - k * se, diff + k * se))


def hedges(a, b):
    """Difference in standard deviations, corrected for small samples, with an approximate 95% interval."""
    n, m = len(a), len(b)
    s = math.sqrt(((n - 1) * a.var(ddof=1) + (m - 1) * b.var(ddof=1)) / (n + m - 2))
    if s == 0:
        return dict(g=0.0, ci=(0.0, 0.0))
    g = (b.mean() - a.mean()) / s * (1 - 3 / (4 * (n + m - 2) - 1))
    se = math.sqrt((n + m) / (n * m) + g * g / (2 * (n + m)))
    return dict(g=g, ci=(g - 1.96 * se, g + 1.96 * se))


def permute_welch(a, b, tries=9999, seed=1):
    """Permutation p of the Welch t. Studentised, so groups with unequal spread don't fool it. Exact when there are few ways."""
    x, na = np.concatenate([a, b]), len(a)
    n = len(x)
    seen = abs(welch(a, b)["t"])

    def ts(idx):
        g = x[idx]
        u, w = g[:, :na], g[:, na:]
        se = np.sqrt(u.var(axis=1, ddof=1) / na + w.var(axis=1, ddof=1) / (n - na))
        d = w.mean(axis=1) - u.mean(axis=1)
        return np.abs(np.divide(d, se, out=np.where(np.abs(d) < 1e-12, 0.0, np.inf), where=se > 0))
    ways = math.comb(n, na)
    if ways <= 20000:
        from itertools import combinations
        first = np.array(list(combinations(range(n), na)))
        mask = np.ones((len(first), n), bool)
        np.put_along_axis(mask, first, False, axis=1)
        rest = np.tile(np.arange(n), (len(first), 1))[mask].reshape(len(first), n - na)
        return float(np.mean(ts(np.hstack([first, rest])) >= seen - 1e-9)), "exact"
    rng, hit, done = np.random.default_rng(seed), 0, 0
    step = max(1, min(tries, 4_000_000 // n))
    while done < tries:
        k = min(step, tries - done)
        hit += int(np.sum(ts(rng.permuted(np.tile(np.arange(n), (k, 1)), axis=1)) >= seen - 1e-9))
        done += k
    return (hit + 1) / (tries + 1), "drawn"


def boot_t(a, b, tries=1999, seed=2):
    """95% interval of b - a by the percentile-t bootstrap: better than the plain one when the data is skewed."""
    rng, w = np.random.default_rng(seed), welch(a, b)
    if w["se"] == 0:
        return w["ci"]
    out, step, done = [], max(1, 4_000_000 // (len(a) + len(b))), 0
    while done < tries:
        k = min(step, tries - done)
        u, v = a[rng.integers(0, len(a), (k, len(a)))], b[rng.integers(0, len(b), (k, len(b)))]
        se = np.sqrt(u.var(axis=1, ddof=1) / len(a) + v.var(axis=1, ddof=1) / len(b))
        ok = se > 0
        out.append((v.mean(axis=1) - u.mean(axis=1) - w["diff"])[ok] / se[ok])
        done += k
    lo, hi = np.quantile(np.concatenate(out), [0.025, 0.975])
    return w["diff"] - hi * w["se"], w["diff"] - lo * w["se"]


def needs_robust(*groups):
    """Is a mean of these safe with the t distribution? Skew matters less the more rows there are (Cochran's rule n > 25 skew^2)."""
    why = []
    for g in groups:
        skew = abs(float(st.skew(g))) if g.std() > 0 else 0
        if len(g) < 15 or len(g) < 25 * skew**2:
            why.append((len(g), skew))
    return why


# ---- shares

def two_shares(x1, n1, x2, n2):
    """Share 2 minus share 1 with Newcombe's interval; Fisher's exact test when the table is thin, else the score test."""
    p1, p2 = x1 / n1, x2 / n2
    (l1, u1), (l2, u2) = wilson(x1, n1), wilson(x2, n2)
    d = p2 - p1
    ci = (d - math.sqrt((p2 - l2) ** 2 + (u1 - p1) ** 2), d + math.sqrt((u2 - p2) ** 2 + (p1 - l1) ** 2))
    pool = (x1 + x2) / (n1 + n2)
    thin = min(pool, 1 - pool) * min(n1, n2) < 5
    if thin:
        p = float(st.fisher_exact([[x1, n1 - x1], [x2, n2 - x2]])[1])
    else:
        p = float(2 * st.norm.sf(abs(d) / math.sqrt(pool * (1 - pool) * (1 / n1 + 1 / n2))))
    rr = p2 / p1 if p1 > 0 else None
    return dict(p1=p1, p2=p2, diff=d, ci=ci, p=p, rr=rr, how="Fisher's exact test" if thin else "two-share score test")


def wilson(x, n):
    c = st.binomtest(int(x), int(n)).proportion_ci(method="wilson")
    return c.low, c.high


def cramers_v(table):
    """Bias-corrected Cramer's V (Bergsma 2013): near 0 for noise also when the table is big."""
    t = np.asarray(table, float)
    n, (r, k) = t.sum(), t.shape
    phi = st.chi2_contingency(t, correction=False)[0] / n
    phi, r2, k2 = max(0, phi - (k - 1) * (r - 1) / (n - 1)), r - (r - 1) ** 2 / (n - 1), k - (k - 1) ** 2 / (n - 1)
    return math.sqrt(phi / max(1e-12, min(k2 - 1, r2 - 1)))


def permute_table(x, y, tries=4999, seed=3):
    """p of the chi-square of two code arrays by shuffling one: for tables too thin for the usual one."""
    r, k = x.max() + 1, y.max() + 1
    e = np.outer(np.bincount(x), np.bincount(y)) / len(x)
    chi = lambda yy: (((np.bincount(x * k + yy, minlength=r * k).reshape(r, k) - e) ** 2) / e).sum()
    seen, rng = chi(y), np.random.default_rng(seed)
    return (1 + sum(chi(rng.permutation(y)) >= seen - 1e-9 for _ in range(tries))) / (tries + 1)


# ---- several groups, correlation, clusters

def welch_anova(groups):
    k = len(groups)
    n, m, v = (np.array([f(g) for g in groups], float) for f in (len, np.mean, lambda g: g.var(ddof=1)))
    if (v == 0).any():
        r = st.kruskal(*groups)
        return dict(F=float(r.statistic), p=float(r.pvalue), omega=0.0, how="Kruskal-Wallis")
    w = n / v
    mean = (w * m).sum() / w.sum()
    lam = ((1 - w / w.sum()) ** 2 / (n - 1)).sum()
    f = ((w * (m - mean) ** 2).sum() / (k - 1)) / (1 + 2 * (k - 2) / (k**2 - 1) * lam)
    df2 = (k**2 - 1) / (3 * lam)
    omega = max(0.0, (k - 1) * (f - 1) / ((k - 1) * (f - 1) + n.sum()))
    return dict(F=float(f), df=(k - 1, df2), p=float(st.f.sf(f, k - 1, df2)), omega=float(omega), how="Welch's ANOVA")


def correlation(r, n):
    """p and 95% interval of a Pearson correlation (Fisher's z)."""
    if n < 4 or abs(r) >= 1:
        return (0.0 if abs(r) >= 1 else 1.0), (r, r)
    t = r * math.sqrt((n - 2) / (1 - r * r))
    z, se = math.atanh(r), 1 / math.sqrt(n - 3)
    return float(2 * st.t.sf(abs(t), n - 2)), (math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se))


def permute_r(x, y, tries=4999, seed=4):
    x, y = (x - x.mean()) / (x.std() or 1), (y - y.mean()) / (y.std() or 1)
    seen, rng = abs(x @ y), np.random.default_rng(seed)
    return (1 + sum(abs(x @ rng.permutation(y)) >= seen - 1e-9 for _ in range(tries))) / (tries + 1)


def icc(y, c):
    """Share of the spread that sits between clusters (one-way ANOVA estimate), and the usual cluster size."""
    _, c = np.unique(c, return_inverse=True)
    n = np.bincount(c).astype(float)
    k, total = len(n), len(y)
    if k < 2 or total <= k:
        return 0.0, total / max(k, 1)
    m = np.bincount(c, y) / n
    between = (n * (m - y.mean()) ** 2).sum() / (k - 1)
    within = ((y - m[c]) ** 2).sum() / (total - k)
    size = (total - (n**2).sum() / total) / (k - 1)
    low = between + (size - 1) * within
    return (float((between - within) / low) if low > 0 else 0.0), float((n**2).sum() / total)


def ols(X, y, cluster=None, kind="HC3"):
    """Least squares with a covariance that doesn't believe in equal spread (HC3) or in independent rows (cluster, CR1)."""
    XtX = np.linalg.pinv(X.T @ X)
    b = XtX @ (X.T @ y)
    e, (n, k) = y - X @ b, X.shape
    if cluster is None:
        h = np.einsum("ij,jk,ik->i", X, XtX, X)
        w = e**2 / np.clip(1 - h, 1e-8, None) ** 2 if kind == "HC3" else e**2 * n / (n - k)
        cov, df = XtX @ ((X * w[:, None]).T @ X) @ XtX, n - k
    else:
        _, c = np.unique(cluster, return_inverse=True)
        g = c.max() + 1
        s = np.zeros((g, k))
        np.add.at(s, c, X * e[:, None])
        cov, df = XtX @ (s.T @ s) @ XtX * (g / (g - 1)) * ((n - 1) / (n - k)), g - 1
    return b, cov, df


def logit(X, y, steps=50):
    """Logistic regression by Newton steps, with a whisper of ridge so that perfect separation ends too."""
    b, ridge = np.zeros(X.shape[1]), np.full(X.shape[1], 1e-6)
    ridge[0] = 0
    for _ in range(steps):
        p = special.expit(X @ b)
        w = np.clip(p * (1 - p), 1e-10, None)
        step = np.linalg.solve((X * w[:, None]).T @ X + np.diag(ridge + 1e-12), X.T @ (y - p) - ridge * b)
        b = b + np.clip(step, -5, 5)
        if np.abs(step).max() < 1e-9:
            break
    return b


# ---- many tests, power, looking early

def holm(p):
    p = np.asarray(p, float)
    order, m = np.argsort(p, kind="stable"), len(p)
    out = np.empty(m)
    out[order] = np.minimum(1, np.maximum.accumulate((m - np.arange(m)) * p[order]))
    return out


def bh(p):
    p = np.asarray(p, float)
    order, m = np.argsort(p, kind="stable")[::-1], len(p)
    out = np.empty(m)
    out[order] = np.minimum(1, np.minimum.accumulate(m / np.arange(m, 0, -1) * p[order]))
    return out


def smallest_seen(n1, n2, power=0.8, alpha=0.05):
    """The smallest difference, in standard deviations, that this many rows find in 80 of 100 tries. Normal approximation."""
    return (st.norm.ppf(1 - alpha / 2) + st.norm.ppf(power)) * math.sqrt(1 / n1 + 1 / n2)


def rows_needed(d, power=0.8, alpha=0.05):
    """Rows for each of two groups to see a difference of d standard deviations, by the noncentral t."""
    n = max(2, math.ceil(2 * ((st.norm.ppf(1 - alpha / 2) + st.norm.ppf(power)) / d) ** 2) - 2)
    while True:
        df, nc = 2 * n - 2, d * math.sqrt(n / 2)
        k = st.t.ppf(1 - alpha / 2, df)
        if st.nct.sf(k, df, nc) + st.nct.cdf(-k, df, nc) >= power or n > 10**8:
            return n
        n += 1


def rows_needed_shares(p1, p2, power=0.8, alpha=0.05):
    a, b, m = st.norm.ppf(1 - alpha / 2), st.norm.ppf(power), (p1 + p2) / 2
    return math.ceil((a * math.sqrt(2 * m * (1 - m)) + b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / (p1 - p2) ** 2)


def always_valid(diff, se, tau):
    """p that stays honest however often you look (mixture sequential test, Johari et al.). tau: the size of effect you expect."""
    v = se * se
    if v <= 0:
        return 1.0
    log = 0.5 * math.log(v / (v + tau**2)) + tau**2 * diff**2 / (2 * v * (v + tau**2))
    return min(1.0, math.exp(-log)) if log < 700 else 0.0


# ---- cause and drift

def e_value(rr):
    """How strongly something unmeasured must go with both cause and outcome, as risk ratios, to explain rr away (VanderWeele and Ding 2017)."""
    if rr is None or rr <= 0:
        return None
    r = rr if rr >= 1 else 1 / rr
    return r + math.sqrt(r * (r - 1))


def psi(p, q, n, m):
    """Population stability index of two share arrays, minus what chance alone gives for these sample sizes."""
    p, q = np.asarray(p, float), np.asarray(q, float)
    used = (p + q) > 0
    a, b = np.clip(p[used], 0.5 / n, None), np.clip(q[used], 0.5 / m, None)
    return max(0.0, float(((a - b) * np.log(a / b)).sum()) - (used.sum() - 1) * (1 / n + 1 / m))
