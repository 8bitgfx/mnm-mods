// Writes and re-checks what a project can show for a forecast. It catches mistakes and stale numbers, not a determined cheat:
// whoever can write these files can also work out a new hash.
import fs from "node:fs";
import path from "node:path";
import { canonical, sha } from "./book.mjs";

export const folder = (project) => path.join(project, "mnm-evidence", "forecaster");
/** Files are named relative to the project, so nobody's own paths end up in a repository. */
export function write(project, name, body, files = []) {
  if (!fs.statSync(project, { throwIfNoEntry: false })?.isDirectory()) throw new Error(`--evidence: ${project} is no folder`);
  const root = path.resolve(project), inputs = files.map((f) => { const rel = path.relative(root, path.resolve(f)); return { file: rel.startsWith("..") || path.isAbsolute(rel) ? path.basename(f) : rel.replaceAll("\\", "/"), outside: rel.startsWith("..") || path.isAbsolute(rel) || undefined, sha256: sha(fs.readFileSync(f)) }; });
  const e = JSON.parse(JSON.stringify({ tool: "forecaster", ...body, inputs })), to = path.join(folder(root), `${name.replace(/[^\w.-]+/g, "-").slice(0, 60)}.json`), tmp = `${to}.${process.pid}.tmp`;
  fs.mkdirSync(path.dirname(to), { recursive: true });
  fs.writeFileSync(tmp, `${JSON.stringify({ ...e, self: sha(canonical(e)) }, null, 2)}\n`);
  fs.renameSync(tmp, to);
  return to;
}
/** What is wrong with one evidence file, as sentences. */
export function recheck(project, e) {
  const { self, ...rest } = e ?? {}, out = [];
  if (e?.tool !== "forecaster" || typeof self !== "string") return ["it isn't evidence of the forecaster"];
  if (sha(canonical(rest)) !== self) out.push("it was edited after the tool wrote it. Run the tool again");
  for (const i of Array.isArray(rest.inputs) ? rest.inputs : []) {
    if (i?.outside || typeof i?.file !== "string") continue;
    const f = path.resolve(project, i.file), rel = path.relative(path.resolve(project), f);
    if (rel.startsWith("..") || path.isAbsolute(rel)) { out.push("it names a file outside the project"); continue; }
    if (!fs.existsSync(f)) out.push(`its input ${i.file.slice(0, 80)} is gone`);
    else if (sha(fs.readFileSync(f)) !== i.sha256) out.push(`its input ${i.file.slice(0, 80)} changed since. Run the tool again`);
  }
  if (rest.verdict === "fail" && !rest.rejected) out.push("its verdict is a fail. Leave the result out of the work, or mark it with --rejected and say so");
  return out;
}
