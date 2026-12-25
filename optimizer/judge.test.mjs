// node --test optimizer/judge.test.mjs. The mod itself never runs this file.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { judge, percent, picture, together } from "./judge.mjs";
import { example, records as EXAMPLE, SETS } from "./tests/example.mjs";

const here = path.dirname(fileURLToPath(import.meta.url)), NOW = 1e6;
const rec = (o = {}) => ({ id: "r", name: "Round", kind: "routes", state: "done", status: "optimal", value: 100, bound: 100, gap: 0, started: NOW - 100, ended: NOW - 50, history: [[0, null, 80], [1, 110, 90], [2, 100, 100]], check: { verdict: "pass", independent: true, tiny: { cases: 6, agreed: 6 } }, ...o });
const run = (o = {}) => rec({ state: "running", status: undefined, check: undefined, ended: undefined, beat: NOW - 2, limit: 600, ...o });
const says = (r, level, state, text) => { const j = judge(r, NOW); assert.deepEqual([j.level, j.state], [level, state], j.text); if (text) assert.match(j.text, text); };

test("only a proof is called best", () => {
  says(rec(), "ok", "best", /^100, proven best$/);
  says(rec({ status: "feasible", bound: 95, gap: 0.05 }), "ok", "found", /at most 5% better is possible/);
  says(rec({ status: "feasible", bound: null, gap: null }), "ok", "found", /not proven, and no limit is known/);
  says(rec({ value: 0, no_goal: true }), "ok", "best", /keeps every rule/);
});
test("what went wrong", () => {
  says(rec({ check: { verdict: "fail", problems: ["Van 1 carries 12, and holds 10"] } }), "bad", "wrong", /don't use this plan.*Van 1 carries 12/);
  says(rec({ status: "infeasible", value: null, conflict: { found: true, rules: ["a", "b"] } }), "warn", "impossible", /2 rules clash/);
  says(rec({ status: "unbounded", value: null }), "warn", "endless");
  says(rec({ status: "unknown", value: null }), "warn", "none");
  says(rec({ state: "failed", error: "no\u202e file\n" }), "warn", "failed", /error: no file$/);
});
test("a running solve: fine, stuck, or gone", () => {
  says(run(), "ok", "running");
  says(run({ beat: NOW - 300 }), "bad", "dead", /ended without a word 5 minutes ago; its best plan so far is kept/);
  says(run({ started: NOW - 400, value: null, bound: null, gap: null, history: [] }), "warn", "stuck", /no plan yet/);
  says(run({ started: NOW - 200, value: null, bound: null, gap: null, history: [] }), "ok", "running");
  says(run({ started: NOW - 7200, limit: 14400, gap: 0.03 }), "warn", "stuck", /nothing better for 2 hours|nothing better for 120 minutes/);
  says(run({ started: NOW - 1200, limit: 14400, gap: 0.03 }), "ok", "running");
  says(run({ started: NOW - 700, limit: 600, step: "checking" }), "ok", "running", /checking/);
});
test("the worst comes first, and old troubles stay quiet", () => {
  const bad = rec({ name: "Bad", check: { verdict: "fail", problems: ["x"] } });
  assert.match(together([rec(), bad, rec({ status: "infeasible", value: null })], NOW).text, /^Bad: .* 1 more need a look\.$/);
  assert.equal(together([bad], NOW).level, "bad");
  assert.equal(together([{ ...bad, ended: NOW - 200000 }], NOW).level, "ok");
  assert.deepEqual(together([rec({ name: "New" }), run({ name: "Runs", started: NOW - 200 }), bad], NOW).data.problems.map((p) => p.name), ["Bad", "Runs", "New"]);
  assert.equal(together([], NOW).text, "No plans at the moment.");
});
test("it stays under 50 KB, and strange records do no harm", () => {
  const big = { type: "routes", depot: [0, 0], routes: Array(40).fill({ name: "Van", stops: Array(90).fill(["A long name of a stop, much too long", 12.345678, 98.76543]) }) };
  const all = together(Array.from({ length: 60 }, (_, i) => rec({ id: `p${i}`, picture: big, history: Array.from({ length: 200 }, (_, k) => [k, 1000 - k, k]), costly: Array(50).fill({ rule: "x".repeat(500), without: 3 }) })), NOW);
  assert.ok(Buffer.byteLength(JSON.stringify(all.data)) <= 46000);
  assert.ok(all.data.problems.length + all.data.more === 60);
  for (const odd of [{}, { value: "9", history: "x", check: 3, conflict: [], pareto: { points: "no" }, picture: { type: "gantt", bars: [null, 4] } }, { goals: { a: null }, name: { x: 1 }, picture: "x" }]) assert.doesNotThrow(() => together([odd], NOW));
  assert.equal(picture({ type: "<script>" }), null);
  assert.deepEqual([percent(0), percent(0.0001), percent(0.0456), percent(0.31)], ["0%", "less than 0.1%", "4.6%", "31%"]);
});
/** A folder of saved problems, and the pack's programs run on it. */
function saved(list, work) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "opt-saved-")), at = (id, f = "record.json") => path.join(dir, "problems", id, f);
  for (const r of list) { fs.mkdirSync(path.dirname(at(r.id)), { recursive: true }); fs.writeFileSync(at(r.id), JSON.stringify(r)); }
  const go = (file, ...a) => JSON.parse(spawnSync(process.execPath, [path.join(here, file), ...a], { encoding: "utf8", env: { ...process.env, MNM_MOD_DATA: dir } }).stdout.trim());
  try { return work(go, at); } finally { fs.rmSync(dir, { recursive: true, force: true }); }
}
test("finished ones leave the screen after a week, and their records stay", () => {
  const now = Date.now() / 1000, old = rec({ id: "old", started: now - 9e5, ended: now - 8e5 }), gone = run({ id: "gone", started: now - 9e5, beat: now - 9e5 }), fresh = rec({ id: "fresh", started: now - 6e5, ended: now - 5e5 });
  saved([old, gone, fresh], (go, at) => { const { data } = go("watch.mjs"); assert.deepEqual([data.problems.map((p) => p.id), data.old], [["fresh"], 2]); assert.ok(fs.existsSync(at("old")) && fs.existsSync(at("gone"))); });
});
test("made-up problems that an older version loaded are gone from the screen", () => {
  const now = Date.now() / 1000;
  saved([rec({ id: "demo-pallets", demo: true, started: now, ended: now }), run({ id: "demo-parcel-round", demo: true, started: now, beat: now })], (go, at) => { const s = go("watch.mjs"); assert.deepEqual([s.text, s.data.problems, s.data.old], ["No plans at the moment.", [], 0]); assert.match(go("actions.mjs", "stop").text, /Nothing is running/); assert.ok(!fs.existsSync(at("demo-parcel-round", "stop"))); });
});
test("Stop reaches what runs, and nothing else", () => {
  const now = Date.now() / 1000;
  saved([run({ id: "on", started: now - 9, beat: now }), run({ id: "dead", started: now - 900, beat: now - 800 }), rec({ id: "done", started: now - 9, ended: now })], (go, at) => {
    assert.match(go("actions.mjs", "stop").text, /Asked 1 to stop/); assert.deepEqual(["on", "dead", "done"].map((id) => fs.existsSync(at(id, "stop"))), [true, false, false]); assert.equal(go("actions.mjs", "clear").level, "bad"); assert.ok(fs.existsSync(at("done")));
  });
});
/** Names and kinds of everything in a value; a list counts as all its members together. */
const shape = (v) => (v === null ? "null" : Array.isArray(v) ? [[...new Set(v.map((x) => JSON.stringify(shape(x))))].sort()] : typeof v === "object" ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, shape(v[k])])) : typeof v);
test("the example has the shape of what the watch prints, and what the screen reads", () => {
  const now = Date.now() / 1000, mine = JSON.parse(spawnSync(process.execPath, [path.join(here, "tests/example.mjs")], { encoding: "utf8" }).stdout);
  saved(EXAMPLE(now), (go) => assert.deepEqual(shape(go("watch.mjs")), shape(mine)));
  assert.deepEqual(Object.keys(mine.data).sort(), ["more", "old", "problems", "running"]);
  const KEYS = "ago bound check conflict costly gap goals id kind level levers limit name noGoal noise notes pareto picture ran repair size solver state stopped text took up value";
  for (const p of mine.data.problems) assert.equal(Object.keys(p).sort().join(" "), KEYS);
  assert.deepEqual([...new Set(mine.data.problems.map((p) => p.picture?.type ?? "none"))].sort(), ["bars", "boxes", "gantt", "list", "none", "roster", "routes"]);
  const screen = fs.readFileSync(path.join(here, "panel.html"), "utf8"); for (const type of ["routes", "gantt", "roster", "boxes", "bins", "bars", "links", "list"]) assert.match(screen, new RegExp(`\\n  ${type}\\(d\\)|type === "${type}"`));
  for (const set of Object.keys(SETS)) assert.ok(Buffer.byteLength(JSON.stringify(example(set).data)) <= 46000, set);
});
