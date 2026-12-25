// Explains and checks a compose file: start order, health checks, ports, and what changed since it was started. Changes nothing.
import fs from "node:fs";
import path from "node:path";
import { readCompose } from "./composetext.mjs";
import { docker, must, rows, Trouble } from "./docker.mjs";
import { line } from "./mask.mjs";
import { holder } from "./ports.mjs";

const DB = /(^|\/)(postgres|postgis|pgvector|timescaledb|mysql|mariadb|mongo|redis|valkey|rabbitmq|elasticsearch|opensearch|minio|kafka|clickhouse)[^/]*$/i;
/** Addresses that the user's browser opens: there localhost is right. */
const FOR_BROWSERS = /ORIGIN|CORS|PUBLIC|EXTERNAL|CALLBACK|REDIRECT|FRONTEND|SITE_URL|(^|_)BASE_URL|BIND|LISTEN|^HOST$/i;
export const findCompose = (given) => { const p = path.resolve(given ?? "."); if (!fs.existsSync(p)) throw new Trouble(`There is no ${given}`, "", 2); if (fs.statSync(p).isFile()) return p; const f = ["compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml"].map((n) => path.join(p, n)).find(fs.existsSync); if (!f) throw new Trouble(`There is no compose file in ${given ?? "this folder"}`, "Give the file", 2); return f; };

/** Waves in which the services start, and a circle if there is one. Pure. */
export function order(services) {
  const left = new Map(Object.entries(services).map(([n, s]) => [n, Object.keys(s.depends_on ?? {}).filter((d) => services[d])])), waves = [];
  while (left.size) { const free = [...left].filter(([, d]) => d.every((x) => !left.has(x))).map(([n]) => n); if (!free.length) return { waves, circle: [...left.keys()] }; waves.push(free); for (const n of free) left.delete(n); }
  return { waves, circle: null };
}
/** c: what `docker compose config --format json` gives. Pure. Environment values are looked at for one thing only, an address on localhost, and never given back. */
export function check(c, { exists = () => true } = {}) {
  const out = [], services = c.services ?? {}, say = (id, level, service, what, fix) => out.push({ id, level, service, what, fix }), taken = new Map(), o = order(services);
  if (o.circle) say("circle", "bad", o.circle[0], `${o.circle.join(", ")} wait for each other, so none of them can start`, "Remove one depends_on.");
  for (const [name, s] of Object.entries(services)) {
    const db = DB.test((s.image ?? "").split(":")[0].split("@")[0]);
    for (const [on, how] of Object.entries(s.depends_on ?? {})) {
      const t = services[on];
      if (!t) continue;
      if (how.condition === "service_healthy" && (!t.healthcheck || t.healthcheck.disable)) say("nohealth", "warn", name, `${name} waits until ${on} is healthy, but ${on} has no health check in this file. Without one in its image either, it never starts`, `Add a healthcheck to ${on}.`);
      else if (how.condition === "service_started" && (t.healthcheck || DB.test((t.image ?? "").split(":")[0]))) say("startonly", "warn", name, `${name} only waits until ${on} is started, not until it is ready`, `${t.healthcheck ? "" : `Add a healthcheck to ${on}, and use `}depends_on: {${on}: {condition: service_healthy}}.`);
    }
    for (const p of s.ports ?? []) {
      if (!p.published) continue;
      const key = `${p.published}/${p.protocol ?? "tcp"}`, other = taken.get(key);
      if (other && (!p.host_ip || !other.ip || p.host_ip === other.ip)) say("twice", "bad", name, `${name} and ${other.name} both want port ${p.published}`, "Give one of them another port.");
      taken.set(key, { name, ip: p.host_ip });
      if (db && !/^(127\.|::1)/.test(p.host_ip ?? "")) say("open", "warn", name, `${name} is a database and its port ${p.published} is open to your whole network`, `Write "127.0.0.1:${p.published}:${p.target}", or leave ports out: services reach each other without them.`);
    }
    if (s.privileged) say("privileged", "warn", name, `${name} is privileged: it can do anything to this computer`, "Give only the right it needs with cap_add or devices.");
    for (const v of s.volumes ?? []) {
      if (/docker\.sock|docker_engine/.test(v.source ?? "")) say("socket", "warn", name, `${name} gets Docker's socket, which is as good as the whole computer`, "Leave it out, or put a proxy in between that allows only reading.");
      else if (v.type === "bind" && !exists(v.source)) say("nomount", "warn", name, `${name} mounts ${line(v.source, 140)}, which isn't there. Docker makes an empty folder of that name`, "Correct the path, or make the file first.");
    }
    if (db && !(s.volumes ?? []).length && !(s.tmpfs ?? []).length) say("novolume", "info", name, `${name} has no named volume, so its data is lost with the container`, "Add one, unless that is meant.");
    if (s.image && !s.build && (!/[:@]/.test(s.image.split("/").at(-1)) || /:latest$/.test(s.image))) say("unpinned", "warn", name, `The image of ${name} (${line(s.image, 80)}) is not pinned`, "Name a version.");
    const own = s.network_mode === "host" ? null : Object.entries(s.environment ?? {}).find(([k, v]) => !FOR_BROWSERS.test(k) && /(:\/\/|@)(localhost|127\.0\.0\.1)[:/]/.test(String(v)))?.[0];
    if (own) say("localhost", "warn", name, `${own} of ${name} points to localhost, which inside a container is the container itself`, "Use the name of the other service, or host.docker.internal for a program on this computer.");
  }
  const rank = { bad: 0, warn: 1, info: 2 };
  return { findings: out.sort((a, b) => rank[a.level] - rank[b.level]), ...o };
}
export async function compose(given) {
  const file = findCompose(given), base = ["compose", "-f", file, "--project-directory", path.dirname(file)], text = fs.readFileSync(file, "utf8");
  const r = await docker([...base, "config", "--format", "json"], { timeout: 30000, max: 2e7 });
  if (!r.ok) { if (r.missing) await must(["version"]); throw new Trouble("Docker can't read this compose file", line(r.err.trim().split("\n").at(-1), 300), 1); }
  const c = JSON.parse(r.out), result = check(c, { exists: fs.existsSync }), findings = result.findings;
  for (const s of readCompose(text).filter((x) => x.id === "secret")) findings.unshift({ id: "secret", level: "bad", service: null, what: `Line ${s.line}: ${s.what}`, fix: "Put it in .env (and .env in .gitignore) and write ${NAME} here, or use secrets:." });
  for (const v of new Set([...r.err.matchAll(/The \\?"(\w+)\\?" variable is not set/g)].map((m) => m[1]))) findings.push({ id: "unset", level: "warn", service: null, what: `The variable ${v} is not set, so it is empty`, fix: `Set it in .env next to the file, or write \${${v}:?needed} so that it can't be forgotten.` });
  // What runs now, against what the file says now
  const ps = await docker(["ps", "-a", "--filter", `label=com.docker.compose.project=${c.name}`, "--format", '{"service":{{json (.Label "com.docker.compose.service")}},"hash":{{json (.Label "com.docker.compose.config-hash")}},"state":{{json .State}},"status":{{json .Status}},"name":{{json .Names}},"dir":{{json (.Label "com.docker.compose.project.working_dir")}}}']);
  const live = rows(ps.out), hashes = Object.fromEntries((await docker([...base, "config", "--hash", "*"])).out.trim().split("\n").map((l) => l.trim().split(/\s+/))), changed = [];
  for (const n of Object.keys(c.services ?? {})) { const x = live.find((l) => l.service === n); if (!x) { if (live.length) changed.push(`${n} is in the file but was never started`); } else if (hashes[n] && x.hash !== hashes[n]) changed.push(`${n} runs with other settings than the file has now`); }
  for (const l of live) if (!c.services?.[l.service]) changed.push(`${line(l.service, 60)} still exists but is no longer in the file`);
  for (const [n, s] of Object.entries(c.services ?? {})) if (!live.some((l) => l.service === n && l.state === "running")) for (const p of (s.ports ?? []).filter((x) => x.published && /^\d+$/.test(x.published) && (x.protocol ?? "tcp") === "tcp").slice(0, 6)) { const who = await holder(Number(p.published)); if (who) findings.unshift({ id: "portbusy", level: "bad", service: n, what: `Port ${p.published} for ${n} is taken by ${who.kind === "container" ? "the container " : ""}${who.name}${who.pid ? ` (process ${who.pid})` : ""}`, fix: "Choose another port, or ask the user whether that may stop." }); }
  const services = Object.entries(c.services ?? {}).map(([n, s]) => ({ name: n, image: line(s.image ?? "built here", 100), ports: (s.ports ?? []).map((p) => `${p.host_ip ? `${p.host_ip}:` : ""}${p.published || "any"} to ${p.target}`), after: Object.entries(s.depends_on ?? {}).map(([d, h]) => `${d} (${{ service_healthy: "healthy", service_completed_successfully: "finished" }[h.condition] ?? "started"})`), health: !!s.healthcheck && !s.healthcheck.disable, secrets: Object.keys(s.environment ?? {}).length, state: line(live.find((l) => l.service === n)?.status ?? "", 60) }));
  return { file, name: c.name, services, waves: result.waves, circle: result.circle, findings, changed, running: live.filter((l) => l.state === "running").length };
}
