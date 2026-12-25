// Before a team's work counts: a claimed gain needs evidence that still holds. Only reads.
// It recomputes what it can, so it stops mistakes: stale files, numbers changed by hand, a claim nobody tested.
// It doesn't stop a determined cheat, who could invent the runs themselves and make a new hash.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { hashPath } from "../skill/lib/record.mjs";
import { quiet } from "../skill/lib/safegit.mjs";
import { compare } from "../skill/lib/stats.mjs";
import { program, sha } from "../skill/lib/store.mjs";

const ML = /\b(?:accuracy|val(?:idation)?[_ -]?(?:acc|loss|score)|test[_ -]?(?:acc|loss|score)|top-?[15]\b|perplexity|f1(?:[- ]score)?|auroc|auc|mAP|bleu|rouge|fid|wer|cer|mse|rmse|mae|r2|loss)\b/i;
const GAIN = /\b(?:improv(?:es?|ed|ement|ing)|better than|beats?|outperform(?:s|ed|ing)?|gains?|gained|higher than|lower than|state[- ]of[- ]the[- ]art|rais(?:es|ed)|increas(?:es|ed)|reduc(?:es|ed)|cuts?|drops?|dropped)\b/i;
const FAR = /\b(?:should|could|might|may|would|will|expect(?:ed)?|hope|goal|plan|to do|todo|if|hypothes[ie]s|et al|paper|reported|published|no (?:real |useful |significant )?(?:gain|improvement)|not (?:better|improve|improved|an improvement)|didn't|did not|does not|doesn't|noise|rejected|inconclusive)\b/i;

/** Lines that say this work made a model better, with a number. Plans, quotes and denials aren't claims. Pure. */
export const claims = (lines) => lines.filter((l) => l.length < 600 && ML.test(l) && GAIN.test(l) && /\d/.test(l) && !FAR.test(l) && !/^\s*(?:>|\/\/|#\s*TODO|!?\[)|https?:\/\/|arxiv/i.test(l));

/** What is wrong with one evidence file, or "". `hashOf(path)`: the hash of a file of the project now, or null. Pure. */
export function wrong(text, hashOf) {
  let outer, e;
  try { outer = JSON.parse(text); e = JSON.parse(outer.body); } catch { return "it isn't readable. Make it again with --evidence"; }
  if (sha(outer.body) !== outer.sha256) return "it was changed by hand. Make it again with --evidence";
  if (typeof e.kind !== "string" || typeof e.verdict !== "string") return "it has no verdict";
  for (const i of e.inputs ?? []) {
    if (i.path.startsWith("outside/")) continue; // can't be found from here
    const now = hashOf(i.path);
    if (now !== i.hash) return `${i.path} ${now === null ? "is gone" : "has changed"} since then. Run it again: ${String(e.command).slice(0, 80)}`;
  }
  if (e.kind === "compare") {
    const c = compare({ a: e.values?.a ?? [], b: e.values?.b ?? [], goal: e.goal, useful: e.useful, variants: e.variants, looks: e.looks });
    if (c.verdict !== e.verdict) return `its seeds say "${c.verdict}" and not "${e.verdict}"`;
  }
  // A verdict that fails is fine when it is told as one: the comparison itself is honest work. A sick training or a leak isn't something to build on.
  if (e.ok === false && !e.rejected && (e.kind === "doctor" || e.kind === "leak")) return e.kind === "leak" ? "it found a leak. Fix the split and run it again, or take the claim back and set it aside with lab.mjs evidence reject" : "the training is sick. Fix that and run it again, or set it aside with lab.mjs evidence reject";
  return "";
}
/** The whole verdict. `files`: [[name, text]]. Pure. */
export function judge({ files, lines, hashOf }) {
  const said = claims(lines), broken = files.map(([name, text]) => [name, wrong(text, hashOf)]).filter(([, why]) => why);
  if (broken.length) return { level: "bad", text: `${broken[0][0]}: ${broken[0][1]}.${broken.length > 1 ? ` And ${broken.length - 1} more.` : ""}` };
  if (!said.length) return { level: "ok", text: files.length ? `${files.length} piece${files.length === 1 ? "" : "s"} of evidence checked. No gain is claimed.` : "No gain is claimed, so there is nothing to prove." };
  const real = files.map(([, t]) => JSON.parse(JSON.parse(t).body)).filter((e) => e.kind === "compare" && e.verdict === "real");
  const seeds = real.filter((e) => e.ids?.length === 2);
  const quote = said[0].trim().replace(/\s+/g, " ").slice(0, 70);
  if (!real.length) return { level: "bad", text: `A gain is claimed without proof: "${quote}". Compare over seeds with lab.mjs compare ... --evidence, or write that it isn't proven.` };
  if (!seeds.length) return { level: "bad", text: `The gain "${quote}" was compared by hand and isn't in the ledger. Add both sides with lab.mjs exp, then compare by their ids.` };
  return { level: "ok", text: `${said.length} claimed gain${said.length === 1 ? "" : "s"}, and ${seeds.length} comparison${seeds.length === 1 ? "" : "s"} over seeds that hold${seeds.length === 1 ? "s" : ""}.` };
}

/** Text lines this work added: against the main branch, and what isn't committed yet. Outside of git: the README and notes as they are. */
function added(root) {
  const env = quiet(root), git = (...a) => { try { return execFileSync(program("git"), a, { cwd: root, env, encoding: "utf8", timeout: 15000, windowsHide: true, maxBuffer: 2e7, stdio: ["ignore", "pipe", "ignore"] }); } catch { return null; } }, only = ["--", "*.md", "*.txt", "*.rst"];
  if (git("rev-parse", "--git-dir") !== null) {
    const base = ["origin/HEAD", "main", "master"].map((b) => git("merge-base", "HEAD", b)?.trim()).find(Boolean) ?? "HEAD";
    const fresh = (git("ls-files", "--others", "--exclude-standard", ...only) ?? "").split("\n").filter((f) => f && !f.startsWith("mnm-evidence/")).slice(0, 50);
    return [...(git("diff", "--no-ext-diff", "--no-textconv", "--unified=0", base, ...only) ?? "").split("\n").filter((l) => l.startsWith("+") && !l.startsWith("+++")).map((l) => l.slice(1)), ...fresh.flatMap((f) => read(path.join(root, f)))];
  }
  return fs.readdirSync(root).filter((f) => /\.(?:md|txt|rst)$/i.test(f)).slice(0, 30).flatMap((f) => read(path.join(root, f)));
}
const read = (f) => { try { return fs.statSync(f).size < 1e6 ? fs.readFileSync(f, "utf8").split("\n") : []; } catch { return []; } };

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  let said;
  try {
    const root = path.resolve(process.env.MNM_PROJECT || "."), dir = path.join(root, "mnm-evidence", "ml-lab");
    const files = fs.existsSync(dir) ? fs.readdirSync(dir).filter((f) => f.endsWith(".json")).slice(0, 100).map((f) => [f, fs.readFileSync(path.join(dir, f), "utf8")]) : [];
    const hashOf = (p) => { const f = path.resolve(root, p), rel = path.relative(root, f); return rel.startsWith("..") || path.isAbsolute(rel) ? null : hashPath(f)?.hash ?? null; };
    said = judge({ files, lines: added(root), hashOf });
  } catch (e) { said = { level: "warn", text: `The evidence couldn't be checked: ${e.message}` }; }
  console.log(JSON.stringify({ ...said, text: said.text.slice(0, 200) }));
}
