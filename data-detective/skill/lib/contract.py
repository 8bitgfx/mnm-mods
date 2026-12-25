"""Expectations learned from good data, and new versions held against them. Sizes of change, not p-values: with a million rows everything is 'significant'."""
import datetime, math
from pathlib import Path
from . import look
from .common import Trouble, answer, data_dir, now, num, pct, plain, read_json, short_id, write_json
from .film import film
from .files import Workspace, q
from .records import dataset_id
from .stats import psi


def main(args):
    if args.what == "learn":
        return learn(args)
    return check(args)


def where_is(args, file):
    return Path(args.contract) if args.contract else data_dir() / "contracts" / f"{dataset_id(file)}.json"


def learn(args):
    """From one good file, or several: several show how much is normal from one version to the next."""
    parts = []
    for file in args.files:
        with Workspace([file], tables=[args.table] if args.table else None) as ws:
            t = ws.table()
            s = look.look_at(ws, t)
            bad = [i for i in s.issues if i["level"] == "bad"]
            if bad and not args.force:
                raise Trouble(f"{Path(file).name} isn't good data to learn from: {bad[0]['text']} Clean it first, or --force to take it as it is")
            parts.append({"rows": t.rows, "table": t.name, "columns": {c.name: about(ws, t, s, c) for c in t.cols}, "keys": s.keys, "time": s.time, "mtime": ws.hashes()[0]["mtime"]})
    first, cols = parts[-1], {}
    for name, c in first["columns"].items():
        same = [p["columns"][name] for p in parts if name in p["columns"]]
        out = {"type": c["type"], "required": len(same) == len(parts), "empty_at_most": round(min(1, max(x["empty"] for x in same) + (0.0 if all(x["empty"] == 0 for x in same) else max(0.02, 0.5 * max(x["empty"] for x in same)))), 4)}
        if all(name in p["keys"] for p in parts):
            out["unique"] = True
        if c["personal"]:
            out["personal"] = c["personal"]  # no values of people in a contract
        elif "values" in c and all("values" in x for x in same):
            out["values"] = sorted({v for x in same for v in x["values"]})
            out["shares"] = c["values"]
        elif "low" in c and all("low" in x for x in same):
            lo, hi = min(x["low"] for x in same), max(x["high"] for x in same)
            room = 0.1 * (hi - lo)
            out["min"], out["max"] = (0 if lo >= 0 and lo - room < 0 else round(lo - room, 6)), round(hi + room, 6)
            out["soft"] = True  # learned, not decided; take it out to make the range strict
            if "edges" in c:
                out["edges"], out["shares"], out["middle"], out["half"] = c["edges"], c["shares"], c["middle"], c["half"]
        cols[name] = out
    rows = [p["rows"] for p in parts]
    spread = 0.5 if len(parts) < 3 else 0.25
    book = {"id": dataset_id(args.files[-1]), "made": now(), "learned_from": [Path(f).name for f in args.files], "table": args.table, "rows": [int(min(rows) * (1 - spread)), math.ceil(max(rows) * (1 + spread))], "learned_rows": first["rows"], "columns": cols}
    if first["time"]:
        late = max(0, (datetime.datetime.fromtimestamp(first["mtime"] / 1000, datetime.UTC).date() - datetime.date.fromisoformat(first["time"]["last"])).days)
        book["fresh"] = {"column": first["time"]["column"], "days_at_most": args.fresh_days if args.fresh_days is not None else max(2, 2 * late + 1)}
    out = where_is(args, args.files[-1])
    write_json(out, book)
    lines = [f"{n}: {c['type']}" + (", unique" if c.get("unique") else "") + f", at most {pct(c['empty_at_most'])} empty" + (f", one of {len(c['values'])} values" if "values" in c else f", {num(c['min'])} to {num(c['max'])}" if "min" in c else ", about people: no values kept" if "personal" in c else "") for n, c in cols.items()]
    lines += [f"rows: {book['rows'][0]:,} to {book['rows'][1]:,}"] + ([f"fresh: {book['fresh']['column']} at most {book['fresh']['days_at_most']} days old"] if "fresh" in book else [])
    return answer("contract", "ok", f"Learned from {len(parts)} file(s): {len(cols)} columns. It is a JSON file: loosen or tighten what you know better", lines, f"contract check <new file> --contract {out}", contract=str(out))


def about(ws, t, s, c):
    st = s.stats[c.name]
    out = {"type": family(c.type), "empty": 1 - st["filled"] / max(1, t.rows), "personal": s.people.get(c.name)}
    if out["personal"] or not st["filled"]:
        return out
    k, n = q(c.name), q(t.name)
    if c.type in ("VARCHAR", "BOOLEAN") and st["different"] <= 60 and st["different"] < 0.2 * st["filled"]:
        out["values"] = {str(v): m / st["filled"] for v, m in ws.rows(f"SELECT {k}, count(*) FROM {n} WHERE {k} IS NOT NULL GROUP BY 1 ORDER BY 1")}
    elif c.number and c.name not in s.keys and not (look.ID.search(c.name) and st["different"] > 60):
        out["low"], out["high"] = st["min"], st["max"]
        qs = [float(x) for x in ws.one(f"SELECT quantile_cont({k}::DOUBLE, [0.1,0.2,0.25,0.3,0.4,0.5,0.6,0.7,0.75,0.8,0.9]) FROM {n} WHERE isfinite({k}::DOUBLE)")[0]]
        edges = sorted({x for i, x in enumerate(qs) if i not in (2, 8)})
        if len(edges) >= 2:
            out |= {"edges": edges, "shares": shares(ws, t, c, edges), "middle": qs[5], "half": qs[8] - qs[2]}
    return out


def family(kind):
    return "number" if kind.startswith("DECIMAL") or "INT" in kind or kind in ("DOUBLE", "FLOAT") else "date" if kind.startswith(("DATE", "TIMESTAMP")) else {"VARCHAR": "text", "BOOLEAN": "yes/no"}.get(kind, kind.lower())


def shares(ws, t, c, edges):
    k = f"{q(c.name)}::DOUBLE"
    case = " ".join(f"WHEN {k} <= {e!r} THEN {i}" for i, e in enumerate(edges))
    got = dict(ws.rows(f"SELECT CASE {case} ELSE {len(edges)} END b, count(*) FROM {q(t.name)} WHERE isfinite({k}) GROUP BY 1"))
    total = sum(got.values()) or 1
    return [got.get(i, 0) / total for i in range(len(edges) + 1)]


def check(args):
    file = args.files[0]
    if len(args.files) > 1:
        raise Trouble("Check one file at a time")
    path = where_is(args, file)
    book = read_json(path)
    if not book or "columns" not in book:
        raise Trouble(f"No contract for {Path(file).name}. Learn one from a good version: contract learn <file>, or give --contract <file.json>")
    breaches = []

    def say(level, code, text, column=None, size=None):
        breaches.append({"level": level, "code": code, "column": column, "text": plain(text, 220), "size": size})
    with Workspace([file], tables=[args.table or book.get("table")] if args.table or book.get("table") else None) as ws:
        t = ws.table()
        files = ws.hashes()
        for level, code, text in t.notes:
            if level == "bad":
                say(level, code, text)
        lo, hi = book["rows"]
        if not lo <= t.rows <= hi:
            say("bad" if t.rows < 0.5 * lo or t.rows > 2 * hi else "warn", "volume", f"{t.rows:,} rows; expected {lo:,} to {hi:,}")
        have = {c.name: c for c in t.cols}
        new = [c for c in have if c not in book["columns"]]
        if new:
            say("note", "new-column", f"New column(s): {', '.join(new[:8])}")
        s = look.Seen(t)
        if t.rows:
            look.basics(ws, t, s)
        drift = {}
        for name, want in book["columns"].items():
            c = have.get(name)
            if c is None:
                if want.get("required", True):
                    say("bad", "column-gone", f"{name} is gone", name)
                continue
            if not t.rows:
                continue
            st, k, n = s.stats[name], q(name), q(t.name)
            if not st["filled"]:
                if want["empty_at_most"] < 1:
                    say("bad", "all-empty", f"{name} is completely empty", name)
                continue
            if family(c.type) != want["type"]:
                say("bad", "type", f"{name} was {want['type']}, now {family(c.type)}" + (f" ({c.raw['filled'] - max(c.raw['num'], c.raw['iso']):,} values don't fit)" if c.text and c.type == "VARCHAR" and c.raw and want["type"] != "text" else ""), name)
                continue
            gone = 1 - st["filled"] / t.rows
            if gone > want["empty_at_most"] + 1e-9:
                # A handful of empty values in a big file is a slip, a tenth is a broken pipe.
                say("bad" if gone > want["empty_at_most"] + 0.1 or want.get("unique") else "warn", "empty", f"{name}: {pct(gone)} empty, at most {pct(want['empty_at_most'])} expected", name, gone)
            if want.get("unique"):
                again = st["filled"] - ws.one(f"SELECT count(DISTINCT {k}) FROM {n}")[0]
                if again:
                    say("bad", "not-unique", f"{name} must be unique, but {again:,} row(s) repeat one", name)
            if "values" in want:
                known = set(want["values"])
                got = {str(v): m for v, m in ws.rows(f"SELECT {k}, count(*) FROM {n} WHERE {k} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 5000")}
                fresh = {v: m for v, m in got.items() if v not in known}
                if fresh:
                    share = sum(fresh.values()) / st["filled"]
                    say("bad" if share > 0.05 else "warn", "new-values", f"{name}: {len(fresh)} value(s) never seen before ({', '.join(repr(plain(v, 20)) for v in list(fresh)[:4])}), {pct(share)} of the rows", name, share)
                keys = [*want["shares"], *fresh]
                drift[name] = psi([want["shares"].get(v, 0) for v in keys], [got.get(v, 0) / st["filled"] for v in keys], book["learned_rows"], st["filled"])
            elif "min" in want:
                out = ws.one(f"SELECT count(*), min({k}), max({k}) FROM {n} WHERE {k} < {want['min']!r} OR {k} > {want['max']!r}")
                if out[0]:
                    share = out[0] / st["filled"]
                    # A learned range has no hard edge: a stray value a little further out comes with every new version. An impossible sign, many or far ones don't.
                    span = want["max"] - want["min"]
                    stray = want.get("soft") and out[0] <= max(2, 3 * t.rows / book["learned_rows"]) and out[1] >= want["min"] - 0.5 * span and out[2] <= want["max"] + 0.5 * span and not (want["min"] >= 0 > out[1])
                    say("note" if stray else "bad" if share > 0.01 else "warn", "range", f"{name}: {out[0]:,} value(s) outside {num(want['min'])} to {num(want['max'])} (from {num(float(out[1]))} to {num(float(out[2]))})", name, share)
                if "edges" in want:
                    drift[name] = psi(want["shares"], shares(ws, t, c, want["edges"]), book["learned_rows"], st["filled"])
        for name, d in drift.items():
            want, c = book["columns"][name], have[name]
            if d >= 0.1:
                moved = ""
                if want.get("half"):
                    mid = float(ws.one(f"SELECT median({q(name)}::DOUBLE) FROM {q(t.name)}")[0])
                    moved = f": the middle went from {num(want['middle'])} to {num(mid)}"
                    factor = mid / want["middle"] if want["middle"] else 1
                    if any(abs(factor / x - 1) < 0.1 for x in (10, 100, 1000, 0.1, 0.01, 0.001)):
                        moved += f", {num(factor)} times as much: another unit?"
                say("bad" if d >= 0.25 else "warn", "drift", f"{name} moved {'a lot' if d >= 0.25 else 'somewhat'}{moved} (drift {d:.2f})", name, d)
        if book.get("fresh") and t.rows and not args.any_age:
            col = next((c for c in t.cols if c.name == book["fresh"]["column"] and c.time), None)
            if col:
                last = ws.one(f"SELECT max({q(col.name)})::DATE FROM {q(t.name)} WHERE {q(col.name)} <= current_date + 1")[0]
                age = (datetime.datetime.now(datetime.UTC).date() - last).days if last else None
                if age is not None and age > book["fresh"]["days_at_most"]:
                    say("warn", "stale", f"The newest {col.name} is {last}, {age} days ago; at most {book['fresh']['days_at_most']} expected")
        xray = film(ws, t, [], breaches)
    breaches.sort(key=lambda b: -{"bad": 2, "warn": 1, "note": 0}[b["level"]])
    level = next((l for l in ("bad", "warn") if any(b["level"] == l for b in breaches)), "ok")
    n = sum(b["level"] != "note" for b in breaches)
    if not args.no_record:
        key = dataset_id(file)
        write_json(data_dir() / "checks" / f"{key}.json", {"id": key, "at": now(), "name": Path(file).name, "path": str(Path(file).resolve()), "contract": str(path.resolve()), "sha256": files[0]["sha256"], "bytes": files[0]["bytes"], "mtime": files[0]["mtime"], "level": level, "breaches": breaches[:12],
                    "drift": sorted(({"column": k, "size": round(v, 3)} for k, v in drift.items()), key=lambda d: -d["size"])[:8]})
        if not (data_dir() / "datasets" / f"{key}.json").exists():
            from .records import save_dataset
            save_dataset(file, files[0], level, [{k: b[k] for k in ("level", "code", "column", "text")} for b in breaches if b["level"] != "note"], [{"name": t.name, "rows": t.rows, "cols": len(t.cols)}], columns=xray)
    lines = [f"{b['level'].upper():<5}{b['text']}  [{b['code']}]" for b in breaches] or ["Schema, empty values, ranges, categories, volume and distributions are as learned"]
    return answer("contract", level, "Keeps the contract" if level == "ok" else f"{n} thing(s) changed" + (": don't use it before they are explained" if level == "bad" else ": worth a look"), lines,
                  None if level == "ok" else "Find out why at the source. If the change is right, learn the contract again", breaches=breaches, drift=drift, rows=t.rows, contract=str(path), id=short_id(str(path)))
