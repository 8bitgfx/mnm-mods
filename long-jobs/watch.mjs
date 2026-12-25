// Looks at the end of each job's log and whether its process is there. Writes only in its own data folder and never touches a job or its log.
import fs from "node:fs";
import path from "node:path";
import { judge, together } from "./judge.mjs";

const TAIL = 64 * 1024;
const data = process.env.MNM_MOD_DATA, folder = data && path.join(data, "jobs"), memory = data && path.join(data, "known.json");
const read = (file) => { try { return JSON.parse(fs.readFileSync(file, "utf8").replace(/^\ufeff/, "")); } catch { return null; } };
const time = (t) => (Number.isFinite(t) && t > 0 ? t : null), count = (n) => (Number.isInteger(n) && n > 0 ? n : null);

function jobs() {
  let names = [];
  try { names = fs.readdirSync(folder).filter((f) => f.endsWith(".json")).slice(0, 200); } catch {}
  return names.flatMap((id) => {
    const file = path.join(folder, id), s = fs.statSync(file, { throwIfNoEntry: false }), j = s?.isFile() && s.size < TAIL ? read(file) : null;
    if (typeof j?.name !== "string" || typeof j.log !== "string" || !path.isAbsolute(j.log)) return [];
    return [{ id, file, name: j.name, log: j.log, pid: count(j.pid), total: count(j.total), quiet: count(j.quiet) ?? 15, added: time(j.added) ?? s.mtimeMs, done: time(j.done) }];
  });
}
function tail(file) {
  let fd;
  try {
    if (!fs.statSync(file).isFile()) return null; // opening a pipe would wait for ever
    fd = fs.openSync(file, "r");
    const { size, mtimeMs } = fs.fstatSync(fd), bytes = Buffer.alloc(Math.min(size, TAIL)), n = fs.readSync(fd, bytes, 0, bytes.length, size - bytes.length);
    return { text: bytes.toString("utf8", 0, n), cut: size > TAIL, changed: mtimeMs, size };
  } catch { return null; } finally { if (fd !== undefined) fs.closeSync(fd); }
}
const alive = (pid) => { if (!pid) return null; try { process.kill(pid, 0); return true; } catch (e) { return e.code !== "ESRCH"; } }; // signal 0 only asks

let status;
if (!data) status = { level: "bad", text: "MnM didn't say where this mod keeps its jobs" };
else try {
  const before = read(memory) ?? {}, known = {}, all = [], now = Date.now();
  for (const job of jobs()) {
    const key = `${job.id} ${job.added}`, said = judge({ job, log: tail(job.log), alive: alive(job.pid), known: before[key], now });
    if (said.drop) { fs.rmSync(job.file, { force: true }); continue; }
    known[key] = said.known;
    all.push(said);
  }
  fs.writeFileSync(`${memory}.tmp`, JSON.stringify(known));
  fs.renameSync(`${memory}.tmp`, memory);
  status = together(all);
} catch (e) { status = { level: "bad", text: `Long jobs couldn't look: ${e.message}` }; }
console.log(JSON.stringify(status));
