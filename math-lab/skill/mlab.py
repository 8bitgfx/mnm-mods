"""What the Python tools share: where records go, sealed evidence, one way to report, and a safe reader for formulas."""
import argparse, ast, hashlib, json, os, sys, time, uuid
from fractions import Fraction
from pathlib import Path

VERSION = "1.0.0"
PASS, FAIL, OPEN = "pass", "fail", "undecided"
CODES = {PASS: 0, FAIL: 1, OPEN: 2}
CODE_HELP = "Exit codes: 0 it holds or was found, 1 it is broken (a counterexample, a contradiction, a wrong step), 2 not settled, 3 bad input."


class Problem(Exception):
    """Something the caller can put right. Shown without a traceback."""


# ---------- records ----------

def data_root():
    base = os.environ.get("MNM_MOD_DATA")
    if not base:
        base = Path(os.environ.get("MNM_HOME") or Path.home() / ".mnm") / "mods-data" / "math-lab"
    return Path(base)


def write(file, text):
    """By a temp file and a rename, so a reader never sees half of it."""
    file.parent.mkdir(parents=True, exist_ok=True)
    temp = file.with_name(f".{file.name}.{uuid.uuid4().hex[:8]}.tmp")
    temp.write_text(text, encoding="utf-8", newline="\n")
    for again in range(20):
        try:
            os.replace(temp, file)
            return
        except PermissionError:  # Windows: somebody is reading it this moment
            time.sleep(0.05)
    temp.unlink(missing_ok=True)
    raise Problem(f"can't write {file.name}: another program holds it")


def plain(value):
    """JSON that Python and Node write the same way: no floats, no integers past 2^53, no odd objects."""
    if value is None or isinstance(value, (bool, str)):
        return value.encode("utf-8", "replace").decode("utf-8") if isinstance(value, str) else value
    if isinstance(value, int):
        return value if abs(value) < 2**53 else str(value)
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return str(value)


def seal(body):
    text = json.dumps({k: v for k, v in body.items() if k != "seal"}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def digest(text):
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def cut(text, most):
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[: most - 3] + "..."


# ---------- running a command ----------

class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"error: {message}", file=sys.stderr)
        raise SystemExit(3)


def parser(tool, about, epilog=""):
    p = Parser(prog=tool, description=about, epilog=(epilog + "\n\n" + CODE_HELP).strip(), formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--replay", metavar="EVIDENCE", help="run the work behind an evidence file again and say whether the verdict is the same")
    return p


def common(p):
    p.add_argument("--json", action="store_true", help="the answer as JSON")
    p.add_argument("--evidence", metavar="PROJECT", help="also put the evidence in <project>/mnm-evidence/math-lab/")
    p.add_argument("--by", default="", help="your name, for the record")
    p.add_argument("--no-record", action="store_true", help="leave nothing on the dashboard")
    return p


def read_input(path):
    f = Path(path)
    try:
        text = f.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise Problem(f"can't read {path}: {e.__class__.__name__}")
    if len(text) > 200_000:
        raise Problem(f"{path} is over 200 KB")
    f = f.resolve()
    top = next((d for d in f.parents if (d / ".git").exists()), None)
    # Never a whole path: evidence is committed and shared.
    return {"name": f.name, "path": f.relative_to(top).as_posix() if top else "", "sha256": digest(text)}, text


def result(verdict, strength, headline, lines=(), next="", covers="", assumes=(), details=None, records=(), claim="", key=None):
    """strength: proof, argument, test, refutation or none. key: what has to be the same when it is run again."""
    return dict(verdict=verdict, strength=strength, headline=headline, lines=list(lines), next=next, covers=covers, assumes=list(assumes),
                details=details or {}, records=list(records), claim=claim, key=key if key is not None else [verdict, strength])


def make_evidence(tool, request, inputs, r, by):
    body = plain(dict(format=1, mod="math-lab", tool=tool, version=VERSION, request=request, inputs=inputs, claim=r["claim"], verdict=r["verdict"], strength=r["strength"],
                      headline=r["headline"], covers=r["covers"], assumes=r["assumes"], details=r["details"], key=r["key"], by=by, at=now()))
    body["id"] = f"{tool.split('.')[0]}-{uuid.uuid4().hex[:10]}"
    body["seal"] = seal(body)
    return body


def main(tool, p, handlers, files=()):
    """files: names of arguments that are files. Their text goes into the request, so that it can be run again anywhere."""
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    try:
        if "--replay" in sys.argv:
            return replay(tool, handlers, sys.argv[sys.argv.index("--replay") + 1:])
        a = vars(p.parse_args())
        if not a.get("cmd"):
            p.print_help()
            return 3
        own = {k: a.pop(k, None) for k in ("json", "evidence", "by", "no_record", "replay")}
        inputs, request = [], dict(a)
        for name in files:
            if request.get(name):
                told, text = read_input(request[name])
                inputs.append(told)
                request[name] = {"file": told["name"], "text": text}
        r = handlers[a["cmd"]](request)
        if a["cmd"] == "selftest":
            print("\n".join([r["headline"], *r["lines"]]))
            return CODES[r["verdict"]]
        ev = make_evidence(tool, request, inputs, r, own["by"] or "")
        root = data_root()
        if own["evidence"]:
            home = Path(own["evidence"])
            if not home.is_dir():
                raise Problem(f"--evidence: there is no folder {own['evidence']}")
            write(home / "mnm-evidence" / "math-lab" / f"{ev['id']}.json", json.dumps(ev, ensure_ascii=False, indent=1))
        if not own["no_record"]:
            write(root / "evidence" / f"{ev['id']}.json", json.dumps(ev, ensure_ascii=False, indent=1))
            for kind, record in r["records"]:
                if kind == "found":
                    record["case"] = record.pop("at")  # "at" is the time in every record
                write(root / kind / f"{ev['id']}.json", json.dumps(plain({**record, "evidence": ev["id"], "by": own["by"] or "", "at": ev["at"]}), ensure_ascii=False))
            log(root, dict(at=ev["at"], tool=tool.split(".")[0], verdict=r["verdict"], text=cut(r["headline"], 200), by=own["by"] or ""))
        if own["json"]:
            print(json.dumps(plain({**{k: r[k] for k in ("verdict", "strength", "headline", "claim", "covers", "assumes", "lines", "details", "next")}, "evidence": None if own["no_record"] and not own["evidence"] else ev["id"]}), ensure_ascii=False))
        else:
            show(r, None if own["no_record"] and not own["evidence"] else ev["id"])
        return CODES[r["verdict"]]
    except Problem as e:
        print(f"error: {e}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        return 3


def show(r, ev=None):
    print(r["headline"])
    for line in r["lines"]:
        print(f"  {line}")
    if r["covers"]:
        print(f"Covered: {r['covers']}")
    for a in r["assumes"]:
        print(f"Rests on: {a}")
    print(f"Verdict: {r['verdict']}, strength: {r['strength']}" + (f", evidence: {ev}" if ev else ""))
    if r["next"]:
        print(f"Next: {r['next']}")


def log(root, line):
    root.mkdir(parents=True, exist_ok=True)
    with open(root / "activity.jsonl", "ab", buffering=0) as f:  # one write, so lines of two agents don't mix
        f.write((json.dumps(plain(line), ensure_ascii=False) + "\n").encode("utf-8"))


def replay(tool, handlers, rest):
    if not rest:
        raise Problem("--replay needs an evidence file")
    try:
        ev = json.loads(Path(rest[0]).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise Problem(f"can't read the evidence: {e.__class__.__name__}")
    if ev.get("tool") != tool or ev.get("mod") != "math-lab":
        raise Problem(f"this evidence is not from {tool}")
    request = {k: float(v) if k in ("seconds", "think") and v is not None else v for k, v in ev["request"].items()}  # fractions are kept as text
    r = handlers[request["cmd"]](request)
    same = plain(r["key"]) == ev["key"]
    print(json.dumps(plain(dict(same=same, was=ev["key"], now=r["key"], headline=r["headline"])), ensure_ascii=False))
    return 0 if same else 1


# ---------- formulas ----------

NAMES = {"×": "*", "·": "*", "÷": "/", "−": "-", "π": "pi", "∞": "oo", "≤": "<=", "≥": ">=", "≠": "!=", "∧": " and ", "∨": " or ", "¬": " not "}


def tree(text, most=4000):
    """A formula as Python's own syntax tree, with nothing in it but numbers, names, operators and calls."""
    if len(text) > most:
        raise Problem("the formula is too long")
    for k, v in NAMES.items():
        text = text.replace(k, v)
    text = text.replace("^", "**").strip()
    try:
        t = ast.parse(text, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise Problem(f"can't read the formula: {cut(text, 120)}. Write products with *, powers with ^ or **, functions with brackets.")
    fine = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Constant, ast.Tuple, ast.Load, ast.operator, ast.unaryop, ast.Compare, ast.cmpop)
    for n in ast.walk(t):
        if not isinstance(n, fine):
            raise Problem(f"{n.__class__.__name__} can't be in a formula: {cut(text, 120)}")
        if isinstance(n, ast.Constant):
            if isinstance(n.value, bool) or not isinstance(n.value, (int, float)):
                raise Problem(f"only plain numbers can be in a formula: {cut(text, 120)}")
            n.exact = Fraction(ast.get_source_segment(text, n).replace("_", ""))  # 0.1 is one tenth, not the nearest binary number
        if isinstance(n, ast.Call) and (n.keywords or not isinstance(n.func, ast.Name)):
            raise Problem("call functions as f(x)")
    return t.body


def names(node):
    calls = {id(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)}
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and id(n) not in calls}


def fold(node, on):
    """Walks a formula. `on` has num, name, call, bin and neg, for one kind of number."""
    if isinstance(node, ast.Constant):
        return on.num(node.exact)
    if isinstance(node, ast.Name):
        return on.name(node.id)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        x = fold(node.operand, on)
        return on.neg(x) if isinstance(node.op, ast.USub) else x
    if isinstance(node, ast.BinOp):
        op = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "**", ast.Mod: "%"}.get(type(node.op))
        if op:
            return on.bin(op, node.left, node.right)
    if isinstance(node, ast.Call):
        return on.call(node.func.id, node.args)
    raise Problem(f"{node.__class__.__name__} can't be used here")
