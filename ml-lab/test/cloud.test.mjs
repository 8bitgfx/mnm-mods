// RunPod, Colab and money: the tests of the two old mods, adapted, with the watch and the buttons against a made-up RunPod and a made-up colab command. Never talks to the real ones.
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import * as colab from "../skill/lib/colab.mjs";
import * as cash from "../skill/lib/money.mjs";
import { isIdle, judge, stopped } from "../skill/lib/runpod-judge.mjs";

const MIN = 60000, HOUR = 60 * MIN, NOW = Date.parse("2026-12-01T12:00:00Z"), KEY = "rpa_SECRET+/made=up";
/** As in the examples of https://api.runpod.io/v2/openapi.json */
const pod = (over) => ({ id: "p1", name: "trainer", image: "x", disk: 50, env: { HF: "env-secret" }, status: "RUNNING", mounts: { persistent: { size: 20, path: "/workspace" } },
  gpu: { id: "NVIDIA GeForce RTX 4090", count: 1, vcpuCount: 16, memory: 64 }, cost: 0.44, locked: false, runtime: null, startedAt: new Date(NOW - 5 * HOUR).toISOString(), ...over });
const use = (util) => ({ uptime: 3600, gpus: [{ util, memoryUtil: 1 }] });
const money = (balanceAmount, billingMode = "PREPAID") => ({ balanceAmount, billingMode });
const now = (over) => judge({ pods: [pod({ runtime: use(90) })], balance: money(42.18), memory: null, now: NOW, ...over });

test("a pod at work is fine, and its secrets stay out", () => {
  const s = now();
  assert.deepEqual([s.level, s.text], ["ok", "1 pod on, $0.44 an hour. $42.18 left, enough for about 4 days."]);
  assert.deepEqual(s.data.pods, [{ id: "p1", name: "trainer", gpu: "RTX 4090", starting: false, cost: 0.44, hours: 5, spent: 2.2, use: 90, idleHours: 0 }]);
  assert.ok(!JSON.stringify(s).includes("env-secret"));
});
test("stopped pods are told with what their disks cost", () => {
  const s = now({ pods: [pod({ status: "EXITED" })] });
  assert.deepEqual([s.level, s.text, s.data.hoursLeft], ["ok", "No pod is on. $42.18 left. 1 stopped pod: the disks cost about $4.00 a month.", null]);
});
test("less than 3 hours of money is a warning, but not for who pays by invoice", () => {
  assert.match(now({ balance: money(1) }).text, /^Your money lasts only about 2 hours\. At \$0/);
  assert.equal(now({ balance: money(1, "POSTPAID") }).level, "ok");
  assert.equal(now({ balance: null }).level, "ok");
});
test("a lazy GPU is a warning after 30 minutes of looking, only when its use is known", () => {
  const look = (util, memory, min) => now({ pods: [pod({ runtime: util === null ? null : use(util) })], memory, now: NOW + min * MIN });
  let s = look(4, null, 0);
  for (let min = 2; min <= 30; min += 2) { assert.equal(s.level, "ok"); s = look(4, s.memory, min); }
  assert.equal(look(4, s.memory, 32).text, "trainer has hardly used its GPU for 32 minutes, at $0.44 an hour.");
  assert.equal(look(5, s.memory, 32).level, "ok");
  assert.equal(look(null, s.memory, 32).level, "ok");
  assert.equal(look(4, s.memory, 60).level, "ok", "nobody looked for half an hour");
});
test("a pod isn't idle because no MnM run uses it, only by its GPU", () => {
  assert.equal(now({ now: NOW + 5 * HOUR }).level, "ok");
  const lazy = { at: NOW, lazy: { p1: NOW - HOUR } }, is = (util, memory, at = NOW + MIN) => isIdle(pod({ runtime: util === null ? null : use(util) }), memory, at);
  assert.deepEqual([is(2, lazy), is(50, lazy), is(null, lazy), is(2, null), is(2, lazy, NOW + 20 * MIN), is(2, { at: NOW, lazy: { p1: NOW - 10 * MIN } })], [true, false, false, false, false, false]);
});
test("an answer it doesn't know is bad, and every text fits", () => {
  assert.equal(now({ pods: [pod({ cost: undefined })] }).level, "bad");
  const many = Array.from({ length: 300 }, (_, i) => pod({ id: `p${i}`, name: "x".repeat(300) })), s = now({ pods: many, balance: money(1) });
  assert.ok(s.text.length <= 200 && JSON.stringify(s.data).length < 50000);
  assert.ok(stopped(many.map(() => ({ name: "x".repeat(30), why: null }))).text.length <= 200);
});

// ---- Colab
const usage = (balance, rate, count) => `Current balance: ${balance} compute units\nUsage rate: ${rate}/hr\nActive assignments: ${count}`;
const line = (name, status = "BUSY") => `[${name}] end-${name} | Hardware: T4 | Shape: Standard | Variant: GPU | Status: ${status}`;
const co = (over) => colab.judge({ sessions: line("s1"), status: line("s1"), usage: usage("100.00", "2.00", 1), ...over });
test("Colab: nothing on, a GPU on, and few units", () => {
  const off = co({ sessions: "[colab] No active sessions found on server.", usage: usage("1,234.56", "0.00", 0) });
  assert.deepEqual([off.level, off.text, off.data.on], ["ok", "No Colab GPU is on. 1,234 units left.", false]);
  const s = co();
  assert.deepEqual([s.level, s.data.gpu, s.data.hoursLeft, s.data.sessions[0].status], ["ok", "T4", 50, "busy"]);
  assert.equal(co({ usage: usage("5.00", "2.00", 1) }).level, "warn");
  assert.equal(co({ usage: "?" }).level, "bad");
});
test("Colab's IDLE only means that no command runs, so it never gives a warning", () => assert.equal(co({ status: line("s1", "IDLE") }).level, "ok"));

// ---- money
test("spending is counted by the hour, also before the first look at a new pod, and the budget warns at 80%", () => {
  const T = new Date(2026, 5, 10, 12).getTime(), p = (cost, hours) => [{ cost, hours }];
  let m = cash.spend(null, { pods: p(1, 5), now: T });
  assert.equal(m.total, 0, "what ran before the lab looked isn't counted");
  m = cash.spend(m, { pods: p(1, 7), now: T + 2 * HOUR });
  m = cash.spend(m, { pods: [...p(1, 8), ...p(2, 0.5)], units: 2, now: T + 3 * HOUR });
  assert.ok(Math.abs(m.total - 4) < 1e-9);
  m = cash.spend(m, { units: 2, now: T + 3.5 * HOUR });
  assert.ok(Math.abs(m.total - 4.1) < 1e-9, "2 units an hour at 10 cents, for half an hour");
  const say = (usd, per = "month") => cash.judge({ memory: m, budget: { usd, per, from: 0 }, now: T + 4 * HOUR, rate: 1 });
  assert.deepEqual([say(10).level, say(5).level, say(4).level], ["ok", "warn", "warn"]);
  assert.match(say(5).text, /\$4\.10 of the \$5\.00 budget for this month/);
  assert.match(say(4, "total").text, /used up.*Nothing is stopped by itself/);
  assert.equal(cash.judge({ memory: m, budget: { usd: 5, per: "month" }, now: new Date(2026, 6, 2).getTime() }).level, "ok", "a new month");
  assert.equal(cash.judge({ memory: m, budget: null, now: T }).budget, null);
});

// ---- the scripts themselves, against a made-up RunPod

const here = path.join(path.dirname(fileURLToPath(import.meta.url)), ".."), tmp = fs.mkdtempSync(path.join(os.tmpdir(), "mod runpod ")); // with spaces on purpose
let pods = [], asked = [], broken = 0;
const server = http.createServer((q, r) => {
  let body = "";
  q.on("data", (b) => { body += b; }).on("end", () => {
    asked.push({ what: `${q.method} ${q.url}`, body });
    const url = new URL(q.url, "http://x"), send = (code, x) => { r.writeHead(code, { "Content-Type": "application/json" }); r.end(JSON.stringify(x)); };
    const no = (status) => send(status, { title: "No", status, detail: `no ${q.headers.authorization}` });
    if (broken) return no(broken);
    if (q.headers.authorization !== `Bearer ${KEY}`) return no(401);
    if (url.pathname === "/v2/billing/balance") return send(200, money(42.18));
    if (url.pathname === "/v2/pods") { // one on each page
      const at = Number(url.searchParams.get("cursor") ?? 0), more = at + 1 < pods.length;
      return send(200, { pods: pods.slice(at, at + 1).map((p) => ({ ...p, runtime: null })), pagination: { nextCursor: more ? String(at + 1) : null, hasNextPage: more } });
    }
    const [, id, action] = /^\/v2\/pods\/(\w+)(\/action)?$/.exec(url.pathname) ?? [], p = pods.find((x) => x.id === id);
    if (!p) return no(404);
    if (!action) return send(200, p);
    if (p.id === "refuses") return no(409);
    if (JSON.parse(body).action === "stop" && p.id !== "hangs") p.status = "EXITED";
    send(200, p);
  });
});
await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
after(() => { server.close(); fs.rmSync(tmp, { recursive: true, force: true }); });

/** Runs a script as MnM does. Its key may never show in anything it prints or keeps. */
async function run(script, env = {}, dir = here) {
  const [file, ...args] = script.split(" ");
  asked = [];
  if (file === "watch.mjs") { const c = path.join(tmp, "cloud.json"), was = fs.existsSync(c) && JSON.parse(fs.readFileSync(c, "utf8")); if (was?.runpod) { was.runpod.asked = 0; fs.writeFileSync(c, JSON.stringify(was)); } } // else it waits 2 minutes before it asks again
  const { RUNPOD_API_KEY, ...clean } = process.env;
  const p = spawn(process.execPath, [file, ...args], { cwd: dir, env: { ...clean, MNM_MOD_DATA: tmp, MNM_LAB_SMI: "none", MNM_LAB_COLAB: "off", MNM_HOME: tmp, MNM_RUNPOD_API: `http://127.0.0.1:${server.address().port}/v2`, MNM_RUNPOD_PAUSE: "10", RUNPOD_API_KEY: KEY, ...env } });
  let all = "", out = "";
  p.stdout.on("data", (b) => { out += b; all += b; }); p.stderr.on("data", (b) => { all += b; });
  const code = await new Promise((ok) => p.on("close", ok));
  for (const f of fs.readdirSync(tmp).filter((f) => f.endsWith(".json"))) all += fs.readFileSync(path.join(tmp, f), "utf8");
  for (const x of asked) all += x.what + x.body;
  for (const secret of [KEY, encodeURIComponent(KEY), "SECRET", "env-secret"]) assert.ok(!all.includes(secret), "the key or a secret got out");
  assert.equal(code, 0);
  return JSON.parse(out.trim().split("\n").at(-1));
}

test("the watch reads every page, and each pod's GPU use", async () => {
  pods = [pod({ id: "a", runtime: use(3) }), pod({ id: "b", name: "old", status: "EXITED" }), pod({ id: "c", name: "cpu", gpu: undefined, startedAt: new Date().toISOString() })];
  const s = await run("watch.mjs"), r = s.data.runpod;
  assert.deepEqual([r.data.count, r.data.pods.map((p) => p.use), r.data.balance], [2, [3, null], 42.18]);
  assert.ok(asked.length && asked.every((x) => x.what.startsWith("GET ")));
  assert.ok(JSON.parse(fs.readFileSync(path.join(tmp, "cloud.json"), "utf8")).runpod.memory.lazy.a);
  asked = [];
  const again = spawnSync(process.execPath, ["watch.mjs"], { cwd: here, env: { ...process.env, MNM_MOD_DATA: tmp, MNM_LAB_SMI: "none", MNM_LAB_COLAB: "off", RUNPOD_API_KEY: KEY, MNM_RUNPOD_API: "http://127.0.0.1:1" }, encoding: "utf8" });
  assert.equal(JSON.parse(again.stdout).data.runpod.data.count, 2, "the last answer is kept for 2 minutes");
});
test("trouble is told in plain words", async () => {
  const says = async (env) => { const s = await run("watch.mjs", env); assert.equal(s.level, "bad"); return s.text; };
  assert.match(await says({ RUNPOD_API_KEY: "SECRET-wrong" }), /doesn't accept your key/);
  assert.match(await says({ RUNPOD_API_KEY: "SECRET\nbroken" }), /Can't reach|doesn't accept/);
  assert.match(await says({ MNM_RUNPOD_API: "http://127.0.0.1:1" }), /Can't reach RunPod/);
  assert.match(await says({ MNM_RUNPOD_API: "http://127.0.0.1.example.com/v2" }), /must begin with/);
  broken = 500;
  assert.match(await says(), /error 500/);
  broken = 0;
});
test("the button stops what is on, never deletes, and says what it couldn't stop", async () => {
  pods = [pod({ id: "a" }), pod({ id: "b", name: "new", status: "STARTING" }), pod({ id: "c", status: "EXITED" })];
  assert.deepEqual(await run("act.mjs stop-all"), { level: "ok", text: "Stopped: trainer, new." });
  assert.deepEqual(asked.filter((x) => !x.what.startsWith("GET ")), ["a", "b"].map((id) => ({ what: `POST /v2/pods/${id}/action`, body: '{"action":"stop"}' })));
  assert.match((await run("act.mjs stop-all")).text, /nothing to stop/);
  pods = [pod({ id: "a" }), pod({ id: "l", name: "kept", locked: true }), pod({ id: "k", name: "node", cluster: { id: "x", rank: 0 } }), pod({ id: "refuses", name: "stubborn" })];
  const s = await run("act.mjs stop-all");
  assert.deepEqual([s.level, s.text], ["bad", "Not stopped: kept (locked on RunPod), node (part of a cluster), stubborn (RunPod says it can't be stopped now). Stopped: trainer."]);
  pods = [pod({ id: "hangs" })];
  assert.match((await run("act.mjs stop-all")).text, /still on/);
});
test("stop idle takes only the pod whose GPU did nothing for long, and is idle at this moment", async () => {
  pods = [pod({ id: "lazy", name: "lazy", runtime: use(1) }), pod({ id: "busy", name: "busy", runtime: use(95) }), pod({ id: "woke", name: "woke", runtime: use(60) }), pod({ id: "new", name: "new", runtime: use(0) })];
  fs.writeFileSync(path.join(tmp, "cloud.json"), JSON.stringify({ runpod: { memory: { at: Date.now() - MIN, lazy: { lazy: Date.now() - HOUR, woke: Date.now() - HOUR, new: Date.now() - 5 * MIN } }, asked: 0 } }));
  assert.equal((await run("act.mjs stop-idle")).text, "Stopped: lazy.");
  assert.match((await run("act.mjs stop-idle")).text, /nothing was stopped/);
});
test("Colab: the watch shows it, stop all ends its sessions, stop idle leaves them alone", async () => {
  const fake = path.join(tmp, "colab.mjs"), log = path.join(tmp, "asked.txt");
  fs.writeFileSync(fake, `import fs from "node:fs"; const [what, ...rest] = process.argv.slice(2); fs.appendFileSync(${JSON.stringify(log)}, [what, ...rest].join(" ") + "\\n");
    console.log(what === "usage" ? ${JSON.stringify(usage("50.00", "2.00", 2))} : what === "stop" ? "ok" : ${JSON.stringify(`${line("mine", "IDLE")}\n${line("?", "IDLE")}`)});`);
  const env = { MNM_LAB_COLAB: fake, RUNPOD_API_KEY: "" }, s = await run("watch.mjs", env);
  assert.deepEqual([s.level, s.data.colab.data.count, s.data.runpod], ["ok", 2, null]);
  assert.match((await run("act.mjs stop-idle", env)).text, /Nothing was stopped/);
  assert.ok(!fs.readFileSync(log, "utf8").includes("stop"));
  assert.deepEqual(await run("act.mjs stop-all", env), { level: "ok", text: "Stopped: T4 on Colab, T4 on Colab." });
  assert.deepEqual(fs.readFileSync(log, "utf8").split("\n").filter((l) => l.startsWith("stop")).sort(), ["stop -s end-?", "stop -s mine"]);
});
test("without a key and without Colab nothing is shown, and nobody is asked", async () => {
  const s = await run("watch.mjs", { RUNPOD_API_KEY: "" });
  assert.deepEqual([s.level, s.data.runpod, s.data.colab], ["ok", null, null]);
  assert.match((await run("act.mjs stop-all", { RUNPOD_API_KEY: "" })).text, /Neither RunPod nor Colab/);
  assert.deepEqual(asked, []);
});
