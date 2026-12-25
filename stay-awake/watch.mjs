// The watch, and both buttons: "hold" remembers an end time, "release" forgets it. Then each looks once.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { hold } from "./awake.mjs";
import { HOURS, judge, wanted } from "./judge.mjs";

const file = path.join(process.env.MNM_MOD_DATA ?? os.tmpdir(), "until.json");
const now = Date.now(), what = process.argv[2];
const remembered = () => { try { return Number(JSON.parse(fs.readFileSync(file, "utf8")).until) || 0; } catch { return 0; } };

let status;
try {
  if (what === "hold") fs.writeFileSync(file, JSON.stringify({ until: now + HOURS * 3600000 }));
  if (what === "release") fs.rmSync(file, { force: true });
  const until = remembered(), runs = JSON.parse(process.env.MNM_RUNS || "[]").length;
  const clock = new Date(until).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const held = wanted({ runs, until, now }) ? await hold().catch((e) => ({ error: e.message })) : {};
  status = judge({ runs, until, now, clock, ...held });
} catch (e) { status = { level: "bad", text: `Stay awake failed: ${e.message}`.slice(0, 200) }; }
console.log(JSON.stringify(status));
