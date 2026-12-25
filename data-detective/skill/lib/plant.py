"""Datasets made up with a known truth, so every referee here can be held against it. No real data, no real people."""
import csv, datetime
from pathlib import Path
import numpy as np


def save(path, names, columns):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(names)
        w.writerows(zip(*[["" if v is None else v for v in (c.tolist() if hasattr(c, "tolist") else c)] for c in columns]))
    return str(path)


def day(i, start=(2024, 1, 1)):
    return (datetime.date(*start) + datetime.timedelta(days=int(i))).isoformat()


def shop(folder, seed, dirty=False, n=3000, name="orders.csv", days=120, shift=1.0):
    """Orders of a shop. With `dirty` it has ten planted defects; without, only what real good data has too: skew, a few gaps, weekends."""
    r = np.random.default_rng(seed)
    when = np.sort(r.integers(0, days, n))
    price = np.round(r.lognormal(3, 0.5, n) * shift, 2)
    qty = r.poisson(2, n) + 1
    country = r.choice(["Germany", "France", "Spain", "Italy"], n, p=[0.4, 0.3, 0.2, 0.1]).astype(object)
    height = np.round(r.normal(170, 8, n), 1)
    ids, cust = np.arange(5000, 5000 + n), r.integers(1, 400, n)
    dates, note = [day(i) for i in when], [None if x < 0.03 else "gift" if x < 0.4 else "own" for x in r.random(n)]
    shipped = [day(i + 1 + d) for i, d in zip(when, r.integers(0, 6, n))]
    amount = [f"{a:.2f}" for a in price * qty]
    cols = [ids, cust, dates, shipped, price, qty, country, height, note, amount]
    planted = set()
    if dirty:
        cols[4] = np.where(r.random(n) < 0.01, -999, price)
        country[r.random(n) < 0.05] = "germany"
        country[r.random(n) < 0.02] = "FRANCE"
        cols[7] = np.where(r.random(n) < 0.08, np.round(height / 100, 2), height)
        cols[3] = [day(i - 20) if x < 0.01 else s for i, x, s in zip(when, r.random(n), shipped)]
        cols[9] = [f"${float(a):,.2f}" if x < 0.3 else a for a, x in zip(amount, r.random(n))]
        cols[8] = [None if c == "Spain" and x < 0.8 else m for c, x, m in zip(country, r.random(n), note)]
        keep = (when < 60) | (when > 66)
        cols = [[v for v, k in zip(c.tolist() if hasattr(c, "tolist") else c, keep) if k] for c in cols]
        for i in (10, 200, 900):  # the same order twice
            for c in cols:
                c.append(c[i])
        planted = {"code-for-unknown", "messy-categories", "two-units", "end-before-start", "dressed-numbers", "missing-by", "time-gap", "key-twice", "same-rows"}
    return save(Path(folder) / name, ["order_id", "customer_id", "order_date", "shipped_date", "price", "qty", "country", "parcel_cm", "wrapping", "amount"], cols), planted


def dates(folder, seed, kind):
    """kind: 'dmy' proves itself, 'unclear' has no day above 12, 'mixed' has both orders."""
    r = np.random.default_rng(seed)
    out = []
    for i in range(400):
        d, m = int(r.integers(1, 13 if kind == "unclear" else 29)), int(r.integers(1, 13))
        out.append(f"{m:02d}/{d:02d}/2024" if kind == "mixed" and i % 3 == 0 else f"{d:02d}/{m:02d}/2024")
    return save(Path(folder) / "dates.csv", ["visit", "score"], [out, np.round(r.normal(50, 9, 400), 2)])


def simpson(folder, seed, n=4000):
    """The treatment helps in mild and in severe cases, but severe cases get it more often, so overall it seems to harm."""
    r = np.random.default_rng(seed)
    severe = r.random(n) < 0.5
    treated = r.random(n) < np.where(severe, 0.8, 0.2)
    well = r.random(n) < np.where(severe, 0.3, 0.8) + 0.1 * treated
    return save(Path(folder) / "clinic.csv", ["case", "treated", "recovered", "severity"], [np.arange(n), treated.astype(int), well.astype(int), np.where(severe, "severe", "mild")])


def health(folder, seed, effect, n=3000, name="health.csv"):
    """Age moves both the pill and the pressure. effect 0: any link is coincidence. shoe_size is moved by age only: a negative control."""
    r = np.random.default_rng(seed)
    age, smoker = r.normal(50, 12, n), r.random(n) < 0.3
    pill = r.random(n) < 1 / (1 + np.exp(-(age - 50) / 12 - 0.7 * smoker + 0.3))
    pressure = 90 + 0.7 * age + 6 * smoker + effect * pill + r.normal(0, 9, n)
    kidney = 0.4 * pressure + 3 * pill + r.normal(0, 5, n)  # a result of both: holding it fixed misleads
    shoe = 38 + 0.05 * age + r.normal(0, 2, n)
    return save(Path(folder) / name, ["age", "smoker", "pill", "pressure", "kidney", "shoe"], [np.round(age, 1), smoker.astype(int), pill.astype(int), np.round(pressure, 2), np.round(kidney, 2), np.round(shoe, 1)])


HEALTH = "age -> pill, smoker -> pill, age -> pressure, smoker -> pressure, pill -> pressure, pill -> kidney, pressure -> kidney, age -> shoe"


def hidden(folder, seed, n=3000):
    """No effect, but something the data doesn't have moves pill, pressure and the negative control."""
    r = np.random.default_rng(seed)
    u, age = r.normal(0, 1, n), r.normal(50, 12, n)
    pill = r.random(n) < 1 / (1 + np.exp(-u - (age - 50) / 15))
    return save(Path(folder) / "hidden.csv", ["age", "smoker", "pill", "pressure", "kidney", "shoe"], [np.round(age, 1), (r.random(n) < 0.3).astype(int), pill.astype(int), np.round(90 + 0.7 * age + 5 * u + r.normal(0, 9, n), 2), np.round(r.normal(50, 5, n), 2), np.round(38 + 0.05 * age + 0.8 * u + r.normal(0, 2, n), 2)])


def noise(folder, seed, k=40, n=500):
    r = np.random.default_rng(seed)
    return save(Path(folder) / "noise.csv", ["sales", *[f"habit_{i + 1}" for i in range(k)]], [np.round(r.normal(100, 15, n), 3), *[np.round(r.normal(0, 1, n), 4) if i % 2 else (r.random(n) < 0.5).astype(int) for i in range(k)]])


def clicks(folder, seed, effect=0.0, people=300, each=20):
    """Many rows for each person. The page is drawn per person, so rows of one aren't independent."""
    r = np.random.default_rng(seed)
    page = np.repeat(r.random(people) < 0.5, each)
    taste = np.repeat(r.normal(0, 8, people), each)
    return save(Path(folder) / "clicks.csv", ["user_id", "page", "seconds"], [np.repeat(np.arange(people), each), np.where(page, "new", "old"), np.round(40 + taste + effect * page + r.normal(0, 8, people * each), 2)])


def experiment(folder, seed, effect=0.0, n=4000, broken=False):
    r = np.random.default_rng(seed)
    new, before = r.random(n) < 0.5, r.gamma(4, 5, n)
    after = 5 + 0.8 * before + effect * new + r.normal(0, 6, n)
    keep = ~(broken & new & (r.random(n) < 0.12))
    return save(Path(folder) / "experiment.csv", ["user_id", "variant", "spend", "spend_before"], [np.arange(n)[keep], np.where(new, "new", "control")[keep], np.round(after, 2)[keep], np.round(before, 2)[keep]])


def before_after(folder, seed, effect=0.0, n=1500):
    r = np.random.default_rng(seed)
    skill = r.normal(60, 8, n)
    return save(Path(folder) / "course.csv", ["score_before", "score_after"], [np.round(skill + r.normal(0, 8, n), 1), np.round(skill + effect + r.normal(0, 8, n), 1)])


def panel(folder, seed, effect=0.0, trend=0.0, units=60, times=12, start=8):
    """Shops over months, half of them get a new till from month 8."""
    r = np.random.default_rng(seed)
    rows = []
    for u in range(units):
        base, on = r.normal(100, 10), u % 2 == 0
        for t in range(1, times + 1):
            rows.append((u, int(on), t, round(base + 2 * t + (trend * t + effect * (t >= start)) * on + r.normal(0, 4), 2)))
    return save(Path(folder) / "shops.csv", ["shop", "new_till", "month", "sales"], list(zip(*rows)))


def split(folder, seed, leak=None, n=3000):
    """Loans split into train and test. leak: rows, near, group, time, proxy, gaps, order, future, or None for a clean one."""
    r = np.random.default_rng(seed)
    person = np.repeat(np.arange(n // 3), 3)[:n]
    income, debt, years = r.lognormal(10, 0.5, n), r.gamma(2, 3000, n), r.normal(10, 4, n)
    risk = 0.9 * (debt / 6000 - 1) - 0.8 * (np.log(income) - 10) + r.normal(0, 1, n)
    bad = (risk > np.quantile(risk, 0.7)).astype(int)
    when = person // 2 % 500
    test = when >= 400
    if leak == "group":
        test = r.random(n) < 0.2
    if leak == "time":
        g = r.random(n // 3) < 0.2
        test = g[person]
    ids = r.permutation(n)
    if leak == "order":
        ids = np.argsort(np.argsort(bad + r.normal(0, 0.3, n)))
    cols = {"loan_id": ids, "customer_id": person, "applied": [day(i) for i in when], "income": np.round(income, 2), "debt": np.round(debt, 2), "years": np.round(years, 2), "city": r.choice(["Oslo", "Rome", "Lyon", "Bonn"], n), "defaulted": bad}
    if leak == "proxy":
        cols["status_code"] = np.where(bad == 1, r.choice([7, 8], n), r.choice([1, 2, 3], n))
    if leak == "gaps":
        cols["agent_note"] = [f"n{int(x)}" if b else None for b, x in zip(bad, r.integers(0, 9, n))]
    if leak == "future":
        cols["review_day"] = [day(i + 40) for i in when]
    rows = list(zip(*[c.tolist() if hasattr(c, "tolist") else c for c in cols.values()]))
    a, b = [x for x, t in zip(rows, test) if not t], [x for x, t in zip(rows, test) if t]
    names = list(cols)
    if leak in ("rows", "near"):
        for i in range(len(b) // 10):
            x = list(a[int(r.integers(len(a)))])
            x[0], x[1], x[2] = b[i][0], b[i][1], b[i][2]
            if leak == "near":
                x[3:6] = [round(v * (1 + r.normal(0, 0.0003)), 4) for v in x[3:6]]
            b[i] = tuple(x)
        if leak == "rows":  # copies are equal in all but the label columns, as after a careless merge
            for i in range(len(b) // 10):
                b[i] = a[int(r.integers(len(a)))]
    return save(Path(folder) / "train.csv", names, list(zip(*a))), save(Path(folder) / "test.csv", names, list(zip(*b)))
