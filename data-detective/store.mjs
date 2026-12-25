// Reads what the tools recorded, and how the files behind it are now. Size and time first; content only when those changed.
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const root = process.env.MNM_MOD_DATA ?? path.join(process.env.MNM_HOME ?? path.join(os.homedir(), ".mnm"), "mods-data", "data-detective");
/** Earlier versions could load example data into a folder of its own, with a mark in it. It goes; anything without the mark stays. */
export function dropExample(from = root) {
  const old = path.join(from, "demo");
  try { if (fs.existsSync(path.join(old, "demo.json"))) fs.rmSync(old, { recursive: true, force: true }); } catch {} // it is read by nobody, so it can wait
}
const MOST = 500, BIG = 2e6;
export const json = (file) => { try { return fs.statSync(file).size > BIG ? null : JSON.parse(fs.readFileSync(file, "utf8").replace(/^\ufeff/, "")); } catch { return null; } };
export function save(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = `${file}.${process.pid}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(value));
  fs.renameSync(tmp, file);
}
function folder(dir) {
  let names = [];
  try { names = fs.readdirSync(dir).filter((f) => f.endsWith(".json")).slice(0, MOST); } catch {}
  return names.map((f) => json(path.join(dir, f))).filter((r) => r && typeof r === "object" && typeof r.id === "string");
}
function lines(file) {
  try {
    const size = fs.statSync(file).size, fd = fs.openSync(file, "r"), bytes = Buffer.alloc(Math.min(size, 4e6));
    fs.readSync(fd, bytes, 0, bytes.length, size - bytes.length);
    fs.closeSync(fd);
    return bytes.toString("utf8").split("\n").flatMap((l) => { try { const r = JSON.parse(l); return r && typeof r === "object" ? [r] : []; } catch { return []; } });
  } catch { return []; }
}
export const load = (from) => ({ datasets: folder(path.join(from, "datasets")), findings: folder(path.join(from, "findings")), checks: folder(path.join(from, "checks")), lineage: folder(path.join(from, "lineage")), ledger: lines(path.join(from, "ledger.jsonl")) });

export const hash = (file, until = Infinity) => new Promise((done) => {
  const h = createHash("sha256"), s = fs.createReadStream(file, { highWaterMark: 1 << 20 });
  s.on("data", (b) => { h.update(b); if (Date.now() > until) { s.destroy(); done(null); } }).on("end", () => done(h.digest("hex"))).on("error", () => done(null));
});
const within = (promise, ms) => Promise.race([promise, new Promise((done) => setTimeout(done, ms, null).unref())]); // a sleeping network drive must not hold everything up

/** The files of these records as they are now. `cache` remembers hashes from the last time. */
export async function look(records, cache, until) {
  const known = new Map(), add = (f) => { if (typeof f?.path === "string" && path.isAbsolute(f.path)) known.set(f.path, [...(known.get(f.path) ?? []), f]); };
  records.datasets.forEach(add); records.checks.forEach(add);
  for (const r of [...records.findings, ...records.lineage]) (Array.isArray(r.inputs) ? r.inputs : []).forEach(add);
  const stats = {}, next = {};
  await Promise.all([...known].slice(0, MOST).map(async ([file, was]) => {
    const s = await within(fs.promises.stat(file).catch(() => null), 5000);
    if (!s?.isFile()) { stats[file] = { gone: true }; return; }
    const mtime = Math.floor(s.mtimeMs), old = cache[file];
    const sure = was.find((w) => w.bytes === s.size && Math.abs(w.mtime - mtime) <= 1)?.sha256 ?? (old?.size === s.size && old?.mtime === mtime ? old.sha : null);
    stats[file] = { size: s.size, mtime, sha: sure };
  }));
  for (const [file, s] of Object.entries(stats)) if (!s.gone) {
    if (!s.sha && Date.now() < until) s.sha = await hash(file, until);
    // Not worked out in time: another size is certainly another file; the same size stays open and is tried again next time.
    if (s.sha) next[file] = s;
  }
  return { stats, cache: next };
}
