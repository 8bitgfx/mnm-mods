// Before work with containers counts as done: no secrets in Dockerfiles and compose files, no privileged mode or Docker socket without a written reason,
// and each changed Dockerfile was really built as it is now. Only reads. Works without Docker.
// This stops mistakes. Somebody who wants to cheat can write the evidence himself; it is no proof against that.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { isCompose, isDockerfile, readCompose } from "../skill/lib/composetext.mjs";
import { parse, secretsIn } from "../skill/lib/dockerfile.mjs";
import { onPath } from "../skill/lib/docker.mjs";
import { quiet } from "../skill/lib/safegit.mjs";
import { hashFile, readEvidence } from "../skill/lib/evidence.mjs";
import { line } from "../skill/lib/mask.mjs";

const SKIP = new Set([".git", "node_modules", ".venv", "venv", "vendor", "target", "dist", "build", "third_party", "site-packages", "mnm-evidence", "mnm-notes", ".next", ".cache"]);
/** Dockerfiles and compose files of the project; not of the packages it took in. */
export function find(root, max = 200) {
  const list = [], seen = { n: 0 }, walk = (dir, deep) => { let kids; try { kids = fs.readdirSync(dir, { withFileTypes: true }); } catch { return; } for (const k of kids) { if (list.length >= max || ++seen.n > 50000) return; if (k.isDirectory()) { if (deep < 8 && !SKIP.has(k.name)) walk(path.join(dir, k.name), deep + 1); } else if (k.isFile() && (isCompose(k.name) || isDockerfile(k.name))) list.push(path.relative(root, path.join(dir, k.name)).replaceAll("\\", "/")); } };
  walk(root, 0);
  return list;
}
const git = (root, ...args) => { try { return execFileSync(onPath("git") ?? "git", ["-C", root, ...args], { env: quiet(root), encoding: "utf8", timeout: 15000, windowsHide: true, stdio: ["ignore", "pipe", "ignore"], maxBuffer: 2e7 }); } catch { return null; } };
/** Files changed against the main branch, committed or not. null: no git, so nobody can tell. */
export function changed(root) {
  const now = git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--", ".");
  if (now === null) return null;
  const top = git(root, "rev-parse", "--show-prefix")?.trim() ?? "", set = new Set(), parts = now.split("\0");
  for (let i = 0; i < parts.length; i++) if (parts[i]) { set.add(parts[i].slice(3)); if (/^[RC]/.test(parts[i])) i++; }
  const head = git(root, "rev-parse", "HEAD")?.trim();
  for (const b of ["origin/HEAD", "origin/main", "origin/master", "main", "master"]) { const base = head && git(root, "merge-base", "HEAD", b)?.trim(); if (!base) continue; if (base !== head) for (const f of (git(root, "diff", "--name-only", "-z", `${base}..HEAD`) ?? "").split("\0")) if (f) set.add(f); break; }
  return new Set([...set].filter((f) => f.startsWith(top)).map((f) => f.slice(top.length)));
}
export function verdict(root) {
  const files = find(root), bad = [], warn = [];
  if (!files.length) return { level: "ok", text: "No Dockerfile or compose file in this project", data: { files: 0 } };
  for (const f of files) {
    const text = fs.readFileSync(path.join(root, f), "utf8").slice(0, 500000);
    if (isCompose(path.basename(f))) for (const x of readCompose(text)) bad.push(`${f}:${x.line} ${x.what}${x.id === "secret" ? ": use ${NAME} and .env" : ": remove it, or write the reason in a comment above it"}`);
    else for (const x of secretsIn(parse(text))) bad.push(`${f}:${x.line} ${x.what}`);
  }
  const diff = changed(root), proofs = readEvidence(root).filter((e) => e.record.kind === "build");
  if (!diff) warn.push("Without git nobody can tell which Dockerfiles changed");
  else for (const f of files.filter((x) => isDockerfile(path.basename(x)) && diff.has(x) && hashFile(path.join(root, x)))) {
    const own = proofs.filter((e) => e.record.inputs?.[0]?.path === f);
    if (!own.some((e) => !e.bad)) bad.push(`${f} changed, but ${own.length ? `its evidence ${own[0].bad}` : "nothing shows that it builds"}: run slim build ${path.posix.dirname(f)} --file ${f} --evidence .`);
  }
  const all = bad.map((b) => line(b, 180));
  return all.length ? { level: "bad", text: line(`${all[0]}${all.length > 1 ? ` (and ${all.length - 1} more)` : ""}`, 200), data: { problems: all.slice(0, 30), files: files.length } } : { level: "ok", text: `${files.length} container ${files.length === 1 ? "file" : "files"} in order${warn.length ? `. ${warn[0]}` : ""}`, data: { files: files.length } };
}
if (import.meta.main ?? process.argv[1]?.endsWith("check.mjs")) {
  const root = process.env.MNM_PROJECT;
  console.log(JSON.stringify(!root || !fs.existsSync(root) ? { level: "bad", text: "MNM_PROJECT doesn't name a folder" } : verdict(root)));
}
