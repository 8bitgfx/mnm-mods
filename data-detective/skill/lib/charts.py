"""Charts as plain SVG that don't mislead: bars start at zero, uncertainty is drawn, gaps stay gaps, the number of rows is written down."""
import datetime, math
from xml.sax.saxutils import escape
from .common import Trouble, num, plain

W, H, L, R, T, B = 640, 320, 64, 16, 44, 44
INK, DIM, LINE, COLOR = "#1d1d1f", "#6b6b70", "#d9d9de", "#2f6fde"


def text(x, y, s, size=12, anchor="start", color=DIM, weight=400):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" fill="{color}" font-weight="{weight}">{escape(str(s))}</text>'


def ticks(lo, hi, n=5):
    if hi <= lo:
        hi = lo + (abs(lo) or 1)
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((m * mag for m in (1, 2, 2.5, 5, 10)), key=lambda s: abs(s - raw))
    first = math.floor(lo / step + 1e-9)
    out = [first * step]
    while out[-1] < hi - 1e-9 * step:
        out.append(out[-1] + step)
    return [0.0 if abs(t) < step * 1e-9 else round(t, 12) for t in out]


def draw(kind, columns, rows, title, unit="", note=""):
    if not rows or len(columns) < (1 if kind == "hist" else 2):
        raise Trouble("A chart needs rows: a name or time first, then the number, then (if you have them) low and high")
    body = {"bar": bars, "line": line, "dots": dots, "hist": hist}[kind](columns, [r for r in rows if r[0] is not None], unit)
    said = [f"{len(rows):,} {'points' if kind in ('dots', 'line') else 'values' if kind == 'hist' else 'groups'}", *body[1], *([note] if note else [])]
    return "\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{escape(plain(title, 160), {chr(34): "&quot;"})}" font-family="system-ui, sans-serif">', f'<rect width="{W}" height="{H}" fill="#fff"/>',
                      text(L, 22, plain(title, 80), 15, color=INK, weight=600), *body[0], text(L, H - 6, ". ".join(said), 11), "</svg>"]) + "\n"


def frame(lo, hi, unit):
    t = ticks(lo, hi)
    y = lambda v: H - B - (v - t[0]) / (t[-1] - t[0]) * (H - T - B)
    out = []
    for v in t:
        out += [f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{DIM if v == 0 else LINE}" stroke-width="1"/>', text(L - 6, y(v) + 4, num(float(v)) + (unit if unit == "%" else ""), 11, "end")]
    if unit and unit != "%":
        out.append(text(L, T - 8, unit, 11))
    return y, out, t


def number(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) and not hasattr(v, "as_integer_ratio"):
        raise Trouble(f"{plain(v, 30)!r} isn't a number")
    return float(v)


def bars(columns, rows, unit):
    if len(rows) > 24:
        raise Trouble(f"{len(rows)} bars can't be read. Take the largest 12 and one 'other', or use --kind line or dots")
    v = [(plain(r[0], 18), None if r[1] is None else number(r[1]), *((number(r[2]), number(r[3])) if len(r) > 3 and r[2] is not None and r[3] is not None else (None, None))) for r in rows]
    every = [x for r in v for x in r[1:] if x is not None]
    y, out, t = frame(min(0, *every), max(0, *every), unit)  # a bar means its length, so it always starts at zero
    step = (W - L - R) / len(v)
    for i, (name, value, lo, hi) in enumerate(v):
        x, w = L + i * step + step * 0.18, step * 0.64
        if value is None:
            out.append(text(x + w / 2, y(0) - 4, "no data", 10, "middle"))
        else:
            out.append(f'<rect x="{x:.1f}" y="{min(y(0), y(value)):.1f}" width="{w:.1f}" height="{abs(y(0) - y(value)):.1f}" fill="{COLOR}" rx="2"/>')
            if lo is None:
                out.append(text(x + w / 2, y(value) + (-5 if value >= 0 else 13), num(value, 3), 11, "middle", INK))
            else:
                m = x + w / 2
                out.append(f'<path d="M{m:.1f} {y(lo):.1f}V{y(hi):.1f}M{m - 5:.1f} {y(lo):.1f}h10M{m - 5:.1f} {y(hi):.1f}h10" stroke="{INK}" stroke-width="1.5" fill="none"/>')
        out.append(text(x + w / 2, H - B + 16, name if len(v) < 9 else name[: max(3, int(step / 7))], 11, "middle"))
    return out, ["Lines on the bars: low and high"] if any(r[2] is not None for r in v) else []


def place(values):
    if isinstance(values[0], (datetime.date, datetime.datetime)):
        n = [v.timestamp() if isinstance(v, datetime.datetime) else datetime.datetime(v.year, v.month, v.day, tzinfo=datetime.UTC).timestamp() for v in values]
        return n, lambda x: datetime.datetime.fromtimestamp(x, datetime.UTC).strftime("%Y-%m-%d")
    if isinstance(values[0], str):
        raise Trouble("The first column must be a time or a number here. For names use --kind bar")
    return [float(v) for v in values], lambda x: num(float(x))


def line(columns, rows, unit):
    rows = sorted(rows, key=lambda r: r[0])
    xs, name = place([r[0] for r in rows])
    ys = [None if r[1] is None else number(r[1]) for r in rows]
    band = [(number(r[2]), number(r[3])) if len(r) > 3 and r[2] is not None and r[3] is not None else None for r in rows]
    every = [v for v in ys if v is not None] + [x for b in band if b for x in b]
    if not every:
        raise Trouble("Every value is empty")
    y, out, t = frame(min(every), max(every), unit)
    x = lambda v: L + (v - xs[0]) / ((xs[-1] - xs[0]) or 1) * (W - L - R)
    steps = sorted(b - a for a, b in zip(xs, xs[1:]) if b > a)
    usual = steps[len(steps) // 2] if steps else 0
    d, last, holes = "", None, 0
    for a, b in zip(xs, ys):
        if b is None:
            last = None
            continue
        jump = last is None or a - last > 2.6 * usual  # nothing was measured there, so nothing is drawn
        holes += jump and d != ""
        d += f"{'M' if jump else 'L'}{x(a):.1f} {y(b):.1f}"
        last = a
    if all(band):
        out.append(f'<path d="M{"L".join(f"{x(a):.1f} {y(b[0]):.1f}" for a, b in zip(xs, band))}L{"L".join(f"{x(a):.1f} {y(b[1]):.1f}" for a, b in reversed(list(zip(xs, band))))}Z" fill="{COLOR}" opacity="0.15"/>')
    out.append(f'<path d="{d}" fill="none" stroke="{COLOR}" stroke-width="2" stroke-linejoin="round"/>')
    out += [text(L, H - B + 16, name(xs[0]), 11), text(W - R, H - B + 16, name(xs[-1]), 11, "end")]
    said = ([f"{holes} gap(s) where nothing was measured"] if holes else []) + (["The scale doesn't start at zero"] if t[0] > 0 or t[-1] < 0 else []) + (["Band: low to high"] if all(band) else [])
    return out, said


def dots(columns, rows, unit):
    rows = [r for r in rows if r[1] is not None]
    total = len(rows)
    rows = rows[:: max(1, math.ceil(total / 3000))]
    xs, name = place([r[0] for r in rows])
    ys = [number(r[1]) for r in rows]
    y, out, t = frame(min(ys), max(ys), unit)
    lo, hi = min(xs), max(xs)
    x = lambda v: L + (v - lo) / ((hi - lo) or 1) * (W - L - R)
    out += [f'<circle cx="{x(a):.1f}" cy="{y(b):.1f}" r="{3 if len(rows) < 300 else 1.8}" fill="{COLOR}" opacity="{0.7 if len(rows) < 300 else 0.3}"/>' for a, b in zip(xs, ys)]
    out += [text(L, H - B + 16, name(lo), 11), text(W - R, H - B + 16, name(hi), 11, "end"), text((L + W - R) / 2, H - B + 16, plain(columns[0], 40), 11, "middle")]
    return out, ([f"One in {math.ceil(total / 3000)} drawn"] if total > len(rows) else []) + (["The scales don't start at zero"] if t[0] > 0 else [])


def hist(columns, rows, unit):
    v = sorted(number(r[0]) for r in rows)
    lo, hi = v[0], v[-1]
    iqr = v[int(0.75 * (len(v) - 1))] - v[int(0.25 * (len(v) - 1))]
    n = max(1, min(60, math.ceil((hi - lo) / (2 * iqr * len(v) ** (-1 / 3))))) if iqr > 0 else 20
    step = (hi - lo) / n or 1
    count = [0] * n
    for a in v:
        count[min(n - 1, int((a - lo) / step))] += 1
    y, out, _ = frame(0, max(count), "rows")
    w = (W - L - R) / n
    out += [f'<rect x="{L + i * w + 0.5:.1f}" y="{y(c):.1f}" width="{max(0.5, w - 1):.1f}" height="{y(0) - y(c):.1f}" fill="{COLOR}"/>' for i, c in enumerate(count) if c]
    out += [text(L, H - B + 16, num(lo), 11), text(W - R, H - B + 16, num(hi), 11, "end"), text((L + W - R) / 2, H - B + 16, plain(columns[0], 40), 11, "middle")]
    return out, []
