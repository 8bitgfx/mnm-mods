"""The x-ray of a table for the dashboard: where in the file each column is empty, impossible or a copy. Only shares, never a value."""
import duckdb
from .common import plain
from .files import q

BANDS, MOST = 16, 40


def film(ws, t, marks=(), issues=()):
    """One entry for each column. `empty`, `wrong` and `twice` have a digit for each 16th of the file, 0 (nothing) to 9 (all of it), and are left out when there is nothing.
    `marks`: (kind, column or None for the whole row, condition)."""
    sick = {i["column"]: i["level"] for i in reversed(issues) if i.get("column") and i["level"] != "note"}
    cols = t.cols
    if len(cols) > MOST:  # those with trouble must be in the picture; the order stays
        keep = {c.name for c in sorted(cols, key=lambda c: c.name not in sick)[:MOST]}
        cols = [c for c in cols if c.name in keep]
    if not t.rows or not cols:
        return []
    size = min(BANDS, t.rows)
    kinds = {}
    for kind, column, cond in marks:
        kinds.setdefault((kind, column), []).append(f"({cond})")
    asked = [(kind, c) for (kind, c) in kinds if c is None or any(x.name == c for x in cols)]
    sums = [f"sum(({q(c.name)} IS NULL)::INT)" for c in cols] + [f"sum(CASE WHEN {' OR '.join(kinds[k])} THEN 1 ELSE 0 END)" for k in asked]
    try:
        got = ws.con.execute(f"SELECT rn * {size} // {t.rows} b, count(*), {', '.join(sums)} FROM (SELECT *, row_number() OVER () - 1 AS rn FROM {q(t.name)}) GROUP BY 1 ORDER BY 1").fetchall()
    except duckdb.Error:
        return []  # a picture less must not cost the answer
    line = lambda j: "".join(digit(r[j] or 0, r[1]) for r in got)
    out = []
    for i, c in enumerate(cols):
        e = {"name": plain(c.name, 40)}
        if c.name in sick:
            e["level"] = sick[c.name]
        lines = {"empty": line(2 + i)}
        for j, (kind, column) in enumerate(asked):
            if column in (None, c.name):
                now, old = line(2 + len(cols) + j), lines.get(kind)
                lines[kind] = now if old is None else "".join(map(max, now, old))
        out.append({**e, **{k: v for k, v in lines.items() if v.strip("0")}})
    return out


def digit(part, whole):
    """Few bad rows must still be seen, so the scale is a root and never rounds down to nothing."""
    return "0" if not part else str(max(1, round(9 * (part / whole) ** 0.5)))
