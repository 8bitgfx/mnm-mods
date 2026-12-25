// "honest-backtest": each strategy file in the project needs a fresh verdict of the judge, and one that failed may not pass as good.
// Read-only. It stops mistakes and forgetting: old evidence, a strategy changed after it was judged, a number edited by hand. It does not stop
// a determined cheat: whoever can run the judge can also write a file that looks like its answer.
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const SKIP = new Set(["node_modules", ".git", ".venv", "venv", "__pycache__", "mnm-evidence", "site-packages", "dist", "build", ".codegraph"]), FILES = 6000;
const sha = (x) => createHash("sha256").update(x).digest("hex");
/** Line endings don't count, as in the judge. */
const hash = (file) => sha(Buffer.from(fs.readFileSync(file).toString("latin1").replaceAll("\r\n", "\n"), "latin1"));
/** A strategy file: signal(d, ...) at the start of a line, and it is about prices. */
const isStrategy = (text) => /^def signal\(\s*\w+/m.test(text) && /\.close\b|^PARAMS\s*=/m.test(text);

export function find(root) {
  const out = []; let seen = 0;
  const walk = (dir, deep) => {
    let all = []; try { all = fs.readdirSync(dir, { withFileTypes: true }); } catch { return; }
    for (const e of all) {
      if (seen++ > FILES) return;
      const p = path.join(dir, e.name);
      if (e.isDirectory()) { if (!SKIP.has(e.name) && deep < 8) walk(p, deep + 1); } else if (e.isFile() && e.name.endsWith(".py")) { try { if (fs.statSync(p).size < 300000 && isStrategy(fs.readFileSync(p, "utf8"))) out.push(path.relative(root, p).replaceAll("\\", "/")); } catch {} }
    }
  };
  walk(root, 0); return out;
}

export function check(root) {
  const dir = path.join(root, "mnm-evidence", "quant-desk"), strategies = find(root), bad = [], notes = [], covered = new Map();
  let files = []; try { files = fs.readdirSync(dir).filter((f) => f.endsWith(".json")).slice(0, 500); } catch {}
  if (!strategies.length && !files.length) return { level: "ok", text: "No trading strategies in this project" };
  for (const f of files) {
    let text, e; try { text = fs.readFileSync(path.join(dir, f), "utf8").replaceAll("\r\n", "\n"); e = JSON.parse(text); } catch { bad.push(`${f} can't be read; judge it again`); continue; }
    if (!/^[0-9a-f]{64}$/.test(e.seal ?? "") || sha(text.replace(/"seal": "[0-9a-f]{64}"/, '"seal": ""')) !== e.seal) { bad.push(`${f} was changed by hand; judge it again`); continue; }
    if (e.mod !== "quant-desk" || !["real", "unproven", "luck", "broken"].includes(e.verdict) || !Array.isArray(e.inputs)) { bad.push(`${f} isn't evidence of the judge`); continue; }
    const own = e.inputs[0]?.file; let fresh = !!own;
    for (const i of e.inputs) if (i.file) {
      const p = path.resolve(root, i.file);
      if (path.relative(root, p).startsWith("..") || path.isAbsolute(path.relative(root, p))) { fresh = false; bad.push(`${f} points outside the project`); break; }
      if (!fs.existsSync(p)) { fresh = false; if (i.file !== own) bad.push(`${i.file}, the data of ${own}, is gone`); break; } // a strategy that was deleted needs no verdict
      if (hash(p) !== i.sha256) { fresh = false; if (i.file !== own) bad.push(`${i.file} changed after ${own} was judged on it; judge it again`); break; }
    }
    if (fresh) covered.set(own, [...(covered.get(own) ?? []), e]);
  }
  for (const s of strategies) {
    const got = covered.get(s);
    if (!got) { bad.push(`${s} has no fresh verdict. Run: quant.py judge ${s} --data <data> --evidence <project>`); continue; }
    const last = got.sort((a, b) => (a.made < b.made ? 1 : -1))[0];
    if (last.rejected) notes.push(`${s} rejected`);
    else if (last.verdict === "luck" || last.verdict === "broken") bad.push(`${s} was judged ${last.verdict}${last.cause ? ` (${last.cause})` : ""}. Drop it: quant.py kill ${s} --why "..." --evidence <project>`);
    else notes.push(`${s} ${last.verdict === "real" ? "real edge" : "unproven, so call it that"}`);
  }
  if (bad.length) return { level: "bad", text: `${bad[0]}${bad.length > 1 ? `. And ${bad.length - 1} more` : ""}`.slice(0, 200), data: { bad: bad.slice(0, 20), notes: notes.slice(0, 20) } };
  return { level: "ok", text: `${strategies.length} judged: ${notes.join(", ")}`.slice(0, 200), data: { notes: notes.slice(0, 20) } };
}
if (process.argv[1] && import.meta.url === pathToFileURL(fs.realpathSync(process.argv[1])).href) {
  const root = process.env.MNM_PROJECT;
  let out; try { out = root && fs.existsSync(root) ? check(path.resolve(root)) : { level: "bad", text: "MNM_PROJECT doesn't name a folder" }; } catch (e) { out = { level: "bad", text: `The check failed: ${String(e.message).slice(0, 150)}` }; }
  console.log(JSON.stringify(out));
}
