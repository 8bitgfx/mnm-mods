"""Questions in SQL, read-only, with a look at what usually goes wrong in silence: joins that multiply, filters that drop empty values."""
import json, os, re, threading, time
import duckdb
from .common import Trouble, answer, num, pct, plain, records
from .files import Workspace, check_select, lit, q

MAX_ROWS = 5e9  # rows an operator may touch by the planner's own estimate


def main(args):
    with Workspace(args.files, tables=args.table) as ws:
        r = run(ws, args.sql, args.rows, args.seconds, args.force)
        hide = [] if args.show_personal else hide_people(r)
        lines = grid(r["columns"], r["rows"]) + ([f"... only the first {args.rows} rows; add ORDER BY and LIMIT, or --rows"] if r["more"] else [])
        if hide:
            lines.append(f"Hidden, likely about people: {', '.join(hide)} (--show-personal, only when the user asked to see them)")
        lines += [""] + [f"{'WARN' if w['level'] == 'warn' else w['level'].upper():<5}{w['text']}  [{w['code']}]" for w in r["warnings"]]
        level = "warn" if any(w["level"] != "note" for w in r["warnings"]) else "ok"
        verdict = f"{len(r['rows'])}{'+' if r['more'] else ''} row(s) in {r['seconds']:.1f} s" + (", but the answer may not mean what it seems: read the warnings" if level == "warn" else ", no trap found in the query")
        return answer("ask", level, verdict, lines, "Change the query, or say in the finding why the warning is fine" if level == "warn" else "To report a number: finding add <files> --sql \"...\" --say \"...\"", columns=r["columns"], rows=r["rows"], more=r["more"], warnings=r["warnings"], hidden=hide)


def run(ws, sql, most=50, seconds=60, force=False):
    sql = sql.strip().rstrip(";")
    check_select(ws.con, sql)
    warnings = cost(ws, sql, force) + traps(ws, sql)
    stop = threading.Timer(seconds, ws.con.interrupt)
    start = time.monotonic()
    stop.start()
    try:
        cur = ws.con.execute(sql)
        names = [d[0] for d in cur.description]
        rows = cur.fetchmany(most + 1)
    except duckdb.InterruptException:
        raise Trouble(f"Stopped after {seconds} s. Filter or aggregate first, or give it more with --seconds") from None
    except duckdb.OutOfMemoryException:
        raise Trouble("It needs more memory than allowed (3 GB). Aggregate first, or set DD_MEMORY=8GB") from None
    except duckdb.Error as e:
        raise Trouble(f"SQL: {str(e).splitlines()[0][:400]}. Tables: {'; '.join(t.name + '(' + ', '.join(c.name for c in t.cols[:25]) + ')' for t in ws.tables[:6])}") from None
    finally:
        stop.cancel()
    return {"columns": names, "rows": [list(r) for r in rows[:most]], "more": len(rows) > most, "warnings": warnings, "seconds": time.monotonic() - start}


def cost(ws, sql, force):
    """Asks the planner first. A join without a condition on big tables is a mistake far more often than a wish."""
    try:
        plan = json.loads(ws.con.execute(f"EXPLAIN (FORMAT json) {sql}").fetchall()[0][1])
    except duckdb.Error as e:
        raise Trouble(f"SQL: {str(e).splitlines()[0][:400]}. Tables: {'; '.join(t.name + '(' + ', '.join(c.name for c in t.cols[:25]) + ')' for t in ws.tables[:6])}") from None
    except (ValueError, IndexError):
        return []

    def rows(node):
        m = re.sub(r"\D", "", str((node.get("extra_info") or {}).get("Estimated Cardinality", "")))
        return int(m) if m else max([rows(c) for c in node.get("children", [])], default=0)
    worst = 0

    def walk(node):
        nonlocal worst
        kids = node.get("children", [])
        if re.search(r"CROSS_PRODUCT|NL_JOIN|NESTED_LOOP|PIECEWISE|IE_JOIN", node.get("name", "")) and len(kids) == 2:
            worst = max(worst, rows(kids[0]) * rows(kids[1]))
        for k in kids:
            walk(k)
    for node in plan if isinstance(plan, list) else [plan]:
        walk(node)
    if worst > MAX_ROWS and not force:
        raise Trouble(f"Every row against every row: about {worst:.0e} pairs. Join on equal keys, or say --force")
    return [{"level": "warn", "code": "no-join-key", "text": f"Rows are compared without an equal key (about {worst:,} pairs)"}] if worst > 1e6 else []


def traps(ws, sql):
    """Reads the parsed query, so it knows a join from a word in a string."""
    try:
        tree = json.loads(ws.con.execute(f"SELECT json_serialize_sql({lit(sql)})").fetchone()[0])
    except (duckdb.Error, ValueError):
        return []
    out = []
    mine = {t.name.lower(): t for t in ws.tables}

    def add(level, code, text):
        w = {"level": level, "code": code, "text": plain(text, 300)}
        if w not in out:
            out.append(w)

    def select(node):
        scope, joins = {}, []

        def source(f):
            if not isinstance(f, dict):
                return
            if f.get("type") == "BASE_TABLE":
                t = mine.get(str(f.get("table_name", "")).lower())
                if t:
                    scope[(f.get("alias") or f["table_name"]).lower()] = t
            elif f.get("type") == "JOIN":
                source(f["left"]), source(f["right"])
                joins.append(f)
        source(node.get("from_table"))

        def column(e):
            if not isinstance(e, dict) or e.get("class") != "COLUMN_REF":
                return None
            names = e["column_names"]
            if len(names) > 1 and names[-2].lower() in scope:
                t = scope[names[-2].lower()]
                return next(((names[-2].lower(), t, c.name) for c in t.cols if c.name.lower() == names[-1].lower()), None)
            hits = [(a, t, c.name) for a, t in scope.items() for c in t.cols if c.name.lower() == names[-1].lower()]
            return hits[0] if len(hits) == 1 and len(names) == 1 else None

        summed = {}

        def aggregates(e):
            if isinstance(e, dict):
                if e.get("class") == "FUNCTION" and e.get("function_name") in ("sum", "avg", "count", "count_star", "mean") and not e.get("distinct"):
                    refs = [r for r in map(column, refs_of(e)) if r]
                    for a, _, c in refs:
                        summed.setdefault(a, set()).add(f"{e['function_name']}({c})")
                    if not refs:
                        summed.setdefault("*", set()).add("count(*)")
                    if e["function_name"] in ("avg", "mean", "count") and len(refs) == 1:
                        a, t, c = refs[0]
                        gone = empty(ws, t, c)
                        if gone > 0.05 * t.rows:
                            add("note", "empty-left-out", f"{e['function_name']}({c}) leaves out the {gone:,} rows ({pct(gone / t.rows)}) where it is empty")
                    return
                for v in e.values():
                    aggregates(v)
            elif isinstance(e, list):
                for v in e:
                    aggregates(v)
        aggregates(node.get("select_list"))
        for j in joins:
            fan(j, column, scope, summed)
        where(node.get("where_clause"), column)

    def fan(j, column, scope, summed):
        pairs = []
        for u in j.get("using_columns") or []:
            hits = [(a, t, c.name) for a, t in scope.items() for c in t.cols if c.name.lower() == u.lower()]
            if len(hits) == 2:
                pairs.append(tuple(hits))
        for e in ands(j.get("condition")):
            if isinstance(e, dict) and e.get("type") == "COMPARE_EQUAL":
                a, b = column(e["left"]), column(e["right"])
                if a and b and a[0] != b[0]:
                    pairs.append((a, b))
        if not pairs:
            return
        l, r = pairs[0]
        same = [p for p in pairs if {p[0][0], p[1][0]} == {l[0], r[0]}]
        lk, rk = [next(x[2] for x in p if x[0] == l[0]) for p in same], [next(x[2] for x in p if x[0] == r[0]) for p in same]
        lm, rm = most_of(ws, l[1], lk), most_of(ws, r[1], rk)
        lcols, rcols = ", ".join(lk), ", ".join(rk)
        if lm > 1 and rm > 1:
            n = ws.one(f"SELECT coalesce(sum(a.n * b.n), 0) FROM (SELECT {', '.join(map(q, lk))}, count(*) n FROM {q(l[1].name)} GROUP BY ALL) a JOIN (SELECT {', '.join(map(q, rk))}, count(*) n FROM {q(r[1].name)} GROUP BY ALL) b ON {' AND '.join(f'a.{q(x)} = b.{q(y)}' for x, y in zip(lk, rk))}")[0]
            add("bad", "join-multiplies", f"{l[1].name}.{lcols} and {r[1].name}.{rcols} both repeat: {l[1].rows:,} and {r[1].rows:,} rows become {int(n):,}. Sums and counts are inflated. Aggregate one side to one row per key first")
        else:
            one, many, times, key = (l, r, rm, rcols) if rm > 1 else (r, l, lm, lcols)
            hurt = sorted(summed.get(one[0], ()))
            if times > 1 and hurt:
                add("bad", "counted-twice", f"{', '.join(hurt)}: each row of {one[1].name} comes back up to {times:,} times, once for each row of {many[1].name} with its {key}. Aggregate {many[1].name} first, or take the value from one row per key")
        if j.get("join_type") == "INNER":
            for (al, t, _), ks, (bl, o, _), os_ in ((l, lk, r, rk), (r, rk, l, lk)):
                gone = ws.one(f"SELECT count(*) FROM {q(t.name)} a WHERE NOT EXISTS (SELECT 1 FROM {q(o.name)} b WHERE {' AND '.join(f'a.{q(x)} = b.{q(y)}' for x, y in zip(ks, os_))})")[0]
                if gone and gone >= 0.001 * t.rows and (t is l[1] or lm > 1 or rm == 1):
                    add("warn" if t is l[1] else "note", "join-drops", f"{gone:,} of {t.rows:,} rows of {t.name} have no partner in {o.name} and fall out. LEFT JOIN keeps them")

    def where(e, column):
        for part in ands(e):
            if not isinstance(part, dict):
                continue
            kind, col = part.get("type"), None
            sides = [column(part.get("left")), column(part.get("right"))]
            col = next((s for s in sides if s), None)
            neg = kind in ("COMPARE_NOTEQUAL", "COMPARE_NOT_IN", "NOT_IN")
            if kind in ("COMPARE_NOT_IN", "NOT_IN") or (kind == "OPERATOR_NOT" and part.get("children")):
                kid = part["children"][0]
                col, neg = col or column(kid) or column(kid.get("child")) or next((x for x in map(column, refs_of(kid, deep=False)) if x), None), True
                if kid.get("class") == "OPERATOR" and kid.get("type") in ("OPERATOR_IS_NULL",):
                    continue
                sub = (kid if kid.get("class") == "SUBQUERY" else {}).get("subquery", {}).get("node", {})
                if sub.get("select_list") and kid.get("subquery_type") == "ANY":
                    src, item = sub.get("from_table", {}), sub["select_list"][0]
                    t = mine.get(str(src.get("table_name", "")).lower())
                    c = item.get("column_names", [""])[-1] if item.get("class") == "COLUMN_REF" else ""
                    c = next((x.name for x in t.cols if x.name.lower() == c.lower()), None) if t else None
                    if c and not sub.get("where_clause") and empty(ws, t, c):
                        add("bad", "not-in-empty", f"NOT IN over {t.name}.{c}, which has {empty(ws, t, c):,} empty value(s): that gives no rows at all. Use NOT EXISTS")
            if kind and (kind.startswith("OPERATOR_IS") or "DISTINCT_FROM" in kind):
                continue
            if col:
                gone = empty(ws, col[1], col[2])
                if gone and neg:
                    add("warn", "filter-drops-empty", f"The filter on {col[2]} also drops the {gone:,} rows ({pct(gone / col[1].rows)}) where it is empty. If they belong in: IS DISTINCT FROM, or OR {col[2]} IS NULL")
                elif gone > 0.05 * col[1].rows:
                    add("note", "filter-drops-empty", f"The filter on {col[2]} leaves out {gone:,} rows ({pct(gone / col[1].rows)}) where it is empty")

    def walk(x):
        if isinstance(x, dict):
            if x.get("type") == "SELECT_NODE":
                select(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(tree)
    known_trouble(ws, tree, mine, add)
    return out


def known_trouble(ws, tree, mine, add):
    """What look found in a column that this query uses. By size and time of the file, so it costs nothing."""
    used = {n.lower() for r in refs_of(tree) for n in r["column_names"][-1:]}
    paths = {t.path for t in mine.values()}
    for d in records("datasets"):
        if d.get("path") in paths and os.path.getsize(d["path"]) == d["bytes"] and os.stat(d["path"]).st_mtime_ns // 1_000_000 == d["mtime"]:
            for i in d.get("issues", []):
                if i["level"] == "bad" and i.get("column") and i["column"].lower() in used and i["code"] in ("code-for-unknown", "two-units", "messy-categories", "total-row", "mixed-numbers", "date-order", "empty-dates"):
                    add("warn", "known-trouble", f"{i['text']}. Fine if the query already deals with it")


def ands(e):
    if isinstance(e, dict) and e.get("type") == "CONJUNCTION_AND":
        return [y for x in e["children"] for y in ands(x)]
    return [e] if e else []


def refs_of(e, deep=True):
    if isinstance(e, dict):
        if e.get("class") == "COLUMN_REF":
            return [e]
        if e.get("class") == "SUBQUERY" and not deep:
            return []
        return [r for v in e.values() for r in refs_of(v, deep)]
    return [r for v in e for r in refs_of(v, deep)] if isinstance(e, list) else []


def empty(ws, t, c):
    known = ws.__dict__.setdefault("_empty", {})
    if (t.name, c) not in known:
        known[t.name, c] = ws.one(f"SELECT count(*) - count({q(c)}) FROM {q(t.name)}")[0]
    return known[t.name, c]


def most_of(ws, t, cols):
    k = ", ".join(map(q, cols))
    return ws.one(f"SELECT coalesce(max(n), 0) FROM (SELECT count(*) n FROM {q(t.name)} WHERE {' AND '.join(q(c) + ' IS NOT NULL' for c in cols)} GROUP BY {k})")[0]


def hide_people(r):
    """Columns of the answer that hold values about people are blanked, whatever the query called them."""
    from .look import PEOPLE, SPOT, card
    hidden = []
    for i, name in enumerate(r["columns"]):
        values = [x[i] for x in r["rows"] if isinstance(x[i], str) and x[i].strip()]
        by_name = any(re.search(rx, name, re.I) for _, rx in PEOPLE) and bool(values)
        if by_name or any(card(v) or any(rx.fullmatch(v.strip()) for rx in SPOT.values()) or SPOT["email"].search(v) for v in values):
            hidden.append(name)
            for x in r["rows"]:
                x[i] = "(hidden)" if x[i] is not None else None
    return hidden


def grid(names, rows):
    show = lambda v: "" if v is None else num(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else plain(v, 40)
    return [" | ".join(plain(n, 40) for n in names)] + [" | ".join(show(v) for v in r) for r in rows]
