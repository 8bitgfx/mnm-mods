"""What was known about X on date D. Only from sources that say when something became known; everything else is refused."""
import io, os, re

import pandas as pd

from . import data as D
from .util import Problem, fetch, fetch_json, folder, read_json, write_json


def cik_of(ticker):
    if re.fullmatch(r"\d{1,10}", ticker):
        return int(ticker), None
    file = folder("cache") / "ciks.json"
    known = read_json(file, {})
    if ticker.upper() not in known:
        j = fetch_json(f"https://efts.sec.gov/LATEST/search-index?keysTyped={ticker}")
        hit = next((h for h in j["hits"]["hits"] if ticker.upper() in re.split(r"[,\s]+", h["_source"].get("tickers", ""))), None)
        if not hit:
            raise Problem(f"the SEC knows no ticker {ticker}; give its CIK number instead")
        known[ticker.upper()] = [int(hit["_id"]), hit["_source"]["entity"]]
        write_json(file, known)
    return tuple(known[ticker.upper()])


def pick_known(rows, date):
    """Of each period, the value in the last filing made before the END of `date` in New York, never a later correction."""
    seen = {}
    for r in rows:
        if r["filed"] <= date:
            k = (r.get("start"), r["end"])
            if k not in seen or r["filed"] >= seen[k]["filed"]:
                seen[k] = r
    return sorted(seen.values(), key=lambda r: (r["end"], r.get("start") or ""))


def edgar(ticker, concept, date, unit=None):
    cik, name = cik_of(ticker)
    j = fetch_json(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/us-gaap/{concept}.json")
    unit = unit or next(iter(j["units"]))
    rows = j["units"].get(unit)
    if not rows:
        raise Problem(f"{concept} comes in {', '.join(j['units'])}")
    known = pick_known(rows, date)
    if not known:
        raise Problem(f"{ticker} had filed no {concept} by {date} (the first is of {min(r['filed'] for r in rows)}). SEC data starts around 2009")
    last = known[-8:]
    later = {(r.get("start"), r["end"]): r for r in rows if r["filed"] > date}
    changed = [r for r in last if (r.get("start"), r["end"]) in later and later[(r.get("start"), r["end"])]["val"] != r["val"]]
    top = known[-1]
    return {"title": f"{j.get('entityName', name or ticker)}: {concept} in {unit}, as known at the end of {date}",
            "lines": [f"period {r.get('start') + ' to ' if r.get('start') else 'at '}{r['end']}: {r['val']:,}  ({r['form']} filed {r['filed']})" for r in last]
            + ([f"{len(changed)} of these were restated later. A normal database would show you the later number."] if changed else []),
            "verdict": f"known on {date}: {top['val']:,} {unit} for the period to {top['end']}", "value": top["val"], "filed": top["filed"], "period_end": top["end"], "rows": last,
            "next": "A filing often comes after the close. In a backtest, use it from the next day's open."}


def _vintage(series, date):
    """ALFRED's own download, which needs no key: the series as it stood on that date."""
    raw = fetch(f"https://alfred.stlouisfed.org/graph/alfredgraph.csv?id={series}&vintage_date={date}").decode("utf-8", "replace")
    if not raw.lower().startswith(("observation_date", "date")):
        raise Problem(f"ALFRED has no vintage of {series} for {date}")
    f = pd.read_csv(io.StringIO(raw), na_values=".")
    if not re.search(r"_\d{8}$", f.columns[1]):
        raise Problem(f"ALFRED gave {series} without a vintage date, so it may hold later revisions. Refused")
    return f


def fred(series, date):
    key = os.environ.get("FRED_API_KEY", "")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,40}", series):
        raise Problem("a FRED series looks like GDP or UNRATE")
    if key:
        j = fetch_json(f"https://api.stlouisfed.org/fred/series/observations?series_id={series}&realtime_start={date}&realtime_end={date}&api_key={key}&file_type=json")
        f = pd.DataFrame([[o["date"], pd.to_numeric(o["value"], errors="coerce")] for o in j["observations"]], columns=["observation_date", f"{series}_{date.replace('-', '')}"])
    else:
        f = _vintage(series, date)
    f = f.dropna()
    if not len(f):
        raise Problem(f"{series} had no values on {date}")
    c, t = f.columns[1], f.columns[0]
    try:
        today = _vintage(series, pd.Timestamp.now("UTC").strftime("%Y-%m-%d")).dropna()
        m = f.merge(today, on=t).tail(8)
        revised = m[(m.iloc[:, 1] - m.iloc[:, 2]).abs() > 1e-9]
    except Problem:
        revised = []
    return {"title": f"{series} as it stood on {date} (ALFRED vintage {c.rsplit('_', 1)[-1]})",
            "lines": [f"{r.iloc[0]}: {r.iloc[1]:g}" for _, r in f.tail(8).iterrows()] + ([f"{len(revised)} of the last {len(m)} values were revised since. The change for {revised.iloc[-1, 0]}: {revised.iloc[-1, 1]:g} then, {revised.iloc[-1, 2]:g} now."] if len(revised) else []),
            "verdict": f"known on {date}: {f.iloc[-1, 1]:g} for {f.iloc[-1, 0]}", "value": float(f.iloc[-1, 1]), "period": str(f.iloc[-1, 0]), "next": "Releases come at a time of day (often 08:30 New York). Use a value from the next bar on."}


def dataset(name, date, symbol=None):
    """Prices are known when their bar has closed. A `known_at` column in the user's own file wins."""
    f, meta = D.get(name)
    raw_known = "known_at" in f.columns
    end = pd.Timestamp(date, tz="UTC") if "T" in date else pd.Timestamp(date, tz="UTC") + pd.Timedelta(days=1)
    if raw_known:
        known = pd.to_datetime(f["known_at"], unit="ms" if f["known_at"].max() > 1e11 else "s", utc=True)
    else:
        known = f["time"] + pd.Timedelta(seconds=D.STEP[meta.get("interval") or "1d"])
    g = f[known <= end]
    if symbol:
        g = g[g["symbol"] == symbol]
    if not len(g):
        raise Problem(f"nothing in {name} was known by {date}")
    if meta.get("source") == "yahoo" and any(s["time"] > date for s in meta.get("splits", [])):
        raise Problem(f"refused: {name} was adjusted for a split after {date}, so its price levels weren't seen then. Returns are fine in a backtest; a level (price under 5 dollars, a strike, market value) is not")
    top = g.sort_values("time").groupby("symbol").tail(1)
    return {"title": f"{meta['name']}, as known at {end:%Y-%m-%d %H:%M} UTC", "lines": [f"{r.symbol}: close {r.close:g} of the bar that began {r.time:%Y-%m-%d %H:%M}" for r in top.itertuples()][:40],
            "verdict": f"{len(g)} bars were known", "rows": len(g), "last": str(g["time"].max()), "next": "Later bars of this dataset must not be used for a decision on that date."}


REFUSE = {
    "index-members": "today's members of an index are the winners. Without a dated list of members this can't be point in time",
    "yahoo-fundamentals": "it gives today's restated numbers without the day they were published. Use edgar",
    "fredgraph": "it gives today's revised numbers. Use fred here, which reads vintages",
    "news": "without a trustworthy time of publication it can't be point in time",
}


def ask(what, date, unit=None):
    if not re.fullmatch(r"\d{4}-\d\d-\d\d(T\d\d:\d\d)?", date):
        raise Problem("a date looks like 2020-03-31")
    if pd.Timestamp(date) > pd.Timestamp.now():
        raise Problem("that date is in the future")
    kind, _, rest = what.partition(":")
    if kind in REFUSE:
        raise Problem(f"refused: {REFUSE[kind]}")
    if kind == "edgar" and rest.count(":") == 1:
        return edgar(*rest.split(":"), date[:10], unit)
    if kind == "fred" and rest:
        return fred(rest, date[:10])
    if kind == "data" and rest:
        path = re.match(r"^[A-Za-z]:[\\/]", rest)  # a drive letter's colon separates nothing
        name, _, symbol = (rest, "", "") if path else rest.partition(":")
        return dataset(name, date, symbol or None)
    raise Problem("ask for edgar:AAPL:Assets, fred:GDP or data:<dataset>[:SYMBOL]. Anything without a date of publication is refused, because it can't be point in time")
