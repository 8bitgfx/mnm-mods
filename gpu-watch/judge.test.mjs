// node --test gpu-watch/judge.test.mjs. Asks nobody and writes nothing. The mod itself never runs this file.
import assert from "node:assert/strict";
import { test } from "node:test";
import { judge } from "./judge.mjs";

const MINUTE = 60000, NOW = 1e9;
const gpu = (used, load, temp, { i = 0, total = 16311, name = "NVIDIA GeForce RTX 5060 Ti" } = {}) => `GPU-${i}, ${i}, ${name}, ${used}, ${total}, ${load}, ${temp}\r\n`;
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
