# /// script
# requires-python = ">=3.12,<3.15"
# dependencies = ["numpy==2.5.5", "scipy==1.18.1", "pandas==3.1.2", "statsmodels==0.15.0"]
# ///
"""Forecasts a time series from a CSV file, and only trusts a model that beat a plain baseline on days it hadn't seen.

  uv run --locked --script series.py run data.csv --horizon 14 [--date day --value sales] [--season 7] [--level 0.8]
      [--floor 0] [--save "Daily sales"] [--out forecast.json] [--csv forecast.csv] [--evidence <project>] [--json]
  uv run --locked --script series.py selftest

Exit codes: 0 a forecast with a checked range, 1 used wrongly or bad data, 2 too little history to check anything.
"""
import argparse, csv, datetime as dt, hashlib, json, math, os, re, sys, warnings
from pathlib import Path

import numpy as np
from scipy import stats
from statsmodels.tsa.forecasting.theta import ThetaModel
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX

warnings.filterwarnings("ignore")
MAX_ROWS, LONG, MIN_ORIGINS = 100_000, 600, 12


class Stop(Exception):
    def __init__(self, text, code=1):
        super().__init__(text)
        self.code = code


# ---- reading ----
def when(text):
    t = text.strip()
    if m := re.fullmatch(r"(\d{4})-?[Qq]([1-4])", t):
        return dt.datetime(int(m[1]), int(m[2]) * 3 - 2, 1)
    if m := re.fullmatch(r"(\d{4})-(\d\d)", t):
        return dt.datetime(int(m[1]), int(m[2]), 1)
    if re.fullmatch(r"\d{4}", t):
        return dt.datetime(int(t), 1, 1)
    d = dt.datetime.fromisoformat(t)
    return d.astimezone(dt.timezone.utc).replace(tzinfo=None) if d.tzinfo else d


def read(path, date=None, value=None):
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            head = f.read(4096)
            f.seek(0)
            tab = max(",;\t", key=head.split("\n")[0].count)
            rows = [r for _, r in zip(range(MAX_ROWS + 2), csv.reader(f, delimiter=tab)) if any(c.strip() for c in r)]
    except FileNotFoundError:
        raise Stop(f"{path} isn't there") from None
    except UnicodeDecodeError:
        raise Stop("The file isn't UTF-8 text. Save it as CSV UTF-8") from None
    if len(rows) < 3:
        raise Stop("The file needs a line with names and at least two rows")
    if len(rows) > MAX_ROWS:
        raise Stop(f"More than {MAX_ROWS} rows. Sum them up by hour or day first")
    names = [c.strip() for c in rows[0]]

    def column(want, test, what):
        if want is not None:
            if want not in names:
                raise Stop(f'There is no column "{want[:40]}". There are: {", ".join(n[:30] for n in names[:20])}')
            return names.index(want)
        ok = [i for i in range(len(names)) if all(len(r) > i and test(r[i]) for r in rows[1:6])]
        if what == "--value":
            ok = [i for i in ok if i != at]
        if len(ok) != 1:
            raise Stop(f"{'No' if not ok else 'More than one'} column could be the {what[2:]}. Say which: {what} <name>. There are: {', '.join(n[:30] for n in names[:20])}. Dates have to look like 2027-01-31")
        return ok[0]

    def is_date(x):
        try:
            when(x)
            return bool(re.match(r"\d{4}(-|$|[Qq])", x.strip()))
        except ValueError:
            return False

    def is_number(x):
        try:
            return x.strip() == "" or math.isfinite(float(x))
        except ValueError:
            return False

    at = column(date, is_date, "--date")
    val = column(value, is_number, "--value")
    out = {}
    for i, r in enumerate(rows[1:], 2):
        try:
            t = when(r[at])
        except (ValueError, IndexError):
            raise Stop(f"Row {i}: the date can't be read. Write it as 2027-01-31, so day and month can't be mixed up") from None
        x = r[val].strip() if len(r) > val else ""
        if x.lower() in ("", "na", "nan", "null"):
            continue
        try:
            v = float(x)
            assert math.isfinite(v)
        except (ValueError, AssertionError):
            raise Stop(f'Row {i}: "{x[:20]}" is no plain number. Use 1234.5 without thousands separators') from None
        if t in out:
            raise Stop(f"Row {i}: {t:%Y-%m-%d %H:%M} is there twice. One row for each time: sum them up, or pick one series")
        out[t] = v
    if len(out) < 3:
        raise Stop("Fewer than 3 usable rows")
    return dict(sorted(out.items()))


def month_step(t, k):
    m = t.year * 12 + t.month - 1 + k
    last = (dt.date(m // 12 + (m % 12 == 11), (m + 1) % 12 + 1, 1) - dt.timedelta(days=1)).day
    return t.replace(year=m // 12, month=m % 12 + 1, day=min(t.day, last))


def regular(points):
    """Finds the rhythm, fills a few holes, and returns times, values, how to step on, the usual season, and notes."""
    ts, notes = list(points), []
    gaps = [(b - a).total_seconds() for a, b in zip(ts, ts[1:])]
    g, day = float(np.median(gaps)), 86400
    ends = all((t + dt.timedelta(days=1)).day == 1 for t in ts)
    if 27 * day <= g <= 32 * day:
        kind, season = 1, 12
    elif 88 * day <= g <= 93 * day:
        kind, season = 3, 4
    elif 364 * day <= g <= 367 * day:
        kind, season = 12, 1
    else:
        kind, season = 0, {3600: 24, 1800: 48, 900: 96, day: 7, 7 * day: 52}.get(g, 1)
    workdays = g == day and all(t.weekday() < 5 for t in ts) and len(ts) > 10
    if kind:
        def step(t, k):
            n = month_step(t, k * kind)
            return month_step(n.replace(day=1), 0).replace(day=(month_step(n.replace(day=1), 1) - dt.timedelta(days=1)).day) if ends else n
    elif workdays:
        season = 5

        def step(t, k):
            for _ in range(k):
                t += dt.timedelta(days=3 if t.weekday() == 4 else 1)
            return t
    else:
        def step(t, k):
            return t + dt.timedelta(seconds=g * k)
    grid, t = [ts[0]], ts[0]
    while t < ts[-1] and len(grid) <= MAX_ROWS:
        t = step(ts[0], len(grid)) if kind else step(t, 1)
        grid.append(t)
    known = {(t.year, t.month) if kind else t: v for t, v in points.items()}
    values = [known.get((t.year, t.month) if kind else t) for t in grid]
    found = sum(v is not None for v in values)
    if found < len(points):
        raise Stop(f"The rows don't follow a regular rhythm: {len(points) - found} of {len(points)} fall between the steps. Sum them up by day, week or month first")
    holes = len(values) - found
    if holes > 0.1 * len(values) and not workdays:
        raise Stop(f"{holes} of {len(values)} times are missing. Is a missing row a zero? Then write it as 0. Otherwise sum up to longer steps")
    if holes:
        i = np.array([k for k, v in enumerate(values) if v is not None])
        values = np.interp(np.arange(len(values)), i, [values[k] for k in i])
        notes.append(f"{holes} missing times were filled in on a straight line")
    return grid, np.array(values, float), step, season, notes


# ---- models: each takes the past and a horizon and gives that many values ----
def naive(y, h, m):
    return np.full(h, y[-1])


def seasonal_naive(y, h, m):
    return np.resize(y[-m:], h)


def drift(y, h, m):
    return y[-1] + (y[-1] - y[0]) / (len(y) - 1) * np.arange(1, h + 1)


def pattern(y, m):
    """The usual ups and downs of a season, added to a line. Zero when there is no season."""
    if m < 2 or len(y) < 2 * m:
        return np.zeros(len(y)), lambda h: np.zeros(h)
    kernel = np.ones(m) if m % 2 else np.r_[0.5, np.ones(m - 1), 0.5]
    half, trend = len(kernel) // 2, np.convolve(y, kernel / kernel.sum(), "valid")
    rest = np.full(len(y), np.nan)
    rest[half : half + len(trend)] = y[half : half + len(trend)] - trend
    s = np.array([np.nanmean(rest[k::m]) if np.isfinite(rest[k::m]).any() else 0.0 for k in range(m)])
    s -= s.mean()
    n = len(y)
    return s[np.arange(n) % m], lambda h: s[np.arange(n, n + h) % m]


class Ets:
    """Exponential smoothing. Which kind is picked once, by AICc, on the oldest window."""

    def __init__(self):
        self.how = None

    def fit(self, y, m, how):
        t, s = how
        return ExponentialSmoothing(y, trend="add" if t else None, damped_trend=t, seasonal=s, seasonal_periods=m if s else None, initialization_method="estimated").fit()

    def __call__(self, y, h, m):
        y = y[-max(LONG, 4 * m) :]
        if self.how is None:
            kinds = [None] + (["add"] + (["mul"] if (y > 0).all() else []) if 1 < m <= 60 and len(y) >= 2 * m + 5 else [])
            best = math.inf
            for how in [(t, s) for t in (False, True) for s in kinds]:
                try:
                    a = self.fit(y, m, how).aicc
                except Exception:
                    continue
                if math.isfinite(a) and a < best:
                    best, self.how = a, how
        return np.asarray(self.fit(y, m, self.how).forecast(h))


class Arima:
    """ARIMA on what is left after the seasonal pattern. The order is picked once, by AICc, on the oldest window."""

    def __init__(self):
        self.order = None

    def __call__(self, y, h, m):
        y = y[-max(LONG, 4 * m) :]
        s, ahead = pattern(y, m)
        z = y - s
        fit = lambda o: SARIMAX(z, order=o, trend="c" if o[1] == 0 else None, enforce_stationarity=True, enforce_invertibility=True).fit(disp=0, maxiter=60)
        if self.order is None:
            best = math.inf
            # The likelihoods of different d can't be compared, so d is settled first: difference when neighbours are very alike.
            d = int(np.corrcoef(z[1:], z[:-1])[0, 1] > 0.9) if np.std(z) > 0 else 0
            for o in [(p, d, q) for p in range(3) for q in range(3)]:
                try:
                    a = fit(o).aicc
                except Exception:
                    continue
                if math.isfinite(a) and a < best:
                    best, self.order = a, o
        return np.asarray(fit(self.order).forecast(h)) + ahead(h)


def theta(y, h, m):
    y = y[-max(LONG, 4 * m) :]
    s, ahead = pattern(y, m)
    return np.asarray(ThetaModel(y - s, period=1, deseasonalize=False).fit().forecast(h)) + ahead(h)


def linear(y, h, m):
    """Ridge regression of the next change on the last changes and on the change one season ago."""
    y = y[-max(LONG, 4 * m) :]
    lags = [*range(1, min(8, len(y) // 8) + 1)]
    if m > 1 and len(y) > 3 * m + 10:
        lags = sorted({*lags, m, m - 1})
    d, top = np.diff(y), max(lags)
    x = np.column_stack([d[top - k : len(d) - k] for k in lags])
    goal, scale = d[top:], x.std(0) + 1e-12
    mid = goal.mean()
    w = np.linalg.solve((x / scale).T @ (x / scale) + 0.05 * len(goal) * np.eye(len(lags)), (x / scale).T @ (goal - mid)) / scale
    past, out = list(d), []
    for _ in range(h):
        past.append(mid + sum(c * past[-k] for c, k in zip(w, lags)))
        out.append(past[-1])
    return y[-1] + np.cumsum(out)


BASELINES = {"last value": naive, "same as last season": seasonal_naive}
fresh = lambda: {"drift": drift, "ETS": Ets(), "ARIMA": Arima(), "Theta": theta, "linear": linear}


# ---- testing on the past ----
def conformal(scores, level):
    """The size that a new error stays under with at least this chance, if errors go on as before. None with too few of them."""
    s, k = np.sort(np.abs(scores)), math.ceil((len(scores) + 1) * level)
    return float(s[k - 1]) if k <= len(s) else None


def widths(errors, level):
    """One half width for each step ahead. Neighbouring steps help each other, so few origins go further."""
    n, h = errors.shape
    out = []
    for j in range(h):
        near = np.sort(np.abs(errors[:, max(0, j - 1) : j + 2]), axis=0)
        k = math.ceil((n + 1) * level)
        out.append(float(near[k - 1].mean()) if k <= n else math.nan)
    return np.array(out)


def backtest(y, h, m, models):
    """Forecasts from many past moments. The first third picks the model, the rest judges it."""
    first = max(24, 2 * m + h, min(len(y) // 3, LONG)) if m > 1 else max(24, h + 10, min(len(y) // 3, LONG))
    room = len(y) - h - first
    if room < MIN_ORIGINS - 1:
        raise Stop(f"{len(y)} values are too few to check a forecast of {h} steps. About {first + h + MIN_ORIGINS} are needed, or a shorter --horizon", 2)
    step = max(1, min(h, room // (MIN_ORIGINS * 2)), math.ceil(room / 45))
    origins = np.arange(len(y) - h, first - 1, -step)[::-1]
    truth = np.stack([y[o : o + h] for o in origins])
    made, broken = {}, []
    for name, f in models.items():
        rows = []
        for o in origins:
            try:
                p = np.asarray(f(y[:o], h, m), float)
                assert p.shape == (h,) and np.isfinite(p).all() and np.abs(p).max() < 1e6 * (np.abs(y[:o]).max() + 1)
            except Exception:
                p = None
            rows.append(p)
        if any(p is None for p in rows):
            broken.append(name)
        else:
            made[name] = truth - np.stack(rows)
    return origins, step, made, broken


def analyse(y, h, m, level=0.8, floor=None):
    if np.ptp(y) == 0:
        raise Stop("All values are the same. There is nothing to forecast")
    if m > 1 and len(y) < 2 * m + h + 24:
        m = 1
    models = {k: f for k, f in BASELINES.items() if m > 1 or f is naive} | fresh()
    origins, step, errors, broken = backtest(y, h, m, models)
    n, pick = len(origins), max(4, len(origins) // 3)
    mae = {k: np.abs(e).mean(1) for k, e in errors.items()}
    base = min((k for k in mae if k in BASELINES), key=lambda k: mae[k][:pick].mean())
    best = min((k for k in mae if k not in BASELINES), key=lambda k: mae[k][:pick].mean(), default=base)
    # The verdict comes from origins that had no part in the choice. Windows that overlap tell the same story, so they count as one.
    gain, block = (mae[base] - mae[best])[pick:], math.ceil(h / step)
    parts = np.array([gain[i : i + block].mean() for i in range(0, len(gain), block)])
    if len(parts) >= 5 and np.std(parts) > 0:
        low = parts.mean() - stats.t.ppf(0.95, len(parts) - 1) * parts.std(ddof=1) / math.sqrt(len(parts))
    else:
        low = -math.inf
    better = bool(low > 0)
    used = best if better else base
    skill = 1 - mae[best][pick:].mean() / mae[base][pick:].mean() if mae[base][pick:].mean() else 0.0
    if better:
        why = f"{best} was {skill:.0%} closer than \"{base}\" on {len(gain)} test forecasts it wasn't picked on"
    elif len(parts) < 5:
        why = f"Only {len(parts)} separate test stretches, 5 are needed to trust a model. So the baseline \"{base}\" is used"
    else:
        why = f"{best} did not clearly beat \"{base}\" ({'%+.0f%%' % (100 * skill)}, not beyond chance). A tie goes to the baseline"
    # Ranges are learned on the middle origins and checked on the last ones. The final ones use both.
    # An origin whose window reaches into the checked ones would leak, so a gap is left.
    e = errors[used]
    cut = pick + math.ceil((n - pick) * 0.55)
    learn, check = e[pick : max(pick + 1, cut - block + 1)], e[cut:]
    w = widths(learn, level)
    seen = None if np.isnan(w).any() or not len(check) else float((np.abs(check) <= w + 1e-12).mean())
    final = widths(e[pick:], level)
    mid = np.asarray(models[used](y, h, m), float)
    if np.isnan(final).any():
        raise Stop(f"Too few test forecasts ({n}) for a {level:.0%} range. Use a lower --level or more history", 2)
    lo, hi = mid - final, mid + final
    if floor is not None:
        mid, lo, hi = (np.maximum(a, floor) for a in (mid, lo, hi))
    separate = math.ceil(len(check) / block) if len(check) else 0
    slack = 2 * math.sqrt(level * (1 - level) / max(1, separate))
    checked = "not checked: too few test forecasts" if seen is None or separate < 3 else "fits" if abs(seen - level) <= slack else "too narrow" if seen < level else "too wide"
    return {"model": used, "best": best, "baseline": base, "verdict": "better than the baseline" if better else "baseline", "why": why, "skill": skill, "season": m, "origins": n, "stretches": len(parts), "level": level,
            "coverage": seen, "coverage_points": int(check.size), "coverage_verdict": checked, "broken": broken, "scores": {k: {"picking": float(v[:pick].mean()), "testing": float(v[pick:].mean())} for k, v in mae.items()}, "mid": mid, "low": lo, "high": hi}


# ---- output ----
def data_dir():
    return Path(os.environ.get("MNM_MOD_DATA") or Path(os.environ.get("MNM_HOME") or Path.home() / ".mnm") / "mods-data" / "forecaster")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def evidence(project, name, file, r, command):
    root = Path(project).resolve()
    if not root.is_dir():
        raise Stop(f"--evidence: {project} is no folder")
    f = Path(file).resolve()
    inside = f.is_relative_to(root)
    item = {"file": f.relative_to(root).as_posix() if inside else f.name, "sha256": hashlib.sha256(f.read_bytes()).hexdigest()} | ({} if inside else {"outside": True})
    # Numbers go in as text: Python and Node write some of them differently, and the hash is over the text.
    e = {"tool": "forecaster", "kind": "series", "at": r["at"], "verdict": "fail" if r["coverage_verdict"] == "too narrow" else "pass", "text": f"{r['model']}: {r['why']}. Range: {r['coverage_verdict']}", "command": command, "result": {k: str(r[k]) for k in ("model", "baseline", "verdict", "skill", "coverage", "level", "origins")}, "inputs": [item]}
    e["self"] = hashlib.sha256(json.dumps(e, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    to = root / "mnm-evidence" / "forecaster" / f"series-{slug(name)}.json"
    write(to, json.dumps(e, indent=2, ensure_ascii=False) + "\n")
    return str(to)


slug = lambda t: re.sub(r"[^\w-]+", "-", t, flags=re.ASCII).strip("-").lower()[:50] or hashlib.sha256(t.encode()).hexdigest()[:12]


def run(a):
    if not 1 <= a.horizon <= 400:
        raise Stop("--horizon has to be from 1 to 400 steps")
    if not 0.5 <= a.level <= 0.95:
        raise Stop("--level has to be from 0.5 to 0.95")
    ts, y, step, season, notes = regular(read(a.file, a.date, a.value))
    if a.season is not None and not 1 <= a.season <= 400:
        raise Stop("--season has to be from 1 (none) to 400 steps")
    m = a.season or season
    r = analyse(y, a.horizon, m, a.level, a.floor)
    if r["season"] != m:
        notes.append(f"A season of {m} steps needs more history, so none was used")
    if r["broken"]:
        notes.append(f"Left out, they failed on this series: {', '.join(r['broken'])}")
    if r["coverage_verdict"] in ("too narrow", "too wide"):
        notes.append(f"The ranges were {r['coverage_verdict']} in the check. Has something changed lately?")
    day = all(t.hour == t.minute == t.second == 0 for t in ts)
    fmt = lambda t: t.strftime("%Y-%m-%d") if day else t.strftime("%Y-%m-%dT%H:%M")
    ahead = [step(ts[-1], k) for k in range(1, a.horizon + 1)]
    mid, lo, hi = r.pop("mid"), r.pop("low"), r.pop("high")
    name = a.save or Path(a.file).stem
    out = {"name": name[:60], "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **r, "notes": notes, "values": len(y), "forecast": [{"t": fmt(t), "mid": float(p), "low": float(l), "high": float(u)} for t, p, l, u in zip(ahead, mid, lo, hi)], "history": [{"t": fmt(t), "y": float(v)} for t, v in list(zip(ts, y))[-400:]]}
    files = []
    if a.save:
        p = data_dir() / "series" / f"{slug(a.save)}.json"
        write(p, json.dumps(out))
        files.append("On the dashboard as " + repr(a.save[:60]))
    if a.out:
        write(Path(a.out), json.dumps(out, indent=1))
        files.append(f"Chart data: {a.out}")
    if a.csv:
        write(Path(a.csv), "time,forecast,low,high\n" + "".join(f"{x['t']},{x['mid']:.10g},{x['low']:.10g},{x['high']:.10g}\n" for x in out["forecast"]))
        files.append(f"Table: {a.csv}")
    if a.evidence:
        files.append("Evidence: " + evidence(a.evidence, name, a.file, out, f"series.py run {Path(a.file).name} --horizon {a.horizon} --level {a.level}"))
    nxt = "keep it as a question with a number, so it gets a score: forecast.mjs ask --type number"
    if a.json:
        print(json.dumps({"ok": True, "code": 0, "data": out, "files": files, "next": nxt}))
        return
    print(f"Use {out['model']}. {out['why']}")
    n = len(out["forecast"])
    for i in sorted({0, 1, 2, n // 2, n - 1} & set(range(n))):
        x = out["forecast"][i]
        print(f"  {x['t']}  {x['mid']:.6g}   {a.level:.0%} range {x['low']:.6g} to {x['high']:.6g}")
    seen = out["coverage"]
    print(f"Range check: {out['coverage_verdict']}" + (f". {seen:.0%} of {out['coverage_points']} later values fell inside, {a.level:.0%} was promised" if seen is not None else ""))
    print("Mean error in the test: " + ", ".join(f"{k} {v['testing']:.4g}" for k, v in sorted(out["scores"].items(), key=lambda kv: kv[1]["testing"])))
    print("\n".join([*(f"- {x}" for x in notes), *files, f"Next: {nxt}"]))


# ---- self test ----
def selftest(full=False):
    ok = lambda c, t: print(f"ok   {t}") if c else (_ for _ in ()).throw(SystemExit(f"FAIL {t}"))
    ok(conformal(range(1, 10), 0.8) == 8 and conformal(range(1, 10), 0.95) is None, "conformal quantile: the 8th of 9 for 80%, none for 95%")
    ok(month_step(dt.datetime(2026, 1, 31), 1) == dt.datetime(2026, 2, 28) and month_step(dt.datetime(2026, 11, 30), 14) == dt.datetime(2028, 1, 30), "steps by month")
    s = np.array([5.0, -3, 1, 2, -5])
    y = 10 + 0.5 * np.arange(60) + np.tile(s, 12)
    got, ahead = pattern(y, 5)
    ok(np.allclose(got[:5], s) and np.allclose(ahead(7), np.resize(s, 7)), "the seasonal pattern of a line plus a season is found exactly")
    ok(np.allclose(seasonal_naive(np.arange(10.0), 5, 3), [7, 8, 9, 7, 8]) and np.allclose(drift(np.arange(10.0), 2, 1), [10, 11]), "baselines by hand")
    rng = np.random.default_rng(3)
    z = np.zeros(4000)
    for i in range(1, 4000):
        z[i] = 0.7 * z[i - 1] + rng.normal()
    a = Arima()
    p = a(z, 3, 1)
    ok(abs(p[1] / p[0] - 0.7) < 0.12 or abs(p[0]) < 0.3, f"ARIMA finds the decay of an AR(1) ({a.order})")
    from statsmodels.datasets import co2, sunspots
    c = co2.load_pandas().data["co2"].resample("MS").mean().interpolate().to_numpy()[-240:]
    r = analyse(c, 12, 12)
    ok(r["verdict"] == "better than the baseline" and r["coverage"] > 0.55, f"real CO2 data: {r['model']} beats last season by {r['skill']:.0%}, range covered {r['coverage']:.0%}")
    r = analyse(sunspots.load_pandas().data["SUNACTIVITY"].to_numpy(), 3, 11)
    ok(r["skill"] > 0, f"real sunspots: {r['best']} {r['skill']:+.0%}, verdict {r['verdict']}")
    times, n = (40, 220) if full else (3, 130)
    makers = {"random walk": (lambda: np.cumsum(rng.normal(size=n)) + 100, 1), "noise around a weekly pattern": (lambda: 50 + np.resize([0, 2, 5, 3, 1, -6, -5], n) + rng.normal(size=n), 7), "trend and season": (lambda: 50 + 0.3 * np.arange(n) + 8 * np.sin(2 * np.pi * np.arange(n) / 7) + 2 * rng.normal(size=n), 7), "last value is all there is, heavy tails": (lambda: np.cumsum(rng.standard_t(3, size=n)) + 100, 1)}
    for name, (make, m) in makers.items() if full else [("trend and season", makers["trend and season"])]:
        rs = [analyse(make(), 7, m) for _ in range(times)]
        won, cover, new = np.mean([r["model"] not in BASELINES for r in rs]), np.mean([r["coverage"] for r in rs]), []
        for _ in range(times):  # what counts: the final range on values nobody has seen
            y = make()
            r = analyse(y[:-7], 7, m)
            new.append(np.mean((y[-7:] >= r["low"]) & (y[-7:] <= r["high"])))
        print(f"     {name}: a model was preferred {won:.0%} of the time, 80% range covered {cover:.0%} in its own check and {np.mean(new):.0%} of truly new values ({times} series)")
        if "last value" in name or name == "random walk":
            ok(won <= 0.12, f"{name}: the baseline mostly wins")
        if name == "trend and season":
            ok(won >= 0.8, f"{name}: a model wins")
        # Seven steps of one series rise and fall together, so a mean over 40 series still swings by 0.044. The bound is three of those.
        ok(np.mean(new) > (0.66 if full else 0.4), f"{name}: range")
    for bad, why in [("d,v\n01/02/2026,3\n02/02/2026,4\n03/02/2026,4\n", "column"), ("d,v\n2026-01-01,3\n2026-01-01,4\n2026-01-02,4\n", "twice"), ("d,v\n2026-01-01,3\n2026-01-02,\"1,200\"\n2026-01-03,4\n", "column"), ("d,v\n" + "".join(f"2026-01-{d:02d},{d}\n" for d in (1, 2, 3, 4, 9, 20, 21, 22, 23)), "missing")]:
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "x.csv"
            f.write_text(bad)
            try:
                regular(read(f))
                ok(False, f"bad file is refused: {why}")
            except Stop as e:
                ok(why in str(e), f"bad file is refused: {e}")
    print("All fine")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="forecast a CSV file")
    r.add_argument("file")
    r.add_argument("--horizon", type=int, required=True, help="how many steps ahead")
    r.add_argument("--date"), r.add_argument("--value"), r.add_argument("--save"), r.add_argument("--out"), r.add_argument("--csv"), r.add_argument("--evidence")
    r.add_argument("--season", type=int, help="steps in a season; 1 for none. Guessed from the dates when left out")
    r.add_argument("--level", type=float, default=0.8)
    r.add_argument("--floor", type=float, help="the lowest value that is possible, such as 0")
    r.add_argument("--json", action="store_true")
    t = sub.add_parser("selftest", help="check the maths")
    t.add_argument("--full", action="store_true", help="more series, about half an hour")
    a = p.parse_args()
    for out in (sys.stdout, sys.stderr):  # Windows would write its own old alphabet into a pipe
        out.reconfigure(encoding="utf-8", errors="replace")
    try:
        run(a) if a.cmd == "run" else selftest(a.full)
    except Stop as e:
        if getattr(a, "json", False):
            print(json.dumps({"ok": False, "code": e.code, "text": str(e)}))
        else:
            print(e, file=sys.stderr)
        sys.exit(e.code)


if __name__ == "__main__":
    main()
