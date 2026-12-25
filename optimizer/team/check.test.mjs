// node --test optimizer/team/check.test.mjs. Makes evidence in a temporary folder; the mod itself never runs this file.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { judge, sealed, sha, together } from "./judge.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const good = () => ({ tool: "optimizer", version: 1, name: "Round", kind: "knapsack", claim: "optimal", verdict: "pass", value: 11, bound: 11, gap: 0, up: true, inputs: [{ path: "in.json", sha256: "a" }], input: { path: "i", sha256: "b" }, plan: { path: "p", sha256: "c" }, check: { verdict: "pass", independent: true, problems: [], tiny: { cases: 6, agreed: 6 } } });
const seal = (e) => { const t = JSON.stringify({ ...e, seal: "" }, null, 1); return t.replace('"seal": ""', `"seal": "${crypto.createHash("sha256").update(t).digest("hex")}"`) + "\n"; };
const now = { "in.json": "a", i: "b", p: "c" };
const say = (change = {}, over = {}) => judge({ file: "round.json", text: seal({ ...good(), ...change }), hashes: now, ...over });

test("right evidence is left alone, whatever the line ends", () => {
  assert.deepEqual(say(), { level: "ok", text: "Round: proven best" });
  assert.equal(sealed(seal(good()).replaceAll("\n", "\r\n")), true);
  assert.equal(say({ claim: "feasible", value: 10, gap: 0.1 }).text, "Round: at most 10% better is possible");
  assert.equal(say({ up: false, claim: "feasible", value: 12, gap: 0.083 }).level, "ok");
  assert.equal(say({ claim: "infeasible", plan: null, value: null, bound: null }).level, "ok");
  assert.equal(say({}, { again: { verdict: "pass", problems: [] } }).level, "ok");
});
test("what must be refused", () => {
  const cases = {
    "changed since": [{}, { hashes: { ...now, "in.json": "z" } }], "is gone": [{}, { hashes: { i: "b", p: "c" } }],
    "no proven limit meets": [{ bound: null }], "no proven limit": [{ value: 9 }], "better than its own": [{ claim: "feasible", value: 12 }],
    "failed its check (too heavy)": [{ verdict: "fail", check: { verdict: "fail", independent: true, problems: ["too heavy"] } }], "wrong best on a tiny case": [{ check: { ...good().check, tiny: { cases: 6, agreed: 5 } } }],
    "only the arithmetic": [{ check: { verdict: "arithmetic", independent: false } }], "check fails now: x": [{}, { again: { verdict: "fail", problems: ["x"] } }], "no plan in it": [{ claim: "unknown", plan: null, value: null }],
  };
  for (const [text, args] of Object.entries(cases)) { const r = say(...args); assert.equal(r.level, "bad", text); assert.ok(r.text.includes(text), `${r.text} / ${text}`); }
  assert.ok(judge({ file: "x", text: seal(good()).replace('"value": 11', '"value": 12'), hashes: now }).text.includes("changed after"));
  assert.equal(judge({ file: "x", text: "{", hashes: {} }).level, "bad");
  assert.equal(judge({ file: "x", text: "null", hashes: {} }).level, "bad");
});
test("rejected evidence doesn't block, thin evidence warns", () => {
  assert.equal(say({ rejected: "wrong budget", verdict: "fail" }).level, "ok");
  assert.equal(say({ check: { verdict: "pass", independent: true, tiny: { cases: 0, agreed: 0 } } }).level, "warn");
  assert.equal(say({ inputs: [{ path: "x.json", sha256: "q", outside: true }] }).level, "warn");
  assert.equal(say({ claim: "feasible", bound: null, gap: null }).level, "warn");
});
test("all together, the worst first", () => {
  assert.equal(together([], null).level, "ok");
  assert.equal(together([], "plan.py").level, "warn");
  const r = together([{ level: "ok", text: "a" }, { level: "warn", text: "w" }, { level: "bad", text: "b" }, { level: "bad", text: "c" }]);
  assert.deepEqual([r.level, r.text], ["bad", "b And 1 more."]);
});
test("on a real project, with the checker run again", { skip: spawnSync("uv", ["--version"]).status !== 0 && "uv isn't here" }, () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "opt-check-")), run = () => JSON.parse(spawnSync(process.execPath, [path.join(here, "check.mjs")], { encoding: "utf8", env: { ...process.env, MNM_PROJECT: dir } }).stdout.trim().split("\n").at(-1));
  try {
    assert.equal(run().level, "ok");
    const folder = path.join(dir, "mnm-evidence", "optimizer"), put = (name, obj) => { const f = path.join(dir, name), t = JSON.stringify(obj); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, t); return { path: name, sha256: sha(Buffer.from(t)) }; };
    const data = { kind: "knapsack", capacity: 10, items: [{ id: "a", value: 6, weight: 5 }, { id: "b", value: 5, weight: 5 }, { id: "c", value: 9, weight: 8 }] }, file = path.join(folder, "round.json");
    const e = (take, value) => ({ ...good(), value, bound: value, inputs: [put("in.json", data)], input: put("mnm-evidence/optimizer/plans/r.input.json", data), plan: put("mnm-evidence/optimizer/plans/r.plan.json", { take }) });
    fs.writeFileSync((fs.mkdirSync(folder, { recursive: true }), file), seal(e({ a: 1, b: 1 }, 11)));
    assert.deepEqual([run().level, run().text], ["ok", "1 answer checked again: Round: proven best"]);
    fs.writeFileSync(file, seal(e({ a: 1, c: 1 }, 15)));
    assert.match(run().text, /check fails now: the weight is 13/);
    fs.writeFileSync(path.join(dir, "in.json"), "{}");
    assert.match(run().text, /in\.json changed since/);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});
test("it only says checked again of what ran again, and a checker that can't read it isn't a pass", () => {
  assert.equal(say({}, { again: { verdict: "error", problems: ["no items"] } }).level, "bad");
  assert.equal(together([{ level: "ok", text: "a", again: true }]).text, "1 answer checked again: a");
  assert.equal(together([{ level: "ok", text: "a", again: true }, { level: "ok", text: "b", again: false }]).text, "2 answers checked, 1 of them run again just now: a");
});
