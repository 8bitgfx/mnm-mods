// node --test optimizer/judge.test.mjs. The mod itself never runs this file.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { judge, percent, picture, together } from "./judge.mjs";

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
test("the worst comes first, demo and old troubles stay quiet", () => {
  const bad = rec({ name: "Bad", check: { verdict: "fail", problems: ["x"] } });
  assert.match(together([rec(), bad, rec({ status: "infeasible", value: null })], NOW).text, /^Bad: .* 1 more need a look\.$/);
  assert.equal(together([bad], NOW).level, "bad");
  assert.equal(together([{ ...bad, ended: NOW - 200000 }], NOW).level, "ok");
  assert.deepEqual([together([{ ...bad, demo: true }], NOW).level, together([{ ...bad, demo: true }], NOW).text], ["ok", "Only the demo is here."]);
  assert.equal(together([{ ...rec({ name: "D" }), demo: true }, rec({ name: "Mine" })], NOW).data.problems[0].name, "Mine");
  assert.equal(together([], NOW).text, "No problems yet.");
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
test("the demo goes in marked and comes out whole, and real ones stay", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "opt-demo-")), env = { ...process.env, MNM_MOD_DATA: dir };
  const go = (...a) => JSON.parse(spawnSync(process.execPath, a.map((x, i) => (i ? x : path.join(here, x))), { encoding: "utf8", env }).stdout.trim().split("\n").at(-1));
  try {
    assert.equal(go("watch.mjs").text, "No problems yet.");
    fs.mkdirSync(path.join(dir, "problems", "mine"), { recursive: true });
    fs.writeFileSync(path.join(dir, "problems", "mine", "record.json"), JSON.stringify(rec({ started: Date.now() / 1000 - 60, ended: Date.now() / 1000 })));
    assert.match(go("skill/demo.mjs", "load").text, /^Loaded 8/);
    const s = go("watch.mjs");
    assert.equal(s.level, "ok"); assert.equal(s.data.problems.filter((p) => p.demo).length, 8); assert.match(s.text, /^Round/);
    assert.ok(s.data.problems.filter((p) => p.demo).every((p) => p.picture || p.state === "impossible"));
    assert.match(go("actions.mjs", "clear").text, /Removed 1/);
    assert.match(go("skill/demo.mjs", "remove").text, /Removed 8/);
    assert.deepEqual(fs.readdirSync(path.join(dir, "problems")), []);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});
test("a problem of the user's own that has a demo's name is left alone", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "opt-demo-")), mine = path.join(dir, "problems", "demo-workshop"), files = { "record.json": '{"mine":1}', "plan.json": "{}" };
  const go = (what) => JSON.parse(spawnSync(process.execPath, [path.join(here, "skill/demo.mjs"), what], { encoding: "utf8", env: { ...process.env, MNM_MOD_DATA: dir } }).stdout.trim().split("\n").at(-1));
  try {
    fs.mkdirSync(mine, { recursive: true }); for (const [f, t] of Object.entries(files)) fs.writeFileSync(path.join(mine, f), t);
    assert.match(go("load").text, /^Loaded 7 .*1 left out/); assert.match(go("remove").text, /Removed 7/);
    for (const [f, t] of Object.entries(files)) assert.equal(fs.readFileSync(path.join(mine, f), "utf8"), t);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});
