// The one button: stop what is running. It only leaves a note beside each running solve, which then ends and keeps its best plan.
import fs from "node:fs";
import path from "node:path";
import { records } from "./records.mjs";

const said = (level, text) => console.log(JSON.stringify({ level, text }));
if (process.argv[2] === "stop") {
  const on = records().filter((r) => r.record.state === "running" && Date.now() / 1000 - (r.record.beat ?? 0) < 90);
  for (const r of on) fs.writeFileSync(path.join(r.dir, "stop"), "stop");
  said("ok", on.length ? `Asked ${on.length} to stop. The best plans so far are kept.` : "Nothing is running.");
} else said("bad", "Say stop");
