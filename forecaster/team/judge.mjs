// Decides what is wrong with a project's forecasts. No files and no clock, so it can be tested.
import { current } from "../skill/lib/pool.mjs";
import { openRound } from "../skill/lib/book.mjs";

const REPORT_NAME = /(^|\/)[^/]*(forecast|prediction)[^/]*$/i, HEADING = /^#{1,4}\s.*\b(forecasts?|predictions?|probabilit(y|ies)|how likely)\b/im, REF = /\[(Q\d{1,6})\]/g;
const WEATHER = /\b(rain|snow|weather|temperature|humidity|wind|precipitation)\b/i;
// "70% chance", "a probability of 0.7", "70% likely". Bare percentages (growth, shares, discounts) are left alone.
const CLAIM = [/(\d{1,3}(?:\.\d+)?)\s?%\s+(?:chance|probability|likelihood|likely|sure|confident|odds)\b/gi, /\b(?:chances?|probability|likelihood|odds)\b[^.\n%\d]{0,40}?(\d{1,3}(?:\.\d+)?)\s?%/gi, /\bprobability\b[^.\n%\d]{0,20}?\b(0?\.\d+)\b(?!\s?%)/gi];

/** A forecast report says so in its name or a heading. `linked`: the project has evidence, so a [Q3] means a question; elsewhere it may be a quarter. */
export const isReport = ({ file, text }, linked = false) => (REPORT_NAME.test(file) || HEADING.test(text) || (linked && text.search(REF) >= 0)) && !/^(changelog|license|contributing)/i.test(file.split("/").at(-1));
/** The chances said in a text, each with the questions that its line points to. Code blocks don't count. */
export function claims(text) {
  const out = [], plain = text.replace(/^(```|~~~)[\s\S]*?^\1.*$/gm, (m) => m.replace(/[^\n]/g, " ")).replace(/`[^`\n]*`/g, (m) => " ".repeat(m.length));
  plain.split("\n").forEach((line, i) => {
    if (WEATHER.test(line)) return;
    const refs = [...line.matchAll(REF)].map((m) => m[1]), seen = new Set();
    for (const re of CLAIM) for (const m of line.matchAll(re)) { const p = m[1].includes(".") && Number(m[1]) < 1 && !m[0].includes("%") ? Number(m[1]) : Number(m[1]) / 100; if (p <= 1) seen.add(p); }
    // With a reference on the line its first percentage is the claim, whatever the words are.
    if (refs.length && !seen.size) for (const m of line.matchAll(/(\d{1,3}(?:\.\d+)?)\s?%\s*\[Q/g)) seen.add(Number(m[1]) / 100);
    for (const p of seen) out.push({ line: i + 1, p, refs });
    if (refs.length && !seen.size) out.push({ line: i + 1, p: null, refs });
  });
  return out;
}
export function judgeProject({ reports, evidence, book, check }) {
  const bad = [], byId = new Map(evidence.filter((x) => x.e?.kind === "forecast" && x.e.question?.id).map((x) => [x.e.question.id, x])), linked = byId.size > 0;
  const ours = reports.filter((r) => isReport(r, linked)).map((r) => ({ ...r, claims: claims(r.text).filter((c) => (linked ? c.refs.length || isReport(r) : c.p !== null)) })).filter((r) => r.claims.length);
  let counted = 0;
  for (const { name, e, wrong } of evidence) if (wrong.length) bad.push(`mnm-evidence/forecaster/${name.slice(0, 60)}${e?.rejected ? " (rejected)" : ""}: ${wrong[0]}`);
  for (const r of ours) for (const c of r.claims) {
    counted++;
    const at = `${r.file.slice(-70)} line ${c.line}`;
    if (!c.refs.length) { bad.push(`${at}: a chance of ${Math.round(c.p * 1000) / 10}% that points to no question. Put it in the book (forecast.mjs ask, forecast) and write [Q1] behind it`); continue; }
    const numbers = [];
    for (const id of c.refs) {
      const x = byId.get(id), q = book.questions.get(id);
      if (!x) { bad.push(`${at}: ${id} has no evidence in this project. Run: forecast.mjs export ${id} --evidence <project>`); continue; }
      const s = x.e.question;
      if (!((s.rules ?? "").length >= 30 && s.source && s.close)) { bad.push(`${at}: ${id} has no rules, source or close date`); continue; }
      const said = x.e.forecast ?? {}, list = (f) => [f.p, f.p === undefined ? undefined : 1 - f.p, ...Object.values(f.probs ?? {})].filter(Number.isFinite);
      numbers.push(...list(said));
      // Evidence from somebody else's computer names a question this book doesn't have. That is fine, it only can't be compared.
      if (q && q.hash === s.hash && !openRound(book, q) && !q.resolution) {
        const now = said.by && q.forecasts.some((f) => f.by === said.by) ? q.forecasts.filter((f) => f.by === said.by).at(-1) : current(q), a = list(now ?? {}), b = list(said);
        if (a.length && b.length && Math.abs(a[0] - b[0]) > 0.005) bad.push(`${at}: ${id} is out of date. The book now says ${(a[0] * 100).toFixed(1)}%. Export it again and update the text`);
      }
    }
    if (c.p !== null && numbers.length && !numbers.some((n) => Math.abs(n - c.p) <= 0.0101)) bad.push(`${at}: it says ${Math.round(c.p * 1000) / 10}%, the evidence for ${c.refs.join(", ")} says ${numbers.slice(0, 3).map((n) => `${(n * 100).toFixed(1)}%`).join(" or ")}`);
  }
  if (!check.ok && (counted || evidence.length)) bad.unshift(`The forecast book was altered: ${check.problems[0].why}`);
  if (bad.length) return { level: "bad", text: `${bad[0]}${bad.length > 1 ? ` (and ${bad.length - 1} more)` : ""}`.slice(0, 200), data: { problems: bad.slice(0, 30).map((b) => b.slice(0, 300)) } };
  return { level: "ok", text: counted || evidence.length ? `${counted} chance${counted === 1 ? "" : "s"} in ${ours.length} report${ours.length === 1 ? "" : "s"} fit the book, ${evidence.length} evidence file${evidence.length === 1 ? "" : "s"} fine` : "No forecasts in this project" };
}
