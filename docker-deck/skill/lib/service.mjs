// Throwaway databases and queues: a pinned image, a free port on this computer only, a random password, ready when it says so, gone when its time is up.
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { docker, must, pull, size, start, Trouble } from "./docker.mjs";
import { line, lines } from "./mask.mjs";
import { freshName, labels, mine, remove } from "./own.mjs";
import { guard, limits, own } from "./lab.mjs";
import { answers } from "./ports.mjs";
import { at, folder } from "./store.mjs";

// Its own clock, as in lab.mjs: the service ends on time without this computer's help.
const KEEPER = `limit=$1; shift
"$@" &
p=$!
trap 'kill -TERM $p' TERM INT
( sleep "$limit"; kill -TERM $p; sleep 10; kill -KILL $p; kill -KILL $$ ) >/dev/null 2>&1 &
wait $p; code=$?
while kill -0 $p 2>/dev/null; do wait $p; code=$?; done
exit $code`;
// Ready means: it takes a real question on the address other machines use. During their first start some databases run a private copy that only listens on localhost or a socket.
const IP = 'ip=$(hostname -i | cut -d" " -f1); ';
const sh = (script) => ["sh", "-c", script];
export const KINDS = {
  postgres: { image: "postgres:18.7-alpine@sha256:8b91ad9fee480dd9c050dd82285299bd6922db2a7cf19afb00fdb936ec561ce5", port: 5432, env: (p) => ({ POSTGRES_USER: "app", POSTGRES_DB: "app", POSTGRES_PASSWORD: p }), cmd: ["docker-entrypoint.sh", "postgres"],
    ready: sh(`${IP}PGPASSWORD=$POSTGRES_PASSWORD psql -h "$ip" -U app -d app -tAc "select 1"`), url: (p, port, h) => `postgres://app:${p}@${h}:${port}/app`,
    seed: sh("psql -v ON_ERROR_STOP=1 -q -U app -d app"), dump: sh("pg_dump -U app --no-owner app"), load: sh('psql -q -U app -d postgres -c "drop database if exists app with (force)" -c "create database app" && psql -v ON_ERROR_STOP=1 -q -U app -d app') },
  mysql: { image: "mysql:8.4.13@sha256:40cbe63f35f4ebcf8261d4bf3eceabce8a7d0043fef38b36315206a0c91a60ea", port: 3306, env: (p) => ({ MYSQL_USER: "app", MYSQL_DATABASE: "app", MYSQL_PASSWORD: p, MYSQL_ROOT_PASSWORD: p }), cmd: ["docker-entrypoint.sh", "mysqld"],
    ready: sh('MYSQL_PWD=$MYSQL_PASSWORD mysql -h 127.0.0.1 -P 3306 -u app -e "select 1" app'), url: (p, port, h) => `mysql://app:${p}@${h}:${port}/app`,
    seed: sh("MYSQL_PWD=$MYSQL_PASSWORD mysql -u app app"), dump: sh("MYSQL_PWD=$MYSQL_ROOT_PASSWORD mysqldump -u root --routines --triggers --single-transaction app"), load: sh('export MYSQL_PWD=$MYSQL_ROOT_PASSWORD; mysql -u root -e "drop database if exists app; create database app" && mysql -u root app') },
  mariadb: { image: "mariadb:12.3.4@sha256:b34e1f2b9d369e43e98f3345357ad009bbbe05ccba97c83f1ee616b6f614d021", port: 3306, env: (p) => ({ MARIADB_USER: "app", MARIADB_DATABASE: "app", MARIADB_PASSWORD: p, MARIADB_ROOT_PASSWORD: p }), cmd: ["docker-entrypoint.sh", "mariadbd"],
    ready: sh('MYSQL_PWD=$MARIADB_PASSWORD mariadb -h 127.0.0.1 -P 3306 -u app -e "select 1" app'), url: (p, port, h) => `mysql://app:${p}@${h}:${port}/app`,
    seed: sh("MYSQL_PWD=$MARIADB_PASSWORD mariadb -u app app"), dump: sh("MYSQL_PWD=$MARIADB_ROOT_PASSWORD mariadb-dump -u root --routines --triggers --single-transaction app"), load: sh('export MYSQL_PWD=$MARIADB_ROOT_PASSWORD; mariadb -u root -e "drop database if exists app; create database app" && mariadb -u root app') },
  redis: { image: "redis:8.4.10-alpine@sha256:0c0e8ac24792a847348f32f0f319315f450ce05b497cc5ca73aaaa60021e3b45", port: 6379, env: (p) => ({ DECK_PASSWORD: p }), cmd: sh('printf "requirepass %s\\nenable-debug-command local\\n" "$DECK_PASSWORD" > /tmp/r.conf; exec docker-entrypoint.sh redis-server /tmp/r.conf'),
    ready: sh('REDISCLI_AUTH=$DECK_PASSWORD redis-cli ping | grep -q PONG'), url: (p, port, h) => `redis://:${p}@${h}:${port}/0`,
    seed: sh('REDISCLI_AUTH=$DECK_PASSWORD redis-cli > /tmp/seed.log; if grep -qE "^(\\(error\\) )?(ERR|WRONGTYPE|NOAUTH)" /tmp/seed.log; then grep -E "ERR|WRONGTYPE|NOAUTH" /tmp/seed.log >&2; exit 1; fi'),
    dump: sh('REDISCLI_AUTH=$DECK_PASSWORD redis-cli save >/dev/null && cat /data/dump.rdb'), load: sh('cat > /data/dump.rdb && chown redis:redis /data/dump.rdb && REDISCLI_AUTH=$DECK_PASSWORD redis-cli debug reload nosave | grep -v OK; test "$(REDISCLI_AUTH=$DECK_PASSWORD redis-cli ping)" = PONG') },
  mongo: { image: "mongo:8.0.40@sha256:409c6c0c62512e19f2b24460e17d5114ed147d555ef4b782d72c902cb816c81c", port: 27017, env: (p) => ({ MONGO_INITDB_ROOT_USERNAME: "app", MONGO_INITDB_ROOT_PASSWORD: p, MONGO_INITDB_DATABASE: "app" }), cmd: ["docker-entrypoint.sh", "mongod"],
    ready: sh(`${IP}mongosh --quiet "mongodb://app:$MONGO_INITDB_ROOT_PASSWORD@$ip:27017/app?authSource=admin" --eval "db.runCommand({ping:1}).ok" | grep -q 1`), url: (p, port, h) => `mongodb://app:${p}@${h}:${port}/app?authSource=admin`,
    seed: sh('cat > /tmp/seed.js; mongosh --quiet "mongodb://app:$MONGO_INITDB_ROOT_PASSWORD@127.0.0.1:27017/app?authSource=admin" /tmp/seed.js'), dump: sh('mongodump --quiet --uri "mongodb://app:$MONGO_INITDB_ROOT_PASSWORD@127.0.0.1:27017/app?authSource=admin" --archive'), load: sh('mongorestore --quiet --drop --uri "mongodb://app:$MONGO_INITDB_ROOT_PASSWORD@127.0.0.1:27017/?authSource=admin" --nsInclude "app.*" --archive') },
  // Asked as root during the start, its tool would make a key file that the server then may not read.
  rabbitmq: { image: "rabbitmq:4.4.2-alpine@sha256:7238c0fb55d0f18f338b675113e8d09222a2bf9749cd3bccc74e88a8fae99151", port: 5672, env: (p) => ({ RABBITMQ_DEFAULT_USER: "app", RABBITMQ_DEFAULT_PASS: p }), cmd: ["docker-entrypoint.sh", "rabbitmq-server"], ready: sh("su-exec rabbitmq rabbitmq-diagnostics -q check_port_connectivity"), url: (p, port, h) => `amqp://app:${p}@${h}:${port}/` },
  // MinIO stopped giving out its own images; Chainguard builds the same program. It has no shell, so the clock runs on this computer.
  minio: { image: "cgr.dev/chainguard/minio@sha256:c993248207127cc1e7d551822093bfc1c23b11b23fa27dea9b97544de95571b7", port: 9000, env: (p) => ({ MINIO_ROOT_USER: "app", MINIO_ROOT_PASSWORD: p }), direct: ["server", "/data"], tmpfs: "/data:uid=65532,gid=65532,size=900m",
    http: "/minio/health/ready", url: (p, port, h) => `http://${h}:${port} (S3; access key app, secret key ${p})` },
};
export const nameOf = (word) => ({ pg: "postgres", postgresql: "postgres", s3: "minio", rabbit: "rabbitmq", mongodb: "mongo" })[word] ?? word;
// KILL: without it root may not stop a server that runs as another user, not even its own clock.
const CAPS = ["CHOWN", "SETUID", "SETGID", "DAC_OVERRIDE", "FOWNER", "KILL"];
const known = (word) => { const k = nameOf(word); if (!Object.hasOwn(KINDS, k)) throw new Trouble(`No such service: ${line(word ?? "", 40) || "none given"}`, `There are: ${Object.keys(KINDS).join(", ")}`, 2); return k; };
const nap = (ms) => new Promise((r) => setTimeout(r, ms));

export async function up(word, { seconds = 4 * 3600, memory = "1g", cpus = 2, seed, from, image, project, wait = 120, say = () => {} } = {}) {
  const kind = known(word), k = KINDS[kind], password = randomBytes(12).toString("hex"), ref = image ?? k.image, name = freshName(kind);
  for (const f of [seed, from && (await saved(kind, from))].filter(Boolean)) if (!fs.existsSync(f)) throw new Trouble(`There is no file ${f}`, "", 2);
  if ((seed && !k.seed) || (from && !k.load)) throw new Trouble(`${kind} takes no ${seed ? "seed file" : "snapshot"}`, "", 2);
  await pull(ref, say);
  const env = k.env(password), args = ["run", "--rm", "--name", name, ...labels(name, "service", seconds + 60, { what: kind, ...(project ? { project: line(path.basename(project), 60) } : {}) }), "--init", "--cap-drop", "ALL", ...CAPS.flatMap((c) => ["--cap-add", c]), "--security-opt", "no-new-privileges", ...limits({ cpus, memory, pids: 512 }),
    "-p", `127.0.0.1::${k.port}`, ...Object.keys(env).flatMap((e) => ["-e", e]), ...(k.tmpfs ? ["--tmpfs", k.tmpfs] : [])];
  args.push(...(k.direct ? [ref, ...k.direct] : ["--entrypoint", "sh", ref, "-c", KEEPER, "mnm-service", String(seconds), ...k.cmd]));
  // Attached until it is ready, so that the reason is known when it dies at once. The container lives on when only the client is stopped.
  const t0 = Date.now(), child = start(args, { env });
  let log = "", ended = false;
  for (const s of [child.stdout, child.stderr]) s.on("data", (d) => { log = (log + d).slice(-20000); });
  child.on("close", () => { ended = true; }).on("error", (e) => { log += e.message; ended = true; });
  const fail = async (why) => { child.kill("SIGKILL"); await remove((await mine()).filter((c) => c.name === name)); throw new Trouble(why, lines(log, 6).join(" | "), 1); };
  const stop = () => { fail("stopped").catch(() => process.exit(130)); };
  process.once("SIGINT", stop);
  say(`Starting ${kind}`);
  let port = 0;
  for (;;) {
    if (ended) await fail(`${kind} ended while it started`);
    if (Date.now() - t0 > wait * 1000) await fail(`${kind} was not ready after ${wait} seconds`);
    await nap(300);
    port ||= Number(/:(\d+)\s*$/m.exec((await docker(["port", name, `${k.port}/tcp`])).out)?.[1] ?? 0);
    if (!port) continue;
    const ok = k.http ? await fetch(`http://127.0.0.1:${port}${k.http}`, { signal: AbortSignal.timeout(2000) }).then((r) => r.ok, () => false) : (await docker(["exec", name, ...k.ready], { timeout: 15000 })).ok;
    if (ok && await answers(port)) break;
  }
  process.off("SIGINT", stop);
  child.kill("SIGKILL"); child.stdout.destroy(); child.stderr.destroy(); child.unref();
  if (k.direct) guard(name, seconds);
  const ms = Date.now() - t0;
  try {
    if (from) await pour(name, k.load, await saved(kind, from));
    if (seed) await pour(name, k.seed, seed);
  } catch (e) { await remove((await mine()).filter((c) => c.name === name)); throw new Trouble(`${from ? "The snapshot" : "The seed file"} was not taken, so the service is removed: ${e.message}`, "Correct the file", 1); }
  return { name, kind, port, url: k.url(password, port, "127.0.0.1"), inside: k.url(password, k.port, "service"), password, ms, until: Date.now() + seconds * 1000 };
}
async function pour(name, command, file) {
  const fd = fs.openSync(file, "r");
  try { await must(["exec", "-i", name, ...command], { input: fd, timeout: 600000 }); } finally { fs.closeSync(fd); }
}
/** The address of one that runs. Its password is read from the service itself; it is written down nowhere. */
export async function address(name) {
  const c = await own(name, "service"), k = KINDS[c.what], r = await must(["container", "inspect", c.name, "--format", "{{json .Config.Env}}"]);
  const env = Object.fromEntries(JSON.parse(r.out).map((e) => [e.slice(0, e.indexOf("=")), e.slice(e.indexOf("=") + 1)])), password = env[Object.entries(k.env("?")).find(([, v]) => v === "?")[0]];
  const port = Number(/:(\d+)\s*$/m.exec((await docker(["port", c.name, `${k.port}/tcp`])).out)?.[1] ?? 0);
  return { name: c.name, kind: c.what, port, url: k.url(password, port, "127.0.0.1"), inside: k.url(password, k.port, "service"), until: c.expires * 1000 };
}
const SNAP = /^[A-Za-z0-9][\w.-]{0,60}$/;
async function saved(kind, label) { const p = SNAP.test(label) ? path.join(folder(), "snapshots", `${kind}-${label}.dump`) : label; if (!fs.existsSync(p)) throw new Trouble(`There is no ${kind} snapshot called ${line(label, 60)}`, `There are: ${snapshots().map((s) => s.name).join(", ") || "none yet"}`, 2); return p; }
export const snapshots = () => { try { return fs.readdirSync(path.join(folder(), "snapshots")).filter((f) => f.endsWith(".dump")).map((f) => { const s = fs.statSync(path.join(folder(), "snapshots", f)); return { name: f.slice(0, -5), bytes: s.size, at: s.mtimeMs }; }); } catch { return []; } };
export async function snapshot(name, label) {
  const c = await own(name, "service"), k = KINDS[c.what];
  if (!k.dump) throw new Trouble(`${c.what} has no snapshots here`, "Only databases do", 2);
  if (!SNAP.test(label)) throw new Trouble("A snapshot name has letters, digits, dots and dashes", "", 2);
  const file = at("snapshots", `${c.what}-${label}.dump`), half = `${file}.${process.pid}.tmp`, fd = fs.openSync(half, "w", 0o600);
  try { await must(["exec", c.name, ...k.dump], { output: fd, timeout: 600000 }); } catch (e) { fs.closeSync(fd); fs.rmSync(half, { force: true }); throw e; }
  fs.closeSync(fd); fs.renameSync(half, file);
  return { name: `${c.what}-${label}`, bytes: fs.statSync(file).size, size: size(fs.statSync(file).size) };
}
export async function restore(name, label) { const c = await own(name, "service"), k = KINDS[c.what]; if (!k.load) throw new Trouble(`${c.what} has no snapshots here`, "", 2); await pour(c.name, k.load, await saved(c.what, label)); return c; }
