// The pack as a whole: a real job from start to ledger, the watch, the demo, and the texts that agents read.
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import { awakeSays, macBattery, windowsAnswer } from "../awake.mjs";
import { sha } from "../skill/lib/store.mjs";

const here = path.join(path.dirname(fileURLToPath(import.meta.url)), ".."), tmp = fs.mkdtempSync(path.join(os.tmpdir(), "mod lab pack "));
const smi = path.join(tmp, "smi.mjs");
fs.writeFileSync(smi, `if (process.argv[2].includes("gpu=")) console.log("GPU-0, 0, NVIDIA GeForce Test, 2048, 16384, 0, 40, 10, 180, 0x0");`);
const { RUNPOD_API_KEY, ...clean } = process.env, env = { ...clean, MNM_MOD_DATA: path.join(tmp, "data"), MNM_HOME: tmp, MNM_LAB_SMI: smi, MNM_LAB_COLAB: "off", MNM_LAB_EVERY: "300" };
after(() => { try { fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch {} });
const node = (args, cwd = tmp) => { const r = spawnSync(process.execPath, args, { cwd, env, encoding: "utf8" }); return { code: r.status, out: r.stdout, err: r.stderr }; };
const lab = (...a) => node([path.join(here, "skill/lab.mjs"), ...a]), watch = () => JSON.parse(node(["watch.mjs"], here).out.trim().split("\n").at(-1)), act = (a) => JSON.parse(node(["act.mjs", a], here).out);

test("an empty lab says so and stays quiet", () => {
  const s = watch();
  assert.deepEqual([s.level, s.data.jobs, s.data.experiments, s.data.leases, s.data.demo], ["ok", [], [], [], undefined]);
  assert.match(s.text, /No jobs yet/);
});
test("run: starts apart, waits, and writes commit-to-result in the ledger; a crash stays there too", () => {
  fs.writeFileSync(path.join(tmp, "train.mjs"), `const seed = Number(process.argv[2]); for (let i = 1; i <= 5; i++) { console.log("step " + i + "/5 loss: " + 1 / i); await new Promise((ok) => setTimeout(ok, 60)); } if (seed === 3) throw new Error("planted"); console.log("val_acc: " + (0.8 + seed / 1000) + "\\nsees " + process.env.CUDA_VISIBLE_DEVICES);`);
  fs.writeFileSync(path.join(tmp, "cfg.json"), "{}");
  for (const seed of [1, 2, 3]) { const r = lab("run", "--name", `t${seed}`, "--seed", String(seed), "--metric", "val_acc", "--gb", "3", "--config", "cfg.json", "--change", "small net", "--", process.execPath, "train.mjs", String(seed)); assert.equal(r.code, 0, r.err + r.out); }
  const said = [1, 2, 3].map((s) => lab("wait", `t${s}`, "--for", "1"));
  assert.deepEqual(said.map((r) => r.code), [0, 0, 1], said.map((r) => r.out + r.err).join("\n"));
  assert.match(said[2].out, /What broke it: Error: planted/);
  const list = JSON.parse(lab("exp", "list", "--json").out);
  assert.deepEqual([list.length, list[0].n, list[0].failed], [1, 2, 1], "one experiment, two results and a failure");
  assert.ok(Math.abs(list[0].mean - 0.8015) < 1e-9);
  assert.match(lab("log", "t1").out, /sees 0/);
  assert.match(lab("gpu").out, /13\.3 GB/, "everything is given back");
  const s = watch();
  assert.equal(s.data.jobs.length, 3); assert.equal(s.data.jobs[0].state, "failed"); assert.equal(s.data.experiments[0].n, 2);
});
test("stop leaves a program alone that only has the number of an old job", async () => {
  const other = spawn(process.execPath, ["-e", "setTimeout(() => {}, 60000)"], { stdio: "ignore" }), old = Date.now() - 3600000;
  fs.mkdirSync(path.join(tmp, "data", "jobs"), { recursive: true });
  const file = path.join(tmp, "data", "jobs", `${sha("ghost").slice(0, 16)}.json`), job = { name: "ghost", log: path.join(tmp, "ghost.log"), own: true, pid: other.pid, added: old, started: old };
  fs.writeFileSync(file, JSON.stringify(job));
  const r = lab("stop", "ghost");
  assert.equal(r.code, 1); assert.match(r.out + r.err, /another program now/); assert.equal(other.exitCode, null);
  fs.writeFileSync(file, JSON.stringify({ ...job, started: Date.now(), added: Date.now() }));
  const ended = new Promise((ok) => other.on("exit", ok));
  assert.equal(lab("stop", "ghost").code, 0); await ended;
  fs.rmSync(file);
});
test("wrong use is told in one line with exit code 1, and a no is a 2", () => {
  for (const a of [["nothing"], ["run", "--name", "x"], ["lease", "take"], ["exp", "add", "nope", "--value", "1"], ["add", "--name", "x", "--log", "l", "--host", "-oProxyCommand=x"], ["fit", "--params", "many"]]) { const r = lab(...a); assert.equal(r.code, 1, a.join(" ")); assert.ok(!/\n\s+at /.test(r.err + r.out), r.err); }
  assert.equal(lab("lease", "take", "--gb", "99").code === 0, false);
  assert.equal(lab("compare", "--a", "0.8,0.81,0.79", "--b", "0.8,0.8,0.8").code, 2);
  assert.equal(lab("compare", "--a", "-0.8,-0.81,-0.79,-0.8", "--b", "-0.7,-0.71,-0.69,-0.705").code, 0, "negative numbers aren't options");
});
test("the demo stands beside the real records, and both fit", () => {
  const before = watch();
  assert.equal(act("demo-on").level, "ok");
  const s = watch();
  assert.deepEqual([s.data.jobs.length, s.data.experiments.length, s.level], [before.data.jobs.length, 1, before.level]);
  assert.ok(s.data.demo.jobs.length >= 3 && s.data.demo.experiments.length >= 3);
  assert.ok(Buffer.byteLength(JSON.stringify(s)) < 50000);
  act("demo-off");
  assert.equal(watch().data.demo, undefined);
});
test("staying awake is off until the user turns it on", () => {
  assert.equal(watch().data.awake.on, false);
  act("awake-on"); assert.equal(watch().data.awake.on, true); act("awake-off"); assert.equal(watch().data.awake.on, false);
  assert.equal(awakeSays({ on: true, jobs: 1 }).holding, true); assert.equal(awakeSays({ on: true, jobs: 0 }).holding, false); assert.equal(awakeSays({ on: true, jobs: 1, battery: 10 }).level, "warn");
  assert.deepEqual([windowsAnswer("held 1"), windowsAnswer("low 9")], [{ battery: null }, { battery: 9 }]); assert.throws(() => windowsAnswer("held 0"));
  assert.equal(macBattery("Now drawing from 'Battery Power'\n -InternalBattery-0 41%; discharging"), 41);
});
test("what agents read is short, true to the tool, and holds nobody's folders", () => {
  const mod = JSON.parse(fs.readFileSync(path.join(here, "mod.json"), "utf8")), all = fs.readdirSync(here, { recursive: true }).map(String).filter((f) => fs.statSync(path.join(here, f)).isFile());
  assert.ok(all.length <= 200 && mod.about.length <= 200 && mod.needs.every((n) => n.optional) && mod.team.experts.every((e) => e.eyes.length <= 240));
  assert.ok(fs.statSync(path.join(here, "skill/SKILL.md")).size < 6000 && fs.statSync(path.join(here, mod.team.rules)).size < 3000);
  const books = all.filter((f) => f.endsWith(".md")), known = new Set([...lab("--help").out.matchAll(/^(\w+)/gm)].map((m) => m[1]).concat("demo", "list", "lease"));
  for (const f of books) {
    const text = fs.readFileSync(path.join(here, f), "utf8");
    for (const [, c] of text.matchAll(/LAB ([a-z]+)/g)) assert.ok(known.has(c), `${f}: LAB ${c}`);
    for (const [, link] of text.matchAll(/\]\((?!http)([^)]+)\)/g)) assert.ok(fs.existsSync(path.join(here, path.dirname(f), link)), `${f}: ${link}`);
  }
  for (const f of all) { const text = fs.readFileSync(path.join(here, f), "utf8"); assert.ok(!text.includes(String.fromCharCode(0x2014)), `${f} has an em dash`); assert.ok(!text.toLowerCase().includes(`${path.sep}${os.userInfo().username}${path.sep}`.toLowerCase()) , `${f} holds a path of this computer`); }
});
