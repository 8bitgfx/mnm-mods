# /// script
# requires-python = ">=3.12,<3.15"
# dependencies = [
#   "ortools==9.15.6755",
#   "highspy==1.16.1",
#   "cvxpy==1.10.0",
#   "clarabel==0.11.1",
#   "scipy==1.18.1",
#   "numpy==2.5.5",
# ]
# ///
"""Turns a plan somebody has to make into an answer that is proven best, or says how much better it could be.

Start:   optimizer.py kinds · example routes · solve input.json · why <name> · improve <name> --plan old.json
Exit codes: 0 an answer that passed its check. 1 the check failed. 2 the input or command is wrong. 3 no plan is possible. 4 no answer in time.
"""
import argparse
import ast
import copy
import hashlib
import importlib.util
import itertools
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from fractions import Fraction
from pathlib import Path

sys.dont_write_bytecode = True # no caches in the skill or in projects, and a file changed twice in a second is read again

import check
import core
import study
from core import ModelError, num
from templates import KINDS, load, put, read_csv

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("MNM_MOD_DATA") or Path(os.environ.get("MNM_HOME") or Path.home() / ".mnm") / "mods-data" / "optimizer") / "problems"
RUN = f'uv run --locked --script "{HERE.as_posix()}/optimizer.py"'


def show(v): return "none" if v is None else f"{float(v):,.10g}"
def pct(v): return "0%" if not v else f"{100 * v:.2g}%" if v < 0.1 else f"{100 * v:.0f}%"
def plain(t, most=160): return re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u2028-\u202e\ufeff]+", " ", str(t)).strip()[:most]
def slug(t): return re.sub(r"[^a-z0-9]+", "-", str(t).lower()).strip("-")[:50] or "problem"
def sha(b): return hashlib.sha256(b.replace(b"\r\n", b"\n")).hexdigest()


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=plain_number), "utf-8", newline="\n")
    for n in range(40):
        try: os.replace(tmp, path); return
        except PermissionError: time.sleep(0.05) # Windows, while somebody reads it
    tmp.unlink(missing_ok=True)


def plain_number(v):
    if isinstance(v, Fraction): return int(v) if v.denominator == 1 else float(v)
    if hasattr(v, "item"): return v.item()
    return str(v)


def read(path):
    try: return json.loads(path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError): return None


# ---------- a model written by hand ----------
def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(Path(path).resolve().parent))
    try: spec.loader.exec_module(m)
    finally: sys.path.pop(0)
    return m


OPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b, ast.Pow: lambda a, b: a**b}


def written(data, m):
    """{"vars": {"x": "int 0 10"}, "rules": {"in plain words": "3*x + 2*y <= 10"}, "maximize": "5*x + y"}. Read, never run."""
    V = {}
    for name, text in data["vars"].items():
        parts = str(text).split(); make = {"int": m.int, "num": m.num, "bool": m.bool}.get(parts[0] if parts else "")
        if not make: raise ModelError(f"{name}: write int, num or bool, then the smallest and largest value, such as \"int 0 10\"")
        try: ends = [None if p in ("-inf", "inf", "+inf") else float(p) for p in parts[1:]]
        except ValueError: raise ModelError(f"{name}: can't read {text!r}")
        V[name] = make(name) if make == m.bool else make(name, *(ends or [0]))
    def go(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return num(n.value)
        if isinstance(n, ast.Name):
            if n.id not in V: raise ModelError(f"there is no variable {n.id}")
            return V[n.id]
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            a, b = go(n.left), go(n.right)
            return core.div(a, b) if isinstance(n.op, ast.Div) else core.power(a, b) if isinstance(n.op, ast.Pow) else OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)): return -1 * go(n.operand) if isinstance(n.op, ast.USub) else go(n.operand)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and len(n.args) == 1 and n.func.id in ("exp", "log", "sqrt", "sin", "cos", "abs"): return getattr(m, n.func.id)(go(n.args[0]))
        raise ModelError("only numbers, variables, + - * / **, exp, log, sqrt, sin, cos and abs are read")
    def parse(t):
        try: return ast.parse(str(t), mode="eval").body
        except SyntaxError: raise ModelError(f"can't read {plain(t, 80)!r}")
    for name, text in (data.get("rules") or {}).items():
        n = parse(text)
        if not isinstance(n, ast.Compare): raise ModelError(f"the rule {name!r} needs <=, >= or ==")
        parts = [n.left, *n.comparators]
        for a, op, b in zip(parts, n.ops, parts[1:]):
            if not isinstance(op, (ast.LtE, ast.GtE, ast.Eq)): raise ModelError(f"the rule {name!r} needs <=, >= or ==")
            a, b = core.expr(go(a)), core.expr(go(b))
            m.add(a <= b if isinstance(op, ast.LtE) else a >= b if isinstance(op, ast.GtE) else a == b, name)
    goal = [k for k in ("minimize", "maximize") if data.get(k)]
    if len(goal) != 1: raise ModelError("write one goal: minimize or maximize")
    getattr(m, goal[0])(go(parse(data[goal[0]])))
    for v in V.values():
        if v.whole: m.key(v)


class Problem:
    """An input together with how it becomes a model, and a plan again."""
    def __init__(s, what=None, kind=None, tables=(), settings=(), data=None, checker=None):
        s.model_file = s.source = s.mod = s.saved = None; s.files, s.checker = [], checker
        old = None
        if what and not Path(what).exists():
            old = read(DATA / slug(what) / "record.json")
            if old is None or old.get("source") is None: raise ModelError(f"{what} is no file, folder or saved problem. `list` shows the saved ones, `example routes` an input")
            s.saved, src = slug(what), old["source"]
            s.model_file, s.checker, kind = src.get("model"), checker or src.get("checker"), kind or src.get("kind")
            s.data = read(DATA / s.saved / "input.json"); s.source, s.files = src.get("input"), src.get("files") or []
        elif what and str(what).endswith(".py"):
            s.model_file = str(Path(what).resolve()); s.source = data
            s.data = load(data) if data else {}
            s.files = [s.model_file] + ([str(Path(data).resolve())] if data else [])
        else:
            s.data = load(what, tables); s.source = what
            s.files = ([str(Path(what).resolve())] if what else []) + [str(Path(t.partition("=")[2]).resolve()) for t in tables]
        for t in settings: put(s.data, t)
        s.changed = bool(settings or tables)
        s.kind = kind or s.data.get("kind")
        if s.model_file:
            if not Path(s.model_file).exists(): raise ModelError(f"the model file {s.model_file} is gone")
            s.mod, s.kind = module(s.model_file, "the_model"), "model"
            if not hasattr(s.mod, "build"): raise ModelError("the model file needs: def build(m, data)")
        elif s.kind not in KINDS:
            if "vars" in s.data: s.kind = "written"
            else: raise ModelError(f"say which kind it is with \"kind\" in the input or --kind: {', '.join(KINDS)}")
        if s.kind in KINDS: s.data["kind"] = s.kind

    def build(s, data=None, model=None, **opt):
        m, d = model or core.Model(), s.data if data is None else data
        try:
            if s.kind in KINDS: h = KINDS[s.kind].build(d, m, **opt)
            elif s.kind == "written": h = written(d, m)
            else: h = s.mod.build(m, d)
        except (KeyError, TypeError, AttributeError, ValueError) as e:
            if s.kind == "model": raise
            raise ModelError(f"the input can't be read: {type(e).__name__} {e}")
        s.last = m
        return m, h

    def plan(s, h, x, data=None):
        d, v = s.data if data is None else data, lambda k: x[k.i]
        if s.kind in KINDS: return KINDS[s.kind].plan(h, v, d)
        if s.kind == "model" and hasattr(s.mod, "plan"): return s.mod.plan(h, v, d)
        return {"values": {k.name: x[k.i] for k in s.last.vars if not k.name.startswith("broken: ")}}

    def hints(s, h, plan, data=None):
        plan = plan.get("plan", plan)
        if s.kind in KINDS:
            try: return {i: v for i, v in KINDS[s.kind].hints(h, plan, s.data if data is None else data).items()}
            except (KeyError, TypeError, AttributeError) as e: raise ModelError(f"the old plan can't be read for {s.kind}: {type(e).__name__} {e}")
        if s.kind == "model" and hasattr(s.mod, "hints"): return {v.i: x for v, x in s.mod.hints(h, plan, s.data)}
        got = plan.get("values", {})
        return {v.i: got[v.name] for v in s.last.vars if v.name in got}

    def answer(s, seconds, data=None, want="auto", hint_plan=None, workers=8, **opt):
        d = s.data if data is None else data
        m, h = s.build(d)
        r = core.solve(m, seconds, want, hint=s.hints(h, hint_plan, d) if hint_plan else None, workers=workers, **opt)
        return r, None if r.x is None else s.plan(h, r.x, d)

    def picture(s, plan):
        try: return KINDS[s.kind].picture(s.data, plan) if s.kind in KINDS else s.mod.picture(s.data, plan) if s.mod and hasattr(s.mod, "picture") else {"type": "list", "rows": [[k, v] for k, v in list(plan.get("values", {}).items()) if v][:40]} if "values" in plan else None
        except Exception: return None # a drawing is never a reason to lose an answer


# ---------- the independent check ----------
SELF = {"core", "templates", "study", "optimizer", "ortools", "highspy", "cvxpy"}


def audit(problem, plan, value, cases=20, seconds=12, workers=8):
    """The plan against the raw input, and the model against trying everything on tiny cases."""
    out = {"verdict": "pass", "problems": [], "independent": True}
    if problem.kind in KINDS:
        raw, fresh = problem.data, None
        if problem.source and not problem.changed and not problem.saved: # the checker reads the file itself, too
            fresh = check.read(problem.source); fresh.setdefault("kind", problem.kind)
            if check.canonical(fresh) != check.canonical(problem.data): out["problems"].append("two readers of the input file disagree about what is in it")
        if plan is not None:
            r = check.verify(fresh or raw, plan, value, problem.kind)
            out.update(value=r["value"], goals=r["goals"]); out["problems"] += r["problems"]
        if cases: out["tiny"] = tiny(problem, cases, seconds, workers)
    elif problem.checker: _own(problem, plan, value, out, seconds, workers)
    else:
        out["independent"] = False
        out["note"] = "Only the arithmetic was checked. Nobody checked that the model says what you mean: write a checker (def check(data, plan) -> list of problems, value) and give it with --checker."
    if out.get("tiny", {}).get("wrong"): out["problems"].append(out["tiny"]["wrong"])
    out["verdict"] = "fail" if out["problems"] else "pass" if out["independent"] else "arithmetic"
    return out


def tiny(problem, cases, seconds, workers=8, model=None):
    """Small cases cut out of the input: the model must find the same best value as trying everything."""
    end, out = time.monotonic() + seconds, {"cases": 0, "agreed": 0, "none": 0}
    for seed in range(cases * 5):
        if out["cases"] >= cases or time.monotonic() > end: break
        d = check.shrink(problem.data, seed, problem.kind)
        if d is None: continue
        truth, best = check.brute(d, problem.kind)
        if truth is None and out["none"] >= max(1, cases // 3): continue # cases with a plan say more
        try:
            m, h = problem.build(d, model=model() if model else None); r = core.solve(m, 5, workers=1)
        except ModelError as e:
            if truth is None: continue
            out["cases"] += 1; out["wrong"] = f"the model refuses a tiny case that has a plan: {e}"; out["case"] = d; break
        if r.status in ("unknown", "feasible"): continue # too slow to tell
        out["cases"] += 1
        if truth is None and r.status == "infeasible": out["none"] += 1; out["agreed"] += 1; continue
        if truth is None or r.x is None: said, true = "no plan is possible" if r.x is None else show(r.value), "no plan is possible" if truth is None else show(truth)
        else:
            v = check.verify(d, problem.plan(h, r.x, d), r.value, problem.kind)
            if v["problems"]: said, true = show(r.value), f"that plan is wrong ({v['problems'][0]})"
            elif abs(float(r.value) - float(truth)) <= 1e-6 * max(1, abs(float(truth))): out["agreed"] += 1; continue
            else: said, true = show(r.value), show(truth)
        out["wrong"] = f"on a tiny case cut from the input the model says {said}, and trying everything says {true}"; out["case"] = d; out["best"] = best
        break
    return out


def _own(problem, plan, value, out, seconds, workers):
    """A checker the author wrote next to the model. It must not lean on the model."""
    text = Path(problem.checker).read_text("utf-8")
    names = {a.name.split(".")[0] for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Import) for a in n.names} | {(n.module or "").split(".")[0] for n in ast.walk(ast.parse(text)) if isinstance(n, ast.ImportFrom)}
    shared = names & (SELF | ({Path(problem.model_file).stem} if problem.model_file else set()))
    if shared: out["independent"] = False; out["note"] = f"The checker uses {', '.join(sorted(shared))}, so it can repeat the model's mistake."
    c = module(problem.checker, "the_checker")
    if not hasattr(c, "check"): raise ModelError("the checker needs: def check(data, plan) -> (list of problems, value)")
    def ask(d, p):
        r = c.check(copy.deepcopy(d), copy.deepcopy(p)); bad, v = r if isinstance(r, tuple) else (r, None)
        return [plain(b) for b in bad], v
    if plan is not None:
        bad, v = ask(problem.data, plan); out["problems"] += bad; out["value"] = None if v is None else float(v)
        if v is None: out["note"] = "The checker gives no value, so the goal itself wasn't checked."
        elif not bad and abs(float(v) - float(value)) > 1e-6 * max(1, abs(float(v))): out["problems"].append(f"the model says {show(value)}, and the checker says {show(v)}")
    end, t = time.monotonic() + seconds, {"cases": 0, "agreed": 0, "none": 0}
    for d in list(c.small(copy.deepcopy(problem.data)))[:20] if hasattr(c, "small") else [problem.data]:
        if time.monotonic() > end: break
        m, h = problem.build(d)
        if m.black: break
        if hasattr(c, "every"): plans = c.every(copy.deepcopy(d))
        else:
            size = math.prod(v.hi - v.lo + 1 if v.whole and v.lo is not None and v.hi is not None else math.inf for v in m.vars)
            if size > 200000: continue
            plans = (problem.plan(h, x, d) for x in itertools.product(*(range(v.lo, v.hi + 1) for v in m.vars)))
        best = None
        for p in plans:
            bad, v = ask(d, p)
            if not bad and v is not None and (best is None or m.sign * v < m.sign * best): best = v
            if time.monotonic() > end: break
        else:
            r = core.solve(m, 5, workers=workers); t["cases"] += 1
            if r.x is None and best is None: t["agreed"] += 1; t["none"] += 1
            elif r.x is None or best is None or abs(float(r.value) - float(best)) > 1e-6 * max(1, abs(float(best))):
                t["wrong"] = f"on a small case the model says {show(r.value) if r.x is not None else 'no plan is possible'}, and trying everything says {show(best) if best is not None else 'no plan is possible'}"; t["case"] = d; break
            else: t["agreed"] += 1
    problem.build() # the names of the real one again
    if t["cases"]: out["tiny"] = t


# ---------- records: what the panel shows, and what survives a crash ----------
class Record:
    def __init__(s, name, problem=None, limit=None, demo=False):
        s.id, s.dir = slug(name), DATA / slug(name)
        s.dir.mkdir(parents=True, exist_ok=True); (s.dir / "stop").unlink(missing_ok=True)
        s.lock, s.last, s.ended = threading.RLock(), 0, threading.Event()
        s.d = {"id": s.id, "name": plain(name, 60), "kind": problem.kind if problem else "", "state": "running", "started": time.time(), "beat": time.time(), "limit": limit, "pid": os.getpid(), "history": [], **({"demo": True} if demo else {})}
        if problem:
            s.d["source"] = {"input": problem.source and str(Path(problem.source).resolve()) if not problem.saved else problem.source, "model": problem.model_file, "checker": problem.checker and str(Path(problem.checker).resolve()), "kind": problem.kind, "files": problem.files}
            write(s.dir / "input.json", problem.data); s.d["size"] = size_of(problem)
        s.save()
        threading.Thread(target=s._beat, daemon=True).start()

    def _beat(s):
        while not s.ended.wait(5): s.save()
    def save(s):
        with s.lock: s.d["beat"] = s.last = time.time(); write(s.dir / "record.json", s.d)
    def set(s, **kv):
        with s.lock: s.d.update(kv); s.save()
    def stop_asked(s): return (s.dir / "stop").exists()
    def seen(s, run, better, problem, h):
        """Called by the solver at each better answer or limit; keeps the best plan on disk."""
        now, g = time.time(), run.gap()
        with s.lock:
            if better and run.x is not None and (now - s.last > 1 or len(run.history) < 2):
                plan = problem.plan(h, run.x); write(s.dir / "plan.json", plan); s.d["picture"] = problem.picture(plan)
            sign = run.model.sign
            s.d.update(value=None if run.best is None else float(sign * run.best), bound=None if math.isinf(run.bound) else float(sign * run.bound), gap=None if g is None else g / max(abs(float(run.best)), 1e-9), up=sign < 0)
            s.d["history"] = [[t, None if v is None else sign * v, None if b is None else sign * b] for t, v, b in thin(run.history)]
            if now - s.last > 1: s.save()
    def end(s, state="done", **kv): s.ended.set(); s.set(state=state, ended=time.time(), **kv)


def thin(h, most=80): return h if len(h) <= most else [h[round(i * (len(h) - 1) / (most - 1))] for i in range(most)]
def size_of(p):
    tables = [f"{len(v)} {k[:-1] if len(v) == 1 and k.endswith('s') else k}" for k, v in p.data.items() if isinstance(v, list) and v and isinstance(v[0], dict)]
    return ", ".join(tables[:3])


def rows_of(p): return len(p.data.get("stops") or [])


# ---------- evidence for a team ----------
def evidence(project, rec, problem, plan, command):
    root = Path(project).resolve()
    if not root.is_dir(): raise ModelError(f"--evidence wants the project's folder; {project} isn't there")
    folder = root / "mnm-evidence" / "optimizer"
    keep = lambda name, obj: (write(folder / "plans" / name, json.dumps(obj, ensure_ascii=False, indent=1, default=plain_number) + "\n"), {"path": f"mnm-evidence/optimizer/plans/{name}", "sha256": sha((folder / "plans" / name).read_bytes())})[1]
    inputs = []
    for f in problem.files + ([str(Path(problem.checker).resolve())] if problem.checker else []):
        for p in sorted(Path(f).glob("*.*")) if Path(f).is_dir() else [Path(f)]:
            if not p.is_file(): continue
            inside = p.resolve().is_relative_to(root)
            inputs.append({"path": p.resolve().relative_to(root).as_posix() if inside else p.name, "sha256": sha(p.read_bytes()), **({} if inside else {"outside": True})})
    d, c = rec.d, rec.d.get("check") or {}
    e = {"tool": "optimizer", "version": 1, "name": d["name"], "kind": problem.kind, "claim": {"optimal": "optimal", "infeasible": "infeasible"}.get(d["status"], "feasible" if d.get("value") is not None else d["status"]),
         "verdict": "fail" if c.get("verdict") == "fail" or d.get("value") is None and d["status"] != "infeasible" else "pass", "value": d.get("value"), "bound": d.get("bound"), "gap": d.get("gap"), "up": bool(d.get("up")), "solver": d.get("solver"),
         "inputs": inputs, "input": keep(f"{rec.id}.input.json", problem.data), "plan": None if plan is None else keep(f"{rec.id}.plan.json", plan),
         "check": {"verdict": c.get("verdict"), "independent": c.get("independent", False), "problems": c.get("problems", [])[:10], "tiny": {k: (c.get("tiny") or {}).get(k, 0) for k in ("cases", "agreed")}},
         "conflict": (d.get("conflict") or {}).get("rules"), "command": command, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "seal": ""}
    return seal(folder / f"{rec.id}.json", e)


def seal(path, e):
    """The last line is the hash of the rest. It shows a slip of the hand, not a determined cheat."""
    text = json.dumps({**e, "seal": ""}, ensure_ascii=False, indent=1, default=plain_number)
    write(path, text.replace('"seal": ""', f'"seal": "{hashlib.sha256(text.encode()).hexdigest()}"') + "\n")
    return path


def cmd_reject(o):
    f = Path(o.evidence) / "mnm-evidence" / "optimizer" / f"{slug(o.what)}.json"; e = read(f)
    if not e: raise ModelError(f"there is no evidence at {f}")
    e.pop("seal", None); e["rejected"] = plain(o.reason, 300); seal(f, e)
    say(o, {"rejected": slug(o.what)}, [f"Marked as rejected: {e['rejected']}. The team's check leaves it alone now; don't use its plan."]); return 0


# ---------- commands ----------
def verdict(d):
    v, s = d.get("value"), d.get("status")
    if (d.get("check") or {}).get("verdict") == "fail": return f"DON'T USE THIS ANSWER. The model says {show(v)}, and the independent check failed." if v is not None else "DON'T TRUST THIS. The model failed its independent check."
    if d.get("no_goal") and v is not None: return "A PLAN THAT KEEPS EVERY RULE. There was no goal in the input, so no plan is better than another."
    if s == "optimal": return f"PROVEN BEST: {show(v)}. Nothing better exists for this model."
    if s == "infeasible": return "NO PLAN CAN KEEP EVERY RULE. That is proven."
    if s == "unbounded": return "THERE IS NO BEST: the goal can get better without end. A limit is missing in the input."
    if v is None: return "NO ANSWER IN TIME. Give it more --time, or a plan to start from with --start."
    if d.get("bound") is None: return f"BEST FOUND: {show(v)}. Not proven: nothing is known about how much better it could be."
    return f"BEST FOUND: {show(v)}. Not proven best, but at most {pct(d['gap'])} better is possible (the proven limit is {show(d['bound'])})."


def checked(c):
    if not c: return "Check: not done"
    t = c.get("tiny"); extra = f" On {t['agreed']} of {t['cases']} tiny cases the model found the same best as trying everything{', ' + str(t['none']) + ' of them without a plan' if t.get('none') else ''}." if t and t["cases"] else " No tiny case could be tried." if t else ""
    if c["verdict"] == "fail": return "CHECK FAILED, don't use this plan: " + "; ".join(c["problems"][:5])
    if c["verdict"] == "arithmetic": return "Check: " + c["note"] + (extra if t else "")
    if t and "value" not in c: return "There is no plan to check, so the model itself was tested." + extra
    return "Independent check passed: every rule and the value were worked out again from the input." + extra + (f" {c['note']}" if c.get("note") else "")


def next_step(d, name):
    c = d.get("check") or {}
    if c.get("verdict") == "fail": return "Fix the model first. A wrong model makes every answer wrong."
    if d["status"] == "infeasible" and (d.get("conflict") or {}).get("found"): return "ask the user which of these may give, then solve again with --set or a changed input"
    if d["status"] == "infeasible": return f"why {name}  (which rules clash, and the least that has to give)"
    if d["status"] == "unbounded": return "Add the limit that is missing"
    if d.get("value") is None: return f"solve {name} --time 600 --bg"
    if d["status"] != "optimal" and d.get("bound") is not None: return f"solve {name} --start {(DATA / d['id'] / 'plan.json').as_posix()} --time 600 --bg --solver race" if d["kind"] in KINDS else f"solve {name} --time 600 --bg"
    if c.get("verdict") == "arithmetic": return "Write a checker, see playbooks/prove.md"
    return f"why {name}  (what the rules cost and what would help)"


def free(name, chosen, p):
    """Another name when this one is being solved right now, or belongs to another input and nobody chose it."""
    mine = p.source and str(Path(p.source).resolve()) if not p.saved else p.source
    for n in range(1, 100):
        t = name if n == 1 else f"{name} {n}"; r = read(DATA / slug(t) / "record.json")
        if not r or not (alive(r) and r.get("pid") != os.getpid()) and (chosen or not r.get("source") or r["source"].get("input") == mine and r["source"].get("model") == p.model_file): return t
    return name


def cmd_solve(o):
    p = Problem(o.what, o.kind, o.table, o.set, o.data, o.checker)
    name = o.name or p.saved or (Path(o.what).resolve().stem if o.what else p.kind)
    name = free(name, bool(o.name), p)
    if o.bg: return background(o, name)
    rec = Record(name, p, o.time)
    try:
        m, h = p.build(); hint = None
        t0 = time.time(); rec.set(step="making a first plan to start from")
        start = json.loads(Path(o.start).read_text("utf-8-sig")) if o.start else None
        if start is None and p.kind in KINDS:
            try: start = KINDS[p.kind].warm(p.data, min(20, o.time * 0.25, 0.01 * rows_of(p) ** 2))
            except Exception: start = None # only a head start
        if start: hint = p.hints(h, start)
        before = time.time() - t0; rec.d.pop("step", None); rec.save()
        r = core.solve(m, max(1, o.time - before), o.solver, hint=hint, watch=lambda run, better: rec.seen(run, better, p, h), stop=rec.stop_asked, workers=o.workers, seed=o.seed, tries=o.tries)
        r.seconds = round(r.seconds + before, 2)
        plan = None if r.x is None else p.plan(h, r.x)
        if plan is not None: write(rec.dir / "plan.json", plan)
        else: (rec.dir / "plan.json").unlink(missing_ok=True)
        if r.x is not None: rec.seen(r.run, True, p, h)
        goals = {} if r.x is None or m.black else {n: float(core.value(e, r.x)) for n, e, _, w in m.goals}
        rec.d.update(status=r.status, value=None if r.value is None else float(r.value), bound=None if r.bound is None else float(r.bound), gap=r.gap_share, solver=r.solver, why=r.why, seconds=r.seconds, notes=[plain(n, 300) for n in r.notes], goals=goals, no_goal=not m.black and core.constant(m.objective()), up=m.sign < 0, stopped=r.stopped, picture=None if plan is None else p.picture(plan), shape=f"{len(m.vars)} variables, {len(m.rules)} constraints")
        if r.starts: rec.d["notes"].append(f"{r.starts[0]} of {r.starts[1]} starts from other places came to this same best")
        rec.set(step="checking")
        c = audit(p, plan, r.value, 0 if o.no_tiny else o.cases, workers=o.workers)
        if (c.get("tiny") or {}).get("case"): write(rec.dir / "wrong-case.json", c["tiny"].pop("case")); c["tiny"].pop("best", None); c["case"] = (rec.dir / "wrong-case.json").as_posix()
        if r.status == "infeasible" and p.kind in KINDS and not o.no_why:
            rec.set(step="looking for the rules that clash"); rec.d["conflict"] = explain(m, min(30, o.time))
        rec.d.pop("step", None)
        rec.end("done", check=c)
    except BaseException as e:
        rec.end("failed", error=plain(e, 300) or type(e).__name__); raise
    proof = evidence(o.evidence, rec, p, plan, plain("optimizer.py " + " ".join(a if " " not in a else f'"{a}"' for a in short(sys.argv[1:], o.evidence)), 400)) if o.evidence else None
    if o.out and plan is not None: write(Path(o.out), json.dumps(plan, ensure_ascii=False, indent=1, default=plain_number))
    d = rec.d
    out = {"verdict": verdict(d), **{k: d.get(k) for k in ("id", "status", "value", "bound", "gap", "goals", "solver", "why", "seconds", "notes", "conflict")}, "check": c, "plan": plan, "plan_file": (rec.dir / "plan.json").as_posix() if plan else None, "evidence": proof and proof.as_posix(), "next": next_step(d, rec.id)}
    lines = [verdict(d), f"  {d['solver']}, {d['seconds']} s, {d['shape']}. {d['why']}"]
    if len(goals) > 1: lines.append("  " + ", ".join(f"{k} {show(v)}" for k, v in goals.items()))
    lines += [f"  Note: {n}" for n in d["notes"]] + [checked(c)]
    if d.get("conflict"): lines += clash(d["conflict"])
    if plan is not None: lines += ["Plan:", *("  " + t for t in told(p, plan))]
    if proof: lines.append(f"Evidence: {proof.as_posix()}")
    lines.append(f"Next: {next_step(d, rec.id)}")
    say(o, out, lines)
    return 1 if c["verdict"] == "fail" else 0 if d["value"] is not None else 3 if d["status"] in ("infeasible", "unbounded") else 4


def short(args, project):
    """Paths in the evidence without the folders above the project: they say where somebody keeps things."""
    root = Path(project).resolve()
    out = []
    for a in args:
        p = Path(a)
        try: out.append((p.resolve().relative_to(root).as_posix() or ".") if p.exists() else a)
        except (ValueError, OSError): out.append(p.name)
    return out


def told(p, plan):
    """The plan in a few lines."""
    k = p.kind
    if k == "routes": out = [f"{v}: {' > '.join(s) or 'stays home'}" for v, s in plan["routes"].items()] + ([f"Skipped: {', '.join(plan['skipped'])}"] if plan["skipped"] else [])
    elif k == "roster": out = [f"{n}: {', '.join(f'{d} {s}' for d, s in w.items()) or 'free'}" for n, w in plan["roster"].items()]
    elif k == "jobshop":
        on = {}
        for r in sorted(plan["starts"], key=lambda r: r["start"]): on.setdefault(r["machine"], []).append(f"{r['job']} {r['start']}-{r['end']}")
        out = [f"{m}: {', '.join(v)}" for m, v in on.items()]
    elif k == "project": out = [f"{r['task']}: {r['start']} to {r['end']}" for r in sorted(plan["starts"], key=lambda r: r["start"])]
    elif k == "bins":
        same = {}
        for b in plan["bins"]: t = f"{b['bin']}: " + ", ".join(f"{n} {i}" for i, n in b["items"].items()); same[t] = same.get(t, 0) + 1
        out = [f"{n} x {t}" for t, n in same.items()]
    elif k in ("assign", "match"): out = [" - ".join(x) for x in plan["pairs"]]
    elif k == "facility": out = [f"Open: {', '.join(plan['open'])}"] + [f"{c} from {', '.join(f'{s}' + (f' ({pct(f)})' if f < 1 else '') for s, f in w.items())}" for c, w in plan["serve"].items()]
    elif k == "flow": out = [f"{r['from']} to {r['to']}: {r['amount']}" for r in plan["flow"] if r["amount"]]
    elif k == "pack2d": out = [f"{r['id']} at {r['x']}, {r['y']} ({r['w']} x {r['h']})" for r in plan["places"]]
    else: out = [f"{a}: {json.dumps(b, default=plain_number) if isinstance(b, (dict, list)) else show(b) if isinstance(b, (int, float)) else b}" for a, b in (next(iter(plan.values())) if len(plan) == 1 and isinstance(next(iter(plan.values())), dict) else plan).items()]
    return out[:30] + ([f"and {len(out) - 30} more lines, in plan.json"] if len(out) > 30 else [])


def explain(m, seconds, workers=8):
    c = study.conflict(m, seconds, workers); g = study.relax(m, max(5, seconds / 2), workers); g.pop("x", None)
    return {**c, "short": grouped(c.get("rules") or []), "relax": g}


VERBS = re.compile(r" (?=(?:needs|works|is off|is due|serves|takes|holds|carries|sends|waits|goes|can't|not before|no later|starts|gets|must|is in|does) ?)")


def grouped(rules, few=4):
    """Rules that say the same of many things, said once."""
    same = {}
    for r in rules: a, *b = VERBS.split(r, 1); same.setdefault(b[0] if b else r, []).append((a, r))
    return [t for k, v in same.items() for t in ([r for _, r in v] if len(v) < few else [f"{k}: {', '.join(a for a, _ in v[:few])}{f' and {len(v) - few} more' if len(v) > few else ''}"])]


def clash(c):
    if not c["found"]: return [f"Why: {c['why']}"]
    out = [("These rules can't hold together" + (", and without any one of them there is a plan:" if c["minimal"] else " (there may be a smaller set):")) if c["rules"] else c["why"]] + [f"  - {r}" for r in grouped(c["rules"])]
    g = c.get("relax") or {}
    if g.get("found"): out += ["The least that has to give" + (" (proven):" if g["proven"] else " (best found):")] + [f"  - {r['rule']}: by {show(r['by'])}" + (f", so to {show(r['to'])}" if r["to"] is not None else "") for r in g["give"]]
    elif g: out.append(g["why"])
    return out


def cmd_why(o):
    p = Problem(o.what, o.kind, o.table, o.set, o.data, o.checker); m, h = p.build()
    if m.black: raise ModelError("the score is a program, so there are no rules to look into")
    old = read(DATA / p.saved / "plan.json") if p.saved else None
    r = core.solve(m, o.time / 3, hint=p.hints(h, old) if old else None, workers=o.workers)
    rec = p.saved and not o.set and DATA / p.saved / "record.json"
    def keep(**kv):
        if rec and (d := read(rec)): d.update(kv); write(rec, d)
    if r.status == "infeasible":
        c = explain(m, o.time * 0.6, o.workers); keep(conflict=c)
        say(o, {"status": "infeasible", **c}, ["NO PLAN CAN KEEP EVERY RULE. That is proven.", *clash(c), "Next: ask the user which of these rules may give; then solve again with --set"]); return 3
    if r.x is None: say(o, {"status": r.status}, [f"Can't tell why: {r.status}. Give it more --time."]); return 4
    c = study.costs(m, r, o.time * 0.5, o.top, o.workers)
    sure = "" if r.status == "optimal" else " The answer isn't proven best, so take these as estimates."
    levers, end = [], time.monotonic() + o.time * 0.4
    if p.kind in KINDS:
        todo = KINDS[p.kind].levers(p.data)
        for n, (text, d) in enumerate(todo):
            left = (end - time.monotonic()) / (len(todo) - n)
            if left < 0.2: break
            try: q, _ = p.answer(left, data=d, workers=o.workers)
            except ModelError: continue
            levers.append({"what": text, "value": None if q.value is None else float(q.value), "better": None if q.value is None else float(m.sign * (r.value - q.value)), "sure": q.status == "optimal" and r.status == "optimal", "status": q.status})
    costly = [x for x in c["rules"]]
    keep(costly=costly, levers=levers)
    def row(x):
        t = f"  - {x['rule']}: " + ("without it there is no end to it" if x.get("endless") else f"without it {show(x['without'])} better" + ("" if x["sure"] else " (at least about)"))
        if x.get("looser") is not None and x["looser"] > 1e-9: t += f"; {show(x['by'])} looser gives {show(x['looser'])}"
        if x.get("price"): t += f"; the price of one unit is {show(x['price'])}"
        return t
    lines = [f"The answer is {show(r.value)}{' (proven best)' if r.status == 'optimal' else ''}.{sure}"]
    lines += ["What the rules cost:"] + [row(x) for x in costly] if costly else ["None of the rules looked at costs anything on its own."]
    if c["looked"] < c["of"]: lines.append(f"  (looked at the {c['looked']} of {c['of']} rules with the least room; --top looks at more)")
    if levers: lines += ["What would help:"] + [f"  - {x['what']}: " + ("no plan is possible" if x["status"] == "infeasible" else "not known in time" if x["value"] is None else f"{show(x['value'])}, " + (f"{show(x['better'])} better" if x["better"] > 1e-9 else f"{show(-x['better'])} worse" if x["better"] < -1e-9 else "no difference") + ("" if x["sure"] else ", not proven")) for x in levers]
    say(o, {"status": r.status, "value": float(r.value), "rules": costly, "levers": levers}, lines + ["Next: whatif <name> --set field=value for any other change; noise <name> for how sure the inputs have to be"])
    return 0


def cmd_whatif(o):
    base, p = Problem(o.what, o.kind, o.table, (), o.data), Problem(o.what, o.kind, o.table, o.set, o.data)
    if not o.set: raise ModelError("say what changes: --set vehicles.count=4, --set stops[Ann].load=7, --set budget+=10%")
    (a, pa), (b, pb) = base.answer(o.time / 2, workers=o.workers), p.answer(o.time / 2, workers=o.workers)
    c = audit(p, pb, b.value, 0) if pb is not None else None
    diff = None if a.value is None or b.value is None else float(b.value - a.value); better = diff is not None and diff * base.last_sign() < 0
    sure = a.status in ("optimal", "infeasible") and b.status in ("optimal", "infeasible")
    said = lambda r: show(r.value) if r.value is not None else {"infeasible": "no plan is possible"}.get(r.status, "not known in time")
    lines = [f"Now: {said(a)}. With {', '.join(o.set)}: {said(b)}." + ("" if diff is None else f" That is {show(abs(diff))} {'better' if better else 'worse'}." if abs(diff) > 1e-9 else " No difference.") + (" Both proven." if sure else " Not both proven, so the difference is an estimate.")]
    if pb is not None: lines += [checked(c), "Plan with the change:", *("  " + t for t in told(p, pb))]
    elif b.status == "infeasible": lines += clash(explain(p.build()[0], o.time / 3))
    say(o, {"now": a.value, "then": b.value, "change": diff, "sure": sure, "status": b.status, "plan": pb, "check": c}, lines)
    return 0 if pb is not None and c["verdict"] != "fail" else 1 if pb is not None else 3 if b.status == "infeasible" else 4


Problem.last_sign = lambda s: s.build()[0].sign


def cmd_noise(o):
    p = Problem(o.what, o.kind, o.table, o.set, o.data)
    if p.kind not in KINDS: raise ModelError("noise works for the ready kinds, whose plans can be checked against changed inputs")
    old = json.loads(Path(o.plan).read_text("utf-8-sig")) if o.plan else read(DATA / p.saved / "plan.json") if p.saved else None
    if old is None:
        r, old = p.answer(o.time / 3, workers=o.workers)
        if old is None: raise ModelError(f"there is no plan to test: {r.status}")
    n = study.noise(p, old.get("plan", old), o.by / 100, o.fields.split(",") if o.fields else (), o.target / 100, o.time, o.tries, not o.no_robust)
    now, base = n["now"], check.verify(p.data, old.get("plan", old), kind=p.kind)
    lines = [f"With up to {o.by:g}% noise in {', '.join(n['fields'])}, this plan keeps every rule in {pct(now['share'])} of {now['tries']} tries."]
    if now["middle"] is not None: lines.append(f"  When it holds it comes to {show(now['low'])} to {show(now['high'])} (90% of the tries), {show(now['middle'])} in the middle; {show(base['value'])} as planned.")
    lines += [f"  Breaks in {pct(s)}: {t}" for t, s in now["breaks"]]
    if n.get("margins"):
        lines.append("Plans with a margin, tested on other noise than they were made for:")
        lines += [f"  {pct(t['margin'])} margin: " + ("no plan" if t["share"] is None else f"holds in {pct(t['share'])} (at least {pct(t['least'])} with 95% confidence), comes to {show(t['value'])}") for t in n["margins"]]
    b = n.get("robust")
    if b: lines.append(f"The safe plan costs {show(abs(b['value'] - base['value']))} more than the best one on paper.")
    elif not o.no_robust and now["share"] < n["target"]: lines.append(f"No margin up to {o.by:g}% reaches {o.target:g}%.")
    if p.saved and b: write(DATA / p.saved / "robust.json", b["plan"]); lines.append(f"It is in {(DATA / p.saved / 'robust.json').as_posix()}")
    if p.saved and (d := read(DATA / p.saved / "record.json")): d["noise"] = {"by": o.by, "share": now["share"], "breaks": now["breaks"][:2], "safe": b and {"value": b["value"], "share": b["share"]}}; write(DATA / p.saved / "record.json", d)
    lines.append("Every number was shaken on its own, evenly within the limit. Noise that hits all of them at once is worse.")
    say(o, n, lines); return 0


def cmd_tradeoff(o):
    p = Problem(o.what, o.kind, o.table, o.set, o.data, o.checker); names = [g.strip() for g in o.goals.split(",") if g.strip()]
    if len(names) not in (2, 3): raise ModelError("name two or three goals: --goals distance,vans")
    t = study.tradeoff(p, names, o.points, o.time, o.workers)
    bad = 0
    if p.kind in KINDS:
        names = [n.split(":")[0] for n in names]
        for q in t["points"]:
            r = check.verify(p.data, q["plan"], kind=p.kind); miss = [n for n, v in zip(names, q["goals"]) if n in r["goals"] and abs(r["goals"][n] - v) > 1e-5 * max(1, abs(v))]
            q["ok"] = r["verdict"] == "pass" and not miss; bad += not q["ok"]
    if not t["points"]: say(o, t, [f"No trade-off: {t.get('why')}"]); return 3
    if p.saved and (d := read(DATA / p.saved / "record.json")): d["pareto"] = {k: t[k] for k in ("names", "senses", "proven", "complete", "knee")} | {"points": [q["goals"] for q in t["points"]]}; write(DATA / p.saved / "record.json", d)
    names = t["names"]
    lines = ["These goals don't pull against each other: one plan is the best for all of them" + (", proven." if t["proven"] else ", as far as found.")] if len(t["points"]) == 1 else [f"{len(t['points'])} plans of which no goal gets better without another getting worse" + (": all there are, proven." if t["complete"] else ", each proven. There are more in between." if t["proven"] else ". Not all solves ended in time, so some may be beaten.")]
    lines += ["  " + " | ".join(f"{n} {show(v)}" for n, v in zip(names, q["goals"])) + ("   <- the bend: a good place to start" if i == t["knee"] else "") + ("" if q.get("ok", True) else "   CHECK FAILED") for i, q in enumerate(t["points"])]
    say(o, t, lines + ["Next: ask the user which one; then solve again with that limit or with \"weights\" in the input"]); return 1 if bad else 0


def cmd_improve(o):
    p = Problem(o.what, o.kind, o.table, o.set, o.data, o.checker)
    f = Path(o.plan) if o.plan else DATA / p.saved / "plan.json" if p.saved else None
    if not f or not f.exists(): raise ModelError("give the plan to start from: --plan old.json")
    old = json.loads(f.read_text("utf-8-sig")); old = old.get("plan", old)
    if p.kind in KINDS:
        try: before = check.verify(p.data, old, kind=p.kind)
        except check.Wrong as e: before = {"verdict": "fail", "problems": [str(e)], "value": None}
    else: before = None
    if o.search:
        rec = Record(o.name or p.saved or "improved", p, o.time); up = p.build()[0].sign < 0; t0 = time.time()
        def seen(x, at): rec.d["history"].append([round(time.time() - t0, 1), float(-at if up else at), None]); rec.d["history"] = thin(rec.d["history"]); rec.set(value=float(-at if up else at), up=up)
        try: s = study.search(p, old, o.time, o.workers, seen, rec.stop_asked)
        except BaseException as e: rec.end("failed", error=plain(e, 300)); raise
        c = audit(p, s["plan"], s["value"], 0); write(rec.dir / "plan.json", s["plan"])
        rec.end("done", status="optimal" if s["proven"] else "feasible", value=s["value"], bound=s["value"] if s["proven"] else None, gap=0 if s["proven"] else None, check=c, solver="Large neighbourhood search", seconds=round(time.time() - t0, 1), picture=p.picture(s["plan"]), why="It keeps most of the plan, solves the rest again, and repeats.", notes=[])
        say(o, {**s, "check": c}, [f"From {show(s['from'])} to {show(s['value'])} in {s['rounds']} rounds, {s['better']} of them better." + (" Proven best." if s["proven"] else " No proof: this search gives no limit; `solve --start` does."), checked(c), "Plan:", *("  " + t for t in told(p, s["plan"]))])
        if o.out: write(Path(o.out), s["plan"])
        return 1 if c["verdict"] == "fail" else 0
    t = study.repair(p, old, o.max_changes, o.time, o.workers)
    lines = [] if before is None else [f"The old plan on this input: " + ("still keeps every rule, " + show(before["value"]) + "." if before["verdict"] == "pass" else "breaks " + "; ".join(before["problems"][:4]) + ".")]
    if not t["rows"]:
        if t.get("least") is not None: lines.append(f"At least {t['least']} changes are needed" + (", proven." if t.get("least_proven") else ", as far as found."))
        else: lines.append("No plan keeps every rule on this input. Next: why" if t["status"] == "infeasible" else "No answer in time.")
        say(o, t, lines); return 3 if t["status"] == "infeasible" else 4
    lines.append(f"At least {t['least']} of {t['choices']} old choices have to change" + (" (proven)." if t["least_proven"] else " (as far as found)."))
    bad = 0
    for r in t["rows"]:
        r["check"] = audit(p, r["plan"], r["value"], 0)["verdict"]; bad += r["check"] == "fail"
        lines.append(f"  up to {r['allowed']} changes: {show(r['value'])}" + (", proven best" if r["proven"] else ", not proven") + ("" if r["check"] != "fail" else ", CHECK FAILED"))
    if len(t["rows"]) == 1 and o.max_changes is None: lines.append("  More changes wouldn't make it any better.")
    pick = t["rows"][0]
    if t["gone"]: lines.append("Changes in the first: " + "; ".join(t["gone"][:10])); 
    if t["new"]: lines.append("New in the first: " + "; ".join(t["new"][:10]))
    lines += ["Plan with the fewest changes:", *("  " + x for x in told(p, pick["plan"]))]
    if o.out: write(Path(o.out), pick["plan"])
    if p.saved: write(DATA / p.saved / "repaired.json", pick["plan"])
    if p.saved and (d := read(DATA / p.saved / "record.json")): d["repair"] = {"least": t["least"], "of": t["choices"], "rows": [[r["allowed"], r["value"], r["proven"]] for r in t["rows"]]}; write(DATA / p.saved / "record.json", d)
    say(o, {**t, "before": before}, lines); return 1 if bad else 0


def cmd_check(o):
    p = Problem(o.what, o.kind, o.table, o.set, o.data, o.checker)
    f = Path(o.plan) if o.plan else DATA / p.saved / "plan.json" if p.saved else None
    if not f or not f.exists(): raise ModelError("give the plan to check: --plan plan.json")
    plan = json.loads(f.read_text("utf-8-sig")); plan = plan.get("plan", plan)
    rec = read(DATA / p.saved / "record.json") if p.saved else None
    claim = float(o.claim) if o.claim is not None else rec.get("value") if rec and not o.plan and not o.set else None
    if claim is None and p.kind not in KINDS: raise ModelError("say what value it should have: --claim 123")
    c = audit(p, plan, claim, o.cases, o.time, o.workers)
    if (c.get("tiny") or {}).get("case"): c["case"] = c["tiny"].pop("case"); c["tiny"].pop("best", None)
    if rec and not o.plan and not o.set: rec["check"] = {k: v for k, v in c.items() if k != "case"}; write(DATA / p.saved / "record.json", rec)
    say(o, c, [checked(c)] + ([f"It comes to {show(c['value'])}."] if c.get("value") is not None else []) + ["This says that the plan keeps the rules, not that it is the best. `solve` says that."]); return 1 if c["verdict"] == "fail" else 0


# ---------- long solves ----------
def background(o, name):
    args = [a for a in sys.argv[1:] if a != "--bg"] + ["--name", name] # the last --name counts
    d = DATA / slug(name); d.mkdir(parents=True, exist_ok=True); before = (read(d / "record.json") or {}).get("started")
    log = open(d / "log.txt", "w", encoding="utf-8")
    flags = {"creationflags": 0x00000008 | 0x00000200 | 0x01000000} if os.name == "nt" else {"start_new_session": True} # detached, own group, out of the job
    cmd = [sys.executable, str(HERE / "optimizer.py"), *args]
    try: subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **flags)
    except OSError: subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **({"creationflags": 0x00000208} if os.name == "nt" else flags))
    for _ in range(150):
        r = read(d / "record.json")
        if r and r.get("started") != before: break
        time.sleep(0.1)
    else: raise ModelError(f"it didn't start; see {(d / 'log.txt').as_posix()}")
    say(o, {"id": slug(name), "state": "running", "log": (d / "log.txt").as_posix()}, [f"Running in the background as {slug(name)}, for up to {o.time:g} s. The best plan so far is always in {(d / 'plan.json').as_posix()}", f"Next: wait {slug(name)}   (in the background), show {slug(name)}, stop {slug(name)}"])
    return 0


def alive(r): return r["state"] == "running" and time.time() - r.get("beat", 0) < 60
def state(r): return "stopped unexpectedly" if r["state"] == "running" and not alive(r) else r["state"]
def saved(name):
    r = read(DATA / slug(name) / "record.json")
    if not r: raise ModelError(f"no problem called {name}; `list` shows them")
    return r


def cmd_list(o):
    all_ = sorted(filter(None, (read(f) for f in DATA.glob("*/record.json"))), key=lambda r: -r["started"])
    say(o, [{k: r.get(k) for k in ("id", "name", "kind", "state", "status", "value", "bound", "gap", "demo")} for r in all_], [f"{r['id']}{' (demo)' if r.get('demo') else ''}: {state(r)}. {verdict(r) if r.get('status') else show(r.get('value')) + ' so far' if r.get('value') is not None else r.get('error', '')}" for r in all_] or ["No problems yet. Start with: example routes"]); return 0


def cmd_show(o):
    r = saved(o.what); plan = read(DATA / slug(o.what) / "plan.json")
    if alive(r) or not r.get("status"): lines = [f"{r['name']}: {state(r)}" + (f", {time.time() - r['started']:.0f} s of {r['limit']:g}" if alive(r) else "") + (f". {r['error']}" if r.get("error") else ""), f"Best so far {show(r.get('value'))}, proven limit {show(r.get('bound'))}" + (f", at most {pct(r['gap'])} better is possible" if r.get("gap") is not None else "")]
    else: lines = [verdict(r), f"  {r['solver']}, {r['seconds']} s. {r['why']}", checked(r.get("check"))] + (clash(r["conflict"]) if r.get("conflict") else [])
    if plan: lines += ["Plan: " + (DATA / slug(o.what) / "plan.json").as_posix(), *("  " + t for t in told(argparse.Namespace(kind=r["kind"]), plan))]
    say(o, {**r, "plan": plan}, lines); return 0


def cmd_wait(o):
    end = time.monotonic() + o.minutes * 60
    while True:
        r = saved(o.what)
        if not alive(r): break
        if o.gap is not None and r.get("gap") is not None and r["gap"] * 100 <= o.gap: break
        if time.monotonic() > end: say(o, r, [f"Still running: best {show(r.get('value'))}, limit {show(r.get('bound'))}"]); return 4
        time.sleep(0.5)
    return cmd_show(o) or (0 if r.get("value") is not None and (r.get("check") or {}).get("verdict") != "fail" else 1 if (r.get("check") or {}).get("verdict") == "fail" else 3 if r.get("status") == "infeasible" else 4)


def cmd_stop(o):
    r = saved(o.what)
    if not alive(r): say(o, r, [f"{r['name']} isn't running ({state(r)})."]); return 0
    (DATA / slug(o.what) / "stop").write_text("stop")
    for _ in range(200):
        r = saved(o.what)
        if not alive(r): break
        time.sleep(0.1)
    say(o, r, [f"{'Asked to stop' if alive(r) else 'Stopped'}. The best plan is kept: {show(r.get('value'))}, limit {show(r.get('bound'))}."]); return 0


def cmd_forget(o):
    import shutil
    r = saved(o.what)
    if alive(r): raise ModelError(f"{o.what} is running; stop it first")
    shutil.rmtree(DATA / slug(o.what)); say(o, {"forgotten": slug(o.what)}, [f"Forgot {slug(o.what)}. The files of your project weren't touched."]); return 0


def cmd_kinds(o):
    say(o, {k: v.about for k, v in KINDS.items()}, [f"{k:9} {v.about}" for k, v in KINDS.items()] + ["Next: example <kind> > input.json. Anything else: write a model, see playbooks/model.md"]); return 0


def cmd_example(o):
    if o.kind_ not in KINDS: raise ModelError(f"no kind {o.kind_}; there are {', '.join(KINDS)}")
    ex = KINDS[o.kind_].example
    if not o.csv: print(json.dumps(ex, indent=1, ensure_ascii=False)); return 0
    d = Path(o.csv)
    if d.exists() and any(d.iterdir()): raise ModelError(f"{o.csv} isn't empty")
    d.mkdir(parents=True, exist_ok=True); import csv
    cell = lambda v: ";".join(f"{k}:{a}" for k, a in v.items()) if isinstance(v, dict) else ";".join(map(str, v)) if isinstance(v, list) else v
    for k, v in ex.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            with open(d / f"{k}.csv", "w", newline="", encoding="utf-8") as f: w = csv.DictWriter(f, list(dict.fromkeys(x for r in v for x in r))); w.writeheader(); w.writerows({a: cell(b) for a, b in r.items()} for r in v)
    write(d / "settings.json", json.dumps({k: v for k, v in ex.items() if not (isinstance(v, list) and v and isinstance(v[0], dict))}, indent=1))
    print(f"Wrote {', '.join(sorted(p.name for p in d.iterdir()))} in {o.csv}. Next: solve {o.csv}"); return 0


def cmd_selftest(o):
    import selftest
    return selftest.main(o.only, o.json)


def say(o, obj, lines): print(json.dumps(obj, ensure_ascii=False, default=plain_number) if o.json else "\n".join(lines))


def main():
    for s in (sys.stdout, sys.stderr): s.reconfigure(encoding="utf-8", errors="replace")
    a = argparse.ArgumentParser(prog="optimizer.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = a.add_subparsers(dest="do", required=True, metavar="command")
    def cmd(name, help, f, source=True, time_=60.0):
        c = sub.add_parser(name, help=help, description=help); c.set_defaults(f=f); c.add_argument("--json", action="store_true", help="one JSON object instead of text")
        if source:
            c.add_argument("what", nargs="?", help="input.json, a folder with CSV files, model.py, or the name of a saved problem")
            c.add_argument("--kind", help="which ready kind, when the input doesn't say it"); c.add_argument("--data", help="the input for a model.py")
            c.add_argument("--table", action="append", default=[], metavar="name=file.csv", help="a table from a CSV file"); c.add_argument("--set", action="append", default=[], metavar="field=value", help="change the input: vehicles.count=4, stops[Ann].load=7, budget+=10%%")
            c.add_argument("--checker", help="your own check.py for a model.py"); c.add_argument("--time", type=float, default=time_, help=f"seconds ({time_:g})"); c.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 4))
        return c
    c = cmd("solve", "Find the best plan, prove it or give a limit, and check it independently", cmd_solve)
    c.add_argument("--name", help="how it is called in the panel and in later commands"); c.add_argument("--solver", default="auto", choices=["auto", "race", *core.SOLVERS]); c.add_argument("--start", help="a plan to start from"); c.add_argument("--out", help="write the plan here")
    c.add_argument("--bg", action="store_true", help="in the background, with wait, show and stop"); c.add_argument("--evidence", metavar="project", help="leave proof for the team in <project>/mnm-evidence"); c.add_argument("--cases", type=int, default=20, help="tiny cases to test the model on (20)"); c.add_argument("--no-tiny", action="store_true"); c.add_argument("--no-why", action="store_true", help="don't look for the clash when no plan is possible"); c.add_argument("--seed", type=int, default=1); c.add_argument("--tries", type=int, help="how often to try a score from a program")
    c = cmd("why", "No plan: which rules clash and the least that has to give. A plan: what each rule costs and what would help", cmd_why); c.add_argument("--top", type=int, default=8, help="how many rules to look at (8)")
    cmd("whatif", "The answer with a change in the input, next to the answer now", cmd_whatif)
    c = cmd("noise", "How often the plan still holds when the numbers are a bit off, and a safer plan", cmd_noise); c.add_argument("--by", type=float, default=10, help="percent either way (10)"); c.add_argument("--fields", help="which numbers, such as stops.load,stops.service"); c.add_argument("--target", type=float, default=95, help="percent of the tries a safe plan must survive (95)"); c.add_argument("--tries", type=int, default=400); c.add_argument("--plan"); c.add_argument("--no-robust", action="store_true")
    c = cmd("tradeoff", "Two or three goals: the plans that nothing beats on all of them", cmd_tradeoff, time_=120.0); c.add_argument("--goals", required=True, help="two or three, such as distance,vans; protein:max turns one round"); c.add_argument("--points", type=int, default=12)
    c = cmd("improve", "Repair or better an existing plan, with as few changes as can be", cmd_improve); c.add_argument("--plan"); c.add_argument("--max-changes", type=int); c.add_argument("--search", action="store_true", help="large neighbourhood search without a limit on changes, for big problems"); c.add_argument("--out"); c.add_argument("--name")
    c = cmd("check", "Check a plan against the raw input, by code that shares nothing with the model", cmd_check); c.add_argument("--plan"); c.add_argument("--claim", help="the value it is said to have"); c.add_argument("--cases", type=int, default=60, help="tiny cases to test the model on (60)")
    cmd("list", "All saved problems", cmd_list, False)
    for n, h, f in (("show", "One problem as it is now", cmd_show), ("wait", "Wait until a background solve ends", cmd_wait), ("stop", "Stop a background solve and keep its best plan", cmd_stop), ("forget", "Remove a saved problem", cmd_forget)): c = cmd(n, h, f, False); c.add_argument("what")
    sub.choices["wait"].add_argument("--minutes", type=float, default=60); sub.choices["wait"].add_argument("--gap", type=float, help="also end when at most this many percent better is possible")
    c = cmd("reject", "Mark evidence of an answer that isn't used, so that the team's check leaves it alone", cmd_reject, False); c.add_argument("what"); c.add_argument("--evidence", required=True, metavar="project"); c.add_argument("--reason", required=True)
    cmd("kinds", "The ready kinds of problems", cmd_kinds, False)
    c = cmd("example", "An input to start from", cmd_example, False); c.add_argument("kind_", metavar="kind"); c.add_argument("--csv", metavar="folder", help="as CSV files instead")
    c = cmd("selftest", "Known answers, planted mistakes, and how many are caught", cmd_selftest, False); c.add_argument("only", nargs="?")
    o = a.parse_args()
    try: return o.f(o)
    except (ModelError, check.Wrong, OSError, json.JSONDecodeError) as e:
        print(json.dumps({"error": str(e)}) if o.json else f"Can't do that: {e}", file=sys.stdout if o.json else sys.stderr); return 2
    except KeyboardInterrupt: return 130


if __name__ == "__main__":
    code = main(); sys.stdout.flush()
    os._exit(code or 0) # solver threads may still be winding down
