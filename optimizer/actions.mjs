// The buttons: stop what is running, clear what is finished. Works only in the mod's own data.
import fs from "node:fs";
import path from "node:path";
import { records } from "./skill/demo.mjs";

const what = process.argv[2], all = records().filter((r) => !r.record.demo), live = (r) => r.record.state === "running" && Date.now() / 1000 - (r.record.beat ?? 0) < 90;
const said = (level, text) => console.log(JSON.stringify({ level, text }));
if (what === "stop") {
  const on = all.filter(live);
  for (const r of on) fs.writeFileSync(path.join(r.dir, "stop"), "stop");
  said("ok", on.length ? `Asked ${on.length} to stop. The best plans so far are kept.` : "Nothing is running.");
} else if (what === "clear") {
  const old = all.filter((r) => !live(r));
  for (const r of old) fs.rmSync(r.dir, { recursive: true, force: true });
  said("ok", old.length ? `Removed ${old.length}.` : "Nothing to clear.");
} else said("bad", "Say stop or clear");
