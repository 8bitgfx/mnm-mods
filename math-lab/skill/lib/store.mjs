// Where records live and how several agents write them at once: a temp file and a rename, one lock per map, sealed evidence. Same format as mlab.py.
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const VERSION = "1.0.0", MOD = "math-lab";
// An empty setting counts as none: as a path it would mean the folder somebody happens to work in.
export const root = () => process.env.MNM_MOD_DATA || path.join(process.env.MNM_HOME || path.join(os.homedir(), ".mnm"), "mods-data", MOD);
export const now = () => new Date().toISOString().replace(/\.\d+Z$/, "Z");
export class Problem extends Error {}

const pause = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
const held = (e) => ["EPERM", "EACCES", "EBUSY"].includes(e.code); // Windows: somebody has it open this moment

export function write(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const temp = path.join(path.dirname(file), `.${path.basename(file)}.${crypto.randomUUID().slice(0, 8)}.tmp`);
  fs.writeFileSync(temp, typeof value === "string" ? value : JSON.stringify(value));
  for (let i = 0; ; i++) {
    try { fs.renameSync(temp, file); return; } catch (e) { if (!held(e) || i > 40) { fs.rmSync(temp, { force: true }); throw e; } pause(25); }
  }
}
export function read(file, most = 8e6) {
  for (let i = 0; ; i++) {
    try {
      const s = fs.statSync(file);
      return s.isFile() && s.size <= most ? JSON.parse(fs.readFileSync(file, "utf8").replace(/^\ufeff/, "")) : null;
    } catch (e) { if (!held(e) || i > 20) return null; pause(25); }
  }
}
/** All records of a folder, the newest files first, at most so many. */
export function records(folder, most = 2000) {
  let names = [];
  try { names = fs.readdirSync(folder).filter((f) => f.endsWith(".json") && !f.startsWith(".")); } catch { return []; }
  if (names.length > most) names = names.map((f) => [f, fs.statSync(path.join(folder, f), { throwIfNoEntry: false })?.mtimeMs ?? 0]).sort((a, b) => b[1] - a[1]).slice(0, most).map(([f]) => f);
  return names.flatMap((f) => { const v = read(path.join(folder, f)); return v && typeof v === "object" ? [{ ...v, file: f }] : []; });
}
/** One line in one write, so lines of two agents don't mix. */
export function log(line, home = root()) {
  fs.mkdirSync(home, { recursive: true });
  fs.appendFileSync(path.join(home, "activity.jsonl"), `${JSON.stringify({ at: now(), ...line })}\n`);
}

/** Runs `work` while nobody else changes this folder. A lock left by a program that died is taken after 15 s. */
export function locked(folder, work) {
  fs.mkdirSync(folder, { recursive: true });
  const lock = path.join(folder, ".lock"), mine = crypto.randomUUID(), end = Date.now() + 20000;
  for (;;) {
    try { fs.mkdirSync(lock); fs.writeFileSync(path.join(lock, mine), ""); break; } catch (e) {
      if (e.code !== "EEXIST" && !held(e)) throw e;
      const s = fs.statSync(lock, { throwIfNoEntry: false });
      if (s && Date.now() - s.mtimeMs > 15000) {
        // Moving it away is one step: only one of those who wait succeeds.
        const old = path.join(folder, `.old-${mine}`);
        try { fs.renameSync(lock, old); fs.rmSync(old, { recursive: true, force: true }); } catch {}
        continue;
      }
      if (Date.now() > end) throw new Problem("somebody else has been changing this map for 20 seconds. Try again.");
      pause(15 + Math.random() * 25);
    }
  }
  try { return work(); } finally { if (fs.existsSync(path.join(lock, mine))) fs.rmSync(lock, { recursive: true, force: true }); }
}

const sorted = (v) => (Array.isArray(v) ? v.map(sorted) : v && typeof v === "object" ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, sorted(v[k])])) : v);
export const sha = (text) => crypto.createHash("sha256").update(text).digest("hex");
export const digest = (text) => sha(text.replace(/\r\n/g, "\n"));
export const seal = ({ seal: _, ...body }) => sha(JSON.stringify(sorted(body)));

/** Numbers as Python writes them too: no fractions, nothing past 2^53. */
const plain = (v) => (v === undefined ? null : typeof v === "number" ? (Number.isSafeInteger(v) ? v : String(v)) : typeof v === "bigint" ? String(v) : Array.isArray(v) ? v.map(plain) : v && typeof v === "object" ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, plain(x)])) : v);

export function evidence(tool, body, { project, by = "", record = true } = {}) {
  const e = plain({ format: 1, mod: MOD, tool, version: VERSION, inputs: [], assumes: [], covers: "", details: {}, ...body, by, at: now(), id: `${tool.split(".")[0]}-${crypto.randomUUID().replaceAll("-", "").slice(0, 10)}` });
  e.seal = seal(e);
  if (project) write(path.join(project, "mnm-evidence", MOD, `${e.id}.json`), JSON.stringify(e, null, 1));
  if (record) write(path.join(root(), "evidence", `${e.id}.json`), JSON.stringify(e, null, 1));
  return e;
}
export const okId = (id) => typeof id === "string" && /^[a-z]+-[a-z0-9]{4,20}$/.test(id);
/** Evidence by its id, from this computer or from a project; or by the path of its file. */
export function findEvidence(id, project) {
  if (okId(id)) return read(path.join(root(), "evidence", `${id}.json`)) ?? (project && read(path.join(project, "mnm-evidence", MOD, `${id}.json`))) ?? null;
  return typeof id === "string" && id.endsWith(".json") ? read(id) : null;
}
/** What the file of an input is called inside a project, never a whole path: evidence is shared. */
export function input(file) {
  const full = path.resolve(file), text = fs.readFileSync(full, "utf8").replace(/^\ufeff/, "");
  let dir = path.dirname(full);
  while (!fs.existsSync(path.join(dir, ".git")) && path.dirname(dir) !== dir) dir = path.dirname(dir);
  return { text, told: { name: path.basename(full), path: fs.existsSync(path.join(dir, ".git")) ? path.relative(dir, full).replaceAll("\\", "/") : "", sha256: digest(text) } };
}
