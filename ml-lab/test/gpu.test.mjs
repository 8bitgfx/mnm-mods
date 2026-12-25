// The GPU: the tests of the old mod "GPU watch", then reservations (also with real processes that race and die) and the fit calculator.
import assert from "node:assert/strict";
import { test } from "node:test";
import { judge } from "../skill/lib/gpujudge.mjs";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import * as F from "../skill/lib/fit.mjs";
import { choose, living, MARGIN, room } from "../skill/lib/leases.mjs";

const MINUTE = 60000, NOW = 1e9;
const gpu = (used, load, temp, { i = 0, total = 16311, name = "NVIDIA GeForce RTX 5060 Ti", watts = "170.20", slowed = "0x0000000000000000" } = {}) => `GPU-${i}, ${i}, ${name}, ${used}, ${total}, ${load}, ${temp}, ${watts}, 180.00, ${slowed}\r\n`;
const look = (gpus, over) => judge({ gpus, now: NOW, ...over });

test("a GPU at work is fine", () => {
  const { status } = look(gpu(9318, 98, "61.71"));
  assert.deepEqual([status.level, status.text], ["ok", "RTX 5060 Ti: 9.1 of 16 GB used, 62 °C, 98% busy"]);
  assert.equal(status.data.gpus[0].free, 6.8); // a number, so an agent can wait for "gpus[0].free>10"
});
test("warns when it is nearly full or hot, not just before", () => {
  assert.equal(look(gpu(950, 98, 84, { total: 1000 })).status.level, "ok");
  assert.match(look(gpu(951, 98, 84, { total: 1000 })).status.text, /almost full/);
  assert.match(look(gpu(100, 98, 85)).status.text, /very hot/);
});
test("warns when memory is held for over 30 idle minutes, and forgets it when the GPU works or nobody looked", () => {
  const run = (minutes, line, memory = {}, from = 0) => { let out; for (let m = from; m <= minutes; m++) { out = judge({ gpus: line, memory, now: NOW + m * MINUTE }); memory = out.memory; } return out; };
  const half = run(30, gpu(8000, 0, 40));
  assert.equal(half.status.level, "ok");
  const over = run(31, gpu(8000, 4, 40), half.memory, 31);
  assert.match(over.status.text, /almost nothing for 31 minutes/);
  assert.equal(run(32, gpu(8000, 5, 40), over.memory, 32).memory["GPU-0"].idleSince, null);
  assert.equal(run(90, gpu(8000, 0, 40), over.memory, 90).status.level, "ok");
  assert.equal(run(60, gpu(4000, 0, 40)).status.level, "ok");
});
test("[N/A] is left out, and a GPU without any number is never called fine", () => {
  const { status } = look(gpu("[N/A]", "[Not Supported]", 50));
  assert.deepEqual([status.level, status.text, status.data.gpus[0].mem], ["ok", "RTX 5060 Ti: 50 °C", null]);
  assert.equal(look(gpu("[N/A]", "[N/A]", "[N/A]")).status.level, "bad");
  assert.equal(look("").status.level, "bad");
});
test("several GPUs: the one with a problem comes first, each keeps its own memory", () => {
  const { status, memory } = look(gpu(100, 50, 50) + gpu(100, 50, 90, { i: 1 }));
  assert.match(status.text, /^GPU 1, RTX 5060 Ti: It is very hot.*; GPU 0, /);
  assert.deepEqual(Object.keys(memory), ["GPU-0", "GPU-1"]);
});
test("names the biggest programs without their folder, and only when nvidia-smi tells", () => {
  const apps = "GPU-0, [N/A], C:\\x\\a.exe\nGPU-0, 1024, /home/x/python\nGPU-0, 1024, /opt/python\nGPU-0, 3072, /a/ollama\nGPU-0, 9, [Insufficient Permissions]\nGPU-1, 50, other";
  assert.deepEqual(look(gpu(5000, 50, 50), { apps }).status.data.gpus[0].programs, [{ name: "ollama", gb: "3.0" }, { name: "python", gb: "2.0" }]);
});
test("stays small with many GPUs and a full history", () => {
  const gpus = Array.from({ length: 16 }, (_, i) => gpu(15000, 100, 80, { i })).join("");
  let memory = {}, out;
  for (let m = 0; m < 200; m++) { out = judge({ gpus, memory, now: NOW + m * MINUTE }); memory = out.memory; }
  assert.equal(memory["GPU-0"].points.length, 180);
  assert.ok(JSON.stringify(out.status.data).length < 40000 && out.status.text.length <= 200);
});

// ---- new in the lab

test("power and throttling: heat is a warning, the usual power limit isn't", () => {
  assert.equal(look(gpu(100, 98, 80, { slowed: "0x0000000000000004" })).status.level, "ok");
  assert.deepEqual([look(gpu(100, 98, 80, { slowed: "0x0000000000000004" })).status.data.gpus[0].slowed, look(gpu(100, 98, 80)).status.data.gpus[0].watts], ["power limit", 170]);
  assert.match(look(gpu(100, 98, 80, { slowed: "0x0000000000000040" })).status.text, /because of heat/);
  assert.match(look(gpu(100, 98, 80, { slowed: "0x0000000000000080" })).status.text, /power supply/);
});

const card = (used, index = 0) => ({ index, used: used * 1024, total: 16 * 1024 }), held = (gb, over) => ({ id: "l", gpu: 0, gb, until: 1e12, ...over });
test("what is reserved but not used yet isn't free", () => {
  const free = (used, leases, outside) => Math.round((room([card(used)], leases, outside)[0].free + MARGIN) * 10) / 10;
  assert.equal(free(2, []), 14);
  assert.equal(free(2, [held(10)], { 0: 2 }), 4); // took nothing yet
  assert.equal(free(11, [held(10)], { 0: 2 }), 4); // took 9 of its 10
  assert.equal(free(15, [held(10)], { 0: 2 }), 1); // others took more meanwhile
  assert.match(choose({ gb: 9 }, room([card(2)], [held(10)], { 0: 2 })).no, /3\.3 GB to give: 10 GB are reserved/);
});
test("whole card, queue and impossible wishes", () => {
  assert.equal(choose({ whole: true }, room([card(1)], [])).gpu, 0);
  assert.ok(choose({ whole: true }, room([card(1)], [held(2)])).no);
  assert.ok(choose({ whole: true }, room([card(8)], [])).no, "somebody's model is on it");
  assert.ok(choose({ gb: 1 }, room([card(1)], [held(2, { whole: true })])).no);
  assert.match(choose({ gb: 1 }, room([card(1)], []), [{ gb: 15 }]).no, /1 request waits/);
  assert.equal(choose({ gb: 99 }, room([card(1)], [])).never, true);
  assert.equal(choose({ gb: 4 }, room([card(1, 0), card(9, 1)], [])).gpu, 1, "the fullest card that is enough");
});
test("a lease ends with its processes or its time", () => {
  const alive = (p) => p === 1;
  assert.equal(living([held(1, { pids: [1, 2] }), held(1, { pids: [2] }), held(1, { until: 5 }), held(1)], 10, alive).length, 2);
});

const LIB = new URL("../skill/lib/", import.meta.url).href, tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), "mod lab "));
/** Runs a small program with the lab's own files. */
const go = (dir, code, env) => { const p = spawn(process.execPath, ["--input-type=module", "-e", code.replaceAll("LIB/", LIB)], { env: { ...process.env, MNM_MOD_DATA: dir, ...env } }); let out = "", err = ""; p.stdout.on("data", (b) => { out += b; }); p.stderr.on("data", (b) => { err += b; }); return Object.assign(new Promise((ok) => p.on("close", (code) => ok({ code, out: out.trim(), err }))), { p }); };
const smiIn = (dir) => { const f = path.join(dir, "smi.mjs"); fs.writeFileSync(f, `if (process.argv[2].includes("gpu=")) console.log("GPU-0, 0, Test, 2048, 16384, 0, 40, 10, 180, 0x0");`); return f; };

test("a lock lets one in at a time, also after its holder was killed", async () => {
  const dir = tmp(), file = path.join(dir, "n");
  fs.writeFileSync(file, "0");
  const dead = go(dir, `import { locked } from "LIB/lock.mjs"; await locked(process.env.MNM_MOD_DATA + "/lock", () => { console.log("in"); return new Promise((ok) => setTimeout(ok, 60000)); });`);
  await new Promise((ok) => dead.p.stdout.once("data", ok));
  dead.p.kill("SIGKILL"); await dead;
  const add = `import fs from "node:fs"; import { locked } from "LIB/lock.mjs"; const f = process.env.MNM_MOD_DATA + "/n"; for (let i = 0; i < 30; i++) await locked(process.env.MNM_MOD_DATA + "/lock", async () => { const n = Number(fs.readFileSync(f, "utf8")); if (i % 7 === 0) await new Promise((ok) => setTimeout(ok, 2)); fs.writeFileSync(f, String(n + 1)); }, 60000);`;
  const all = await Promise.all(Array.from({ length: 6 }, () => go(dir, add)));
  assert.deepEqual(all.map((r) => r.err), Array(6).fill(""));
  assert.equal(fs.readFileSync(file, "utf8"), "180");
  fs.rmSync(dir, { recursive: true, force: true });
});
test("eight agents want 5 GB of a card with 13: two get it, and one more after an owner died", async () => {
  const dir = tmp(), env = { MNM_LAB_SMI: smiIn(dir) };
  const want = `import { take } from "LIB/leases.mjs"; try { const l = await take({ want: { gb: 5 }, who: "a", pids: [process.pid], minutes: 5 }); console.log("got " + l.id); setTimeout(() => {}, 60000); } catch { console.log("no"); }`;
  const all = Array.from({ length: 8 }, () => go(dir, want, env)), said = await Promise.all(all.map((r) => new Promise((ok) => r.p.stdout.once("data", (b) => ok(String(b).trim())))));
  assert.equal(said.filter((s) => s.startsWith("got")).length, 2);
  const queued = go(dir, want.replace("minutes: 5", "minutes: 5, wait: 1").replace("setTimeout(() => {}, 60000);", ""), env);
  await new Promise((ok) => setTimeout(ok, 600));
  all[said.findIndex((s) => s.startsWith("got"))].p.kill("SIGKILL");
  assert.match((await queued).out, /^got/);
  for (const r of all) r.p.kill("SIGKILL");
  await Promise.all(all);
  fs.rmSync(dir, { recursive: true, force: true });
});

const llama = (v) => ({ config: { hidden_size: 4096, num_hidden_layers: 32, num_attention_heads: 32, vocab_size: 32000, intermediate_size: 11008, tie_word_embeddings: false, ...v } });
test("fit: published models have the right number of parameters and cache", () => {
  assert.equal(F.shapeOf(llama()).params, 6738415616); // Llama 2 7B
  const l3 = F.shapeOf(llama({ vocab_size: 128256, intermediate_size: 14336, num_key_value_heads: 8 }));
  assert.equal(l3.params, 8030261248); // Llama 3 8B
  assert.equal(F.shapeOf({ config: { model_type: "gpt2", n_embd: 768, n_layer: 12, n_head: 12, vocab_size: 50257, n_positions: 1024 } }).params, 124439808);
  const cache = (shape, context) => F.estimate({ shape, context }).parts["KV cache"];
  assert.equal(cache(F.shapeOf(llama()), 4096), 2); // GiB: 2 * 32 * 4096 * 4096 * 2 bytes
  assert.equal(cache(l3, 8192), 1);
});
// Peaks by torch on an RTX 5060 Ti, transformers' LlamaForCausalLM, torch 2.8. None of these runs was used to fit the numbers.
const HELD_OUT = [ // hidden, layers, heads, ffn, batch, context, options, GB, vocab
  [768, 12, 12, 2048, 2, 1024, {}, 2.331], [768, 6, 12, 3072, 4, 768, { dtype: "fp32", amp: true }, 3.368], [1536, 6, 24, 4096, 2, 512, {}, 2.516], [384, 12, 6, 1024, 16, 512, {}, 2.522, 8000],
  [768, 12, 12, 2048, 4, 1024, { checkpointing: true }, 1.03, 8000], [768, 16, 12, 2048, 4, 2048, { mode: "infer" }, 0.84], [1024, 12, 16, 2752, 2, 512, { mode: "lora" }, 1.023, 8000], [1024, 12, 16, 2752, 4, 512, { mode: "lora" }, 1.68, 8000]];
test("fit: eight measured runs it never saw", () => {
  const off = HELD_OUT.map(([hidden_size, num_hidden_layers, num_attention_heads, intermediate_size, batch, context, how, gb, vocab_size = 32000]) => {
    const e = F.estimate({ mode: "train", batch, context, ...how, shape: F.shapeOf(llama({ hidden_size, num_hidden_layers, num_attention_heads, intermediate_size, vocab_size })) });
    return { ratio: e.torch / gb, inside: gb + 0.45 >= e.low && gb + 0.45 <= e.high };
  });
  if (process.env.RATES) console.log(off.map((o) => `${o.ratio.toFixed(2)}${o.inside ? "" : " outside"}`).join(", "));
  assert.ok(off.every((o) => o.ratio > 0.8 && o.ratio < 1.35), JSON.stringify(off));
});
test("fit: adamw8bit keeps two bytes for each number, also when the weights are 16 bit", () => {
  const p = (dtype) => F.estimate({ mode: "train", shape: F.shapeOf({ params: 7e9 }), dtype, optimizer: "adamw8bit" }).parts["optimizer states"];
  assert.ok(Math.abs(p("bf16") - 14e9 / 1024 ** 3) < 1e-9 && p("bf16") === p("fp32"));
});
test("fit: a line through peaks, the verdict and the biggest batch", () => {
  const m = F.measured([[8, 3.1], [16, 5.2]], 32);
  assert.ok(Math.abs(m.total - 9.4) < 1e-9);
  assert.deepEqual([F.verdict(m, 16), F.verdict(m, 9.5), F.verdict(m, 6)], ["fits", "tight", "no"]);
  const top = F.biggest((b) => F.measured([[8, 3.1], [16, 5.2]], b), 10);
  assert.ok(F.measured([[8, 3.1], [16, 5.2]], top).high <= 10 && F.measured([[8, 3.1], [16, 5.2]], top + 1).high > 10);
  assert.throws(() => F.measured([[8, 3]], 9));
});
