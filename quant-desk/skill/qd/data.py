"""Getting prices, keeping them, and finding what is wrong with them.

A dataset is one long table (time in UTC, symbol, open, high, low, close, volume, any extra columns) in Parquet plus a
small JSON beside it that says where it came from. `time` is the START of a bar; it is known only one interval later.
"""
import csv, io, math, re, time, zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from .util import Problem, clean, fetch, fetch_json, file_sha, folder, now_iso, pct, read_json, sha, slug, write_bytes, write_json

STEP = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400, "1w": 604800}
FIELDS = ["open", "high", "low", "close", "volume"]


# ---- sources. All were called without a key on 2026-12-25.
def _ms(t):
    return int(pd.Timestamp(t).timestamp() * 1000)


def binance(symbol, interval, start, end):
    if interval not in STEP:
        raise Problem(f"binance has the intervals {', '.join(STEP)}")
    rows, at, stop = [], _ms(start), _ms(end)
    while at < stop:
        part = fetch_json(f"https://data-api.binance.vision/api/v3/klines?symbol={symbol}&interval={interval}&startTime={at}&endTime={stop - 1}&limit=1000")
        if not part:
            break
        rows += part
        at = part[-1][0] + STEP[interval] * 1000
        if len(part) < 1000:
            break
    f = pd.DataFrame([[r[0], *map(float, r[1:6])] for r in rows], columns=["time", *FIELDS])
    f["time"] = pd.to_datetime(f["time"], unit="ms", utc=True)
    return f, {"timezone": "UTC", "fees_hint": "0.10% taker on spot"}


def coinbase(symbol, interval, start, end):
    if interval not in ("1m", "5m", "15m", "1h", "1d"):
        raise Problem("coinbase has 1m, 5m, 15m, 1h and 1d")
    sec, rows, at, stop = STEP[interval], [], pd.Timestamp(start), pd.Timestamp(end)
    while at < stop:
        to = min(stop, at + pd.Timedelta(seconds=sec * 299))
        part = fetch_json(f"https://api.exchange.coinbase.com/products/{symbol}/candles?granularity={sec}&start={at.strftime('%Y-%m-%dT%H:%M:%SZ')}&end={to.strftime('%Y-%m-%dT%H:%M:%SZ')}")
        rows += part
        at = to + pd.Timedelta(seconds=sec)
        time.sleep(0.12)
    f = pd.DataFrame([[r[0], r[3], r[2], r[1], r[4], r[5]] for r in rows], columns=["time", *FIELDS])
    f["time"] = pd.to_datetime(f["time"], unit="s", utc=True)
    return f.drop_duplicates("time").sort_values("time"), {"timezone": "UTC", "fees_hint": "0.60% taker for small accounts"}


def yahoo(symbol, interval, start, end):
    """Unofficial, but keyless. Prices are adjusted for splits; the dividend-adjusted close is kept as adj_close."""
    if interval not in ("1d", "1h", "1w"):
        raise Problem("yahoo has 1h (the last 730 days), 1d and 1w")
    a, b = int(pd.Timestamp(start).timestamp()), int(pd.Timestamp(end).timestamp())
    from urllib.parse import quote
    j = fetch_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol)}?period1={a}&period2={b}&interval={'1wk' if interval == '1w' else interval}&events=div%2Csplits")
    got = (j.get("chart") or {}).get("result")
    if not got or not got[0].get("timestamp"):
        raise Problem(f"yahoo has no prices for {symbol} in that time")
    r, q = got[0], got[0]["indicators"]["quote"][0]
    f = pd.DataFrame({"time": pd.to_datetime(r["timestamp"], unit="s", utc=True), **{k: q[k] for k in FIELDS}})
    f["adj_close"] = r["indicators"].get("adjclose", [{"adjclose": q["close"]}])[0]["adjclose"]
    splits = [{"time": pd.Timestamp(s["date"], unit="s", tz="UTC").strftime("%Y-%m-%d"), "ratio": s["numerator"] / s["denominator"]} for s in (r.get("events", {}).get("splits") or {}).values()]
    if interval == "1d":
        f["time"] = f["time"].dt.normalize()
    return f.dropna(subset=["close"]), {"timezone": r["meta"].get("exchangeTimezoneName"), "splits": splits, "split_adjusted": True, "currency": r["meta"].get("currency"), "session_close_utc": 21}


def fx(symbol, interval, start, end):
    """ECB reference rates, one a day at about 14:15 UTC. EURUSD means dollars for one euro."""
    if interval != "1d" or not re.fullmatch(r"[A-Z]{6}", symbol):
        raise Problem("fx is daily, with symbols like EURUSD")
    j = fetch_json(f"https://api.frankfurter.dev/v1/{pd.Timestamp(start).date()}..{pd.Timestamp(end).date()}?base={symbol[:3]}&symbols={symbol[3:]}")
    f = pd.DataFrame([[d, *[v[symbol[3:]]] * 4, np.nan] for d, v in sorted(j["rates"].items())], columns=["time", *FIELDS])
    f["time"] = pd.to_datetime(f["time"], utc=True)
    return f, {"timezone": "UTC", "one_price_a_day": True}


def funding(symbol, start, end):
    """Perpetual funding from Binance futures, summed per day. A long pays a positive rate."""
    rows, at, stop = [], _ms(start), _ms(end)
    while at < stop:
        part = fetch_json(f"https://fapi.binance.com/fapi/v1/fundingRate?symbol={symbol}&startTime={at}&endTime={stop}&limit=1000")
        if not part:
            break
        rows += part
        at = part[-1]["fundingTime"] + 1
        if len(part) < 1000:
            break
    f = pd.DataFrame({"time": pd.to_datetime([r["fundingTime"] for r in rows], unit="ms", utc=True), "funding": [float(r["fundingRate"]) for r in rows]})
    return f


SOURCES = {"binance": binance, "coinbase": coinbase, "yahoo": yahoo, "fx": fx}


def french_factors(kind="daily"):
    """Ken French's five factors (US shares), as fractions a day. Cached for 30 days."""
    file = folder("cache") / "ff5-daily.parquet"
    if file.exists() and time.time() - file.stat().st_mtime < 30 * 86400:
        return pd.read_parquet(file)
    raw = fetch("https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_5_Factors_2x3_daily_CSV.zip")
    z = zipfile.ZipFile(io.BytesIO(raw))
    text = z.read(z.namelist()[0]).decode("latin-1")
    rows = [r for r in csv.reader(text.splitlines()) if r and re.fullmatch(r"\s*\d{8}\s*", r[0])]
    f = pd.DataFrame([[float(x) / 100 for x in r[1:7]] for r in rows], index=pd.to_datetime([r[0].strip() for r in rows], utc=True), columns=["MKT", "SMB", "HML", "RMW", "CMA", "RF"])
    buf = io.BytesIO(); f.to_parquet(buf); write_bytes(file, buf.getvalue())
    return f


# ---- keeping
def save(name, frame, meta):
    base = folder("data") / slug(name, 80)
    frame = frame.sort_values(["symbol", "time"]).reset_index(drop=True)
    buf = io.BytesIO()
    frame.to_parquet(buf, index=False)
    data = buf.getvalue()
    write_bytes(base.with_name(base.name + ".parquet"), data)
    meta = {**meta, "name": slug(name, 80), "saved": now_iso(), "rows": len(frame), "symbols": sorted(frame["symbol"].unique().tolist()), "sha256": sha(data),
            "from": str(frame["time"].min()), "to": str(frame["time"].max())}
    meta["problems"] = check(frame, meta)
    write_json(base.with_name(base.name + ".json"), meta)
    return meta


def _columns(f, symbol=None):
    names = {re.sub(r"[^a-z0-9]", "", str(c).lower()): c for c in f.columns}
    find = lambda *k: next((names[x] for x in k if x in names), None)
    t = find("time", "date", "datetime", "timestamp", "opentime", "day")
    close = find("close", "price", "last", "adjclose", "settle")
    if t is None or close is None:
        raise Problem(f"needs a time column and a close (or price) column; it has {', '.join(map(str, f.columns[:12]))}")
    out = pd.DataFrame({"close": pd.to_numeric(f[close], errors="coerce")})
    for k in ("open", "high", "low", "volume"):
        c = find(k, {"volume": "vol"}.get(k, k))
        out[k] = pd.to_numeric(f[c], errors="coerce") if c is not None else np.nan
    s = find("symbol", "ticker", "asset", "coin")
    out["symbol"] = f[s].astype(str) if s is not None else (symbol or "ASSET")
    used = {t, close, s, *[find(k) for k in ("open", "high", "low", "volume", "vol")]}
    for c in f.columns:
        if c not in used and pd.api.types.is_numeric_dtype(f[c]):
            out[slug(c).replace("-", "_")] = f[c]
    return out, f[t]


def load_file(path, symbol=None, tz=None):
    """The user's own CSV or Parquet: long (with a symbol column) or one symbol. Returns the table and notes about its times."""
    path = Path(path)
    if not path.exists():
        raise Problem(f"there is no file {path.name}")
    f = pd.read_parquet(path).reset_index() if path.suffix.lower() in (".parquet", ".pq") else pd.read_csv(path)
    f = f.loc[:, [c for c in f.columns if not (str(c) == "index" or str(c).startswith("Unnamed"))]]
    out, t = _columns(f, symbol or path.stem.upper())
    notes = {}
    if pd.api.types.is_numeric_dtype(t):
        big = float(t.dropna().iloc[0])
        out["time"] = pd.to_datetime(t, unit="ns" if big > 1e17 else "us" if big > 1e14 else "ms" if big > 1e11 else "s", utc=True)
    else:
        parsed = pd.to_datetime(t, errors="coerce", utc=True, format="mixed") if t.astype(str).str.contains(r"(?:Z|[+-]\d\d:?\d\d)$", regex=True).any() else pd.to_datetime(t, errors="coerce", format="mixed")
        if parsed.isna().any():
            notes["bad_times"] = int(parsed.isna().sum())
        if parsed.dt.tz is None:
            if not tz:
                notes["naive_time"] = True
            parsed = parsed.dt.tz_localize(tz or "UTC", ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
        out["time"] = parsed
    lost = int(out["time"].isna().sum())
    if lost:
        notes["bad_times"] = lost
    return out.dropna(subset=["time"]), notes


def get(name, symbol=None):
    """A saved dataset by name, or a CSV or Parquet file by path. Returns (table, meta)."""
    p = Path(str(name))
    if p.suffix.lower() in (".csv", ".parquet", ".pq", ".txt"):
        f, notes = load_file(p, symbol)
        meta = {"name": p.stem, "source": "file", "sha256": file_sha(p) if p.suffix.lower() in (".csv", ".txt") else sha(p.read_bytes()), "path": str(p), **notes}
        meta["interval"] = guess_interval(f)
        meta["symbols"] = sorted(f["symbol"].unique().tolist())
        meta["problems"] = check(f, meta)
        return f, meta
    base = folder("data") / slug(name, 80)
    file = base.with_name(base.name + ".parquet")
    meta = read_json(base.with_name(base.name + ".json"))
    if meta is None or not file.exists():
        have = sorted(x.stem for x in folder("data").glob("*.json"))
        raise Problem(f"no dataset '{name}'. Saved: {', '.join(have[:15]) or 'none yet'}. Get one with: data get")
    raw = file.read_bytes()
    if sha(raw) != meta["sha256"]:
        raise Problem(f"dataset '{name}' was changed since it was saved; get it again")
    return pd.read_parquet(io.BytesIO(raw)), meta


def guess_interval(f):
    d = f.sort_values(["symbol", "time"]).groupby("symbol")["time"].diff().dt.total_seconds()
    d = d[d > 0]
    if not len(d):
        return "1d"
    m = float(d.median())
    return min(STEP, key=lambda k: abs(math.log(STEP[k] / m)))


class Panel:
    """What a strategy sees: tables with time down and symbols across. Everything in it was known at the close of the last row."""

    def __init__(self, fields, interval="1d"):
        self._f = fields
        self.interval = interval

    def __getattr__(self, k):
        if k.startswith("_"):
            raise AttributeError(k)
        if k not in self._f:
            raise AttributeError(f"the data has no '{k}'; it has {', '.join(self._f)}")
        return self._f[k]

    def has(self, k):
        return k in self._f

    @property
    def index(self):
        return self._f["close"].index

    @property
    def symbols(self):
        return list(self._f["close"].columns)

    def __len__(self):
        return len(self.index)

    def upto(self, n):
        """A real copy of the first n bars: there is no way from it back to the future."""
        return Panel({k: v.iloc[:n].copy(deep=True) for k, v in self._f.items()}, self.interval)

    def part(self, a, b):
        return Panel({k: v.iloc[a:b] for k, v in self._f.items()}, self.interval)


def panel(frame, meta):
    f = frame.drop_duplicates(["time", "symbol"], keep="last")
    fields = {}
    for c in [c for c in f.columns if c not in ("time", "symbol")]:
        t = f.pivot(index="time", columns="symbol", values=c).sort_index()
        if c in ("close", "open", "high", "low", "volume") or t.notna().to_numpy().any():
            fields[c] = t
    close = fields["close"]
    # No open? Then an order fills at that bar's close: one bar after the decision, never at the price that made it.
    if "open" not in fields or fields["open"].isna().to_numpy().all():
        fields["open"] = close.copy()
        meta["no_open"] = True
    fields["open"] = fields["open"].where(fields["open"] > 0, close)
    return Panel(fields, meta.get("interval") or "1d")


def bars_per_year(index):
    """Counted, not assumed: 365 for crypto, about 252 for shares."""
    if len(index) < 3:
        return 252.0
    span = (index[-1] - index[0]).total_seconds()
    return (len(index) - 1) / span * 365.25 * 86400


# ---- checks
def check(frame, meta):
    """Problems, each {kind, level, text}. bad: a backtest on it means nothing until it is fixed."""
    out = []
    many_ = lambda n, one, more: f"1 {one}" if n == 1 else f"{n} {more}"
    add = lambda kind, level, text: out.append({"kind": kind, "level": level, "text": text})
    f = frame.sort_values(["symbol", "time"])
    if not len(f):
        return [{"kind": "empty", "level": "bad", "text": "No rows"}]
    dup = f.duplicated(["symbol", "time"], keep=False)
    if dup.any():
        same = f[dup].groupby(["symbol", "time"])["close"].nunique().max() <= 1
        add("duplicates", "warn" if same else "bad", f"{int(f.duplicated(['symbol', 'time']).sum())} rows come twice" + ("" if same else ", with different prices"))
        f = f.drop_duplicates(["symbol", "time"], keep="last")
    if meta.get("bad_times"):
        add("times", "bad", f"{meta['bad_times']} times can't be read, or don't exist in that time zone")
    if meta.get("naive_time"):
        add("timezone", "warn", "The times have no time zone and are taken as UTC. If they are local, import again with --tz")
    bad = (f["close"] <= 0) | f["close"].isna()
    if bad.any():
        add("prices", "bad", f"{int(bad.sum())} closes are missing, zero or negative")
    if f["high"].notna().any():
        off = (f["high"] < f[["open", "close", "low"]].max(axis=1) * (1 - 1e-6)) | (f["low"] > f[["open", "close", "high"]].min(axis=1) * (1 + 1e-6))
        if off.any():
            add("bars", "bad" if off.mean() > 0.01 else "warn", f"{many_(int(off.sum()), 'bar has', 'bars have')} a high below, or a low above, the open or close")
    step = STEP.get(meta.get("interval") or guess_interval(f), 86400)
    known = {s["time"] for s in meta.get("splits", [])} if meta.get("split_adjusted") else set()
    ends, last, starts = {}, f["time"].max(), []
    for sym, g in f.groupby("symbol", sort=False):
        t, c = g["time"], g["close"].to_numpy(float)
        ends[sym] = t.iloc[-1]; starts.append(t.iloc[0])
        gap = t.diff().dt.total_seconds().to_numpy()
        week = step == 86400 and (t.dt.dayofweek >= 5).mean() < 0.01  # shares and fx: weekends and holidays are no gaps
        wide = np.where(gap > (5.5 * 86400 if week else 1.5 * step))[0]
        if step < 86400 and len(gap) > 50 and (gap > 1.5 * step).mean() > 0.02:  # a market that closes at night
            wide = np.where(gap > 5.5 * 86400)[0]
        if len(wide):
            worst = wide[np.argmax(gap[wide])]
            add("gaps", "bad" if len(wide) > 0.02 * len(g) else "warn", f"{sym}: {many_(len(wide), 'gap, of', 'gaps, the longest')} {gap[worst] / 86400:.1f} days before {t.iloc[worst]:%Y-%m-%d}")
        with np.errstate(all="ignore"):
            r = np.diff(np.log(c))
        ok = np.isfinite(r)
        if ok.sum() > 30:
            # Against the bars around it, not the whole history: in March 2020 real prices jumped and came back too.
            x = pd.Series(np.where(ok, np.abs(r), np.nan)); near = x.rolling(41, center=True, min_periods=10).median().to_numpy() * 1.4826; near = np.maximum(near, x.median() * 0.7)
            spikes = [i for i in range(len(r) - 1) if ok[i] and ok[i + 1] and abs(r[i]) > 10 * near[i] and abs(r[i]) > 0.05 and abs(r[i] + r[i + 1]) < 0.2 * abs(r[i])]
            if spikes:
                add("bad ticks", "bad", f"{sym}: {many_(len(spikes), 'price jumps and comes straight back, on', 'prices jump and come straight back, first on')} {t.iloc[spikes[0] + 1]:%Y-%m-%d}")
            if meta.get("source") not in ("binance", "coinbase", "fx"):
                o = g["open"].to_numpy(float); opens = np.isfinite(o).mean() > 0.9
                for i in np.where(ok & (np.abs(r) > 0.28) & (np.abs(r) > 6 * near))[0]:
                    k = c[i] / (o[i + 1] if opens else c[i + 1])  # a split happens before the open
                    best = min((2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 8, 1 / 10, 1 / 15, 1 / 20), key=lambda v: abs(math.log(k / v)))
                    if i not in spikes and i - 1 not in spikes and abs(math.log(k / best)) < 0.04 and t.iloc[i + 1].strftime("%Y-%m-%d") not in known:
                        add("splits", "bad", f"{sym}: looks like an unadjusted {f'{best:g} for 1' if best > 1 else f'1 for {1 / best:g}'} split on {t.iloc[i + 1]:%Y-%m-%d}")
                        break
        if (np.diff(c) == 0).mean() > 0.2:
                add("stale prices", "warn", f"{sym}: the price doesn't move in {pct((np.diff(c) == 0).mean(), 0)} of the bars")
    # Survivorship: a universe where nobody ever left was probably picked with hindsight.
    many = len(ends)
    years = (last - f["time"].min()).days / 365.25
    gone = [s for s, e in ends.items() if (last - e).total_seconds() > 10 * max(step, 86400)]
    if many >= 5 and years > 2 and not gone:
        add("survivorship", "warn", f"All {many} symbols live to the end of {years:.0f} years. If you picked them by looking at today's list, the losers are missing and results come out too good")
    if meta.get("source") == "yahoo":
        add("point in time", "warn", "Yahoo's history is adjusted for later splits: prices are right for returns, but levels weren't seen like this back then")
    return out


def describe(meta):
    p = meta.get("problems", [])
    worst = "bad" if any(x["level"] == "bad" for x in p) else "warn" if p else "ok"
    return {"title": f"{meta['name']}: {len(meta['symbols'])} symbols, {meta.get('rows', '?')} bars of {meta.get('interval')}, {str(meta.get('from', ''))[:10]} to {str(meta.get('to', ''))[:10]}",
            "lines": [f"[{x['level']}] {x['text']}" for x in p] or ["No problems found."],
            "verdict": {"ok": "clean", "warn": "usable, with notes", "bad": "not fit for a backtest until fixed"}[worst], "level": worst, "problems": p, "dataset": clean({k: v for k, v in meta.items() if k not in ("problems", "path")})}
