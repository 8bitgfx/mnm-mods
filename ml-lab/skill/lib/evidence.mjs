// Evidence files that a team can check: <project>/mnm-evidence/ml-lab/<name>.json. What was judged is one string with its hash next to it.
// The hash stops mistakes, such as a number changed by hand. It doesn't stop somebody who wants to cheat: they could make a new hash.
import fs from "node:fs";
import path from "node:path";
import { hashPath } from "./record.mjs";
import { plain, sha, stop } from "./store.mjs";

/** `inputs`: paths of files the verdict depends on. Those in the project are kept as relative paths with their hash. */
export function save(project, { kind, name, verdict, ok, command, inputs = [], ...rest }) {
  const root = path.resolve(project);
  if (!fs.statSync(root, { throwIfNoEntry: false })?.isDirectory()) stop(`--evidence needs the project's folder, and ${root} isn't one`);
  const files = inputs.map((f) => ({ path: path.relative(root, path.resolve(f)).replaceAll("\\", "/"), ...hashPath(f) })).map((f) => (f.path.startsWith("..") || path.isAbsolute(f.path) ? { ...f, path: `outside/${path.basename(f.path)}` } : f));
  const body = JSON.stringify({ kind, name, verdict, ok, command: plain(command, 600), at: new Date().toISOString(), inputs: files, ...rest });
  const dir = path.join(root, "mnm-evidence", "ml-lab"), file = path.join(dir, `${kind}-${plain(name, 60).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "result"}.json`);
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(file, `${JSON.stringify({ tool: "ml-lab", body, sha256: sha(body) }, null, 2)}\n`);
  return file;
}
