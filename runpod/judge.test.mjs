// node --test runpod/judge.test.mjs. Talks only to a made-up RunPod on this computer. The mod itself never runs this file.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import { judge, stopped } from "./judge.mjs";

const MIN = 60000, HOUR = 60 * MIN, NOW = Date.parse("2026-12-01T12:00:00Z"), KEY = "rpa_SECRET+/made=up";
/** As in the examples of https://api.runpod.io/v2/openapi.json */
const pod = (over) => ({ id: "p1", name: "trainer", image: "x", disk: 50, env: { HF: "env-secret" }, status: "RUNNING", mounts: { persistent: { size: 20, path: "/workspace" } },
  gpu: { id: "NVIDIA GeForce RTX 4090", count: 1, vcpuCount: 16, memory: 64 }, cost: 0.44, locked: false, runtime: null, startedAt: new Date(NOW - 5 * HOUR).toISOString(), ...over });
const use = (util) => ({ uptime: 3600, gpus: [{ util, memoryUtil: 1 }] });
const money = (balanceAmount, billingMode = "PREPAID") => ({ balanceAmount, billingMode });
const now = (over) => judge({ pods: [pod({ runtime: use(90) })], balance: money(42.18), runs: 1, memory: null, now: NOW, ...over });

test("a pod at work is fine, and its secrets stay out", () => {
  const s = now();
  assert.deepEqual([s.level, s.text], ["ok", "1 pod on, $0.44 an hour. $42.18 left, enough for about 4 days."]);
  assert.deepEqual(s.data.pods, [{ name: "trainer", gpu: "RTX 4090", starting: false, cost: 0.44, hours: 5, use: 90 }]);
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
test("on for over an hour without an MnM run is a warning, but not right after a run", () => {
  assert.equal(now({ runs: 0 }).level, "warn");
  assert.equal(now({ runs: 0, pods: [pod({ startedAt: new Date(NOW - HOUR / 2).toISOString() })] }).level, "ok");
  assert.equal(now({ runs: 0, memory: now().memory, now: NOW + HOUR / 2 }).level, "ok");
  assert.equal(now({ runs: 0, memory: now().memory, now: NOW + 2 * HOUR }).level, "warn");
});
test("an answer it doesn't know is bad, and every text fits", () => {
  assert.equal(now({ pods: [pod({ cost: undefined })] }).level, "bad");
  const many = Array.from({ length: 300 }, (_, i) => pod({ id: `p${i}`, name: "x".repeat(300) })), s = now({ pods: many, runs: 0, balance: money(1) });
  assert.ok(s.text.length <= 200 && JSON.stringify(s.data).length < 50000);
  assert.ok(stopped(many.map(() => ({ name: "x".repeat(30), why: null }))).text.length <= 200);
});

// ---- the scripts themselves, against a made-up RunPod

const here = path.dirname(fileURLToPath(import.meta.url)), tmp = fs.mkdtempSync(path.join(os.tmpdir(), "mod runpod ")); // with spaces on purpose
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
  asked = [];
  const { RUNPOD_API_KEY, MNM_RUNPOD_AGAIN, ...clean } = process.env;
  const p = spawn(process.execPath, [script], { cwd: dir, env: { ...clean, MNM_MOD_DATA: tmp, MNM_RUNS: "[]", MNM_HOME: tmp, MNM_RUNPOD_API: `http://127.0.0.1:${server.address().port}/v2`, MNM_RUNPOD_PAUSE: "10", RUNPOD_API_KEY: KEY, ...env } });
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
  const s = await run("watch.mjs");
  assert.deepEqual([s.level, s.data.count, s.data.pods.map((p) => p.use), s.data.balance], ["warn", 2, [3, null], 42.18]);
  assert.ok(asked.every((x) => x.what.startsWith("GET ")));
  assert.ok(JSON.parse(fs.readFileSync(path.join(tmp, "runpod-memory.json"), "utf8")).lazy.a);
});
test("trouble is told in plain words", async () => {
  assert.match((await run("watch.mjs", { RUNPOD_API_KEY: "SECRET-wrong" })).text, /doesn't accept your key/);
  assert.match((await run("watch.mjs", { RUNPOD_API_KEY: "SECRET\nbroken" })).text, /Can't reach|doesn't accept/);
  assert.deepEqual(await run("watch.mjs", { MNM_RUNPOD_API: "http://127.0.0.1:1" }), { level: "bad", text: "Can't reach RunPod. Check your internet connection" });
  assert.match((await run("watch.mjs", { MNM_RUNPOD_API: "http://127.0.0.1.example.com/v2" })).text, /must begin with/);
  broken = 500;
  assert.match((await run("watch.mjs")).text, /error 500/);
  broken = 0;
});
test("the button stops what is on, never deletes, and says what it couldn't stop", async () => {
  pods = [pod({ id: "a" }), pod({ id: "b", name: "new", status: "STARTING" }), pod({ id: "c", status: "EXITED" })];
  assert.deepEqual(await run("stop.mjs"), { level: "ok", text: "Stopped: trainer, new." });
  assert.deepEqual(asked.filter((x) => !x.what.startsWith("GET ")), ["a", "b"].map((id) => ({ what: `POST /v2/pods/${id}/action`, body: '{"action":"stop"}' })));
  assert.match((await run("stop.mjs")).text, /nothing to stop/);
  pods = [pod({ id: "a" }), pod({ id: "l", name: "kept", locked: true }), pod({ id: "k", name: "node", cluster: { id: "x", rank: 0 } }), pod({ id: "refuses", name: "stubborn" })];
  const s = await run("stop.mjs");
  assert.deepEqual([s.level, s.text], ["bad", "Not stopped: kept (locked on RunPod), node (part of a cluster), stubborn (RunPod says it can't be stopped now). Stopped: trainer."]);
  pods = [pod({ id: "hangs" })];
  assert.match((await run("stop.mjs")).text, /still on/);
});
test("without a key in the environment it asks MnM once, and never loops", async () => {
  const none = { level: "warn", text: "Add your RunPod key: ⋯ > Keys, name it RUNPOD_API_KEY" }, mine = path.join(tmp, "app", "swarm"), cli = path.join(mine, "cli.mjs"), copy = path.join(tmp, "the mod");
  assert.deepEqual(await run("watch.mjs", { RUNPOD_API_KEY: "" }), none, "no MnM");
  fs.mkdirSync(mine, { recursive: true });
  // Stands in for `keys run`: runs the command through a shell, with or without the key.
  const fake = (key) => fs.writeFileSync(cli, `import fs from "node:fs"; import { spawnSync } from "node:child_process";
fs.appendFileSync(${JSON.stringify(path.join(tmp, "calls"))}, process.argv.slice(2).join(" ") + "\\n");
process.exitCode = spawnSync(process.argv.slice(6).join(" "), { shell: true, stdio: "inherit", env: { ...process.env, ...${JSON.stringify(key)} } }).status;`);
  fs.cpSync(here, copy, { recursive: true });
  pods = [];
  fake({ RUNPOD_API_KEY: KEY });
  assert.equal((await run("watch.mjs", { RUNPOD_API_KEY: "" }, copy)).text, "No pod is on. $42.18 left.");
  fake({});
  assert.deepEqual(await run("watch.mjs", { RUNPOD_API_KEY: "" }, copy), none);
  assert.deepEqual(fs.readFileSync(path.join(tmp, "calls"), "utf8").trim().split("\n"), Array(2).fill("keys run RUNPOD_API_KEY -- node watch.mjs"));
  fs.writeFileSync(cli, 'console.error("There is no key called RUNPOD_API_KEY."); process.exitCode = 1;');
  assert.deepEqual(await run("stop.mjs", { RUNPOD_API_KEY: "" }), none);
});
