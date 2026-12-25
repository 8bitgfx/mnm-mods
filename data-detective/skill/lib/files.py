"""Opens CSV, TSV, JSON(L), Parquet, Excel, SQLite or a folder of them as DuckDB tables, without losing or guessing in silence.

Text files come in as text. A column gets a type only when every value that isn't empty fits it, so nothing turns
into null unseen. The source is never written, and once the tables are there the engine is shut off from the disk.
"""
import csv, datetime, io, json, os, re, shutil, sqlite3, tempfile, time
from dataclasses import dataclass, field
from pathlib import Path
import duckdb
from .common import Trouble, sha_file

KINDS = {".csv": "csv", ".tsv": "csv", ".tab": "csv", ".txt": "csv", ".json": "json", ".jsonl": "json", ".ndjson": "json", ".parquet": "parquet", ".pq": "parquet",
         ".xlsx": "excel", ".xlsm": "excel", ".db": "sqlite", ".sqlite": "sqlite", ".sqlite3": "sqlite"}
MISSING = ("", "na", "n/a", "#n/a", "null", "none", "nan", "nil", "-", "--", "?", "missing", "#value!", "#ref!", "#div/0!", "\\n")
NUMBERS = ("BIGINT", "DOUBLE", "INTEGER", "SMALLINT", "TINYINT", "HUGEINT", "FLOAT", "UBIGINT", "UINTEGER", "USMALLINT", "UTINYINT", "UHUGEINT")
csv.field_size_limit(1 << 24)


def q(name):
    return '"' + str(name).replace('"', '""') + '"'


def lit(text):
    return "'" + str(text).replace("'", "''") + "'"


@dataclass
class Col:
    name: str
    type: str = "VARCHAR"
    text: bool = True        # it came in as text, so `raw` says what was in it
    raw: dict = field(default_factory=dict)

    @property
    def number(self):
        return self.type in NUMBERS or self.type.startswith("DECIMAL")

    @property
    def time(self):
        return self.type.startswith(("DATE", "TIMESTAMP"))


@dataclass
class Table:
    name: str
    path: str
    rows: int = 0
    cols: list = field(default_factory=list)
    notes: list = field(default_factory=list)   # what was found while opening: (level, code, text)
    raw: str = ""

    def col(self, name):
        for c in self.cols:
            if c.name == name:
                return c
        low = [c for c in self.cols if c.name.lower() == str(name).lower()]
        if len(low) == 1:
            return low[0]
        raise Trouble(f"{self.name} has no column {name!r}. It has: {', '.join(c.name for c in self.cols[:40])}")


class Workspace:
    """The tables of one command, in a temporary database that is deleted at the end."""

    def __init__(self, paths, memory=None, threads=None, tables=None, lock=True):
        for old in Path(tempfile.gettempdir()).glob("detective-work-*"):  # copies of data that a killed run left behind
            try:
                if time.time() - old.stat().st_mtime > 86400:
                    shutil.rmtree(old, ignore_errors=True)
            except OSError:
                pass
        self.dir = Path(tempfile.mkdtemp(prefix="detective-work-"))
        self.tables, self.files, self._n = [], {}, 0
        try:
            found = expand(paths)
            big = sum(p.stat().st_size for _, p in found) > 1 << 28
            self.con = duckdb.connect(str(self.dir / "work.duckdb") if big else ":memory:")  # small data stays in memory: quicker
            c = self.con
            c.execute(f"SET temp_directory={lit(self.dir / 'spill')}")
            c.execute(f"SET memory_limit={lit(memory or os.environ.get('DD_MEMORY') or '3GB')}")
            c.execute(f"SET threads={int(threads or os.environ.get('DD_THREADS') or min(6, os.cpu_count() or 2))}")
            c.execute("SET autoinstall_known_extensions=false; SET autoload_known_extensions=false; SET enable_progress_bar=false; SET TimeZone='UTC'")
            for name, path in found:
                self._open(path, name, tables)
            if not self.tables:
                raise Trouble("There is no table in there" + (f" called {', '.join(tables)}" if tables else ""))
            for t in self.tables:
                self._types(t)
            if lock:
                self.lock()
        except BaseException:
            self.close()
            raise

    def lock(self, also=()):
        parquet = [str(Path(p).resolve()) for p in self.files if kind_of(p) == "parquet"]
        self.con.execute(f"SET allowed_paths=[{', '.join(lit(p) for p in [*parquet, *map(str, also)])}]")
        self.con.execute("SET enable_external_access=false")
        self.con.execute("SET lock_configuration=true")

    def close(self):
        try:
            self.con.close()
        except Exception:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def rows(self, sql):
        try:
            return self.con.execute(sql).fetchall()
        except duckdb.Error as e:
            raise Trouble(f"SQL: {str(e).splitlines()[0][:300]}") from None

    def one(self, sql):
        return self.rows(sql)[0]

    def hashes(self):
        """Content hash of every file that was read. Worked out once, only when somebody needs it."""
        for p, sha in self.files.items():
            if sha is None:
                self.files[p] = sha_file(p)
        return [{"path": p, "sha256": sha, "bytes": os.path.getsize(p), "mtime": os.stat(p).st_mtime_ns // 1_000_000} for p, sha in self.files.items()]

    def table(self, name=None):
        if name:
            for t in self.tables:
                if t.name.lower() == name.lower():
                    return t
            raise Trouble(f"No table {name!r}. There are: {', '.join(t.name for t in self.tables)}")
        if len(self.tables) > 1:
            raise Trouble(f"There are several tables; choose with --table: {', '.join(t.name for t in self.tables[:30])}")
        return self.tables[0]

    def derive(self, sql, name="picked"):
        """A table made by the caller's own SELECT, for a test that needs a join or another grain."""
        check_select(self.con, sql)
        self.rows(f"CREATE TABLE {q(name)} AS {sql.rstrip().rstrip(';')}")
        t = Table(name, "derived", raw=q(name))
        self._describe(t)
        self.tables.append(t)
        return t

    def _free(self, stem):
        name = re.sub(r"\W+", "_", stem, flags=re.UNICODE).strip("_").lower() or "table"
        name = f"t_{name}" if name[0].isdigit() else name
        used, out, n = {t.name for t in self.tables}, name, 2
        while out in used:
            out, n = f"{name}_{n}", n + 1
        return out

    def _open(self, path, name, only):
        kind = kind_of(path)
        if os.path.getsize(path) == 0:
            raise Trouble(f"{Path(path).name} is empty (0 bytes)")
        self.files.setdefault(str(path), None)
        opener = {"csv": self._csv, "json": self._json, "parquet": self._parquet, "excel": self._excel, "sqlite": self._sqlite}[kind]
        before = len(self.tables)
        try:
            opener(str(path), name)
        except duckdb.Error as e:
            raise Trouble(f"{Path(path).name} can't be read as {kind}: {str(e).splitlines()[0][:240]}") from None
        if only:
            keep = {o.lower() for o in only}
            self.tables[before:] = [t for t in self.tables[before:] if t.name.lower() in keep]

    def _raw(self):
        self._n += 1
        return f"raw_{self._n}"

    def _describe(self, t):
        t.cols = [Col(r[0], r[1], r[1] == "VARCHAR") for r in self.con.execute(f"DESCRIBE SELECT * FROM {t.raw}").fetchall()]
        t.rows = self.con.execute(f"SELECT count(*) FROM {t.raw}").fetchone()[0]

    def _csv(self, path, name):
        t = Table(self._free(name), path)
        enc, note = encoding_of(path)
        if note:
            t.notes.append(note)
        use = path
        if enc != "utf-8" or re.search(r"[*?\[\]]", path):  # the engine reads UTF-8, and takes [ ] * ? in a name for a pattern
            use = str(self.dir / f"text_{self._n}.csv")
            with open(path, encoding=enc, errors="replace", newline="") as a, open(use, "w", encoding="utf-8", newline="") as b:
                while block := a.read(1 << 22):
                    b.write(block)
        head = shape_of(use)
        t.notes += head["notes"]
        cols = head["names"]
        t.raw = self._raw()
        spec = "{" + ", ".join(f"{lit(c)}: 'VARCHAR'" for c in cols) + "}"
        opts = f"delim={lit(head['delim'])}, quote='\"', escape='\"', header={str(head['header']).lower()}, skip={head['skip']}, columns={spec}, auto_detect=false, null_padding={str(head['pad']).lower()}"
        try:
            self.con.execute(f"CREATE TABLE {t.raw} AS SELECT * FROM read_csv({lit(use)}, {opts}, store_rejects=true, rejects_table='bad_{t.raw}', rejects_scan='scan_{t.raw}')")
            lost = self.con.execute(f"SELECT count(DISTINCT line), min(line), any_value(lower(error_type)) FROM bad_{t.raw}").fetchone()
        except duckdb.Error as e:  # invalid bytes further down than the look at the encoding went
            if "utf-8" not in str(e).lower() or use != path:
                raise
            use = str(self.dir / f"text_{self._n}.csv")
            with open(path, encoding="cp1252", errors="replace", newline="") as a, open(use, "w", encoding="utf-8", newline="") as b:
                shutil.copyfileobj(a, b, 1 << 22)
            t.notes.append(("warn", "encoding", "The text isn't UTF-8 all through; it was read as Windows-1252"))
            self.con.execute(f"DROP TABLE IF EXISTS {t.raw}")
            self.con.execute(f"CREATE TABLE {t.raw} AS SELECT * FROM read_csv({lit(use)}, {opts}, ignore_errors=true)")
            lost = (0, None, None)
        if lost[0]:
            t.notes.append(("bad", "broken-lines", f"{lost[0]:,} line{'s' if lost[0] > 1 else ''} could not be read and {'are' if lost[0] > 1 else 'is'} NOT in the counts (first: line {lost[1]}, {lost[2]})"))
        self._describe(t)
        self.tables.append(t)

    def _json(self, path, name):
        t = Table(self._free(name), path, raw=self._raw())
        use = path
        if re.search(r"[*?\[\]]", path):
            use = str(self.dir / f"text_{self._n}.json")
            shutil.copyfile(path, use)
        src = f"read_json_auto({lit(use)}, maximum_object_size=67108864, sample_size=-1)"
        cols = self.con.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()
        nested = [r[0] for r in cols if re.search(r"STRUCT|MAP|\[|JSON|UNION|VARIANT", r[1])]
        self.con.execute(f"CREATE TABLE {t.raw} AS SELECT " + ", ".join(f"CAST({q(r[0])} AS VARCHAR) AS {q(r[0])}" if r[0] in nested else q(r[0]) for r in cols) + f" FROM {src}")
        if nested:
            t.notes.append(("note", "nested", f"Nested values kept as JSON text in: {', '.join(nested[:8])}"))
        self._describe(t)
        self.tables.append(t)

    def _parquet(self, path, name):
        t = Table(self._free(name), path, raw=self._raw())
        use = path
        if re.search(r"[*?\[\]]", path):
            use = str(self.dir / f"text_{self._n}.parquet")
            shutil.copyfile(path, use)
            self.con.execute(f"CREATE TABLE {t.raw} AS SELECT * FROM read_parquet({lit(use)})")
        else:
            self.con.execute(f"CREATE VIEW {t.raw} AS SELECT * FROM read_parquet({lit(str(Path(path).resolve()))})")
        self._describe(t)
        self.tables.append(t)

    def _text_table(self, path, name, names, rows, notes=()):
        """Excel and SQLite come in through a text file, so they get the same careful typing as a CSV."""
        t = Table(self._free(name), path, notes=list(notes), raw=self._raw())
        names, more = fix_names(names)
        t.notes += more
        tmp = self.dir / f"{t.raw}.csv"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, quoting=csv.QUOTE_ALL, lineterminator="\n")
            for row in rows:
                w.writerow([cell(v) for v in row])
        spec = "{" + ", ".join(f"{lit(c)}: 'VARCHAR'" for c in names) + "}"
        self.con.execute(f"CREATE TABLE {t.raw} AS SELECT * FROM read_csv({lit(tmp)}, delim=',', quote='\"', escape='\"', header=false, columns={spec}, auto_detect=false)")
        tmp.unlink()
        self._describe(t)
        self.tables.append(t)

    def _excel(self, path, name):
        import openpyxl
        try:
            book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        except Exception as e:
            raise Trouble(f"{Path(path).name} can't be read as Excel: {str(e)[:160]}") from None
        try:
            for sheet in book.worksheets:
                rows = sheet.iter_rows(values_only=True)
                top, start = [], None
                for i, row in enumerate(rows):  # the header is the first row that is about as full as the fullest of the first 30
                    top.append(row)
                    if i >= 29:
                        break
                fill = [sum(v is not None for v in r) for r in top]
                if not fill or not max(fill):
                    continue
                start = next(i for i, n in enumerate(fill) if n >= max(1, 0.8 * max(fill)))
                width = max(i for r in top[start:] for i, v in enumerate(r) if v is not None) + 1
                notes = [("warn", "rows-above-header", f"Sheet {sheet.title}: {start} row(s) above the header were skipped")] if start else []

                def body():
                    for r in [*top[start + 1:]]:
                        if any(v is not None for v in r):
                            yield (*r[:width], *[None] * (width - len(r)))
                    for r in rows:
                        if any(v is not None for v in r):
                            yield (*r[:width], *[None] * (width - len(r)))
                title = name if len(book.worksheets) == 1 else f"{name}_{sheet.title}"
                self._text_table(path, title, [*top[start], *[None] * width][:width], body(), notes)
        finally:
            book.close()

    def _sqlite(self, path, name):
        try:
            db = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
            db.text_factory = lambda b: b.decode("utf-8", "replace")
            names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            for n in names:
                cur = db.execute(f"SELECT * FROM {q(n)}")
                self._text_table(path, n, [d[0] for d in cur.description], cur)
        except sqlite3.Error as e:
            raise Trouble(f"{Path(path).name} can't be read as SQLite: {e}") from None
        finally:
            try:
                db.close()
            except NameError:
                pass

    def _types(self, t):
        """Decides each text column's type from all its values and makes the typed table that everything else uses."""
        if t.path == "derived":
            return
        text = [c for c in t.cols if c.text]
        keys = list(LOOKS(0))
        first = ("filled", "tokens", "na", "two", "int", "zero", "long", "num")  # enough for a plain number; only the others get the long look

        def count(cols, which):
            for i in range(0, len(cols), 30):
                part = cols[i:i + 30]
                # Trimmed and judged missing once, below; else the planner chews on the same words twenty times for each column.
                base = ", ".join(f"{q(c.name)} AS x{j}, trim(x{j}) AS v{j}, (x{j} IS NULL OR lower(v{j}) IN ({', '.join(lit(m) for m in MISSING)})) AS g{j}" for j, c in enumerate(part))
                got = self.con.execute(f"SELECT {', '.join(LOOKS(j)[k] for j in range(len(part)) for k in which)} FROM (SELECT {base} FROM {t.raw})").fetchone()
                for j, c in enumerate(part):
                    c.raw.update(zip(which, got[j * len(which):]))
        for c in text:
            c.raw = dict.fromkeys(keys, 0)
        count(text, first)
        count([c for c in text if c.raw["num"] < c.raw["filled"] or c.raw["zero"] or c.raw["long"] or not c.raw["filled"]], [k for k in keys if k not in first])
        exprs = []
        for c in t.cols:
            if not c.text:
                exprs.append(q(c.name))
                continue
            c.type, expr = decide(c)
            exprs.append(f"{expr} AS {q(c.name)}")
        # A view for Parquet, because it is quick already; the rest was copied once and is typed once.
        how = "VIEW" if kind_of(t.path) == "parquet" else "TABLE"
        self.con.execute(f"CREATE {how} {q(t.name)} AS SELECT {', '.join(exprs)} FROM {t.raw}")
        dates = [c for c in t.cols if c.text and c.time and c.raw["slash"]]
        if dates:
            got = self.con.execute(f"SELECT {', '.join(f'count({q(c.name)})' for c in dates)} FROM {q(t.name)}").fetchone()
            for c, n in zip(dates, got):
                if n < c.raw["filled"]:
                    t.notes.append(("bad", "impossible-dates", f"{c.name}: {c.raw['filled'] - n:,} date(s) don't exist, such as 31 February; they count as empty"))


def kind_of(path):
    return KINDS.get(Path(path).suffix.lower())


def expand(paths):
    out = []
    for p in paths:
        p = Path(p).expanduser()
        if p.is_dir():
            found = sorted(f for f in p.rglob("*") if f.is_file() and kind_of(f) and f.stat().st_size and not any(x.startswith(".") for x in f.relative_to(p).parts))
            if not found:
                raise Trouble(f"No CSV, TSV, JSON, Parquet, Excel or SQLite file in {p}")
            if len(found) > 60:
                raise Trouble(f"{len(found)} data files in {p}. Name a smaller folder or the files (at most 60)")
            out += [(f.stem, f.resolve()) for f in found]
        elif not p.is_file():
            raise Trouble(f"No such file: {p}")
        elif not kind_of(p):
            raise Trouble(f"{p.name}: only {', '.join(sorted(KINDS))} can be read" + (". Save the old .xls as .xlsx first" if p.suffix.lower() == ".xls" else ""))
        else:
            out.append((p.stem, p.resolve()))
    return out


def encoding_of(path):
    with open(path, "rb") as f:
        head = f.read(1 << 24)
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16", ("note", "encoding", "UTF-16 text (Excel's 'Unicode text'); read as such")
    if head.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig", None
    if b"\0" in head[:4000] and head[1:2000:2].count(0) > 400:
        return "utf-16-le", ("note", "encoding", "UTF-16 text without a mark; read as such")
    try:
        head.decode("utf-8") if len(head) < 1 << 24 else head[: head.rfind(b"\n") + 1].decode("utf-8")
        return "utf-8", None
    except UnicodeDecodeError as e:
        line = head.count(b"\n", 0, e.start) + 1
        return "cp1252", ("warn", "encoding", f"Not UTF-8 (first at line {line:,}); read as Windows-1252. If accents look wrong, the file came from another system")


def fix_names(names):
    out, notes, seen, blank, twice = [], [], set(), 0, []
    for i, n in enumerate(names):
        name = re.sub(r"\s+", " ", str(n)).strip() if n is not None else ""
        if not name:
            name, blank = f"column_{i + 1}", blank + 1
        if name.lower() in seen:
            twice.append(name)
            k = 2
            while f"{name}_{k}".lower() in seen:
                k += 1
            name = f"{name}_{k}"
        seen.add(name.lower())
        out.append(name)
    if blank:
        notes.append(("warn", "blank-header", f"{blank} column(s) have no name; they are called column_<n>"))
    if twice:
        notes.append(("warn", "same-header", f"The same column name twice: {', '.join(twice[:5])}; the later one got a number"))
    return out, notes


def shape_of(path):
    """Delimiter, header and skipped lines of a UTF-8 text file, from its first 500 lines."""
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        lines = [l for _, l in zip(range(500), iter(lambda: f.readline(1 << 20), ""))]
    text, best = "".join(lines), None
    for d in ",\t;|":
        rows = [r for r in csv.reader(io.StringIO(text), delimiter=d) if r]
        counts = [len(r) for r in rows]
        if not counts:
            continue
        mode = max(set(counts), key=lambda k: (counts.count(k), k))
        if mode > 1:
            score = (counts.count(mode) / len(counts), mode)
            if best is None or score > best[0]:
                best = (score, d, mode, rows)
    if best is None or best[0][0] < 0.3:
        rows = [[l.strip("\r\n").strip('"')] for l in lines if l.strip()]
        best = ((1, 1), ",", 1, rows)
    _, delim, width, rows = best
    first = next((i for i, r in enumerate(rows) if len(r) == width), 0)
    notes = []
    names, body = rows[first], rows[first + 1:]
    if first:
        notes.append(("warn", "rows-above-header", f"{first} line(s) above the header were skipped"))
    # A row one field shorter than the data: R writes row names without a header for them.
    simple = [n.strip() for n in names]
    header = all(n and not re.fullmatch(r"[-+]?[\d.,]+%?|\d{4}-\d\d-\d\d.*", n) for n in simple if n) and any(simple)
    if header and body and len(set(simple)) == len(simple):
        again = sum(any(r[i].strip() == n for r in body if len(r) == width) for i, n in enumerate(simple))
        header = again <= width / 2
    if not header:
        notes.append(("warn", "no-header", "No header line was found; the columns are called column_1, column_2 and so on"))
        names = [None] * width
    fixed, more = fix_names(names)
    if header:
        notes += more
    # Physical lines before the header: blank ones count too for the reader.
    skip, seen = 0, 0
    if first:
        for i, l in enumerate(lines):
            if l.strip("\r\n"):
                if seen == first:
                    skip = i
                    break
                seen += 1
    short = sum(len(r) < width for r in body) / max(1, len(body))
    if short > 0.5:
        notes.append(("warn", "short-lines", f"{short:.0%} of the lines have fewer fields than the header; the rest counts as empty"))
    return {"delim": delim, "names": fixed, "header": header, "skip": skip, "pad": short > 0.5, "notes": notes}


def cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, datetime.datetime):
        return v.date().isoformat() if v.time() == datetime.time(0) else v.isoformat(" ")
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(v)
    return "<bytes>" if isinstance(v, bytes) else str(v)


SEPS = ("/", ".", "-")
TAILS = ("", " %H:%M", " %H:%M:%S", " %I:%M %p", " %I:%M:%S %p")


def formats(order):
    a, b = ("%d", "%m") if order == "dmy" else ("%m", "%d")
    return [f"{a}{s}{b}{s}{y}{t}" for y in ("%Y", "%y") for s in SEPS for t in TAILS]


SLASH = r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})( \d{1,2}:\d\d(:\d\d)?( [AaPp][Mm])?)?"


def LOOKS(j):
    """What is in text column number j, as counts over all rows. x is the value, v without spaces around it, g whether it is missing."""
    x, v, gone = f"x{j}", f"v{j}", f"g{j}"
    is_ = lambda rx: f"regexp_full_match({v}, {lit(rx)})"
    n = lambda cond: f"count(*) FILTER (NOT {gone} AND {cond})"
    part = lambda i: f"TRY_CAST(regexp_extract({v}, {lit(SLASH)}, {i}) AS INTEGER)"
    return {
        "filled": f"count(*) FILTER (NOT {gone})",
        "tokens": f"count(*) FILTER ({x} IS NOT NULL AND {v} <> '' AND {gone})",
        "na": f"count(*) FILTER ({v} = 'NA')",
        "two": f"count(*) FILTER ({is_('[A-Z]{2}')})",
        "int": n(is_(r"[+-]?\d{1,18}")),
        "zero": n(is_(r"0\d+")),
        "long": n(is_(r"\d{16,}")),
        "num": n(f"TRY_CAST({v} AS DOUBLE) IS NOT NULL AND {is_('[-+.0-9eE]+')}"),
        "sci": n(is_(r"\d(\.\d+)?[eE]\+\d\d")),
        "dressed": n(is_(r"[-+(]?\s*[€$£¥]?\s*[-+]?\d[\d ,.]*\s*([€$£¥%]|USD|EUR|GBP)?\)?") + f" AND TRY_CAST({v} AS DOUBLE) IS NULL AND NOT " + is_(SLASH)),
        "comma": n(is_(r"[-+]?\d+,\d{1,2}|[-+]?\d{1,3}(\.\d{3})+(,\d+)?")),
        "iso": n(is_(r"\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?") + f" AND TRY_CAST({v} AS TIMESTAMP) IS NOT NULL"),
        "clock": n(is_(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}.*")),
        "zone": n(is_(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}.*(Z|[+-]\d{2}:?\d{2})")),
        "slash": n(is_(SLASH)),
        "first": n(f"{is_(SLASH)} AND {part(1)} > 12"),
        "second": n(f"{is_(SLASH)} AND {part(2)} > 12"),
        "slash_clock": n(is_(SLASH) + f" AND contains({v}, ':')"),
        "bool": n(f"lower({v}) IN ('true', 'false')"),
        "space": f"count(*) FILTER ({x} <> {v})",
        "broken": f"count(*) FILTER (regexp_matches({x}, 'Ã[\\x80-\\xBF©¨¤¶¼«±§¡³­]|â€|Â[ £©°]|\\x{{FFFD}}'))",
    }


def decide(c):
    r, v = c.raw, f"trim({q(c.name)})"
    # "NA" is Namibia in a column of country codes.
    words = [m for m in MISSING if not (m == "na" and r["na"] and r["two"] > 0.8 * (r["filled"] + r["na"]) and r["two"] > r["na"])]
    if len(words) < len(MISSING):
        r["namibia"], r["filled"], r["tokens"] = True, r["filled"] + r["na"], r["tokens"] - r["na"]
    expr = f"CASE WHEN lower({v}) IN ({', '.join(lit(m) for m in words)}) THEN NULL ELSE {v} END"
    n = r["filled"]
    if not n:
        return "VARCHAR", expr
    if r["int"] == n and not r["zero"]:
        return "BIGINT", f"CAST({expr} AS BIGINT)"
    if r["num"] == n and not r["zero"] and not r["long"]:
        return "DOUBLE", f"CAST({expr} AS DOUBLE)"
    if r["iso"] == n and r["zone"] in (0, n):
        kind = "TIMESTAMP" if r["clock"] else "DATE"
        return kind, f"CAST({expr} AS {kind})"
    if r["slash"] == n and bool(r["first"]) != bool(r["second"]):
        fits = ", ".join(lit(f) for f in formats("dmy" if r["first"] else "mdy"))
        kind = "TIMESTAMP" if r["slash_clock"] else "DATE"
        return kind, f"CAST(try_strptime({expr}, [{fits}]) AS {kind})"
    if r["bool"] == n:
        return "BOOLEAN", f"CAST({expr} AS BOOLEAN)"
    return "VARCHAR", expr


READS = ("SELECT_NODE", "SET_OPERATION_NODE", "RECURSIVE_CTE_NODE", "CTE_NODE")


def check_select(con, sql):
    """One reading statement, nothing else. The engine is shut off from files as well; this is the first of two doors."""
    try:
        parts = con.extract_statements(sql)
    except duckdb.Error as e:
        raise Trouble(f"SQL: {str(e).splitlines()[0][:300]}") from None
    if len(parts) != 1 or parts[0].type != duckdb.StatementType.SELECT:
        raise Trouble("Only one SELECT is allowed here. Nothing can be written, attached or set")
    # WITH a AS (COPY ... TO 'data.parquet') SELECT 1 counts as a SELECT and writes; so may a query inside a string.
    tree = json.loads(con.execute(f"SELECT json_serialize_sql({lit(sql)})").fetchone()[0])
    todo = [tree]
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            kind, call = str(x.get("type", "")), str(x.get("function_name", "")).lower()
            if kind.endswith("_NODE") and kind not in READS or call in ("query", "json_execute_serialized_sql") or "external_resource" in call:
                raise Trouble("Only reading is allowed here. A part of this SELECT writes, or runs SQL out of a text")
        todo += x.values() if isinstance(x, dict) else x if isinstance(x, list) else ()
    if tree.get("error"):
        raise Trouble(f"SQL: {str(tree.get('error_message'))[:300]}")
