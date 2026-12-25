// Reads what the agents' maths tools wrote down and sums it up. It only reads.
import fs from "node:fs";
import path from "node:path";
import { judge } from "./judge.mjs";
import { all } from "./skill/lib/maps.mjs";
import { records, root } from "./skill/lib/store.mjs";

const lines = (file) => {
  let fd;
  try {
    fd = fs.openSync(file, "r");
    const { size } = fs.fstatSync(fd), bytes = Buffer.alloc(Math.min(size, 64 * 1024)), n = fs.readSync(fd, bytes, 0, bytes.length, size - bytes.length);
    return bytes.toString("utf8", 0, n).split("\n").flatMap((l) => { try { const v = JSON.parse(l); return v && typeof v === "object" ? [v] : []; } catch { return []; } });
  } catch { return []; } finally { if (fd !== undefined) fs.closeSync(fd); }
};
const look = (base) => ({ maps: all(base), bounds: records(path.join(base, "bounds")), found: records(path.join(base, "found"), 400), sequences: records(path.join(base, "sequences"), 400), activity: lines(path.join(base, "activity.jsonl")) });

let status;
try {
  const base = root(), example = path.join(base, "demo"), now = Date.now();
  status = judge(look(base), now);
  if (fs.existsSync(path.join(example, "maps"))) status = judge({ ...look(example), demo: true, real: status }, now);
} catch (e) { status = { level: "bad", text: `The maths lab couldn't read its records: ${e.message}`.slice(0, 200) }; }
console.log(JSON.stringify(status));
