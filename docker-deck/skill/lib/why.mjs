// Collects the facts about one container and lets diagnose.mjs judge. Reads only, and never the values of environment variables: they are not even asked for.
import fs from "node:fs";
import { diagnose } from "./diagnose.mjs";
import { docker, must, start, Trouble } from "./docker.mjs";
import { line, lines } from "./mask.mjs";
import { holder, listeners } from "./ports.mjs";

const FORMAT = '{"name":{{json .Name}},"state":{{json .State}},"restarts":{{json .RestartCount}},"path":{{json .Path}},"args":{{json .Args}},"host":{{json .HostConfig}},"mounts":{{json .Mounts}},"net":{{json .NetworkSettings.Ports}},"image":{{json .Image}},"exposed":{{json (index .Config "ExposedPorts")}},"check":{{json (index .Config "Healthcheck")}},"ref":{{json (index .Config "Image")}}}';
// .Config is a struct for containers in some versions and a map in others.
const PLAIN = FORMAT.replace('(index .Config "ExposedPorts")', ".Config.ExposedPorts").replace('(index .Config "Healthcheck")', ".Config.Healthcheck").replace('(index .Config "Image")', ".Config.Image");

/** The start of a file inside a container, also of one that is stopped: docker cp gives it as a tar. */
function peek(name, file) {
  return new Promise((done) => {
    const child = start(["cp", "-L", `${name}:${file}`, "-"]), parts = [];
    let got = 0, err = "";
    const clock = setTimeout(() => child.kill("SIGKILL"), 8000);
    child.stdout.on("data", (d) => { parts.push(d); got += d.length; if (got > 4096) child.kill("SIGKILL"); });
    child.stderr.on("data", (d) => { err += d; });
    child.on("error", () => done(null));
    child.on("close", () => { clearTimeout(clock); const b = Buffer.concat(parts); done(b.length < 513 ? (/no such|could not find|not found/i.test(err) ? { path: file, found: false } : null) : look(file, b)); });
  });
}
/** b: a tar, of which only the first file counts. */
export function look(file, b) {
  let at = 0;
  while (/[xgL]/.test(String.fromCharCode(b[at + 156])) && at + 1024 < b.length) at += 512 + Math.ceil(parseInt(b.toString("latin1", at + 124, at + 136), 8) / 512) * 512;
  if (b[at + 156] === 53) return { path: file, found: true, folder: true };
  const body = b.subarray(at + 512), first = body.toString("latin1", 0, 200).split("\n")[0], script = first.startsWith("#!");
  return { path: file, found: true, shebang: script ? line(first.replace(/\r$/, ""), 80) : null, crlf: script && first.endsWith("\r") };
}
/** The path as this computer knows it. Docker Desktop shows its own side of it. */
const here = (p) => { const m = /^\/(?:run\/desktop\/mnt\/host|host_mnt|mnt\/host)\/([a-z])(\/.*)?$/i.exec(p); return m && process.platform === "win32" ? `${m[1].toUpperCase()}:${m[2] ?? "/"}` : p; };

/** Both streams of the log as one, in the order of their times. */
const inOrder = (...texts) => texts.flatMap((t) => t.split("\n")).filter(Boolean).map((l) => /^(\d{4}-\S+) ?(.*)$/s.exec(l) ?? [l, "", l]).sort((a, b) => (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0)).map((m) => m[2]).join("\n");

export async function facts(name, { exec = true, now = Date.now() } = {}) {
  if (!/^[a-zA-Z0-9][\w.-]*$/.test(name ?? "")) throw new Trouble("Say which container: its name or id", "docker ps -a shows them", 2);
  let r = await docker(["container", "inspect", name, "--format", PLAIN]);
  if (!r.ok && /template/i.test(r.err)) r = await docker(["container", "inspect", name, "--format", FORMAT]);
  if (!r.ok) { if (/no such container/i.test(r.err)) throw new Trouble(`There is no container called ${name}`, "docker ps -a shows them all", 2); await must(["container", "inspect", name, "--format", FORMAT]); }
  const c = JSON.parse(r.out), s = c.state, h = c.host, running = s.Status === "running";
  const since = Date.parse(s.StartedAt);
  const [logs, image, server] = await Promise.all([docker(["logs", "--timestamps", "--tail", "200", name], { timeout: 10000, max: 60000 }), docker(["image", "inspect", c.image, "--format", "{{.Architecture}}"]), docker(["version", "--format", "{{.Server.Arch}}"])]);
  const wanted = Object.entries(h.PortBindings ?? {}).flatMap(([k, v]) => (v ?? []).map((b) => ({ inside: parseInt(k, 10), proto: k.split("/")[1], host: Number(b.HostPort) || 0, ip: b.HostIp ?? "" })));
  const live = Object.entries(c.net ?? {}).flatMap(([k, v]) => (v ?? []).map((b) => ({ inside: parseInt(k, 10), proto: k.split("/")[1], host: Number(b.HostPort), ip: b.HostIp })));
  const ports = (live.length ? live : wanted).filter((p, i, a) => a.findIndex((x) => x.host === p.host && x.proto === p.proto) === i);
  const holders = [];
  if (s.Status === "created" || /port|address already/i.test(s.Error)) for (const p of wanted.filter((x) => x.host && x.proto === "tcp").slice(0, 8)) { const who = await holder(p.host, c.name.slice(1)); if (who) holders.push({ port: p.host, inside: p.inside, ...who }); }
  let inside = null;
  if (running && exec && ports.length) { const t = await docker(["exec", name, "cat", "/proc/net/tcp", "/proc/net/tcp6"], { timeout: 6000 }); if (/local_address/.test(t.out)) inside = listeners(t.out); }
  // The script that starts it: the command itself, or what a shell is given.
  let entry = null;
  if (!running && (s.ExitCode || s.Error)) {
    const shell = /(^|\/)(sh|bash|ash|dash|env|tini|dumb-init)$/.test(c.path), file = [shell ? (c.args ?? []).find((a) => a.startsWith("/")) : c.path, /exec "?(\/[^\s":]+)"?: no such/.exec(logs.out + logs.err)?.[1]].find((x) => x?.startsWith("/"));
    if (file && !file.includes("\n")) entry = await peek(name, file);
  }
  const mounts = (c.mounts ?? []).slice(0, 30).map((m) => {
    const o = { type: m.Type, source: line(here(m.Source ?? ""), 200), target: line(m.Destination, 120), exists: null, empty: false };
    // Only where the path is one of this computer, not of Docker's own Linux.
    if (m.Type === "bind" && (process.platform !== "win32" || /^[A-Z]:/i.test(here(m.Source)))) try { const st = fs.statSync(here(m.Source)); o.exists = true; o.empty = st.isDirectory() && !fs.readdirSync(here(m.Source)).length; } catch (e) { o.exists = e.code === "ENOENT" ? false : null; }
    return o;
  });
  return {
    name: line(c.name.slice(1), 100), image: line(c.ref ?? "", 120), state: s.Status, exitCode: s.ExitCode, error: line(s.Error, 400), oom: !!s.OOMKilled, restarts: c.restarts ?? 0, policy: h.RestartPolicy?.Name || "no",
    upMs: running && since > 0 ? now - since : 0, path: line(c.path, 100), command: line([c.path, ...(c.args ?? [])].join(" "), 200), memory: h.Memory || 0, network: h.NetworkMode, ports, exposed: Object.keys(c.exposed ?? {}),
    health: s.Health?.Status ?? "none", failing: s.Health?.FailingStreak ?? 0, healthTest: line((c.check?.Test ?? []).slice(1).join(" "), 200), healthLog: (s.Health?.Log ?? []).slice(-3).map((l) => ({ exit: l.ExitCode, output: line(l.Output, 240) })),
    imageArch: image.ok ? image.out.trim() : null, hostArch: server.ok ? server.out.trim() : null, mounts, holders, listeners: inside, entry, log: lines(inOrder(logs.out, logs.err), 120, 240),
  };
}
export async function why(name, options) { const f = await facts(name, options); return { facts: f, ...diagnose(f) }; }
