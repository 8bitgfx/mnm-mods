// Example problems for the panel. node demo.mjs load | remove. They are marked as demo and kept apart from real ones.
// Also where the saved problems are read, for the watch and the buttons.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const folder = () => path.join(process.env.MNM_MOD_DATA || path.join(process.env.MNM_HOME || path.join(os.homedir(), ".mnm"), "mods-data", "optimizer"), "problems");
const read = (file) => { try { return fs.statSync(file).size < 3e6 ? JSON.parse(fs.readFileSync(file, "utf8")) : null; } catch { return null; } };

/** Every saved problem: { dir, record }. Links are left alone. */
export function records() {
  let all = [];
  try { all = fs.readdirSync(folder(), { withFileTypes: true }).filter((d) => d.isDirectory()).slice(0, 500); } catch {}
  return all.flatMap((d) => { const dir = path.join(folder(), d.name), record = read(path.join(dir, "record.json")); return record && typeof record === "object" && !Array.isArray(record) ? [{ dir, record }] : []; });
}
const put = (file, obj) => { const t = `${file}.${process.pid}.tmp`; fs.writeFileSync(t, JSON.stringify(obj)); fs.renameSync(t, file); };

function load() {
  const demo = JSON.parse(fs.readFileSync(path.join(here, "demo.json"), "utf8")), now = Date.now() / 1000;
  let kept = 0;
  for (const { record: r, input, plan } of demo) {
    const dir = path.join(folder(), r.id), long = (r.ended ?? r.beat) - r.started, end = now - (r.ago ?? 0);
    if (fs.existsSync(dir) && read(path.join(dir, "record.json"))?.demo !== true) { kept++; continue; } // somebody's own problem has this name
    fs.mkdirSync(dir, { recursive: true });
    put(path.join(dir, "input.json"), input);
    if (plan) put(path.join(dir, "plan.json"), plan);
    put(path.join(dir, "record.json"), { ...r, demo: true, pid: 0, started: end - long, beat: end, ...(r.ended ? { ended: end } : {}) });
  }
  return `Loaded ${demo.length - kept} example problems.${kept ? ` ${kept} left out: a problem of yours has that name.` : ""} Press "Remove the demo" when you have seen them.`;
}
function remove() {
  const all = records().filter((r) => r.record.demo === true && path.basename(r.dir).startsWith("demo-"));
  for (const r of all) fs.rmSync(r.dir, { recursive: true, force: true });
  return all.length ? `Removed ${all.length} example problems.` : "There is no demo.";
}

if (process.argv[1] && pathToFileURL(fs.realpathSync(process.argv[1])).href === pathToFileURL(fs.realpathSync(fileURLToPath(import.meta.url))).href) {
  const what = process.argv[2];
  if (what !== "load" && what !== "remove") { console.log("node demo.mjs load    example problems for the panel\nnode demo.mjs remove  take them away again"); process.exitCode = what === "--help" ? 0 : 2; }
  else try { console.log(JSON.stringify({ level: "ok", text: what === "load" ? load() : remove() })); } catch (e) { console.log(JSON.stringify({ level: "bad", text: `That didn't work: ${String(e.message).slice(0, 120)}` })); process.exitCode = 1; }
}
