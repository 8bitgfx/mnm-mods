// The team's check: every answer the optimizer left in this project passes its independent check, and "optimal" has a proven limit. It only reads.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { judge, sha, together } from "./judge.mjs";

const here = path.dirname(fileURLToPath(import.meta.url)), started = Date.now(), MOST = 5e6;
const project = process.env.MNM_PROJECT;

/** A file inside the project, or null. A link that leads out of it doesn't count. */
function inside(name) {
  try {
    const root = fs.realpathSync(project), f = fs.realpathSync(path.resolve(root, name)), rel = path.relative(root, f);
    return rel && !rel.startsWith("..") && !path.isAbsolute(rel) && fs.statSync(f).isFile() ? f : null;
  } catch { return null; }
}
/** The checker that shares nothing with the models, on the input and plan that were kept. */
function again(e) {
  const input = e.input && inside(e.input.path), plan = e.plan && inside(e.plan.path);
  if (!input || !plan || typeof e.value !== "number" || Date.now() - started > 40000 || ["model", "written"].includes(e.kind)) return null;
  const r = spawnSync("uv", ["run", "--quiet", "--locked", "--script", path.join(here, "..", "skill", "check.py"), "verify", input, plan, `--claim=${e.value}`, "--json"], { encoding: "utf8", timeout: 15000, windowsHide: true, maxBuffer: MOST });
  try { return JSON.parse(r.stdout.trim().split("\n").at(-1)); } catch { return null; }
}
/** A Python file here that uses a solver, or null. Looks at 300 files at most. */
function uses() {
  let left = 300;
  const go = (dir, deep) => {
    let all = []; try { all = fs.readdirSync(dir, { withFileTypes: true }); } catch {}
    for (const f of all) {
      if (left <= 0) return null;
      const p = path.join(dir, f.name);
      if (f.isDirectory()) { if (deep < 3 && !/^(\.|node_modules|venv|env|site-packages|__pycache__|mnm-)/.test(f.name)) { const got = go(p, deep + 1); if (got) return got; } }
      else if (f.isFile() && f.name.endsWith(".py")) { left--; try { if (fs.statSync(p).size < 1e6 && /^\s*(?:import|from)\s+(?:ortools|highspy|cvxpy|pulp|pyomo|gurobipy)\b/m.test(fs.readFileSync(p, "utf8"))) return path.relative(project, p); } catch {} }
    }
    return null;
  };
  return go(project, 0);
}

let status;
try {
  if (!project) throw new Error("MnM didn't say which project");
  const folder = path.join(project, "mnm-evidence", "optimizer");
  let names = []; try { names = fs.readdirSync(folder).filter((f) => f.endsWith(".json")).slice(0, 60); } catch {}
  const all = names.flatMap((file) => {
    const f = inside(path.join("mnm-evidence", "optimizer", file));
    if (!f || fs.statSync(f).size > MOST) return [{ level: "bad", text: `${file} can't be read` }];
    const text = fs.readFileSync(f, "utf8"), hashes = {};
    let e = {}; try { e = JSON.parse(text) ?? {}; } catch {}
    for (const x of [...(Array.isArray(e.inputs) ? e.inputs : []), e.input, e.plan]) if (typeof x?.path === "string" && !x.outside) { const p = inside(x.path); hashes[x.path] = p && sha(fs.readFileSync(p)); }
    const now = judge({ file, text, hashes });
    if (now.level === "bad" || e.rejected) return [now];
    const redone = again(e);
    return [{ ...judge({ file, text, hashes, again: redone }), again: !!redone }];
  });
  status = together(all, all.length ? null : uses());
} catch (e) { status = { level: "bad", text: `The check of the plans couldn't run: ${String(e.message).slice(0, 120)}` }; }
console.log(JSON.stringify(status));
