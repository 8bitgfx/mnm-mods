// Checks a Lean 4 file: it has to compile, and the axioms it rests on may only be Lean's three usual axioms. Puts the formal statement beside the claim, because no program can tell whether they say the same.
import { spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { Problem } from "./store.mjs";

const USUAL = new Set(["propext", "Classical.choice", "Quot.sound"]);
export const HOW = "Lean isn't on this computer. With the user's yes: install elan from https://github.com/leanprover/elan/releases (Windows: elan-x86_64-pc-windows-msvc.zip, run elan-init), then `elan default stable` (about 0.7 GB to download, 3 GB on disk; Mathlib is some GB more). Until then everything else here works; the lemma can be argued, or proved by another tool.";

export function find() {
  const win = process.platform === "win32", exe = win ? ".exe" : "", dirs = [process.env.ELAN_HOME && path.join(process.env.ELAN_HOME, "bin"), ...(process.env.PATH ?? "").split(path.delimiter), path.join(os.homedir(), ".elan", "bin")].filter(Boolean);
  const at = (name) => dirs.map((d) => path.join(d, name + exe)).find((f) => fs.existsSync(f)) ?? null;
  return { lean: at("lean"), lake: at("lake") };
}

/** The text without comments and strings, so that a word in a comment doesn't count. */
export function bare(text) {
  let out = "", i = 0, deep = 0;
  while (i < text.length) {
    if (text.startsWith("/-", i)) { deep++; i += 2; continue; }
    if (deep) { if (text.startsWith("-/", i)) { deep--; i += 2; } else i++; continue; }
    if (text.startsWith("--", i)) { while (i < text.length && text[i] !== "\n") i++; continue; }
    if (text[i] === '"') { i++; while (i < text.length && text[i] !== '"') i += text[i] === "\\" ? 2 : 1; i++; out += '""'; continue; }
    out += text[i++];
  }
  return out;
}
const BANNED = [[/\bsorry\b/, "sorry: a hole in the proof"], [/\badmit\b/, "admit: a hole in the proof"], [/\bsorryAx\b/, "sorryAx: a hole in the proof"], [/\bnative_decide\b/, "native_decide: trusts the compiler, not the kernel"], [/\bofReduceBool\b|\btrustCompiler\b/, "trusts the compiler, not the kernel"],
  [/\bskipKernelTC\b/, "skips the kernel's check"], [/(^|\s)axiom\s/m, "axiom: something is taken as true without a proof"]];
const ODD = [[/(^|\s)(macro|macro_rules|elab|elab_rules|syntax|notation|infix[lr]?|prefix|postfix)\b/m, "it defines its own notation, so read the statement with care"], [/\bimplemented_by\b|@\[extern|\bunsafe\b/, "it uses unsafe or outside code"], [/\brun_cmd\b|#eval|\binitialize\b/, "it runs commands while compiling"], [/\baddDecl/, "it adds declarations by hand"]];

/** What the source alone tells. */
export function scan(text) {
  const t = bare(text), hit = (list) => list.filter(([r]) => r.test(t)).map(([, why]) => why);
  return { banned: [...new Set(hit(BANNED))], odd: hit(ODD), theorems: [...t.matchAll(/(?:^|\s)(?:theorem|lemma)\s+([^\s:({\[]+)/g)].map((m) => m[1]) };
}
/** Reads the second program's answer. Null when the theorem isn't there. */
export function answer(out, mark) {
  const m = out.match(new RegExp(`${mark} (theorem|axiom|other) \\[([^\\]\\n]*)\\]\\r?\\n${mark} says ([\\s\\S]*?)\\r?\\n${mark} end`));
  return m && { kind: m[1], ax: m[2].split(",").map((x) => x.trim()).filter(Boolean), statement: m[3].trim() };
}

/** { verdict, headline, lines, statement, readable, axioms }. `readable` is how the file itself prints it, `statement` what the kernel has, without the file's notation. `folder`: a Lake project whose packages the file may import. */
export function check({ text, theorem, folder = null, seconds = 300 }, tools = find()) {
  if (!tools.lean) throw new Problem(HOW);
  const s = scan(text), name = theorem ?? s.theorems.at(-1);
  if (!name) throw new Problem("the file has no theorem. Name one with --theorem.");
  if (!/^[^\s'"`;#]+$/u.test(name)) throw new Problem("that can't be a theorem's name");
  if (s.banned.length) return { verdict: "fail", name, headline: `Refused: ${s.banned[0]}.`, lines: s.banned.slice(1), statement: "", axioms: null };
  // The proof is compiled first. A second program, which never opens the file's own notation, then loads the result and asks which axioms it rests on:
  // a file can give "#print axioms" another meaning for everybody who imports it.
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "math-lab-lean-")), mod = `MathLab${crypto.randomBytes(6).toString("hex")}`, mark = crypto.randomBytes(8).toString("hex");
  try {
    fs.writeFileSync(path.join(dir, `${mod}.lean`), text);
    fs.writeFileSync(path.join(dir, "Ask.lean"), `import Lean
open Lean
set_option pp.fullNames true
/-- Everything a constant is made of, walked by hand, so that no table in the file is trusted. -/
partial def axiomsUnder (env : Environment) (todo : List Name) (seen : NameSet) (found : Array Name) : Array Name :=
  match todo with
  | [] => found
  | n :: rest => if seen.contains n then axiomsUnder env rest seen found else
    let seen := seen.insert n
    match env.find? n with
    | none => axiomsUnder env rest seen (found.push n)
    | some c =>
      let more : List Name := match c with
        | .defnInfo v => v.value.getUsedConstants.toList
        | .thmInfo v => v.value.getUsedConstants.toList
        | .opaqueInfo v => v.value.getUsedConstants.toList
        | .inductInfo v => v.ctors
        | _ => []
      let found := match c with | .axiomInfo _ => found.push n | _ => found
      axiomsUnder env (c.type.getUsedConstants.toList ++ more ++ rest) seen found
#eval show CoreM Unit from do
  let env ← importModules #[{ module := \`${mod} }] {} (trustLevel := 0)
  let name := ${JSON.stringify(name)}.toName
  let some c := env.find? name | IO.println "${mark} missing"
  let found := axiomsUnder env [name] {} #[]
  let kind := match c with | .thmInfo _ => "theorem" | .axiomInfo _ => "axiom" | _ => "other"
  let shown ← withEnv env <| Meta.MetaM.run' <| Meta.ppExpr c.type
  IO.println s!"${mark} {kind} [{", ".intercalate (found.toList.map toString)}]"
  IO.println s!"${mark} says {shown.pretty 1000}"
  IO.println "${mark} end"
`);
    const [run, first] = folder ? [tools.lake, ["env", "lean"]] : [tools.lean, []];
    if (!run) throw new Problem("a Lake project needs lake, which isn't here");
    let old = "";
    if (folder) { const r = spawnSync(run, ["env", process.execPath, "-e", "process.stdout.write(process.env.LEAN_PATH??'')"], { cwd: folder, encoding: "utf8", timeout: 60000, windowsHide: true }); if (r.status === 0) old = r.stdout.trim(); }
    const go = (args, env) => spawnSync(run, [...first, ...args], { cwd: folder ?? dir, encoding: "utf8", timeout: seconds * 1000, windowsHide: true, maxBuffer: 8e6, env: { ...process.env, ...env } });
    const tidy = (r) => `${r.stdout ?? ""}${r.stderr ?? ""}`.replaceAll(dir, "").replace(/[\\/]?MathLab[0-9a-f]{12}(\.lean)?/g, "file").trim();
    const a = go([`--root=${dir}`, "-o", path.join(dir, `${mod}.olean`), path.join(dir, `${mod}.lean`)], {});
    if (a.error?.code === "ETIMEDOUT") return { verdict: "undecided", name, headline: "Lean wasn't done in time.", lines: ["raise --seconds"], statement: "", axioms: null };
    if (a.status !== 0) {
      const said = tidy(a);
      if (!said) throw new Problem(`Lean doesn't start (code ${a.status ?? a.error?.code}). On Windows, Smart App Control may block it: look at the Windows Security messages. That is the user's to decide; go on without Lean.`);
      return { verdict: "fail", name, headline: "Lean refuses the file.", lines: said.split("\n").filter(Boolean).slice(0, 12).map((l) => l.slice(0, 300)), statement: "", axioms: null };
    }
    fs.writeFileSync(path.join(dir, "Show.lean"), `import ${mod}\nset_option pp.fullNames true\n#check @${name}\n`);
    const path_ = [dir, old].filter(Boolean).join(path.delimiter);
    const ask = (file) => (folder ? spawnSync(tools.lean, [path.join(dir, file)], { cwd: folder, encoding: "utf8", timeout: seconds * 1000, windowsHide: true, maxBuffer: 8e6, env: { ...process.env, LEAN_PATH: path_ } }) : go([path.join(dir, file)], { LEAN_PATH: path_ })), b = ask("Ask.lean");
    const said = tidy(b), got = answer(said, mark);
    if (b.status !== 0 || !got) return { verdict: "fail", name, headline: `Lean doesn't know a theorem ${name} in this file.`, lines: [...(got === null && b.status !== 0 ? said.split("\n").slice(0, 5).map((l) => l.slice(0, 300)) : []), `there is: ${s.theorems.slice(0, 20).join(", ") || "none"}. Write its name with its namespace.`], statement: "", axioms: null };
    const { ax } = got, statement = `${name} : ${got.statement}`.slice(0, 4000), extra = ax.filter((x) => !USUAL.has(x));
    const readable = tidy(ask("Show.lean")).slice(0, 4000);
    if (got.kind !== "theorem") return { verdict: "fail", name, headline: `${name} is no theorem but ${got.kind === "axiom" ? "an axiom" : "a definition"}.`, lines: [], statement, axioms: ax };
    if (extra.length) return { verdict: "fail", name, headline: `Refused: the proof rests on ${extra.join(", ")}.`, lines: [extra.includes("sorryAx") ? "sorryAx is a hole left open somewhere" : "only propext, Classical.choice and Quot.sound are usual"], statement, axioms: ax };
    return { verdict: "pass", name, headline: `Lean accepts ${name}, with ${ax.length ? `only the usual axioms (${ax.join(", ")})` : "no axioms at all"}.`, lines: s.odd, statement, readable, axioms: ax };
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
}
