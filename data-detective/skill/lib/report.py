"""Findings: a sentence, the number the tool worked out itself, the command that works it out again, the hash of the data, and how much to trust it."""
import datetime, math, os, re, shlex
from pathlib import Path
from xml.sax.saxutils import escape
from . import charts
from .common import Trouble, answer, data_dir, now, num, pct, plain, pval, read_json, records, seal, sha_file, short_id, write_json, writer
from .records import add_evidence

SELF = "uv run --locked --script detective.py"
TRUST = {"strong": 3, "fair": 2, "weak": 1, "not supported": 0}
CAN = ("ask", "test", "ab", "cause", "leak", "contract")


def quiet(argv):
    """Runs one of the tools without a trace in the ledger."""
    from .main import run_tool
    return run_tool([*argv, "--no-record"])


def add(args):
    argv = [a for a in args.command if a != "--"] if args.command and args.command[0] == "--" else list(args.command)
    if not argv or argv[0] not in CAN:
        raise Trouble(f"After -- comes the command whose answer it is: {', '.join(CAN)}. Such as: finding add --say \"Orders average {{value}} EUR\" -- ask orders.csv --sql \"SELECT avg(price) FROM orders\"")
    if argv[0] == "contract" and argv[1:2] != ["check"]:
        raise Trouble("Only contract check gives a finding")
    argv = [str(Path(a).resolve()) if not a.startswith("-") and len(a) < 400 and "\n" not in a and os.path.exists(a) else a for a in argv]
    from .main import run_tool
    r = run_tool([*argv, "--no-record"] if argv[0] == "ask" or "--no-record" in argv else argv)
    if "--no-record" in argv:
        argv.remove("--no-record")
    value, more = number_of(argv[0], r)
    files = r["files"] if r.get("files") else None
    if files is None:
        from .files import expand
        paths = [a for a in argv[1:] if os.path.exists(a)]
        files = [{"path": str(p), "sha256": sha_file(p), "bytes": p.stat().st_size} for _, p in expand(paths[:1] if argv[0] == "contract" else paths)]
    trust, why = confidence(argv[0], r, files)
    said = fill(args.say, value, more, args.unit)
    rec = {"id": short_id("\0".join(argv)), "at": now(), "say": said, "kind": argv[0], "value": value, "unit": args.unit or "", **more, "state": r.get("state"), "level": r["level"], "verdict": r["verdict"], "trust": trust, "why": why, "rejected": bool(args.rejected), "argv": argv,
           "inputs": [{k: f[k] for k in ("path", "sha256", "bytes")} for f in files], "groups": (r.get("result") or {}).get("groups"), "groups_share": (r.get("result") or {}).get("success") is not None}
    if not args.no_record:
        write_json(data_dir() / "findings" / f"{rec['id']}.json", rec)
    lines = [f"FINDING   {said}", f"TRUST     {trust}: {'; '.join(why)}", f"AGAIN     {again(rec)}", f"TAG       write [dd:{rec['id']}] right after the number in a report, and the team's check holds the two against each other"]
    if args.evidence:
        add_evidence(args.evidence, rec)
        lines.append(f"PROOF     {args.evidence}/mnm-evidence/data-detective/{rec['id']}.json")
    level = "ok" if TRUST[trust] >= 2 else "warn" if trust == "weak" or args.rejected else "bad"
    return answer("finding", level, f"Saved with trust: {trust}" if TRUST[trust] else "Saved, but the data doesn't support it" + ("; marked as rejected" if args.rejected else ". Say so in the report, or save it with --rejected"), lines, "report build --out report.html when you have them all", finding=rec)


def number_of(tool, r):
    if tool == "ask":
        if len(r["rows"]) != 1 or len(r["rows"][0]) != 1:
            raise Trouble(f"A finding is one number; the query gives {len(r['rows'])} row(s) and {len(r['columns'])} column(s)")
        v = r["rows"][0][0]
        v = float(v) if hasattr(v, "as_integer_ratio") and not isinstance(v, (int, float, bool)) else v
        if v is None:
            raise Trouble("The query's answer is empty (NULL)")
        if v == "(hidden)":
            raise Trouble("The answer looks like personal data. A finding should be a total, not a person")
        return (v if isinstance(v, (int, float, bool)) else str(v)), {}
    if tool in ("leak", "contract"):
        return r["level"], {}
    if r.get("effect") is None:
        raise Trouble(f"No number came out: {r['verdict']}")
    ci = r.get("ci")
    return r["effect"], {"low": ci[0] if ci else None, "high": ci[1] if ci else None, "p": r["p"], "show": r.get("show") or (r.get("result") or {}).get("show")}


def fill(say, value, more, unit):
    write = writer(more["show"]) if more.get("show") else None

    def show(v, d=3):
        if v is None:
            return "unknown"
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return plain(v, 60)
        return write(v) if write else pct(v / 100) if unit == "%" else num(v, d) if isinstance(v, float) else num(v)
    text = plain(say, 400)
    for k, v in (("value", value), ("low", more.get("low")), ("high", more.get("high"))):
        text = text.replace("{" + k + "}", show(v, 4 if k == "value" else 3))
    text = text.replace("{p}", pval(more["p"]) if more.get("p") is not None else "")
    if re.search(r"\{\w+\}", text):
        raise Trouble("--say knows {value}, {low}, {high} and {p}")
    if "{value}" not in say and re.search(r"\d", say) and isinstance(value, (int, float)) and not any(near(m, value) or near(m, value * 100) for m in re.findall(r"-?\d[\d,]*\.?\d*", say)):
        raise Trouble(f"The sentence has a number that isn't the one worked out ({show(value)}). Write {{value}} where it belongs")
    return text


def near(written, value):
    """Is the number in a text this value, rounded as it is written there?"""
    try:
        w = float(written.replace(",", ""))
    except ValueError:
        return False
    places = len(written.split(".")[1]) if "." in written else 0
    zeros = len(re.sub(r"\D", "", written)) - len(re.sub(r"\D", "", written).rstrip("0")) if not places else 0
    return abs(abs(w) - abs(value)) <= 0.5 * 10 ** (-places if places else zeros) * 1.0001


PLAIN = {"rows-not-independent": "several rows belong to one person or place", "explained-by": "another column explains most of it", "turns-round": "it points the other way inside groups", "a-few-values": "it hangs on a few large values", "looked-before": "somebody looked while the data was still growing", "back-to-the-middle": "the rows were picked for being extreme", "no-control": "nothing to compare with", "both-drift": "both simply go along with time",
         "uneven-gaps": "more is missing on one side", "few-points": "a few points make the difference", "counted-twice": "the join counts rows more than once", "join-multiplies": "the join multiplies rows", "join-drops": "the join loses rows", "filter-drops-empty": "the filter drops empty values", "known-trouble": "the query uses a column with known problems", "missing-by": "gaps that aren't random",
         "time-gap": "missing days", "code-for-unknown": "codes for unknown among the numbers", "two-units": "two units in one column", "messy-categories": "one name written in several ways", "key-twice": "repeated keys", "same-rows": "copied rows", "outliers": "values far out", "personal": "personal data", "missing": "many gaps", "orphans": "rows without a partner", "end-before-start": "ends before starts",
         "wrong-split": "the split is wrong", "date-order": "unclear dates", "mixed-dates": "mixed dates", "mixed-numbers": "text among the numbers", "dressed-numbers": "numbers kept as text", "impossible": "impossible values", "spike": "days with odd counts"}


def in_words(codes):
    return ", ".join(PLAIN.get(c, c.replace("-", " ")) for c in dict.fromkeys(codes))


def confidence(tool, r, files):
    """From rules, not from a feeling: the data's health, the warnings, the design."""
    why, top = [], 3
    looked = {d["sha256"]: d for d in records("datasets")}
    for f in files:
        d = looked.get(f["sha256"])
        name = Path(f["path"]).name
        if not d:
            top = min(top, 2)
            why.append(f"nobody looked at the health of {name} yet")
        elif d["level"] == "bad":
            top = min(top, 1)
            why.append(f"{name} has unsolved problems: {in_words(i['code'] for i in d['issues'] if i['level'] == 'bad')}")
        elif d["level"] == "warn":
            top = min(top, 2)
            why.append(f"{name} needs care: {in_words(i['code'] for i in d['issues'])}")
    for w in r.get("warnings") or []:
        if w["level"] != "note":
            top = min(top, 1 if w["level"] == "bad" else 2)
            why.append(in_words([w["code"]]))
    if tool in ("test", "ab"):
        state = r["state"]
        if state in ("misleading", "invalid", "not shown"):
            return "not supported", [in_words(w["code"] for w in r["warnings"] if w["level"] == "bad") or plain(r["verdict"], 200)]
        if state in ("suggestive", "can't tell"):
            top = min(top, 1)
            why.append("chance isn't ruled out")
        elif not r.get("experiment"):
            top = min(top, 2)
            why.append("no experiment, so a link and not a cause")
        else:
            why.append("an experiment, and it holds after all tries")
    elif tool == "cause":
        if r["state"] == "association only":
            return "not supported", [plain(r["verdict"], 200)]
        if r["state"] in ("suggestive", "no effect shown"):
            top = min(top, 1)
            why.append("the effect isn't told from zero")
        elif not r.get("experiment"):
            top = min(top, 2)
            why.append("true only if the graph is right")
    elif not why:
        why.append("counted directly, on data without known problems")
    return next(k for k, v in TRUST.items() if v == top), list(dict.fromkeys(why))[:6]


def again(rec):
    return f"{SELF} rederive {rec['id']}"


def from_evidence(project):
    base = Path(project).resolve()
    out = []
    for f in sorted((base / "mnm-evidence" / "data-detective").glob("*.json")):
        r = read_json(f)
        if not isinstance(r, dict) or not isinstance(r.get("argv"), list) or not isinstance(r.get("inputs"), list):
            continue
        names = {i["path"]: str((Path.home() / i["path"][2:]) if i["path"].startswith("~/") else (base / i["path"])) for i in r["inputs"] if isinstance(i.get("path"), str)}
        swap = lambda a: names.get(a) or (str(Path.home() / a[2:]) if a.startswith("~/") else str(base / a) if not a.startswith("-") and len(a) < 300 and "\n" not in a and (base / a).is_file() else a)
        r = {**r, "sealed": seal(r) == r.get("seal"), "inputs": [{**i, "path": names[i["path"]]} for i in r["inputs"]], "argv": [swap(str(a)) for a in r["argv"]]}
        out.append(r)
    return out


def rederive(args):
    """Works the numbers out again from the files. The data must be the same, and so must the number."""
    found = from_evidence(args.evidence) if args.evidence else records("findings")
    if args.ids:
        found = [r for r in found if r["id"] in args.ids]
        if len(found) < len(set(args.ids)):
            raise Trouble("No finding with that id. finding list shows them")
    if not found:
        return answer("rederive", "ok", "No findings yet", [], None, results=[])
    start, out = datetime.datetime.now(), []
    for r in found:
        if (datetime.datetime.now() - start).total_seconds() > args.seconds:
            out.append({"id": r["id"], "ok": None, "text": "not reached in the time given"})
            continue
        if r.get("argv", [None])[0] not in CAN or r["argv"][0] == "contract" and r["argv"][1:2] != ["check"]:  # learn writes a file, wherever a record from a repo says
            out.append({"id": r["id"], "ok": False, "text": "its command isn't one of the tools"})
            continue
        if r.get("sealed") is False:
            out.append({"id": r["id"], "ok": False, "text": "the record was changed by hand"})
            continue
        gone = [Path(i["path"]).name for i in r["inputs"] if not Path(i["path"]).is_file()]
        moved = [] if gone else [Path(i["path"]).name for i in r["inputs"] if sha_file(i["path"]) != i["sha256"]]
        try:
            if gone:
                raise Trouble(f"{gone[0]} is gone")
            v, more = number_of(r["argv"][0], quiet(r["argv"]))
            same = all(equal(a, b) for a, b in ((v, r["value"]), (more.get("low"), r.get("low")), (more.get("high"), r.get("high"))))
            text = ("the same number again" if same else f"was {show_value(r['value'])}, is {show_value(v)} now") + (f", though {moved[0]} changed" if moved and same else f": {moved[0]} changed" if moved else "")
            ok = same and not moved
        except Trouble as e:
            ok, text = False, str(e)
        out.append({"id": r["id"], "ok": ok, "text": plain(text, 200)})
        if not args.evidence:
            write_json(data_dir() / "findings" / f"{r['id']}.json", {**r, "rederived": {"at": now(), "ok": ok, "text": plain(text, 200)}})
    say = {r["id"]: r.get("say", "") for r in found}
    lines = [f"{'SAME' if o['ok'] else 'SKIP' if o['ok'] is None else 'DIFF':<5}{o['id']}  {plain(say[o['id']], 90)}: {o['text']}" for o in out]
    bad, skip = sum(o["ok"] is False for o in out), sum(o["ok"] is None for o in out)
    return answer("rederive", "bad" if bad else "warn" if skip else "ok", f"{bad} of {len(out)} number(s) don't come out again" if bad else f"{len(out) - skip} number(s) come out the same" + (f", {skip} not reached" if skip else ""), lines, "Work out those that differ anew, or take them out of the report" if bad else None, results=out)


def equal(a, b):
    if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return a == b or (a is None or b is None) and all(x is None or isinstance(x, float) and not math.isfinite(x) for x in (a, b))
    if not math.isfinite(a):
        return not math.isfinite(b)
    return abs(a - b) <= 1e-9 * max(1e-9, abs(a), abs(b))


def show_value(v):
    return num(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else plain(v, 40)


def list_(args):
    found = sorted(records("findings"), key=lambda r: -r["at"])
    lines = [f"{r['id']}  {r['trust']:<13} {'rejected  ' if r.get('rejected') else ''}{plain(r['say'], 110)}" for r in found]
    return answer("finding", "ok", f"{len(found)} finding(s)", lines, None, findings=found)


def chart(args):
    from .ask import run
    from .files import Workspace
    with Workspace(args.files) as ws:
        r = run(ws, args.sql, most=200000)
        svg = charts.draw(args.kind, r["columns"], r["rows"], args.title, args.unit or "", args.note or "")
        for w in r["warnings"]:
            if w["level"] == "bad":
                raise Trouble(f"No chart of a wrong number: {w['text']}")
    out = Path(args.out)
    if out.suffix.lower() != ".svg":
        raise Trouble("--out must end in .svg")
    out.write_text(svg, encoding="utf-8")
    return answer("chart", "ok", f"Drawn from {len(r['rows']):,} rows: {out}", [], f"Put it in a report: report build --charts {out}", path=str(out))


DRAWN = {x + t for t in ("svg", "rect", "text", "line", "path", "circle") for x in ("", "/")}  # all that charts.py writes


def build(args):
    found = [r for r in records("findings") if not args.ids or r["id"] in args.ids]
    if not found:
        raise Trouble("No findings to report. finding add makes one")
    out = Path(args.out)
    if out.suffix.lower() not in (".html", ".md"):
        raise Trouble("--out must end in .html or .md")
    for r in found:  # nothing old goes into a report
        for i in r["inputs"]:
            if not Path(i["path"]).is_file() or sha_file(i["path"]) != i["sha256"]:
                raise Trouble(f"{Path(i['path']).name} changed since finding {r['id']}. rederive says what is different; add the finding again or leave it out with --ids")
    found.sort(key=lambda r: (bool(r.get("rejected")), -TRUST[r["trust"]], r["at"]))
    good, rest = [r for r in found if TRUST[r["trust"]] >= 2 and not r.get("rejected")], [r for r in found if TRUST[r["trust"]] < 2 or r.get("rejected")]
    if args.evidence:
        for r in found:
            add_evidence(args.evidence, r)
    pics = []
    for c in args.charts or []:
        svg = Path(c).read_text(encoding="utf-8")
        if not svg.startswith("<svg xmlns=") or set(re.findall(r"<([^\s>]*)", svg)) - DRAWN or re.search(r"\bon\w+\s*=|href", re.sub(r">[^<]*", ">", svg), re.I):
            raise Trouble(f"{c} isn't a chart made by this tool")
        pics.append(svg)
    html = out.suffix.lower() == ".html"
    text = page(args.title, good, rest, pics) if html else markdown(args.title, good, rest, args.charts or [], out)
    out.write_text(text, encoding="utf-8")
    return answer("report", "ok" if good else "warn", f"{len(good)} finding(s) that stand and {len(rest)} that don't are in {out}", [], "rederive works every number out again", path=str(out))


def rows_of(r):
    s = writer(r.get("show"))
    v = s(r["value"]) if r.get("show") else show_value(r["value"])
    ci = f"{s(r['low'])} to {s(r['high'])}" if r.get("low") is not None and r.get("high") is not None else ""
    return v, ci, ", ".join(f"{Path(i['path']).name} {i['sha256'][:12]}" for i in r["inputs"])


def markdown(title, good, rest, pics, out):
    md = lambda s: re.sub(r"([\\`*_\[\]<>|#])", r"\\\1", str(s))
    lines = [f"# {md(plain(title, 120))}", ""]
    for head, group in (("What stands", good), ("Tried, and does not stand", rest)):
        if group:
            lines += [f"## {head}", ""]
        for r in group:
            v, ci, data = rows_of(r)
            lines += [f"- {md(r['say'])}", f"  - Number: {v} [dd:{r['id']}]" + (f", 95% interval {ci}" if ci else ""), f"  - Trust: {r['trust']}. {md('; '.join(r['why']))}", f"  - Data: {md(data)}", f"  - Again: `{again(r)}`"]
        lines.append("")
    lines += [f"![chart]({os.path.relpath(p, out.resolve().parent).replace(os.sep, '/')})" for p in pics]
    return "\n".join(lines).rstrip() + "\n"


def page(title, good, rest, pics):
    e = lambda s: escape(str(s), {'"': "&quot;"})
    color = {"strong": "#11804f", "fair": "#2f6fde", "weak": "#a35f00", "not supported": "#c8321f"}

    def card(r):
        v, ci, data = rows_of(r)
        pic = ""
        if r.get("groups") and all(g.get("mean") is not None for g in r["groups"]) and 2 <= len(r["groups"]) <= 12:
            k = 100 if r.get("groups_share") else 1
            pic = f"<details><summary>Chart</summary>{charts.draw('bar', ['group', 'mean'], [[g['name'], g['mean'] * k] for g in r['groups']], 'Share by group' if k == 100 else 'Mean by group', '%' if k == 100 else '', 'Rows: ' + ', '.join(format(g['n'], ',') for g in r['groups'][:8]))}</details>"
        cmd = " ".join(shlex.quote(Path(a).name if os.path.isabs(a) else a) for a in r["argv"])
        return f"<article><h3>{e(r['say'])}</h3><p class=n><b>{e(v)}</b>{f' <span>95% interval {e(ci)}</span>' if ci else ''}</p><p><i style=\"background:{color[r['trust']]}\"></i>Trust: {e(r['trust'])}. {e('; '.join(r['why']))}</p>{pic}<details><summary>Where it comes from</summary><p>Data: {e(data)}</p><pre>{e(cmd)}</pre><p>Work it out again:</p><pre>{e(again(r))}</pre></details></article>"
    part = lambda head, group: f"<h2>{head}</h2>{''.join(map(card, group))}" if group else ""
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{e(plain(title, 120))}</title>
<style>body{{max-width:760px;margin:32px auto;padding:0 16px;font:16px/1.5 system-ui,sans-serif;color:#1d1d1f;background:#fff}}h1{{font-size:28px}}h2{{font-size:20px;margin-top:36px}}article{{border-top:1px solid #ddd;padding:14px 0}}h3{{font-size:17px;margin:0}}p{{margin:6px 0}}.n b{{font-size:24px}}.n span,summary{{color:#6b6b70}}i{{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:7px}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f5f7;padding:10px;font-size:13px}}svg{{max-width:100%;height:auto}}</style>
<h1>{e(plain(title, 120))}</h1><p>{len(good)} finding(s) that stand, {len(rest)} that were tried and don't. Every number was worked out by a command that is kept with it.</p>
{part('What stands', good)}{''.join(pics)}{part("Tried, and does not stand", rest)}</html>
"""
