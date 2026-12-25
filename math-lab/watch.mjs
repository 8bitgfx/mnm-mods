// Reads what the agents' maths tools wrote down and sums it up. It only reads.
import path from "node:path";
import { judge } from "./judge.mjs";
import { all } from "./skill/lib/maps.mjs";
import { records, root } from "./skill/lib/store.mjs";

const look = (base) => ({ maps: all(base), bounds: records(path.join(base, "bounds")), found: records(path.join(base, "found"), 400), sequences: records(path.join(base, "sequences"), 400) });

let status;
try {
  status = judge(look(root()), Date.now());
} catch (e) { status = { level: "bad", text: `The maths lab couldn't read its records: ${e.message}`.slice(0, 200) }; }
console.log(JSON.stringify(status));
