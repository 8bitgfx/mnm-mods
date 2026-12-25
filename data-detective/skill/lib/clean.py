"""Cleaning by a recipe: a file of steps that can be read, argued about and run again. The source is never written.
Every row that goes out is kept in a second file with the step and the reason, and the counts must add up or nothing is saved."""
import json, os, re
from pathlib import Path
from . import look
from .common import Trouble, answer, clean_json, now, plain, read_json, sha_file, short_id, write_json, data_dir
from .files import NUMBERS, Workspace, check_select, formats, lit, q

HELP = """Steps, each {"do": ..., "why": "..."}. "columns" is a list; left out it means all that fit.
  trim         {"columns"}                          spaces at the ends, double spaces, invisible ones
  lower|upper  {"columns"}
  map          {"column", "values": {"old": "new"}}
  missing      {"columns", "values": [-999, "unknown"]}   turns codes into empty
  number       {"columns", "decimal": "." or ",", "else": "null"}   "1,234.50", "(12)", "$5", "7%" to numbers
  date         {"columns", "order": "dmy" or "mdy", "else": "null"}  mixed 31/01/2024 and 2024-01-31 to dates
  dedupe       {"by": ["id"], "keep": "first" or "last", "order": "updated_at"}   without "by": exact copies
  drop_rows    {"where": "price < 0", "why"}        why is required
  keep_rows    {"where": "country = 'DE'", "why"}
  fill         {"column", "value"}                  adds <column>_filled, so nobody takes it for measured
  derive       {"name", "sql": "price * qty"}
  rename       {"from", "to"}      drop_columns {"columns"}      keep_columns {"columns"}"""
WHO = {"trim", "lower", "upper", "map", "missing", "number", "date", "dedupe", "drop_rows", "keep_rows", "fill", "derive", "rename", "drop_columns", "keep_columns"}


def main(args):
    return suggest(args) if args.what == "suggest" else run(args)


def suggest(args):
    with Workspace([args.file], tables=[args.table] if args.table else None) as ws:
        t = ws.table()
        s = look.look_at(ws, t)
        steps, decide = [{"do": "trim", "why": "spaces make two groups out of one"}], []
        for i in s.issues:
            c, code = i["column"], i["code"]
            if code == "code-for-unknown":
                v = float(re.sub(r",", "", re.search(r": (-?[\d,.]+) appears", i["text"])[1]))
                old = next((x for x in steps if x["do"] == "missing" and x["columns"] == [c]), None)
                old["values"].append(v) if old else steps.append({"do": "missing", "columns": [c], "values": [v], "why": i["text"]})
            elif code in ("dressed-numbers", "mixed-numbers"):
                raw, step = t.col(c).raw, {"do": "number", "columns": [c], "why": i["text"]}
                if raw["comma"]:
                    decide.append(f"{c}: is 1,234 one thousand (decimal \".\") or 1.234 (decimal \",\")? Set \"decimal\"")
                    step["decimal"] = "."
                if code == "mixed-numbers":
                    decide.append(f"{c}: what do the values that are no numbers mean? \"else\": \"null\" empties them")
                    step["else"] = "stop"
                steps.append(step)
            elif code in ("date-order", "mixed-dates") and not any(x["do"] == "date" and x["columns"] == [c] for x in steps):
                raw = t.col(c).raw
                order = "dmy" if raw["first"] >= raw["second"] else "mdy"
                steps.append({"do": "date", "columns": [c], "order": order, "else": "stop", "why": i["text"]})
                decide.append(f"{c}: {order} is a guess. Ask where the dates came from" + (". Both orders are in there, so one order can't be right for all" if raw["first"] and raw["second"] else ""))
            elif code == "messy-categories":
                k = q(c)
                got = ws.rows(f"WITH v AS (SELECT {k} x, count(*) n, regexp_replace(lower(strip_accents({k})), '[^\\p{{L}}\\p{{N}}+]+', '', 'g') f FROM {q(t.name)} WHERE {k} IS NOT NULL GROUP BY 1) SELECT list(x ORDER BY n DESC, x) FROM v WHERE f <> '' GROUP BY f HAVING count(*) > 1 LIMIT 200")
                steps.append({"do": "map", "column": c, "values": {x: g[0][0] for g in got for x in g[0][1:]}, "why": i["text"]})
            elif code == "same-rows" and i["level"] == "bad":
                steps.append({"do": "dedupe", "why": i["text"]})
            elif code == "same-rows" and i["level"] == "warn":
                decide.append("Some rows are exact copies, and no column names them: the same thing twice, or two alike? Then {\"do\": \"dedupe\"}")
            elif code == "key-twice":
                decide.append(f"{c} repeats: are the copies the same thing? Then {{\"do\": \"dedupe\", \"by\": [{json.dumps(c)}], \"keep\": \"last\", \"order\": \"<time column>\"}}")
            elif code == "total-row":
                steps.append({"do": "drop_rows", "where": f"lower({q(c)}) IN ('total', 'grand total', 'sum', 'subtotal', 'gesamt')", "why": i["text"]})
            elif i["level"] == "bad":
                decide.append(i["text"])
        out = Path(args.out)
        if out.exists() and not args.force:
            raise Trouble(f"{out} is there already. --force writes over it")
        src = Path(args.file).resolve()
        base = src.with_name(f"{src.stem}.clean.csv" if src.suffix.lower() != ".parquet" else f"{src.stem}.clean.parquet")
        rel = lambda p: os.path.relpath(p, out.resolve().parent).replace("\\", "/") if p.drive == out.resolve().drive else str(p)
        write_json(out, {"source": rel(src), **({"table": args.table} if args.table else {}), "output": rel(base), "steps": steps, "decide": decide})
        lines = [f"{x['do']}: {x['why']}" for x in steps] + ([""] + [f"DECIDE {x}" for x in decide] if decide else [])
        return answer("clean", "warn" if decide else "ok", f"A draft with {len(steps)} steps is in {out}" + (f", and {len(decide)} thing(s) only you or the user can decide" if decide else ""), lines, f"Read and change it, then: clean run {out}", recipe=str(out), decide=decide)


def run(args):
    recipe_file = Path(args.recipe)
    recipe = read_json(recipe_file)
    if not isinstance(recipe, dict) or not isinstance(recipe.get("steps"), list) or not recipe.get("source") or not recipe.get("output"):
        raise Trouble("A recipe is a JSON file with source, output and steps. clean --help lists the steps")
    base = recipe_file.resolve().parent
    source, output = (base / recipe["source"]).resolve(), (base / recipe["output"]).resolve()
    if output == source or output == recipe_file.resolve():
        raise Trouble("The output must be another file than the source")
    if output.suffix.lower() not in (".csv", ".parquet"):
        raise Trouble("The output must end in .csv or .parquet")
    dropped = output.with_name(f"{output.stem}.dropped{output.suffix}")
    if source == dropped:
        raise Trouble("The output's file for dropped rows would be the source. Choose another output")
    old = {r["output"]["sha256"] for r in map(lambda f: read_json(f, {}), (data_dir() / "lineage").glob("*.json")) if r and r.get("output")}
    ours = output.exists() and sha_file(output) in old  # then the dropped rows beside it are ours too
    for p in (output, dropped):
        if p.exists() and not args.force and not ours:
            raise Trouble(f"{p.name} is there and wasn't made by a recipe. --force writes over it")
    with Workspace([source], tables=[recipe["table"]] if recipe.get("table") else None, lock=False) as ws:
        tmp = {p: p.with_name(f"{p.stem}.making{p.suffix}") for p in (output, dropped)}
        output.parent.mkdir(parents=True, exist_ok=True)
        ws.lock(tmp.values())
        t = ws.table()
        lost = [n for n in t.notes if n[1] in ("broken-lines", "impossible-dates")]
        if lost and not recipe.get("accept_broken"):
            raise Trouble(f"{lost[0][2]}. Repair the file, or put \"accept_broken\": true in the recipe if losing them is fine")
        ws.rows(f"CREATE TABLE s0 AS SELECT row_number() OVER () AS _row, * FROM {q(t.name)}")
        ws.rows("CREATE TABLE gone (_row BIGINT, step INTEGER, why VARCHAR)")
        log, n = [], t.rows
        for i, step in enumerate(recipe["steps"], 1):
            if not isinstance(step, dict) or step.get("do") not in WHO:
                raise Trouble(f"Step {i}: \"do\" must be one of {', '.join(sorted(WHO))}")
            try:
                did = one_step(ws, i, step)
            except Trouble as e:
                raise Trouble(f"Step {i} ({step['do']}): {e}") from None
            left = ws.one(f"SELECT count(*) FROM s{i}")[0]
            log.append({"step": i, "do": step["do"], "before": n, "after": left, "dropped": n - left, "did": did, "why": plain(step.get("why", ""), 160)})
            ws.rows(f"DROP TABLE s{i - 1}" if i > 1 else "SELECT 1")
            n = left
        last = f"s{len(recipe['steps'])}"
        out_rows = ws.one(f"SELECT count(*) FROM {last}")[0]
        out_gone = ws.one("SELECT count(*), count(DISTINCT _row) FROM gone")
        both = ws.one(f"SELECT count(*) FROM {last} WHERE _row IN (SELECT _row FROM gone)")[0]
        if out_rows + out_gone[0] != t.rows or out_gone[0] != out_gone[1] or both:
            raise Trouble(f"The rows don't add up ({t.rows} in, {out_rows} out, {out_gone[0]} dropped). Nothing was saved. This is a mistake in the tool")
        kind = lambda p: "FORMAT parquet, COMPRESSION zstd" if p.suffix.lower() == ".parquet" else "FORMAT csv, HEADER"
        ws.rows(f"COPY (SELECT * EXCLUDE (_row) FROM {last} ORDER BY _row) TO {lit(tmp[output])} ({kind(output)})")
        ws.rows(f"COPY (SELECT g.step, g.why, s.* FROM gone g JOIN s0 s USING (_row) ORDER BY g.step, s._row) TO {lit(tmp[dropped])} ({kind(dropped)})")
        files = ws.hashes()
    for p, making in tmp.items():
        try:
            os.replace(making, p)
        except PermissionError:
            making.unlink(missing_ok=True)
            raise Trouble(f"{p.name} is open in another program. Close it and run this again") from None
    made = {"path": str(output), "sha256": sha_file(output), "bytes": output.stat().st_size}
    key = short_id(str(output).lower())
    if not args.no_record:
        write_json(data_dir() / "lineage" / f"{key}.json", {"id": key, "at": now(), "recipe": str(recipe_file.resolve()), "recipe_sha": sha_file(recipe_file), "steps": clean_json(log), "inputs": files, "output": made, "rows_in": t.rows, "rows_out": out_rows})
    lines = ["STEP | BEFORE | AFTER | WHAT"] + [f"{x['step']} {x['do']} | {x['before']:,} | {x['after']:,} | {x['did']}" for x in log]
    lines += ["", f"{t.rows:,} rows in = {out_rows:,} kept + {out_gone[0]:,} dropped", f"Kept: {output}", f"Dropped, each with its reason: {dropped}"]
    share = out_gone[0] / max(1, t.rows)
    big = share > 0.1
    return answer("clean", "warn" if big else "ok", f"{out_rows:,} of {t.rows:,} rows kept and every dropped one accounted for" + (f". {share:.0%} went out: check that they aren't the interesting ones" if big else ""), lines, f"look {output}", steps=log, output=str(output), dropped=str(dropped), rows_in=t.rows, rows_out=out_rows, sha256=made["sha256"])


def one_step(ws, i, step):
    """Makes table s<i> out of s<i-1> and says what changed."""
    old, new, do = f"s{i - 1}", f"s{i}", step["do"]
    cols = {r[0]: r[1] for r in ws.rows(f"DESCRIBE {old}") if r[0] != "_row"}

    def col(name):
        hit = next((c for c in cols if c == name), None) or next((c for c in cols if c.lower() == str(name).lower()), None)
        if not hit:
            raise Trouble(f"no column {name!r}. There are: {', '.join(list(cols)[:30])}")
        return hit

    def chosen(kinds=("VARCHAR",)):
        if step.get("columns") is not None or step.get("column"):
            return [col(c) for c in (step.get("columns") or [step["column"]])]
        return [c for c, k in cols.items() if k in kinds]

    def change(exprs, strict=False):
        """Puts new values in columns. strict: a value that would be lost stops the step unless the recipe says it may."""
        if not exprs:
            ws.rows(f"CREATE TABLE {new} AS SELECT * FROM {old}")
            return "nothing to do"
        counts = ws.one(f"SELECT {', '.join(f'count(*) FILTER (CAST({e} AS VARCHAR) IS DISTINCT FROM CAST({q(c)} AS VARCHAR)), count(*) FILTER ({q(c)} IS NOT NULL AND ({e}) IS NULL)' for c, e in exprs.items())} FROM {old}")
        said = []
        for (c, e), changed, lost in zip(exprs.items(), counts[::2], counts[1::2]):
            if strict and lost and step.get("else") != "null":
                eg = [plain(r[0], 24) for r in ws.rows(f"SELECT DISTINCT CAST({q(c)} AS VARCHAR) FROM {old} WHERE {q(c)} IS NOT NULL AND ({e}) IS NULL ORDER BY 1 LIMIT 4")]
                raise Trouble(f"{lost:,} value(s) of {c} don't fit ({', '.join(map(repr, eg))}). \"else\": \"null\" empties them")
            if changed or strict:
                said.append(f"{c}: {changed:,} changed" + (f", {lost:,} now empty" if lost else ""))
        ws.rows(f"CREATE TABLE {new} AS SELECT * REPLACE ({', '.join(f'({e}) AS {q(c)}' for c, e in exprs.items())}) FROM {old}")
        return "; ".join(said) or "nothing changed"

    def drop(cond, why, order=None):
        ws.rows(f"INSERT INTO gone SELECT _row, {i}, {lit(why)} FROM {old} WHERE {cond}")
        ws.rows(f"CREATE TABLE {new} AS SELECT * FROM {old} WHERE NOT coalesce({cond}, false)")

    def expression(sql):
        check_select(ws.con, f"SELECT ({sql}) FROM {old}")
        return sql

    if do == "trim":
        return change({c: rf"nullif(trim(regexp_replace({q(c)}, '[\s\x{{A0}}\x{{200B}}\x{{FEFF}}]+', ' ', 'g')), '')" for c in chosen()})
    if do in ("lower", "upper"):
        return change({c: f"{do}({q(c)})" for c in chosen()})
    if do == "map":
        c, v = col(step.get("column")), step.get("values")
        if not isinstance(v, dict) or not v:
            raise Trouble('"values" must be {"old": "new"}')
        return change({c: f"CASE CAST({q(c)} AS VARCHAR) " + " ".join(f"WHEN {lit(a)} THEN {lit(b) if b is not None else 'NULL'}" for a, b in v.items()) + f" ELSE {q(c)} END"})
    if do == "missing":
        v = step.get("values")
        if not isinstance(v, list) or not v:
            raise Trouble('"values" must be a list')
        exprs = {}
        for c in chosen(("VARCHAR", *NUMBERS)):
            number = cols[c] in NUMBERS or cols[c].startswith("DECIMAL")
            use = [repr(float(x)) for x in v if isinstance(x, (int, float)) or re.fullmatch(r"-?\d+(\.\d+)?", str(x))] if number else [lit(int(x) if isinstance(x, float) and x.is_integer() else x) for x in v]
            if use:
                exprs[c] = f"CASE WHEN {q(c)} IN ({', '.join(use)}) THEN NULL ELSE {q(c)} END"
        return change(exprs)
    if do == "number":
        exprs = {}
        for c in chosen(()):
            if cols[c] != "VARCHAR":
                continue
            v = q(c)
            d = step.get("decimal")
            if d not in (".", ","):
                comma, both_us, both_eu = ws.one(f"SELECT count(*) FILTER (contains({v}, ',')), count(*) FILTER (regexp_matches({v}, ',.*\\.')), count(*) FILTER (regexp_matches({v}, '\\..*,')) FROM {old}")
                if comma and bool(both_us) == bool(both_eu):
                    raise Trouble(f'{c}: "1,234" can be two numbers. Say "decimal": "." or ","')
                d = "," if both_eu else "."
            bare = rf"regexp_replace(regexp_replace({v}, '[€$£¥%\s\x{{A0}}'']|USD|EUR|GBP', '', 'g'), '^\((.*)\)$', '-\1')"
            shape = r"^[-+]?(\d+|\d{1,3}(,\d{3})+)(\.\d*)?([eE][-+]?\d+)?$|^[-+]?\.\d+$" if d == "." else r"^[-+]?(\d+|\d{1,3}(\.\d{3})+)(,\d*)?$"
            strip = f"replace({bare}, ',', '')" if d == "." else f"replace(replace({bare}, '.', ''), ',', '.')"
            exprs[c] = f"CASE WHEN regexp_matches({bare}, {lit(shape)}) THEN TRY_CAST({strip} AS DOUBLE) END"
        return change(exprs, strict=True)
    if do == "date":
        order = step.get("order")
        exprs = {}
        for c in chosen(()):
            if cols[c] != "VARCHAR":
                continue
            if order not in ("dmy", "mdy") and ws.one(f"SELECT count(*) FROM {old} WHERE regexp_matches({q(c)}, '^\\d{{1,2}}[/.-]')")[0]:
                raise Trouble('say "order": "dmy" or "mdy"')
            exprs[c] = f"CASE WHEN regexp_matches({q(c)}, '^\\d{{4}}-') THEN TRY_CAST({q(c)} AS TIMESTAMP) ELSE try_strptime({q(c)}, [{', '.join(lit(f) for f in formats(order or 'dmy'))}]) END"
        said = change(exprs, strict=True)
        days = [c for c in exprs if not ws.one(f"SELECT count(*) FROM {new} WHERE {q(c)}::TIME <> TIME '00:00:00'")[0]]
        if days:
            ws.rows(f"CREATE OR REPLACE TABLE {new} AS SELECT * REPLACE ({', '.join(f'{q(c)}::DATE AS {q(c)}' for c in days)}) FROM {new}")
        return said
    if do == "dedupe":
        by = [col(c) for c in step["by"]] if step.get("by") else list(cols)
        way = step.get("keep", "first")
        if way not in ("first", "last"):
            raise Trouble('"keep" must be first or last')
        sort = f"{q(col(step['order']))} {'DESC' if way == 'last' else 'ASC'} NULLS LAST, _row {'DESC' if way == 'last' else 'ASC'}" if step.get("order") else f"_row {'DESC' if way == 'last' else 'ASC'}"
        blank = f" AND {' AND '.join(q(c) + ' IS NOT NULL' for c in by)}" if step.get("by") else ""  # rows without a key aren't copies of each other
        ws.rows(f"CREATE TABLE twice AS SELECT _row FROM {old} WHERE true{blank} QUALIFY row_number() OVER (PARTITION BY {', '.join(map(q, by))} ORDER BY {sort}) > 1")
        differ = 0
        if step.get("by") and len(by) < len(cols):
            differ = ws.one(f"SELECT count(*) FROM (SELECT 1 FROM {old} WHERE true{blank} GROUP BY {', '.join(map(q, by))} HAVING count(DISTINCT hash({', '.join(q(c) for c in cols)})) > 1)")[0]
        drop("_row IN (SELECT _row FROM twice)", step.get("why") or f"copy of another row ({way} kept)")
        n = ws.one("SELECT count(*) FROM twice")[0]
        ws.rows("DROP TABLE twice")
        return f"{n:,} copies out" + (f"; in {differ:,} group(s) the copies were NOT the same, the {way} won" if differ else "")
    if do in ("drop_rows", "keep_rows"):
        if not step.get("where") or not step.get("why"):
            raise Trouble('needs "where" and "why"')
        cond = f"coalesce(({expression(step['where'])}), false)"
        nulls = ws.one(f"SELECT count(*) FROM {old} WHERE ({step['where']}) IS NULL")[0]
        drop(cond if do == "drop_rows" else f"NOT {cond}", step["why"])
        out = ws.one(f"SELECT count(*) FROM gone WHERE step = {i}")[0]
        return f"{out:,} out" + (f"; in {nulls:,} rows the condition was empty, those were {'kept' if do == 'drop_rows' else 'dropped'}" if nulls else "")
    if do == "fill":
        c, flag = col(step.get("column")), f"{step.get('column')}_filled"
        if "value" not in step or flag in cols:
            raise Trouble(f'needs "value", and no column {flag} yet')
        v = lit(step["value"]) if isinstance(step["value"], str) else str(float(step["value"]))
        n = ws.one(f"SELECT count(*) - count({q(c)}) FROM {old}")[0]
        ws.rows(f"CREATE TABLE {new} AS SELECT * REPLACE (coalesce({q(c)}, CAST({v} AS {cols[c]})) AS {q(c)}), {q(c)} IS NULL AS {q(flag)} FROM {old}")
        return f"{n:,} empty values filled, marked in {flag}"
    if do == "derive":
        name = str(step.get("name") or "")
        if not name or name.lower() in {c.lower() for c in cols} | {"_row"} or not step.get("sql"):
            raise Trouble('needs "sql" and a new "name"')
        ws.rows(f"CREATE TABLE {new} AS SELECT *, ({expression(step['sql'])}) AS {q(name)} FROM {old}")
        n = ws.one(f"SELECT count(*) - count({q(name)}) FROM {new}")[0]
        return f"{name} added" + (f", empty in {n:,} rows" if n else "")
    if do == "rename":
        if str(step.get("to", "")).lower() in {c.lower() for c in cols} | {"", "_row"}:
            raise Trouble('needs "from" and a new "to"')
        ws.rows(f"CREATE TABLE {new} AS SELECT * RENAME ({q(col(step.get('from')))} AS {q(step['to'])}) FROM {old}")
        return "renamed"
    names = [col(c) for c in step.get("columns") or []]
    keep = [c for c in cols if (c in names) == (do == "keep_columns")]
    if not names or not keep:
        raise Trouble('needs "columns", and must leave at least one')
    ws.rows(f"CREATE TABLE {new} AS SELECT _row, {', '.join(map(q, keep))} FROM {old}")
    return f"{len(cols) - len(keep)} column(s) out"
