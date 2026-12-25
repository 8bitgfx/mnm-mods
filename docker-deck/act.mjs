// The buttons of the panel: node act.mjs tidy|stop. They only ever touch what MnM made, or what Docker itself calls unused.
import { size, Trouble } from "./skill/lib/docker.mjs";
import { sweep } from "./skill/lib/own.mjs";
import { tidy } from "./skill/lib/room.mjs";
import { load, save } from "./skill/lib/store.mjs";

const many = (n) => `${n} MnM ${n === 1 ? "sandbox or service" : "sandboxes and services"}`;
const ACTS = {
  async stop() { const r = await sweep({ all: true }); return r.gone ? `Stopped and removed ${many(r.gone)}. Your own containers were not touched` : "MnM had nothing running"; },
  async tidy() { const r = await tidy(), w = load("watch.json", {}); delete w.room; save("watch.json", w); if (r.trouble.length) throw new Trouble(r.trouble.join(". ")); return r.freed ? `Docker freed ${size(r.freed)}. Volumes and named images were not touched` : "There was nothing old to remove"; },
};
let out;
try { const f = Object.hasOwn(ACTS, process.argv[2] ?? "") ? ACTS[process.argv[2]] : null; out = f ? { level: "ok", text: await f() } : { level: "bad", text: `Say which one: ${Object.keys(ACTS).join(", ")}` }; }
catch (e) { out = { level: "warn", text: `${e.message}`.slice(0, 190) }; }
console.log(JSON.stringify(out));
