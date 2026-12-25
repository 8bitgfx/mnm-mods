// Whether evidence still stands: its seal, the files it was made from, and the work itself done again. The first two are what the team's check does too.
// This stops mistakes: old evidence, edited evidence, a claim without any. Somebody who wants to cheat can write a file with a fitting seal; running it again is what finds that.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { digest, okId, read, records, root, seal } from "./store.mjs";
import { okName, outdated, RANK, settle, unstated } from "./graph.mjs";

// Windows would otherwise take a uv.exe that lies in the project somebody works in.
process.env.NoDefaultCurrentDirectoryInExePath = "1";
const HERE = path.resolve(import.meta.dirname, "..");
export const TOOLS = ["hunt.py", "duel.py", "certify.py", "seq.py", "logic.py"];

/** What is wrong with a piece of evidence as it lies there, or "". `project`: where its input files are. */
export function flaw(ev, project) {
  if (ev?.format !== 1 || ev.mod !== "math-lab" || !okId(ev.id)) return "it can't be read as evidence";
  if (seal(Object.fromEntries(Object.entries(ev).filter(([k]) => k !== "file"))) !== ev.seal) return "it was changed after it was made";
  for (const i of ev.inputs ?? []) {
    if (!i?.path || path.isAbsolute(i.path) || i.path.split(/[\\/]/).includes("..")) continue; // a file from outside a project: its text is in the evidence
    let dir = path.resolve(project), file = null; // the path counts from the top of the repo, which can be above the project
    for (;;) { const f = path.join(dir, i.path); if (fs.existsSync(f)) { file = f; break; } if (fs.existsSync(path.join(dir, ".git")) || path.dirname(dir) === dir) break; dir = path.dirname(dir); }
    if (!file) return `it was made from ${i.path}, which is gone`;
    if (digest(fs.readFileSync(file, "utf8").replace(/^\ufeff/, "")) !== i.sha256) return `${i.path} has changed since it was made`;
  }
  return "";
}

/** A claim of hunt.py and a Lean file are programs. One that comes with a project only runs when this computer made the same evidence itself. */
export function stranger(ev) {
  if (!["hunt.py", "lean"].includes(ev.tool)) return "";
  const own = read(path.join(root(), "evidence", `${ev.id}.json`));
  return own && own.seal === ev.seal ? "" : "this evidence came with the project, and doing it again would run the program in it. Read its request first; add --trust when it is harmless";
}
/** Does the work behind the evidence again. { same, why } */
export function again(ev, { recheck, lean, seconds = 900 } = {}) {
  if (ev.tool === "extremal.mjs") return recheck(ev, Date.now() + seconds * 1000);
  if (ev.tool === "lean") { const r = lean(ev); return { same: r.verdict === ev.verdict && JSON.stringify([r.verdict, r.statement]) === JSON.stringify(ev.key), why: r.verdict === ev.verdict ? "Lean shows another statement now" : r.headline }; }
  if (!TOOLS.includes(ev.tool)) return { same: false, why: "no known tool made it" };
  const file = path.join(fs.mkdtempSync(path.join(process.env.TEMP ?? process.env.TMPDIR ?? "/tmp", "math-lab-")), "evidence.json");
  try {
    fs.writeFileSync(file, JSON.stringify(ev));
    const r = spawnSync("uv", ["run", "--locked", "--script", path.join(HERE, ev.tool), "--replay", file], { encoding: "utf8", timeout: seconds * 1000, windowsHide: true, maxBuffer: 8e6 });
    if (r.error) return { same: false, why: r.error.code === "ENOENT" ? "uv isn't here, so it can't be run again" : "it took too long" };
    let said = null;
    try { said = JSON.parse(r.stdout.trim().split("\n").at(-1)); } catch { return { same: false, why: (r.stderr || "the tool said nothing").trim().split("\n").at(-1).slice(0, 200) }; }
    return { same: said.same === true, why: said.same ? "" : `it now says: ${String(said.headline).slice(0, 200)}` };
  } finally { fs.rmSync(path.dirname(file), { recursive: true, force: true }); }
}

/** Everything wrong with the maths evidence in a project. { problems, notes, maps, evidence } */
export function project(folder) {
  const dir = path.join(folder, "mnm-evidence", "math-lab"), files = records(dir, 1000), problems = [], notes = [], by = new Map(), maps = [], rejected = new Map();
  let names = 0;
  try { names = fs.readdirSync(dir).filter((f) => f.endsWith(".json") && !f.startsWith(".")).length; } catch { return { problems, notes, maps, evidence: 0 }; }
  if (names > files.length) problems.push(`${names - files.length} file${names - files.length === 1 ? "" : "s"} in mnm-evidence/math-lab can't be read`);
  for (const f of files) {
    const { file, ...body } = f;
    if (body.kind === "map" || body.kind === "rejected") { if (seal(body) !== body.seal) problems.push(`${file} was changed after it was made: export it again`); else if (body.kind === "map") maps.push(body); else rejected.set(body.evidence, body); continue; }
    const wrong = flaw(body, folder);
    if (wrong) problems.push(`${file}: ${wrong}`); else by.set(body.id, body);
  }
  const inMaps = new Set();
  for (const m of maps) {
    const real = settle(m.lemmas ?? {});
    for (const [id, l] of Object.entries(m.lemmas ?? {})) {
      if (!okName(id) || RANK[l.state] === undefined) { problems.push(`map ${m.name}: ${id} can't be read`); continue; }
      const at = `map ${m.name}, ${id}`, ev = l.evidence && by.get(l.evidence.id);
      if (l.evidence) inMaps.add(l.evidence.id);
      if (l.statement && l.hash !== digest(l.statement)) problems.push(`${at}: its wording was changed by hand`);
      if (["proved", "tested"].includes(l.state)) {
        if (!l.evidence) problems.push(`${at} is called ${l.state} and has no evidence`);
        else if (!ev) problems.push(`${at} is called ${l.state}, but its evidence ${l.evidence.id} isn't here or doesn't stand`);
        else if (ev.seal !== l.evidence.seal) problems.push(`${at}: its evidence is another one than it was settled with`);
        else if (l.state === "proved" && (ev.verdict !== "pass" || ev.strength !== "proof")) problems.push(`${at} is called proved, but its evidence only ${ev.verdict === "pass" ? `gives a ${ev.strength}` : `says ${ev.verdict}`}`);
        else if (l.state === "proved" && !l.again?.ok) problems.push(`${at}: its proof was not run again${l.again ? ` with success (${l.again.why})` : ""}`);
      }
      if (l.state === "argued" && (l.why ?? "").length < 60) problems.push(`${at} is called argued and has no argument`);
      if (outdated(m.lemmas, id).length && RANK[l.state] > RANK.assumed) problems.push(`${at} was settled with an older wording of ${outdated(m.lemmas, id).join(", ")}`);
      if (real[id].circle) problems.push(`${at} rests on itself`);
      if (RANK[l.state] > RANK.assumed && RANK[real[id].real] <= RANK.open && !outdated(m.lemmas, id).length) (id === m.goal ? problems : notes).push(`${at} is called ${l.state}, but rests on ${real[id].because.join(", ")}, which ${real[id].because.length === 1 ? "is" : "are"} open or broken`);
    }
    for (const u of unstated(m.lemmas ?? {})) notes.push(`map ${m.name}, ${u.id}: nobody stated this: ${u.what}`);
  }
  for (const [id, ev] of by) {
    if (ev.verdict !== "fail" || rejected.has(id)) continue;
    if (maps.some((m) => Object.values(m.lemmas).some((l) => l.evidence?.id === id && l.state === "broken"))) continue;
    problems.push(`${id} ${ev.strength === "refutation" ? "shows this is wrong" : "failed"}: ${String(ev.claim).slice(0, 120)}. Repair it, or say that it was given up: lab.mjs reject ${id}`);
  }
  return { problems, notes, maps, evidence: by.size };
}
export { read };
