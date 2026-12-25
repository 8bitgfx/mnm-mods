import assert from "node:assert/strict";
import test from "node:test";
import { circle, fallen, layers, next, outdated, RANK, settle, STATES, under, unstated } from "./skill/lib/graph.mjs";
import { chart, judge } from "./judge.mjs";

const L = (state, needs = [], more = {}) => ({ state, needs, statement: "x", ...more });
const NOW = Date.parse("2026-12-20T12:00:00Z"), at = "2026-12-20T11:00:00Z";
const map = (lemmas, more = {}) => ({ name: "m", claim: "c", goal: "Goal", at, lemmas: Object.fromEntries(Object.entries(lemmas).map(([id, l]) => [id, { at, ...l }])), ...more });
let seed = 5;
const rnd = (n) => (seed = (seed * 48271) % 2147483647) % n;
const some = (n) => { const m = {}; for (let i = 0; i < n; i++) m[`L${i}`] = L(STATES[rnd(6)], Object.keys(m).filter(() => rnd(3) === 0)); return m; };

test("a lemma is never stronger than the weakest one it needs, in 400 random maps", () => {
  for (let t = 0; t < 400; t++) {
    const m = some(9), s = settle(m);
    for (const id of Object.keys(m)) {
      // The same by the plain definition: the least of its own state and of all that is below it, where broken below counts as open.
      const below = [...under(m, id)].map((k) => Math.max(1, RANK[m[k].state])), want = m[id].state === "broken" ? 0 : Math.min(RANK[m[id].state], ...below);
      assert.equal(RANK[s[id].real], want);
      assert.deepEqual([...s[id].assumes].sort(), m[id].state === "broken" ? [] : [id, ...under(m, id)].filter((k) => m[k].state === "assumed" && path(m, id, k)).sort());
    }
  }
});
/** Reaches k without going through something broken, whose own needs no longer matter. */
function path(m, from, to) { return from === to || m[from].needs.some((n) => n === to || (m[n].state !== "broken" && path(m, n, to))); }

test("circles are found before they close, and one in a file doesn't hang or prove anything", () => {
  const m = { a: L("argued", ["b"]), b: L("argued", ["c"]), c: L("argued") };
  assert.deepEqual(circle(m, "c", "a"), ["c", "a", "b", "c"]);
  assert.equal(circle(m, "a", "c"), null);
  assert.deepEqual(circle(m, "a", "a"), ["a", "a"]);
  m.c.needs = ["a"];
  const s = settle(m);
  assert.deepEqual([s.a.real, s.b.real, s.c.real], ["open", "open", "open"]);
  assert.ok(layers(m).length);
});

test("breaking a lemma takes down what rests on it, and nothing else", () => {
  const m = { Goal: L("proved", ["A", "B"]), A: L("proved", ["C"]), B: L("proved"), C: L("broken"), D: L("argued") }, s = settle(m);
  assert.deepEqual([s.Goal.real, s.A.real, s.B.real, s.C.real, s.D.real], ["open", "open", "proved", "broken", "argued"]);
  assert.deepEqual(s.Goal.because, ["A"]);
  assert.deepEqual(fallen(m).map((f) => f.id), ["Goal", "A"]);
});

test("a new wording puts the proofs that use it out of date", () => {
  const m = { Goal: L("proved", ["A"], { on: { A: "old" } }), A: L("proved", [], { hash: "new" }) };
  assert.deepEqual(outdated(m, "Goal"), ["A"]);
  assert.equal(settle(m).Goal.real, "open");
  m.Goal.on.A = "new";
  assert.equal(settle(m).Goal.real, "proved");
});

test("what to attack next: the one weak spot under the goal, broken things first", () => {
  const m = { Goal: L("argued", ["A", "B"]), A: L("argued", ["C"]), B: L("proved"), C: L("open"), Aside: L("open") };
  assert.deepEqual(next(m, "Goal").map((n) => n.id), ["C"]);
  assert.ok(next(m, "Goal")[0].alone);
  m.B.state = "broken";
  assert.equal(next(m, "Goal")[0].id, "B");
  assert.deepEqual(next({ Goal: L("argued", ["A"]), A: L("proved") }, "Goal"), []);
  assert.equal(next({ Goal: L("open", ["A"]), A: L("proved") }, "Goal")[0].goal, true);
});

test("assumptions nobody stated are named, stated ones are not", () => {
  const m = { Goal: L("argued", ["A"], { why: "by A and by Hidden, then QED" }), A: L("assumed"), Hidden: L("open"), P: L("proved", [], { assumes: ["x is not 0"] }) };
  assert.deepEqual(unstated(m).map((u) => u.id), ["Goal", "A", "P"]);
  m.A.stated = [{ what: "we take A for granted" }]; m.P.stated = [{ what: "x is not 0" }]; m.Goal.needs.push("Hidden");
  assert.deepEqual(unstated(m), []);
  assert.deepEqual(unstated({ A1: L("argued", [], { why: "see A12 and A1x and xA" }), A: L("proved") }), []);
});

test("rows: every need is below, nothing is lost, long lines get their own way", () => {
  for (let t = 0; t < 60; t++) {
    const m = some(10), rows = layers(m), y = Object.fromEntries(rows.flatMap((r, i) => r.filter((k) => m[k]).map((k) => [k, i])));
    assert.equal(Object.keys(y).length, 10);
    for (const id of Object.keys(m)) for (const n of m[id].needs) { assert.ok(y[n] < y[id]); for (let i = y[n] + 1; i < y[id]; i++) assert.ok(rows[i].includes(`${id}>${n}`)); }
  }
});

test("the status: worst first, quiet when fine, silent about old maps", () => {
  assert.deepEqual([judge({}, NOW).level, judge({}, NOW).text], ["ok", "No maths yet."]);
  const broke = map({ Goal: L("argued", ["A"]), A: L("broken") }), fine = map({ Goal: L("proved") }), un = map({ Goal: L("argued", ["A"]), A: L("assumed") });
  assert.match(judge({ maps: [broke] }, NOW).text, /A broke, and Goal rests on it/);
  assert.equal(judge({ maps: [broke] }, NOW).level, "warn");
  assert.equal(judge({ maps: [broke] }, NOW + 15 * 86400000).level, "ok");
  assert.match(judge({ maps: [un] }, NOW).text, /nobody stated/);
  assert.equal(judge({ maps: [fine] }, NOW).level, "ok");
  const b = (side, value, how = "witness") => ({ problem: "R(4,4)", side, value, how, at });
  assert.equal(judge({ bounds: [b("lower", 18), b("upper", 18)] }, NOW).level, "ok");
  assert.equal(judge({ maps: [broke], bounds: [b("lower", 19), b("upper", 18)] }, NOW).level, "bad");
});

test("an example never warns, but real trouble still does", () => {
  const broke = map({ Goal: L("argued", ["A"]), A: L("broken") });
  assert.equal(judge({ maps: [broke], demo: true, real: { level: "ok", text: "" } }, NOW).level, "ok");
  assert.equal(judge({ maps: [], demo: true, real: judge({ maps: [broke] }, NOW) }, NOW).level, "warn");
});

test("a lot of work still fits in the room there is", () => {
  const long = "word ".repeat(400), lemmas = { Goal: L("argued", Array.from({ length: 200 }, (_, i) => `L${i}`), { statement: long }) };
  for (let i = 0; i < 200; i++) lemmas[`L${i}`] = L("open", [], { statement: long, why: long, by: long });
  const many = (n, f) => Array.from({ length: n }, (_, i) => f(i));
  const s = judge({ maps: many(6, (i) => map(lemmas, { name: `m${i}`, claim: long })), found: many(300, () => ({ claim: long, case: long, where: long, at })), sequences: many(300, () => ({ terms: long, name: long, rule: long, at })), bounds: many(200, (i) => ({ problem: `p${i % 40}`, side: i % 2 ? "lower" : "upper", value: i % 2 ? i : 1000 - i, how: "cited", source: long, at })), activity: many(300, () => ({ text: long, at })) }, NOW);
  assert.ok(JSON.stringify(s).length < 50000, `${JSON.stringify(s).length}`);
  assert.ok(s.text.length <= 200);
  assert.equal(chart(map(lemmas)).hidden, 141);
});
