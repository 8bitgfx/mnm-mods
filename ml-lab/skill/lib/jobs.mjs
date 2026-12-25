// The jobs that are watched: one file for each. Reads them, their logs and checkpoints, and has each judged.
import fs from "node:fs";
import path from "node:path";
import { judge } from "./jobjudge.mjs";
import { look } from "./remote.mjs";
import { alive, at, list, read, sha, write } from "./store.mjs";

const TAIL = 64 * 1024, FIRST = 2 * 1024 * 1024; // the first look reads more, so a job that is added late still has its curve
export const folder = () => at("jobs");
export const fileOf = (name) => path.join(folder(), `${sha(name).slice(0, 16)}.json`);
const time = (t) => (Number.isFinite(t) && t > 0 ? t : null), count = (n) => (Number.isInteger(n) && n > 0 ? n : null);

export function jobs() {
  return list(folder()).filter((f) => f.endsWith(".json")).slice(0, 200).flatMap((id) => {
    const file = path.join(folder(), id), s = fs.statSync(file, { throwIfNoEntry: false }), j = s?.isFile() && s.size < TAIL ? read(file) : null;
    if (typeof j?.name !== "string" || typeof j.log !== "string" || !(j.host || path.isAbsolute(j.log))) return [];
    return [{ ...j, id, file, pid: count(j.pid), total: count(j.total), quiet: count(j.quiet) ?? 15, added: time(j.added) ?? s.mtimeMs, done: time(j.done) }];
  });
}
export const find = (name) => jobs().find((j) => j.name === name) ?? null;
/** Changes a job's file. Only its own tools write it, one at a time. */
export const update = (name, values) => { const file = fileOf(name), old = read(file); if (old) write(file, { ...old, ...values }); };

export function tail(file, most = TAIL) {
  let fd;
  try {
    if (!fs.statSync(file).isFile()) return null; // opening a pipe would wait for ever
    fd = fs.openSync(file, "r");
    const { size, mtimeMs } = fs.fstatSync(fd), bytes = Buffer.alloc(Math.min(size, most)), n = fs.readSync(fd, bytes, 0, bytes.length, size - bytes.length);
    return { text: bytes.toString("utf8", 0, n), cut: size > most, changed: mtimeMs, size };
  } catch { return null; } finally { if (fd !== undefined) fs.closeSync(fd); }
}
/** The newest file in the checkpoint folder, or that one file. Only looks at times. */
function newest(where) {
  let best = 0, seen = 0;
  const walk = (p, deep) => {
    const s = fs.statSync(p, { throwIfNoEntry: false });
    if (s?.isFile()) best = Math.max(best, s.mtimeMs);
    else if (s && deep < 3) for (const f of list(p)) if (seen++ < 2000) walk(path.join(p, f), deep + 1);
  };
  walk(where, 0);
  return { at: best || null };
}

/** Every job judged. `before`: what was known of each at the last look. Returns the answers and what to remember. */
export async function lookAll(before = {}, now = Date.now()) {
  const known = {}, all = [];
  let far = 0;
  await Promise.all(jobs().map(async (job) => {
    const key = `${job.id} ${job.added}`, over = job.done || Number.isInteger(job.exit);
    const got = job.host ? (over || far++ >= 6 ? { log: null, alive: null } : await look(job).catch(() => ({ log: null, alive: null }))) : { log: tail(job.log, before[key] ? TAIL : FIRST), alive: alive(job.pid) };
    const said = judge({ job, ...got, ckpt: job.ckpt && !job.host ? newest(job.ckpt) : null, known: before[key], now });
    if (said.drop) { fs.rmSync(job.file, { force: true }); return; }
    known[key] = said.known;
    // What the wrapper wrote down about its own jobs.
    const hours = ((job.ended ?? (over ? job.done : now)) - (job.started ?? job.added)) / 3600000;
    Object.assign(said.data, { peak: job.peak ?? null, hours: Math.round(Math.max(0, hours) * 1000) / 1000, usd: job.usd ?? (job.usdPerHour ? Math.round(job.usdPerHour * Math.max(0, hours) * 100) / 100 : null), host: job.host ?? null, exp: job.exp ?? null, seed: job.seed ?? null, pod: job.pod ?? null });
    all.push(said);
  }));
  return { known, all: all.sort((a, b) => (a.data.name < b.data.name ? -1 : 1)) };
}
