// Looks at Docker once and says how it is. It changes one thing only: MnM's own sandboxes and services whose time is up are removed. It doesn't start Docker.
import fs from "node:fs";
import path from "node:path";
import { asleep, explain, judge } from "./judge.mjs";
import { look } from "./skill/lib/look.mjs";
import { line } from "./skill/lib/mask.mjs";
import { isOwn, sweep } from "./skill/lib/own.mjs";
import { folder, load, save } from "./skill/lib/store.mjs";
import { why } from "./skill/lib/why.mjs";

const now = Date.now(), memory = load("watch.json", {});
fs.rmSync(path.join(folder(), "demo.json"), { force: true }); // the example of 1.0
const r = await look(memory.room, now);
let status;
if (r.seen) {
  // sweep() asks Docker again and checks every mark itself, so nothing goes that isn't MnM's and past its time.
  if (r.seen.ps.some((p) => isOwn(p.name, p.deck) && Number(p.expires) > 0 && Number(p.expires) * 1000 < now)) {
    const names = await sweep().then((s) => s.names, () => []);
    r.seen.ps = r.seen.ps.filter((p) => !names.includes(p.name));
  }
  const a = judge({ seen: r.seen, memory, now });
  const causes = await explain(a.status.data.problems, memory.why, now, (name) => why(name, { exec: false }));
  save("watch.json", { ...a.memory, why: causes, room: r.room });
  status = a.status;
} else status = r.off ? asleep(r.off) : { level: "warn", text: `Docker gives an error: ${line(r.error, 150)}`, data: { engine: "off" } };
process.stdout.write(`${JSON.stringify(status)}\n`, () => process.exit());
