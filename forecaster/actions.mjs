// The panel's buttons: load the demo, remove it, check the book.
import { bookFile, load, verify } from "./skill/lib/book.mjs";
import { loadDemo, removeDemo } from "./skill/lib/demo.mjs";
let said;
try {
  const what = process.argv[2];
  if (what === "demo") { loadDemo(Date.now()); said = { level: "ok", text: "The demo is loaded. All of it is made up, and your own book isn't touched." }; }
  else if (what === "clear") { removeDemo(); said = { level: "ok", text: "The demo is gone." }; }
  else if (what === "check") { const r = verify(load(bookFile()).entries); said = !r.count ? { level: "ok", text: "The book is still empty." } : r.ok ? { level: "ok", text: `Nothing was changed: ${r.count} entries follow each other. Last hash ${r.head.slice(0, 16)}` } : { level: "bad", text: `Altered at line ${r.problems[0].line}: ${r.problems[0].why}`.slice(0, 200) }; }
  else said = { level: "bad", text: "There is no such action" };
} catch (e) { said = { level: "bad", text: `That didn't work: ${e.message}`.slice(0, 200) }; }
console.log(JSON.stringify(said));
