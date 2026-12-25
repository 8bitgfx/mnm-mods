// Reads the problems the optimizer saved and says how they stand. It only looks.
import { together } from "./judge.mjs";
import { records } from "./skill/demo.mjs";

let status;
try { status = together(records().map((r) => r.record), Date.now() / 1000); }
catch (e) { status = { level: "bad", text: `Optimizer couldn't look: ${String(e.message).slice(0, 120)}` }; }
console.log(JSON.stringify(status));
