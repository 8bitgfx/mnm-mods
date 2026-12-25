"""Small things every tool uses: clean text, records on disk, hashes, and how an answer is printed."""
import hashlib, json, math, os, re, sys, time, uuid
from pathlib import Path

LEVELS = {"ok": 0, "note": 0, "warn": 1, "bad": 2}  # also the exit codes; 3 = it could not run


class Trouble(Exception):
    """Something the caller can fix. Shown as one line, without a trace."""


def data_dir(demo=False):
    home = Path(os.environ.get("MNM_HOME") or Path.home() / ".mnm")
    base = Path(os.environ.get("MNM_MOD_DATA") or home / "mods-data" / "data-detective")
    return base / "demo" if demo or os.environ.get("DD_DEMO") else base


def plain(value, most=60):
    """One short line out of untrusted text: no control characters, no line breaks."""
    text = "".join(c if c.isprintable() else " " for c in str(value))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= most else text[: most - 3] + "..."


def num(x, digits=4):
    """A number for a person: 4 digits that count, thousands separated, no exponent where avoidable."""
    if x is None:
        return "none"
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return plain(x)
    if isinstance(x, float) and not math.isfinite(x):
        return "infinite" if x > 0 else "minus infinite" if x < 0 else "not a number"
    if x == int(x) and abs(x) < 1e15:
        return f"{int(x):,}"
    if abs(x) >= 1000:
        return f"{x:,.0f}" if abs(x) >= 10000 else f"{x:,.1f}"
    if abs(x) < 1e-4:
        return f"{x:.2g}"
    text = f"{x:.{max(0, digits - 1 - math.floor(math.log10(abs(x))))}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text  # the zeros of 550 stay


def pct(x):
    if x is None:
        return "none"
    p = 100 * x
    return "0%" if p == 0 else "under 0.1%" if 0 < p < 0.1 else "over 99.9%" if 99.9 < p < 100 else f"{p:.1f}".rstrip("0").rstrip(".") + "%"


def points(x):
    """A difference between two shares. "5%" would leave open whether it is of the whole or of the share."""
    return f"{num(100 * x, 3)} points"


def writer(show):
    """How an effect is written: as points between shares, as a share, with three digits (a correlation), or in its own unit."""
    return {"points": points, "share": pct, "three": lambda x: num(x, 3)}.get(show, num)


def pval(p):
    return "p < 0.0001" if p < 1e-4 else f"p = {p:.4f}" if p < 0.1 else f"p = {p:.2f}"


def clean_json(x):
    """Plain JSON types only; nan and infinity become null, because JSON has no word for them."""
    if isinstance(x, dict):
        return {str(k): clean_json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [clean_json(v) for v in x]
    if hasattr(x, "item") and not isinstance(x, (str, bytes)):
        x = x.item()
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x if isinstance(x, (str, int, float, bool)) or x is None else str(x)


def now():
    return int(time.time() * 1000)


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 22):
            h.update(block)
    return h.hexdigest()


def short_id(text):
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def path_key(path):
    p = str(Path(path).resolve())
    return p.lower() if os.name == "nt" else p


def write_json(path, value):
    """Beside it first, then renamed, so a reader never sees half a record."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(clean_json(value), indent=1, ensure_ascii=False), encoding="utf-8")
    for wait in (0, 0.05, 0.2, 0.5):  # Windows refuses while somebody reads the old one
        time.sleep(wait)
        try:
            return os.replace(tmp, path)
        except PermissionError:
            continue
    tmp.unlink(missing_ok=True)
    raise Trouble(f"{path.name} is in use and could not be saved. Try again")


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def records(kind, root=None):
    folder = (root or data_dir()) / kind
    return [r for f in sorted(folder.glob("*.json")) if isinstance(r := read_json(f), dict) and r.get("id")] if folder.is_dir() else []


def append_line(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(clean_json(value), ensure_ascii=False) + "\n").encode()
    fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY | getattr(os, "O_BINARY", 0))
    try:
        os.write(fd, line)  # one write, so lines of several agents never mix
    finally:
        os.close(fd)


def read_lines(path):
    out = []
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    except OSError:
        pass
    return [x for x in out if isinstance(x, dict)]


def seal(record):
    """A hash over a record without its own seal. It finds a slip or a quick edit; whoever reads this code can redo it.
    team/check.mjs works out the same one, so numbers are written in a way both languages agree on."""
    body = {k: v for k, v in clean_json(record).items() if k != "seal"}
    return hashlib.sha256(json.dumps(_flat(body), separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _flat(x):
    if isinstance(x, dict):
        return [[k, _flat(x[k])] for k in sorted(x)]
    if isinstance(x, list):
        return [_flat(v) for v in x]
    if isinstance(x, bool) or x is None or isinstance(x, str):
        return x
    return str(int(x)) if x == int(x) and abs(x) < 2**53 else f"{x:.12e}"


def answer(tool, level, verdict, lines=(), next_step=None, **more):
    """What each tool gives back. `level` decides the exit code."""
    return {"tool": tool, "level": level, "verdict": verdict, "lines": list(lines), "next": next_step, **more}


def show(result, as_json):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    if as_json:
        print(json.dumps(clean_json(result), ensure_ascii=False))
    else:
        for line in result.get("lines", []):
            print(line)
        print(f"\nVERDICT ({result['level']}): {result['verdict']}")
        if result.get("next"):
            print(f"NEXT: {result['next']}")
    return LEVELS[result["level"]]
