// The panel's buttons: load or remove the demo, and work every number out again.
import { execFile } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { demoRoot, root, save } from "./store.mjs";

const here = (p) => fileURLToPath(new URL(p, import.meta.url)), out = (level, text, data) => console.log(JSON.stringify({ level, text: text.slice(0, 200), ...(data && { data }) }));

function undemo() {
  if (fs.existsSync(demoRoot) && !fs.existsSync(path.join(demoRoot, "demo.json"))) throw new Error("that folder has no mark of the demo, so it stays");
  fs.rmSync(demoRoot, { recursive: true, force: true });
}
/** The same as `detective.py demo load`, without Python, so it works before anything is installed. */
function demo() {
  undemo();
  const files = path.join(demoRoot, "files"), now = Date.now();
  fs.mkdirSync(files, { recursive: true });
  save(path.join(demoRoot, "demo.json"), { demo: true });
  for (const f of fs.readdirSync(here("./skill/demo/files"))) fs.copyFileSync(path.join(here("./skill/demo/files"), f), path.join(files, f));
  const place = JSON.stringify(files + path.sep).slice(1, -1), book = JSON.parse(fs.readFileSync(here("./skill/demo/records.json"), "utf8").replaceAll("<demo>/", () => place));
  const ledger = [];
  for (const { kind, record } of book) {
    for (const k of ["at", "added", "looked"]) if (k in record) record[k] += now;
    if ("mtime" in record && fs.existsSync(record.path)) record.mtime = Math.floor(fs.statSync(record.path).mtimeMs);
    if (kind === "ledger") ledger.push(JSON.stringify(record));
    else save(path.join(demoRoot, kind, `${path.basename(record.id)}.json`), record);
  }
  fs.writeFileSync(path.join(demoRoot, "ledger.jsonl"), `${ledger.join("\n")}\n`);
}
const rederive = () => new Promise((done) => execFile("uv", ["run", "--locked", "--script", here("./skill/detective.py"), "rederive", "--json", "--seconds", "80"], { cwd: root, timeout: 110000, windowsHide: true, maxBuffer: 16e6, env: { ...process.env, MNM_MOD_DATA: root } }, (e, text) => {
  const said = (() => { try { return JSON.parse(text.trim().split(/\r?\n/).at(-1)); } catch { return null; } })();
  if (said?.verdict) out(said.level, `${said.verdict}.`);
  else out("bad", `It could not run: ${said?.error ?? (e?.code === "ENOENT" ? "uv is not on this computer" : String(e?.message ?? "no answer").split("\n").at(-1))}`);
  done();
}));

try {
  fs.mkdirSync(root, { recursive: true });
  const what = process.argv[2];
  if (what === "demo") { demo(); out("ok", "The demo is loaded. It is marked, and apart from your own data."); }
  else if (what === "undemo") { undemo(); out("ok", "The demo is gone. Your own records are as they were."); }
  else if (what === "rederive") await rederive();
  else out("bad", "Say demo, undemo or rederive");
} catch (e) { out("bad", `It didn't work: ${e.message}`); }
