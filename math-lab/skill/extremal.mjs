#!/usr/bin/env node
// Extremal search: pushes a lower and an upper bound together. Finds come from annealing and SAT, "impossible" from SAT with a written proof, and every bound is checked by lib/verify.mjs before it counts.
import zlib from "node:zlib";
import { parseArgs } from "node:util";
import path from "node:path";
import { evidence, input, log, now, Problem, records, root, sha, write } from "./lib/store.mjs";
import { anneal, clauses, colours, gather, instance, turned } from "./lib/problems.mjs";
import { solve } from "./lib/sat.mjs";
import { formula, kindOf, verify } from "./lib/verify.mjs";

const HELP = `Best graphs, codes, colourings and sets: a lower bound with an example and an upper bound with a proof, both checked by a separate verifier.

  extremal.mjs ramsey 3 4            least n so that every colouring of K_n has a clique of 3 or of 4 in its colour (more sizes: more colours)
  extremal.mjs vdw 3 4               the same for arithmetic progressions in 1..n (van der Waerden)
  extremal.mjs schur 3               greatest n so that 1..n has 3 colours without x + y = z in one
  extremal.mjs code 6 3              most binary words of length 6 that differ in 3 or more places
  extremal.mjs cyclefree 8 --cycles 4      most edges on 8 vertices without a cycle of 4 (several: 3,4)
  extremal.mjs sidon 20              most numbers of 1..20 with all pair sums different
  extremal.mjs progfree 20 3         most numbers of 1..20 without 3 in an arithmetic progression
  extremal.mjs chromatic graph.txt   fewest colours, a line "a b" for each edge (or more names on a line: a set that may not be one-coloured)
  extremal.mjs largest sets.txt      most elements so that no line's set is chosen whole; first line "elements a b c .." for those in no set
  extremal.mjs cite "R(4,5)" --upper 25 --source "McKay, Radziszowski 1995"     a bound from the literature, shown as cited, not checked
  extremal.mjs board                 all bounds so far
  extremal.mjs selftest

options: --seconds 60   --json   --evidence <project>   --by <name>   --no-record   --seed 1   --name "my graph" (for chromatic and largest)
Exit codes: 0 the exact value is settled, 2 a gap is left, 1 a check failed, 3 bad input.`;

const NAME = { ramsey: (p) => `R(${p.sizes})`, vdw: (p) => `W(${p.sizes})`, schur: (p) => `S(${p.colours})`, code: (p) => `A(${p.n},${p.d})`, cyclefree: (p) => `ex(${p.n}; ${p.cycles.map((c) => `C${c}`)})`, sidon: (p) => `Sidon(${p.n})`, progfree: (p) => `r${p.k}(${p.n})`, chromatic: (p) => `chromatic(${p.name})`, largest: (p) => `largest(${p.name})` };
const MEANS = { ramsey: "least n where a one-coloured clique can't be avoided", vdw: "least n where a one-coloured progression can't be avoided", schur: "greatest n that can be coloured without x + y = z", code: "most code words", cyclefree: "most edges without these cycles", sidon: "most numbers with different sums", progfree: "most numbers without a progression", chromatic: "fewest colours", largest: "most elements" };
export const nameOf = (family, p) => NAME[family](p);

/** Works on both bounds until they meet or time is up. Every bound went through the verifier. */
export function push(family, p, { seconds = 60, seed = 1, start = 1, told = () => {} } = {}) {
  const began = Date.now(), end = began + seconds * 1000, left = () => end - Date.now(), best = { lower: null, upper: null }, trail = [], kind = kindOf(family);
  const take = (cert) => {
    const v = verify(cert, { until: Date.now() + Math.max(20000, seconds * 1000) });
    if (!v.ok) { if (v.late) return false; throw new Error(`the verifier refused a ${cert.how} for ${nameOf(family, p)}: ${v.why}`); }
    const old = best[v.side], better = !old || (v.side === "lower" ? v.value > old.value : v.value < old.value);
    if (better) { best[v.side] = { value: v.value, how: cert.how, why: v.why, cert }; trail.push([Date.now() - began, best.lower?.value ?? null, best.upper?.value ?? null]); told(v.side, v.value, cert.how); }
    return true;
  };
  const met = () => best.lower && best.upper && best.lower.value === best.upper.value;
  const f = formula(family, p);
  if (f) take({ family, params: p, how: "formula" });
  let turn = seed;

  if (kind === "largest") {
    const inst = instance(family, p), found = (set) => take({ family, params: p, n: set.length, how: "witness", chosen: set });
    found([]);
    for (let slice = Math.min(400, seconds * 50); !met() && left() > 0; slice *= 2) {
      const set = gather(inst, best.upper.value, Math.min(end, Date.now() + slice), turn++);
      if (set.length > best.lower.value) found(set);
      if (met()) break;
      // The size just above what is known decides most. If that is too hard, a bigger one is easier to rule out.
      for (const size of new Set([best.lower.value + 1, Math.ceil((best.lower.value + best.upper.value + 1) / 2), best.upper.value])) {
        if (left() <= 0 || size <= best.lower.value || size > best.upper.value || inst.E * size > 400000) continue;
        const c = clauses(inst, size), r = solve(c.vars, c.clauses, { until: Math.min(end, Date.now() + slice), seed: turn });
        if (r.state === "sat") found(Array.from({ length: inst.E }, (_, i) => i + 1).filter((e) => r.model[e]).slice(0));
        else if (r.state === "unsat") { take({ family, params: p, n: size, how: "unsat", proof: r.proof }); break; }
      }
    }
    return { best, trail, met: met() };
  }

  if (kind === "colours") {
    const q = cliqueOf(p);
    let k = Math.max(1, q.length);
    if (q.length > 1) take({ family, params: p, n: q.length - 1, how: "unsat", clique: q, proof: "0" });
    else take({ family, params: p, n: 0, how: "unsat", clique: q.slice(0, 1), proof: "0" });
    for (let slice = Math.min(2000, seconds * 100); !met() && left() > 0;) {
      const inst = instance(family, p, k), c = clauses(inst), units = q.map((e, i) => [k === 2 ? (i ? -e : e) : (e - 1) * k + i + 1]);
      const r = solve(c.vars, [...c.clauses, ...units], { until: Math.min(end, Date.now() + slice), seed: turn++ });
      if (r.state === "sat") { take({ family, params: p, n: k, how: "witness", colours: colours(inst, r.model) }); continue; }
      if (r.state === "unsat") { take({ family, params: p, n: k, how: "unsat", clique: q, proof: r.proof }); k++; continue; }
      const t = anneal(inst, Math.min(end, Date.now() + slice), turn++);
      if (t) { take({ family, params: p, n: k, how: "witness", colours: t }); continue; }
      for (let more = k + 1; left() > 0 && (!best.upper || more < best.upper.value); more++) { const j = instance(family, p, more), t2 = anneal(j, Math.min(end, Date.now() + slice), turn++); if (t2) { take({ family, params: p, n: more, how: "witness", colours: t2 }); break; } }
      slice *= 2;
    }
    return { best, trail, met: met() };
  }

  // The first n that can't be coloured. Every size below it can.
  const step = family === "schur" ? 0 : 1;
  const colour = (n, ms) => {
    const inst = instance(family, p, n);
    if (inst.turn && n > 2) { const t = turned(inst), c = clauses(t), r = solve(c.vars, c.clauses, { until: Math.min(end, Date.now() + ms), proof: false }); if (r.state === "sat") return t.back(colours(t, r.model)); }
    return anneal(inst, Math.min(end, Date.now() + ms), turn++);
  };
  const paint = (n, text) => take({ family, params: p, n, how: "witness", colours: text });
  const refuse = (n, ms) => { const inst = instance(family, p, n), c = clauses(inst), r = solve(c.vars, c.clauses, { until: Math.min(end, Date.now() + ms), seed: turn++ }); if (r.state === "unsat") take({ family, params: p, n, how: "unsat", proof: r.proof }); if (r.state === "sat") paint(n, colours(inst, r.model)); return r.state; };
  let n = Math.max(1, start - 1);
  try {
    for (let misses = 0; left() > 0 && !met(); n++) {
      const t = colour(n, Math.min(700, seconds * 40));
      if (t) { paint(n, t); misses = 0; continue; }
      if (refuse(n, Math.min(700, seconds * 40)) !== "unknown") continue;
      if (++misses > 2) break;
    }
    for (let slice = Math.min(3000, seconds * 100); left() > 0 && !met(); slice *= 2) {
      const at = (best.lower?.value ?? 1) + 1 - step; // the smallest size that isn't settled
      const t = colour(at, slice);
      if (t) { paint(at, t); continue; }
      for (let m = at; left() > 0 && m - 1 + step < (best.upper?.value ?? Infinity) && m < at + 12; m += m === at ? 1 : 2) if (refuse(m, slice) !== "unknown") break;
    }
  } catch (e) { if (!(e instanceof RangeError)) throw e; if (!best.lower) throw new Problem(e.message); }
  return { best, trail, met: met() };
}

function cliqueOf(p) { // greedy, from every start: a lower bound and a safe symmetry
  const near = Array.from({ length: p.elements + 1 }, () => new Set());
  for (const s of p.sets) if (s.length === 2) { near[s[0]].add(s[1]); near[s[1]].add(s[0]); }
  let best = [];
  for (let v = 1; v <= Math.min(p.elements, 400); v++) {
    const q = [v]; let left = [...near[v]];
    while (left.length) { const u = left.reduce((a, b) => (left.filter((x) => near[b].has(x)).length > left.filter((x) => near[a].has(x)).length ? b : a)); q.push(u); left = left.filter((x) => near[u].has(x)); }
    if (q.length > best.length) best = q;
  }
  return best;
}

const KEEP = 4e6; // a proof longer than this, packed, isn't kept
/** Proofs are packed for the file. */
export const pack = (cert) => { if (typeof cert.proof !== "string") return cert; const { proof, ...rest } = cert, packed = zlib.gzipSync(proof, { level: 9 }).toString("base64"); return packed.length > KEEP ? { ...rest, tooLong: sha(proof) } : { ...rest, packed }; };
export const unpack = (cert) => { if (typeof cert?.packed !== "string") return cert; const { packed, ...rest } = cert; return { ...rest, proof: zlib.gunzipSync(Buffer.from(packed, "base64"), { maxOutputLength: 200e6 }).toString() }; };
/** Checks the certificates in a piece of evidence again. */
export function recheck(ev, until = Infinity) {
  const seen = (ev.details?.certs ?? []).map((c) => { try { return { ...verify(unpack(c), { until }), wrote: c.side && [c.side, c.value] }; } catch (e) { return { ok: false, why: e.message }; } });
  const key = ["pass", ...seen.map((s) => `${s.side} ${s.value}`)], same = seen.length > 0 && seen.every((s) => s.ok) && JSON.stringify(key) === JSON.stringify(ev.key);
  return { same, late: seen.some((s) => s.late), why: seen.find((s) => !s.ok)?.why ?? (same ? "" : "the certificates show other bounds than the evidence says") };
}

function sets(file, kind) {
  const { text, told } = input(file), names = new Map(), lines = [], id = (s) => { if (!names.has(s)) names.set(s, names.size + 1); return names.get(s); };
  for (const raw of text.split(/\r?\n/)) {
    const w = raw.replace(/#.*/, "").trim().split(/[\s,]+/).filter(Boolean);
    if (!w.length) continue;
    if (w[0] === "elements") { w.slice(1).forEach(id); continue; }
    const s = [...new Set(w.map(id))];
    if (s.length < (kind === "chromatic" ? 2 : 1)) throw new Problem(`a line needs two different names: ${raw.slice(0, 60)}`);
    lines.push(s.sort((a, b) => a - b));
  }
  if (!names.size) throw new Problem("the file has no sets");
  return { told, elements: names.size, sets: [...new Map(lines.map((s) => [s.join(), s])).values()], names: [...names.keys()].map((n) => n.slice(0, 40)) };
}

function read(family, rest, v) {
  const n = rest.map(Number);
  if (["chromatic", "largest"].includes(family)) {
    if (rest.length !== 1) throw new Problem(`${family} needs one file`);
    const { told, names, ...p } = sets(rest[0], family), mark = sha(JSON.stringify([p.elements, p.sets])).slice(0, 4); // two files may have one name
    return { p: { ...p, name: (v.name ?? path.parse(rest[0]).name).replace(/[^\w .-]/g, "").slice(0, 40) + `-${mark}` }, inputs: [told], names };
  }
  if (n.some((x) => !Number.isInteger(x) || x < 1)) throw new Problem("the sizes are whole numbers from 1");
  const p = { ramsey: { sizes: n }, vdw: { sizes: n }, schur: { colours: n[0] }, code: { n: n[0], d: n[1] }, cyclefree: { n: n[0], cycles: (v.cycles ?? "").split(",").filter(Boolean).map(Number) }, sidon: { n: n[0] }, progfree: { n: n[0], k: n[1] ?? 3 } }[family];
  if (family === "ramsey") p.sizes.sort((a, b) => a - b);
  return { p, inputs: [] };
}

export function main(argv) {
  const { values: v, positionals: [cmd, ...rest] } = parseArgs({ args: argv, allowPositionals: true, options: { seconds: { type: "string", default: "60" }, seed: { type: "string", default: "1" }, cycles: { type: "string" }, name: { type: "string" }, json: { type: "boolean" }, evidence: { type: "string" }, by: { type: "string", default: "" }, "no-record": { type: "boolean" }, upper: { type: "string" }, lower: { type: "string" }, source: { type: "string" }, help: { type: "boolean", short: "h" } } });
  if (v.help || !cmd) { console.log(HELP); return v.help ? 0 : 3; }
  if (cmd === "selftest") return selftest();
  if (cmd === "board") { const b = board(records(path.join(root(), "bounds"))); console.log(v.json ? JSON.stringify(b) : b.map((x) => `${x.problem}: ${x.lower ?? "?"} to ${x.upper ?? "?"}${x.settled ? ", settled" : ""}${x.clash ? "  THE BOUNDS CONTRADICT EACH OTHER" : ""}`).join("\n") || "No bounds yet."); return 0; }
  if (cmd === "cite") {
    const side = v.upper ? "upper" : "lower", value = Number(v[side]);
    if (!rest[0] || !Number.isInteger(value) || !v.source) throw new Problem('write  cite "R(4,5)" --upper 25 --source "who, when"');
    write(path.join(root(), "bounds", `cite-${sha(`${rest[0]}${side}${value}${v.source}`).slice(0, 12)}.json`), { problem: rest[0].slice(0, 60), means: "", side, value, how: "cited", source: v.source.slice(0, 160), by: v.by, at: now() });
    log({ tool: "extremal", verdict: "pass", text: `${rest[0].slice(0, 60)}: ${side} bound ${value}, cited from ${v.source.slice(0, 80)}`, by: v.by });
    console.log(`Noted: ${rest[0]} has the ${side} bound ${value} by ${v.source}. It shows as cited: this tool hasn't checked it, and a proof can't rest on it unless the claim says so.`);
    return 0;
  }
  if (!kindOf(cmd)) throw new Problem(`unknown command ${cmd}. See --help.`);
  const seconds = Number(v.seconds);
  if (!(seconds >= 1 && seconds <= 86400)) throw new Problem("--seconds: from 1 to 86400");
  const { p, inputs, names } = read(cmd, rest, v), name = nameOf(cmd, p);
  if (formula(cmd, p) === null && verify({ family: cmd, params: p, n: 0, how: "none" }).why.startsWith("unknown")) throw new Problem(`these numbers are out of range for ${cmd}. See --help.`);
  let r, quiet = Date.now();
  try { r = push(cmd, p, { seconds, seed: Number(v.seed) || 1, told: (side, value, how) => { if (!v.json && Date.now() - quiet > 1500) quiet = Date.now(), console.log(`  ${side} bound ${value} (${how === "unsat" ? "proof that more is impossible" : how === "witness" ? "example found" : "formula"})`); } }); }
  catch (e) { if (e instanceof RangeError) throw new Problem(e.message); throw e; }
  const lo = r.best.lower, hi = r.best.upper, sides = [["lower", lo], ["upper", hi]].filter(([, b]) => b), certs = sides.map(([side, b]) => ({ ...pack(b.cert), side, value: b.value }));
  const kept = certs.filter((c) => !c.tooLong), dropped = certs.length - kept.length;
  const say = (s) => (s.length === 2 && s[0].value === s[1].value ? `${name} = ${s[0].value}` : s.length === 2 ? `${s[0].value} <= ${name} <= ${s[1].value}` : `${name} ${s[0].side === "lower" ? ">=" : "<="} ${s[0].value}`);
  const claim = kept.length ? say(kept) : name, headline = r.met ? `${name} = ${lo.value}. Settled: an example and a proof, both checked.` : `${name} is ${lo ? `at least ${lo.value}` : "unknown below"} and ${hi ? `at most ${hi.value}` : "has no upper bound yet"}.`;
  let ev = null;
  if (kept.length && (!v["no-record"] || v.evidence)) ev = evidence("extremal.mjs", { request: { cmd: "recheck" }, inputs, claim, verdict: "pass", strength: "proof", headline: claim, covers: MEANS[cmd], details: { certs: kept, ...(names ? { names: names.slice(0, 5000) } : {}) }, key: ["pass", ...kept.map((c) => `${c.side} ${c.value}`)] }, { project: v.evidence, by: v.by, record: !v["no-record"] });
  if (!v["no-record"]) {
    for (const [side, b] of sides) write(path.join(root(), "bounds", `${(ev?.id ?? `extremal-${sha(now() + Math.random()).slice(0, 10)}`)}-${side}.json`), { problem: name, means: MEANS[cmd], side, value: b.value, how: b.how, kept: !certs.find((c) => c.side === side).tooLong, evidence: ev?.id ?? "", by: v.by, at: now(), trail: r.trail.slice(-40) });
    log({ tool: "extremal", verdict: r.met ? "pass" : "undecided", text: headline.slice(0, 200), by: v.by });
  }
  const next = r.met ? "" : `Give it more --seconds or another --seed. ${lo && hi && hi.how !== "unsat" ? "The upper bound is only a formula so far. " : ""}For a known better bound use cite.`;
  if (v.json) console.log(JSON.stringify({ verdict: r.met ? "pass" : "undecided", problem: name, lower: lo && { value: lo.value, how: lo.how, why: lo.why }, upper: hi && { value: hi.value, how: hi.how, why: hi.why }, headline, evidence: ev?.id ?? null, next }));
  else {
    console.log(headline);
    for (const [side, b] of sides) console.log(`  ${side} ${b.value}: ${b.why}${b.cert.colours && b.cert.colours.length <= 400 ? `\n    colours: ${b.cert.colours}` : b.cert.chosen && b.cert.chosen.length <= 60 ? `\n    chosen: ${b.cert.chosen.map((e) => (names ? names[e - 1] : cmd === "code" ? (e - 1).toString(2).padStart(p.n, "0") : e)).join(" ")}` : ""}`);
    if (dropped) console.log("  one proof was checked but is too long to keep, so the evidence holds only the other bound");
    console.log(`Verdict: ${r.met ? "settled" : "a gap is left"}, strength: proof for each bound shown${ev ? `, evidence: ${ev.id}` : ""}`);
    if (next) console.log(`Next: ${next}`);
  }
  return r.met ? 0 : 2;
}

/** The best bounds for each problem and how they moved. */
export function board(all) {
  const by = new Map();
  for (const b of all) if (typeof b.problem === "string" && Number.isInteger(b.value) && ["lower", "upper"].includes(b.side)) by.set(b.problem, [...(by.get(b.problem) ?? []), b]);
  return [...by].map(([problem, list]) => {
    list.sort((a, b) => (a.at < b.at ? -1 : a.at > b.at ? 1 : 0));
    let lower = null, upper = null; const best = {}, history = [];
    for (const b of list) {
      if (b.side === "lower" ? lower === null || b.value > lower : upper === null || b.value < upper) { if (b.side === "lower") lower = b.value; else upper = b.value; best[b.side] = b; }
      const z = history.at(-1);
      if (!z || z[1] !== lower || z[2] !== upper) history.push([b.at, lower, upper]);
    }
    const note = (b) => b && { how: b.how, source: b.source ?? "", evidence: b.evidence ?? "", by: b.by ?? "" };
    return { problem, means: list.find((b) => b.means)?.means ?? "", lower, upper, settled: lower !== null && lower === upper, clash: lower !== null && upper !== null && lower > upper, low: note(best.lower), high: note(best.upper), history, trail: list.findLast((b) => b.trail?.length > 1)?.trail ?? [], at: list.at(-1).at };
  }).sort((a, b) => (a.at < b.at ? 1 : -1));
}

function selftest() {
  // Published values: Radziszowski's survey of small Ramsey numbers; OEIS A005346, A045652, A005864, A006855, A006856, A003002 and A003022.
  const known = [["ramsey", { sizes: [3, 3] }, 6], ["ramsey", { sizes: [3, 4] }, 9], ["ramsey", { sizes: [3, 5] }, 14], ["ramsey", { sizes: [3, 3, 3] }, 17], ["vdw", { sizes: [3, 3] }, 9], ["vdw", { sizes: [3, 4] }, 18], ["vdw", { sizes: [3, 3, 3] }, 27], ["vdw", { sizes: [4, 4] }, 35], ["schur", { colours: 2 }, 4], ["schur", { colours: 3 }, 13],
    ["code", { n: 5, d: 3 }, 4], ["code", { n: 6, d: 3 }, 8], ["code", { n: 7, d: 3 }, 16], ["cyclefree", { n: 6, cycles: [4] }, 7], ["cyclefree", { n: 8, cycles: [4] }, 11], ["cyclefree", { n: 7, cycles: [3] }, 12], ["cyclefree", { n: 7, cycles: [3, 4] }, 8], ["sidon", { n: 18 }, 6], ["sidon", { n: 17 }, 5], ["progfree", { n: 14, k: 3 }, 8], ["progfree", { n: 20, k: 3 }, 9]];
  const petersen = []; for (let i = 0; i < 5; i++) petersen.push([i + 1, ((i + 1) % 5) + 1], [i + 1, i + 6], [i + 6, ((i + 2) % 5) + 6]);
  known.push(["chromatic", { name: "Petersen", elements: 10, sets: petersen }, 3], ["largest", { name: "Petersen", elements: 10, sets: petersen }, 4]);
  const bad = [];
  let right = 0;
  const kept = [];
  for (const [f, p, want] of known) { const r = push(f, p, { seconds: 25 }); if (r.met && r.best.lower.value === want) { right++; kept.push(r.best.lower.cert, r.best.upper.cert); } else bad.push(`${nameOf(f, p)}: ${r.best.lower?.value} to ${r.best.upper?.value}, ${want} is right`); }
  // The verifier has to refuse certificates that were tampered with.
  let refused = 0, tried = 0;
  const no = (cert, what) => { tried++; const v = verify(cert); if (v.ok) bad.push(`the verifier let through: ${what}`); else refused++; };
  for (const c of kept) {
    const name = nameOf(c.family, c.params);
    if (c.how === "witness" && c.colours) { no({ ...c, colours: "0".repeat(c.colours.length) }, `one colour for ${name}`); no({ ...c, colours: c.colours.slice(1) }, `a missing colour for ${name}`); }
    if (c.how === "witness" && c.chosen) { no({ ...c, n: c.n + 1, chosen: [...c.chosen, c.chosen[0]] }, `a doubled element for ${name}`); const spare = Array.from({ length: 200 }, (_, i) => i + 1).find((e) => !c.chosen.includes(e)); no({ ...c, n: c.n + 1, chosen: [...c.chosen, spare] }, `one more for ${name}`); }
    if (c.how === "unsat" && c.proof.length > 1) { no({ ...c, n: c.family === "chromatic" ? c.n + 1 : c.n - 1 }, `the proof for a true size of ${name}`); if (c.proof.split("\n").length > 4) no({ ...c, proof: "0" }, `"0" as a proof for ${name}`); }
    if (c.how === "unsat") no({ ...c, n: c.family === "chromatic" ? 9 : 1, proof: "0" }, `a size that surely exists for ${name}`);
  }
  console.log([`extremal.mjs selftest: ${bad.length ? "FAILED" : "fine"}`, `known values settled with certificates: ${right} of ${known.length}`, `tampered certificates refused: ${refused} of ${tried}`, ...bad].join("\n"));
  return bad.length ? 1 : 0;
}

if (process.argv[1] && path.resolve(process.argv[1]) === import.meta.filename) {
  try { process.exitCode = main(process.argv.slice(2)); } catch (e) { if (!(e instanceof Problem) && e.code !== "ENOENT" && !String(e.code).startsWith("ERR_PARSE_ARGS")) throw e; console.error(`error: ${e.message}`); process.exitCode = 3; }
}
