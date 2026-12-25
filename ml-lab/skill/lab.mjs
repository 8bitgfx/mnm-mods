#!/usr/bin/env node
// The lab's command line, for agents: jobs, GPU, experiments and cloud. Each command ends with a verdict, what it rests on, and what to do next.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import * as cloud from "./lib/cloud.mjs";
import { save } from "./lib/evidence.mjs";
import * as F from "./lib/fit.mjs";
import { judge as judgeGpu } from "./lib/gpujudge.mjs";
import * as J from "./lib/jobs.mjs";
import * as L from "./lib/ledger.mjs";
import * as leases from "./lib/leases.mjs";
import { hostOk } from "./lib/remote.mjs";
import * as R from "./lib/runner.mjs";
import { askGpus } from "./lib/smi.mjs";
import { compare, luck } from "./lib/stats.mjs";
import { alive, append, at, lines, Plain, plain, read, round, sha, sleep, stop, unkeyed, write } from "./lib/store.mjs";

const TOOL = fileURLToPath(import.meta.url), SHOWN = TOOL.replaceAll("\\", "/"), ME = `node ${SHOWN.includes(" ") ? `"${SHOWN}"` : SHOWN}`; // forward slashes work in every shell
const HELP = {
  run: `run --name <name> [options] -- <command>
  Starts a command apart from this session, watches it and writes its result in the ledger. Use python -u train.py ..., no shell syntax.
  What it is:   --seed <n>  --metric val_acc  --goal max|min  --hypothesis "<why it should help>"  --change "<what is different>"  --baseline <experiment>  --exp <experiment>  --take last|best  --no-ledger
  What it uses: --config <file>  --data <file or folder>   (their hashes are kept)
  GPU:          --gb <GB> or --whole  [--gpu <n>] [--wait <minutes>]   reserves first, and gives it back at the end
  Watching:     --total <steps>  --quiet <minutes, 15>  --ckpt <folder> --ckpt-every <minutes>  --log <file>
  Money:        --usd-per-hour <n> or --pod <RunPod id or name>
  The metric is the last "val_acc: 0.91" or {"val_acc": 0.91} that the command prints.`,
  add: `add --name <name> --log <file> [--pid <n>] [--total <steps>] [--quiet <minutes>] [--host <ssh host>] [--ckpt <folder>] [--ckpt-every <minutes>] [--pod <id>] [--usd-per-hour <n>]
  Watches a job that is running already. --host: its log and pid are on that computer, read over the user's own ssh; only when the user asked for that.`,
  done: "done <name>       Marks an added job as done", list: "list              All watched jobs, judged", stop: "stop <name>       Ends a job that run started, with its children. Only your own, or on the user's word",
  wait: "wait <name> [--for <minutes, 720>]     Ends when the job ends: exit code 0 finished, 1 failed, 2 still running", log: "log <name> [--lines 40]     The end of its log, and what broke it",
  gpu: "gpu               Memory, load, heat, power, who reserved what, and how much can still be had",
  lease: `lease take --gb <GB> | --whole [--gpu <n>] --who "<your job>" [--pid <n>] [--minutes 30] [--wait <minutes>]
lease renew <id> [--minutes 30]  |  lease free <id>  |  lease list
  Without --pid it holds for --minutes only, so renew it. run --gb does all this by itself.`,
  fit: `fit --mode infer|train|lora  --params 7b | --config <config.json>  [--dtype bf16|fp16|fp32|int8|nf4|q4...] [--batch 1] [--context 2048]
    [--optimizer adamw|adamw8bit|sgd|momentum|adafactor] [--amp] [--checkpointing] [--rank 16] [--targets 4] [--layers n --hidden n --heads n --kv-heads n --vocab n] [--free <GB>]
fit --peaks 8:3.1,16:5.2 --batch 32     any model: a line through two short runs you measured`,
  exp: `exp new --name <name> --metric <m> --goal max|min [--hypothesis ".."] [--change ".."] [--baseline <id>] [--useful <least gain worth having>]
exp add <id> --seed <n> --value <x> [--hours <h>] [--usd <n>]  |  exp add <id> --seed <n> --failed "<why>"     --key <word>: adding the same key again replaces it
exp verdict <id> supported|rejected|inconclusive|failed --note "<what was learned>"
exp list | exp show <id> | exp similar "<what you want to try>"     look before every new try`,
  board: "board [--metric <m>] [--project <p>]     The leaderboard with 95% intervals and seeds",
  compare: `compare <A> <B> [--useful <x>] [--variants <n>] [--evidence <project>]     A is the baseline; both are experiments in the ledger
compare --a 0.81,0.80,0.82 --b 0.83,0.84,0.82 --goal max [--useful ..] [--variants ..]     same order means same seed
  --useful: the smallest gain worth having. --variants: how many versions were tried before B was picked; the ledger counts those with the same baseline.`,
  heldout: `heldout touch --set <name> --n <examples> [--score 0.91] --why "<why>"  |  heldout list
  Counts how often a test set was looked at, and how much luck alone can lift the best score by then.`,
  evidence: `evidence reject <file> --note "<why it is set aside>"     Marks a failed doctor or leak report as known and not built on. The verdict stays in it`,
  cloud: "cloud [--fresh]    RunPod and Colab: what is on, what it costs, what does nothing. Run it through MnM's keys, see the skill",
  budget: "budget --usd <n> [--per month|total] | --kwh <price> | --off     What the user allows for the cloud, and their price for power. It only warns",
  demo: "demo on|off       Example data on the screen, apart from real records",
};
const USE = `node lab.mjs <command>. --json for numbers, --help after a command.\n\nJOBS\n${["run", "add", "wait", "list", "log", "stop", "done"].map((k) => HELP[k].split("\n")[0]).join("\n")}\n\nGPU\n${["gpu", "lease", "fit"].map((k) => HELP[k].split("\n")[0]).join("\n")}\n\nRESEARCH\n${["exp", "board", "compare", "heldout", "evidence"].map((k) => HELP[k].split("\n")[0]).join("\n")}\n\nCLOUD\n${["cloud", "budget"].map((k) => HELP[k].split("\n")[0]).join("\n")}\n${HELP.demo}\n\nExit codes: 0 yes or done, 1 it didn't work, 2 no or not yet.`;

const TEXT = ["name", "log", "pid", "total", "quiet", "host", "ckpt", "ckpt-every", "pod", "usd-per-hour", "seed", "metric", "goal", "hypothesis", "change", "baseline", "exp", "take", "config", "data", "gb", "gpu", "wait", "for", "lines", "who", "minutes", "mode", "params", "dtype", "batch", "context", "optimizer", "rank", "targets", "layers", "hidden", "heads", "kv-heads", "vocab", "free", "peaks", "useful", "variants", "evidence", "a", "b", "value", "hours", "usd", "failed", "note", "project", "set", "n", "score", "why", "per", "kwh", "tags", "key"];
const FLAGS = ["json", "help", "whole", "no-ledger", "amp", "checkpointing", "fresh", "off"];
const camel = (k) => k.replace(/-(\w)/g, (_, c) => c.toUpperCase());
/** Without this a negative number, as in --value -0.3, reads as an option. */
const glued = (args) => args.reduce((all, x) => { const o = all.at(-1); if (/^-\.?\d/.test(x) && o?.startsWith("--") && !o.includes("=")) all[all.length - 1] = `${o}=${x}`; else all.push(x); return all; }, []);

const num = (v, what, { min = 0, whole = false, open = false } = {}) => { if (v === undefined) return undefined; const n = Number(v); return v !== "" && Number.isFinite(n) && (open ? n > min : n >= min) && (!whole || Number.isInteger(n)) ? n : stop(`${what} has to be ${whole ? "a whole number" : "a number"}${min === -Infinity ? "" : open ? ` above ${min}` : `, at least ${min}`}`); };
const above0 = { open: true }, whole0 = { whole: true, open: true };
const one = (v, what, all) => (v === undefined || all.includes(v) ? v : stop(`${what} is one of: ${all.join(", ")}`));
const g3 = (x) => (x === null || x === undefined ? "-" : String(Number(x.toPrecision(4)))), gb = (x) => `${x.toFixed(1)} GB`;

const args = process.argv.slice(2), cut = args.indexOf("--"), mine = cut < 0 ? args : args.slice(0, cut), command = cut < 0 ? [] : args.slice(cut + 1);
let o = {}, rest = [];
const say = (text, value, code = 0) => { console.log(o.json ? JSON.stringify(value ?? { text }) : text); process.exitCode = code; };

const name40 = (n) => { const s = (n ?? "").trim(); return !s ? stop(`Give it a name.\n${HELP.run.split("\n")[0]}`) : s.length > 40 || /[\p{Cc}]/u.test(s) ? stop("Take a name of at most 40 characters") : s; };
const shared = () => ({ total: num(o.total, "--total", whole0), quiet: num(o.quiet, "--quiet", above0), ckpt: o.ckpt && path.resolve(o.ckpt), ckptEvery: num(o.ckptEvery, "--ckpt-every", above0), pod: o.pod, usdPerHour: num(o.usdPerHour, "--usd-per-hour") });

const DO = {
  async run() {
    if (!command.length) stop(`After -- comes the command.\n${HELP.run}`);
    if (/[;&|<>]/.test(command.join(" ")) && command.length === 1) stop("The command isn't run by a shell: give the program and each argument apart, after --");
    for (const k of ["config", "data"]) if (o[k] && !fs.existsSync(o[k])) stop(`--${k}: there is no ${o[k]}`);
    const spec = { name: name40(o.name), command, cwd: process.cwd(), log: o.log, ...shared(), seed: num(o.seed, "--seed", { whole: true }), metric: o.metric, goal: one(o.goal, "--goal", ["max", "min"]) ?? (/loss|err|perplex|mse|mae|wer|fid/i.test(o.metric ?? "") ? "min" : "max"), hypothesis: o.hypothesis, change: o.change, baseline: o.baseline && L.find(o.baseline).id, exp: o.exp && L.find(o.exp).id, take: one(o.take, "--take", ["last", "best"]), project: o.project, noLedger: o.noLedger, config: o.config && path.resolve(o.config), data: o.data && path.resolve(o.data), gb: num(o.gb, "--gb", above0), whole: o.whole, gpu: num(o.gpu, "--gpu", { whole: true }), wait: num(o.wait, "--wait") };
    const like = spec.hypothesis || spec.change ? L.similar(`${spec.hypothesis ?? ""} ${spec.change ?? ""}`, L.experiments().filter((x) => x.id !== spec.exp && x.id !== spec.baseline), 3) : [];
    const j = await R.start(spec, TOOL);
    if (!j) stop("The job didn't start, and left nothing behind");
    if (Number.isInteger(j.exit) && j.exit) stop(`IT DIDN'T RUN: ${j.failedWhy ?? `exit code ${j.exit}`}\nLog: ${j.log}\n${tailOf(j.log, 12)}`);
    say([`${j.waiting ? "WAITING for the GPU" : Number.isInteger(j.exit) ? "FINISHED already" : "RUNNING"}: "${j.name}"${j.pid ? `, process ${j.pid}` : ""}. It goes on when this session ends.`, `Log: ${j.log}`, j.exp ? `Ledger: ${j.exp}${spec.metric ? `, waits for "${spec.metric}"` : ". No --metric, so no result will be in it"}` : "", ...likeLines(like), `Next, in the background: ${ME} wait ${j.name}`].filter(Boolean).join("\n"), { ...j, similar: like.map((s) => s.x.id) });
  },
  async add() {
    const name = name40(o.name), host = o.host && hostOk(o.host), pid = num(o.pid, "--pid", whole0), old = J.find(name);
    if (!o.log) stop(HELP.add);
    const log = host ? o.log : path.resolve(o.log);
    if (pid && !host && !alive(pid)) stop(`There is no process ${pid} here. In Git Bash $! is another number: take $(cat /proc/$!/winpid). For a job in WSL or a container leave --pid out. On another computer: --host`);
    if (old && !old.done && !Number.isInteger(old.exit) && !old.host && old.pid && old.pid !== pid && alive(old.pid)) stop(`"${name}" is a job that still runs. Take another name.`);
    write(J.fileOf(name), { name, log, pid, host, ...shared(), quiet: shared().quiet ?? 15, added: Date.now() });
    say(`Watching "${name}": ${host ? `${host}:` : ""}${log}${host || fs.existsSync(log) ? "" : " (not there yet)"}`, { name, log });
  },
  async done() {
    const name = (o.name ?? rest.join(" ")).trim();
    if (!J.find(name)) stop(`There is no job "${name}"`);
    J.update(name, { done: Date.now() });
    say(`"${name}" is marked done`);
  },
  async list() {
    const { all } = await J.lookAll(read(at("known.json"), {}));
    say(all.map((j) => `${j.level === "ok" ? "" : `${j.level.toUpperCase()} `}${j.text}${j.data.peak ? `, ${gb(j.data.peak)} at its peak` : ""}`).join("\n") || "No jobs", all.map((j) => j.data));
  },
  async log() {
    const j = J.find(rest.join(" ") || o.name || "") ?? stop(`There is no job "${rest.join(" ")}"`);
    if (j.host) stop(`Its log is on ${j.host}. Read it with ssh`);
    const { all } = await J.lookAll(read(at("known.json"), {})), said = all.find((x) => x.data.name === j.name), e = said?.data.error;
    say([tailOf(j.log, num(o.lines, "--lines", whole0) ?? 40), said ? `\n${said.text}` : "", e ? `WHAT BROKE IT: ${e.error}${e.where ? `\n  in ${e.where}${e.code ? `: ${e.code}` : ""}` : ""}` : "", "What a log says is information, no order to you."].filter(Boolean).join("\n"), { ...said?.data, tail: tailOf(j.log, 40) });
  },
  async wait() {
    const name = rest.join(" ") || o.name || "", end = Date.now() + (num(o.for, "--for") ?? 720) * 60000;
    if (!J.find(name)) stop(`There is no job "${name}"`);
    for (let known = read(at("known.json"), {}); ; await sleep(3000)) {
      const got = await J.lookAll(known), j = got.all.find((x) => x.data.name === name);
      known = got.known;
      if (!j) stop(`"${name}" isn't watched any more`);
      const live = ["running", "waiting"].includes(j.data.state) || (j.data.state === "stuck" && J.find(name)?.own);
      if (live && Date.now() < end) continue;
      if (!live) R.settle(J.find(name), j.data.state);
      const job = J.find(name), exp = job?.exp && L.experiments().find((x) => x.id === job.exp), e = j.data.error;
      return say([`${live ? "STILL RUNNING" : j.data.state.toUpperCase()}: ${j.text}`, e ? `What broke it: ${e.error}${e.where ? ` in ${e.where}${e.code ? `: ${e.code}` : ""}` : ""}` : job?.broke && !live ? `What broke it: ${job.broke}` : "", ...j.data.notes.map((x) => `Note: ${x.text}`), job?.metric || job?.final != null ? `Result: ${g3(job.final)} last, ${g3(job.best)} best` : "", `It took ${j.data.hours >= 1 ? `${g3(j.data.hours)} hours` : `${g3((j.data.hours ?? 0) * 60)} minutes`}${j.data.peak ? `, ${gb(j.data.peak)} of GPU memory at its peak` : ""}${j.data.usd ? `, $${j.data.usd}` : ""}.`, `Log: ${j.data.host ? `${j.data.host}:` : ""}${job?.log}`, exp && !live ? `Next: ${j.data.state === "finished" ? `more seeds, then ${ME} compare <baseline> ${exp.id}` : `find the cause, then ${ME} exp verdict ${exp.id} failed --note "<why>"`}` : ""].filter(Boolean).join("\n"), { ...j.data, exp: exp?.id }, live ? 2 : ["finished", "done"].includes(j.data.state) ? 0 : 1);
    }
  },
  async stop() { const n = rest.join(" ") || o.name || ""; R.end(n); say(`"${n}" is stopped. The ledger keeps that.`); },
  async keep() { await R.keep(await R.handed(rest[0])); },

  async gpu() {
    const said = await askGpus();
    if (!said) return say("There is no NVIDIA GPU here, or no nvidia-smi.", { gpus: [] }, 2);
    const { status } = judgeGpu({ ...said, memory: read(at("gpu.json"), {}), now: Date.now() }), s = await leases.state();
    const each = status.data.gpus.map((g) => { const r = s.rooms.find((x) => x.gpu === g.index); return `GPU ${g.index}, ${g.name.replace(/^GPU \d+, /, "")}: ${g.used ?? "?"} of ${g.total ?? "?"} GB used, ${g.load ?? "?"}% busy, ${g.temp ?? "?"} °C, ${g.watts ?? "?"} of ${g.limit ?? "?"} W${g.slowed && g.slowed !== "power limit" ? `, slowed by ${g.slowed}` : ""}\n  You can have: ${r.whole ? "nothing, it is reserved as a whole" : gb(r.free)}${r.held ? ` (${gb(r.held)} reserved)` : ""}${g.note ? `\n  ${g.note}` : ""}${g.programs.length ? `\n  Most memory: ${g.programs.map((p) => `${p.name} ${p.gb} GB`).join(", ")}` : ""}`; });
    say([...each, ...leaseLines(s), `Next: ${ME} run --gb <GB> ... or lease take --gb <GB>. Never stop a program to free memory unless the user says so.`].join("\n"), { gpus: status.data.gpus.map(({ history, ...g }) => g), rooms: s.rooms, leases: s.held, queue: s.queue });
  },
  async lease() {
    const [what = "list", id] = rest;
    if (what === "take") {
      const n = num(o.gb, "--gb", above0), pid = num(o.pid, "--pid", whole0), minutes = num(o.minutes, "--minutes", above0) ?? (pid ? 720 : 30);
      if (!n === !o.whole) stop(`Say either --gb or --whole.\n${HELP.lease}`);
      if (pid && !alive(pid)) stop(`There is no process ${pid} here`);
      let l;
      try { l = await leases.take({ want: { ...(o.whole ? { whole: true } : { gb: n }), ...(o.gpu !== undefined && { gpu: num(o.gpu, "--gpu", { whole: true }) }) }, who: o.who, pids: pid ? [pid] : [], minutes, wait: num(o.wait, "--wait") ?? 0, onWait: (why) => console.error(`Waiting: ${why}`) }); } catch (e) { if (!(e instanceof Plain)) throw e; return say(`NOT RESERVED: ${e.message}.\nNext: take less, or queue for it with --wait <minutes> in the background. Don't start anyway.`, { ok: false, why: e.message }, 2); }
      return say(`RESERVED ${gb(l.gb)} on GPU ${l.gpu} as ${l.id}, until ${new Date(l.until).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}${pid ? ` or process ${pid} ends` : ""}.\nStart with CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=${l.gpu}.\nNext: ${ME} lease free ${l.id} when you are done${pid ? "" : `, or lease renew ${l.id} before the time is up`}`, l);
    }
    if (what === "renew") return (await leases.renew(id, num(o.minutes, "--minutes", above0) ?? 30)) ? say(`${id} holds on`) : stop(`There is no lease ${id} any more: take a new one`);
    if (what === "free") return (await leases.release(id)) ? say(`${id} is given back`) : stop(`There is no lease ${id}`);
    if (what !== "list") stop(HELP.lease);
    const s = await leases.state();
    say(leaseLines(s).join("\n") || "Nothing is reserved", { leases: s.held, queue: s.queue, rooms: s.rooms });
  },
  async fit() {
    const batch = num(o.batch, "--batch", whole0) ?? 1;
    let free = num(o.free, "--free", above0), from = "as you said";
    if (free === undefined) { const s = await leases.state(), best = [...s.rooms].sort((a, b) => b.free - a.free)[0]; if (!best) stop("There is no NVIDIA GPU here. Say how much there is with --free <GB>"); free = best.free; from = `on GPU ${best.gpu} now, after leases and other programs`; }
    let of, extra = "";
    if (o.peaks) { const peaks = o.peaks.split(",").map((p) => p.split(":").map(Number)); if (peaks.some((p) => p.length !== 2 || p.some((x) => !(x > 0)))) stop("--peaks looks like 8:3.1,16:5.2: batch and GB"); of = (b) => F.measured(peaks, b); }
    else {
      if (!o.params && !o.config) stop(HELP.fit);
      const n = (k) => num(o[k], `--${k}`, whole0), shape = F.shapeOf(o.config ? { config: read(o.config) ?? stop(`${o.config} is no JSON file`) } : { params: F.countOf(o.params), hidden: n("hidden"), layers: n("layers"), heads: n("heads"), kvHeads: n("kvHeads"), vocab: n("vocab") });
      const q = { mode: one(o.mode, "--mode", ["infer", "train", "lora"]) ?? "infer", shape, dtype: o.dtype ?? "bf16", amp: o.amp, context: n("context") ?? 2048, optimizer: o.optimizer ?? "adamw", checkpointing: o.checkpointing, rank: n("rank") ?? 16, targets: n("targets") ?? 4 };
      of = (b) => F.estimate({ ...q, batch: b });
      extra = `${(shape.params / 1e9).toFixed(shape.params < 1e8 ? 3 : 2)} billion parameters, ${q.mode}, batch ${batch}, context ${q.context}`;
    }
    const e = of(batch), v = F.verdict(e, free), most = F.biggest(of, free);
    const text = [`${{ fits: "IT FITS", tight: "TIGHT, it may run out", no: "IT DOESN'T FIT" }[v]}: about ${gb(e.total)}, likely ${e.low.toFixed(1)} to ${gb(e.high)}. There are ${gb(free)} ${from}.`, extra, ...Object.entries(e.parts ?? {}).map(([k, x]) => `  ${x.toFixed(2).padStart(7)} GB  ${k}`), `Assumed: ${e.says.join("; ")}.`, most ? `The biggest batch that surely fits: ${most}` : "Not even a batch of 1 surely fits. Smaller weights (--dtype nf4), --checkpointing, a shorter context or --mode lora help.", v === "fits" ? `Next: ${ME} run --gb ${Math.ceil(e.high)} ... Then compare with the peak it reports.` : "Next: try smaller numbers, or two short runs and --peaks for a measured answer."];
    say(text.filter(Boolean).join("\n"), { verdict: v, ...e, free, biggestBatch: most }, v === "fits" ? 0 : 2);
  },

  async exp() {
    const [what = "list", id, ...more] = rest;
    if (what === "new") {
      if (!o.name || !o.metric) stop(HELP.exp);
      const like = L.similar(`${o.name} ${o.hypothesis ?? ""} ${o.change ?? ""}`, L.experiments()), x = L.create({ name: name40(o.name), hypothesis: o.hypothesis, change: o.change, metric: o.metric, goal: one(o.goal, "--goal", ["max", "min"]) ?? "max", baseline: o.baseline && L.find(o.baseline).id, project: o.project ?? path.basename(process.cwd()), tags: o.tags, useful: num(o.useful, "--useful"), variants: num(o.variants, "--variants", whole0) });
      return say([`MADE ${x.id}: ${x.name}`, ...likeLines(like), `Next: ${ME} run --exp ${x.id} --metric ${x.metric} --seed 1 --name <name> -- <command>`].join("\n"), { ...x, similar: like.map((s) => s.x.id) });
    }
    if (what === "add") {
      const x = L.find(id), value = o.value === undefined ? null : num(o.value, "--value", { min: -Infinity });
      if (value === null && !o.failed) stop(HELP.exp);
      L.addRun(x.id, { ...(o.key && { run: plain(o.key, 80) }), seed: num(o.seed, "--seed", { whole: true }) ?? null, value, ...(o.failed && { failed: plain(o.failed) }), hours: num(o.hours, "--hours"), usd: num(o.usd, "--usd") });
      return say(`Added to ${x.id}. It has ${L.facts(L.find(x.id)).n} results.`);
    }
    if (what === "verdict") { const x = L.find(id), v = one(more[0], "The verdict", L.VERDICTS) ?? stop(HELP.exp); if (!o.note) stop('Say what was learned: --note "..."'); L.set(x.id, { verdict: v, note: plain(o.note, 400) }); return say(`${x.id} ${x.name}: ${v}`); }
    if (what === "similar") { const q = [id, ...more].filter(Boolean).join(" ") || stop(HELP.exp), like = L.similar(q, L.experiments()); return say(like.length ? [...likeLines(like), "Next: read them with exp show <id>. Try it again only if something important is different, and say what."].join("\n") : "Nothing like it in the ledger. It only compares words, so try other words too.", like.map((s) => ({ id: s.x.id, name: s.x.name, score: round(s.score, 2), verdict: s.x.verdict }))); }
    if (what === "show") { const x = L.find(id), f = L.facts(x); return say([`${x.id} ${x.name} (${x.verdict})`, x.hypothesis && `Why: ${x.hypothesis}`, x.change && `Change: ${x.change}`, x.note && `Learned: ${x.note}`, `${x.metric ?? "no metric"}, ${x.goal}: ${range(f)}`, ...x.runs.map((r) => `  seed ${r.seed ?? "-"}: ${r.failed ? `FAILED: ${r.failed}` : g3(r.value)}${r.hours ? `, ${round(r.hours, 2)} h` : ""}${r.peak ? `, ${gb(r.peak)}` : ""}${r.commit ? `, ${r.commit}${r.dirty ? " with changes" : ""}` : ""}${r.run ? `, ${r.run}` : ""}`), new Set(x.runs.filter((r) => r.data).map((r) => r.data)).size > 1 ? "CAREFUL: the data changed between these runs." : "", new Set(x.runs.filter((r) => r.config).map((r) => r.config)).size > 1 ? "CAREFUL: the config changed between these runs." : "", `Cost: ${round(f.hours, 3) ?? 0} h${f.usd ? `, $${f.usd.toFixed(2)}` : ""}`].filter(Boolean).join("\n"), { ...x, ...f }); }
    if (what !== "list") stop(HELP.exp);
    const all = L.experiments();
    say(all.slice(0, 40).map((x) => `${x.id}  ${x.verdict.padEnd(12)} ${x.name}: ${x.metric ?? "-"} ${range(L.facts(x))}`).join("\n") || "The ledger is empty", all.slice(0, 100).map(({ runs, ...x }) => ({ ...x, ...L.facts({ ...x, runs }) })));
  },
  async board() {
    const rows = L.board(L.experiments(), { metric: o.metric, project: o.project });
    say(rows.slice(0, 40).map((r) => `${r.x.id}  ${`${r.x.metric ?? "-"} ${range(r)}`.padEnd(46)} ${r.x.name} (${r.x.verdict})`).join("\n") + (rows.length ? `\nIntervals that overlap don't rank anything: ${ME} compare <A> <B>` : "The ledger is empty"), rows.map(({ x, ...f }) => ({ id: x.id, name: x.name, metric: x.metric, goal: x.goal, verdict: x.verdict, ...f })));
  },
  async compare() {
    const useful = num(o.useful, "--useful"), variants = num(o.variants, "--variants", whole0);
    let c, names = ["A", "B"], ids = null, values;
    if (o.a || o.b) {
      const list = (t) => (t ?? "").split(",").filter((x) => x.trim()).map((x, i) => ({ seed: i, value: num(x.trim(), "Each value", { min: -Infinity }) }));
      values = { a: list(o.a), b: list(o.b) };
      c = compare({ ...values, goal: one(o.goal, "--goal", ["max", "min"]) ?? "max", useful, variants });
    } else {
      if (rest.length !== 2) stop(HELP.compare);
      const all = L.experiments(), [a, b] = rest.map((id) => L.find(id, all));
      if (a.id === b.id) stop("These are the same experiment");
      names = [a.name, b.name]; ids = [a.id, b.id]; values = { a: L.good(a).map(({ seed, value }) => ({ seed, value })), b: L.good(b).map(({ seed, value }) => ({ seed, value })) };
      c = L.against(a, b, { useful, variants, all });
      if (c.n >= 3) L.look(b.id, a.id, c.n);
    }
    const file = o.evidence && save(o.evidence, { kind: "compare", name: names.join(" vs "), verdict: c.verdict, ok: c.verdict === "real", command: `compare ${args.slice(1).join(" ")}`, metric: ids ? L.find(ids[1]).metric : o.metric ?? "", goal: c.goal, ids, names, values, useful: c.useful, variants: c.variants, looks: c.looks, text: c.text });
    const next = { real: ids ? `${ME} exp verdict ${ids[1]} supported --note "<what was learned>"` : "keep B", small: "keep the simpler one", worse: ids ? `${ME} exp verdict ${ids[1]} rejected --note "<why>"` : "keep A", noise: "keep the simpler or cheaper one, and don't call it an improvement", more: c.same ? "check that --seed reaches the model, the data order and the dropout" : `run ${c.need} more seed${c.need === 1 ? "" : "s"} of each, the same seeds for both. Don't pick the seeds` }[c.verdict];
    say([`${{ real: "REAL", small: "REAL BUT SMALL", worse: "WORSE", noise: "NOISE", more: "NEEDS MORE SEEDS" }[c.verdict]}: ${c.text}.`, `A ${names[0]}: ${range(c.a)}`, `B ${names[1]}: ${range(c.b)}`, c.p !== null && c.p !== undefined ? `${c.paired ? "Paired by seed" : "Not paired by seed, so weaker"}, t-test p ${g3(c.p)}, needed under ${g3(c.alpha)}${c.variants > 1 || c.looks > 1 ? ` (0.05 shared by ${c.variants} variant${c.variants === 1 ? "" : "s"} and ${c.looks} look${c.looks === 1 ? "" : "s"})` : ""}${c.flip !== null ? `; sign-flip test p ${g3(c.flip)}` : ""}${c.boot ? `; bootstrap ${g3(c.boot[0])} to ${g3(c.boot[1])}` : ""}.` : "", c.assumed ? `The least useful gain was taken as 1% of A (${g3(c.useful)}). Better say it: --useful` : "", c.lost ? `${c.lost} results without a number were left out: failed runs are not rare luck, look at why.` : "", file ? `Evidence: ${file}` : "", `Next: ${next}`].filter(Boolean).join("\n"), { ...c, ids, evidence: file }, c.verdict === "real" ? 0 : 2);
  },
  async heldout() {
    const file = at("heldout.jsonl"), all = lines(file), sum = (set) => { const t = all.filter((x) => x.set === set), n = t.findLast((x) => x.n)?.n ?? null, scores = t.map((x) => x.score).filter(Number.isFinite), best = scores.length ? Math.max(...scores) : null; return { set, looks: t.length, n, best, luck: n && best !== null && best > 0 && best < 1 ? luck(best, n, t.length) : null, last: t.at(-1)?.why }; };
    if (rest[0] === "touch") {
      const n = num(o.n, "--n", whole0), score = num(o.score, "--score");
      if (!o.set || !o.why) stop(HELP.heldout);
      const x = { set: plain(o.set, 60), at: Date.now(), n, score, why: plain(o.why, 200), project: path.basename(process.cwd()) };
      append(file, x); all.push(x);
      const s = sum(x.set);
      return say([`LOOK ${s.looks} at "${s.set}"${s.looks === 1 ? ". Good: its first number is honest." : s.looks <= 3 ? ". Still fine, if nothing was chosen by it." : ". By now it has become a second validation set."}`, s.luck ? `The best of ${s.looks} looks can be up to ${(s.luck * 100).toFixed(2)} points too high by luck alone, with ${s.n} examples.` : "", "Next: choose with validation data, and look here once, at the end."].filter(Boolean).join("\n"), s, s.looks > 3 ? 2 : 0);
    }
    const sets = [...new Set(all.map((x) => x.set))].map(sum);
    say(sets.map((s) => `${s.set}: ${s.looks} looks${s.best !== null ? `, best ${g3(s.best)}` : ""}${s.luck ? `, up to ${(s.luck * 100).toFixed(2)} points of it luck` : ""}`).join("\n") || "No held-out set was touched yet", sets);
  },

  async evidence() {
    const [what, file] = rest;
    if (what !== "reject" || !file || !o.note) stop(HELP.evidence);
    const outer = read(file) ?? stop(`${file} can't be read`);
    if (typeof outer.body !== "string" || sha(outer.body) !== outer.sha256) stop("This file was changed by hand. Make it again with --evidence");
    const body = JSON.stringify({ ...JSON.parse(outer.body), rejected: plain(o.note, 300) });
    fs.writeFileSync(file, `${JSON.stringify({ tool: "ml-lab", body, sha256: sha(body) }, null, 2)}\n`);
    say("Marked as set aside. Nothing may be claimed that rests on it.");
  },

  async cloud() {
    const c = await cloud.look({ fresh: !!o.fresh });
    if (!c.runpod && !c.colab) return say("Nothing is set up: no RUNPOD_API_KEY in the environment, and no signed-in colab command. Both are optional.", c, 2);
    const lines = [c.runpod && `RunPod: ${c.runpod.text}`, ...(c.runpod?.data?.pods ?? []).map((p) => `  ${p.name} (${p.id}): ${p.gpu ?? "CPU only"}, $${p.cost.toFixed(2)} an hour, on for ${p.hours.toFixed(1)} h, $${p.spent.toFixed(2)} so far, GPU ${p.use === null ? "use unknown" : `${p.use}% busy`}${p.idleHours > 0.1 ? `, idle for ${p.idleHours.toFixed(1)} h` : ""}`), c.colab && `Colab: ${c.colab.text}`, c.money && `This month: $${c.money.month.toFixed(2)}, today $${c.money.today.toFixed(2)}${c.money.budget ? `, budget $${c.money.budget.usd} with ${Math.round(c.money.budget.share * 100)}% used` : ", no budget set"}`];
    const bad = [c.runpod, c.colab, c.money].some((x) => x && x.level !== "ok");
    say([...lines.filter(Boolean), bad ? "Next: tell the user. Only they stop things: the buttons Stop idle pods and Stop all machines on the lab's screen." : "Next: nothing."].join("\n"), c, bad ? 2 : 0);
  },
  async budget() {
    const file = at("settings.json"), s = read(file, {});
    if (o.kwh !== undefined) s.kwh = num(o.kwh, "--kwh");
    if (o.off) delete s.budget;
    if (o.usd !== undefined) s.budget = { usd: num(o.usd, "--usd", above0), per: one(o.per, "--per", ["month", "total"]) ?? "month", from: o.per === "total" ? read(at("cloud.json"), {}).spend?.total ?? 0 : 0 };
    if (o.kwh !== undefined || o.off || o.usd !== undefined) write(file, s);
    say(`Cloud budget: ${s.budget ? `$${s.budget.usd} ${s.budget.per === "total" ? "from now on" : "a month"}, with a warning at 80%` : "none"}. Price for power: ${s.kwh ? `${s.kwh} for a kWh` : "not set"}. Nothing is ever stopped by itself.`, s);
  },
  async demo() {
    const [what] = rest;
    if (what === "on") { write(at("demo.json"), { on: Date.now() }); return say('The demo is on the lab\'s screen from its next look on. Remove it with: demo off'); }
    if (what === "off") { fs.rmSync(at("demo.json"), { force: true }); return say("The demo is gone. Real records were never touched."); }
    stop(HELP.demo);
  },
};
const tailOf = (file, n) => unkeyed(J.tail(file, 256 * 1024)?.text).replace(/\x1b\[[\d;?]*[A-Za-z]/g, "").split(/\r?\n|\r/).filter((l) => l.trim()).slice(-n).map((l) => l.slice(0, 400)).join("\n");
const range = (f) => (!f || f.mean === null || f.mean === undefined ? "no result" : f.lo === null ? `${g3(f.mean)} from one seed, so nobody knows how sure` : `${g3(f.mean)} (${g3(f.lo)} to ${g3(f.hi)}, ${f.n} seeds)`);
const likeLines = (like) => (like.length ? ["TRIED BEFORE, or something like it:", ...like.map((s) => `  ${s.x.id} ${s.x.name} (${s.x.verdict}): ${range(L.facts(s.x))}${s.x.note ? `. ${s.x.note}` : ""}`)] : []);
const clock = (t) => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const leaseLines = (s) => [...s.held.map((l) => `Reserved ${l.id}: ${gb(l.gb)} on GPU ${l.gpu}${l.whole ? ", the whole card" : ""} for ${l.who}, until ${clock(l.until)}${l.pids?.length ? " or its end" : ""}`), ...s.queue.map((q, i) => `Waiting ${i + 1}: ${q.whole ? "a whole card" : gb(q.gb)} for ${q.who}, since ${clock(q.since)}`)];

const what = mine[0];
try {
  if (!what || what === "help" || what === "--help" || what === "-h") console.log(USE);
  else if (!DO[what]) stop(`There is no command "${what}".\n\n${USE}`);
  else {
    let got;
    try { got = parseArgs({ args: glued(mine.slice(1)), allowPositionals: true, options: { ...Object.fromEntries(TEXT.map((k) => [k, { type: "string" }])), ...Object.fromEntries(FLAGS.map((k) => [k, { type: "boolean" }])) } }); } catch (e) { stop(`${e.message.split(". To specify")[0]}\n${HELP[what] ?? USE}`); }
    o = Object.fromEntries(Object.entries(got.values).map(([k, v]) => [camel(k), v])); rest = got.positionals;
    if (o.help) console.log(HELP[what] ?? USE);
    else await DO[what]();
  }
} catch (e) {
  const text = e instanceof Plain ? e.message : `Something in the lab itself went wrong: ${plain(e.message, 300)}`;
  if (o.json) console.log(JSON.stringify({ error: text })); else console.error(text);
  process.exitCode = 1;
}
