// Looks at Docker once and says how it is. Only looks: it starts, stops and removes nothing, and doesn't start Docker either.
import { asleep, judge, runsShown } from "./judge.mjs";
import { demoLook, demoOn } from "./skill/lib/demo.mjs";
import { line } from "./skill/lib/mask.mjs";
import { look } from "./skill/lib/look.mjs";
import { load, save } from "./skill/lib/store.mjs";

const now = Date.now();
let status;
if (demoOn(now)) {
  const { seen, memory } = demoLook(now);
  seen.runs = runsShown(seen.notes, now);
  const s = judge({ seen, memory, now }).status;
  status = { level: "ok", text: "Example data, not your containers. Press \"Remove the demo\" to go back", data: { ...s.data, demo: true, demoLevel: s.level, demoText: s.text } }; // the example must not alarm anybody
} else {
  const memory = load("watch.json", {}), r = await look(memory.df, now);
  if (r.seen) {
    r.seen.runs = runsShown(r.seen.notes, now);
    const a = judge({ seen: r.seen, memory, now });
    save("watch.json", { ...a.memory, df: r.df });
    status = a.status;
  } else status = r.off ? asleep(r.off) : { level: "warn", text: `Docker gives an error: ${line(r.error, 150)}`, data: { engine: "off" } };
}
process.stdout.write(`${JSON.stringify(status)}\n`, () => process.exit());
