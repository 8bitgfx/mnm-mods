// Runs the clean-up of one tool: node clean.mjs npm|uv|pip. The tool removes what it can download or make again; this script deletes nothing.
import fs from "node:fs";
import { size } from "./judge.mjs";
import { read, write } from "./store.mjs";
import { ask, found, TOOLS, whereIs } from "./tools.mjs";

const LIMIT = 95000;
const id = process.argv[2], tool = Object.hasOwn(TOOLS, id ?? "") ? TOOLS[id] : null, name = tool && found(tool);
const free = (dir) => { try { const s = fs.statfsSync(dir); return s.bavail * s.bsize; } catch { return null; } };

async function clean() {
  if (!tool) return { level: "bad", text: "Say which one: npm, uv or pip" };
  if (!name) return { level: "warn", text: `There is no ${id} command on this computer, so nothing was removed.` };
  const dir = await whereIs(tool), by = `"${name} ${tool.clean}"`;
  if (!dir || !fs.existsSync(dir)) return { level: "ok", text: dir ? `${id} has no cache here, so there was nothing to remove.` : `${id} doesn't say where its cache is, so nothing was removed.` };
  const disk = fs.realpathSync(dir).replace(/([\\/])[^\\/]+$/, "$1"), before = free(disk); // the folder above it, which is still there afterwards
  const { ok, late, all } = await ask(`${name} ${tool.clean}`, LIMIT), after = free(disk);
  const state = read();
  if (state.sizes) { delete state.sizes[id]; write(state); } // the next look measures it again
  if (late) return { level: "bad", text: `${by} took over ${LIMIT / 1000} seconds. It may still be going, or have done a part.` };
  if (!ok && !/No matching packages/i.test(all)) return { level: "bad", text: `${by} ended with an error. Run it in a terminal to see why.` };
  const freed = before === null || after === null ? null : after - before;
  return { level: "ok", text: freed === null ? `${id} cleaned its cache. How much that freed is unknown.` : freed < 1024 ** 2 ? `${id} cleaned its cache. That freed next to nothing.` : `${id} cleaned its cache. The disk has about ${size(freed)} more room.` };
}
console.log(JSON.stringify(await clean()));
