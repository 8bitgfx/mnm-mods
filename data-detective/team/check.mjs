// The team's check: every reported number has unchanged data behind it and comes out again. Reads only.
import { execFile } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { hash } from "../store.mjs";
import { afar, tags, together, wrong } from "./evidence.mjs";

const start = Date.now(), project = process.env.MNM_PROJECT, done = (s) => console.log(JSON.stringify(s));
const SKIP = new Set(["node_modules", ".git", "mnm-evidence", "mnm-notes", "dist", "build", ".venv", "venv"]);

function* reports(dir, deep = 0) {
  let all = [];
  try { all = fs.readdirSync(dir, { withFileTypes: true }); } catch {}
  for (const e of all) {
    const at = path.join(dir, e.name);
    if (e.isDirectory() && deep < 5 && !SKIP.has(e.name) && !e.name.startsWith(".")) yield* reports(at, deep + 1);
    else if (e.isFile() && /\.(md|mdx|txt|html|rst|qmd|tex)$/i.test(e.name)) yield at;
  }
}
/** Works the numbers out again, with what is installed already. Null when that isn't possible here. */
const again = () => new Promise((ok) => execFile("uv", ["run", "--offline", "--locked", "--script", fileURLToPath(new URL("../skill/detective.py", import.meta.url)), "rederive", "--evidence", project, "--json", "--seconds", "18"],
  { cwd: os.tmpdir(), timeout: 32000, windowsHide: true, maxBuffer: 16e6 }, (_, out) => { try { ok(JSON.parse(out.trim().split(/\r?\n/).at(-1)).results ?? null); } catch { ok(null); } }));

try {
  if (!project || !fs.statSync(project, { throwIfNoEntry: false })?.isDirectory()) throw new Error("MNM_PROJECT isn't a folder");
  const folder = path.join(project, "mnm-evidence", "data-detective"), proofs = new Map(), faults = [], hashes = {};
  const names = fs.existsSync(folder) ? fs.readdirSync(folder).filter((f) => f.endsWith(".json")).slice(0, 300) : [];
  for (const name of names) {
    let r = null;
    try { r = JSON.parse(fs.readFileSync(path.join(folder, name), "utf8")); } catch {}
    for (const i of Array.isArray(r?.inputs) && !afar(r) ? r.inputs : []) if (typeof i?.path === "string" && !(i.path in hashes)) {
      const file = i.path.startsWith("~/") ? path.join(os.homedir(), i.path.slice(2)) : path.resolve(project, i.path);
      hashes[i.path] = !fs.statSync(file, { throwIfNoEntry: false })?.isFile() ? null : (await hash(file, start + 18000)) ?? undefined;
    }
    const fault = wrong(name, r, hashes);
    if (fault) faults.push(fault);
    if (typeof r?.id === "string") proofs.set(r.id, r);
  }
  let tagged = 0, seen = 0;
  for (const file of reports(project)) {
    if (++seen > 2000 || Date.now() - start > 24000) break;
    if (fs.statSync(file).size > 2e6) continue;
    const text = fs.readFileSync(file, "utf8");
    if (!text.includes("[dd:")) continue;
    tagged += text.match(/\[dd:[\w-]{1,40}\]/g)?.length ?? 0;
    faults.push(...tags(path.relative(project, file).replaceAll("\\", "/"), text, proofs));
  }
  let word = "their numbers could not be worked out again here (uv or its packages are missing), so only the hashes were compared";
  if (names.length && !faults.length) {
    const results = await again();
    if (results) {
      faults.push(...results.filter((r) => r.ok === false).map((r) => `"${proofs.get(r.id)?.say ?? r.id}" doesn't come out again: ${r.text}`));
      const left = results.filter((r) => r.ok === null).length;
      word = `${results.length - left} came out the same again${left ? `, ${left} took too long` : ""}`;
    }
  }
  const open = Object.values(hashes).filter((h) => h === undefined).length;
  done(together(faults, { proofs: names.length, tagged, again: open ? `${word}; ${open} file${open > 1 ? "s" : ""} too big to hash in time` : word }));
} catch (e) { done({ level: "bad", text: `The numbers couldn't be checked: ${e.message}`.slice(0, 200) }); }
