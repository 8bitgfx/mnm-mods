// The mod's own folder: a log of what sandboxes and builds gave, and the demo switch. Never holds a password.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const folder = () => process.env.MNM_MOD_DATA ?? path.join(process.env.MNM_HOME ?? path.join(os.homedir(), ".mnm"), "mods-data", "docker-deck");
export const at = (...parts) => { const p = path.join(folder(), ...parts); fs.mkdirSync(path.dirname(p), { recursive: true }); return p; };
export function save(name, value) {
  const to = at(name), half = `${to}.${process.pid}.tmp`;
  fs.writeFileSync(half, typeof value === "string" ? value : JSON.stringify(value), { mode: 0o600 });
  fs.renameSync(half, to);
}
export const load = (name, or = null) => { try { return JSON.parse(fs.readFileSync(path.join(folder(), name), "utf8")) ?? or; } catch { return or; } };
/** One line for each thing that ended, written in one go, so agents working at once don't mix. */
export function note(record) {
  const file = at("runs.jsonl");
  try { if (fs.statSync(file).size > 1e6) fs.renameSync(file, `${file}.old`); } catch { /* no file yet */ }
  fs.appendFileSync(file, `${JSON.stringify({ at: Date.now(), ...record })}\n`, { mode: 0o600 });
}
export function notes(count = 40) {
  let text = "";
  try { const fd = fs.openSync(path.join(folder(), "runs.jsonl"), "r"), { size } = fs.fstatSync(fd), b = Buffer.alloc(Math.min(size, 65536)); fs.readSync(fd, b, 0, b.length, size - b.length); fs.closeSync(fd); text = b.toString("utf8"); } catch { return []; }
  return text.split("\n").map((l) => { try { return JSON.parse(l); } catch { return null; } }).filter((r) => r && typeof r.at === "number").slice(-count);
}
