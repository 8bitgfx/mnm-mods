// Example data for the dashboard, in a folder of its own, so that it never mixes with real records.
import fs from "node:fs";
import path from "node:path";
import { digest, Problem, root, write } from "./store.mjs";

export const home = () => path.join(root(), "demo");
const MINE = new Set(["maps", "bounds", "found", "sequences", "activity.jsonl"]);
/** Only a folder with nothing in it but the example is removed: the data folder can be set to any place. */
export function removeDemo() {
  let names = []; try { names = fs.readdirSync(home()); } catch {}
  const other = names.find((n) => !MINE.has(n) && !/^\..+\.tmp$/.test(n));
  if (other) throw new Problem(`${home()} has something in it that isn't the example (${other}), so it stays`);
  fs.rmSync(home(), { recursive: true, force: true });
}

/** Example ages count back from `at`, so the example always looks fresh. */
export function demo(at = Date.now()) {
  removeDemo();
  const ago = (minutes) => new Date(at - minutes * 60000).toISOString().replace(/\.\d+Z$/, "Z"), base = home();
  const ev = (id, claim, verdict = "pass", strength = "proof") => ({ id, tool: id.split("-")[0], claim, verdict, strength, seal: "example" });
  const lemmas = {
    Goal: ["Every colouring of the edges of K9 in red and blue has a red triangle or a blue K4, and K8 has one without: R(3,4) = 9", "argued", ["Upper", "Lower"], { why: "Lower gives a colouring of K8 without either, Upper shows that K9 has none. Together the least such n is 9." }],
    Lower: ["There is a colouring of K8 with no red triangle and no blue K4", "proved", [], { evidence: ev("extremal-demo01", "R(3,4) >= 9"), match: "A colouring for 8 vertices is what R(3,4) >= 9 means" }],
    Upper: ["Every colouring of K9 has a red triangle or a blue K4", "argued", ["Degree", "Parity"], { why: "By Degree every vertex has exactly 3 red edges. Then the red graph has 9 * 3 / 2 edges, which Parity forbids." }],
    Degree: ["Without either, each vertex of K9 has exactly 3 red and 5 blue edges", "argued", ["R33", "Few"], { why: "Four red edges at a vertex give a blue K4 among their ends by Few; six blue ones give a red triangle or a blue triangle by R33, and with the vertex a blue K4." }],
    Parity: ["No graph has an odd number of vertices of odd degree", "proved", [], { evidence: ev("lean-demo02", "handshake lemma"), match: "The formal statement is the handshake lemma for finite graphs", assumes: ["the formal statement of handshake says the same as the claim in words"], stated: [{ what: "the formal statement of handshake says the same as the claim in words", by: "second reader", at: ago(60) }] }],
    R33: ["Every colouring of K6 has a one-coloured triangle", "proved", [], { evidence: ev("hunt-demo03", "g.clique()>=3 or g.independent()>=3 for all graphs with 6 vertices"), match: "A colouring in two colours is a graph and its complement" }],
    Few: ["Red neighbours of one vertex have only blue edges between them", "tested", [], { evidence: ev("hunt-demo04", "red neighbours are joined in blue", "undecided", "test") }],
    Shortcut: ["A vertex with 4 blue edges always gives a blue K4", "broken", [], { evidence: ev("hunt-demo05", "4 blue edges give a blue K4", "fail", "refutation") }],
    Faster: ["Upper follows in two lines from Shortcut", "argued", ["Shortcut"], { why: "Every vertex of K9 has 8 edges, so 4 of them have one colour; take the blue ones and use Shortcut." }],
  };
  let i = 0;
  const hash = Object.fromEntries(Object.entries(lemmas).map(([id, l]) => [id, digest(l[0])]));
  for (const [id, [statement, state, needs, more]] of Object.entries(lemmas)) write(path.join(base, "maps", "ramsey-3-4", `${id}.json`), { id, statement, state, needs, hash: hash[id], on: Object.fromEntries(needs.map((n) => [n, hash[n]])), by: ["Euclid", "Emmy"][i++ % 2], at: ago(90 - i * 8), made: ago(200), ...more });
  write(path.join(base, "maps", "ramsey-3-4", "map", "map.json"), { name: "ramsey-3-4", claim: lemmas.Goal[0], goal: "Goal", by: "Euclid", at: ago(200) });

  const bound = (n, problem, means, side, value, how, minutes, more = {}) => write(path.join(base, "bounds", `demo-${n}.json`), { problem, means, side, value, how, kept: true, evidence: how === "cited" ? "" : `extremal-demo${n}`, by: "Emmy", at: ago(minutes), ...more });
  const least = "least n where a one-coloured clique can't be avoided";
  [["R(4,4)", least, "upper", 20, "formula", 600], ["R(4,4)", least, "lower", 14, "witness", 600], ["R(4,4)", least, "lower", 17, "witness", 420], ["R(4,4)", least, "lower", 18, "witness", 180], ["R(4,4)", least, "upper", 18, "cited", 60, { source: "Greenwood and Gleason 1955" }],
    ["A(8,3)", "most code words", "upper", 28, "formula", 500], ["A(8,3)", "most code words", "lower", 16, "witness", 500], ["A(8,3)", "most code words", "lower", 19, "witness", 300], ["A(8,3)", "most code words", "lower", 20, "witness", 90],
    ["ex(8; C4)", "most edges without these cycles", "upper", 12, "formula", 240], ["ex(8; C4)", "most edges without these cycles", "lower", 10, "witness", 240], ["ex(8; C4)", "most edges without these cycles", "lower", 11, "witness", 200], ["ex(8; C4)", "most edges without these cycles", "upper", 11, "unsat", 120]].forEach((b, n) => bound(n, ...b));

  const found = [["n*n + n + 41 is prime for every n", "n from 0", "n = 40", "every small case", true, true, 150], ["no number is a sum of two cubes in two ways", "numbers from 1 to 2000", "n = 1729: 1 + 1728 and 729 + 1000", "every small case", true, true, 110], ["the late fee rules guarantee: early return is free", "4 rules", "days = 3, paid = true", "loophole", true, false, 45], ["sqrt(n)**2 == n", "n from 0", "n = 2", "every small case", false, true, 20]];
  found.forEach(([claim, where, text, how, exact, smallest, m], n) => write(path.join(base, "found", `demo-${n}.json`), { claim, where, at: ago(m), case: text, how, exact, smallest, evidence: `hunt-demo1${n}`, by: "Emmy" }));
  const seqs = [["1, 2, 5, 14, 42, 132, 429, 1430", "A000108", "Catalan numbers", "", "(-4*n - 6)*a(n) + (n + 3)*a(n+1) = 0", 2, 130], ["1.6449340668482264364724151666460", "", "a constant", "", "x = pi**2 / 6", 0, 70], ["3, 5, 9, 17, 33, 65, 129", "A000051", "a(n) = 2^n + 1", "", "a(n) = 3*a(n-1) - 2*a(n-2)", 3, 30]];
  seqs.forEach(([terms, id, name, via, rule, held, m], n) => write(path.join(base, "sequences", `demo-${n}.json`), { terms, id, name, via, rule, held, evidence: `seq-demo${n}`, by: "Euclid", at: ago(m) }));
  const lines = [[200, "map", "", "ramsey-3-4: new map"], [150, "hunt", "fail", "Broken. Counterexample: n = 40"], [120, "extremal", "pass", "ex(8; C4) = 11. Settled: an example and a proof, both checked."], [74, "duel", "pass", "Every step holds, by exact arithmetic."], [45, "logic", "fail", "Loophole: a case keeps every rule and still breaks early-free."], [22, "map", "fail", "ramsey-3-4: Shortcut open to broken; Faster rest on it"], [8, "certify", "pass", "Certain: exp(pi*sqrt(163)) < 262537412640768744"]];
  write(path.join(base, "activity.jsonl"), `${lines.map(([m, tool, verdict, text]) => JSON.stringify({ at: ago(m), tool, verdict, text, by: ["Euclid", "Emmy"][m % 2] })).join("\n")}\n`);
}
