// node --test long-jobs/judge.test.mjs. Reads no log and writes nothing. The mod itself never runs this file.
import assert from "node:assert/strict";
import { test } from "node:test";
import { judge, parse, together } from "./judge.mjs";

const MINUTE = 60000, DAY = 1440 * MINUTE, NOW = 100 * DAY;
const look = (text, { job, log, ...over } = {}) => judge({ job: { name: "refiner", quiet: 15, added: NOW - 60 * MINUTE, ...job }, log: { text: `${text}\n`, cut: false, changed: NOW, size: 1, ...log }, now: NOW, ...over });
const old = { changed: NOW - 20 * MINUTE };
const says = (s, level, text) => assert.deepEqual([s.level, s.text], [level, `refiner: ${text}`]);

test("the usual ways to print progress", () => {
  const see = (text) => { const { epoch, step, losses } = parse(`${text}\n`); return [epoch?.n, epoch?.total, step?.n, step?.total, losses.at(-1)]; };
  assert.deepEqual(see("step 1200/5000 loss: 0.123"), [undefined, undefined, 1200, 5000, 0.123]);
  assert.deepEqual(see("Epoch [3/10], Step [100/500], Loss: 2.3e-4"), [3, 10, 100, 500, 0.00023]);
  assert.deepEqual(see('{"step": 40, "total_steps": 900, "loss": 0.5, "val_loss": 9}'), [undefined, undefined, 40, 900, 0.5]);
  assert.deepEqual(see(" 24%|██▍       | 1200/5000 [10:00<31:40,  2.00it/s, loss=0.02]"), [undefined, undefined, 1200, 5000, 0.02]);
  assert.deepEqual(see("Epoch 3: 45%|████  | 450/1000 [00:10<00:12, 40it/s]"), [3, null, 450, 1000, undefined]);
  assert.deepEqual(see("Train Epoch: 1 [640/60000 (1%)]\tLoss: 2.3"), [1, null, 640, 60000, 2.3]);
  assert.deepEqual(see("Epoch 2/5\n 450/1000 [====>.....] - ETA: 3s - loss: 0.3"), [2, 5, 450, 1000, 0.3]);
  assert.deepEqual(see("step time: 0.3 s, 5 ms/step, loss scale 65536, step 0.5 s, val loss: 3"), [undefined, undefined, undefined, undefined, undefined]);
});
test("bars of tests and half lines don't count", () => {
  assert.equal(parse("step 1200/5000\nEvaluating: 50%|███| 10/20 [00:01<00:01]\n 50%|███| 10/20 [00:01<00:01]\n").step.n, 1200);
  assert.equal(parse("step 1200/5000 loss: 0.5\nstep 13").step.n, 1200);
  assert.equal(parse("00/5000 loss: 7\nstep 1200/5000 loss: 0.5\n", { cut: true }).losses.length, 1);
  assert.equal(parse([..."step 7/9\n"].join("\0")).step.n, 7);
});
test("time left comes from the progress over time", () => {
  let known, s;
  for (let i = 0; i <= 10; i++) s = judge({ job: { name: "refiner", added: NOW }, log: { text: `step ${1000 + i * 20}/5000 loss: 0.021\n`, size: i, changed: NOW + i * MINUTE }, known: s?.known, now: NOW + i * MINUTE });
  says(s, "ok", "step 1200 of 5000, loss 0.021, about 3 hours left");
  assert.equal(s.data.losses.length, 11);
});
test("steps that start again with each epoch count for that epoch only", () => {
  const s = look("Epoch 1/10 step 500/1000");
  assert.equal(s.data.share, 0.05);
  assert.equal(look("Epoch 2/10 step 500/1000", { known: s.known }).data.share, 0.15);
  assert.equal(look("Epoch 3/10 step 250/1000").data.share, 0.25);
});
test("a silent log is a warning, unless the job is new or the computer slept", () => {
  says(look("step 1200/5000", { log: old }), "warn", "nothing new in its log for 20 minutes, at step 1200 of 5000");
  assert.equal(look("step 1200/5000", { log: old, job: { quiet: 30 } }).level, "ok");
  assert.equal(look("step 1200/5000", { log: old, job: { added: NOW - MINUTE } }).level, "ok");
  assert.equal(look("step 1200/5000", { log: old, known: { looked: NOW - 60 * MINUTE, size: 1 } }).level, "ok");
  assert.equal(look("step 1200/5000", { log: old, known: { looked: NOW - MINUTE, size: 0 } }).level, "ok");
  says(judge({ job: { name: "refiner", added: NOW - 60 * MINUTE }, log: null, now: NOW }), "warn", "its log file isn't there");
});
test("a process that is gone is bad, unless the log shows the end", () => {
  const gone = (text, more) => look(text, { alive: false, log: { changed: NOW - 3 * MINUTE }, ...more });
  says(gone("step 1200/5000"), "bad", "its process is gone, at step 1200 of 5000");
  assert.equal(gone("hello").level, "warn");
  assert.equal(gone("step 1200/5000", { log: {} }).data.state, "running");
  for (const text of ["step 5000/5000", "step 4800/5000\nstep 4900/5000", "step 1200/5000\nTraining complete."]) says(gone(text), "ok", "finished");
  assert.equal(gone("step 1200/5000", { job: { done: NOW } }).level, "ok");
});
test("a crash is bad, one the job got over isn't", () => {
  const trace = "Traceback (most recent call last):\n  File \"x\"\nValueError: no";
  says(look(`step 1200/5000\n${trace}`), "bad", "it crashed with a Python error, at step 1200 of 5000");
  assert.equal(look(` 1%|█| 12/999 [00:01<00:09]\n${trace}\n 1%|█| 13/999 [00:01<00:09]`).level, "bad");
  assert.equal(look(`step 1/9\n${trace}\nstep 2/9\nstep 3/9\nstep 4/9`).level, "ok");
  says(look("torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2 GiB"), "bad", "the GPU ran out of memory");
  assert.equal(look("step 3/9 error: 0.2\nERROR: a warning, really").level, "ok");
});
test("a loss that stays nan is bad, one bad batch isn't", () => {
  says(look("step 8/90 loss: nan\nstep 9/90 loss: nan"), "bad", "the loss is nan, at step 9 of 90");
  assert.equal(look("step 9/90 loss=-inf").level, "bad");
  assert.equal(look("step 8/90 loss: 0.3\nstep 9/90 loss: nan").level, "ok");
  assert.equal(look("will stop on loss nan\nloss information follows").level, "ok");
});
test("old jobs fall off", () => {
  assert.equal(look("", { job: { added: NOW - 15 * DAY } }).drop, true);
  assert.equal(look("", { job: { added: NOW - 5 * DAY, done: NOW - 3 * DAY } }).drop, true);
  assert.equal(!!look("", { job: { done: NOW - DAY } }).drop, false);
});
test("the worst job comes first, history and data stay small", () => {
  let s;
  for (let i = 0; i < 1000; i++) s = look(`step ${i}/5000 loss: ${1 / (i + 3)}`, { known: s?.known });
  assert.ok(s.known.points.length <= 120);
  const all = together([...Array(200).fill(s), look("step 9/90 loss: nan")]);
  assert.equal(all.text, "refiner: the loss is nan, at step 9 of 90.");
  assert.ok(JSON.stringify(all.data).length < 40000);
  assert.equal(together([]).level, "ok");
});
