// Real containers, broken on purpose, and healthy ones that must not be flagged. Run by hand: node tests/real.mjs [why|lab|service|slim] ...
// Everything it makes carries the label mnm.test=1 and a name that starts with mnm-test-, and only that is removed.
import assert from "node:assert/strict";
import { execFileSync, spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "deck-real-")), deck = fileURLToPath(new URL("../skill/deck.mjs", import.meta.url));
Object.assign(process.env, { MNM_MOD_DATA: path.join(tmp, "data"), MNM_DECK_PREFIX: "mnm-test-", MNM_DECK_LABELS: "mnm.test=1" });
const L = ["--label", "mnm.test=1"], sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const d = (...a) => { const r = spawnSync("docker", a, { encoding: "utf8", windowsHide: true }); return { ok: r.status === 0, out: `${r.stdout}`.trim(), err: r.stderr }; };
const run = (...a) => { const r = spawnSync(process.execPath, [deck, "--json", ...a], { encoding: "utf8", windowsHide: true, maxBuffer: 1e8 }); try { return { ...JSON.parse(r.stdout), status: r.status }; } catch { throw new Error(`${a.join(" ")}\n${r.stdout}\n${r.stderr}`); } };
const wipe = () => { const ids = d("ps", "-aq", "--filter", "label=mnm.test=1").out.split(/\s+/).filter(Boolean); if (ids.length) d("rm", "-f", "-v", ...ids); };
const A = "alpine:latest", listen = (ip, port) => `while true; do echo hi | nc -l -s ${ip} -p ${port}; done`;

/** [name, wanted id or "ok", how long to wait, docker arguments after the name, a step between create and start] */
const CASES = [
  ["oom", "oom", 1, ["-m", "32m", "--memory-swap", "32m", A, "sh", "-c", "x=$(head -c 200m /dev/zero | tr '\\0' a)"]],
  ["nocommand", "nocommand", 0, [A, "/start.sh"]],
  ["typo", "nocommand", 0, [A, "nodee", "server.js"]],
  ["missingfile", "module", 2, ["node:22-slim", "node", "/app/server.js"]],
  ["crlf", "crlf", 1, [A, "/e.sh"], ["e.sh", "#!/bin/sh\r\necho hi\r\nexec sleep 100\r\n"]],
  ["nobash", "interpreter", 1, [A, "/e.sh"], ["e.sh", "#!/bin/bash\necho hi\n"]],
  ["notexec", "notexec", 0, [A, "/etc/hostname"]],
  ["portcontainer", "port", 0, ["-p", "127.0.0.1:48080:80", A, "sleep", "300"]],
  ["portprogram", "port", 0, ["-p", "127.0.0.1:48081:80", A, "sleep", "300"]],
  ["health", "health", 5, ["--health-cmd", "nc -z 127.0.0.1 9999", "--health-interval", "1s", "--health-retries", "2", A, "sleep", "300"]],
  ["healthtool", "healthtool", 5, ["--health-cmd", "curl -f http://localhost/", "--health-interval", "1s", "--health-retries", "2", A, "sleep", "300"]],
  ["localhost", "localhost", 2, ["-p", "127.0.0.1:48083:80", A, "sh", "-c", listen("127.0.0.1", 80)]],
  ["wrongport", "wrongport", 22, ["-p", "127.0.0.1:48084:80", A, "sh", "-c", listen("0.0.0.0", 3000)]],
  ["dependency", "dependency:localhost", 2, ["node:22-slim", "node", "-e", "require('net').connect(5432,'127.0.0.1')"]],
  ["loop", "module", 5, ["--restart", "always", "node:22-slim", "node", "-e", "require('express')"]],
  ["endsatonce", "ends", 5, ["--restart", "always", A, "true"]],
  ["badmount", "mountempty", 1, ["-v", `${path.join(tmp, "nothere")}:/conf`, A, "sh", "-c", "cat /conf/app.conf"]],
  ["badflag", "config", 1, ["node:22-slim", "node", "-e", "console.error('Error: unknown option --prot');process.exit(9)"]],
  ["segv", "own", 1, ["--init", A, "sh", "-c", "kill -SEGV $$"]],
  // Must not be flagged
  ["fine", "ok", 3, ["-p", "127.0.0.1:48085:80", "--health-cmd", "true", "--health-interval", "1s", A, "sh", "-c", listen("0.0.0.0", 80)]],
  ["finenoport", "ok", 1, [A, "sleep", "300"]],
  ["oldnoise", "ok", 1, [A, "sh", "-c", "echo 'Error: connection refused, trying again'; echo 'permission denied'; echo ready; sleep 300"]],
  ["done", "ok", 1, [A, "echo", "all good"]],
  ["stopped", "ok", -1, ["--init", A, "sleep", "300"]],
  ["ipv6", "ok", 2, ["-p", "127.0.0.1:48086:3000", "node:22-slim", "node", "-e", "require('http').createServer((q,s)=>s.end('x')).listen(3000)"]],
  ["starting", "ok", 1, ["--health-cmd", "false", "--health-interval", "60s", A, "sleep", "300"]],
];
const PARTS = {
  async why() {
    const taken = net.createServer().listen(48081, "127.0.0.1");
    d("run", "-d", ...L, "--name", "mnm-test-holder", "-p", "127.0.0.1:48080:80", A, "sleep", "300");
    let caught = 0, wrong = 0; const bad = CASES.filter((c) => c[1] !== "ok").length, t0 = Date.now();
    for (const [name, want, wait, args, file] of CASES) {
      const n = `mnm-test-${name}`;
      d("create", ...L, "--name", n, ...args);
      if (file) { fs.writeFileSync(path.join(tmp, file[0]), file[1], { mode: 0o755 }); d("cp", path.join(tmp, file[0]), `${n}:/${file[0]}`); if (process.platform !== "win32") fs.rmSync(path.join(tmp, file[0])); }
      d("start", n);
      if (wait < 0) d("stop", n); else await sleep(wait * 1000 + 300);
      // Not through spawnSync here: the port in this very process must stay open and named.
      const r = run("why", n), [id, word = ""] = want.split(":"), got = r.ok ? "ok" : r.data.findings[0].id, right = got === id && r.verdict.includes(word);
      if (want === "ok") wrong += !right; else caught += right;
      console.log(`${right ? "right" : "WRONG"}  ${name.padEnd(14)} wanted ${want.padEnd(12)} got ${got.padEnd(12)} ${r.verdict}`);
      if (!name.startsWith("port")) d("rm", "-f", n);
    }
    console.log(`Cause named: ${caught} of ${bad}. False alarms: ${wrong} of ${CASES.length - bad}. ${Math.round((Date.now() - t0) / 1000)} s`);
    taken.close();
    assert.equal(caught, bad); assert.equal(wrong, 0);
  },
  async lab() {
    const project = path.join(tmp, "a, project"); fs.mkdirSync(project); fs.writeFileSync(path.join(project, "code.txt"), "original"); fs.writeFileSync(path.join(project, ".env"), "KEY=verysecret"); fs.mkdirSync(path.join(project, "node_modules")); fs.writeFileSync(path.join(project, "node_modules", "x"), "x");
    const sh = (script, ...more) => run("lab", "--image", A, "--project", project, "--time", "60s", ...more, "--", "sh", "-c", script);
    let r = sh("cat code.txt; ping -c1 -W2 1.1.1.1; wget -T3 -qO- http://example.com; wget -T3 -qO- http://host.docker.internal; ip addr | grep -c inet; true");
    assert.match(r.data.stdout, /original/); assert.match(r.data.stderr, /unreachable|bad address/); console.log("no network: ", r.data.stderr.trim().replaceAll("\n", " | "));
    r = sh("echo hacked > /project/code.txt; echo x > /project/new; rm -rf /project/node_modules; touch /project/.env"); assert.notEqual(r.status, 0); assert.equal(fs.readFileSync(path.join(project, "code.txt"), "utf8"), "original"); assert.ok(!fs.existsSync(path.join(project, "new")) && fs.existsSync(path.join(project, "node_modules", "x"))); console.log("read only:  ", r.data.stderr.trim().split("\n")[0]);
    r = sh("ls /var/run/docker.sock /run/docker.sock /run/desktop /run/host-services 2>&1; find / -name '*docker*.sock' 2>/dev/null; grep Cap /proc/self/status; grep NoNewPrivs /proc/self/status; mount -t tmpfs x /mnt 2>&1; ls /dev | tr '\\n' ' '; dmesg 2>&1 | head -1; true");
    assert.doesNotMatch(r.data.stdout, /^\/.*\.sock$/m); assert.match(r.data.stdout, /CapEff:\s+0{16}/); assert.match(r.data.stdout, /CapBnd:\s+0{16}/); assert.match(r.data.stdout, /NoNewPrivs:\s+1/); assert.match(r.data.stdout, /permission denied|not permitted/i); console.log("no socket, no rights, no mounts");
    r = sh("wc -c < .env; cat .env"); assert.equal(r.data.stdout.trim(), "0"); console.log("secrets of the project look empty");
    r = sh("cat code.txt; echo changed > code.txt; ls; cp code.txt /out/result.txt; ln -s /etc/passwd /out/link", "--copy", "--out", path.join(tmp, "got")); assert.equal(r.status, 0); assert.doesNotMatch(r.data.stdout, /node_modules/); assert.equal(fs.readFileSync(path.join(tmp, "got", "result.txt"), "utf8").trim(), "changed"); assert.ok(!fs.existsSync(path.join(tmp, "got", "link"))); assert.equal(fs.readFileSync(path.join(project, "code.txt"), "utf8"), "original"); console.log("copy and results out, links left behind");
    r = sh("sleep 100", "--time", "2s"); assert.equal(r.status, 124); console.log("time limit: ", r.verdict, r.data.seconds);
    r = sh("x=$(head -c 200m /dev/zero | tr '\\0' a)", "--memory", "32m"); assert.equal(r.status, 137); assert.ok(r.data.oom); console.log("memory:     ", r.verdict);
    r = sh("i=0; while [ $i -lt 60 ]; do sleep 5 & i=$((i+1)); done; echo made $i", "--pids", "30"); assert.match(r.data.stderr, /fork/i); console.log("processes:  ", r.data.stderr.trim().split("\n")[0]);
    r = sh("exit 3"); assert.equal(r.status, 3);
    r = run("lab", "--image", A, "--setup", "apk add --no-cache jq", "--", "sh", "-c", "jq --version; wget -T2 -qO- http://example.com || echo closed"); assert.match(r.data.stdout, /jq-[\d.]+[\s\S]*closed/); console.log("set-up with network, run without:", r.data.stdout.trim().replaceAll("\n", " "));
    r = run("repro", "--images", "python:3.12-slim,node:22-slim,alpine:latest", "--", "python3", "-c", "import sys; print(sys.version_info[:2])"); assert.deepEqual(r.data.table.map((t) => t.result), ["passed", "failed", "failed"]); console.log("repro:", r.verdict);
    // The agent dies: this tool and all it started are killed at once.
    for (const tree of [true, false]) {
      const child = spawn(process.execPath, [deck, "lab", "--image", A, "--time", "8s", "--", "sleep", "500"], { stdio: "ignore", windowsHide: true }); let on = "";
      for (let i = 0; i < 40 && !on; i++) { await sleep(200); on = d("ps", "-q", "--filter", "label=mnm.test=1").out; }
      assert.ok(on);
      if (tree && process.platform === "win32") { execFileSync("taskkill", ["/F", "/T", "/PID", String(child.pid)], { stdio: "ignore" }); const still = spawnSync("powershell", ["-NoProfile", "-Command", "(Get-CimInstance Win32_Process -Filter \"Name='node.exe'\" | Where-Object CommandLine -like '*lab.mjs guard mnm-test-*' | Measure-Object).Count"], { encoding: "utf8" }).stdout.trim(); assert.equal(still, "0", "the guard is gone too"); } else child.kill("SIGKILL");
      await sleep(1000); assert.equal(d("ps", "-q", "--filter", "label=mnm.test=1").out, on, "it lives on after the kill");
      await sleep(12000); assert.equal(d("ps", "-aq", "--filter", "label=mnm.test=1").out, ""); console.log(`killed ${tree ? "with its guard" : "alone"}: the container was gone by itself`);
    }
    const p = run("lab", "open", "--image", A, "--time", "60s").data.name; r = run("lab", "exec", p, "--", "sh", "-c", "echo $((6*7)) | tee /out/n"); assert.equal(r.data.stdout.trim(), "42"); r = run("lab", "close", p, "--out", path.join(tmp, "n")); assert.equal(fs.readFileSync(path.join(tmp, "n", "n"), "utf8").trim(), "42"); assert.equal(d("ps", "-aq", "--filter", "label=mnm.test=1").out, ""); console.log("open, exec, close");
  },
  async compose() {
    const dir = path.join(tmp, "stack"), file = path.join(dir, "compose.yaml"), text = (port) => `name: mnm-test-stack
networks: {default: {labels: {mnm.test: "1"}}}
services:
  api:
    image: alpine:latest
    container_name: mnm-test-api
    labels: {mnm.test: "1"}
    command: sleep 300
    init: true
    depends_on: {db: {condition: service_healthy}}
    ports: ["127.0.0.1:${port}:80"]
  db:
    image: alpine:latest
    container_name: mnm-test-db
    labels: {mnm.test: "1"}
    command: sleep 300
    init: true
    healthcheck: {test: "true", interval: 1s}
`; fs.mkdirSync(dir);
    fs.writeFileSync(file, text(48090)); let r = run("compose", dir); assert.deepEqual(r.data.waves, [["db"], ["api"]]); assert.deepEqual(r.data.changed, []);
    assert.ok(d("compose", "-f", file, "up", "-d").ok); r = run("compose", dir); assert.deepEqual(r.data.changed, []); assert.equal(r.data.running, 2); assert.ok(!r.data.findings.some((f) => f.id === "portbusy"));
    fs.writeFileSync(file, text(48091)); r = run("compose", dir); assert.deepEqual(r.data.changed, ["api runs with other settings than the file has now"]); console.log("changed since it was started:", r.data.changed[0]);
    d("compose", "-f", file, "down"); assert.equal(d("ps", "-aq", "--filter", "label=mnm.test=1").out, ""); assert.equal(d("network", "ls", "-q", "--filter", "label=mnm.test=1").out, "");
  },
  async watch() {
    const look = () => JSON.parse(execFileSync(process.execPath, [fileURLToPath(new URL("../watch.mjs", import.meta.url))], { encoding: "utf8" }).trim().split("\n").at(-1)), mine = (s) => Object.fromEntries(s.data.projects.flatMap((p) => p.items).filter((c) => c.name.startsWith("mnm-test-")).map((c) => [c.name.slice(9), c.level]));
    const go = (n, ...a) => d("run", "-d", ...L, "--name", `mnm-test-${n}`, ...a);
    go("loops", "--restart", "always", A, "false"); go("sick", "--health-cmd", "false", "--health-interval", "1s", "--health-retries", "1", A, "sleep", "300"); go("full", "-m", "64m", "--memory-swap", "64m", "--tmpfs", "/x", A, "sh", "-c", "head -c 60m /dev/zero > /x/a; sleep 300"); go("oomed", "-m", "32m", "--memory-swap", "32m", A, "sh", "-c", "x=$(head -c 200m /dev/zero | tr '\\0' a)"); go("well", A, "sleep", "300"); go("ended", A, "true"); go("failed", A, "false");
    await sleep(6000); const first = Date.now(); look(); const took = Date.now() - first; await sleep(1000); const m = mine(look()); console.log(JSON.stringify(m), `one look: ${took} ms`);
    assert.deepEqual(m, { loops: "bad", sick: "warn", full: "warn", oomed: "bad", well: "ok", ended: "ok", failed: "ok" });
  },
  async service() {
    const kinds = process.argv.slice(3).length ? process.argv.slice(3) : ["postgres", "redis"];
    const T = { postgres: ["create table t(a int); insert into t values (41);", ["psql", "-U", "app", "-tAc", "select sum(a) from t"], ["psql", "-U", "app", "-c", "insert into t values (1000)"], "41"], redis: ["set a 41\nset b 'x y'\n", ["sh", "-c", "REDISCLI_AUTH=$DECK_PASSWORD redis-cli get a"], ["sh", "-c", "REDISCLI_AUTH=$DECK_PASSWORD redis-cli set a 99"], "41"], mysql: ["create table t(a int); insert into t values (41);", ["sh", "-c", "MYSQL_PWD=$MYSQL_PASSWORD mysql -uapp app -Ne 'select sum(a) from t'"], ["sh", "-c", "MYSQL_PWD=$MYSQL_PASSWORD mysql -uapp app -e 'insert into t values (1000)'"], "41"],
      mongo: ["db.t.insertOne({a:41})", ["sh", "-c", 'mongosh --quiet "mongodb://app:$MONGO_INITDB_ROOT_PASSWORD@127.0.0.1/app?authSource=admin" --eval "print(db.t.find().toArray().map(x=>x.a).join())"'], ["sh", "-c", 'mongosh --quiet "mongodb://app:$MONGO_INITDB_ROOT_PASSWORD@127.0.0.1/app?authSource=admin" --eval "db.t.insertOne({a:5})"'], "41"] };
    T.mariadb = [T.mysql[0], ...T.mysql.slice(1, 3).map((c) => [c[0], c[1], c[2].replace("MYSQL_PASSWORD", "MARIADB_PASSWORD").replace("mysql -u", "mariadb -u")]), "41"];
    for (const k of kinds) {
      const t = T[k], seed = path.join(tmp, "seed"); if (t) fs.writeFileSync(seed, t[0]);
      const s = run("service", "start", k, "--time", "10m", ...(t ? ["--seed", seed] : [])); assert.ok(s.ok, JSON.stringify(s)); const n = s.data.name;
      assert.match(d("port", n).out, /-> 127\.0\.0\.1:/); assert.ok(!d("inspect", n, "--format", "{{json .Config.Labels}} {{json .Args}}").out.includes(s.data.password), "no password in labels or arguments");
      assert.equal(run("service", "url", n).data.url, s.data.url);
      if (t) {
        assert.equal(d("exec", n, ...t[1]).out, t[3]); run("service", "snapshot", n, "one"); assert.ok(d("exec", n, ...t[2]).ok); assert.notEqual(d("exec", n, ...t[1]).out, t[3]);
        const r = run("service", "restore", n, "one"); assert.ok(r.ok, JSON.stringify(r)); assert.equal(d("exec", n, ...t[1]).out, t[3], "restored");
        const two = run("service", "start", k, "--from", "one", "--time", "5m"); assert.ok(two.ok, JSON.stringify(two)); assert.equal(d("exec", two.data.name, ...t[1]).out, t[3], "a second one from the snapshot"); run("service", "stop", two.data.name);
      }
      if (k === "postgres") { const r = run("lab", "--image", s.data.kind && d("inspect", n, "--format", "{{.Config.Image}}").out, "--use", n, "--env", `URL=${s.data.inside}`, "--", "sh", "-c", 'psql "$URL" -tAc "select 7*6"; wget -T3 -qO- http://1.1.1.1 || echo closed'); assert.match(r.data.stdout, /42[\s\S]*closed/, JSON.stringify(r)); console.log("  sandbox reaches only the service"); }
      const w = run("why", n); assert.ok(w.ok, w.verdict);
      run("service", "stop", n); assert.equal(d("ps", "-aq", "--filter", "label=mnm.test=1").out, ""); assert.equal(d("network", "ls", "-q", "--filter", "label=mnm.test=1").out, ""); console.log(`${k}: ready in ${(s.data.ms / 1000).toFixed(1)} s${t ? ", seed, snapshot, restore" : ""}, gone`);
    }
    const s = run("service", "start", "redis", "--time", "5s"); assert.ok(s.ok); await sleep(8000); assert.equal(d("ps", "-aq", "--filter", "label=mnm.test=1").out, ""); console.log("a service ends by itself when its time is up");
  },
  async slim() {
    const dir = path.join(tmp, "img"), secret = `ghp_${"a1B2".repeat(9)}`; fs.mkdirSync(dir); fs.writeFileSync(path.join(dir, ".env"), `TOKEN=${secret}`); fs.writeFileSync(path.join(dir, "app.sh"), "echo hi");
    fs.writeFileSync(path.join(dir, "Dockerfile"), `FROM alpine\nARG API_TOKEN=${secret}\nCOPY . .\nRUN head -c 20m /dev/urandom > /big\nRUN rm -rf /big .env\nCMD sh app.sh\n`);
    let r = run("slim", dir); console.log(r.verdict, "|", r.data.findings.map((f) => f.id).join(" ")); assert.ok(r.data.findings.some((f) => f.id === "secret") && !JSON.stringify(r).includes(secret));
    r = run("slim", "build", dir, "--tag", "mnm-test-before", "--evidence", dir); assert.ok(r.data.bytes > 20e6, JSON.stringify(r)); assert.ok(!JSON.stringify(r).includes(secret)); console.log("before:", r.verdict);
    r = run("slim", "image", "mnm-test-before", "--layers"); const f = r.data.findings.map((x) => x.what).join(" | "); assert.match(f, /API_TOKEN/); assert.match(f, /\/\.env is in layer .* later layer deletes it.*GitHub token/); assert.ok(!JSON.stringify(r).includes(secret)); console.log("found:", f);
    fs.writeFileSync(path.join(dir, "Dockerfile"), "FROM alpine:3.23\nCOPY app.sh /\nUSER 1000\nCMD [\"sh\", \"/app.sh\"]\n"); fs.writeFileSync(path.join(dir, ".dockerignore"), ".git\n.env*\n");
    r = run("slim", dir); assert.ok(r.ok, JSON.stringify(r.evidence));
    r = run("slim", "build", dir, "--tag", "mnm-test-after"); assert.ok(r.ok, JSON.stringify(r)); console.log("after:", r.verdict);
    r = run("slim", "image", "mnm-test-after", "--layers"); assert.ok(r.ok, JSON.stringify(r.evidence)); console.log("clean image:", r.verdict, r.data.scan.files, "files"); r = run("slim", "compare", "mnm-test-before", "mnm-test-after"); console.log(r.verdict);
    r = run("slim", "build", dir); assert.equal(r.data.name, null);
    d("rmi", "mnm-test-before", "mnm-test-after");
  },
};
const wanted = Object.keys(PARTS).filter((p) => !process.argv[2] || process.argv[2] === p);
try { wipe(); for (const p of wanted) { console.log(`== ${p}`); await PARTS[p](); } } finally { wipe(); d("network", "prune", "-f", "--filter", "label=mnm.test=1"); for (let i = 0; i < 5; i++) try { fs.rmSync(tmp, { recursive: true, force: true }); break; } catch { await sleep(500); } }
