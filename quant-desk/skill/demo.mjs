#!/usr/bin/env node
// Fills the panel with an example, or takes it away. It lives in a folder of its own, so it never touches a real record.
// demo/records.json was made by the real tools on made-up prices; its times are moved so that it ends now.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { home, read, write } from "./store.mjs";

const cmd = process.argv[2], root = path.join(home(), "demo"), done = (text) => console.log(JSON.stringify({ level: "ok", text }));
/** Only a folder with nothing in it but the example is removed: the data folder can be set to any place. */
const clear = (from) => {
  const mine = new Set(["demo.json", ...Object.keys(from?.files ?? {}).map((f) => f.split("/")[0])]); let names = [];
  try { names = fs.readdirSync(root); } catch {}
  const other = names.find((n) => !mine.has(n) && !/\.tmp$/.test(n));
  if (other) { console.log(JSON.stringify({ level: "bad", text: `The demo's folder has something else in it (${other}), so it stays`.slice(0, 200) })); process.exit(1); }
  fs.rmSync(root, { recursive: true, force: true });
};
const from = cmd && read(path.join(path.dirname(fileURLToPath(import.meta.url)), "demo", "records.json"));
if (cmd === "load") {
  if (!from) { console.log(JSON.stringify({ level: "bad", text: "The demo's file is missing" })); process.exit(1); }
  const days = Math.floor((Date.now() - Date.parse(from.made)) / 86400000), move = (t) => new Date(Date.parse(t) + days * 86400000).toISOString();
  const shift = (text) => text.replace(/\b\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z/g, (t) => move(t).replace(".000Z", "Z")).replace(/("day": ?")(\d{4}-\d\d-\d\d)/g, (_, a, d) => a + move(`${d}T00:00:00Z`).slice(0, 10)).replace(/("at": ?)(\d{13})\b/g, (_, a, t) => a + (Number(t) + days * 86400000));
  clear(from);
  for (const [name, value] of Object.entries(from.files)) if (/^[a-z0-9/_.-]+$/i.test(name) && !name.includes("..")) write(path.join(root, name), shift(typeof value === "string" ? value : JSON.stringify(value)));
  write(path.join(root, "demo.json"), { demo: true, now: Date.parse(move(from.made)) }); // the demo's clock stands still, so it doesn't grow stale
  done("The demo is in. Everything in it is made up");
} else if (cmd === "remove") { clear(from); done("The demo is gone. Your own records were never touched"); }
else { console.log("node demo.mjs load | remove\nShows an example in the panel. Made-up data, kept apart from yours."); process.exitCode = cmd && !/^-?-h/.test(cmd) ? 2 : 0; }
