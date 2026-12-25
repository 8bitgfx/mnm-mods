"""Arbitrage as a linear program: which amounts make the worst case as good as possible, net of fees and within what the books hold.
Outcome sets: contracts that pay by which outcome happens, on one or several venues. Conversions: triangular and longer loops in currencies."""
import json, math

import numpy as np
from scipy.optimize import linprog

from .util import Problem, fetch_json


def fee_of(model, rate, price):
    """What one contract that pays 1 costs in fees. 'stake': share of what you pay. 'curve': rate * p * (1 - p), as Kalshi and Polymarket
    charge takers. 'winnings' is taken from the profit when it wins, so it is not here."""
    if model == "stake":
        return rate * price
    if model == "curve":
        return rate * price * (1 - price)
    if model in ("winnings", "none"):
        return 0.0
    raise Problem(f"fee model '{model}'? It is stake, curve, winnings or none")


def outcomes(book, budget=None, whole=True):
    """book: {"outcomes": ["A", "B"], "exhaustive": true, "offers": [{"venue", "pays": "A" (or "not": "A"), "price" or "odds", "size", "fee_model", "fee"}]}.
    "not": "A" is a NO contract on A: it pays in every other case. size: contracts, each paying 1. Several offers of one contract are the depth."""
    names = [str(x) for x in book.get("outcomes") or []]; offers = book.get("offers") or []
    if len(names) < 2 or len(set(names)) < len(names) or not offers:
        raise Problem("needs at least two different outcomes and some offers")
    rows = []
    for i, o in enumerate(offers):
        p = 1 / float(o["odds"]) if "odds" in o else float(o.get("price", -1))
        if not 0 < p < 1:
            raise Problem(f"offer {i + 1}: a price is between 0 and 1 (or give odds above 1)")
        if "not" in o:  # a NO contract: pays in all other outcomes, and also when none of the named ones comes
            if o["not"] not in names:
                raise Problem(f"offer {i + 1} is against {o['not']}, which isn't an outcome")
            pays = [x for x in names if x != o["not"]] + ["none of these"]
        else:
            pays = [o["pays"]] if isinstance(o.get("pays"), str) else list(o.get("pays") or [])
        if set(pays) - set(names) - {"none of these"} or not pays:
            raise Problem(f"offer {i + 1} pays on {', '.join(set(pays) - set(names))}, which isn't an outcome")
        model, rate = o.get("fee_model", "none"), float(o.get("fee", 0))
        cost = p + fee_of(model, rate, p); win = 1 - (rate * (1 - p) if model == "winnings" else 0)
        size = float(o["size"]) if o.get("size") is not None else math.inf
        rows.append({"venue": str(o.get("venue", ""))[:40], "pays": pays, "price": p, "cost": cost, "win": win, "size": max(0.0, size), "what": str(o.get("what") or (f"NO on {o['not']}" if "not" in o else "/".join(pays)))[:60]})
    states = names + ([] if book.get("exhaustive") else ["none of these"])
    n = len(rows); cap = budget or 1e6
    A = np.array([[(r["win"] if s in r["pays"] else 0.0) - r["cost"] for r in rows] for s in states])
    # Maximise z with every state worth at least z. Variables: the amounts and z.
    res = linprog([0.0] * n + [-1.0], A_ub=np.vstack([np.column_stack([-A, np.ones(len(states))]), np.array([[r["cost"] for r in rows] + [0.0]])]), b_ub=[0.0] * len(states) + [cap],
                  bounds=[(0, None if math.isinf(r["size"]) else r["size"]) for r in rows] + [(None, None)], method="highs")
    if not res.success:
        raise Problem(f"no solution: {res.message}")
    q = res.x[:n]; q = np.floor(q + 1e-7) if whole else q
    after = A @ q; spent = float(sum(r["cost"] * x for r, x in zip(rows, q))); worst = float(after.min()) if len(after) else 0.0
    legs = [{"venue": r["venue"], "buy": r["what"], "price": r["price"], "contracts": float(x), "cost": float(r["cost"] * x)} for r, x in zip(rows, q) if x > 1e-6]
    limited = [r["what"] for r, x in zip(rows, q) if x > 0 and x >= r["size"] - 1]
    cheapest = {s: min((r["cost"] / r["win"] for r in rows if r["pays"] == [s]), default=None) for s in names}
    return {"found": worst > 1e-6 and spent > 0, "worst": worst, "spent": spent, "return": worst / spent if spent else 0.0, "legs": legs, "by_outcome": dict(zip(states, map(float, after))), "limited_by": limited, "unlimited": any(math.isinf(r["size"]) for r in rows), "sum_of_best": sum(cheapest.values()) if all(cheapest.values()) else None}


def conversions(quotes, home, amount=None):
    """quotes: [{"base", "quote", "bid", "ask", "bid_size", "ask_size", "fee"}], or "bids"/"asks": [[price, size], ...] for depth. fee: share of what you get.
    Finds the flows that leave the most `home` with nothing else owed: every loop, of any length, at once."""
    arcs = []
    for m in quotes:
        fee = float(m.get("fee", 0)); b, a = str(m["base"]), str(m["quote"])
        for p, s in m.get("bids") or ([[m["bid"], m.get("bid_size")]] if m.get("bid") else []):
            arcs.append((b, a, float(p) * (1 - fee), float(s) if s is not None else math.inf, f"sell {b} for {a} at {float(p):g}", float(p)))
        for p, s in m.get("asks") or ([[m["ask"], m.get("ask_size")]] if m.get("ask") else []):
            arcs.append((a, b, (1 - fee) / float(p), float(s) * float(p) if s is not None else math.inf, f"buy {b} with {a} at {float(p):g}", float(p)))
    arcs = [x for x in arcs if x[2] > 0 and x[3] > 0]
    cur = sorted({x[0] for x in arcs} | {x[1] for x in arcs})
    if home not in cur:
        raise Problem(f"no quote has {home}")
    # Net of each currency >= 0; the most of home. What leaves home is capped, or a free loop would be endless.
    net = np.zeros((len(cur), len(arcs)))
    for j, (f, t, rate, *_) in enumerate(arcs):
        net[cur.index(f), j] -= 1; net[cur.index(t), j] += rate
    h = cur.index(home); cap = amount or 1e6
    out = np.array([[1.0 if x[0] == home else 0.0 for x in arcs]])
    # A tiny price on each unit traded keeps pointless round trips out of the answer.
    res = linprog(-net[h] + 1e-9 * np.abs(net).sum(0), A_ub=np.vstack([-net[[i for i in range(len(cur)) if i != h]], out]), b_ub=[0.0] * (len(cur) - 1) + [cap], bounds=[(0, None if math.isinf(x[3]) else x[3]) for x in arcs], method="highs")
    if not res.success:
        raise Problem(f"no solution: {res.message}")
    x = res.x; gain = float(net[h] @ x); used = float(out[0] @ x); legs = [{"do": a[4], "amount": float(v), "of": a[0]} for a, v in zip(arcs, x) if v > 1e-9 * cap]
    loop = best_loop(arcs, home)
    return {"found": gain > 1e-9 * cap and used > 0, "profit": gain, "used": used, "return": gain / used if used else 0.0, "legs": legs, "best_loop": loop, "home": home}


def best_loop(arcs, home, longest=4):
    """The best loop from home and back at the top of the books, with or without profit: shows how far away an arbitrage is."""
    top = {}
    for f, t, rate, _, do, _ in arcs:
        if (f, t) not in top or rate > top[f, t][0]:
            top[f, t] = (rate, do)
    best = (0.0, [])
    def go(at, value, path, seen):
        nonlocal best
        for (f, t), (rate, do) in top.items():
            if f != at:
                continue
            if t == home and len(path) >= 2 and value * rate > best[0]:
                best = (value * rate, path + [do])
            elif t not in seen and len(path) < longest - 1:
                go(t, value * rate, path + [do], seen | {t})
    go(home, 1.0, [], {home})
    n = len(best[1])
    return {"rate": best[0], "steps": best[1], "per_leg_move": abs(best[0] ** (1 / n) - 1) if n else None}


# ---- live quotes, read only
def binance_quotes(assets, fee=0.001):
    """Top of the book for all pairs among these assets."""
    want = set(assets); out = []
    for m in fetch_json("https://data-api.binance.vision/api/v3/ticker/bookTicker"):
        s = m["symbol"]
        for b in want:
            q = s[len(b):]
            if s.startswith(b) and q in want and q != b and float(m["bidPrice"]) > 0:
                out.append({"base": b, "quote": q, "bid": float(m["bidPrice"]), "ask": float(m["askPrice"]), "bid_size": float(m["bidQty"]), "ask_size": float(m["askQty"]), "fee": fee})
    return out


def polymarket_event(slug_):
    """One event with its open markets as an outcome set, with real depth. YES on each; NO pays in all others.
    Only events where exactly one can win (negRisk) are an outcome set; for others the answer would be wrong."""
    got = fetch_json(f"https://gamma-api.polymarket.com/events?slug={slug_}")
    if not got:
        raise Problem(f"polymarket has no event '{slug_}'")
    e = got[0]; ms = [m for m in e["markets"] if m.get("active") and not m.get("closed") and m.get("clobTokenIds")]
    single = len(e["markets"]) == 1
    if not e.get("negRisk") and not single:
        raise Problem("in this event several answers can be true at once, so it is no outcome set")
    names = ["yes", "no"] if single else [str(m.get("groupItemTitle") or m["question"])[:60] for m in ms]
    if single:
        tokens = [(t, {"pays": n}, n) for t, n in zip(json.loads(ms[0]["clobTokenIds"]), names)] if ms else []
    else:
        tokens = []
        for m, n in zip(ms, names):
            y, no = json.loads(m["clobTokenIds"]); tokens += [(y, {"pays": n}, n), (no, {"not": n}, f"NO on {n}")]
    rate = {t: float((m.get("feeSchedule") or {}).get("rate") or 0) if m.get("feesEnabled") else 0.0 for m in ms for t in json.loads(m["clobTokenIds"])}
    offers = []
    for i in range(0, len(tokens), 100):
        part = tokens[i:i + 100]
        books = {b["asset_id"]: b for b in fetch_json("https://clob.polymarket.com/books", headers={"Content-Type": "application/json", "body": json.dumps([{"token_id": t[0]} for t in part]).encode()})}
        for t, pays, what in part:
            for lv in sorted(books.get(t, {}).get("asks", []), key=lambda x: float(x["price"]))[:12]:
                if 0 < float(lv["price"]) < 1:
                    offers.append({"venue": "polymarket", **pays, "what": what, "price": float(lv["price"]), "size": float(lv["size"]), "fee_model": "curve", "fee": rate[t]})
    # Closed markets of the event can't win any more only if they resolved NO; an augmented event can still get new names.
    resolved_no = all((m.get("outcomePrices") or "")[:6] in ('["0", ', '["0","') for m in e["markets"] if m not in ms)
    return {"title": e["title"], "outcomes": names, "exhaustive": bool(single or (not e.get("negRiskAugmented") and resolved_no)), "offers": offers}
