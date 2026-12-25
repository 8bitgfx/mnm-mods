// Where the optimizer keeps its problems, read for the watch and the Stop button.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const folder = () => path.join(process.env.MNM_MOD_DATA || path.join(process.env.MNM_HOME || path.join(os.homedir(), ".mnm"), "mods-data", "optimizer"), "problems");
const read = (file) => { try { return fs.statSync(file).size < 3e6 ? JSON.parse(fs.readFileSync(file, "utf8")) : null; } catch { return null; } };

/** Every saved problem: { dir, record }. Links are left alone, and so are the made-up ones that version 1.0 could load. */
export function records() {
  let all = [];
  try { all = fs.readdirSync(folder(), { withFileTypes: true }).filter((d) => d.isDirectory()).slice(0, 500); } catch {}
  return all.flatMap((d) => { const dir = path.join(folder(), d.name), record = read(path.join(dir, "record.json")); return record && typeof record === "object" && !Array.isArray(record) && record.demo !== true ? [{ dir, record }] : []; });
}
