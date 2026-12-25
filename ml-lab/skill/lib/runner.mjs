// Starts a job apart from the agent, so it outlives the agent's session, and writes down everything about it: code, config, data, environment, GPU memory, time, cost and result.
// Two parts: `start` hands the work to a keeper process and returns; `keep` is that process.
import { execFile, spawn, spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import { cards } from "./gpujudge.mjs";
import * as J from "./jobs.mjs";
import * as L from "./ledger.mjs";
import * as leases from "./leases.mjs";
import { errorOf, valuesOf } from "./lognumbers.mjs";
import { locked } from "./lock.mjs";
import * as record from "./record.mjs";
import { askGpus } from "./smi.mjs";
import { alive, at, newId, plain, program, read, round, sleep, stop, write } from "./store.mjs";

const EVERY = Number(process.env.MNM_LAB_EVERY ?? 10000), HOLD = 12 * 60; // minutes a lease holds without a sign of life, while its process seems to live

const quoted = (s) => `"${s.replaceAll('"', '\\"')}"`;
/**
 * Starts the keeper and gives it `text`, through a pipe and not a file, because a command can hold a secret.
 * On Windows many agents run their commands in a job object that ends everything in it with the session, detached or not. A process that WMI creates is outside of it.
 */
async function hand(text, tool, cwd) {
  if (process.platform === "win32") {
    const pipe = `\\\\.\\pipe\\ml-lab-${crypto.randomBytes(12).toString("hex")}`, server = net.createServer();
    const taken = new Promise((ok) => server.once("connection", (s) => { s.on("error", () => {}); s.end(text, () => ok(true)); }));
    await new Promise((ok, no) => { server.once("error", no); server.listen(pipe, ok); });
    const line = [process.execPath, tool, "keep", pipe].map(quoted).join(" "), ps = path.join(process.env.SystemRoot ?? "C:\\Windows", "System32/WindowsPowerShell/v1.0/powershell.exe");
    // The line comes from the environment, so nothing in it is ever read as PowerShell.
    const script = "$s = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }; $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $env:ML_LAB_LINE; CurrentDirectory = $env:ML_LAB_CWD; ProcessStartupInformation = $s }; if ($r.ReturnValue -ne 0) { exit 1 }";
    const made = await new Promise((ok) => execFile(ps, ["-NoProfile", "-NonInteractive", "-Command", script], { windowsHide: true, timeout: 20000, env: { ...process.env, ML_LAB_LINE: line, ML_LAB_CWD: cwd } }, (e) => ok(!e)));
    const got = made && await Promise.race([taken, new Promise((ok) => setTimeout(ok, 10000, false).unref())]); // unref: a timer would hold this program open
    server.close();
    if (got) return;
  }
  const keeper = spawn(process.execPath, [tool, "keep"], { detached: true, windowsHide: true, stdio: ["pipe", "ignore", "ignore"], cwd });
  keeper.on("error", () => {});
  await new Promise((ok) => keeper.stdin.end(text, ok));
  keeper.unref();
}
/** What `hand` gave: from the pipe that was named, or from stdin. */
export async function handed(pipe) {
  let text = "";
  for await (const c of pipe ? net.connect(pipe) : process.stdin) text += c;
  const { env, ...spec } = JSON.parse(text);
  // WMI starts it with the user's plain environment: the caller's own, such as a venv, has to come along.
  if (env) { for (const k of Object.keys(process.env)) if (!(k in env)) delete process.env[k]; Object.assign(process.env, env); }
  return spec;
}

/** Hands the job over and waits until it runs, waits for the GPU or failed to start. `spec`: see `keep`. */
export async function start(spec, tool) {
  const old = J.find(spec.name);
  if (old && !old.done && !Number.isInteger(old.exit) && old.pid && alive(old.pid)) stop(`"${spec.name}" is a job that still runs. Take another name.`);
  const id = newId("r"), log = path.resolve(spec.log ?? at("runs", `${id}.log`));
  fs.mkdirSync(path.dirname(log), { recursive: true });
  const { command, ...rest } = spec, job = { name: spec.name, log, run: id, own: true, added: Date.now(), quiet: spec.quiet ?? 15, total: spec.total, ckpt: spec.ckpt, ckptEvery: spec.ckptEvery, seed: spec.seed, pod: spec.pod, usdPerHour: spec.usdPerHour, metric: spec.metric, goal: spec.goal, take: spec.take, command: record.hidden(command).join(" ").slice(0, 1000) };
  write(J.fileOf(spec.name), job);
  await hand(JSON.stringify({ ...rest, command, id, log, env: { ...process.env } }), tool, spec.cwd);
  for (const began = Date.now(); Date.now() - began < 15000; await sleep(100)) {
    const j = J.find(spec.name);
    if ((j?.pid && (!j.waiting || Date.now() - began > 4000)) || Number.isInteger(j?.exit)) return j; // the lease is mostly there at once
  }
  return J.find(spec.name);
}

async function gpuNow() { try { const g = await askGpus(); return g ? cards(g.gpus) : []; } catch { return []; } }

/** The keeper. Runs `spec.command` in `spec.cwd`, with a lease when `spec.gb` or `spec.whole` asks for one, and puts the result in the ledger. */
export async function keep(spec) {
  const { name, id, command, cwd, log } = spec, update = (v) => J.update(name, v);
  const rec = { id, name, cwd, command: record.hidden(command), seed: spec.seed ?? null, at: Date.now() };
  const out = fs.openSync(log, "a"), note = (text) => fs.writeSync(out, `[ml-lab] ${text}\n`);
  let lease = null, exp = null;
  const end = (exit, extra = {}) => {
    const v = { exit, ended: Date.now(), waiting: false, ...extra };
    update(v);
    write(at("runs", `${id}.json`), { ...rec, ...v });
  };
  try {
    const [code, env] = await Promise.all([record.git(cwd), record.environment(command, cwd)]);
    if (code) { rec.git = code.info; if (code.diff) { fs.mkdirSync(at("runs"), { recursive: true }); fs.writeFileSync(at("runs", `${id}.patch`), code.diff); } }
    if (env) rec.env = env;
    for (const k of ["config", "data"]) if (spec[k]) rec[k] = { path: spec[k], ...record.hashPath(spec[k]) };
    write(at("runs", `${id}.json`), rec);
    if (!spec.noLedger) {
      const print = L.printOf({ command, seed: spec.seed, config: rec.config?.hash, code: code && `${code.info.commit}${code.info.diff ?? ""}` });
      // Two seeds that start in the same moment must find one experiment, not make two.
      exp = await locked(at("lock-ledger"), () => (spec.exp ? L.find(spec.exp) : (spec.seed !== undefined && L.experiments().find((x) => x.print === print && x.metric === spec.metric && x.verdict === "open")) || L.create({ name, hypothesis: spec.hypothesis, change: spec.change ?? (spec.hypothesis ? "" : `command: ${record.hidden(command).join(" ")}`), metric: spec.metric, goal: spec.goal, baseline: spec.baseline, project: spec.project ?? path.basename(cwd), print })));
      update({ exp: exp.id });
    }
    if (spec.gb || spec.whole) {
      update({ waiting: true, pid: process.pid });
      lease = await leases.take({ want: { ...(spec.whole ? { whole: true } : { gb: spec.gb }), ...(spec.gpu !== undefined && { gpu: spec.gpu }) }, who: name, pids: [process.pid], minutes: HOLD, wait: spec.wait ?? 0, onWait: (why) => note(`waiting for the GPU: ${why}`) });
      note(`reserved ${lease.gb} GB on GPU ${lease.gpu}`);
    }
  } catch (e) {
    note(e.message);
    end(97, { failedWhy: plain(e.message) });
    if (exp) L.addRun(exp.id, { run: id, seed: spec.seed ?? null, value: null, failed: plain(e.message, 200), hours: 0 });
    return;
  }

  const before = await gpuNow(), started = Date.now(), base = new Map(before.map((c) => [c.index, c.used ?? 0]));
  // Apart from the keeper too: if that is killed, the training goes on.
  const child = spawn(command[0], command.slice(1), { cwd, detached: true, windowsHide: true, stdio: ["ignore", out, out], env: { ...process.env, PYTHONUNBUFFERED: "1", PYTHONIOENCODING: "utf-8", MNM_LAB_RUN: id, ...(spec.seed !== undefined && { MNM_LAB_SEED: String(spec.seed) }), ...(lease && { CUDA_DEVICE_ORDER: "PCI_BUS_ID", CUDA_VISIBLE_DEVICES: String(lease.gpu) }) } });
  let failed = null;
  const over = new Promise((ok) => { child.on("error", (e) => { failed = e.code === "ENOENT" ? `there is no program "${plain(command[0], 60)}"` : e.message; ok(98); }); child.on("exit", (c, signal) => ok(c ?? (signal ? 99 : 1))); });
  let peak = 0, watts = 0, busy = 0, samples = 0, last = started, renewed = started;
  // How much more the whole card holds is only taken as this job's peak when the job reserved some of it: any other program moves that number too.
  const mine = lease ? [String(lease.gpu)] : [];
  const sample = async () => {
    const now = Date.now(), seen = await gpuNow();
    for (const c of seen.filter((g) => mine.includes(g.index))) { peak = Math.max(peak, (c.used ?? 0) - (base.get(c.index) ?? 0)); watts += ((c.watts ?? 0) * (now - last)) / 3.6e9; busy += c.load ?? 0; }
    samples += seen.length && mine.length ? 1 : 0; last = now;
    if (lease && now - renewed > 60000) { await leases.renew(lease.id, HOLD).catch(() => {}); renewed = now; }
    if (samples % 6 === 1) update({ peak: round(peak / 1024, 3) });
  };
  if (child.pid) { update({ pid: child.pid, keeper: process.pid, started, waiting: false }); if (lease) await leases.renew(lease.id, HOLD, [process.pid, child.pid]); }
  let exit;
  while (exit === undefined) {
    exit = await Promise.race([over, sleep(EVERY)]);
    if (base.size) await sample().catch(() => {});
  }
  if (failed) note(failed);
  fs.closeSync(out);
  if (lease) await leases.release(lease.id).catch(() => {});

  const text = J.tail(log, 8 * 1024 * 1024)?.text ?? "", hours = (Date.now() - started) / 3600000, said = valuesOf(text, "gpu_peak_gb").filter(Number.isFinite), values = spec.metric ? valuesOf(text, spec.metric) : [], finite = values.filter(Number.isFinite);
  const best = finite.length ? (spec.goal === "min" ? Math.min(...finite) : Math.max(...finite)) : null, final = Number.isFinite(values.at(-1)) ? values.at(-1) : null, price = read(at("settings.json"), {}).kwh;
  const pod = spec.pod && (read(at("cloud.json"), {}).runpod?.data?.pods ?? []).find((p) => p.id === spec.pod || p.name === spec.pod);
  const usdPerHour = spec.usdPerHour ?? pod?.cost, usd = usdPerHour ? hours * usdPerHour : price && watts ? watts * price : null;
  const stopped = J.find(name)?.stopped, peakGb = said.length ? round(Math.max(...said), 3) : peak > 100 ? round(peak / 1024, 3) : null, broke = exit !== 0 && !stopped ? failed ?? errorOf(text.split(/\r?\n/).slice(-80))?.error ?? "" : "", why = exit !== 0 ? (stopped ? "stopped on request" : broke) || `exit code ${exit}` : null;
  end(exit, { ...(broke && { broke: plain(broke, 300) }), peak: peakGb, usd: round(usd, 3), kwh: round(watts, 3), busy: samples ? Math.round(busy / samples / Math.max(1, mine.length)) : null, final, best });
  if (exp) L.addRun(exp.id, { run: id, seed: spec.seed ?? null, value: exit === 0 ? (spec.take === "best" ? best : final) : null, best, hours: round(hours, 4), ...(usd !== null && { usd: round(usd, 4) }), ...(peakGb && { peak: peakGb }), ...(why && { failed: plain(why, 200) }), ...(exit === 0 && spec.metric && !finite.length && { failed: `the log never says "${spec.metric}: <number>"` }), commit: rec.git?.commit?.slice(0, 10), dirty: rec.git?.dirty, config: rec.config?.hash?.slice(0, 16), data: rec.data?.hash?.slice(0, 16), env: rec.env?.hash });
}

/** A job whose keeper was killed, by a restart for example: its result still goes into the ledger. `state`: what its log says. */
export function settle(job, state) {
  if (!job.own || !job.run || Number.isInteger(job.exit) || !["finished", "dead", "failed"].includes(state) || (job.pid && alive(job.pid)) || (job.keeper && alive(job.keeper))) return false;
  const all = job.metric && state === "finished" ? valuesOf(J.tail(job.log, 8 * 1024 * 1024)?.text ?? "", job.metric).filter(Number.isFinite) : [], best = all.length ? (job.goal === "min" ? Math.min(...all) : Math.max(...all)) : null, value = job.take === "best" ? best : all.at(-1) ?? null;
  const ended = fs.statSync(job.log, { throwIfNoEntry: false })?.mtimeMs ?? Date.now(), exit = state === "finished" ? 0 : 95;
  J.update(job.name, { exit, ended, final: all.at(-1) ?? null, best });
  if (job.exp) L.addRun(job.exp, { run: job.run, seed: job.seed ?? null, value, best, hours: round(Math.max(0, ended - (job.started ?? job.added)) / 3600000, 4), ...(exit && { failed: "its process vanished: killed, or the computer went off" }) });
  return true;
}

/** When a process began, or null when nobody can tell. */
function born(pid) {
  const win = process.platform === "win32", ps = path.join(process.env.SystemRoot ?? "C:\\Windows", "System32/WindowsPowerShell/v1.0/powershell.exe");
  const r = win ? spawnSync(ps, ["-NoProfile", "-NonInteractive", "-Command", `(Get-Process -Id ${Number(pid)}).StartTime.ToUniversalTime().ToString("o")`], { windowsHide: true, encoding: "utf8", timeout: 20000 }) : spawnSync("ps", ["-o", "lstart=", "-p", String(Number(pid))], { encoding: "utf8", timeout: 10000, env: { ...process.env, LC_ALL: "C" } });
  return Date.parse((r.stdout ?? "").trim()) || null;
}

/** Ends a job that `run` started, with everything it started itself. Only for the agent's own job or on the user's word. */
export function end(name) {
  const j = J.find(name);
  if (!j) stop(`There is no job "${name}"`);
  if (!j.own) stop(`"${name}" wasn't started with run, so this tool doesn't stop it`);
  if (Number.isInteger(j.exit) || !j.pid || !alive(j.pid)) stop(`"${name}" doesn't run any more`);
  // After a restart of the computer the number can belong to another program, which must not be ended. A minute of slack for a keeper that was slow to start.
  if (born(j.pid) > (j.waiting ? j.added : j.started ?? j.added) + 60000) stop(`"${name}" doesn't run any more: process ${j.pid} is another program now, and it stays`);
  J.update(name, { stopped: Date.now() });
  if (process.platform === "win32") spawnSync(program("taskkill"), ["/PID", String(j.pid), "/T", "/F"], { windowsHide: true });
  else try { process.kill(j.waiting ? j.pid : -j.pid, "SIGTERM"); } catch {}
  if (j.waiting) J.update(name, { exit: 96, ended: Date.now(), waiting: false }); // it was still in the queue: nobody is left to write this
}
