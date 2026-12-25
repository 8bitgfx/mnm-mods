#!/usr/bin/env node
// The desk of the maths lab: proof maps, Lean, and whether evidence still stands.
import fs from "node:fs";
import path from "node:path";
import { parseArgs } from "node:util";
import * as audit from "./lib/audit.mjs";
import { demo, removeDemo } from "./lib/demo.mjs";
import { next, RANK, settle, unstated, why } from "./lib/graph.mjs";
import * as lean from "./lib/lean.mjs";
import * as maps from "./lib/maps.mjs";
import { evidence, findEvidence, input, log, now, Problem, records, root, seal, write } from "./lib/store.mjs";
import { board, recheck } from "./extremal.mjs";

const HELP = `Proof maps: a claim split into lemmas that say honestly what they are. Several agents can work on one map at once.

  lab.mjs map new goldbach "Every even n > 2 is a sum of two primes"        starts a map, with the claim as its Goal
  lab.mjs map add goldbach L1 "statement" --needs L2,L3 --under Goal        --under: who needs this one
  lab.mjs map need goldbach Goal L4       lab.mjs map unneed goldbach Goal L4
  lab.mjs map set goldbach L1 proved --evidence <id> --match "why the evidence is about this very lemma"
  lab.mjs map set goldbach L2 argued --why "the whole argument"             (or --why-file <file>)
  lab.mjs map set goldbach L3 tested --evidence <id>       also: assumed, open, broken (--evidence of what failed it, or --why)
  lab.mjs map state goldbach L1 "what it rests on"         writes an assumption where everybody sees it
  lab.mjs map read goldbach L1 --by <other name> "what I checked"           a second reader, not the one who settled it
  lab.mjs map reword goldbach L1 "new statement"           opens it again, and the proofs that use it
  lab.mjs map show goldbach     map next goldbach     map list     map drop goldbach --yes
  proved > argued > tested > assumed > open. A lemma is never stronger than the weakest one it needs.

  lab.mjs lean proof.lean --theorem Name --claim "in words" [--folder <Lake project>]     compiles, refuses sorry and odd axioms
  lab.mjs verify <evidence id or file>          does the work again and says whether it still stands
                                                --trust: also run a program that came with the project
  lab.mjs export <map> --evidence <project>     the map and its evidence into <project>/mnm-evidence/math-lab/, every proof run again. Before you hand in work
  lab.mjs reject <evidence id> --evidence <project> --why "..."     a claim that failed and was given up
  lab.mjs check <project>                       what the team's check would say
  lab.mjs demo      lab.mjs demo --remove       example data for the dashboard

options: --json   --by <your name>. Exit codes: 0 fine, 1 it doesn't stand or was refused by Lean, 2 not settled, 3 bad input.`;

const opts = { needs: { type: "string" }, under: { type: "string" }, evidence: { type: "string" }, why: { type: "string" }, "why-file": { type: "string" }, match: { type: "string" }, by: { type: "string", default: "" }, json: { type: "boolean" }, yes: { type: "boolean" }, theorem: { type: "string" }, claim: { type: "string" }, folder: { type: "string" }, seconds: { type: "string", default: "300" }, remove: { type: "boolean" }, trust: { type: "boolean" }, "no-record": { type: "boolean" }, help: { type: "boolean", short: "h" } };
const list = (t) => (t ?? "").split(",").map((s) => s.trim()).filter(Boolean);
const say = (l) => console.log(l);

function show(m, json) {
  const at = settle(m.lemmas), n = next(m.lemmas, m.goal), odd = unstated(m.lemmas);
  if (json) { say(JSON.stringify({ name: m.name, claim: m.claim, goal: m.goal, state: at[m.goal]?.real, lemmas: Object.fromEntries(Object.entries(m.lemmas).map(([id, l]) => [id, { ...l, real: at[id].real, because: at[id].because }])), next: n.slice(0, 5), unstated: odd })); return 0; }
  say(`${m.name}: ${m.claim}`);
  for (const id of Object.keys(m.lemmas).sort((a, b) => (a === m.goal ? -1 : b === m.goal ? 1 : a < b ? -1 : 1))) {
    const l = m.lemmas[id], r = at[id];
    say(`  ${id} [${r.real}${r.own !== r.real ? `; called ${r.own}, held down by ${r.because.join(", ")}` : ""}] ${l.statement.slice(0, 160)}${l.needs?.length ? `  needs ${l.needs.join(", ")}` : ""}${l.evidence ? `  (${l.evidence.id})` : ""}`);
  }
  for (const u of odd) say(`  not stated: ${u.id}: ${u.what}`);
  verdict(m, at, n);
  return 0;
}
function verdict(m, at, n) {
  const g = at[m.goal];
  const on = g.assumes.length ? `, given ${g.assumes.join(", ")}` : "";
  say(`Verdict: ${m.goal} is ${g.real}${on}${g.because.length ? `, because of ${g.because.join(", ")}` : ""}.`);
  if (n.length) say(`Next: ${n[0].id}. ${why(n[0])[0].toUpperCase()}${why(n[0]).slice(1)}.`);
  else say(g.real === "proved" ? "Next: export it, and have a second reader compare the statements." : "Next: a second reader for the argued lemmas, or a formal proof for them.");
}

function map([what, name, id, ...rest], v) {
  const by = v.by, need = (n, how) => { if (n === undefined) throw new Problem(`write  ${how}`); };
  if (what === "list") { const all = maps.all(); say(v.json ? JSON.stringify(all.map((m) => ({ name: m.name, claim: m.claim, state: settle(m.lemmas)[m.goal]?.real }))) : all.map((m) => `${m.name} [${settle(m.lemmas)[m.goal]?.real}] ${m.claim.slice(0, 120)}`).join("\n") || "No maps yet."); return 0; }
  need(name, "lab.mjs map <what> <map> ...");
  if (what === "new") { need(id, 'map new <map> "claim"'); maps.make(name, id, { by }); say(`Map ${name} is there, with the lemma Goal.\nNext: split it. lab.mjs map add ${name} L1 "..." --under Goal`); return 0; }
  if (what === "drop") { if (!v.yes) throw new Problem("this removes the map for everybody. Add --yes when the user or the team wants that."); maps.drop(name); say("Removed."); return 0; }
  if (what === "add") { need(rest[0], 'map add <map> <id> "statement"'); maps.add(name, id, rest[0], { needs: list(v.needs), under: list(v.under), by }); say(`${id} is in ${name}, open.`); return 0; }
  if (what === "need" || what === "unneed") { need(rest[0], `map ${what} <map> <id> <other>`); maps.need(name, id, rest.flatMap(list), { drop: what === "unneed", by }); say("Done."); return 0; }
  if (what === "reword") { need(rest[0], 'map reword <map> <id> "new statement"'); maps.reword(name, id, rest[0], { by }); say(`${id} is open again. Proofs that use it are out of date until they are settled anew.`); return 0; }
  if (what === "state") { need(rest[0], 'map state <map> <id> "what is assumed"'); maps.state(name, id, rest[0], { by }); say("Stated."); return 0; }
  if (what === "read") { need(rest[0], 'map read <map> <id> --by <name> "what I checked"'); maps.agree(name, id, by, rest[0]); say("Noted."); return 0; }
  const m = maps.load(name);
  if (!m) throw new Problem(`there is no map ${name}`);
  if (what === "show") return show(m, v.json);
  if (what === "next") { const n = next(m.lemmas, m.goal).slice(0, 6); if (v.json) say(JSON.stringify(n.map((x) => ({ ...x, why: why(x), statement: m.lemmas[x.id].statement })))); else n.forEach((x, i) => say(`${i + 1}. ${x.id} [${x.state}] ${m.lemmas[x.id].statement.slice(0, 160)}\n   ${why(x)}`)); if (!n.length && !v.json) say("Nothing is weak here."); return 0; }
  if (what === "set") {
    need(rest[0], "map set <map> <id> <state>");
    const words = v["why-file"] ? input(v["why-file"]).text : v.why, r = maps.set(name, id, rest[0], { evidence: v.evidence, why: words, match: v.match, by });
    const m2 = maps.load(name), at = settle(m2.lemmas), odd = unstated(m2.lemmas).filter((u) => u.id === id);
    if (v.json) { say(JSON.stringify({ id, state: rest[0], real: r.real.real, because: r.real.because, moved: r.moved, unstated: odd })); return 0; }
    say(`${id} is called ${rest[0]}${r.real.real === rest[0] ? "" : `, but counts as ${r.real.real} because of ${r.real.because.join(", ")}`}.`);
    if (r.ev && r.ev.verdict === "pass") say(`  lemma:    ${m2.lemmas[id].statement}\n  evidence: ${r.ev.claim}\n  Are these the same claim? If not, set it back.`);
    for (const x of r.moved.filter((x) => x.id !== id)) say(`  ${x.id}: ${x.from} to ${x.to}`);
    for (const u of odd) say(`  it rests on this, and nobody stated it: ${u.what}\n    lab.mjs map state ${name} ${id} "${u.what.slice(0, 80).replaceAll('"', "'")}"`);
    verdict(m2, at, next(m2.lemmas, m2.goal));
    return 0;
  }
  throw new Problem(`unknown: map ${what}. See --help.`);
}

const leanAgain = (ev) => lean.check({ text: ev.request.path.text, theorem: ev.request.theorem, folder: ev.request.folder ? process.env.MATH_LAB_LAKE ?? null : null });
function runLean([file], v) {
  if (!file) throw new Problem("write  lab.mjs lean <file> --theorem <name>");
  const { text, told } = input(file), r = lean.check({ text, theorem: v.theorem, folder: v.folder ? path.resolve(v.folder) : null, seconds: Number(v.seconds) || 300 });
  const claim = v.claim ? `${v.claim}   formally: ${(r.readable ?? r.statement).replace(/\s+/g, " ").slice(0, 600)}` : (r.readable ?? r.statement).replace(/\s+/g, " ").slice(0, 900) || r.name;
  const strength = r.verdict === "pass" ? "proof" : "none", assumes = r.verdict === "pass" ? [`the formal statement of ${r.name} says the same as the claim in words`] : [];
  const ev = r.verdict === "undecided" || (v["no-record"] && !v.evidence) ? null : evidence("lean", { request: { cmd: "lean", path: { file: told.name, text }, theorem: r.name, folder: !!v.folder }, inputs: [told], claim, verdict: r.verdict, strength, headline: r.headline, covers: `the theorem ${r.name}`, assumes, details: { statement: r.statement, readable: r.readable ?? "", axioms: r.axioms ?? [], notes: r.lines }, key: [r.verdict, r.statement] }, { project: v.evidence, by: v.by, record: !v["no-record"] });
  if (!v["no-record"]) log({ tool: "lean", verdict: r.verdict, text: `${r.name}: ${r.headline}`.slice(0, 200), by: v.by });
  if (v.json) say(JSON.stringify({ ...r, claim: v.claim ?? "", strength, assumes, evidence: ev?.id ?? null }));
  else {
    say(r.headline);
    for (const l of r.lines) say(`  ${l}`);
    if (r.statement) say(`  in words: ${v.claim ?? "(give the claim with --claim, to put it beside the formal statement)"}\n  formally: ${r.readable ?? r.statement}`);
    if (r.readable) say(`  without the file's own notation: ${r.statement}`);
    say(`Verdict: ${r.verdict}, strength: ${strength}${ev ? `, evidence: ${ev.id}` : ""}`);
    say(r.verdict === "pass" ? "Next: somebody else compares the two statements word by word: missing conditions, natural numbers that stop at 0, division by zero that gives 0. Then  map read ... --by <name>." : "Next: repair the proof, then check again.");
  }
  return { pass: 0, fail: 1, undecided: 2 }[r.verdict];
}

function verify([id], v) {
  const ev = findEvidence(id, v.evidence ?? process.cwd());
  if (!ev) throw new Problem(`there is no evidence ${id}`);
  const wrong = audit.flaw(ev, v.evidence ?? process.cwd()), odd = !wrong && !v.trust && audit.stranger(ev);
  if (odd) throw new Problem(odd);
  const r = wrong ? { same: false, why: wrong } : audit.again(ev, { recheck, lean: leanAgain });
  if (v.json) say(JSON.stringify({ id: ev.id, stands: r.same, why: r.why ?? "" }));
  else say(r.same ? `${{ pass: "It stands", fail: "It stands that this is wrong or failed" }[ev.verdict] ?? "It stands as not settled"}: ${ev.claim}\nThe work was done again, with the same outcome (${ev.verdict}, ${ev.strength}).` : `It does not stand: ${r.why}\nNext: run the tool again and settle the lemma with the new evidence.`);
  return r.same ? 0 : 1;
}

/** The map as it is now, with all it rests on. Every proof is done again first. */
function exportMap([name], v) {
  if (!name || !v.evidence) throw new Problem("write  lab.mjs export <map> --evidence <project>");
  if (!fs.existsSync(v.evidence)) throw new Problem(`there is no folder ${v.evidence}`);
  const m = maps.load(name);
  if (!m) throw new Problem(`there is no map ${name}`);
  const dir = path.join(v.evidence, "mnm-evidence", "math-lab"), { file: _, ...body } = m;
  let bad = 0;
  for (const [id, l] of Object.entries(body.lemmas)) {
    if (!l.evidence) continue;
    const ev = findEvidence(l.evidence.id, v.evidence);
    if (!ev) { say(`  ${id}: its evidence ${l.evidence.id} is gone`); bad++; continue; }
    const redo = l.state === "proved" || l.state === "broken", wrong = audit.flaw(ev, v.evidence) || (redo && !v.trust && audit.stranger(ev)), r = wrong ? { same: false, why: wrong } : redo ? audit.again(ev, { recheck, lean: leanAgain }) : { same: true };
    l.again = { ok: r.same, why: r.why ?? "", at: now() };
    if (!r.same) bad++;
    say(`  ${id}: ${redo ? (r.same ? "done again, same outcome" : `DOES NOT STAND: ${r.why}`) : "evidence is unchanged"}`);
    const { file: _f, ...clean } = ev;
    write(path.join(dir, `${ev.id}.json`), JSON.stringify(clean, null, 1));
  }
  const out = { format: 1, mod: "math-lab", kind: "map", ...body, at: now() };
  out.seal = seal(out);
  write(path.join(dir, `map-${m.name.toLowerCase()}.json`), JSON.stringify(out, null, 1));
  const at = settle(m.lemmas);
  say(`Written to mnm-evidence/math-lab/map-${m.name.toLowerCase()}.json. ${m.goal} is ${at[m.goal].real}${at[m.goal].assumes.length ? `, given ${at[m.goal].assumes.join(", ")}` : ""}.${bad ? ` ${bad} piece${bad === 1 ? "" : "s"} of evidence did not stand: settle those lemmas anew and export again.` : ""}`);
  return bad ? 1 : 0;
}
function reject([id], v) {
  if (!id || !v.evidence || (v.why ?? "").length < 10) throw new Problem('write  lab.mjs reject <evidence id> --evidence <project> --why "what was done instead"');
  const ev = findEvidence(id, v.evidence);
  if (!ev) throw new Problem(`there is no evidence ${id}`);
  const out = { format: 1, mod: "math-lab", kind: "rejected", evidence: ev.id, claim: ev.claim, why: v.why.slice(0, 1000), by: v.by, at: now() };
  out.seal = seal(out);
  write(path.join(v.evidence, "mnm-evidence", "math-lab", `rejected-${ev.id}.json`), JSON.stringify(out, null, 1));
  say("Noted: the claim was given up.");
  return 0;
}
function check([folder], v) {
  const r = audit.project(path.resolve(folder ?? "."));
  if (v.json) say(JSON.stringify({ problems: r.problems, notes: r.notes, maps: r.maps.length, evidence: r.evidence }));
  else { say(!r.maps.length && !r.evidence && !r.problems.length ? "No maths evidence in this project." : r.problems.length ? `${r.problems.length} problem${r.problems.length === 1 ? "" : "s"}:` : `Fine: ${r.maps.length} map${r.maps.length === 1 ? "" : "s"}, ${r.evidence} piece${r.evidence === 1 ? "" : "s"} of evidence.`); for (const p of r.problems) say(`  ${p}`); for (const n of r.notes) say(`  note: ${n}`); }
  return r.problems.length ? 1 : 0;
}

function main() {
  const { values: v, positionals: [cmd, ...rest] } = parseArgs({ allowPositionals: true, options: opts });
  if (v.help || !cmd) { say(HELP); return v.help ? 0 : 3; }
  if (cmd === "demo") { if (v.remove) { removeDemo(); say("The example is gone. Your own records were not touched."); } else { demo(); say("The example is on the dashboard, marked as one. Take it away with  lab.mjs demo --remove"); } return 0; }
  const run = { map, lean: runLean, verify, export: exportMap, reject, check }[cmd];
  if (cmd === "board") { say(JSON.stringify(board(records(path.join(root(), "bounds"))))); return 0; }
  if (!run) throw new Problem(`unknown command ${cmd}. See --help.`);
  return run(rest, v);
}
try { process.exitCode = main(); } catch (e) { if (!(e instanceof Problem) && e.code !== "ENOENT" && !String(e.code).startsWith("ERR_PARSE_ARGS")) throw e; console.error(`error: ${e.message}`); process.exitCode = 3; }
