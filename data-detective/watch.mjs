// Looks whether registered data changed, holds changed data against its contract, and says which findings still stand. Never touches a data file.
import { execFile } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { together, view } from "./judge.mjs";
import { demoRoot, json, load, look, root, save } from "./store.mjs";

const start = Date.now(), memory = path.join(root, "watch.json");
const tool = fileURLToPath(new URL("./skill/detective.py", import.meta.url));
/** Without network, so it uses what is there already or gives up at once. */
const python = (args, timeout) => new Promise((done) => execFile("uv", ["run", "--offline", "--locked", "--script", tool, ...args], { cwd: root, timeout, windowsHide: true, maxBuffer: 4e6, env: { ...process.env, MNM_MOD_DATA: root, DD_MEMORY: "1GB", DD_THREADS: "2" } }, (e) => done(e?.code ?? (e ? "failed" : 0))));

let status;
try {
  const before = json(memory) ?? {}, see = async (from, cache, until) => { const records = load(from); return { records, ...(await look(records, cache ?? {}, until)) }; };
  let mine = await see(root, before.files, start + 20000), tried = before.tried ?? {};
  // One dataset whose content is new and that has a contract is checked again each time. The rest waits for the next round.
  const due = mine.records.datasets.find((d) => { const s = mine.stats[d.path], c = mine.records.checks.find((x) => x.id === d.id); return c && s?.sha && s.sha !== c.sha256 && tried[d.id] !== s.sha && s.size < 1e9; });
  if (due) {
    const c = mine.records.checks.find((x) => x.id === due.id);
    tried = { ...tried, [due.id]: mine.stats[due.path].sha };
    await python(["contract", "check", due.path, "--contract", c.contract, "--json"], 30000);
    mine = { ...mine, records: load(root) };
  }
  const demo = await see(demoRoot, before.demo, start + 40000);
  save(memory, { files: mine.cache, demo: demo.cache, tried });
  const now = Date.now();
  status = together(view({ ...mine.records, stats: mine.stats, now }), view({ ...demo.records, stats: demo.stats, now }));
} catch (e) { status = { level: "bad", text: `Data Detective couldn't look: ${e.message}`.slice(0, 200) }; }
console.log(JSON.stringify(status));
