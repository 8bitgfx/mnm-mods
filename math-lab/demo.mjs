// The two buttons: puts the example on the dashboard, or takes it away.
import { demo, removeDemo } from "./skill/lib/demo.mjs";
const off = process.argv[2] === "remove";
if (off) removeDemo(); else demo();
console.log(JSON.stringify({ level: "ok", text: off ? "The example is gone. Your own records were not touched." : "The example is on the dashboard, marked as one." }));
