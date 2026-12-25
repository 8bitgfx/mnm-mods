// A realistic status line in exactly the shape of the watch, made by the same judges. For tests and pictures only: node tests/example.mjs
import { judge as judgeGpu } from "../skill/lib/gpujudge.mjs";
import { experimentRows, status, sweepRow } from "../skill/lib/gather.mjs";
import { judge as judgeJob } from "../skill/lib/jobjudge.mjs";
import { fold } from "../skill/lib/ledger.mjs";
import * as money from "../skill/lib/money.mjs";
import * as runpod from "../skill/lib/runpod-judge.mjs";
import { judge as judgeColab } from "../skill/lib/colab.mjs";
import { room } from "../skill/lib/leases.mjs";
import { random } from "../skill/lib/stats.mjs";

const MIN = 60000, HOUR = 60 * MIN;
/** Plays a job's log line by line, as the watch would have seen it. */
function play({ name, total, minutes, line, every = 1, extra = "", now, ...job }) {
  let said;
  const start = now - minutes * MIN;
  let text = "";
  for (let m = 1; m <= minutes; m += every) { text += line(m); said = judgeJob({ job: { name, total, quiet: 15, added: start, ...job }, log: { text: (text + (m + every > minutes ? extra : "")).slice(-60000), cut: text.length > 60000, changed: start + m * MIN, size: text.length }, alive: true, known: said?.known, now: start + m * MIN }); }
  return said;
}
const more = (said, v) => { Object.assign(said.data, { host: null, exp: null, seed: null, pod: null, usd: null, peak: null }, v); return said; };

export function example(now = Date.now()) {
  const r = random(11), n = (s) => s * Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r());
  const jobs = [
    more(play({ name: "caption-lora", total: 6000, minutes: 170, every: 2, now, line: (m) => `step ${m * 24}/6000 loss: ${(0.62 + 1.9 * Math.exp(-m / 38) + n(0.035)).toFixed(4)}\n${m % 10 === 1 ? `val_loss: ${(0.78 + 1.8 * Math.exp(-m / 40) + n(0.012)).toFixed(4)}\n` : ""}` }), { peak: 9.4, hours: 2.8, usd: 0.11, seed: 1 }),
    more(play({ name: "detector-long", total: 9000, minutes: 200, every: 2, now, line: (m) => `step ${m * 40}/9000 loss: ${(0.12 + 1.4 * Math.exp(-m / 45) + n(0.02)).toFixed(4)}\n${m % 10 === 1 ? `val_loss: ${(0.55 + 1.1 * Math.exp(-m / 30) + 0.0022 * Math.max(0, m - 70) + n(0.006)).toFixed(4)}\n` : ""}` }), { peak: 5.1, hours: 3.3, usd: 1.13, pod: "pod-a", host: null }),
    more(play({ name: "refiner-fp16", total: 4000, minutes: 40, every: 1, now, line: (m) => `step ${m * 30}/4000 loss: ${(0.9 + 1.2 * Math.exp(-m / 14) + n(0.03)).toFixed(4)}\n`, exit: 1, extra: 'Traceback (most recent call last):\n  File "/home/me/refiner/train.py", line 88, in <module>\n    loss = criterion(model(x), y)\n  File "/venv/lib/python3.12/site-packages/torch/nn/modules/module.py", line 1773, in _call_impl\n    return forward_call(*args, **kwargs)\nRuntimeError: mat1 and mat2 shapes cannot be multiplied (32x512 and 768x256)\n' }), { peak: 3.2, hours: 0.7 }),
    more(play({ name: "baseline-seed-3", total: 2000, minutes: 60, now, line: (m) => `step ${Math.min(2000, m * 34)}/2000 loss: ${(0.7 + 1.5 * Math.exp(-m / 15) + n(0.03)).toFixed(4)}\n`, exit: 0 }), { peak: 4.4, hours: 1, seed: 3 }),
  ];
  let memory = {}, gpu;
  for (let m = 175; m >= 0; m--) {
    const on = m < 170 ? 1 : 0.1, used = Math.round(1900 + 9600 * on + (m < 60 && m > 18 ? 3300 : 0)), load = Math.round(on > 0.5 ? 93 + n(3) : 4);
    gpu = judgeGpu({ gpus: `GPU-1, 0, NVIDIA GeForce RTX 4080, ${used}, 16376, ${Math.max(0, Math.min(100, load))}, ${Math.round(48 + 24 * on + n(1))}, ${Math.round(60 + 220 * on + n(6))}, 320, 0x4`, memory, now: now - m * MIN }); memory = gpu.memory;
  }
  const held = [{ id: "l1", gpu: 0, gb: 10, who: "caption-lora", since: now - 170 * MIN, until: now + 9 * HOUR, pids: [] }], queue = [{ id: "l2", gb: 6, who: "an agent for refiner-fp16", since: now - 6 * MIN, until: now + HOUR, pids: [] }];
  const leases = { held, queue, rooms: room([{ index: 0, used: 11500, total: 16376 }], held, { 0: 1.9 }) };

  const events = [], exp = (id, name, change, base, spread, seeds, o = {}) => {
    events.push({ t: "exp", id, at: now - o.ago * HOUR, name, project: "captions", metric: "val_acc", goal: "max", change, hypothesis: o.why, useful: 0.005, ...(id !== "d-base" && { baseline: "d-base" }) });
    for (let s = 1; s <= seeds; s++) events.push({ t: "run", exp: id, seed: s, value: s > seeds - (o.fail ?? 0) ? null : Number((base + common[s] + n(spread)).toFixed(4)), hours: 0.9 + 0.1 * r(), usd: 0.05, ...(s > seeds - (o.fail ?? 0) && { failed: "out of memory" }) });
    if (o.verdict) events.push({ t: "set", id, at: now, values: { verdict: o.verdict, note: o.note } });
  }, common = [0, 0.002, -0.003, 0.001, 0.004, -0.002, 0.001];
  exp("d-base", "baseline", "ViT-S, lr 3e-4, 20 epochs", 0.812, 0.002, 6, { ago: 60, why: "The starting point" });
  exp("d-warm", "warmup and cosine", "500 steps of warmup, then cosine", 0.829, 0.002, 6, { ago: 40, why: "The loss jumps in the first steps, so a warmup should help", verdict: "supported" });
  exp("d-mix", "mixup 0.2", "mixup with alpha 0.2", 0.8145, 0.003, 4, { ago: 30, why: "More regularization against overfitting" });
  exp("d-wide", "twice as wide", "width 384 to 768", 0.813, 0.002, 6, { ago: 22, why: "The model is too small", verdict: "rejected", note: "No gain for three times the time" });
  exp("d-ls", "label smoothing", "label smoothing 0.1", 0.821, 0.0, 1, { ago: 5, why: "The labels are noisy" });
  exp("d-big", "batch 512", "batch 128 to 512", 0.80, 0.003, 2, { ago: 3, why: "A cleaner gradient", fail: 2, verdict: "failed", note: "Doesn't fit in 16 GB" });
  const sweep = { name: "lr-and-width", metric: "val_loss", goal: "min", phase: "finished", done: 24, pruned: 15, failed: 1, max: 50, hours: 3.4, maxHours: 6, usd: 0.4, updated: now, params: { lr: 0.00071, width: 384, dropout: 0.12 }, trials: Array.from({ length: 24 }, (_, i) => [i + 1, 0.61 + 0.35 * Math.exp(-i / 7) * r() + 0.05 * r()]), importance: { lr: 0.71, width: 0.2, dropout: 0.09 }, confirmed: { mean: 0.652, lo: 0.641, hi: 0.663, n: 5, verdict: "real", text: "" } };
  sweep.best = Math.min(...sweep.trials.map((t) => t[1]));

  const pod = (o) => ({ id: "pod-a", name: "detector", status: "RUNNING", gpu: { id: "NVIDIA GeForce RTX 4090", count: 1 }, cost: 0.34, startedAt: new Date(now - 200 * MIN).toISOString(), mounts: { persistent: { size: 50 } }, runtime: { uptime: 12000, gpus: [{ util: 91 }] }, ...o });
  const pods = [pod({}), pod({ id: "pod-b", name: "forgotten-notebook", cost: 0.79, gpu: { id: "NVIDIA A40", count: 1 }, startedAt: new Date(now - 9 * HOUR).toISOString(), runtime: { uptime: 32000, gpus: [{ util: 0 }] } })];
  let pm = null, rp;
  for (let m = 130; m >= 0; m -= 2) { rp = runpod.judge({ pods, balance: { balanceAmount: 31.4, billingMode: "PREPAID" }, memory: pm, now: now - m * MIN }); pm = rp.memory; }
  const col = judgeColab({ sessions: "[eval] gpu-t4-s-1 | Hardware: T4 | Shape: Standard | Variant: GPU", status: "[eval] gpu-t4-s-1 | Hardware: T4 | Shape: Standard | Variant: GPU | Status: BUSY (cell)", usage: "Current balance: 84.20 compute units\nUsage rate: 1.76/hr\nActive assignments: 1" });
  const days = {};
  for (let d = 13; d >= 0; d--) { const t = new Date(now - d * 24 * HOUR); days[`${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`] = Math.round((d % 5 === 2 ? 0.2 : 1.2 + 3 * r()) * 100) / 100; }
  const cash = money.judge({ memory: { days, total: Object.values(days).reduce((a, b) => a + b, 0) }, budget: { usd: 35, per: "total" }, now, rate: 1.3 });
  const strip = ({ memory: _, ...x }) => ({ ...x, age: 0 });
  const said = status({ jobs, gpu: gpu.status, leases, rows: experimentRows(fold(events)), sweeps: [sweepRow(sweep, now)], cloud: { runpod: strip(rp), colab: strip(col), money: cash }, awake: { on: true, holding: true, text: "Keeping the computer awake for 2 jobs", level: "ok" } });
  said.data.trouble = [];
  return said;
}
if (import.meta.main ?? process.argv[1]?.endsWith("example.mjs")) console.log(JSON.stringify(example()));
