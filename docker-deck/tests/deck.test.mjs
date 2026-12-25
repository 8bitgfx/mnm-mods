// node --test tests/deck.test.mjs. No Docker needed: a stand-in answers. The mod itself never runs this file. For real containers: tests/real.mjs.
import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import { asleep, fit, judge } from "../judge.mjs";
import { check, order } from "../skill/lib/compose.mjs";
import { isCompose, isDockerfile, readCompose } from "../skill/lib/composetext.mjs";
import { diagnose } from "../skill/lib/diagnose.mjs";
import { bytes, pull, size } from "../skill/lib/docker.mjs";
import { lint, parse, secretsIn } from "../skill/lib/dockerfile.mjs";
import { readEvidence, writeEvidence } from "../skill/lib/evidence.mjs";
import { clock, LOCKED, plan, projectFolder, secretFiles, takeOut } from "../skill/lib/lab.mjs";
import { line, mask, secretName } from "../skill/lib/mask.mjs";
import { isOwn } from "../skill/lib/own.mjs";
import { listeners, published } from "../skill/lib/ports.mjs";
import { versions } from "../skill/lib/repro.mjs";
import { judgeRoom, TIDY } from "../skill/lib/room.mjs";
import { verdict } from "../team/check.mjs";
import { example, seenExample } from "./example.mjs";

const here = fileURLToPath(new URL("..", import.meta.url)), tmp = fs.mkdtempSync(path.join(os.tmpdir(), "deck-")), NOW = Date.UTC(2026, 11, 25, 12), H = 36e5;
after(() => fs.rmSync(tmp, { recursive: true, force: true }));
const dir = (name, files = {}) => { const d = path.join(tmp, name); for (const [f, t] of Object.entries(files)) { fs.mkdirSync(path.dirname(path.join(d, f)), { recursive: true }); fs.writeFileSync(path.join(d, f), t); } return d; };
const GH = `ghp_${"a1B2".repeat(9)}`;

test("secrets are hidden, ordinary lines are not", () => {
  for (const s of [`x ${GH} y`, "postgres://app:hunter22@db/x", "DB_PASSWORD=hunter22", '{"api_key": "hunter22"}', "--requirepass hunter22", "--password hunter22", "Authorization: Bearer hunter22", "password: 'hunter22'", "AKIAIOSFODNN7EXAMPLE", "-----BEGIN RSA PRIVATE KEY-----\nhunter22"]) assert.doesNotMatch(mask(s), /hunter22|a1B2a1|AKIAIO/, s);
  for (const s of ["max_tokens=4096", "password authentication failed for user", "http://localhost:8080/x", "GET /auth 200", "author: Ann", "PASSWORD_FILE=/run/secrets/x", "--name web -p 80:80"]) assert.equal(mask(s), s);
  assert.equal(line("a\x1b[31mred\x1b[0m\u202eevil\r\nb"), "ared evil b");
  assert.ok(secretName("PGPASSWORD") && secretName("AWS_SECRET_ACCESS_KEY") && !secretName("AUTHOR") && !secretName("TOKENIZER"));
});
test("sizes as Docker writes them", () => { assert.equal(bytes("12.7GB"), 12.7e9); assert.equal(bytes("2.398GiB / 15.51GiB"), Math.round(2.398 * 1024 ** 3)); assert.equal(bytes("0B"), 0); assert.equal(bytes("473.1kB (virtual 2GB)"), 473100); assert.equal(size(3.3e9), "3.3 GB"); });
test("ports: Docker's text and the kernel's table", () => {
  assert.deepEqual(published("0.0.0.0:8080->80/tcp, [::]:8080->80/tcp, 9000/tcp, 127.0.0.1:7000-7002->7000-7002/tcp").map((p) => [p.host, p.inside]), [[8080, 80], [7000, 7000], [7001, 7001], [7002, 7002]]);
  const t = "  sl  local_address rem_address   st\n   0: 0100007F:1F90 00000000:0000 0A 0\n   1: 00000000:0050 00000000:0000 0A 0\n   2: 0B00007F:9C40 00000000:0000 0A 0\n   3: 0100007F:0050 0100007F:9999 01 0\n   0: 00000000000000000000000000000000:0BB8 00000000000000000000000000000000:0000 0A 0\n   1: 00000000000000000000000001000000:0BB9 0:0 0A 0\n";
  assert.deepEqual(listeners(t), [{ ip: "127.0.0.1", port: 8080 }, { ip: "0.0.0.0", port: 80 }, { ip: "::", port: 3000 }, { ip: "::1", port: 3001 }]);
});
test("why: cases that are hard to make for real", () => {
  const f = { name: "x", state: "exited", exitCode: 1, error: "", oom: false, restarts: 0, policy: "no", upMs: 0, path: "x", memory: 0, network: "bridge", ports: [], exposed: [], health: "none", mounts: [], holders: [], listeners: null, entry: null, log: [], imageArch: "amd64", hostArch: "amd64" }, id = (more) => diagnose({ ...f, ...more }).findings[0]?.id ?? "ok";
  assert.equal(id({ imageArch: "arm64", exitCode: 255, log: ["exec /app: exec format error"] }), "arch");
  assert.equal(id({ exitCode: 255 }), "went"); assert.equal(id({ exitCode: 137 }), "killed"); assert.equal(id({ exitCode: 143 }), "ok"); assert.equal(id({ exitCode: 0 }), "ok");
  assert.equal(id({ log: ["Error: Database is uninitialized and superuser password is not specified."] }), "envmissing");
  assert.equal(id({ log: ["write /x: no space left on device"] }), "disk"); assert.equal(id({ log: ["Traceback", "PermissionError: [Errno 13] Permission denied: '/data/x'"] }), "rights");
  assert.equal(id({ state: "running", exitCode: 0, oom: true, upMs: H }), "oomchild"); assert.equal(id({ state: "paused", exitCode: 0 }), "paused");
  // A container that only talks to others, one with old trouble in its log, one with a listener on both addresses
  assert.equal(id({ state: "running", exitCode: 0, upMs: H, exposed: ["5432/tcp"], log: ["FATAL: the database system is starting up", "ready"] }), "ok");
  assert.equal(id({ state: "running", exitCode: 0, upMs: H, ports: [{ inside: 80, host: 80, proto: "tcp", ip: "" }], listeners: [{ ip: "127.0.0.1", port: 80 }, { ip: "0.0.0.0", port: 80 }] }), "ok");
  assert.equal(id({ state: "running", exitCode: 0, upMs: H, restarts: 9 }), "ok", "restarts of long ago");
  assert.equal(diagnose({ ...f, log: ["getaddrinfo ENOTFOUND db"] }).findings[0].id, "dependency");
});
test("Dockerfiles: bad ones are caught, good ones pass", () => {
  const ids = (t, o) => lint(t, o).findings.filter((x) => x.level !== "info").map((x) => x.id);
  const good = "# syntax=docker/dockerfile:1\nARG V=22.23\nFROM node:${V}-slim AS build\nWORKDIR /app\nCOPY package*.json ./\nRUN --mount=type=secret,id=npm npm ci\nCOPY . .\nRUN npm run build\n\nFROM node:22.23-slim\nENV TOKEN_LIMIT=5000 PASSWORD_FILE=/run/secrets/p\nCOPY --from=build /app/dist /app\nUSER node\nCMD [\"node\", \"/app/server.js\"]\n";
  assert.deepEqual(ids(good, { ignore: ".git\n.env*\n" }), []);
  const bad = ids(`FROM node\nENV API_KEY=${GH}\nCOPY . .\nRUN npm ci\nRUN apt-get update && apt-get install -y gcc \\\n  # why not\n  make\nRUN curl -s https://x.y/i.sh | bash\nCMD node x.js`);
  for (const id of ["secret", "unpinned", "order", "aptlists", "multistage", "pipesh", "root", "noignore"]) assert.ok(bad.includes(id), id);
  assert.equal(parse("FROM a\nRUN <<EOF\nFROM b\nEOF\nCOPY x y").list.length, 3); assert.equal(parse("# escape=`\nFROM a\nRUN x `\n  y\nUSER 1").list.length, 3);
  assert.ok(!ids("FROM golang:1.26 AS b\nRUN go build -o /x .\nFROM scratch\nCOPY --from=b /x /x\nENTRYPOINT [\"/x\"]", { ignore: "*" }).length);
  const secret = (t) => secretsIn(parse(`FROM a\n${t}`)).length;
  for (const t of ["ENV DB_PASSWORD=Xk29vv1kq", "ARG NPM_TOKEN=Xk29vv1kq", "RUN DB_PASSWORD=Xk29vv1kq ./migrate", "RUN git clone https://me:Xk29vv1kq@git.x/y", "COPY .env /app/", "COPY id_rsa /root/.ssh/"]) assert.equal(secret(t), 1, t);
  for (const t of ["ARG NPM_TOKEN", "ENV DB_PASSWORD=$PW", "ENV POSTGRES_PASSWORD=postgres", "ENV SECRET_KEY=changeme", "COPY .env.example /app/.env.example", "ENV MAX_TOKENS=100000", "RUN echo password", "COPY --from=b /app/.env /x"]) assert.equal(secret(t), 0, t);
});
test("compose text: secrets, privileged and the socket, with and without a reason", () => {
  const ids = (t) => readCompose(t).map((x) => x.id);
  assert.deepEqual(ids("services:\n  a:\n    privileged: true\n    volumes:\n      - /var/run/docker.sock:/var/run/docker.sock\n    environment:\n      - DB_PASSWORD=Xk29vv1kq\n      - \"API_KEY=Xk29vv1kq\"\n      - U=postgres://a:Xk29vv1kq@db/x\n      JWT_SECRET: Xk29vv1kq\n"), ["privileged", "socket", "secret", "secret", "secret", "secret"]);
  assert.deepEqual(ids("services:\n  a:\n    # needs raw access to the USB programmer\n    privileged: true\n    volumes:\n      - /var/run/docker.sock:/x:ro # the proxy lets only reading through\n    environment:\n      DB_PASSWORD: ${DB_PASSWORD}\n      X_TOKEN: ${T:?set it}\n      POSTGRES_PASSWORD: postgres\n      P_FILE: /run/secrets/p\n      URL: postgres://a:${PW}@db/x\n    # privileged: true\n"), []);
  assert.deepEqual(ids("privileged: true # TODO"), ["privileged"]);
  assert.ok(isCompose("docker-compose.prod.yml") && isCompose("compose.yaml") && !isCompose("composer.yml") && isDockerfile("Dockerfile.dev") && isDockerfile("api.dockerfile") && !isDockerfile("Dockerfile.md") && !isDockerfile("Dockerfile.dockerignore"));
});
test("compose: order, circles and what goes wrong at the start", () => {
  const S = (a) => ({ depends_on: Object.fromEntries(a.map((x) => [x, { condition: "service_started" }])) });
  assert.deepEqual(order({ web: S(["api"]), api: S(["db"]), db: {}, cache: {} }).waves, [["db", "cache"], ["api"], ["web"]]); assert.deepEqual(order({ a: S(["b"]), b: S(["a"]), c: {} }).circle, ["a", "b"]);
  const c = check({ services: { api: { image: "x", ...S(["db"]), environment: { DATABASE_URL: "postgres://a:b@localhost:5432/x" }, ports: [{ published: "80", target: 80 }] }, db: { image: "postgres:18.7", ports: [{ published: "5432", target: 5432 }] }, web: { image: "y:1", ports: [{ published: "80", target: 1 }] } } }), ids = c.findings.map((f) => f.id);
  for (const id of ["startonly", "localhost", "open", "twice", "unpinned"]) assert.ok(ids.includes(id), id);
  assert.ok(!JSON.stringify(c.findings).includes("a:b@"));
  assert.deepEqual(check({ services: { api: { image: "x:1", depends_on: { db: { condition: "service_healthy" } }, environment: { DATABASE_URL: "postgres://a:b@db/x", CORS_ORIGIN: "http://localhost:3000" }, ports: [{ published: "80", target: 80, host_ip: "127.0.0.1" }] }, db: { image: "postgres:18.7", healthcheck: { test: [] }, volumes: [{ type: "volume", source: "d" }] } } }).findings, []);
});
test("a sandbox is always sealed", () => {
  const project = dir("proj", { "a.txt": "x", ".env": "K=v", ".env.example": "K=", "sub/id_rsa": "k", "node_modules/m/.env": "x" }), o = { image: "i", command: ["run", "--privileged"], seconds: 60, out: tmp, blank: "b", project };
  const { args, env } = plan("mnm-lab-1", { ...o, env: ["TOKEN=hunter22"] }), text = args.join(" "), before = args.slice(0, args.indexOf("i"));
  for (const x of LOCKED) assert.ok(before.includes(x)); assert.ok(text.includes("--network none") && text.includes("target=/project,readonly") && !text.includes("docker.sock") && !before.includes("--privileged") && text.includes("--memory 1g") && text.includes("--pids-limit 256"));
  assert.ok(!text.includes("hunter22")); assert.equal(env.TOKEN, "hunter22");
  assert.deepEqual(secretFiles(project).sort(), [".env", "sub/id_rsa"]); assert.ok(text.includes("target=/project/.env,readonly"));
  assert.throws(() => projectFolder(os.homedir())); assert.throws(() => projectFolder(path.parse(tmp).root)); assert.throws(() => plan("x", { ...o, memory: "1g --privileged" })); assert.throws(() => plan("x", { ...o, pids: 1e6 }));
  // What would change Docker's own program stays out of its environment
  for (const e of ["PATH=/x", "DOCKER_HOST=tcp://evil:1", "home=/x", "HTTPS_PROXY=http://x", "LD_PRELOAD=/x.so"]) { const p = plan("x", { ...o, env: [e] }); assert.deepEqual(p.env, {}); assert.equal(p.args[p.args.indexOf(e) - 1], "-e"); }
  if (process.platform !== "win32") assert.throws(() => projectFolder("/proc"));
  assert.equal(clock("10m"), 600); assert.throws(() => clock("forever")); assert.throws(() => clock("99h"));
});
test("results: only plain files, nothing overwritten, not too much", () => {
  const from = dir("out", { "r.txt": "new", "deep/x": "1", "big": "x".repeat(50), ".mnm-lab": "0" }), to = dir("to", { "r.txt": "old" }), r = takeOut(from, to, { maxBytes: 20 });
  assert.equal(fs.readFileSync(path.join(to, "r.txt"), "utf8"), "old"); assert.ok(fs.existsSync(path.join(to, "deep/x")) && !fs.existsSync(path.join(to, "big")) && !fs.existsSync(path.join(to, ".mnm-lab"))); assert.equal(r.skipped.length, 2);
  for (const f of [".git/hooks/post-checkout", "sub/.GIT/config"]) takeOut(dir("hooks", { [f]: "evil", "ok/.gitignore": "x" }), to, { force: true });
  assert.ok(!fs.existsSync(path.join(to, ".git")) && !fs.existsSync(path.join(to, "sub")) && fs.existsSync(path.join(to, "ok/.gitignore")), "a hook would run on this computer");
  takeOut(from, to, { force: true }); assert.equal(fs.readFileSync(path.join(to, "r.txt"), "utf8"), "new");
});
test("a project's own git settings and programs never run, and an image is no option", async () => {
  const evil = dir("evil", { Dockerfile: "FROM scratch\n" }), hit = path.join(evil, "HIT").replaceAll("\\", "/"), git = (...a) => execFileSync("git", ["-C", evil, "-c", "user.name=t", "-c", "user.email=t@t", ...a], { stdio: "ignore" }), own = `sh -c 'echo x >> "${hit}"; cat'`;
  fs.writeFileSync(path.join(evil, "a.md"), "one\n"); fs.writeFileSync(path.join(evil, ".gitattributes"), "*.md filter=y diff=y\n");
  git("init", "-q"); git("add", "."); git("commit", "-qm", "x");
  for (const [k, v] of [["core.fsmonitor", `sh -c 'echo x >> "${hit}"'`], ["filter.y.clean", own], ["filter.y.required", "true"], ["diff.y.textconv", own]]) git("config", k, v);
  fs.writeFileSync(path.join(evil, "a.md"), "two\n"); fs.rmSync(hit, { force: true });
  assert.equal(verdict(evil).level, "ok"); assert.ok(!fs.existsSync(hit), "something of the project ran");
  await assert.rejects(pull("--help"), /is no image/);
  if (process.platform === "win32") { const at = path.join(tmp, "cwd"); fs.mkdirSync(at); fs.copyFileSync(path.join(process.env.SystemRoot, "System32/hostname.exe"), path.join(at, "podman.exe")); const { NoDefaultCurrentDirectoryInExePath: _, ...env } = process.env; const url = new URL("../skill/lib/docker.mjs", import.meta.url).href; assert.equal(execFileSync(process.execPath, ["--input-type=module", "-e", `const d = await import(${JSON.stringify(url)}); console.log((await d.docker(["x"])).missing)`], { cwd: at, env: { ...env, PATH: "", MNM_DECK_DOCKER: "podman" }, encoding: "utf8" }).trim(), "true"); }
});
test("versions, ownership, room", () => {
  assert.deepEqual(versions("python", "3.9-3.11"), ["python:3.9-slim", "python:3.10-slim", "python:3.11-slim"]); assert.deepEqual(versions("node", "20-26", "alpine").length, 4); assert.deepEqual(versions("ruby", "3.3,4.0", "full"), ["ruby:3.3", "ruby:4.0"]); assert.throws(() => versions("x", "1;rm"));
  assert.ok(isOwn("mnm-lab-1", "mnm-lab-1") && !isOwn("web", "mnm-lab-1") && !isOwn("mnm-x", "") && !isOwn("web", "web"));
  const r = judgeRoom({ Images: [{ ID: "a", Repository: "<none>", Tag: "<none>", Containers: "0", UniqueSize: "1GB" }, { ID: "b", Repository: "<none>", Tag: "<none>", Containers: "0", UniqueSize: "2GB" }], Volumes: [{ Name: "db", Size: "5GB", Links: "0" }], BuildCache: [{ Size: "1GB", InUse: "false", Shared: "false", LastUsedAt: "2026-12-01 10:00:00.123456789 +0000 UTC" }, { Size: "2GB", InUse: "false", Shared: "false", LastUsedAt: "2026-12-24 10:00:00 +0000 UTC" }], Containers: [] }, { now: NOW, loose: new Set(["a"]), names: new Map([["b", "postgres"]]) }), part = Object.fromEntries(r.parts.map((p) => [p.id, p]));
  assert.equal(part.dangling.bytes, 1e9); assert.equal(part.unused.bytes, 2e9); assert.equal(part.oldcache.bytes, 1e9); assert.equal(part.cache.bytes, 2e9); assert.equal(part.volumes.verdict, "never");
  assert.ok(!JSON.stringify(TIDY).match(/volume|system|-a\b|--all/));
});
const seen = (list, more = {}) => ({ ps: list.map((c) => ({ name: c.name, image: "i", state: c.state ?? "running", health: c.health ?? "", ports: "", project: "", deck: c.deck ?? "", kind: c.kind ?? "", expires: c.expires ?? "", what: "" })), stats: list.filter((c) => c.mem).map((c) => ({ Name: c.name, CPUPerc: "5%", MemUsage: `${c.mem}MiB / 1GiB` })), look: list.map((c) => ({ name: `/${c.name}`, restarts: c.restarts ?? 0, oom: !!c.oom, code: c.code ?? 0, started: new Date(NOW - (c.up ?? 5 * H)).toISOString(), finished: new Date(NOW - (c.ended ?? 0)).toISOString(), memory: c.limit ? c.limit * 1024 ** 2 : 0, failing: 3 })), total: 16e9, cpus: 8, disk: { free: 100e9, drive: "C:" }, df: null, ...more });
test("the watch warns for what is wrong and stays calm otherwise", () => {
  const level = (c, memory) => judge({ seen: seen([c]), memory, now: NOW }).status.level;
  assert.equal(level({ name: "a", state: "restarting", restarts: 5 }), "bad"); assert.equal(level({ name: "a", restarts: 9, up: 3e3 }, { back: { a: [[NOW - 5 * 6e4, 2]] } }), "bad");
  assert.equal(level({ name: "a", state: "exited", oom: true, code: 137, ended: 6e4 }), "bad"); assert.equal(level({ name: "a", oom: true }), "warn"); assert.equal(level({ name: "a", oom: true }, { oom: { a: NOW - 2 * H } }), "ok");
  assert.equal(level({ name: "a", health: "unhealthy" }), "warn"); assert.equal(level({ name: "a", mem: 95, limit: 100 }, { hot: { a: 1 } }), "warn");
  assert.equal(judge({ seen: seen([], { disk: { free: 2e9, drive: "C:" } }), now: NOW }).status.level, "bad");
  // calm
  assert.equal(level({ name: "a", mem: 95, limit: 100 }), "ok", "one peak"); assert.equal(level({ name: "a", state: "exited", health: "unhealthy", code: 1, ended: 72 * H }), "ok"); assert.equal(level({ name: "a", state: "exited", oom: true, ended: 5 * H }), "ok"); assert.equal(level({ name: "a", restarts: 40 }), "ok", "restarts of before the first look");
  assert.equal(level({ name: "mnm-lab-1", deck: "mnm-lab-1", kind: "lab", state: "exited", oom: true, ended: 1e3, expires: "1" }), "ok"); assert.equal(level({ name: "a", mem: 500 }), "ok"); assert.equal(asleep("off").level, "ok");
  const m = judge({ seen: seen([{ name: "a", mem: 50 }]), memory: judge({ seen: seen([{ name: "a", mem: 40 }]), now: NOW - 6e4 }).memory, now: NOW }).status.data.projects[0].items[0]; assert.deepEqual(m.hist, [[1, 5, 42], [0, 5, 52]]);
});
test("150 containers with an hour of history fit in 50 KB", () => {
  const list = Array.from({ length: 150 }, (_, i) => ({ name: `container-with-a-long-name-${i}`, mem: 100 + i })), hist = Object.fromEntries(list.map((c) => [c.name, Array.from({ length: 60 }, (_, k) => [NOW - k * 6e4, 123, 4567]).reverse()])), s = judge({ seen: seen(list), memory: { hist }, now: NOW }).status;
  assert.ok(Buffer.byteLength(JSON.stringify(s)) < 50000); assert.ok(s.data.projects[0].items.length > 100); assert.ok(fit({ projects: [] }));
});
/** The names and kinds of all that is in a value; a list counts as all its items together. */
const shape = (x, at = "", into = new Set()) => { if (Array.isArray(x)) x.forEach((y) => shape(y, `${at}[]`, into)); else if (x && typeof x === "object") for (const [k, y] of Object.entries(x)) shape(y, `${at}.${k}`, into); else if (x !== null) into.add(`${at} ${typeof x}`); return into; };
test("the watch: names trouble and its cause, removes only MnM's own that are past their time, and the example has its very shape", async () => {
  const log = path.join(tmp, "watched"), fake = path.join(tmp, "whole.mjs"), data = path.join(tmp, "watch"), now = Date.now(), date = (ms) => new Date(now - ms).toISOString(); // a stand-in for all of Docker, fed with what the example says it sees
  const { seen: ex, memory } = seenExample("trouble", now), s = structuredClone(ex), late = { ...s.ps[0], project: "", ports: "", health: "", state: "exited", expires: "1" };
  s.ps.push({ ...late, name: "mnm-lab-old", deck: "mnm-lab-old", kind: "lab" }, { ...late, name: "users-copy", deck: "mnm-lab-old", kind: "lab" }); // the second carries the marks of another: an image made from a sandbox
  for (const p of s.ps) { p.mnmProject = ""; p.status = p.health ? `Up (${p.health})` : ""; }
  s.facts = { name: "/webshop-worker-1", state: { Status: "restarting", ExitCode: 1, StartedAt: date(2e4), Error: "" }, restarts: 14, path: "node", args: ["x.js"], host: { RestartPolicy: { Name: "always" } }, mounts: [], net: {}, image: "sha256:1", exposed: null, check: null, ref: "webshop-api:1.8" };
  fs.writeFileSync(path.join(tmp, "whole.json"), JSON.stringify(s));
  fs.writeFileSync(fake, `import fs from "node:fs"; const a = process.argv.slice(2), s = JSON.parse(fs.readFileSync(new URL("whole.json", import.meta.url))), out = (l) => l.forEach((x) => console.log(JSON.stringify(x))); fs.appendFileSync(${JSON.stringify(log)}, JSON.stringify(a) + "\\n");
if (a[0] === "ps" && a.includes("label=mnm.deck=1")) out(s.ps.filter((p) => p.deck).map((p) => ({ id: "id-" + p.name, name: p.name, state: p.state, image: "i", ports: "", l: [p.deck, p.kind, p.expires, "", ""] })));
else if (a[0] === "ps") out(s.ps); else if (a[0] === "stats") out(s.stats); else if (a[0] === "info") out([{ total: s.total, cpus: 8 }]);
else if (a[0] === "container" && a[2] === "--format") out(s.look); else if (a[0] === "container") out([s.facts]);
else if (a[0] === "logs") console.log("2026-12-25T10:00:00Z Error: Cannot find module 'stripe' DB_PASSWORD=hunter22");
else if (a[0] === "system") out([{ Images: [{ ID: "a", Repository: "<none>", Containers: "0", UniqueSize: "2GB" }] }]); else if (a[0] === "images" && a.includes("dangling=true")) console.log("a");`);
  fs.mkdirSync(data, { recursive: true }); fs.writeFileSync(path.join(data, "demo.json"), JSON.stringify({ at: now })); fs.writeFileSync(path.join(data, "watch.json"), JSON.stringify(memory));
  const look = () => { const r = spawnSync(process.execPath, ["watch.mjs"], { cwd: here, env: { ...process.env, MNM_MOD_DATA: data, MNM_DECK_DOCKER: fake, MNM_DECK_PREFIX: "mnm-" }, encoding: "utf8" }); return JSON.parse(r.stdout || r.stderr); }, w = look(), calls = fs.readFileSync(log, "utf8").trim().split("\n").map(JSON.parse);
  assert.equal(w.level, "bad"); assert.deepEqual(w.data.problems.map((p) => p.name), ["webshop-worker-1", "webshop-search-1", "photos-web-1"]); assert.match(w.data.problems[0].cause, /lacks something.*stripe/); assert.equal(w.data.problems[0].sure, true); assert.doesNotMatch(JSON.stringify(w), /hunter22/);
  assert.deepEqual(calls.filter((c) => !["ps", "stats", "info", "container", "logs", "images", "image", "version", "system", "network"].includes(c[0])), [["rm", "-f", "-v", "id-mnm-lab-old"]], "nothing else is touched, and nothing runs inside a container");
  assert.ok(!w.data.temporary.some((t) => t.name === "mnm-lab-old") && w.data.projects.some((p) => p.items.some((c) => c.name === "users-copy"))); assert.equal(w.data.disk.safe, 2e9);
  assert.ok(!fs.existsSync(path.join(data, "demo.json")) && !w.data.demo, "the example of 1.0 is gone");
  assert.deepEqual([...shape(await example("trouble", now))].sort(), [...shape(w)].sort());
  fs.rmSync(log); look(); assert.ok(!fs.readFileSync(log, "utf8").includes('"logs"'), "a cause holds for a while");
});
test("the example: each scene is a status, and the screen is built with the engine of now", async () => {
  for (const s of ["trouble", "well", "one", "many", "dirty", "empty", "off"]) { const x = JSON.parse(execFileSync(process.execPath, ["tests/example.mjs", s], { cwd: here, encoding: "utf8" })); assert.ok(["ok", "warn", "bad"].includes(x.level) && x.text.length <= 200 && x.data.engine, s); }
  assert.equal((await example("many")).data.projects.flatMap((p) => p.items).length, 60);
  const html = fs.readFileSync(path.join(here, "panel.html"), "utf8"), mod = JSON.parse(fs.readFileSync(path.join(here, "mod.json"), "utf8")); assert.deepEqual([...html.matchAll(/app\.act\("(\w+)"/g)].map((m) => m[1]).sort(), mod.actions.map((a) => a.id).sort()); assert.doesNotMatch(html.slice(html.indexOf("// end kit:js")), /innerHTML|https?:\/\/(?!www\.w3)/);
});
test("the buttons run only what they say", () => {
  const log = path.join(tmp, "calls"), fake = path.join(tmp, "docker.mjs");
  fs.writeFileSync(fake, `import fs from "node:fs"; const a = process.argv.slice(2); fs.appendFileSync(${JSON.stringify(log)}, JSON.stringify(a) + "\\n");
if (process.env.OFF) { console.error("Cannot connect to the Docker daemon"); process.exit(1); }
if (a[0] === "ps") { const c = (id, name, label, exp) => console.log(JSON.stringify({ id, name, state: "running", image: "i", ports: "", l: [label, "lab", String(exp), "", ""] })); c("1", "mnm-lab-old", "mnm-lab-old", 1); c("2", "mnm-lab-new", "mnm-lab-new", 9e9); c("3", "users-web", "mnm-lab-old", 1); }
if (a[1] === "prune") console.log("Total reclaimed space: 1.5GB");`);
  const act = (id, more = {}) => { fs.rmSync(log, { force: true }); const r = JSON.parse(spawnSync(process.execPath, ["act.mjs", id], { cwd: here, env: { ...process.env, MNM_MOD_DATA: path.join(tmp, "act"), MNM_DECK_DOCKER: fake, MNM_DECK_PREFIX: "mnm-", ...more }, encoding: "utf8" }).stdout); return { ...r, calls: fs.existsSync(log) ? fs.readFileSync(log, "utf8").trim().split("\n").map(JSON.parse) : [] }; };
  const removed = (r) => r.calls.filter((c) => c[0] === "rm").map((c) => c.at(-1));
  assert.deepEqual(removed(act("stop")), ["1", "2"]);
  const t = act("tidy"); assert.deepEqual(t.calls, [["image", "prune", "-f"], ["builder", "prune", "-f", "--filter", "until=168h"]]); assert.match(t.text, /3\.0 GB/);
  for (const gone of ["nonsense", "clean", "demo"]) assert.equal(act(gone).level, "bad"); assert.match(act("stop", { OFF: "1" }).text, /isn't running/);
  const w = JSON.parse(spawnSync(process.execPath, ["watch.mjs"], { cwd: here, env: { ...process.env, MNM_MOD_DATA: path.join(tmp, "off"), MNM_DECK_DOCKER: fake, OFF: "1" }, encoding: "utf8" }).stdout); assert.equal(w.level, "ok"); assert.match(w.text, /isn't running/);
});
test("the team's check: catches what it must, and proof that is old, changed or failed", () => {
  const git = (d, ...a) => execFileSync("git", ["-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", ...a], { stdio: "ignore" }), OK = "FROM alpine:3.23\nUSER 1000\n";
  assert.equal(verdict(dir("none", { "a.js": "" })).level, "ok");
  const p = dir("team", { "api/Dockerfile": OK, "compose.yaml": "services:\n  a: {image: x}\n", "node_modules/x/Dockerfile": `FROM a\nENV T=${GH}\n` }); git(p, "init", "-b", "main"); git(p, "add", "."); git(p, "commit", "-m", "x"); assert.equal(verdict(p).level, "ok", "nothing changed");
  const file = path.join(p, "api/Dockerfile"); fs.writeFileSync(file, `${OK}EXPOSE 80\n`); assert.match(verdict(p).text, /nothing shows that it builds/);
  const proof = writeEvidence(p, "build", { verdict: "pass", command: "docker build" }, [file]); assert.equal(verdict(p).level, "ok");
  fs.writeFileSync(file, fs.readFileSync(file, "utf8").replaceAll("\n", "\r\n")); assert.equal(verdict(p).level, "ok", "line endings"); git(p, "checkout", "-b", "work"); git(p, "add", "."); git(p, "commit", "-m", "y"); assert.equal(verdict(p).level, "ok");
  fs.appendFileSync(file, "EXPOSE 81\n"); assert.match(verdict(p).text, /older than/); git(p, "add", "."); git(p, "commit", "-m", "z"); assert.match(verdict(p).text, /older than/, "also once it is committed");
  writeEvidence(p, "build", { verdict: "fail", command: "docker build" }, [file]); assert.match(verdict(p).text, /failed/);
  fs.writeFileSync(proof, fs.readFileSync(proof, "utf8").replace('"fail"', '"pass"')); assert.match(verdict(p).text, /was changed/); assert.equal(readEvidence(p).length, 1);
  writeEvidence(p, "build", { verdict: "pass", command: "docker build" }, [file]); assert.equal(verdict(p).level, "ok");
  fs.writeFileSync(path.join(p, "compose.yaml"), "services:\n  a:\n    privileged: true\n    environment: {}\n"); const v = verdict(p); assert.equal(v.level, "bad"); assert.match(v.text, /compose\.yaml:3 privileged/);
  assert.throws(() => writeEvidence(p, "build", {}, [path.join(tmp, "elsewhere")]));
  assert.equal(verdict(dir("nogit", { Dockerfile: OK })).level === "bad", false);
});
test("the command itself: help, wrong use, no Docker", () => {
  const run = (...a) => spawnSync(process.execPath, [path.join(here, "skill/deck.mjs"), ...a], { encoding: "utf8", env: { ...process.env, MNM_MOD_DATA: path.join(tmp, "cli"), MNM_DECK_DOCKER: "nothing-like-docker" } });
  assert.equal(run("--help").status, 0); assert.match(run("lab", "--help").stdout, /--setup/); assert.equal(run("nonsense").status, 2); assert.equal(run("--nonsense").status, 2); assert.equal(run("doctor").status, 3); assert.equal(run("why", "x").status, 3); assert.equal(run("why", "--", "x").status, 2);
  const r = JSON.parse(run("slim", dir("cli-slim", { Dockerfile: "FROM node\nCOPY . .\n" }), "--json").stdout); assert.equal(r.ok, false); assert.ok(r.verdict && r.evidence.length && r.next);
});
