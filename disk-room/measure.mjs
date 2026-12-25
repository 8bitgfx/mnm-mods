// How much a folder takes up on the disk, until a moment when it has to stop. Only reads.
import fs from "node:fs/promises";
import path from "node:path";

const AT_ONCE = 16, BLOCK = 512;

/** { bytes, done, exists }. Links and junctions inside are not followed, and a file with several names counts once. `done` is false when it had to stop, or could not read something. */
export async function sizeOf(dir, until, now = Date.now) {
  let root;
  try { root = await fs.realpath(dir); } catch (e) { return { bytes: 0, done: e.code === "ENOENT" || e.code === "ENOTDIR", exists: false }; } // the cache itself may have been moved with a link
  const todo = [root], twice = new Set();
  let bytes = 0, done = true;
  const gone = (e) => { if (e.code !== "ENOENT") done = false; };
  async function one(folder) {
    const inside = await fs.readdir(folder, { withFileTypes: true }).catch(gone) ?? [];
    const files = inside.filter((f) => f.isFile());
    for (const f of inside) if (f.isDirectory()) todo.push(path.join(folder, f.name));
    for (let i = 0; i < files.length; i += 200) {
      if (now() >= until) { done = false; return; }
      await Promise.all(files.slice(i, i + 200).map(async (f) => {
        const s = await fs.lstat(path.join(folder, f.name), { bigint: true }).catch(gone);
        if (!s) return;
        if (s.nlink > 1n) { const key = `${s.dev}:${s.ino}`; if (twice.has(key)) return; twice.add(key); }
        bytes += s.blocks === undefined ? Number(s.size) : Number(s.blocks) * BLOCK;
      }));
    }
  }
  while (todo.length) {
    if (now() >= until) { done = false; break; }
    await Promise.all(todo.splice(-AT_ONCE).map(one));
  }
  return { bytes, done, exists: true };
}

/** Measures the caches of `list` with one time budget. Small ones first, so a huge one can't take the time of all others; what is left of it goes to those that weren't finished. `before`: the last sizes, by id. */
export async function measureAll(list, before, budget) {
  const end = Date.now() + budget, sizes = {}, bytes = (id) => sizes[id]?.bytes ?? before[id]?.bytes ?? 0;
  for (let pass = 0, todo = list; pass < 3 && todo.length && Date.now() < end; pass++, todo = todo.filter((c) => !sizes[c.id].done)) {
    for (const [i, c] of [...todo].sort((a, b) => bytes(a.id) - bytes(b.id)).entries()) {
      const until = Date.now() + Math.max(0, end - Date.now()) / (todo.length - i), all = [];
      for (const d of new Set(c.dirs)) all.push(await sizeOf(d, until));
      const now = { bytes: all.reduce((n, s) => n + s.bytes, 0), done: all.every((s) => s.done), exists: all.some((s) => s.exists), at: Date.now() };
      if (now.done || now.bytes >= (sizes[c.id]?.bytes ?? 0)) sizes[c.id] = now;
    }
  }
  return sizes;
}
