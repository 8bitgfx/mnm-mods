// The mod's own folder: sizes of earlier builds and what the watch remembers. Never holds a password.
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
