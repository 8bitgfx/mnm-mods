"""Writes evidence files from Python, in the same format and with the same hashes as lib/evidence.mjs and lib/record.mjs."""
import hashlib, json, os, re, time

FULL, PART = 512 * 1024 * 1024, 4 * 1024 * 1024


def _file(path, h):
    size = os.path.getsize(path)
    h.update(str(size).encode())
    with open(path, "rb") as f:
        if size <= FULL:
            while piece := f.read(PART):
                h.update(piece)
            return True
        for start in (0, size // 2, size - PART):
            f.seek(start)
            h.update(f.read(PART))
        return False


def hash_path(path, most_files=20000, most_bytes=4e9):
    h = hashlib.sha256()
    if os.path.isfile(path):
        return {"hash": (_file(path, h), h.hexdigest())[1], "how": "full" if os.path.getsize(path) <= FULL else "parts"}
    files = []

    def walk(folder):
        for e in sorted(os.scandir(folder), key=lambda e: e.name):
            if len(files) > most_files:
                return
            if e.is_dir(follow_symlinks=False):
                if e.name not in (".git", "__pycache__"):
                    walk(e.path)
            elif e.is_file(follow_symlinks=False):
                files.append((e.path, e.stat().st_size))
    walk(path)
    names, whole = len(files) > most_files or sum(s for _, s in files) > most_bytes, True
    for f, size in files:
        h.update(f"{os.path.relpath(f, path).replace(os.sep, '/')}\0{size}\0".encode())
        if not names:
            whole = _file(f, h) and whole
    return {"hash": h.hexdigest(), "how": "names" if names else "full" if whole else "parts"}


def save(project, kind, name, verdict, ok, command, inputs=(), **more):
    root = os.path.abspath(project)
    if not os.path.isdir(root):
        raise SystemExit(f"--evidence needs the project's folder, and {root} isn't one")
    files = []
    for f in inputs:
        try:
            rel = os.path.relpath(os.path.abspath(f), root).replace(os.sep, "/")
        except ValueError:  # another drive
            rel = ".."
        files.append({"path": f"outside/{os.path.basename(f)}" if rel.startswith("..") else rel, **hash_path(f)})
    body = json.dumps({"kind": kind, "name": name, "verdict": verdict, "ok": ok, "command": command[:600], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "inputs": files, **more})
    folder = os.path.join(root, "mnm-evidence", "ml-lab")
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, f"{kind}-{re.sub(r'[^a-z0-9]+', '-', name[:60].lower()).strip('-') or 'result'}.json")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"tool": "ml-lab", "body": body, "sha256": hashlib.sha256(body.encode()).hexdigest()}, f, indent=2)
    return out
