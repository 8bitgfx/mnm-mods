"""Example data for the dashboard, in a folder of its own, so it never mixes with real records. `build` makes the bundle again with the real tools."""
import json, os, re, shutil, tempfile
from pathlib import Path
import numpy as np
from . import plant
from .common import Trouble, answer, data_dir, now, read_json, read_lines, records, write_json
from .records import dataset_id

BUNDLE = Path(__file__).resolve().parent.parent / "demo"
KINDS = ("datasets", "findings", "checks", "lineage", "contracts")


def main(args):
    os.environ.pop("DD_DEMO", None)
    return {"load": load, "remove": remove, "build": build}[args.what]()


def remove():
    home = data_dir(True)
    if home.exists() and not (home / "demo.json").is_file():
        raise Trouble(f"{home} has no mark of the demo in it, so it stays")
    shutil.rmtree(home, ignore_errors=True)
    return answer("demo", "ok", "The demo is gone. Your own records are as they were")


def load():
    remove()
    home, book = data_dir(True), read_json(BUNDLE / "records.json")
    (home / "files").mkdir(parents=True)
    write_json(home / "demo.json", {"demo": True})
    for f in (BUNDLE / "files").iterdir():
        shutil.copyfile(f, home / "files" / f.name)
    here = lambda x: json.loads(json.dumps(x).replace("<demo>/", json.dumps(str(home / "files") + os.sep)[1:-1]))
    start = now()
    for r in here(book):
        kind, rec = r["kind"], r["record"]
        for k in ("at", "added", "looked"):
            if k in rec:
                rec[k] += start
        if "mtime" in rec and Path(rec["path"]).is_file():
            rec["mtime"] = os.stat(rec["path"]).st_mtime_ns // 1_000_000
        if kind == "ledger":
            with open(home / "ledger.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
        else:
            write_json(home / kind / f"{rec['id']}.json", rec)
    return answer("demo", "ok", "The demo is on the dashboard, marked as such", [], "demo remove takes it away. DD_DEMO=1 in front of a command works on the demo's records")


def build():
    """A coffee shop's half year. Made up, but every number in it came out of the tools."""
    from .main import run_tool
    with tempfile.TemporaryDirectory(prefix="detective-demo-", ignore_cleanup_errors=True) as tmp:
        keep = os.environ.get("MNM_MOD_DATA")
        os.environ["MNM_MOD_DATA"] = str(Path(tmp) / "data")
        files = Path(tmp) / "files"
        files.mkdir()
        run = lambda *a: run_tool([str(x) for x in a])
        find = lambda say, *a, **k: run("finding", "add", *(["--rejected"] if k.get("rejected") else []), "--say", say, "--", *a)
        try:
            raw, _ = plant.shop(files, 11, dirty=True, n=1600, name="orders_raw.csv")
            run("look", raw)
            write_json(files / "orders_recipe.json", {"source": "orders_raw.csv", "output": "orders.csv", "steps": [
                {"do": "missing", "columns": ["price"], "values": [-999], "why": "-999 stands for unknown"}, {"do": "number", "columns": ["amount"], "why": "some have a dollar sign"},
                {"do": "map", "column": "country", "values": {"germany": "Germany", "FRANCE": "France"}, "why": "one country, one name"}, {"do": "dedupe", "by": ["order_id"], "keep": "first", "why": "entered twice"},
                {"do": "drop_rows", "where": "shipped_date < order_date", "why": "shipped before it was ordered"}, {"do": "derive", "name": "parcel", "sql": "CASE WHEN parcel_cm < 3 THEN parcel_cm * 100 ELSE parcel_cm END", "why": "some were in metres"}, {"do": "drop_columns", "columns": ["parcel_cm"], "why": "replaced by parcel"}, {"do": "rename", "from": "parcel", "to": "parcel_cm"}]})
            run("clean", "run", files / "orders_recipe.json")
            orders = files / "orders.csv"
            run("look", orders)
            run("contract", "learn", orders, "--force")
            newer, _ = plant.shop(files, 12, n=1500, name="orders_june.csv", shift=1.3)
            run("contract", "check", newer, "--contract", data_dir() / "contracts" / f"{dataset_id(orders)}.json", "--any-age")
            find("An order brings {value} EUR on average", "ask", orders, "--sql", "SELECT round(avg(amount), 2) FROM orders")
            find("{value} orders come from Germany", "ask", orders, "--sql", "SELECT count(*) FROM orders WHERE country = 'Germany'")
            exp = plant.experiment(files, 13, 1.1, n=3000)
            run("look", exp)
            find("The new checkout brings {value} EUR more for each customer ({low} to {high})", "ab", exp, "--variant", "variant", "--metric", "spend", "--pre", "spend_before", "--unit", "user_id")
            r = np.random.default_rng(14)
            n = 1500
            fan, app = r.normal(8, 3, n), r.random(n) < 0.4
            card = r.random(n) < 1 / (1 + np.exp(-(fan - 8) / 2 - 0.5 * app))
            loyal = plant.save(files / "loyalty.csv", ["visits_last_year", "uses_app", "loyalty_card", "spend"], [np.round(np.clip(fan, 0, None), 1), app.astype(int), card.astype(int), np.round(20 + 6 * np.clip(fan, 0, None) + 5 * app + r.normal(0, 12, n), 2)])
            run("look", loyal)
            find("Loyalty cards were thought to raise spending; once earlier visits are held fixed {value} EUR is left ({low} to {high})", "cause", loyal, "--graph", "visits_last_year -> loyalty_card, uses_app -> loyalty_card, visits_last_year -> spend, uses_app -> spend, loyalty_card -> spend", "--treatment", "loyalty_card", "--outcome", "spend", rejected=True)
            tea = plant.simpson(files, 15)
            os.replace(tea, files / "deliveries.csv")
            text = (files / "deliveries.csv").read_text(encoding="utf-8").replace("case,treated,recovered,severity", "delivery,express,on_time,distance", 1).replace("severe", "far").replace("mild", "near")
            (files / "deliveries.csv").write_text(text, encoding="utf-8", newline="\n")
            run("look", files / "deliveries.csv")
            find("Express seems to be on time less often ({value}), but only because far deliveries go express", "test", files / "deliveries.csv", "--outcome", "on_time", "--by", "express", rejected=True)
            habits = plant.noise(files, 16, k=24, n=300)
            os.replace(habits, files / "weather.csv")
            text = (files / "weather.csv").read_text(encoding="utf-8")
            (files / "weather.csv").write_text(re.sub(r"habit_", "reading_", text), encoding="utf-8", newline="\n")
            run("look", files / "weather.csv")
            run("test", files / "weather.csv", "--outcome", "sales", "--screen")
            stock = plant.save(files / "stock.csv", ["bean", "kg"], [[f"bean {i}" for i in range(30)], np.round(r.gamma(4, 5, 30), 1)])
            run("look", stock)
            find("{value} kg of beans are in stock", "ask", stock, "--sql", "SELECT round(sum(kg), 1) FROM stock")
            with open(stock, "a", encoding="utf-8", newline="") as f:  # one finding whose data moved on, to show what that looks like
                f.write("bean 30,18.5\n")
            end, book = now(), []
            here = json.dumps(str(files) + os.sep)[1:-1]
            for kind in KINDS:
                book += [{"kind": kind, "record": x} for x in records(kind)]
            book += [{"kind": "ledger", "record": x} for x in read_lines(data_dir() / "ledger.jsonl")]
            for i, b in enumerate(book):
                for k in ("at", "added", "looked"):
                    if k in b["record"]:
                        b["record"][k] -= end + 3600000 * (1 + i % 40)
            text = json.dumps(book, ensure_ascii=False, separators=(",", ":")).replace(here, "<demo>/")
            left = str(Path(tmp).name)
            text = text.replace(json.dumps(str(data_dir()) + os.sep)[1:-1], "<demo>/")
            if left in text:
                raise Trouble("A path of this computer is left in the bundle")
            shutil.rmtree(BUNDLE, ignore_errors=True)
            (BUNDLE / "files").mkdir(parents=True)
            for f in files.iterdir():
                shutil.copyfile(f, BUNDLE / "files" / f.name)
            (BUNDLE / "records.json").write_text(text + "\n", encoding="utf-8", newline="\n")
        finally:
            os.environ.pop("MNM_MOD_DATA", None) if keep is None else os.environ.__setitem__("MNM_MOD_DATA", keep)
    return answer("demo", "ok", f"Bundle made: {sum(f.stat().st_size for f in BUNDLE.rglob('*') if f.is_file()):,} bytes")
