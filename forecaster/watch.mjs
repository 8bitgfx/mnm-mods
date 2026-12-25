// Reads the forecast book and the saved time series, and says what needs a look. Writes only what it remembers itself.
import fs from "node:fs";
import path from "node:path";
import { bookFile, dataDir, load } from "./skill/lib/book.mjs";
import { readSeries } from "./skill/lib/series.mjs";
import { judge } from "./judge.mjs";

let status;
try {
  const dir = dataDir(), file = path.join(dir, "seen.json");
  // Files that an earlier version of this mod made as an example. They were never the user's.
  for (const old of ["demo-book.jsonl", "demo-book.jsonl.tmp", "demo-series/demo.json"]) fs.rmSync(path.join(dir, old), { force: true });
  let memory = {};
  try { memory = JSON.parse(fs.readFileSync(file, "utf8")) ?? {}; } catch {}
  const said = judge({ entries: load(bookFile()).entries, series: readSeries("series"), memory, now: Date.now() });
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(`${file}.tmp`, JSON.stringify(said.memory)); fs.renameSync(`${file}.tmp`, file);
  status = said.status;
} catch (e) { status = { level: "bad", text: `The forecast book can't be read: ${e.message}`.slice(0, 200) }; }
console.log(JSON.stringify(status));
