"""What was looked at, tried and found, kept where the dashboard and other agents can see it."""
from pathlib import Path
from . import stats
from .common import Trouble, append_line, data_dir, now, path_key, plain, read_json, read_lines, records, seal, sha_file, short_id, write_json


def dataset_id(path):
    return short_id(path_key(path))


def save_dataset(path, file, level, issues, tables, fresh_hours=None, columns=()):
    """Registers a file, or updates it. `columns`: its x-ray (film.py). The dashboard then checks it again now and then."""
    root, key = data_dir(), dataset_id(path)
    old = read_json(root / "datasets" / f"{key}.json", {}) or {}
    write_json(root / "datasets" / f"{key}.json", {
        "id": key, "name": plain(Path(path).name, 60), "path": str(Path(path).resolve()), "sha256": file["sha256"], "bytes": file["bytes"], "mtime": file["mtime"],
        "level": level, "issues": issues[:16], "columns": list(columns), "tables": tables[:12], "added": old.get("added", now()), "looked": now(),
        "fresh_hours": fresh_hours if fresh_hours is not None else old.get("fresh_hours")})
    return key


def family(files):
    """The datasets a file goes back to. A cleaned or copied file belongs to its source, so tries on it count together."""
    root = data_dir()
    made = {r["output"]["sha256"]: r for r in records("lineage", root)}
    known = {d["sha256"]: d["id"] for d in reversed(records("datasets", root))}
    out, seen = set(), set()

    def up(sha, path):
        if sha in seen:
            return
        seen.add(sha)
        r = made.get(sha)
        if r:
            for i in r["inputs"]:
                up(i["sha256"], i["path"])
        else:
            out.add(known.get(sha) or dataset_id(path))
    for f in files:
        up(f["sha256"], f["path"])
    return "+".join(sorted(out))


def tries(fam):
    """Every different question tried on this data, and how often one was asked again after the data changed."""
    last, shas = {}, {}
    for r in read_lines(data_dir() / "ledger.jsonl"):
        if set(str(r.get("family", "")).split("+")) & set(fam.split("+")) and isinstance(r.get("p"), (int, float)):
            last[r["key"]] = r
            seen = shas.setdefault(r["key"], [])
            if r.get("sha") not in [s for s, _ in seen]:
                seen.append((r.get("sha"), r.get("n")))
    return last, shas


def count_try(fam, sha, key, p, record, save=True):
    """Writes a try in the ledger and says what p is worth after all tries: Holm (any false alarm) and BH (share of false ones)."""
    if save:
        append_line(data_dir() / "ledger.jsonl", {"id": short_id(f"{key}{sha}{now()}"), "at": now(), "family": fam, "sha": sha, "key": key, "p": p, **record})
    last, shas = tries(fam)
    others = [r["p"] for k, r in last.items() if k != key]
    looks = [n for s, n in shas.get(key, []) if s != sha]
    extra = sum(len(v) - 1 for k, v in shas.items() if k != key) + len(looks)
    ps = [p, *others, *[1.0] * extra]  # each earlier look at a growing dataset was a try as well
    return {"tries": len(ps), "holm": float(stats.holm(ps)[0]), "bh": float(stats.bh(ps)[0]), "looks": len(looks) + 1, "grew": [n for n in looks if n]}


def add_evidence(project, record):
    """The proof the team's check reads. Paths inside the project are kept relative, so it works in another copy of it."""
    base, home = Path(project).resolve(), Path.home()
    if not base.is_dir():
        raise Trouble(f"No such project folder: {project}")

    def name(path):  # inside the project relative; elsewhere from the home folder, so no user name gets into a repo
        p = Path(path).resolve()
        return p.relative_to(base).as_posix() if p.is_relative_to(base) else "~/" + p.relative_to(home).as_posix() if p.is_relative_to(home) else str(p)
    known = {f["path"]: name(f["path"]) for f in record["inputs"]}
    inputs = [{"path": known[f["path"]], "sha256": f["sha256"], "bytes": f["bytes"]} for f in record["inputs"]]
    body = {**record, "inputs": inputs, "argv": [known.get(a) or (name(a) if Path(a).is_absolute() and Path(a).exists() else a) for a in record["argv"]], "made": now()}
    body["seal"] = seal(body)
    write_json(base / "mnm-evidence" / "data-detective" / f"{record['id']}.json", body)
    return body


__all__ = ["save_dataset", "family", "tries", "count_try", "add_evidence", "dataset_id", "sha_file"]
