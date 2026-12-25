"""Two kinds of proof. Formulas against published answers or a second method, and referees against data with a planted truth."""
import csv, os, sqlite3, tempfile, time, traceback
from pathlib import Path
import numpy as np
from scipy import stats as st
from . import plant, stats
from .common import Trouble, answer, data_dir, read_json, write_json
from .records import dataset_id


def close(a, b, tol=1e-6):
    return abs(a - b) <= tol * max(1, abs(b))


def main(args):
    start, fails, count, took = time.monotonic(), [], 0, []
    keep = {k: os.environ.get(k) for k in ("MNM_MOD_DATA",)}
    with tempfile.TemporaryDirectory(prefix="detective-test-", ignore_cleanup_errors=True) as tmp:
        os.environ["MNM_MOD_DATA"] = tmp + "/data"
        try:
            if args.rates:
                return rates(Path(tmp), 20 if args.quick else 100, *map(int, args.part.split("/")))
            for f in (formulas, words, graphs, opening, looking, asking, cleaning, contracts, testing, causes, leaks, reports):
                if args.quick and f in (causes, leaks):
                    continue
                here = Path(tmp) / f.__name__
                here.mkdir()
                begun = time.monotonic()
                try:
                    for name, ok in f(here):
                        count += 1
                        if not ok:
                            fails.append(f"{f.__name__}: {name}")
                except Exception as e:  # one broken part must not hide the others
                    at = traceback.extract_tb(e.__traceback__)
                    fails.append(f"{f.__name__} stopped: {type(e).__name__} {str(e)[:200]} at {[f'{Path(x.filename).name}:{x.lineno}' for x in at][-4:]}")
                took.append(f"{f.__name__} {time.monotonic() - begun:.0f} s")
        finally:
            for k, v in keep.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    return answer("selftest", "bad" if fails else "ok", f"{len(fails)} of {count} checks fail" if fails else f"All {count} checks pass in {time.monotonic() - start:.0f} s", [", ".join(took), *[f"FAIL {f}" for f in fails]], None, fails=fails, count=count)


def run(*argv):
    from .main import run_tool
    return run_tool([str(a) for a in argv])


def codes(r, *levels):
    return {i["code"] for k in ("issues", "warnings", "breaches", "findings") for i in r.get(k) or [] if not levels or i["level"] in levels}


def refuses(*argv):
    try:
        run(*argv)
        return False
    except Trouble:
        return True


def formulas(_):
    r = np.random.default_rng(0)
    a, b = r.normal(0, 1, 40), r.normal(0.4, 2, 55)
    w, s = stats.welch(a, b), st.ttest_ind(b, a, equal_var=False)
    ci = s.confidence_interval()
    yield "Welch t against scipy", close(w["t"], s.statistic) and close(w["p"], s.pvalue) and close(w["ci"][0], ci.low) and close(w["ci"][1], ci.high)
    c = r.exponential(1, 35)
    x = stats.welch_anova([a, b, c])
    y = st.f_oneway(a, b, c, equal_var=False)
    yield "Welch ANOVA against scipy", close(x["F"], y.statistic) and close(x["p"], y.pvalue)
    # Newcombe 1998, table II, example (a): 56/70 against 48/80, method 10: 0.0524 to 0.3339
    n = stats.two_shares(48, 80, 56, 70)
    yield "Newcombe's interval against his paper", close(n["ci"][0], 0.0524, 1e-4) and close(n["ci"][1], 0.3339, 1e-4)
    # The lady tasting tea: 3 of 4 right, p = 0.4857 two-sided
    yield "Fisher's exact test, the tea", close(stats.two_shares(1, 4, 3, 4)["p"], 34 / 70)
    p, how = stats.permute_welch(np.array([1.0, 2, 3]), np.array([4.0, 5, 6]))
    yield "exact permutation: 2 of 20 ways", how == "exact" and close(p, 0.1)
    p, how = stats.permute_welch(a, b)
    yield "permutation near Welch on normal data", how == "drawn" and abs(p - w["p"]) < 0.03
    lo, hi = stats.boot_t(a, b)
    yield "bootstrap interval near Welch on normal data", abs(lo - w["ci"][0]) < 0.12 and abs(hi - w["ci"][1]) < 0.12
    yield "Holm by hand", np.allclose(stats.holm([0.01, 0.04, 0.03, 0.005]), [0.03, 0.06, 0.06, 0.02])
    ps = r.random(30) ** 2
    yield "BH against scipy", np.allclose(stats.bh(ps), st.false_discovery_control(ps))
    # Cohen's tables: d 0.5, 80%, 5% two-sided is 64 in each group; 0.2 is 394 (G*Power)
    yield "rows needed against G*Power", stats.rows_needed(0.5) == 64 and stats.rows_needed(0.2) == 394
    # Fleiss, no continuity correction: 0.10 to 0.15 takes 686 in each group
    yield "rows needed for shares against Fleiss", stats.rows_needed_shares(0.10, 0.15) == 686
    # VanderWeele and Ding 2017, their first example: RR 3.9 (1.8 to 8.7) gives 7.26 and 3.0
    yield "E-value against the paper", close(stats.e_value(3.9), 7.26, 1e-3) and close(stats.e_value(1.8), 3.0, 1e-6) and close(stats.e_value(1 / 3.9), 7.26, 1e-3)
    x = np.column_stack([np.ones(200), r.normal(size=200), r.normal(size=200)])
    y = x @ [1, 2, 0] + r.normal(size=200) * (1 + abs(x[:, 1]))
    beta, cov, _ = stats.ols(x, y)
    # HC3 is near the jackknife, which is worked out here the long way
    jack = np.array([np.linalg.lstsq(np.delete(x, i, 0), np.delete(y, i), rcond=None)[0] for i in range(200)])
    yield "HC3 against the jackknife", np.allclose(np.diag(cov), (199 / 200 * (jack - jack.mean(axis=0)) ** 2).sum(axis=0), rtol=0.03) and np.allclose(beta, np.linalg.lstsq(x, y, rcond=None)[0])
    g = np.repeat(np.arange(50), 20)
    e = np.repeat(r.normal(size=50), 20) + r.normal(size=1000)
    _, cov, df = stats.ols(np.ones((1000, 1)), e, g)
    m = e.reshape(50, 20).mean(axis=1)
    yield "clustered error of a mean is that of the cluster means", close(cov[0, 0], m.var(ddof=1) / 50, 1e-3) and df == 49
    rho, size = stats.icc(e, g)
    yield "ICC of half and half", abs(rho - 0.5) < 0.12 and close(size, 20)
    z = r.random(4000) < 1 / (1 + np.exp(-(0.5 + 1.2 * (q := r.normal(size=4000)))))
    X = np.column_stack([np.ones(4000), q])
    b = stats.logit(X, z.astype(float))
    yield "logistic regression: the score is zero at the answer", np.abs(X.T @ (z - 1 / (1 + np.exp(-X @ b)))).max() < 1e-4 and abs(b[1] - 1.2) < 0.15
    p, (lo, hi) = stats.correlation(0.5, 28)
    yield "correlation interval by Fisher's z", close(p, 0.00673, 2e-3) and close(lo, 0.156, 2e-2) and close(hi, 0.736, 2e-2)
    from .cause import within
    u, t = np.repeat(np.arange(30), 6), np.tile(np.arange(6), 30)
    d = ((u < 15) & (t >= 3)).astype(float)
    y = r.normal(size=180) + u * 0.3 + t + 2 * d
    dummies = np.column_stack([d, *[(u == i) for i in range(30)], *[(t == i) for i in range(1, 6)]]).astype(float)
    yield "difference in differences against all the dummies", close(within(y, d, u, t)[0], np.linalg.lstsq(dummies, y, rcond=None)[0][0], 1e-8)
    hit = 0
    for i in range(400):  # looking after every 100 rows, 20 times, at nothing
        s = np.cumsum(r.normal(size=2000)) - np.cumsum(r.normal(size=2000))
        n = np.arange(100, 2001, 100)
        hit += any(stats.always_valid(s[k - 1] / k, (2 / k) ** 0.5, 0.1) < 0.05 for k in n)
    yield f"always-valid p with 20 looks: {hit} of 400 false alarms", hit <= 30
    hit = sum(stats.psi(np.full(10, 0.1), np.bincount(r.integers(0, 10, 300), minlength=10) / 300, 5000, 300) > 0.1 for _ in range(300))
    yield "drift of the same data", hit <= 3
    base, moved = np.full(10, 0.1), np.diff(st.norm.cdf(st.norm.ppf(np.linspace(0, 1, 11)) - 0.5))
    yield "drift of half a standard deviation is near 0.25 (its square)", abs(stats.psi(base, moved, 10**6, 10**6) - 0.25) < 0.02


def words(_):
    from .common import num, pct
    from .report import near
    yield "numbers as words", [num(550.4, 3), num(0.7938, 3), num(12345.6), num(1234567), num(-0.05), num(100.0), num(0.00001234)] == ["550", "0.794", "12,346", "1,234,567", "-0.05", "100", "1.2e-05"]
    r = np.random.default_rng(1)
    yield "a rounded number is always near its value", all(near(num(v, d).lstrip("-"), v) for v in (r.lognormal(0, 6, 3000)).tolist() for d in (3, 4) if 1e-3 < v < 1e12)
    yield "shares as words", [pct(0.123), pct(0.5), pct(0.0004), pct(1.0)] == ["12.3%", "50%", "under 0.1%", "100%"]


def graphs(_):
    from .graph import Graph
    seen = {"x", "y", "z", "m", "c", "a", "b"}
    g = Graph("z -> x, z -> y, x -> m -> y")
    yield "confounder in, mediator out", g.adjust("x", "y", seen) == ["z"] and "mediator" in g.why_not("x", "y", ["z"])["m"]
    g = Graph("a -> x, a -> c, b -> c, b -> y, x -> y")
    yield "M-shape: hold nothing fixed, c is a collider", g.adjust("x", "y", seen) == [] and "collider" in g.why_not("x", "y", [])["c"]
    g = Graph("x -> c, y -> c, x -> y")
    yield "result of the outcome", "result" in g.why_not("x", "y", [])["c"]
    g = Graph("x <-> y, x -> y")
    yield "unmeasured: no set works", g.adjust("x", "y", seen) is None
    g = Graph("u -> x, u -> y, x -> y, a -> x")
    yield "a hidden node by its name", g.adjust("x", "y", seen) is None
    # Pearl, Causality, figure 3.4: {X3, X4} and {X4, X5} work, {X4} alone doesn't
    g = Graph("X1->X3, X1->X4, X2->X4, X2->X5, X3->Xi, X4->Xi, X4->Xj, X5->Xj, Xi->X6, X6->Xj")
    yield "Pearl's figure 3.4", g.works("Xi", "Xj", ["X3", "X4"]) and g.works("Xi", "Xj", ["X4", "X5"]) and not g.works("Xi", "Xj", ["X4"]) and not g.works("Xi", "Xj", ["X6", "X3", "X4"])
    # d-separation against linear data made by the graph: separated pairs don't correlate
    r, n = np.random.default_rng(3), 40000
    z, w = r.normal(size=n), r.normal(size=n)
    d = {"z": z, "w": w, "x": z + r.normal(size=n), "c": 0.6 * z + 1.3 * w + r.normal(size=n)}
    d["y"] = 0.9 * w + 0.8 * d["x"] + r.normal(size=n)
    g, ok = Graph("z->x, z->c, w->c, w->y, x->y"), True
    for a in d:
        for b in d:
            for k in d:
                if len({a, b, k}) == 3:
                    f = np.column_stack([np.ones(n), d[k]])
                    ra, rb = (v - f @ np.linalg.lstsq(f, v, rcond=None)[0] for v in (d[a], d[b]))
                    ok &= g.separated(a, b, [k]) == (abs(np.corrcoef(ra, rb)[0, 1]) < 0.025)
    yield "d-separation against data", ok
    yield "a circle is refused", refuses("cause", __file__, "--graph", "a->b, b->a", "--treatment", "a", "--outcome", "b")


def opening(tmp):
    import openpyxl
    book = openpyxl.Workbook()
    book.active.append(["Report 2024"]), book.active.append(["code", "amount", "day"])
    import datetime
    for i in range(30):
        book.active.append([f"{i:03d}", i * 1.5, datetime.datetime(2024, 1, 1 + i % 28)])
    book.save(tmp / "a.xlsx")
    r = run("look", tmp / "a.xlsx")
    yield "Excel: title row skipped, zeros kept, dates read", [c["type"] for c in r["columns"]] == ["VARCHAR", "DOUBLE", "DATE"] and r["tables"][0]["rows"] == 30
    db = sqlite3.connect(tmp / "b.db")
    db.execute("CREATE TABLE people (id INTEGER, city TEXT)"), db.executemany("INSERT INTO people VALUES (?, ?)", [(i, "Rom") for i in range(9)]), db.commit(), db.close()
    yield "SQLite", run("ask", tmp / "b.db", "--sql", "SELECT count(*), any_value(city) FROM people")["rows"] == [[9, "Rom"]]
    (tmp / "c.jsonl").write_text('{"a": 1, "b": {"c": 2}}\n{"a": 2, "b": {"c": 3}}\n')
    yield "JSON lines, nested kept as text", run("ask", tmp / "c.jsonl", "--sql", "SELECT sum(a) FROM c")["rows"][0][0] == 3
    (tmp / "d.csv").write_bytes("name;größe\nMüller;1,5\nJosé;2,5\n".encode("cp1252"))
    r = run("look", tmp / "d.csv")
    yield "Windows-1252 with semicolons", "encoding" in codes(r) and r["columns"][1]["column"] == "größe"
    (tmp / "e.csv").write_text("id,v\n" + "\n".join(f"{i},{i}" for i in range(50)) + "\n51,5,6,7\n")
    r = run("look", tmp / "e.csv")
    yield "a broken line is counted, not lost", "broken-lines" in codes(r, "bad") and r["tables"][0]["rows"] == 50
    (tmp / "f.csv").write_text("iso,n\nNA,1\nDE,2\nFR,3\nIT,4\nES,5\n")
    yield "NA is Namibia among country codes", run("ask", tmp / "f.csv", "--sql", "SELECT count(iso) FROM f")["rows"][0][0] == 5
    (tmp / "g[1].csv").write_text("a,b\n1,2\n")
    yield "brackets in a file name", run("ask", tmp / "g[1].csv", "--sql", "SELECT sum(b) FROM g_1")["rows"][0][0] == 2
    (tmp / "h.csv").write_text("")
    yield "an empty file is said plainly", refuses("look", tmp / "h.csv")
    (tmp / "i.csv").write_text("\ufeffwhen,x\n2024-01-05,1\n31/12/2024,2\n", encoding="utf-8")
    yield "two ways to write dates", "mixed-dates" in codes(run("look", tmp / "i.csv"), "bad")


def looking(tmp):
    for seed in range(3):
        p, planted = plant.shop(tmp, seed, dirty=True)
        got = codes(run("look", p), "bad", "warn")
        yield f"planted defects, missed {planted - got}", planted <= got
        d = read_json(data_dir() / "datasets" / f"{dataset_id(p)}.json")
        xray = {c["name"]: c for c in d["columns"]}
        seen = {c["name"] for c in d["columns"] for k in ("empty", "wrong", "twice") if len(c.get(k, "")) == 16 and c[k].strip("0")}
        yield f"the x-ray shows the sick columns, only {sorted(seen)}", len(xray) == d["tables"][0]["cols"] and {"price", "country", "parcel_cm", "shipped_date", "order_id", "amount"} <= seen and "twice" in xray["order_id"] and xray["price"]["level"] == "bad"
        p, _ = plant.shop(tmp, seed)
        got = codes(run("look", p), "bad")
        yield f"good data stays clean, but {got}", not got
        yield "and its x-ray has no wrong values", not any(k in c for c in read_json(data_dir() / "datasets" / f"{dataset_id(p)}.json")["columns"] for k in ("wrong", "twice"))
    for kind, want in (("dmy", set()), ("unclear", {"date-order"}), ("mixed", {"date-order"})):
        yield f"dates {kind}", codes(run("look", plant.dates(tmp, 1, kind)), "bad") == want
    r = np.random.default_rng(1)
    p = plant.save(tmp / "p.csv", ["contact", "iban", "n"], [[f"a{i}@example.org" for i in range(60)], ["GB82 WEST 1234 5698 7654 32"] * 60, r.integers(0, 9, 60)])
    x = run("look", p)
    yield "personal data named, never shown", "personal" in codes(x) and "example.org" not in str(x) and "WEST" not in str(x)
    x = run("ask", p, "--sql", "SELECT contact AS c, n FROM p LIMIT 2")
    yield "and hidden in answers", x["hidden"] == ["c"] and "example.org" not in str(x)
    a = plant.save(tmp / "customers.csv", ["id", "city"], [np.arange(500, 900), ["Oslo"] * 400])
    b = plant.save(tmp / "sales.csv", ["sale", "customer_id"], [np.arange(1000), r.integers(500, 910, 1000)])
    j = run("look", a, b)["joins"]
    yield "join found by content, orphans counted", len(j) == 1 and j[0]["from"] == "sales.customer_id" and j[0]["to"] == "customers.id" and j[0]["rows_without"] > 0


def asking(tmp):
    a = plant.save(tmp / "orders.csv", ["id", "customer", "total"], [[1, 2, 3], [1, 1, 2], [10, 20, 30]])
    b = plant.save(tmp / "items.csv", ["order_id", "sku", "customer"], [[1, 1, 2, 3], ["a", "b", "c", None], [1, 1, 1, 2]])
    ask = lambda sql, *more: run("ask", a, b, "--sql", sql, *more)
    yield "a sum over a join that repeats rows", "counted-twice" in codes(ask("SELECT sum(o.total) FROM orders o JOIN items i ON o.id = i.order_id"), "bad")
    yield "the other side's sum is fine", "counted-twice" not in codes(ask("SELECT count(i.sku) FROM orders o JOIN items i ON o.id = i.order_id"))
    yield "many to many", "join-multiplies" in codes(ask("SELECT count(*) FROM orders o JOIN items i ON o.customer = i.customer"), "bad")
    yield "one to one is fine", not codes(ask("SELECT sum(o.total) FROM orders o JOIN (SELECT order_id, count(*) n FROM items GROUP BY 1) i ON o.id = i.order_id"))
    yield "<> drops empty values", "filter-drops-empty" in codes(ask("SELECT count(*) FROM items WHERE sku <> 'a'"), "warn")
    yield "IS DISTINCT FROM doesn't", not codes(ask("SELECT count(*) FROM items WHERE sku IS DISTINCT FROM 'a'"))
    yield "NOT IN over empty values", "not-in-empty" in codes(ask("SELECT * FROM orders WHERE 'x' NOT IN (SELECT sku FROM items)"), "bad")
    for bad in ("DROP TABLE orders", "SELECT 1; DROP TABLE orders", "COPY orders TO 'x.csv'", "ATTACH 'x.db'", "SET threads = 1", "SELECT * FROM read_csv('/etc/hosts')", f"SELECT * FROM read_text('{Path(__file__).as_posix()}')", "INSTALL httpfs"):
        yield f"refused: {bad[:30]}", refuses("ask", a, "--sql", bad)
    import duckdb
    parquet = tmp / "p.parquet"
    duckdb.execute(f"COPY (SELECT range a FROM range(5)) TO '{parquet.as_posix()}'")
    was, copy = parquet.read_bytes(), f"WITH w AS (COPY (SELECT 1 z) TO '{parquet}' (FORMAT parquet, USE_TMP_FILE false)) SELECT * FROM w"
    for how, bad in (("in a WITH", copy), ("deeper", f"SELECT (SELECT max(z) FROM ({copy}) x(z))"), ("in a text", "SELECT * FROM query('" + copy.replace("'", "''") + "')")):
        yield f"a write {how} is refused, the source stays", refuses("ask", parquet, "--sql", bad) and parquet.read_bytes() == was
    yield "WITH, UNION and recursion may read", ask("WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 3) SELECT count(*) FROM r UNION SELECT 4")["rows"]
    n = plant.save(tmp / "big.csv", ["k"], [np.arange(100000)])
    yield "every row with every row is refused", refuses("ask", n, "--sql", "SELECT count(*) FROM big a, big b WHERE a.k < b.k")


def cleaning(tmp):
    src, _ = plant.shop(tmp, 5, dirty=True)
    before = Path(src).read_bytes()
    rec = {"source": "orders.csv", "output": "clean.csv", "steps": [{"do": "trim"}, {"do": "missing", "columns": ["price"], "values": [-999]}, {"do": "number", "columns": ["amount"]}, {"do": "map", "column": "country", "values": {"germany": "Germany", "FRANCE": "France"}},
           {"do": "dedupe", "by": ["order_id"], "keep": "first"}, {"do": "derive", "name": "metres", "sql": "CASE WHEN parcel_cm < 3 THEN parcel_cm ELSE parcel_cm / 100 END"}, {"do": "drop_rows", "where": "shipped_date < order_date", "why": "shipped before it was ordered"}]}
    write_json(tmp / "r.json", rec)
    r = run("clean", "run", tmp / "r.json")
    out, gone = (list(csv.DictReader(open(tmp / f, encoding="utf-8"))) for f in ("clean.csv", "clean.dropped.csv"))
    yield "rows add up in the files themselves", len(out) + len(gone) == r["rows_in"] and len(out) == r["rows_out"]
    yield "each dropped row has its reason", all(g["why"] for g in gone) and {g["step"] for g in gone} == {"5", "7"}
    yield "the source isn't touched", Path(src).read_bytes() == before
    yield "money signs became numbers", all(float(o["amount"]) > 0 for o in out)
    yield "run again gives the same file", run("clean", "run", tmp / "r.json")["sha256"] == r["sha256"]
    left = codes(run("look", tmp / "clean.csv"), "bad")
    yield f"planted defects are gone, left {left}", left <= {"time-gap", "two-units"}
    for step in ({"do": "number", "columns": ["wrapping"]}, {"do": "drop_rows", "where": "price < 0"}, {"do": "drop_rows", "where": "1=1); DROP TABLE s0; --", "why": "x"}, {"do": "nonsense"}, {"do": "trim", "columns": ["nope"]}):
        write_json(tmp / "bad.json", {"source": "orders.csv", "output": "x.csv", "steps": [step]})
        yield f"refused: {step}"[:60], refuses("clean", "run", tmp / "bad.json") and not (tmp / "x.csv").exists()
    write_json(tmp / "bad.json", {"source": "orders.csv", "output": "orders.csv", "steps": []})
    yield "never over the source", refuses("clean", "run", tmp / "bad.json")
    (tmp / "x.dropped.csv").write_text("somebody's own")
    write_json(tmp / "bad.json", {"source": "orders.csv", "output": "x.csv", "steps": []})
    yield "never over somebody's file for dropped rows", refuses("clean", "run", tmp / "bad.json") and (tmp / "x.dropped.csv").read_text() == "somebody's own"
    (tmp / "eu.csv").write_text('v,d\n"1.234,50",31/12/2024\n"7,25",2024-02-01\n(3),01/02/2024\n')
    write_json(tmp / "eu.json", {"source": "eu.csv", "output": "eu.clean.csv", "steps": [{"do": "number", "columns": ["v"], "decimal": ","}, {"do": "date", "columns": ["d"], "order": "dmy"}]})
    run("clean", "run", tmp / "eu.json")
    yield "decimal commas and mixed dates", [(float(x["v"]), x["d"]) for x in csv.DictReader(open(tmp / "eu.clean.csv"))] == [(1234.5, "2024-12-31"), (7.25, "2024-02-01"), (-3.0, "2024-02-01")]
    run("clean", "suggest", src, "--out", tmp / "s.json")
    yield "a draft names the steps", {"missing", "number", "map", "dedupe"} <= {s["do"] for s in read_json(tmp / "s.json")["steps"]}


def contracts(tmp):
    good, _ = plant.shop(tmp, 1, name="v1.csv")
    book = tmp / "c.json"
    run("contract", "learn", good, "--contract", book)
    check = lambda f: run("contract", "check", f, "--contract", book, "--any-age")
    for seed in (2, 3, 4):
        r = check(plant.shop(tmp, seed, name="v2.csv")[0])
        yield f"a new good version passes, but {codes(r, 'bad', 'warn')}", not codes(r, "bad", "warn")
    yield "a negative price is caught, however few", "range" in codes(check(_one_negative(tmp)), "warn", "bad")
    yield "price in cents", {"range", "drift"} <= codes(check(plant.shop(tmp, 5, name="v3.csv", shift=100)[0]), "bad")
    yield "prices up by a third", "drift" in codes(check(plant.shop(tmp, 5, name="v3.csv", shift=1.35)[0]))
    yield "a tenth of the rows", "volume" in codes(check(plant.shop(tmp, 5, name="v3.csv", n=300)[0]), "bad")
    r = check(plant.shop(tmp, 5, name="v3.csv", dirty=True)[0])
    yield "a dirty version", {"not-unique", "new-values", "type"} <= codes(r)
    yield "no dirty teacher", refuses("contract", "learn", plant.shop(tmp, 5, name="v3.csv", dirty=True)[0], "--contract", tmp / "d.json")


def _one_negative(tmp):
    p = Path(plant.shop(tmp, 3, name="v4.csv")[0])
    lines = p.read_text(encoding="utf-8").splitlines()
    row = lines[7].split(",")
    row[4] = "-3"
    p.write_text("\n".join([*lines[:7], ",".join(row), *lines[8:]]) + "\n", encoding="utf-8")
    return p


def testing(tmp):
    r = run("test", plant.simpson(tmp, 1), "--outcome", "recovered", "--by", "treated")
    yield "Simpson's reversal", "turns-round" in codes(r, "bad") and r["state"] == "misleading" and r["effect"] < 0 < r["result"]["inside"]["effect"]
    text = Path(tmp / "clinic.csv").read_text(encoding="utf-8").splitlines()
    (tmp / "echo.csv").write_text("\n".join([text[0] + ",well"] + [x + (",yes" if x.split(",")[2] == "1" else ",no") for x in text[1:]]) + "\n", encoding="utf-8")
    r = run("test", tmp / "echo.csv", "--outcome", "recovered", "--by", "treated", "--no-record")
    yield "a second name of the outcome isn't an explanation", r["result"]["inside"]["column"] == "severity"
    r = run("test", plant.clicks(tmp, 2, 0), "--outcome", "seconds", "--by", "page", "--no-record")
    yield "rows of one person aren't people", "rows-not-independent" in codes(r)
    r = run("test", plant.experiment(tmp, 3, 2.0), "--outcome", "spend", "--by", "variant", "--experiment", "--no-record")
    yield "a true effect holds, and is in its interval", r["state"] == "holds" and r["ci"][0] < 2 < r["ci"][1]
    r = run("test", plant.before_after(tmp, 4), "--outcome", "score_before", "--after", "score_after", "--where", "score_before < 48", "--no-record")
    yield "regression to the mean", r["state"] == "not shown" and "back-to-the-middle" in codes(r) and abs(r["result"]["by_itself"] - r["effect"]) < 1.5
    r = run("test", plant.noise(tmp, 5), "--outcome", "sales", "--screen")
    yield "40 noise columns: none holds", r["tries"] == 40 and not any(s["state"] == "holds" for s in r["screen"])
    r = run("test", tmp / "noise.csv", "--outcome", "sales", "--by", "habit_1", "--where", "habit_2 > 0")
    yield "the ledger goes on counting", r["tries"] == 41 and run("test", tmp / "noise.csv", "--outcome", "sales", "--by", "habit_1", "--where", "habit_2 > 0")["tries"] == 41
    for n in (400, 500):
        plant.save(tmp / "grow.csv", ["x", "g"], [np.random.default_rng(1).normal(size=n), np.arange(n) % 2])
        r = run("test", tmp / "grow.csv", "--outcome", "x", "--by", "g")
    yield "looking again at a growing file", "looked-before" in codes(r) and r["tries"] == 2
    t = np.arange(300)
    q = np.random.default_rng(6)
    plant.save(tmp / "series.csv", ["day", "storks", "births"], [[plant.day(i) for i in t], np.cumsum(q.normal(0.3, 1, 300)), np.cumsum(q.normal(0.3, 1, 300))])
    yield "two things that both grow", "both-drift" in codes(run("test", tmp / "series.csv", "--outcome", "births", "--by", "storks"), "bad")
    r = run("ab", plant.experiment(tmp, 7, 1.0), "--variant", "variant", "--metric", "spend", "--pre", "spend_before", "--unit", "user_id", "--no-record")
    yield "A/B: CUPED finds a small effect", r["state"] == "holds" and r["result"]["cuped"] > 0.3 and r["ci"][0] < 1 < r["ci"][1]
    r = run("ab", plant.experiment(tmp, 8, 1.0, broken=True), "--variant", "variant", "--metric", "spend", "--no-record")
    yield "A/B: a wrong split is a broken experiment", r["state"] == "invalid" and "wrong-split" in codes(r)
    yield "a label isn't a group", refuses("test", tmp / "experiment.csv", "--outcome", "spend", "--by", "nope")
    r = run("test", plant.experiment(tmp, 9, 0.0, n=20000), "--outcome", "spend", "--by", "variant", "--experiment", "--matters", "1", "--no-record")
    yield "no effect that matters is a finding", r["state"] in ("no effect that matters", "too small")


def causes(tmp):
    ask = lambda f, *more: run("cause", f, "--graph", plant.HEALTH, "--treatment", "pill", "--outcome", "pressure", "--no-record", *more)
    r = ask(plant.health(tmp, 1, 0.0), "--negative", "shoe")
    yield "coincidence: raw link, no effect left", r["state"] == "no effect shown" and r["raw"]["ci"][0] > 0 and set(r["hold"]) == {"age", "smoker"}
    yield "kidney is not to be held fixed", "result" in r["avoid"]["kidney"]
    r = ask(plant.health(tmp, 2, 5.0), "--negative", "shoe")
    yield "a true effect of 5, by three ways", r["state"] == "fits a cause" and all(m["ci"][0] < 5 < m["ci"][1] for m in r["methods"]) and len(r["methods"]) == 3
    r = ask(plant.hidden(tmp, 3), "--negative", "shoe")
    yield "a hidden cause is caught by the negative control", r["state"] == "association only"
    r = run("cause", tmp / "health.csv", "--graph", plant.HEALTH + ", genes -> pill, genes -> pressure", "--treatment", "pill", "--outcome", "pressure", "--no-record")
    yield "unmeasured in the graph: association only", r["state"] == "association only" and r["level"] == "bad"
    r = run("cause", tmp / "health.csv", "--graph", "pill -> pressure, pill -> age", "--treatment", "pill", "--outcome", "pressure", "--no-record")
    yield "a graph the data contradicts", r["state"] == "association only" and r["contradictions"]
    did = lambda f: run("cause", f, "--did", "--treatment", "new_till", "--outcome", "sales", "--unit", "shop", "--time", "month", "--start", "8", "--no-record")
    r = did(plant.panel(tmp, 4, effect=6))
    yield "difference in differences finds 6", r["state"] == "fits a cause" and r["ci"][0] < 6 < r["ci"][1]
    yield "and sees a trend from before", did(plant.panel(tmp, 5, trend=1.0))["state"] == "association only"


def leaks(tmp):
    want = {"rows": "same-rows", "near": "nearly-same-rows", "group": "shared-groups", "time": "time-overlap", "proxy": "tells-the-target", "gaps": "gaps-tell", "order": "order-tells", "future": "from-the-future"}
    for kind, code in want.items():
        a, b = plant.split(tmp, 1, kind)
        yield f"leak by {kind}", code in codes(run("leak", a, "--test", b, "--target", "defaulted", "--time", "applied"), "bad")
    for seed in range(3):
        a, b = plant.split(tmp, seed)
        r = run("leak", a, "--test", b, "--target", "defaulted", "--time", "applied")
        yield f"a clean split passes, but {codes(r, 'bad', 'warn')}", r["level"] == "ok"
    q = np.random.default_rng(2)
    words = np.array("the a cat dog sat ran fast slow red blue tree house river under over near old new big small".split())
    texts = [" ".join(q.choice(words, 25)) for _ in range(900)]
    plant.save(tmp / "t.csv", ["text", "y"], [texts[:700], q.integers(0, 2, 700)])
    near = [t.replace("cat", "cats", 1) for t in texts[:30]] + texts[700:]
    plant.save(tmp / "u.csv", ["text", "y"], [near, q.integers(0, 2, len(near))])
    yield "nearly the same texts", {"nearly-same-text", "same-text"} & codes(run("leak", tmp / "t.csv", "--test", tmp / "u.csv", "--target", "y"), "bad")


def reports(tmp):
    from .common import seal
    p, _ = plant.shop(tmp, 1)
    run("look", p)
    r = run("finding", "add", "--say", "Average price is {value}", "--evidence", tmp, "--", "ask", p, "--sql", "SELECT avg(price) FROM orders")["finding"]
    yield "a finding from a query", r["trust"] == "strong" and abs(r["value"] - float(np.mean([float(x["price"]) for x in csv.DictReader(open(p, encoding="utf-8"))]))) < 1e-9
    yield "a number typed by hand is refused", refuses("finding", "add", "--say", "Average price is 99", "--", "ask", p, "--sql", "SELECT avg(price) FROM orders")
    run("finding", "add", "--say", "France differs by {value}", "--", "test", p, "--outcome", "price", "--by", "country", "--where", "country IN ('France', 'Spain')")
    yield "both come out again", run("rederive")["level"] == "ok" and run("rederive", "--evidence", tmp)["level"] == "ok"
    e = tmp / "mnm-evidence" / "data-detective" / f"{r['id']}.json"
    rec = read_json(e)
    yield "the seal fits, paths are relative", seal(rec) == rec["seal"] and rec["inputs"][0]["path"] == "orders.csv"
    theirs = tmp / "theirs.txt"  # a proof out of a stranger's repo must not write, whatever its command says
    theirs.write_text("mine")
    evil = {**rec, "id": "evil", "argv": ["contract", "--json", "learn", "orders.csv", "--force", "--contract", str(theirs)]}
    write_json(e.with_name("evil.json"), {**evil, "seal": seal(evil)})
    yield "a proof can't write a file", run("rederive", "--evidence", tmp)["level"] == "bad" and theirs.read_text() == "mine"
    e.with_name("evil.json").unlink()
    (tmp / "evil.svg").write_text('<svg xmlns="x"></svg><iframe srcdoc="x"></iframe>')
    yield "only charts of this tool go in a report", refuses("report", "build", "--out", tmp / "r.html", "--charts", tmp / "evil.svg")
    run("report", "build", "--out", tmp / "r.md"), run("report", "build", "--out", tmp / "r.html")
    yield "the report carries the tag", f"[dd:{r['id']}]" in (tmp / "r.md").read_text(encoding="utf-8")
    c = run("chart", p, "--sql", "SELECT country, avg(price) + 1000 FROM orders GROUP BY 1", "--kind", "bar", "--title", "Price <by> country", "--out", tmp / "c.svg")
    svg = Path(c["path"]).read_text(encoding="utf-8")
    import xml.dom.minidom
    xml.dom.minidom.parseString(svg)
    yield "its own charts do go in", run("report", "build", "--out", tmp / "r.html", "--charts", c["path"])["level"] == "ok"
    yield "bars start at zero, text is escaped", ">0</text>" in svg and "&lt;by&gt;" in svg
    with open(p, "a", encoding="utf-8") as f:
        f.write("9999,1,2024-01-01,2024-01-02,5,1,France,170,own,5\n")
    yield "changed data is noticed", run("rederive")["level"] == "bad" and refuses("report", "build", "--out", tmp / "r.md")


def rates(tmp, n, part=1, parts=1):
    """How often each referee catches a planted fault, and how often it cries for nothing."""
    out, turn = [], iter(range(10**6))
    mine = lambda: next(turn) % parts == part - 1

    def rate(name, planted, clean):
        if not mine():
            return
        a = sum(planted(i) for i in range(n)) if planted else None
        b = sum(clean(i + 1000) for i in range(n)) if clean else None
        out.append({"referee": name, "caught": a, "false_alarms": b, "of": n})
    t = lambda f, *a: run("test", f, "--no-record", *a)
    look_, seen, false = run, {}, {}
    here = mine()
    for i in range(n if here else 0):
        p, planted = plant.shop(tmp, i, dirty=True)
        got = codes(look_("look", p, "--no-record"), "bad", "warn")
        for c in planted:
            seen[c] = seen.get(c, 0) + (c in got)
        got = codes(look_("look", plant.shop(tmp, i + 1000)[0], "--no-record"), "bad", "warn") - {"personal"}
        false["any"] = false.get("any", 0) + bool(got)
        for c in got:
            false[c] = false.get(c, 0) + 1
    if here:
        out.append({"referee": f"look: all planted defects ({', '.join(f'{k} {v}' for k, v in sorted(seen.items()))})", "caught": min(seen.values()), "false_alarms": false["any"], "of": n})
    simp = lambda f: "turns-round" in codes(t(f, "--outcome", "recovered", "--by", "treated"))
    rate("Simpson reversal", lambda i: simp(plant.simpson(tmp, i)), lambda i: "turns-round" in codes(t(plant.health(tmp, i, 5.0), "--outcome", "pressure", "--by", "pill")))
    state = lambda r: r["state"] == "holds"
    ex = ("--outcome", "spend", "--by", "variant", "--experiment")
    rate("test: true effect of 0.17 sd, 4,000 rows / no effect", lambda i: state(t(plant.experiment(tmp, i, 2.0), *ex)), lambda i: state(t(plant.experiment(tmp, i), *ex)))
    cl = ("--outcome", "seconds", "--by", "page")
    rate("test: clustered rows, effect of 4 / none (300 people, 20 rows each)", lambda i: state(t(plant.clicks(tmp, i, 4.0), *cl)), lambda i: state(t(plant.clicks(tmp, i), *cl)))
    ns = [run("test", plant.noise(tmp, i), "--outcome", "sales", "--screen", "--no-record") for i in range(n)] if mine() else []
    if ns:
        out.append({"referee": "test --screen: 40 noise columns, any that 'holds'", "caught": None, "false_alarms": sum(any(s["state"] == "holds" for s in r["screen"]) for r in ns), "of": n, "raw": float(np.mean([sum(s["p"] < 0.05 for s in r["screen"]) for r in ns]))})
    rate("regression to the mean", lambda i: "back-to-the-middle" in codes(t(plant.before_after(tmp, i), "--outcome", "score_before", "--after", "score_after", "--where", "score_before < 48")), lambda i: "back-to-the-middle" in codes(t(plant.before_after(tmp, i, 3.0), "--outcome", "score_before", "--after", "score_after")))
    ab = lambda f: run("ab", f, "--variant", "variant", "--metric", "spend", "--pre", "spend_before", "--no-record")
    rate("ab: broken split (12% missing on one side)", lambda i: ab(plant.experiment(tmp, i, 0, broken=True))["state"] == "invalid", lambda i: ab(plant.experiment(tmp, i, 0))["state"] == "invalid")
    rate("ab: true effect of 1 with CUPED / none", lambda i: state(ab(plant.experiment(tmp, i, 1.0))), lambda i: state(ab(plant.experiment(tmp, i))))
    cs = lambda f, *m: run("cause", f, "--graph", plant.HEALTH, "--treatment", "pill", "--outcome", "pressure", "--negative", "shoe", "--no-record", *m)["state"]
    rate("cause: true effect of 5 / confounded, no effect", lambda i: cs(plant.health(tmp, i, 5.0)) == "fits a cause", lambda i: cs(plant.health(tmp, i, 0.0)) == "fits a cause")
    rate("cause: hidden cause seen by the negative control", lambda i: cs(plant.hidden(tmp, i)) == "association only", lambda i: cs(plant.health(tmp, i, 5.0)) == "association only")
    dd = lambda f: run("cause", f, "--did", "--treatment", "new_till", "--outcome", "sales", "--unit", "shop", "--time", "month", "--start", "8", "--no-record")["state"]
    rate("cause --did: true effect of 6 / none", lambda i: dd(plant.panel(tmp, i, effect=6)) == "fits a cause", lambda i: dd(plant.panel(tmp, i)) == "fits a cause")
    rate("cause --did: other trend before / same trend", lambda i: dd(plant.panel(tmp, i, trend=1.0)) == "association only", lambda i: dd(plant.panel(tmp, i, effect=6)) == "association only")
    lk = lambda i, k: run("leak", plant.split(tmp, i, k)[0], "--test", tmp / "test.csv", "--target", "defaulted", "--time", "applied", "--no-record")["level"] == "bad"
    for k in ("rows", "near", "group", "time", "proxy", "gaps", "order", "future"):
        rate(f"leak by {k}", lambda i: lk(i, k), None)
    rate("leak: a clean split", None, lambda i: lk(i, None))
    book = tmp / "book.json"
    run("contract", "learn", plant.shop(tmp, 1, name="v1.csv")[0], "--contract", book, "--no-record")
    ck = lambda i, **k: bool(codes(run("contract", "check", plant.shop(tmp, i, name="v2.csv", **k)[0], "--contract", book, "--any-age", "--no-record"), "bad", "warn"))
    rate("contract: prices up 35% / a normal new version", lambda i: ck(i, shift=1.35), lambda i: ck(i))
    lines = ["REFEREE | CAUGHT | FALSE ALARMS"] + [f"{o['referee']} | {'' if o['caught'] is None else str(o['caught']) + ' of ' + str(n)} | {'' if o['false_alarms'] is None else str(o['false_alarms']) + ' of ' + str(n)}" + (f" (raw p < 0.05: {o['raw']:.1f} of 40 on average)" if "raw" in o else "") for o in out]
    return answer("selftest", "ok", f"{len(out)} referees, {n} runs each. {false}", lines, None, rates=out, look_false=false)
