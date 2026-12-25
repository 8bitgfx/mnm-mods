// Looks in a project whether the chances in its forecast reports are in the book, with rules and the current number. Only reads.
// It stops mistakes: a chance nobody wrote down, an old number, a changed CSV. It can't stop somebody who fakes the files on purpose.
import fs from "node:fs";
import path from "node:path";
import { load, state, verify } from "../skill/lib/book.mjs";
import { folder, recheck } from "../skill/lib/evidence.mjs";
import { judgeProject } from "./judge.mjs";

const SKIP = new Set(["node_modules", ".git", "dist", "build", "vendor", "target", "venv", ".venv", "mnm-evidence", "mnm-notes"]);
function reports(root) {
  const out = [], walk = (dir, deep) => {
    let list = []; try { list = fs.readdirSync(dir, { withFileTypes: true }); } catch {}
    for (const e of list) {
      if (out.length >= 400) return;
      const f = path.join(dir, e.name);
      if (e.isDirectory()) { if (deep < 5 && !SKIP.has(e.name) && !e.name.startsWith(".")) walk(f, deep + 1); }
      else if (e.isFile() && /\.(md|markdown|txt)$/i.test(e.name)) try { if (fs.statSync(f).size < 1e6) out.push({ file: path.relative(root, f).replaceAll("\\", "/"), text: fs.readFileSync(f, "utf8") }); } catch {}
    }
  };
  walk(root, 0);
  return out;
}
let said;
try {
  const root = process.env.MNM_PROJECT;
  if (!root || !fs.statSync(root, { throwIfNoEntry: false })?.isDirectory()) said = { level: "bad", text: "MNM_PROJECT has to be the project's folder" };
  else {
    const { entries } = load(), evidence = [];
    let names = []; try { names = fs.readdirSync(folder(root)).filter((f) => f.endsWith(".json")).slice(0, 200); } catch {}
    for (const n of names) { let e = null; try { e = JSON.parse(fs.readFileSync(path.join(folder(root), n), "utf8")); } catch {} evidence.push({ name: n, e, wrong: e ? recheck(root, e) : ["it can't be read"] }); }
    said = judgeProject({ reports: reports(root), evidence, book: state(entries), check: verify(entries) });
  }
} catch (e) { said = { level: "bad", text: `The check failed: ${e.message}`.slice(0, 200) }; }
console.log(JSON.stringify(said));
