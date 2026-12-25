// What a run was made of: code, config, data and environment. So a result can be made again, and a changed input is noticed.
import { execFile } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { quiet } from "./safegit.mjs";
import { plain, program, sha } from "./store.mjs";

const run = (file, args, cwd, timeout = 20000, env = process.env) => new Promise((ok) => execFile(file, args, { cwd, timeout, env, windowsHide: true, maxBuffer: 32e6 }, (e, out) => ok(e ? null : out)));

/** The commit, and what differs from it. Null outside of git. */
export async function git(cwd) {
  const env = quiet(cwd), git = (...args) => run(program("git"), args, cwd, 20000, env), commit = (await git("rev-parse", "HEAD"))?.trim();
  if (!commit) return null;
  const [branch, diff, status] = await Promise.all([git("rev-parse", "--abbrev-ref", "HEAD"), git("diff", "HEAD", "--no-ext-diff", "--no-textconv"), git("status", "--porcelain", "--untracked-files=normal")]);
  const changes = (status ?? "").split("\n").filter(Boolean);
  return { info: { commit, branch: plain(branch, 80), dirty: !!diff, untracked: changes.filter((l) => l.startsWith("??")).length, ...(diff && { diff: sha(diff).slice(0, 16) }) }, diff: diff && diff.length < 1e6 ? diff : null };
}

const FULL = 512 * 1024 * 1024, PART = 4 * 1024 * 1024;
/** The hash of a file. A very big one by its size and three pieces, and that is said. */
function hashFile(file, hash) {
  const fd = fs.openSync(file, "r");
  try {
    const { size } = fs.fstatSync(fd), buffer = Buffer.alloc(PART), whole = size <= FULL;
    hash.update(String(size));
    const piece = (from) => { const n = fs.readSync(fd, buffer, 0, PART, from); hash.update(buffer.subarray(0, n)); return n; };
    if (whole) for (let pos = 0, n; (n = piece(pos)) > 0; pos += n);
    else for (const from of [0, Math.floor(size / 2), size - PART]) piece(from);
    return whole;
  } finally { fs.closeSync(fd); }
}
/** The hash of a file or of everything in a folder. `how`: "full", "parts" for big files, "names" when a folder has too much to read. */
export function hashPath(target, limits = { files: 20000, bytes: 4e9 }) {
  const s = fs.statSync(target, { throwIfNoEntry: false });
  if (!s) return null;
  const hash = crypto.createHash("sha256");
  if (s.isFile()) return { hash: [hashFile(target, hash), hash.digest("hex")][1], how: s.size <= FULL ? "full" : "parts", files: 1, bytes: s.size };
  const all = [];
  const walk = (dir) => { for (const e of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => (a.name < b.name ? -1 : 1))) { if (all.length > limits.files) return; const f = path.join(dir, e.name); if (e.isDirectory()) { if (e.name !== ".git" && e.name !== "__pycache__") walk(f); } else if (e.isFile()) all.push([f, fs.statSync(f).size]); } };
  walk(target);
  const bytes = all.reduce((n, [, b]) => n + b, 0), names = all.length > limits.files || bytes > limits.bytes;
  let whole = true;
  for (const [f, size] of all) { hash.update(`${path.relative(target, f).replaceAll("\\", "/")}\0${size}\0`); if (!names) whole = hashFile(f, hash) && whole; }
  return { hash: hash.digest("hex"), how: names ? "names" : whole ? "full" : "parts", files: all.length, bytes };
}

const PROBE = "import sys,json,platform\nfrom importlib import metadata as m\np=sorted((d.metadata['Name'] or '?')+'=='+d.version for d in m.distributions())\nprint(json.dumps({'python':platform.python_version(),'os':platform.platform(),'packages':p}))";
const MAIN = /^(torch|torchvision|numpy|transformers|datasets|peft|accelerate|lightning|pytorch-lightning|jax|tensorflow|keras|timm|scikit-learn|xgboost|lightgbm)==/i;
/** Python's version and packages, asked from the very Python that the command uses. Null for other commands. */
export async function environment(command, cwd) {
  const exe = command[0], name = path.basename(exe).toLowerCase();
  if (!/^(python|py)[\d.]*(\.exe)?$/.test(name)) return null;
  const text = await run(exe, ["-c", PROBE], cwd, 30000);
  try { const e = JSON.parse(text.trim().split("\n").at(-1)); return { python: e.python, os: e.os, main: e.packages.filter((p) => MAIN.test(p)), count: e.packages.length, hash: sha(e.packages.join("\n")).slice(0, 16), packages: e.packages }; } catch { return null; }
}

const SECRET = /(?:token|secret|passw|api[-_]?key|credential|auth)/i, LOOKS = /^(?:sk-|hf_|rpa_|ghp_|github_pat_|AKIA|xox[bp]-)/;
/** The command without anything that looks like a secret, for the records. */
export const hidden = (command) => command.map((c, i) => (LOOKS.test(c) || (SECRET.test(command[i - 1] ?? "") && /^--?/.test(command[i - 1]) && !command[i - 1].includes("=")) ? "***" : /^[^=\s]+=/.test(c) && SECRET.test(c.split("=")[0]) ? `${c.split("=")[0]}=***` : c));
