// Proof maps on disk: one file per lemma, changed under one lock per map, so that several agents can work on one map at once.
import fs from "node:fs";
import path from "node:path";
import { digest, findEvidence, locked, log, now, Problem, read, records, root, seal, write } from "./store.mjs";
import { CARRIES, circle, okName, over, RANK, settle, STATES } from "./graph.mjs";

const clean = (t, most) => String(t ?? "").replace(/[\p{Cc}\p{Cf}]+/gu, " ").replace(/\s+/g, " ").trim().slice(0, most);
export const home = (map, base = root()) => { if (!okName(map)) throw new Problem(`a map's name is letters, digits, "-" and "_", such as goldbach`); return path.join(base, "maps", map.toLowerCase()); };

export function load(map, base = root()) {
  const dir = home(map, base), head = read(path.join(dir, "map", "map.json"));
  if (!head) return null;
  const lemmas = {};
  for (const l of records(dir)) if (okName(l.id)) { const { file, ...rest } = l; lemmas[l.id] = rest; }
  return { ...head, lemmas };
}
export const all = (base = root()) => { let names = []; try { names = fs.readdirSync(path.join(base, "maps")).filter(okName); } catch {} return names.flatMap((n) => load(n, base) ?? []); };
const must = (map) => { const m = load(map); if (!m) throw new Problem(`there is no map ${map}. Make it: lab.mjs map new ${map} "the claim"`); return m; };
const lemma = (m, id) => { const l = m.lemmas[id]; if (!l) throw new Problem(`${m.name} has no lemma ${id}. It has: ${Object.keys(m.lemmas).join(", ")}`); return l; };
const save = (map, l) => { const { file, ...body } = l; write(path.join(home(map), `${l.id}.json`), body); };
const note = (map, by, text, verdict = "") => log({ tool: "map", verdict, text: `${map}: ${clean(text, 200)}`, by });

export function make(map, claim, { goal = "Goal", by = "" } = {}) {
  claim = clean(claim, 2000);
  if (!claim) throw new Problem("say the claim in one sentence");
  if (!okName(goal)) throw new Problem("the goal's name can't be used");
  return locked(home(map), () => {
    if (load(map)) throw new Problem(`there is already a map ${map}. Look: lab.mjs map show ${map}`);
    write(path.join(home(map), "map", "map.json"), { name: map, claim, goal, by, at: now() });
    save(map, { id: goal, statement: claim, hash: digest(claim), state: "open", needs: [], by, at: now(), made: now() });
    note(map, by, `new map: ${claim}`);
  });
}
function link(m, id, needs) {
  for (const n of needs) {
    if (!m.lemmas[n]) throw new Problem(`${n} isn't in the map yet. Add it first.`);
    const c = circle(m.lemmas, id, n);
    if (c) throw new Problem(`refused: that would be a circle, ${c.join(" needs ")}. A proof can't rest on itself.`);
    m.lemmas[id].needs = [...new Set([...(m.lemmas[id].needs ?? []), n])];
  }
}
export function add(map, id, statement, { needs = [], under: above = [], by = "" } = {}) {
  if (!okName(id)) throw new Problem("a lemma's name starts with a letter, then letters, digits, . _ or -, at most 30");
  statement = clean(statement, 2000);
  if (!statement) throw new Problem("a lemma needs a statement");
  return locked(home(map), () => {
    const m = must(map), same = Object.keys(m.lemmas).find((k) => k.toLowerCase() === id.toLowerCase());
    if (same) throw new Problem(`${same} is there already: ${m.lemmas[same].statement.slice(0, 100)}`);
    if (Object.keys(m.lemmas).length >= 300) throw new Problem("300 lemmas are enough for one map: split it");
    m.lemmas[id] = { id, statement, hash: digest(statement), state: "open", needs: [], by, at: now(), made: now() };
    link(m, id, needs);
    for (const a of above) { lemma(m, a); link(m, a, [id]); }
    save(map, m.lemmas[id]);
    for (const a of above) save(map, m.lemmas[a]);
    note(map, by, `${id} added: ${statement}`);
  });
}
export function need(map, id, others, { drop = false, by = "" } = {}) {
  return locked(home(map), () => {
    const m = must(map), l = lemma(m, id);
    if (drop) l.needs = l.needs.filter((n) => !others.includes(n)); else link(m, id, others);
    save(map, l);
    note(map, by, `${id} ${drop ? "no longer needs" : "needs"} ${others.join(", ")}`);
  });
}
/** A new wording. What was shown was shown for the old one, so the lemma is open again, and proofs that use it are out of date. */
export function reword(map, id, statement, { by = "" } = {}) {
  statement = clean(statement, 2000);
  if (!statement) throw new Problem("a lemma needs a statement");
  return locked(home(map), () => {
    const m = must(map), l = lemma(m, id);
    save(map, { id, needs: l.needs, made: l.made, statement, hash: digest(statement), state: "open", by, at: now(), before: { statement: l.statement, state: l.state } });
    if (id === m.goal) { const { lemmas: _l, ...head } = m; write(path.join(home(map), "map", "map.json"), { ...head, claim: statement }); }
    note(map, by, `${id} has a new wording and is open again: ${statement}`);
  });
}

/** Changes a state, and refuses what the evidence doesn't carry. Returns what fell or rose with it. */
export function set(map, id, state, { evidence, why = "", match = "", by = "", project } = {}) {
  if (!STATES.includes(state)) throw new Problem(`a state is one of ${STATES.join(", ")}`);
  why = clean(why, 6000); match = clean(match, 500);
  let ev = null;
  if (evidence) {
    ev = findEvidence(evidence, project);
    if (!ev || ev.mod !== "math-lab") throw new Problem(`there is no evidence ${evidence}`);
    if (seal(ev) !== ev.seal) throw new Problem("this evidence was changed after it was made. Run the tool again.");
  }
  if (state === "proved") {
    if (!ev) throw new Problem(`"proved" needs evidence from a tool: --evidence <id>. A proof in words is "argued", with --why.`);
    if (ev.verdict !== "pass" || ev.strength !== "proof") throw new Problem(`this evidence can't carry "proved": its verdict is ${ev.verdict}, its strength ${ev.strength}. ${CARRIES[ev.strength] && ev.verdict !== "fail" ? `It carries "${CARRIES[ev.strength]}".` : ""}`);
    if (match.length < 15) throw new Problem(`say in a sentence why the evidence is about this very lemma: --match "..."\n  lemma:    ${lemma(must(map), id).statement}\n  evidence: ${ev.claim}`);
  }
  if (state === "tested" && (!ev || ev.verdict === "fail" || !CARRIES[ev.strength])) throw new Problem(`"tested" needs evidence that didn't fail: --evidence <id>`);
  if (state === "argued" && why.length < 60) throw new Problem(`"argued" needs the argument itself: --why "..." or --why-file <file>`);
  if (state === "broken" && !(ev?.verdict === "fail" && ev.strength === "refutation") && why.length < 20) throw new Problem(`"broken" needs evidence with a counterexample (a proof that failed breaks nothing), or a counterexample in words with --why`);
  return locked(home(map), () => {
    const m = must(map), l = lemma(m, id), before = settle(m.lemmas), was = l.state;
    const { evidence: e0, why: w0, match: m0, assumes: a0, on: o0, agreed: g0, ...kept } = l;
    m.lemmas[id] = { ...kept, state, by, at: now(), ...(why ? { why } : {}), ...(ev ? { evidence: { id: ev.id, tool: ev.tool, claim: clean(ev.claim, 600), verdict: ev.verdict, strength: ev.strength, seal: ev.seal }, assumes: ev.verdict === "pass" ? ev.assumes : [] } : {}), ...(match ? { match } : {}),
      on: Object.fromEntries((l.needs ?? []).map((n) => [n, m.lemmas[n]?.hash]).filter(([, h]) => h)) };
    save(map, m.lemmas[id]);
    const after = settle(m.lemmas), moved = Object.keys(m.lemmas).filter((k) => after[k].real !== before[k].real).map((k) => ({ id: k, from: before[k].real, to: after[k].real }));
    note(map, by, `${id} ${was} to ${state}${state === "broken" && over(m.lemmas, id).length ? `; ${over(m.lemmas, id).join(", ")} rest on it` : ""}`, state === "broken" ? "fail" : state === "proved" ? "pass" : "");
    return { moved, real: after[id], ev };
  });
}
/** Writes an assumption into the map, where everybody sees it. */
export function state(map, id, what, { by = "" } = {}) {
  what = clean(what, 600);
  if (!what) throw new Problem("say what is assumed");
  return locked(home(map), () => {
    const m = must(map), l = lemma(m, id), full = (l.assumes ?? []).find((a) => a === what) ?? ((l.assumes ?? []).filter((a) => a.startsWith(what)).length === 1 ? l.assumes.find((a) => a.startsWith(what)) : what);
    l.stated = [...(l.stated ?? []).filter((s) => s.what !== full), { what: full, by, at: now() }];
    save(map, l);
    note(map, by, `stated with ${id}: ${full}`);
  });
}
/** A second reader. Their own work doesn't count. */
export function agree(map, id, by, text) {
  text = clean(text, 1000);
  if (!by) throw new Problem("say who reads: --by <name>");
  if (text.length < 15) throw new Problem("say what you compared or checked, in a sentence");
  return locked(home(map), () => {
    const m = must(map), l = lemma(m, id);
    if (l.by && l.by === by) throw new Problem(`${by} settled this lemma. A second reader has to be somebody else.`);
    if (!["argued", "proved"].includes(l.state)) throw new Problem(`${id} is ${l.state}: there is nothing to read yet`);
    l.agreed = [...(l.agreed ?? []).filter((a) => a.by !== by), { by, text, at: now() }];
    save(map, l);
    note(map, by, `${id} read by a second pair of eyes: ${text}`);
  });
}
export function drop(map) { const dir = home(map); if (!load(map)) throw new Problem(`there is no map ${map}`); fs.rmSync(dir, { recursive: true, force: true }); note(map, "", "map removed"); }
export { RANK };
