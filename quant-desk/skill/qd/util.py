"""Shared small things: the data folder, safe writes, hashes, output and web reads."""
import hashlib, json, math, os, re, sys, time, urllib.error, urllib.request, uuid
from datetime import datetime, timezone
from pathlib import Path

YEAR = 365.25 * 86400


class Problem(Exception):
    """Something the user or agent can fix. Shown as one plain line, exit code 2."""


def home() -> Path:
    base = os.environ.get("MNM_MOD_DATA")
    if base:
        return Path(base)
    return Path(os.environ.get("MNM_HOME") or Path.home() / ".mnm") / "mods-data" / "quant-desk"


def folder(name: str) -> Path:
    p = home() / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]


def slug(text: str, most: int = 48) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:most] or "x"


def clean(value, digits=6):
    """Numbers JSON can hold: NaN and infinity become null, numpy types become plain ones."""
    if isinstance(value, dict):
        return {str(k): clean(v, digits) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v, digits) for v in value]
    if isinstance(value, (bool, str)) or value is None:
        return value
    if hasattr(value, "tolist"):
        return clean(value.tolist(), digits)
    if isinstance(value, float):
        return None if not math.isfinite(value) else float(f"{value:.{digits}g}")
    if isinstance(value, int):
        return value
    return str(value)


def write_bytes(path: Path, data: bytes):
    """By temp file and rename, so a reader never sees half a file. Windows refuses a rename while someone reads: try again."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_bytes(data)
    for i in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.05 * (i + 1))
    tmp.unlink(missing_ok=True)
    raise Problem(f"{path.name} is held open by another program")


def write_json(path: Path, value):
    write_bytes(path, (json.dumps(clean(value), indent=1, ensure_ascii=False) + "\n").encode("utf-8"))


def read_json(path: Path, fallback=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return fallback


def sha(data) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else str(data).encode("utf-8")).hexdigest()


def file_sha(path) -> str:
    """Line endings don't count, so a git checkout on Windows doesn't make evidence stale."""
    return sha(Path(path).read_bytes().replace(b"\r\n", b"\n"))


def fetch(url: str, tries: int = 3, timeout: int = 40, headers=None) -> bytes:
    """One polite GET (or POST with headers['body']). FRED never answers a request without an Accept header."""
    headers = dict(headers or {})
    body = headers.pop("body", None)
    ask = {"User-Agent": "quant-desk/1.0", "Accept": "*/*", **headers}
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=ask), timeout=timeout) as r:
                return r.read(200_000_000)
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code not in (429, 500, 502, 503, 504):
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = str(getattr(e, "reason", e))[:120]
        time.sleep(1.5 * (i + 1))
    raise Problem(f"{re.sub(r'[?].*', '', url)} didn't answer: {last}")


def fetch_json(url: str, **more):
    raw = fetch(url, **more)
    try:
        return json.loads(raw)
    except ValueError:
        raise Problem(f"{re.sub(r'[?].*', '', url)} sent something that isn't JSON") from None


def say(result: dict, as_json: bool, code: int = 0) -> int:
    """Every tool ends the same way: verdict, evidence, next step."""
    result = clean(result)
    if as_json:
        print(json.dumps(result, ensure_ascii=False))
        return code
    if result.get("title"):
        print(result["title"])
    for line in result.get("lines", []):
        print(f"  {line}")
    if result.get("verdict"):
        print(f"\nVERDICT: {result['verdict']}")
    for line in result.get("reasons", []):
        print(f"  - {line}")
    if result.get("next"):
        print(f"NEXT: {result['next']}")
    return code


def table(rows, heads) -> list:
    cells = [[str(h) for h in heads]] + [["" if c is None else str(c) for c in r] for r in rows]
    wide = [max(len(r[i]) for r in cells) for i in range(len(heads))]
    return ["  ".join(c.rjust(w) if i else c.ljust(w) for i, (c, w) in enumerate(zip(r, wide))) for r in cells]


def pct(x, d=1):
    return "n/a" if x is None or not math.isfinite(x) else f"{100 * x:.{d}f}%"


def num(x, d=2):
    return "n/a" if x is None or not math.isfinite(x) else f"{x:.{d}f}"


def warn(text):
    print(f"note: {text}", file=sys.stderr)
