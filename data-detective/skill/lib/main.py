"""The commands and their options. Exit codes: 0 fine, 1 worth a look or not shown, 2 bad or not true, 3 could not run."""
import argparse, sys
from .common import Trouble, data_dir, plain, records, show

GUIDE = """From messy files to findings one can defend.

  look      <files|folder>                    what is in them, and what would make an answer wrong
  ask       <files> --sql "SELECT ..."        read-only SQL that warns of joins that multiply and filters that lose rows
  clean     suggest <file> --out recipe.json  then: clean run recipe.json
  contract  learn <good files>                then: contract check <new file>
  test      <file> --outcome y --by x         the fitting test, effect size, traps, and all tries counted
  ab        <file> --variant v --metric m     an experiment: split, CUPED, looking early
  power     --base 0.05 --change 0.01         how many rows it takes
  cause     <file> --graph "z->x, z->y, x->y" --treatment x --outcome y     (or --did)
  leak      <train> --test <test> --target y  (or --split <column>)
  finding   add --say "... {value} ..." -- ask|test|ab|cause ...            (or list)
  chart     <files> --sql "..." --kind bar --title "..." --out x.svg
  report    build --out report.html
  rederive  [ids]                             works every number out again
  status | forget <dataset or finding id> | demo load|remove | selftest

A table is called after its file: orders.csv is "orders". Each command has --help and --json.
Exit codes: 0 fine, 1 worth a look or not shown, 2 bad or not true, 3 could not run."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Trouble(f"{message}. {self.prog} --help")


def parser():
    p = Parser(prog="detective.py", description=GUIDE, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="tool", metavar="command", parser_class=Parser)

    def tool(name, about, files="+", **more):
        s = sub.add_parser(name, help=about.split("\n")[0].replace("%", "%%"), description=about, formatter_class=argparse.RawDescriptionHelpFormatter, **more)
        if files:
            s.add_argument("files", nargs=files, help="CSV, TSV, JSON(L), Parquet, Excel, SQLite, or a folder")
        s.add_argument("--json", action="store_true", help="one line of JSON")
        s.add_argument("--no-record", action="store_true", help="leave no trace in the dashboard or the ledger")
        return s
    s = tool("look", "What is in the files, and the few things that would make an answer wrong.")
    s.add_argument("--table", action="append", help="only this table (may be repeated)")
    s.add_argument("--most", type=int, default=12, help="how many issues to print")
    s.add_argument("--all", action="store_true", help="print every column")
    s.add_argument("--fresh-hours", type=float, help="the dashboard warns when the file is older than this")
    s = tool("ask", "SQL (DuckDB) over the files, read-only.")
    s.add_argument("--sql", required=True)
    s.add_argument("--table", action="append")
    s.add_argument("--rows", type=int, default=50)
    s.add_argument("--seconds", type=int, default=60)
    s.add_argument("--force", action="store_true", help="also when it compares every row with every row")
    s.add_argument("--show-personal", action="store_true", help="don't hide what looks like data about people")
    from .clean import HELP
    s = tool("clean", "Clean by a recipe.\n\n" + HELP, files=None)
    two = s.add_subparsers(dest="what", required=True, parser_class=Parser)
    a = two.add_parser("suggest", help="writes a draft recipe from what look finds")
    a.add_argument("file"), a.add_argument("--out", required=True), a.add_argument("--table"), a.add_argument("--force", action="store_true"), a.add_argument("--json", action="store_true"), a.add_argument("--no-record", action="store_true")
    a = two.add_parser("run", help="runs a recipe", description=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("recipe"), a.add_argument("--force", action="store_true"), a.add_argument("--json", action="store_true"), a.add_argument("--no-record", action="store_true")
    s = tool("contract", "Learn what good data looks like, and hold new versions against it.", files=None)
    two = s.add_subparsers(dest="what", required=True, parser_class=Parser)
    for name, about in (("learn", "from one or several good files"), ("check", "one new file")):
        a = two.add_parser(name, help=about)
        a.add_argument("files", nargs="+"), a.add_argument("--contract", help="where the contract is (default: with the dashboard's data)"), a.add_argument("--table"), a.add_argument("--json", action="store_true"), a.add_argument("--no-record", action="store_true")
        if name == "learn":
            a.add_argument("--force", action="store_true", help="learn although the data has problems"), a.add_argument("--fresh-days", type=int)
        else:
            a.add_argument("--any-age", action="store_true", help="don't complain about old data")

    def common(s):
        s.add_argument("--table"), s.add_argument("--sql", help="a SELECT that makes the table to work on")
        s.add_argument("--where", help="SQL condition; it is part of the question, so another one is another try")
        s.add_argument("--cluster", help="rows that belong together, such as user_id")
        s.add_argument("--matters", type=float, help="the smallest effect that would matter, in the outcome's own unit (0.01 = one point of a share)")
        s.add_argument("--success", help="which value of a yes/no outcome counts")
    s = tool("test", "Chooses the test, gives the effect with its interval, counts all tries, and looks for reasons not to believe it.")
    common(s)
    s.add_argument("--outcome", required=True), s.add_argument("--by"), s.add_argument("--after", help="second measurement of the same rows: outcome is the first")
    s.add_argument("--first", help="which group is the base"), s.add_argument("--experiment", action="store_true", help="groups were drawn by lot")
    s.add_argument("--selected", action="store_true", help="rows were picked for an extreme first value"), s.add_argument("--looks", type=int, help="how often somebody looked at this before")
    s.add_argument("--screen", action="store_true", help="try every column against the outcome"), s.add_argument("--most", type=int, default=15)
    s = tool("ab", "An experiment with two variants.")
    common(s)
    s.add_argument("--variant", required=True), s.add_argument("--metric", required=True), s.add_argument("--unit", help="who was drawn, such as user_id: rows are added up for each"), s.add_argument("--pre", help="the metric before the start (CUPED)")
    s.add_argument("--per", choices=("sum", "avg", "max"), help="how rows of one unit are put together"), s.add_argument("--expected", default="50/50", help="control/treatment"), s.add_argument("--control"), s.add_argument("--running", action="store_true", help="still going: use a p that allows looking every day"), s.add_argument("--looks", type=int)
    s = tool("power", "How many rows it takes.", files=None)
    s.add_argument("--base", type=float), s.add_argument("--change", type=float), s.add_argument("--sd", type=float), s.add_argument("--power", type=float, default=0.8), s.add_argument("--per-day", type=float), s.add_argument("--icc", type=float, help="how alike rows of one cluster are"), s.add_argument("--rows-each", type=float, default=1)
    s = tool("cause", "Cause or coincidence, given a graph you stand for.")
    common(s)
    s.add_argument("--graph", help='"age -> dose, age -> health, dose -> health"; a <-> b for something unmeasured'), s.add_argument("--treatment", required=True), s.add_argument("--outcome", required=True)
    s.add_argument("--treated", help="which value means treated"), s.add_argument("--negative", action="append", help="an outcome the treatment can't have changed"), s.add_argument("--randomized", action="store_true")
    s.add_argument("--did", action="store_true", help="difference in differences"), s.add_argument("--unit"), s.add_argument("--time"), s.add_argument("--start")
    s = tool("leak", "Does the test set or a column know the answer already?")
    s.add_argument("--test"), s.add_argument("--split", help="column that says train or test"), s.add_argument("--held", help="its value for the test set"), s.add_argument("--target"), s.add_argument("--group", help="must not be on both sides"), s.add_argument("--time", help="the moment of prediction"), s.add_argument("--table")
    s = tool("finding", "Keep a number with its command and data.", files=None)
    two = s.add_subparsers(dest="what", required=True, parser_class=Parser)
    a = two.add_parser("add")
    a.add_argument("--say", required=True, help="the sentence, with {value}, {low}, {high}, {p}"), a.add_argument("--unit"), a.add_argument("--rejected", action="store_true", help="kept as an idea that didn't hold"), a.add_argument("--evidence", metavar="PROJECT"), a.add_argument("--json", action="store_true"), a.add_argument("--no-record", action="store_true"), a.add_argument("command", nargs=argparse.REMAINDER)
    a = two.add_parser("list")
    a.add_argument("--json", action="store_true"), a.add_argument("--no-record", action="store_true")
    s = tool("chart", "A chart that doesn't mislead: name or time, number, and maybe low and high.")
    s.add_argument("--sql", required=True), s.add_argument("--kind", choices=("bar", "line", "dots", "hist"), required=True), s.add_argument("--title", required=True), s.add_argument("--unit"), s.add_argument("--note"), s.add_argument("--out", required=True)
    s = tool("report", "Findings as a page.", files=None)
    s.add_argument("what", choices=("build",)), s.add_argument("--out", required=True), s.add_argument("--title", default="Findings"), s.add_argument("--ids", nargs="*"), s.add_argument("--charts", nargs="*"), s.add_argument("--evidence", metavar="PROJECT")
    s = tool("rederive", "Works findings out again.", files=None)
    s.add_argument("ids", nargs="*"), s.add_argument("--evidence", metavar="PROJECT", help="those in the project's mnm-evidence"), s.add_argument("--seconds", type=float, default=100)
    tool("status", "What is registered, tried and found.", files=None)
    s = tool("forget", "Takes a dataset or finding off the dashboard. Files stay. The ledger of tries stays too.", files=None)
    s.add_argument("ids", nargs="+")
    s = tool("demo", "Example data on the dashboard, apart from your own.", files=None)
    s.add_argument("what", choices=("load", "remove", "build"))
    s = tool("selftest", "Holds the formulas and the referees against known answers.", files=None)
    s.add_argument("--quick", action="store_true"), s.add_argument("--rates", action="store_true", help="many runs: catches and false alarms (a quarter of an hour)")
    s.add_argument("--part", default="1/1", help="with --rates: only this share of the referees, such as 1/4")
    return p


def run_tool(argv):
    args = parser().parse_args(argv)
    t = args.tool
    if t is None:
        print(GUIDE)
        return None
    from importlib import import_module
    mod = lambda n: import_module(f".{n}", __package__)
    if t in ("look", "ask", "clean", "contract", "cause", "leak"):
        return mod(t).main(args)
    if t == "test":
        return mod("testing").main(args)
    if t in ("ab", "power"):
        return getattr(mod("testing"), t)(args)
    if t == "finding":
        return mod("report").add(args) if args.what == "add" else mod("report").list_(args)
    if t == "report":
        return mod("report").build(args)
    if t in ("chart", "rederive"):
        return getattr(mod("report"), t)(args)
    if t == "demo":
        return mod("demo").main(args)
    if t == "selftest":
        return mod("selftest").main(args)
    return forget(args) if t == "forget" else status()


def status():
    from .common import answer, read_lines
    data, found, tried = records("datasets"), records("findings"), read_lines(data_dir() / "ledger.jsonl")
    lines = [f"DATA     {d['id']}  {d['name']}: {d['level']}" + (f", {plain(d['issues'][0]['text'], 90)}" if d["issues"] else "") for d in data]
    lines += [f"FINDING  {f['id']}  {f['trust']}: {plain(f['say'], 100)}" for f in found]
    return answer("status", "ok", f"{len(data)} dataset(s), {len(found)} finding(s), {len({(r.get('family'), r.get('key')) for r in tried})} question(s) tried", lines, None, datasets=data, findings=found)


def forget(args):
    from .common import answer
    gone = []
    for i in args.ids:
        if not i.isalnum():
            raise Trouble(f"Not an id: {plain(i)}")
        for kind in ("datasets", "findings", "checks", "contracts", "lineage"):
            f = data_dir() / kind / f"{i}.json"
            if f.is_file():
                f.unlink()
                gone.append(f"{kind[:-1] if kind != 'lineage' else kind} {i}")
    if not gone:
        raise Trouble("Nothing with that id. status shows them")
    return answer("forget", "ok", f"Forgotten: {', '.join(gone)}. No data file was touched")


def main(argv):
    as_json = "--json" in argv and "--" not in argv[: argv.index("--json")]
    try:
        result = run_tool(argv)
        return show(result, as_json) if result else 0
    except Trouble as e:
        error = str(e)
    except KeyboardInterrupt:
        error = "Stopped"
    except MemoryError:
        error = "Out of memory. Set DD_MEMORY=2GB, or work on fewer columns"
    except OSError as e:
        error = f"{e.strerror or e}: {plain(e.filename or '', 200)}"
    if as_json:
        import json
        print(json.dumps({"tool": None, "level": "error", "error": error}, ensure_ascii=False))
    else:
        print(f"COULD NOT RUN: {error}", file=sys.stderr)
    return 3
