// Proof that something was really built or run: <project>/mnm-evidence/docker-deck/*.json, with the hashes of what went in.
// The seal stops mistakes and careless edits. It is no signature: who reads this file can make one, so it doesn't stop a determined cheat.
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

const sha = (b) => createHash("sha256").update(b).digest("hex");
/** Line endings don't count: git changes them between two checkouts. */
export const hashFile = (file) => { try { return sha(fs.readFileSync(file, "utf8").replace(/\r\n/g, "\n")); } catch { return null; } };
const seal = ({ seal: _, ...rest }) => sha(`docker-deck 1\n${JSON.stringify(rest, Object.keys(flat(rest)).sort())}`);
/** All names used at any depth, for JSON.stringify's list, so that the order in the file doesn't matter. */
function flat(o, into = {}) { for (const [k, v] of Object.entries(o ?? {})) { into[k] = 1; if (v && typeof v === "object") flat(v, into); } return into; }
export const folderOf = (project) => path.join(project, "mnm-evidence", "docker-deck");

export function writeEvidence(project, kind, record, files) {
  const inputs = files.map((f) => ({ path: path.relative(project, f).replaceAll("\\", "/"), sha256: hashFile(f) }));
  if (inputs.some((i) => i.path.startsWith("..") || path.isAbsolute(i.path))) throw new Error("--evidence names the project that the Dockerfile is in");
  const body = { mod: "docker-deck", kind, ...record, inputs, at: new Date().toISOString() }, dir = folderOf(project);
  const file = path.join(dir, `${kind}-${(inputs[0]?.path ?? "x").replace(/[^\w.-]+/g, "_").slice(-80)}.json`), half = `${file}.${process.pid}.tmp`;
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(half, `${JSON.stringify({ ...body, seal: seal(body) }, null, 2)}\n`);
  fs.renameSync(half, file);
  return file;
}
/** {record, bad}: bad says in words why it doesn't count. */
export function readEvidence(project) {
  let names = [];
  try { names = fs.readdirSync(folderOf(project)).filter((f) => f.endsWith(".json")).slice(0, 200); } catch { return []; }
  return names.map((f) => {
    let r;
    try { r = JSON.parse(fs.readFileSync(path.join(folderOf(project), f), "utf8")); } catch { return { file: f, record: {}, bad: "can't be read" }; }
    if (r?.mod !== "docker-deck" || !Array.isArray(r.inputs)) return { file: f, record: r ?? {}, bad: "isn't written by docker-deck" };
    if (r.seal !== seal(r)) return { file: f, record: r, bad: "was changed after it was written" };
    const stale = r.inputs.find((i) => hashFile(path.join(project, String(i.path))) !== i.sha256);
    return { file: f, record: r, bad: stale ? `is older than ${stale.path}` : r.verdict !== "pass" ? "says the build failed" : null };
  });
}
