"""The first look at files: what is in them, and the few things that would make an answer wrong."""
import math, re
from collections import defaultdict
from .common import LEVELS, answer, num, pct, plain
from .files import MISSING, Workspace, lit, q
from .film import film

ID = re.compile(r"(^|[_\s])(id|uuid|guid|key|sku|ean|isbn|code|nr|no|number|ref)$|(?<=[a-z])(Id|ID|Key)$|^id[_\s]", re.I)
PEOPLE = [("email", r"e-?mail"), ("phone number", r"phone|mobile|telefon|\btel\b|fax"), ("name of a person", r"(first|last|full|sur|given|family|middle|customer|patient|user|contact|employee)[_\s]?name|^names?$|surname"),
          ("address", r"address|street|postal|post_?code|zip"), ("birth date", r"birth|\bdob\b"), ("government or account number", r"\bssn\b|social_?sec|passport|tax_?id|iban|national_?id|driver"), ("card number", r"card_?(no|num)|credit_?card"),
          ("IP address", r"(^|_)ip(_|$)|ip_?addr"), ("health or belief", r"diagnos|disease|religio|ethnic|sexual")]
SPOT = {"email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]{2,}"), "phone number": re.compile(r"(\+\d{1,3}[\s().-]*)(\(?\d{1,4}\)?[\s.-]*){2,5}|\(\d{3}\)\s?\d{3}-\d{4}|\d{3}-\d{3}-\d{4}"),
        "IP address": re.compile(r"((25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(25[0-5]|2[0-4]\d|1?\d?\d)"), "government or account number": re.compile(r"\d{3}-\d{2}-\d{4}|[A-Z]{2}\d{2}(\s?[A-Z0-9]{4}){3,7}(\s?[A-Z0-9]{1,3})?")}
MEANING = [("latitude", r"\blat(itude)?\b", (-90, 90)), ("longitude", r"\b(lon|lng|long)(gitude)?\b", (-180, 180)), ("year", r"\byear\b|\byr\b", (1000, 2200)), ("age in years", r"\bage\b", (0, 120)),
           ("percent (0 to 100)", r"percent|pct|\brate\b|share|ratio", (1.0001, 100)), ("fraction (0 to 1)", r"percent|pct|\brate\b|share|ratio|prob|score", (0, 1)), ("temperature in C", r"temp|celsius", (-60, 60)), ("temperature in F", r"temp|fahrenheit", (-60, 130)),
           ("temperature in K", r"temp|kelvin", (200, 400)), ("height in cm", r"height", (40, 230)), ("height in m", r"height", (0.3, 2.4)), ("weight in kg", r"weight", (0.3, 250)), ("money", r"price|cost|revenue|amount|salary|income|spend|sales|fee|usd|eur|gbp", None),
           ("seconds since 1970", r"time|date|ts|created|updated|at$", (6e8, 4e9)), ("milliseconds since 1970", r"time|date|ts|created|updated|at$", (6e11, 4e12)), ("milliseconds", r"ms$|millis|latency", None), ("seconds", r"sec(ond)?s?$|duration", None), ("bytes", r"bytes|size", None)]
LIMITS = [(r"\bage\b", 0, 120, "an age"), (r"\blat(itude)?\b", -90, 90, "a latitude"), (r"\b(lon|lng)(gitude)?\b|\blongitude\b", -180, 180, "a longitude"), (r"prob(ability)?\b", 0, 1, "a probability"), (r"percent(age)?\b|\bpct\b", -math.inf, 100, "a percentage"),
          (r"\b(price|qty|quantity|count|weight|height|distance|duration|age|size|length|visits|clicks|stock|units|num)\b", 0, math.inf, "never below zero, usually")]
SENTINELS = (-1, -9, -99, -999, -9999, -99999, 99, 999, 9999, 99999, 999999, 9999999)
PAIRS = [(r"start|begin|open|created|order|admit|hire|birth|from", r"end|finish|clos|updated|ship|deliver|discharge|leav|death|\bto\b")]
FIX = {"mixed-numbers": "clean: {\"do\": \"number\"}", "messy-categories": "clean: trim, then map or lower", "same-rows": "clean: {\"do\": \"dedupe\"}"}


def words(name):
    return re.sub(r"[_\W]+", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", name)).strip().lower()


def main(args):
    with Workspace(args.files, tables=args.table) as ws:
        report = [look_at(ws, t) for t in ws.tables]
        joins = find_joins(ws, report) if len(ws.tables) > 1 else []
        return tell(ws, report, joins, args)


class Seen:
    """What is known of one table while looking."""

    def __init__(self, t):
        self.t, self.issues, self.stats, self.keys, self.people, self.time, self.marks = t, [], {}, [], {}, None, []

    def say(self, level, code, text, where=None):
        self.issues.append({"level": level, "code": code, "table": self.t.name, "column": where, "text": plain(text, 260)})

    def mark(self, kind, where, cond):
        """Which rows it is about, for the x-ray on the dashboard. kind: wrong or twice; where: a column, or None for the whole row."""
        self.marks.append((kind, where, cond))


def look_at(ws, t):
    s = Seen(t)
    for level, code, text in t.notes:
        s.say(level, code, text)
    if not t.rows:
        s.say("bad", "no-rows", "There are columns but no rows")
        return s
    for step in (basics, personal, formats_, keys, missing, numbers, limits, categories, times):
        step(ws, t, s)
    return s


def basics(ws, t, s):
    n = q(t.name)
    for i in range(0, len(t.cols), 25):
        part, sel = t.cols[i:i + 25], []
        for c in part:
            k = q(c.name)
            sel += [f"count({k})", f"approx_count_distinct({k})", f"CAST(min({k}) AS VARCHAR)", f"CAST(max({k}) AS VARCHAR)"]
            sel += [f"avg({k})", f"stddev_samp(CAST({k} AS DOUBLE))", f"approx_quantile({k}, [0.01, 0.25, 0.5, 0.75, 0.99])", f"count(*) FILTER ({k} = 0)", f"count(*) FILTER ({k} < 0)"] if c.number else ["NULL"] * 5
        got = ws.rows(f"SELECT {', '.join(sel)} FROM (SELECT {', '.join(finite(c) for c in part)} FROM {n})")[0]
        for j, c in enumerate(part):
            f = got[j * 9:j * 9 + 9]
            v = lambda x: float(x) if x is not None else None
            s.stats[c.name] = dict(filled=f[0], different=min(f[1], f[0]), min=v(f[2]) if c.number else f[2], max=v(f[3]) if c.number else f[3], mean=v(f[4]), sd=v(f[5]), q=[v(x) for x in f[6]] if f[6] else None, zeros=f[7], below=f[8])
    if t.rows in (65535, 65536, 1048575, 1048576):
        s.say("bad", "cut-off", f"Exactly {t.rows:,} rows: that is where Excel stops, so the end of the data is probably missing")
    same = [c.name for c in t.cols if s.stats[c.name]["filled"] == t.rows and s.stats[c.name]["different"] == 1 and t.rows > 1]
    if same:
        s.say("note", "constant", f"Always the same value: {', '.join(same[:6])}")
    empty = [c.name for c in t.cols if not s.stats[c.name]["filled"]]
    if empty:
        s.say("warn", "empty-column", f"Completely empty: {', '.join(empty[:6])}")


def finite(c):
    """nan and infinity in a file would swallow every mean, so they count as missing here."""
    return f"CASE WHEN isfinite({q(c.name)}) THEN {q(c.name)} END AS {q(c.name)}" if c.type in ("DOUBLE", "FLOAT") else q(c.name)


def personal(ws, t, s):
    """Which columns look like data about people. Only the kind is told, never a value."""
    text = [c for c in t.cols if c.type == "VARCHAR"]
    rows = ws.rows(f"SELECT {', '.join(q(c.name) for c in text)} FROM {q(t.name)} USING SAMPLE reservoir(4000 ROWS) REPEATABLE (1)") if text else []
    for i, c in enumerate(text):
        values = [r[i] for r in rows if r[i]]
        for kind, rx in SPOT.items():
            if values and sum(bool(rx.fullmatch(v.strip())) for v in values) >= 0.3 * len(values):
                s.people[c.name] = kind
        if c.name not in s.people and values:
            if sum(card(v) for v in values) >= 0.3 * len(values):
                s.people[c.name] = "card number"
            elif sum(bool(SPOT["email"].search(v)) for v in values) >= max(2, 0.01 * len(values)):
                s.people[c.name] = "email inside text"
    for c in t.cols:
        for kind, rx in PEOPLE:
            if c.name not in s.people and re.search(rx, c.name, re.I) and not (kind == "name of a person" and s.stats[c.name]["different"] < 5) and c.type != "BOOLEAN":
                s.people[c.name] = kind
    if s.people:
        s.say("warn", "personal", "Likely about people (values are not shown): " + ", ".join(f"{k} ({v})" for k, v in list(s.people.items())[:8]) + ". Share totals, not rows")


def card(text):
    d = re.sub(r"[\s-]", "", text)
    if not re.fullmatch(r"\d{13,19}", d) or len(set(d)) < 4:
        return False
    total = sum(int(x) if i % 2 == 0 else sum(divmod(2 * int(x), 10)) for i, x in enumerate(reversed(d)))
    return total % 10 == 0 and d[0] in "3456"


def example(ws, t, s, c, cond, most=3):
    if c.name in s.people:
        return "values hidden"
    v = f"trim({q(c.name)})"
    got = ws.rows(f"SELECT {v}, count(*) FROM {t.raw} WHERE {q(c.name)} IS NOT NULL AND lower({v}) NOT IN ({', '.join(lit(m) for m in MISSING)}) AND {cond} GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT {most}")
    return ", ".join(f"'{plain(r[0], 24)}'" for r in got)


def formats_(ws, t, s):
    """Text columns that nearly are something else, and dates that can be read in two ways."""
    for c in t.cols:
        r = c.raw
        if not c.text or not r or not r["filled"]:
            continue
        n, v, name = r["filled"], f"trim({q(c.name)})", c.name
        if r["broken"]:
            s.say("warn", "broken-letters", f"{name}: {r['broken']:,} value(s) with broken letters, saved in one encoding and read in another", name)
        if r.get("namibia"):
            s.say("note", "na-is-a-value", f"{name}: 'NA' is kept as a value ({r['na']} times), because the column holds two-letter codes (Namibia)", name)
        if r["tokens"]:
            tok = [x[0] for x in ws.rows(f"SELECT DISTINCT {v} FROM {t.raw} WHERE {v} <> '' AND lower({v}) IN ({', '.join(lit(m) for m in MISSING)}) LIMIT 4")]
            s.say("note", "missing-words", f"{name}: {', '.join(repr(plain(x, 12)) for x in tok)} count as missing ({r['tokens']:,} times)", name)
        if r["iso"] == n and r["zone"] not in (0, n):
            s.say("bad", "mixed-zones", f"{name}: {r['zone']:,} times with a time zone, {n - r['zone']:,} without; kept as text", name)
        dates, nums = r["iso"] + r["slash"], r["num"] + r["dressed"]
        if r["slash"] and r["first"] and r["second"]:
            s.say("bad", "date-order", f"{name}: day/month and month/day are mixed ({r['first']:,} rows can only be day first, {r['second']:,} only month first); kept as text. {r['slash'] - r['first'] - r['second']:,} can't be told apart: ask where it came from", name)
        elif r["slash"] == n and not r["first"] and not r["second"]:
            s.say("bad", "date-order", f"{name}: 03/04 may be 3 April or March 4, no row decides it; kept as text. Ask, then use clean with \"date\"", name)
        elif r["slash"] == n:
            s.say("note", "date-read", f"{name}: read as {'day' if r['first'] else 'month'} first ({r['first'] or r['second']:,} rows prove it)", name)
        if dates == n and r["iso"] and r["slash"]:
            s.say("bad", "mixed-dates", f"{name}: two ways to write dates ({r['iso']:,} like 2024-01-31, {r['slash']:,} with day and month first); kept as text", name)
        elif 0.5 * n < dates < n:
            s.say("bad", "mixed-dates", f"{name}: {n - dates:,} of {n:,} are no dates, such as {example(ws, t, s, c, f'''TRY_CAST({v} AS TIMESTAMP) IS NULL AND NOT regexp_matches({v}, '^[0-9]+[/.-][0-9]')''')}; kept as text", name)
            s.mark("wrong", name, f"{v} IS NOT NULL AND TRY_CAST({v} AS TIMESTAMP) IS NULL AND NOT regexp_matches({v}, '^[0-9]+[/.-][0-9]')")
        if c.type == "VARCHAR" and dates < 0.5 * n:
            if r["sci"] and (ID.search(name) or r["sci"] > 0.2 * n):
                s.say("bad", "excel-numbers", f"{name}: {r['sci']:,} like 1.23E+11: Excel cut off the last digits, and they can't be brought back", name)
            elif r["num"] >= 0.5 * n and r["num"] + r["dressed"] < n and not r["zero"]:
                other = n - r["num"]
                s.say("bad", "mixed-numbers", f"{name}: numbers, but {other:,} of {n:,} are something else, such as {example(ws, t, s, c, f'TRY_CAST({v} AS DOUBLE) IS NULL')}; kept as text", name)
                s.mark("wrong", name, f"{v} IS NOT NULL AND TRY_CAST({v} AS DOUBLE) IS NULL")
            elif nums >= 0.5 * n and r["dressed"]:
                eu = " (decimal commas?)" if r["comma"] > 0.5 * r["dressed"] else ""
                s.say("warn", "dressed-numbers", f"{name}: numbers written with signs or separators{eu}, such as {example(ws, t, s, c, f'TRY_CAST({v} AS DOUBLE) IS NULL')}; kept as text", name)
                s.mark("wrong", name, f"{v} IS NOT NULL AND TRY_CAST({v} AS DOUBLE) IS NULL")
            elif r["zero"] and r["int"] == n:
                s.say("note", "leading-zeros", f"{name}: digits with leading zeros, kept as text so they aren't lost", name)
        if r["long"] and r["int"] + r["long"] >= 0.9 * n and c.type == "DOUBLE":
            s.say("bad", "long-numbers", f"{name}: numbers of 16 or more digits lose their end as a number", name)


def keys(ws, t, s):
    n = q(t.name)
    for c in t.cols:
        st, idlike = s.stats[c.name], bool(ID.search(c.name))
        if st["filled"] and st["different"] >= 0.85 * st["filled"] and (idlike or c.type in ("VARCHAR", "BIGINT", "INTEGER", "UUID")):
            exact = ws.one(f"SELECT count(DISTINCT {q(c.name)}) FROM {n}")[0]
            st["different"] = exact
            if exact == t.rows and t.rows > 1:
                s.keys.append(c.name)
            elif idlike and exact < st["filled"] and t.rows > 20 and exact >= 0.95 * st["filled"]:
                s.say("bad", "key-twice", f"{c.name} looks like the key, but {st['filled'] - exact:,} row(s) repeat one", c.name)
                s.mark("twice", c.name, f"{q(c.name)} IN (SELECT {q(c.name)} FROM {n} WHERE {q(c.name)} IS NOT NULL GROUP BY 1 HAVING count(*) > 1)")
            if idlike and exact == st["filled"] and st["filled"] < t.rows and st["filled"] > 0.9 * t.rows:
                s.say("warn", "key-empty", f"{c.name} looks like the key, but is empty in {t.rows - st['filled']:,} row(s)", c.name)
    s.keys.sort(key=lambda k: (not ID.search(k), [c.name for c in t.cols].index(k)))
    if not s.keys:
        cand = [c.name for c in t.cols if s.stats[c.name]["filled"] == t.rows and s.stats[c.name]["different"] > 1 and (ID.search(c.name) or c.time or (c.type == "VARCHAR" and s.stats[c.name]["different"] <= 2000))][:6]
        for i, a in enumerate(cand):
            for b in cand[i + 1:]:
                if not s.keys and s.stats[a]["different"] * s.stats[b]["different"] >= t.rows and ws.one(f"SELECT count(*) FROM (SELECT DISTINCT {q(a)}, {q(b)} FROM {n})")[0] == t.rows:
                    s.keys.append(f"{a} + {b}")
    if t.rows > 1 and len(t.cols) > 1:
        twice = t.rows - ws.one(f"SELECT count(DISTINCT hash({', '.join(q(c.name) for c in t.cols)})) FROM {n}")[0] if not s.keys else 0
        if twice:
            # With coarse columns some rows meet by chance; ten times the even chance allows for values that bunch up.
            few = twice <= 10 * t.rows**2 / 2 / math.prod(max(1, s.stats[c.name]["different"]) for c in t.cols)
            named = any(ID.search(c.name) and s.stats[c.name]["different"] >= 0.5 * s.stats[c.name]["filled"] for c in t.cols)  # with an id in it, a copy is a copy
            s.say("note" if few else "bad" if named else "warn", "same-rows", f"{twice:,} row(s) ({pct(twice / t.rows)}) are exact copies of another" + (", which can be normal with so few different values" if few else "" if named else ". Without a key nobody can tell whether they are the same thing twice"))
            if not few:
                every = ", ".join(q(c.name) for c in t.cols)
                s.mark("twice", None, f"hash({every}) IN (SELECT hash({every}) FROM {n} GROUP BY 1 HAVING count(*) > 1)")
        elif s.keys and not twice:
            rest = [c.name for c in t.cols if c.name not in s.keys]
            if len(rest) >= 3 and " + " not in s.keys[0] and any(s.stats[c]["different"] > 50 for c in rest):
                again = t.rows - ws.one(f"SELECT count(DISTINCT hash({', '.join(q(c) for c in rest)})) FROM {n}")[0]
                if 0 < again < 0.2 * t.rows and math.prod(max(1, s.stats[c]["different"]) for c in rest) > 1000 * t.rows:
                    s.say("warn", "same-but-key", f"{again:,} row(s) equal another in everything but {s.keys[0]}: the same thing entered twice?")


def missing(ws, t, s):
    n = q(t.name)
    holes = [c.name for c in t.cols if 0 < s.stats[c.name]["filled"] < t.rows]
    for name in holes:
        share = 1 - s.stats[name]["filled"] / t.rows
        if share >= 0.2:
            s.say("warn" if share >= 0.4 else "note", "missing", f"{name} is empty in {pct(share)} of the rows", name)
    if not holes:
        return
    holes = holes[:12]
    masks = ws.rows(f"SELECT {', '.join(f'({q(h)} IS NULL)' for h in holes)}, count(*) FROM {n} GROUP BY ALL ORDER BY count(*) DESC LIMIT 4000")
    count = lambda *hs: sum(r[-1] for r in masks if all(r[holes.index(h)] for h in hs))
    done = set()
    for a in holes:
        if a in done or count(a) < 5:
            continue
        group = [b for b in holes if b != a and b not in done and count(a, b) >= 0.95 * max(count(a), count(b))]
        if group and count(a) < 0.95 * t.rows:
            done |= {a, *group}
            s.say("note", "missing-together", f"Empty in the same rows: {', '.join([a, *group])} ({count(a):,} rows). One cause, probably")
    # Does being empty depend on another column? Then dropping those rows changes who is left.
    cats = [c for c in t.cols if 2 <= s.stats[c.name]["different"] <= 12 and s.stats[c.name]["filled"] > 0.9 * t.rows and not c.time][:8]
    for h in holes:
        gone = t.rows - s.stats[h]["filled"]
        if h in done and h not in [min(done)] or not 0.02 <= gone / t.rows <= 0.98:
            continue
        best = None
        for c in cats:
            if c.name == h:
                continue
            got = [r for r in ws.rows(f"SELECT {q(c.name)}, avg(({q(h)} IS NULL)::INT), count(*) FROM {n} WHERE {q(c.name)} IS NOT NULL GROUP BY 1") if r[2] >= 30]
            if len(got) > 1:
                lo, hi = min(got, key=lambda r: r[1]), max(got, key=lambda r: r[1])
                if hi[1] - lo[1] >= 0.25 and (best is None or hi[1] - lo[1] > best[0]):
                    best = (hi[1] - lo[1], c, lo, hi)
        if best:
            _, c, lo, hi = best
            hide = c.name in s.people
            s.say("warn", "missing-by", f"{h} is empty in {pct(hi[1])} of the rows where {c.name} is {'one value' if hide else plain(hi[0], 24)}, but {pct(lo[1])} where it is {'another' if hide else plain(lo[0], 24)}: leaving those rows out shifts every comparison", h)


def numbers(ws, t, s):
    n = q(t.name)
    for c in t.cols:
        st = s.stats[c.name]
        if not c.number or st["filled"] < 20 or st["different"] < 3 or (ID.search(c.name) and c.name in s.keys):
            continue
        k, name = f"CAST({q(c.name)} AS DOUBLE)", c.name
        lo, a, mid, b, hi = st["q"]
        wide = b - a
        # A code for "unknown" is far from the rest, and the same value again and again.
        codes = [r for r in ws.rows(f"SELECT {k}, count(*) FROM {n} WHERE {k} IN ({', '.join(map(str, SENTINELS))}) GROUP BY 1") if r[1] >= max(2, 0.001 * st["filled"])]
        found = []
        for v, times in codes:
            near = ws.one(f"SELECT min({k}), max({k}), approx_quantile({k}, 0.25), approx_quantile({k}, 0.75) FROM {n} WHERE {k} NOT IN ({', '.join(str(x[0]) for x in codes)})")
            if near[0] is None:
                continue
            room = max(near[3] - near[2], 1e-9)
            outside = (v < near[0] and (near[0] >= 0 or v < near[2] - 3 * room)) or (v > near[1] and v > near[3] + 3 * room)
            if outside:
                found.append(v)
                s.say("bad", "code-for-unknown", f"{name}: {num(v)} appears {times:,} times, far from the rest ({num(near[0])} to {num(near[1])}): surely a code for 'unknown'. It ruins every mean", name)
                s.mark("wrong", name, f"{k} = {v!r}")
        rest = f"{k} NOT IN ({', '.join(map(str, found))}) AND isfinite({k})" if found else f"isfinite({k})"
        if ID.search(name):
            continue
        # Two clouds a factor of 10, 100 or 1000 apart: two units in one column.
        if st["min"] is not None and st["filled"] >= 50 and (found or st["min"] > 0):
            bins = ws.rows(f"SELECT floor(log10({k}) * 10)::INT b, count(*) n, median({k}) FROM {n} WHERE {k} > 0 AND {rest} GROUP BY 1 ORDER BY 1")
            gap = max(((y[0] - x[0], i) for i, (x, y) in enumerate(zip(bins, bins[1:]))), default=(0, 0))
            if gap[0] >= 6:
                cut = 10 ** ((bins[gap[1]][0] + 1) / 10)
                low, high, nl, nh = ws.one(f"SELECT median({k}) FILTER ({k} <= {cut!r}), median({k}) FILTER ({k} > {cut!r}), count(*) FILTER ({k} <= {cut!r}), count(*) FILTER ({k} > {cut!r}) FROM {n} WHERE {k} > 0 AND {rest}")
                f = high / low
                near = min((10, 100, 1000, 1e6), key=lambda x: abs(math.log(f / x)))
                if min(nl, nh) >= max(3, 0.005 * (nl + nh)) and abs(math.log(f / near)) < 0.25:
                    s.say("bad", "two-units", f"{name}: two separate groups of values about {near:,.0f} times apart (around {num(float(low))} and {num(float(high))}; the smaller group has {min(nl, nh):,} rows): two units in one column?", name)
                    s.mark("wrong", name, f"{k} {'<=' if nl <= nh else '>'} {cut!r} AND {k} > 0 AND {rest}")
                    continue
        a, b, lo_v, hi_v = ws.one(f"SELECT approx_quantile({k}, 0.25), approx_quantile({k}, 0.75), min({k}), max({k}) FROM {n} WHERE {rest}")
        wide = b - a
        if wide > 0:
            far = f"({k} > {b + 6 * wide!r} OR {k} < {a - 6 * wide!r})"
            if a > 0 and lo_v > 0:  # prices and incomes are skewed; only what is far out on their own scale counts too
                la, lb = math.log(a), math.log(b)
                far += f" AND (ln({k}) > {lb + 3 * (lb - la)!r} OR ln({k}) < {la - 3 * (lb - la)!r})"
            m = ws.one(f"SELECT count(*), min({k}), max({k}), sum({k}) FROM {n} WHERE {rest} AND {far}")
            total = ws.one(f"SELECT sum({k}) FROM {n} WHERE {rest}")[0]
            if m[0] and m[0] <= max(5, 0.02 * st["filled"]):
                part = f"; they make up {pct(m[3] / total)} of the sum" if lo_v >= 0 and total > 0 and m[3] / total > 0.05 else ""
                s.say("warn", "outliers", f"{name}: {m[0]:,} value(s) far out ({num(m[1])}" + (f" to {num(m[2])}" if m[2] != m[1] else "") + f"; half of all lie between {num(a)} and {num(b)}){part}", name)
        if st["different"] > 200 and c.type != "BIGINT":
            v, times = ws.one(f"SELECT {k}, count(*) FROM {n} WHERE {rest} GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 1")
            if v != 0 and times >= max(10, 0.05 * st["filled"]) and v not in (lo_v, hi_v):
                s.say("warn", "same-value", f"{name}: exactly {num(v)} in {pct(times / st['filled'])} of the rows: a filled-in default?", name)


def limits(ws, t, s):
    n = q(t.name)
    told = {i["column"] for i in s.issues if i["code"] in ("code-for-unknown", "two-units")}
    for c in t.cols:
        w = words(c.name)
        if c.number and c.name not in told:
            for rx, lo, hi, what in LIMITS:
                if re.search(rx, w) and not re.search(r"change|diff|delta|growth|latency|log|score|index", w):
                    k = q(c.name)
                    m = ws.one(f"SELECT count(*) FILTER ({k} < {lo if lo > -math.inf else '-1e308'}), count(*) FILTER ({k} > {hi if hi < math.inf else '1e308'}), min({k}), max({k}) FROM {n} WHERE isfinite({k}::DOUBLE)")
                    if m[0] + m[1] and m[0] + m[1] < 0.5 * t.rows:
                        s.say("bad", "impossible", f"{c.name}: {m[0] + m[1]:,} impossible value(s) for {what} (from {num(float(m[2]))} to {num(float(m[3]))})" if "never" not in what else f"{c.name}: {m[0]:,} value(s) below zero (lowest {num(float(m[2]))}): refunds, or mistakes?", c.name)
                        s.mark("wrong", c.name, f"isfinite({k}::DOUBLE) AND ({k} < {lo if lo > -math.inf else '-1e308'} OR {k} > {hi if hi < math.inf else '1e308'})")
                        break
        if c.time:
            k = q(c.name)
            m = ws.one(f"SELECT count(*) FILTER ({k} IN (DATE '1970-01-01', DATE '1900-01-01', DATE '1899-12-30', DATE '1899-12-31')), count(*) FILTER ({k} > current_date + 1), count(*) FILTER ({k} >= DATE '2099-01-01') FROM {n}")
            if m[0] >= 2:
                s.say("bad", "empty-dates", f"{c.name}: {m[0]:,} times 1970-01-01 or 1900: an empty date that was turned into a real one", c.name)
                s.mark("wrong", c.name, f"{k} IN (DATE '1970-01-01', DATE '1900-01-01', DATE '1899-12-30', DATE '1899-12-31')")
            if m[2] or (m[1] and re.search(r"birth|creat|order|sign|sold|paid|date|visit|at$", w) and not re.search(r"due|expir|end|plan|valid|until|next|forecast|deliver", w)):
                s.say("warn", "future", f"{c.name}: {m[2] or m[1]:,} date(s) in the {'far ' if m[2] else ''}future", c.name)
                s.mark("wrong", c.name, f"{k} >= DATE '2099-01-01'" if m[2] else f"{k} > current_date + 1")
    when = [c for c in t.cols if c.time]
    for a in when:
        for b in when:
            if a is not b and re.search(PAIRS[0][0], words(a.name)) and re.search(PAIRS[0][1], words(b.name)) and not re.search(PAIRS[0][1], words(a.name)):
                m = ws.one(f"SELECT count(*) FROM {n} WHERE {q(b.name)}::DATE < {q(a.name)}::DATE")[0]
                if m and m < 0.5 * t.rows:
                    s.say("bad", "end-before-start", f"{b.name} is before {a.name} in {m:,} row(s)", b.name)
                    s.mark("wrong", b.name, f"{q(b.name)}::DATE < {q(a.name)}::DATE")


def categories(ws, t, s):
    n = q(t.name)
    for c in t.cols:
        st = s.stats[c.name]
        if c.type != "VARCHAR" or c.name in s.keys or not 2 <= st["different"] <= 3000 or st["different"] > 0.5 * st["filled"]:
            continue
        k = q(c.name)
        got = ws.rows(f"WITH v AS (SELECT {k} x, count(*) n, regexp_replace(lower(strip_accents({k})), '[^\\p{{L}}\\p{{N}}+]+', '', 'g') f FROM {n} WHERE {k} IS NOT NULL GROUP BY 1) SELECT f, list(x ORDER BY n DESC, x), sum(n) - max(n) FROM v WHERE f <> '' GROUP BY f HAVING count(*) > 1 ORDER BY 3 DESC, 1")
        if got:
            eg = "values hidden" if c.name in s.people else " = ".join(f"'{plain(x, 20)}'" for x in got[0][1][:4])
            s.say("bad", "messy-categories", f"{c.name}: {len(got)} group(s) written in several ways ({eg}); {int(sum(g[2] for g in got)):,} rows would land in the wrong group", c.name)
            s.mark("wrong", c.name, f"{k} IN ({', '.join(lit(x) for g in got[:50] for x in g[1][1:20])})")
        elif c.raw and c.raw["space"]:
            s.say("note", "spaces", f"{c.name}: {c.raw['space']:,} value(s) with spaces around them (ignored here, not in other tools)", c.name)
        total = ws.one(f"SELECT count(*) FROM {n} WHERE lower({k}) IN ('total', 'grand total', 'sum', 'subtotal', 'gesamt', 'all')")[0]
        if total and total <= max(3, 0.05 * t.rows):
            s.say("bad", "total-row", f"{c.name}: {total} row(s) called 'total' or similar: a sum over the column would count everything twice", c.name)
            s.mark("wrong", c.name, f"lower({k}) IN ('total', 'grand total', 'sum', 'subtotal', 'gesamt', 'all')")


def times(ws, t, s):
    n = q(t.name)
    when = sorted((c for c in t.cols if c.time and s.stats[c.name]["filled"] > 0.8 * t.rows and "birth" not in words(c.name)), key=lambda c: (not re.search(r"creat|order|date|time|day|at$", words(c.name)), -s.stats[c.name]["different"]))
    if not when:
        return
    c = when[0]
    days = ws.rows(f"SELECT {q(c.name)}::DATE d, count(*) FROM {n} WHERE {q(c.name)} IS NOT NULL AND {q(c.name)}::DATE NOT IN (DATE '1970-01-01', DATE '1900-01-01') GROUP BY 1 ORDER BY 1 LIMIT 40000")
    if len(days) < 2:
        return
    s.time = dict(column=c.name, first=str(days[0][0]), last=str(days[-1][0]), days=len(days))
    span = (days[-1][0] - days[0][0]).days + 1
    if span < 21 or len(days) < 0.5 * span * 5 / 7:
        return
    have = {d.toordinal(): m for d, m in days}
    first, last = days[0][0].toordinal(), days[-1][0].toordinal()
    by = defaultdict(list)
    for o in range(first, last + 1):
        by[o % 7].append(have.get(o, 0))
    open_ = {w for w, v in by.items() if sum(x > 0 for x in v) >= 0.75 * len(v)}
    holes, run = [], []
    for o in range(first, last + 2):
        if o <= last and o % 7 in open_ and o not in have:
            run.append(o)
        elif run and o % 7 in open_:
            holes.append(run)
            run = []
    if holes:
        day = lambda o: __import__("datetime").date.fromordinal(o).isoformat()
        big = max(holes, key=len)
        s.say("bad" if len(big) >= 3 else "warn", "time-gap", f"{c.name}: no rows on {sum(map(len, holes)):,} day(s) that usually have some; the longest gap is {day(big[0])}" + (f" to {day(big[-1])}" if len(big) > 1 else ""), c.name)
    med = {w: sorted(v)[len(v) // 2] for w, v in by.items()}
    odd = []
    for o, m in have.items():
        base = med[o % 7]
        if base >= 5 and o not in (first, last):
            z = 2 * (math.sqrt(m) - math.sqrt(base)) / spread(by[o % 7])
            if z > 6 and m > 2.5 * base or z < -6 and m < 0.3 * base:
                odd.append((abs(z), o, m, base))
    if odd:
        _, o, m, base = max(odd)
        s.say("warn", "spike", f"{c.name}: {len(odd)} day(s) with an unusual number of rows, the oddest {__import__('datetime').date.fromordinal(o).isoformat()} ({m:,} rows, usually {base:,}): an import, an outage or an event?", c.name)
    if med[last % 7] >= 5 and have[last] < 0.5 * med[last % 7]:
        s.say("note", "last-day", f"{c.name}: the last day ({days[-1][0]}) looks unfinished ({have[last]:,} rows, usually {med[last % 7]:,}): leave it out of trends", c.name)


def spread(values):
    """How much a day's count wanders by itself, on the square root scale where pure chance gives 1."""
    r = sorted(2 * math.sqrt(v) for v in values)
    mid = r[len(r) // 2]
    return max(1.0, 1.4826 * sorted(abs(x - mid) for x in r)[len(r) // 2])


def find_joins(ws, seen):
    """Which column of one table is really found in the key of another: by what is in them, not by their names."""
    out = []
    for right in seen:
        for key in right.keys:
            if " + " in key:
                continue
            rc = right.t.col(key)
            for left in seen:
                if left is right:
                    continue
                for lc in left.t.cols:
                    same = lc.type == rc.type or (lc.number and rc.number)
                    if not same or lc.type in ("DOUBLE", "BOOLEAN") or lc.time or left.stats[lc.name]["different"] < 2:
                        continue
                    a, b = words(lc.name).replace(" ", ""), words(key).replace(" ", "")
                    named = a == b or (len(b) > 3 and (a.endswith(b) or b.endswith(a) and len(a) > 3)) or alike(bare(lc.name), bare(key)) or alike(bare(lc.name), words(right.t.name).replace(" ", "").rstrip("s"))
                    if not named and (lc.type != "VARCHAR" and max(left.stats[lc.name]["different"], 1) < 1000 or not ID.search(lc.name)):
                        continue  # small whole numbers are found in any 1, 2, 3 key by chance
                    d, hit, rows, lost = ws.one(f"WITH l AS (SELECT {q(lc.name)} k, count(*) n FROM {q(left.t.name)} WHERE {q(lc.name)} IS NOT NULL GROUP BY 1) SELECT count(*), count(*) FILTER (k IN (SELECT {q(key)} FROM {q(right.t.name)})), sum(n), sum(n) FILTER (k NOT IN (SELECT {q(key)} FROM {q(right.t.name)} WHERE {q(key)} IS NOT NULL)) FROM l")
                    if hit < 0.5 * d:
                        if a == b and named and hit < 0.5 * d:
                            left.say("warn", "names-lie", f"{lc.name} has the same name as {right.t.name}.{key}, but only {pct(hit / d)} of its values are in there", lc.name)
                        continue
                    lost = int(lost or 0)
                    kind = "1:1" if lc.name in left.keys else "many:1"
                    out.append({"from": f"{left.t.name}.{lc.name}", "to": f"{right.t.name}.{key}", "kind": kind, "found": hit / d, "rows_without": lost, "by": "name and content" if named else "content only, check it"})
                    if lost:
                        left.say("warn", "orphans", f"{lost:,} row(s) of {left.t.name} have a {lc.name} that isn't in {right.t.name}: an inner join drops them silently", lc.name)
    return [j for i, j in enumerate(out) if not any(k["from"] == j["to"] and k["to"] == j["from"] for k in out[:i])]


def bare(name):
    """customer_id, CustomerID and customer_no are all 'customer'."""
    return re.sub(r" (id|key|code|no|nr|number|uuid|ref)$", "", words(name)).replace(" ", "")


def alike(a, b):
    return min(len(a), len(b)) >= 3 and a not in ("id", "key", "code") and (a.startswith(b) or b.startswith(a))


def meaning(c, st):
    w = words(c.name)
    if c.number and st["q"]:
        for what, rx, span in MEANING:
            if re.search(rx, w) and (span is None or (span[0] <= st["q"][0] and st["q"][4] <= span[1])):
                return what
    return None


def tell(ws, seen, joins, args):
    issues = sorted((i for s in seen for i in s.issues), key=lambda i: -{"bad": 2, "warn": 1, "note": 0}[i["level"]])
    worst = next((l for l in ("bad", "warn") if any(i["level"] == l for i in issues)), "ok")
    lines, many = [], len(seen) > 1
    for s in seen:
        keyed = f"one row per {s.keys[0]}" if s.keys else "no key found"
        when = f", {s.time['column']} from {s.time['first']} to {s.time['last']}" if s.time else ""
        lines.append(f"{s.t.name}: {s.t.rows:,} rows, {len(s.t.cols)} columns, {keyed}{when}")
    most = args.most
    lines.append("")
    for i in issues[:most]:
        lines.append(f"{i['level'].upper():<5}{i['table'] + ': ' if many else ''}{i['text']}  [{i['code']}]")
    if len(issues) > most:
        lines.append(f"     and {len(issues) - most} smaller things: --most {len(issues)}")
    schema = []
    for s in seen:
        for c in s.t.cols:
            st, hide = s.stats.get(c.name), c.name in s.people
            if not st:
                continue
            guess = meaning(c, st)
            schema.append({"table": s.t.name, "column": c.name, "type": c.type, "filled": st["filled"] / max(1, s.t.rows), "different": st["different"], "min": None if hide else st["min"], "max": None if hide else st["max"],
                           "median": None if hide else (st["q"] or [None] * 3)[2], "guess": guess, "personal": s.people.get(c.name)})
    shown = [x for x in schema if args.all or len(schema) <= 60] or schema[:40]
    lines += ["", "COLUMN | TYPE | FILLED | DIFFERENT | RANGE | GUESS"]
    for x in shown:
        rng = "hidden" if x["personal"] else "" if x["min"] is None else f"{num(x['min']) if isinstance(x['min'], float) else plain(x['min'], 20)} .. {num(x['max']) if isinstance(x['max'], float) else plain(x['max'], 20)}" + (f", middle {num(x['median'])}" if x["median"] is not None else "")
        lines.append(f"{x['table'] + '.' if many else ''}{plain(x['column'], 40)} | {x['type']} | {pct(x['filled'])} | {x['different']:,} | {rng} | {(x['guess'] or x['personal'] or '') + (' (guess)' if x['guess'] or x['personal'] else '')}")
    if len(shown) < len(schema):
        lines.append(f"and {len(schema) - len(shown)} more columns: --all, or --table <name>")
    if joins:
        lines += ["", "JOINS (by what is in the columns)"]
        lines += [f"{j['from']} -> {j['to']}, {j['kind']}, {pct(j['found'])} found" + (f", {j['rows_without']:,} rows without a match" if j["rows_without"] else "") + ("" if j["by"].startswith("name") else f" ({j['by']})") for j in joins[:15]]
    shapes = defaultdict(list)
    for s in seen:
        shapes[tuple(c.name for c in s.t.cols)].append(s.t.name)
    for cols, names in shapes.items():
        if len(names) > 1 and len(cols) > 1:
            lines.append(f"Same columns, likely one table in pieces: {', '.join(names[:8])}. Join them with UNION ALL BY NAME")
    if not args.no_record:
        from .records import save_dataset
        for f in ws.hashes()[:20]:
            mine = [s for s in seen if s.t.path == f["path"]]
            own = [i for i in issues if i["table"] in {s.t.name for s in mine}]
            save_dataset(f["path"], f, next((l for l in ("bad", "warn") if any(i["level"] == l for i in own)), "ok"), [{k: i[k] for k in ("level", "code", "column", "text")} for i in own if i["level"] != "note"], [{"name": s.t.name, "rows": s.t.rows, "cols": len(s.t.cols)} for s in mine], args.fresh_hours, film(ws, mine[0].t, mine[0].marks, [i for i in own if i["table"] == mine[0].t.name]) if mine else [])
    bad, warn = sum(i["level"] == "bad" for i in issues), sum(i["level"] == "warn" for i in issues)
    verdict = "Clean enough to work with: nothing found that would change an answer" if worst == "ok" else f"{bad} thing(s) would make answers wrong" + (f", {warn} more to know about" if warn else "") if bad else f"Usable with care: {warn} thing(s) to know about"
    first = next((i for i in issues if i["level"] == "bad"), None)
    nxt = f"Fix them in a recipe: clean suggest {plain(next(s.t.path for s in seen if s.t.name == first['table']), 200)} --out recipe.json" if first else "ask <file> --sql \"SELECT ...\", or contract learn if new versions will come"
    return answer("look", worst, verdict, lines, nxt, issues=issues, columns=schema, joins=joins,
                  tables=[{"name": s.t.name, "rows": s.t.rows, "columns": len(s.t.cols), "keys": s.keys, "time": s.time} for s in seen])


def severity(level):
    return LEVELS[level]
