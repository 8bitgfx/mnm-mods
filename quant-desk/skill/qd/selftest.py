"""Checks the maths against answers from the literature or from a second method. Quick, offline, and writes only in a throwaway folder."""
import math, os, tempfile, traceback
from pathlib import Path

import numpy as np
import pandas as pd

from . import arb as A, asof as F, data as D, engine as E, judge as J, ledger as L, options as O, planted as P, risk as R, stats as Q, strategy as Y
from .util import Problem, say

CASES = []


def case(f):
    CASES.append(f); return f


def near(a, b, tol=1e-6):
    assert abs(a - b) <= tol, f"{a!r} instead of {b!r}"


def fails(f, words):
    try:
        f()
    except Problem as e:
        assert words in str(e), f"said: {e}"; return
    raise AssertionError(f"it should have refused ({words})")


@case
def deflated_sharpe_as_in_the_paper():
    # Bailey & Lopez de Prado (2014), the numerical example: yearly Sharpe 2.5 over 1250 days, 100 tries, variance 1/2, skew -3, kurtosis 10.
    hurdle = Q.expected_max(100, 0.5 / 250); near(hurdle, 0.1132, 1e-4)
    near(Q.psr(2.5 / math.sqrt(250), hurdle, 1250, -3, 10), 0.9004, 1e-4)
    near(Q.psr(2.5 / math.sqrt(250), Q.expected_max(46, 0.5 / 250), 1250, -3, 10), 0.9505, 1e-3)


@case
def expected_maximum_by_simulation():
    x = np.random.default_rng(0).standard_normal((20000, 100)).max(1).mean(); near(Q.expected_max(100, 1.0), x, 0.03)


@case
def track_length_is_the_other_way_round():
    n = Q.min_track(0.1, 0.02, -0.5, 6); near(Q.psr(0.1, 0.02, round(n), -0.5, 6), 0.95, 1e-3)


@case
def overfitting_is_half_for_noise_and_none_for_a_real_one():
    rng = np.random.default_rng(1); v = [Q.pbo(rng.standard_normal((1600, 30)))["pbo"] for _ in range(12)]; near(float(np.mean(v)), 0.5, 0.12)
    M = rng.standard_normal((1600, 30)); M[:, 3] += 0.2; assert Q.pbo(M)["pbo"] < 0.02


@case
def bootstrap_error_like_theory():
    r = np.random.default_rng(2).standard_normal(1000) + 0.05; b, _ = Q.boot_sharpe(r, 2000); near(b.std(), math.sqrt(1 / 1000), 0.004)
    a = np.zeros(3000); e = np.random.default_rng(3).standard_normal(3000)
    for i in range(1, 3000):
        a[i] = 0.5 * a[i - 1] + e[i]
    assert Q.block_length(a) > 3 * Q.block_length(e); near(Q.variance_ratio(a), 3.0, 0.7)  # (1 + 0.5) / (1 - 0.5)


@case
def regression_finds_what_was_put_in():
    rng = np.random.default_rng(4); m = rng.standard_normal(4000) * 0.01; b, t, r2, _ = Q.ols(0.001 + 0.7 * m + rng.standard_normal(4000) * 0.002, m[:, None]); near(b[1], 0.7, 0.02); near(b[0], 0.001, 2e-4); assert t[0] > 10


def tiny(close, opens=None, **more):
    ix = pd.date_range("2024-01-01", periods=len(close), tz="UTC"); f = lambda v: pd.DataFrame({"A": np.asarray(v, float)}, index=ix)
    return D.Panel({"close": f(close), "open": f(opens if opens is not None else close), **{k: f(v) for k, v in more.items()}})


FREE = E.Costs(0, 0, 0, 0, 0, 0, 0)


@case
def a_signal_acts_on_the_next_open_by_hand():
    # Decided at the close of day 1 (100), bought at the open of day 2 (110), closes 121: earns 10%, not 21%. Sold at the open of day 3 (133.1).
    d = tiny([100, 121, 120, 100], [100, 110, 133.1, 100]); W = np.array([[1.0], [0.0], [0.0], [0.0]]); x = E.backtest(d, W, FREE)
    near(x["net"][1], 0.10, 1e-12); near(x["net"][2], 0.10, 1e-12); near(x["net"][3], 0, 1e-12)
    y = E.backtest(d, W, E.Costs(10, 0, 0, 0, 0, 0, 0)); near(y["net"][1], (1 - 0.001) * 1.1 - 1, 1e-12); near(y["turnover"].sum(), 2, 1e-12)
    near(E.backtest(d, W, FREE, delay=1)["net"][1], 0, 1e-12)


@case
def weights_that_drift_cost_trades():
    d = tiny([100, 110, 121]); x = E.backtest(d, np.full((3, 1), 0.5), FREE)
    near(x["turnover"][1], 0.5, 1e-12); near(x["turnover"][2], 0.5 * 1.1 / 1.05 - 0.5, 1e-12)  # half in it rose by 10%: 2.4% too much
    d = tiny([100, 110, 121, 121], [100, 100, 121, 121]); near(E.backtest(d, np.full((4, 1), 0.5), FREE)["turnover"][2], 0.5 * 1.1 / 1.05 * 1.1 / (1 + 0.5 * 1.1 / 1.05 * 0.1) - 0.5, 1e-9)


@case
def money_adds_up_like_an_account():
    # The same strategy kept as shares and cash, bar by bar.
    rng = np.random.default_rng(5); T, N = 300, 3; o = 100 * np.cumprod(1 + rng.standard_normal((T, N)) * 0.01, 0); c = o * (1 + rng.standard_normal((T, N)) * 0.01); ix = pd.date_range("2024-01-01", periods=T, tz="UTC")
    d = D.Panel({k: pd.DataFrame(v, index=ix, columns=list("ABC")) for k, v in (("open", o), ("close", c))}); W = rng.uniform(-0.6, 0.6, (T, N)); cash, held, eq = 1.0, np.zeros(N), [1.0]
    for t in range(1, T):
        v = cash + held @ o[t]; want = W[t - 1] * v / o[t]; paid = np.abs(want - held) @ o[t] * 0.0005
        # The engine takes the costs from the whole account, the new position included.
        k = 1 - paid / v; cash = (v - want @ o[t]) * k; held = want * k; eq.append(cash + held @ c[t])
    x = E.backtest(d, W, E.Costs(5, 0, 0, 0, 0, 0, 0)); near(float(np.prod(1 + x["net"])), eq[-1], 1e-9)


@case
def impact_and_funding_and_dead_symbols():
    rng = np.random.default_rng(6); T = 200; c = 100 * np.cumprod(1 + rng.standard_normal(T) * 0.02); v = np.full(T, 1e6) / c * 100
    W = np.zeros((T, 1)); W[100:] = 1; d = tiny(c, volume=v); cost = E.Costs(0, 0, 0, 1.0, 0, 0); big, small = (E.backtest(d, W, cost, q)["parts"]["impact"] for q in (4e6, 1e6)); near(big / small, 2.0, 1e-6)  # square root of the size
    vol = pd.Series(c).pct_change().rolling(20).std().iloc[100]; near(small, vol * math.sqrt(1e6 / 1e8), 1e-3)
    f = E.backtest(tiny(np.full(50, 100.0), funding=np.full(50, 0.001)), np.ones((50, 1)), FREE); near(f["net"][10], -0.001, 1e-12); near(E.backtest(tiny(np.full(50, 100.0), funding=np.full(50, 0.001)), -np.ones((50, 1)), FREE)["net"][10], 0.001, 1e-12)
    gone = np.where(np.arange(60) < 40, 100.0, np.nan); z = E.backtest(tiny(gone), np.ones((60, 1)), E.Costs(0, 0, 0, 0, 0, 0, -0.3)); near(float(np.prod(1 + z["net"])), 0.7, 1e-9); assert z["vanished"] == 1


@case
def every_leak_is_caught_and_clean_code_is_not():
    with tempfile.TemporaryDirectory() as f:
        d = P.world(P.market(np.random.default_rng(7), 400), {"hint": np.random.default_rng(8).standard_normal(400)})
        for k in P.SOURCE:
            if k == "column":
                continue
            s = P.load(k, f)
            for cuts in (None, 40):
                w, r = Y.run(s, d, s.params, 30, cuts=cuts); assert r["leak"] == k.startswith("leak"), (k, cuts, r["mismatch"])
        def s(text):
            p = Path(f) / "x.py"; p.write_text(text, encoding="utf-8"); return Y.Strategy(p)
        r = Y.run(s("import numpy as np\ndef signal(d):\n return d.close * 0 + np.random.random()\n"), d, {})[1]; assert not r["repeatable"]
        (Path(f) / "secret.csv").write_text("1"); fails(lambda: Y.run(s(f"def signal(d):\n open({str(Path(f) / 'secret.csv')!r}).read()\n return d.close * 0\n"), d, {}), "file")
        # Something remembered between calls: the later call must not have seen more than its own bars.
        r = Y.run(s("seen = {}\ndef signal(d):\n seen['c'] = d.close if len(d) > len(seen.get('c', [])) else seen['c']\n return (seen['c'].reindex(d.index) > seen['c'].mean()) * 1.0\n"), d, {})[1]; assert r["leak"]
        z = s("def signal(d):\n x = d.close.shift(-1)\n return (d.close.index > '2020-03-01').astype(float)\n").smells(); assert len(z) == 2 and any(q["date"] for q in z)


@case
def walk_forward_uses_only_the_past():
    M = np.zeros((800, 2)); rng = np.random.default_rng(9); M[:, 0] = rng.standard_normal(800) * 0.01; M[:, 1] = rng.standard_normal(800) * 0.01; M[:400, 0] += 0.01; M[400:, 1] += 0.01
    at, oos, picks, _ = J.walk_forward(M, 6, 5); assert picks[0] == 0 and at[0] == 200 and len(at) == 600
    cv = J.purged_cv(rng.standard_normal((900, 5)), 6, 2, 3, 5); assert cv["splits"] == 15 and abs(cv["out"]) < 0.05 < cv["in"] + 0.05


@case
def autopsy_adds_up():
    rng = np.random.default_rng(10); m = rng.standard_normal(1000) * 0.01; g = 0.5 * m + 0.0005 + rng.standard_normal(1000) * 0.003; c = np.full(1000, 1e-4); z = J.autopsy(g - c, g, c, m[:, None], ["market"]); near(sum(p["profit"] for p in z["parts"]) + z["lucky"] + z["rest"] + z["costs"], z["net"], 1e-9); near(z["parts"][0]["beta"], 0.5, 0.05)


@case
def option_prices_from_the_books():
    # Hull: S 42, K 40, r 10%, vol 20%, half a year: call 4.76, put 0.81. Black-76, Hull: F 20, K 20, r 9%, vol 25%, 4 months, put 1.12.
    near(O.bsm(42, 40, 0.5, 0.1, 0.2), 4.759422, 1e-5); near(O.bsm(42, 40, 0.5, 0.1, 0.2, kind="put"), 0.808600, 1e-5); near(O.bsm(20, 20, 4 / 12, 0.09, 0.25, 0.09, "put"), 1.1166, 1e-4)
    # American put, S 36, K 40, r 6%, vol 20%, 1 year: 4.478 by finite differences (Longstaff & Schwartz 2001, table 1).
    near(O.american(36, 40, 1, 0.06, 0.2)["price"], 4.478, 0.01); near(O.american(44, 40, 1, 0.06, 0.2)["price"], 1.110, 0.01)
    near(O.american(100, 100, 1, 0.05, 0.2, 0.0, "call")["early_exercise"], 0, 1e-3)  # never pays without a dividend


@case
def greeks_like_differences():
    for fut in (False, True):
        a = dict(S=105.0, K=100.0, T=0.7, r=0.03, vol=0.25); q = 0.03 if fut else 0.01
        for kind in ("call", "put"):
            f = lambda **k: O.greeks(**{**a, **k}, q=0.01, kind=kind, future=fut)["price"]; g = O.greeks(**a, q=0.01, kind=kind, future=fut); h = 1e-3
            near(g["price"], O.bsm(**a, q=q, kind=kind), 1e-10); near(g["delta"], (f(S=105 + h) - f(S=105 - h)) / 2 / h, 1e-6); near(g["gamma"], (f(S=105 + 0.01) - 2 * f() + f(S=105 - 0.01)) / 1e-4, 1e-5)
            near(g["vega"], (f(vol=0.25 + 1e-4) - f(vol=0.25 - 1e-4)) / 2e-4 / 100, 1e-6); near(g["theta"], -(f(T=0.7 + 1e-4) - f(T=0.7 - 1e-4)) / 2e-4 / 365, 1e-6); near(g["rho"], (f(r=0.03 + 1e-4) - f(r=0.03 - 1e-4)) / 2e-4 / 100, 1e-6)
            d = lambda **k: O.greeks(**{**a, **k}, q=0.01, kind=kind, future=fut); near(g["vanna"], (d(vol=0.25 + 1e-4)["delta"] - d(vol=0.25 - 1e-4)["delta"]) / 2e-4 / 100, 1e-6); near(g["volga"], (d(vol=0.25 + 1e-4)["vega"] - d(vol=0.25 - 1e-4)["vega"]) / 2e-4 / 100, 1e-6)


@case
def implied_volatility_goes_there_and_back():
    for K in (60, 100, 150):
        for kind in ("call", "put"):
            near(O.implied(O.bsm(100, K, 0.5, 0.02, 0.35, 0.01, kind), 100, K, 0.5, 0.02, 0.01, kind), 0.35, 1e-6)
    fails(lambda: O.implied(3, 100, 90, 0.5, 0, 0, "call"), "stale")


@case
def monte_carlo_agrees_within_its_error():
    for kind in ("call", "put"):
        m = O.monte_carlo(100, 110, 1, 0.03, 0.3, 0.02, kind); assert abs(m["price"] - O.bsm(100, 110, 1, 0.03, 0.3, 0.02, kind)) < 4 * m["error"]
    m = O.monte_carlo(36, 40, 1, 0.06, 0.2, 0, "put", american=True); near(m["price"], 4.478, 0.05)


@case
def the_surface_check():
    rows = [(k, K, T, O.bsm(100, K, T, 0.02, 0.2 + 0.0004 * (100 - K), 0.01, k)) for T in (0.25, 0.5, 1) for K in range(80, 125, 5) for k in ("call", "put")]; f = pd.DataFrame(rows, columns=["kind", "strike", "T", "price"]); clean, n = O.surface(f, 100, 0.02, 0.01); assert not clean, clean[:2]
    for kind, K, T, move in (("butterfly", 100, 0.5, 0.6), ("calendar", 100, 0.25, 4.0), ("parity", 100, 0.5, -0.7)):
        g = f.copy(); g.loc[(g["strike"] == K) & (g["T"] == T) & (g["kind"] == "call"), "price"] += move; got, _ = O.surface(g, 100, 0.02, 0.01); assert kind in {x["kind"] for x in got}, (kind, got[:3])
    wide = f.assign(bid=f["price"] - 0.5, ask=f["price"] + 0.5).drop(columns="price"); wide.loc[(wide["strike"] == 100) & (wide["T"] == 0.5) & (wide["kind"] == "call"), ["bid", "ask"]] += 0.3; assert not O.surface(wide, 100, 0.02, 0.01)[0]  # inside the spread nothing can be dealt


@case
def stakes_for_outcomes():
    b = {"outcomes": ["A", "B"], "exhaustive": True, "offers": [{"venue": "x", "pays": "A", "odds": 2.1}, {"venue": "y", "pays": "B", "odds": 2.1}]}; z = A.outcomes(b, 100, whole=False); near(z["worst"], 5, 1e-6); near(z["spent"], 100, 1e-6)  # 50 on each
    b["offers"] = [{"pays": "A", "price": 0.45, "size": 100}, {"pays": "A", "price": 0.52, "size": 1000}, {"pays": "B", "price": 0.5, "size": 400}]; z = A.outcomes(b, 1e4); near(z["worst"], 100 * 0.05, 1e-6)  # the second level is no longer worth it
    b["offers"][0] |= {"fee_model": "curve", "fee": 0.07}; near(A.outcomes(b, 1e4)["worst"], 100 * (0.05 - 0.07 * 0.45 * 0.55), 1e-6)
    b["exhaustive"] = False; assert not A.outcomes(b, 1e4)["found"]  # a third case would take it all
    n = {"outcomes": ["A", "B", "C"], "exhaustive": False, "offers": [{"not": "A", "price": 0.6}, {"not": "B", "price": 0.6}, {"not": "C", "price": 0.7}]}; z = A.outcomes(n, 190, whole=False); near(z["worst"], 10, 1e-6)  # two of three NOs always pay
    n["offers"] = [{"pays": "A", "price": 0.4, "fee_model": "winnings", "fee": 0.1}, {"pays": "B", "price": 0.55}]; n["outcomes"] = ["A", "B"]; n["exhaustive"] = True; z = A.outcomes(n, 1e3, whole=False); q = z["legs"]; near(q[0]["contracts"] * (1 - 0.06), q[1]["contracts"], 1e-6)


@case
def loops_of_currencies():
    q = [{"base": "BTC", "quote": "USD", "bid": 50000, "ask": 50000, "bid_size": 1, "ask_size": 1}, {"base": "ETH", "quote": "BTC", "bid": 0.05, "ask": 0.05, "bid_size": 100, "ask_size": 100}, {"base": "ETH", "quote": "USD", "bid": 2550, "ask": 2551, "bid_size": 10, "ask_size": 10}]
    z = A.conversions(q, "USD", 1e6); near(z["profit"], 10 * 50, 1e-3); near(z["used"], 25000, 1e-2); near(z["best_loop"]["rate"], 1.02, 1e-9)  # stopped by 10 ETH on the last leg
    assert not A.conversions([{**x, "fee": 0.01} for x in q], "USD")["found"]


@case
def sizes():
    rng = np.random.default_rng(11); r = 0.0004 + rng.standard_normal(5000) * 0.01; k = R.kelly(r, 252); near(k["full"], r.mean() / r.var(ddof=1), 1e-9); assert k["use"] <= k["half"] and k["shrunk"] < k["full"]; assert R.kelly(-r, 252)["use"] == 0
    near(R.kelly_bet(0.6, 2.0)["full"], 0.2, 1e-12); assert R.kelly_bet(0.52, 2.0, 0.03)["careful"] == 0
    C = np.array([[0.04, 0.006, 0.0], [0.006, 0.09, 0.01], [0.0, 0.01, 0.16]]); w = R.risk_parity(C); assert np.ptp(R.contributions(w, C)) < 1e-9
    m = np.linalg.solve(C, np.ones(3)); near(float(np.abs(R.min_variance(C) - m / m.sum()).max()), 0, 1e-5)
    X = rng.standard_normal((60, 40)); S, d = R.shrink_cov(X); assert 0.5 < d <= 1 and np.linalg.norm(S - np.eye(40)) < np.linalg.norm(np.cov(X.T) - np.eye(40)); assert R.shrink_cov(rng.standard_normal((20000, 3)) * [1, 2, 3])[1] < 0.01


@case
def risks():
    rng = np.random.default_rng(12); r = rng.standard_normal(20000) * 0.01; v = R.value_at_risk(r, 0.95); near(v["historical"]["var"], 0.01645, 5e-4); near(v["historical"]["es"], 0.02063, 6e-4); near(v["normal"]["es"], 0.02063, 3e-4); assert v["backtest"]["p"] > 0.01
    # The chance ever to lose 30%, against the formula: long simulation of a drifting walk.
    x = 0.0003 + rng.standard_normal(4000) * 0.01; z = R.ruin(x, 252, 0.3, 19, reps=1000); near(z["from_start"], z["ever"], 0.05)
    w, C = np.array([0.5, 0.5]), np.array([[1e-4, 5e-5], [5e-5, 4e-4]]); s = R.smallest_shock(w, C, 0.05); near(float(w @ s["moves"]), -0.05, 1e-12); near(s["sigmas"], 0.05 / math.sqrt(w @ C @ w), 1e-12)


@case
def what_was_known():
    rows = [{"end": "2019-12-31", "val": 10, "filed": "2020-02-01"}, {"end": "2019-12-31", "val": 12, "filed": "2020-08-01"}, {"end": "2020-03-31", "val": 20, "filed": "2020-05-01"}]
    assert [r["val"] for r in F.pick_known(rows, "2020-03-01")] == [10] and [r["val"] for r in F.pick_known(rows, "2020-12-31")] == [12, 20]; assert not F.pick_known(rows, "2020-01-31")
    fails(lambda: F.ask("index-members", "2020-01-01"), "refused"); fails(lambda: F.ask("price of gold", "2020-01-01"), "point in time")


@case
def bad_data_is_found_and_good_data_passes():
    r = P.market(np.random.default_rng(13), 1500); ix = pd.date_range("2019-01-01", periods=1500, tz="UTC"); c = 100 * np.cumprod(1 + r); f = pd.DataFrame({"time": ix, "symbol": "A", "open": np.roll(c, 1), "close": c}); f.loc[0, "open"] = 100; f["high"], f["low"], f["volume"] = f[["open", "close"]].max(axis=1), f[["open", "close"]].min(axis=1), 1.0; m = {"interval": "1d"}
    assert D.check(f, m) == [], D.check(f, m)
    def has(g, kind, **more):
        assert kind in {p["kind"] for p in D.check(g, {**m, **more})}, kind
    has(pd.concat([f, f.iloc[[5]]]), "duplicates"); has(f.drop(index=range(200, 215)), "gaps"); g = f.copy(); g.loc[700, "close"] *= 1.6; has(g, "bad ticks")
    g = f.copy(); g.loc[800:, ["open", "high", "low", "close"]] /= 4; has(g, "splits"); g = f.copy(); g.loc[3, "close"] = 0; has(g, "prices"); g = f.copy(); g.loc[10:60, "high"] *= 0.5; has(g, "bars"); has(f, "timezone", naive_time=True); has(pd.concat([f.assign(symbol=s) for s in "ABCDEF"]), "survivorship")


@case
def the_ledger_counts_and_the_graveyard_remembers():
    with tempfile.TemporaryDirectory() as f:
        old = os.environ.get("MNM_MOD_DATA"); os.environ["MNM_MOD_DATA"] = f
        try:
            s = P.load("hold", f); meta = {"name": "x", "sha256": "0", "symbols": ["A", "B"], "interval": "1d"}; ix = np.arange(100); one = [{"params": {"size": 1}, "sharpe": 1.0, "bars": 100}, {"params": {"size": 2}, "sharpe": 0.5, "bars": 100}]
            L.log("sweep", s, meta, "..", one, ix, np.ones((100, 2))); L.log("backtest", s, meta, "..", one[:1], ix, np.ones((100, 1))); t = L.tried(["B"], "1d"); assert len(t) == 2 and not L.tried(["C"], "1d") and not L.tried(["B"], "1h"); assert L.matrix(t, ix).shape == (100, 2)
            L.bury("btc moving average crossover", "long bitcoin above its moving average", "beta only: nothing left after hedging", code="abc"); assert L.search("momentum trend with averages on BTC") and not L.search("weather futures and rainfall in Brazil") and L.search("", "abc")[0]["same_code"]
        finally:
            os.environ.pop("MNM_MOD_DATA") if old is None else os.environ.__setitem__("MNM_MOD_DATA", old)


@case
def the_judge_on_planted_cases():
    for k, want in (("noise, best of 200 averages", {"luck", "unproven"}), ("leak tomorrow", {"broken"}), ("costs eat it", {"broken"}), ("only the market", {"unproven"}), ("real edge, true Sharpe 2.0", {"real"})):
        for seed in (1, 2):
            v = P.case((k, seed))[1]; assert v["kind"] in want, (k, seed, v["kind"], v["cause"])


def main(a):
    lines, bad = [], 0
    for f in CASES:
        try:
            f(); lines.append(f"ok    {f.__name__.replace('_', ' ')}")
        except Exception as e:
            bad += 1; at = traceback.extract_tb(e.__traceback__); at = next((x for x in reversed(at) if x.filename.endswith("selftest.py")), at[-1]); lines.append(f"WRONG {f.__name__.replace('_', ' ')}: line {at.lineno}: {type(e).__name__}: {str(e)[:300]}")
    return say({"title": "Self-test", "lines": lines, "verdict": f"{len(CASES) - bad} of {len(CASES)} right", "next": "Don't trust the part that is wrong." if bad else "All good."}, a.json, 1 if bad else 0)
