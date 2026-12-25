// Example records for tests and pictures, run through the real judge. `node tests/example.mjs` prints the status line the watch would print.
import path from "node:path";
import { pathToFileURL } from "node:url";
import { judge } from "../judge.mjs";

export function records(at = Date.now()) {
  const ago = (minutes) => new Date(at - minutes * 60000).toISOString().replace(/\.\d+Z$/, "Z");
  const ev = (id, claim) => ({ id, tool: id.split("-")[0], claim });
  const map = (name, claim, goal, lemmas, minutes) => ({ name, claim, goal, at: ago(900), lemmas: Object.fromEntries(Object.entries(lemmas).map(([id, [statement, state, needs, more]], i) => [id, { statement, state, needs, by: ["Euclid", "Emmy"][i % 2], at: ago(minutes + i * 6), ...more }])) });
  const ramsey = "Every colouring of the edges of K9 in red and blue has a red triangle or a blue K4, and K8 has one without: R(3,4) = 9";
  const primes = "There are infinitely many primes that leave the remainder 3 when divided by 4", fee = "No order can be charged a late fee twice";
  const maps = [
    map("ramsey-3-4", ramsey, "Goal", {
      Goal: [ramsey, "argued", ["Upper", "Lower"], { why: "Lower gives a colouring of K8 without either, Upper shows that K9 has none. Together the least such n is 9." }],
      Lower: ["There is a colouring of K8 with no red triangle and no blue K4", "proved", [], { evidence: ev("extremal-ex01", "R(3,4) >= 9") }],
      Upper: ["Every colouring of K9 has a red triangle or a blue K4", "argued", ["Degree", "Parity"], { why: "By Degree every vertex has exactly 3 red edges. Then the red graph has 9 * 3 / 2 edges, which Parity forbids." }],
      Degree: ["Without either, each vertex of K9 has exactly 3 red and 5 blue edges", "argued", ["R33", "Few"], { why: "Four red edges at a vertex give a blue K4 among their ends by Few; six blue ones give a red triangle or a blue triangle by R33, and with the vertex a blue K4." }],
      Parity: ["No graph has an odd number of vertices of odd degree", "proved", [], { evidence: ev("lean-ex02", "handshake lemma"), assumes: ["the formal statement says the same as the claim in words"], stated: [{ what: "the formal statement says the same as the claim in words", by: "second reader" }] }],
      R33: ["Every colouring of K6 has a one-coloured triangle", "proved", [], { evidence: ev("hunt-ex03", "g.clique()>=3 or g.independent()>=3 for all graphs with 6 vertices") }],
      Few: ["Red neighbours of one vertex have only blue edges between them", "tested", [], { evidence: ev("hunt-ex04", "red neighbours are joined in blue") }],
      Shortcut: ["A vertex with 4 blue edges always gives a blue K4", "broken", [], { evidence: ev("hunt-ex05", "4 blue edges give a blue K4") }],
    }, 12),
    map("primes-3-mod-4", primes, "Goal", { Goal: [primes, "argued", ["Factor", "New"], { why: "Suppose there are finitely many. New gives one that isn't among them." }], Factor: ["A number with remainder 3 has a prime factor with remainder 3", "proved", [], { evidence: ev("lean-ex06", "factor lemma") }], New: ["4 times the product of them all, minus 1, has a factor that isn't among them", "argued", ["Factor"], { why: "None of them divides it, as each leaves the remainder -1." }] }, 300),
    map("late-fee", fee, "Goal", { Goal: [fee, "proved", [], { evidence: ev("logic-ex07", "fees(order) <= 1") }] }, 700),
  ];
  const least = "least n where a one-coloured clique can't be avoided", words = "most code words", edges = "most edges without these cycles";
  const bounds = [["R(4,4)", least, "upper", 20, "formula", 600], ["R(4,4)", least, "lower", 14, "witness", 600], ["R(4,4)", least, "lower", 17, "witness", 420], ["R(4,4)", least, "lower", 18, "witness", 180], ["R(4,4)", least, "upper", 18, "cited", 160, "Greenwood and Gleason 1955"],
    ["A(8,3)", words, "upper", 28, "formula", 500], ["A(8,3)", words, "lower", 16, "witness", 500], ["A(8,3)", words, "lower", 19, "witness", 300], ["A(8,3)", words, "lower", 20, "witness", 90],
    ["ex(8; C4)", edges, "upper", 12, "formula", 240], ["ex(8; C4)", edges, "lower", 10, "witness", 240], ["ex(8; C4)", edges, "lower", 11, "witness", 200], ["ex(8; C4)", edges, "upper", 11, "unsat", 170]].map(([problem, means, side, value, how, m, source = ""]) => ({ problem, means, side, value, how, source, by: "Emmy", at: ago(m) }));
  const found = [["n*n + n + 41 is prime for every n", "n from 0", "n = 40", "every small case", true, true, 20], ["no number is a sum of two cubes in two ways", "numbers from 1 to 2000", "n = 1729: 1 + 1728 and 729 + 1000", "every small case", true, true, 110], ["the late fee rules guarantee: early return is free", "4 rules", "days = 3, paid = true", "loophole", true, false, 145], ["sqrt(n)**2 == n", "n from 0", "n = 2", "every small case", false, true, 220]].map(([claim, where, text, how, exact, smallest, m], n) => ({ claim, where, case: text, how, exact, smallest, at: ago(m), by: "Emmy", evidence: `hunt-ex1${n}` }));
  const sequences = [["1, 2, 5, 14, 42, 132, 429, 1430", "A000108", "Catalan numbers", "", "(-4*n - 6)*a(n) + (n + 3)*a(n+1) = 0", 2, 30], ["1.6449340668482264364724151666460", "", "a constant", "", "x = pi**2 / 6", 0, 70], ["3, 5, 9, 17, 33, 65, 129", "A000051", "a(n) = 2^n + 1", "", "a(n) = 3*a(n-1) - 2*a(n-2)", 3, 130]].map(([terms, id, name, via, rule, held, m]) => ({ terms, id, name, via, rule, held, at: ago(m) }));
  return { maps, bounds, found, sequences };
}
export const example = (at = Date.now()) => ({ at: new Date(at).toISOString(), ...judge(records(at), at) });
if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) console.log(JSON.stringify(example()));
