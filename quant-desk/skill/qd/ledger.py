"""Every try is written down, the failures too: without the number of tries a Sharpe ratio means nothing.
One file for each run in ledger/, its returns beside it, so several agents can write at once. Also the graveyard and the journal."""
import io, re

import numpy as np

from .util import Problem, folder, new_id, now_iso, read_json, sha, slug, write_bytes, write_json


def key(code, params, symbols, interval, window):
    """The same code, settings, symbols and period is one try, however often it is run. Costs don't count: nobody picks by them."""
    return sha(repr((code, sorted((k, str(v)) for k, v in params.items()), sorted(symbols), interval, window)))[:20]


def log(kind, strategy, meta, window, trials, index=None, matrix=None):
    """trials: [{params, sharpe (a year), bars, note}]. matrix: their net returns, one column each."""
    rid = new_id()
    rows = [{**t, "key": key(strategy.code, t["params"], meta["symbols"], meta["interval"], window)} for t in trials]
    if matrix is not None:
        buf = io.BytesIO()
        np.savez_compressed(buf, index=np.asarray(index, dtype="int64"), r=np.asarray(matrix, dtype="float32"))
        write_bytes(folder("ledger") / f"{rid}.npz", buf.getvalue())
    write_json(folder("ledger") / f"{rid}.json", {"id": rid, "at": now_iso(), "kind": kind, "strategy": strategy.name, "code": strategy.code, "data": meta["name"], "sha256": meta["sha256"],
                                                  "symbols": meta["symbols"], "interval": meta["interval"], "window": window, "trials": rows})
    return rid


def runs():
    out = [read_json(p) for p in sorted(folder("ledger").glob("*.json"))]
    return [r for r in out if isinstance(r, dict) and isinstance(r.get("trials"), list)]


def tried(symbols, interval):
    """All different tries on data that shares a symbol with this one: the best was picked from among them, whoever ran them."""
    seen, mine = {}, set(symbols)
    for r in runs():
        if mine & set(r["symbols"]) and r["interval"] == interval:
            for i, t in enumerate(r["trials"]):
                seen[t["key"]] = {**t, "run": r["id"], "col": i, "strategy": r["strategy"], "sha256": r["sha256"]}
    return seen


def matrix(tries, index, most=400):
    """The returns of these tries on exactly this index, for the overfitting test."""
    want, cols, cache = np.asarray(index, dtype="int64"), [], {}
    for t in list(tries.values())[-most:]:
        if t["run"] not in cache:
            try:
                with np.load(folder("ledger") / f"{t['run']}.npz") as z:
                    cache[t["run"]] = (z["index"], z["r"])
            except (OSError, ValueError, KeyError):
                cache[t["run"]] = (np.array([]), None)
        at, r = cache[t["run"]]
        if r is not None and np.array_equal(at, want) and t["col"] < r.shape[1]:
            cols.append(r[:, t["col"]])
    return np.column_stack(cols) if cols else None


# ---- graveyard
STOP = set("the a an of and or to in on for with is are was it its that this by at from as when after before than then buy sell long short strategy signal idea price prices market bar bars day days into out not no be if".split())
SAME = {"momentum": "trend", "breakout": "trend", "crossover": "trend", "crosses": "trend", "cross": "trend", "trending": "trend", "sma": "average", "ema": "average", "moving": "average", "reversion": "reversal", "reverting": "reversal", "revert": "reversal", "mean": "reversal",
        "contrarian": "reversal", "oversold": "reversal", "dip": "reversal", "dips": "reversal", "rsi": "reversal", "bollinger": "reversal", "pair": "pairs", "cointegration": "pairs", "spread": "pairs", "carry": "funding", "basis": "funding", "bitcoin": "btc", "btcusdt": "btc", "ethereum": "eth", "ethusdt": "eth", "weekday": "season", "weekend": "season", "seasonal": "season", "seasonality": "season", "month": "season", "volatility": "vol"}


def words(text):
    out = set()
    for w in re.findall(r"[a-z0-9]+", str(text).lower()):
        if w in STOP or len(w) < 2:
            continue
        w = SAME.get(w, w)
        out.add(w[:-1] if len(w) > 4 and w.endswith("s") and w not in ("pairs",) else w)
    return out


def bury(name, idea, why, cause="", code="", symbols=(), extra=None):
    if len(why.strip()) < 10:
        raise Problem("say why it died, in a sentence. That is what the next one needs")
    rid = f"{slug(name)}-{new_id()}"
    row = {"id": rid, "at": now_iso(), "name": name[:80], "idea": idea[:600], "why": why[:600], "cause": cause[:40], "code": code, "symbols": list(symbols)[:30], **(extra or {})}
    write_json(folder("graveyard") / f"{rid}.json", row)
    return row


def graves():
    return [g for g in (read_json(p) for p in sorted(folder("graveyard").glob("*.json"))) if isinstance(g, dict) and "why" in g]


def search(text, code="", rows=None, most=5):
    """The dead ideas nearest to this one. Weighs rare words more; the same code is the same idea."""
    rows, want = graves() if rows is None else rows, words(text)
    bags = [words(f"{g['name']} {g['idea']} {' '.join(g.get('symbols', []))}") for g in rows]
    weight = {w: np.log(1 + (len(bags) + 1) / (1 + sum(w in b for b in bags))) for w in want}
    full = sum(weight.values()) or 1
    out = []
    for g, b in zip(rows, bags):
        same = bool(code and g.get("code") == code)
        s = 1.0 if same else sum(weight[w] for w in want & b) / full
        if s >= 0.3:
            out.append({**g, "match": round(float(s), 2), "same_code": same})
    return sorted(out, key=lambda g: -g["match"])[:most]


def note(text, about=""):
    if not text.strip():
        raise Problem("an empty note")
    row = {"id": new_id(), "at": now_iso(), "about": about[:60], "text": text[:2000]}
    write_json(folder("journal") / f"{row['id']}.json", row)
    return row


def notes():
    return [n for n in (read_json(p) for p in sorted(folder("journal").glob("*.json"))) if isinstance(n, dict) and "text" in n]
