// Turns what Docker said into what the panel shows and whether to warn. Pure: no clock, no files, no Docker.
import { bytes, size } from "./skill/lib/docker.mjs";
import { line } from "./skill/lib/mask.mjs";
import { isOwn } from "./skill/lib/own.mjs";
import { published } from "./skill/lib/ports.mjs";

const ASK = { "Keeps crashing": (n) => `Why does the container ${n} keep crashing?`, "Out of memory": (n) => `Why did the container ${n} run out of memory?`, "Short of memory": (n) => `What ran out of memory in the container ${n}?`, Unhealthy: (n) => `Why is the container ${n} unhealthy?`, "Nearly out of memory": (n) => `Why does the container ${n} use so much memory?` };
/** The same after a name, for the line above the ship. */
const SHORT = { "Keeps crashing": "keeps crashing", "Out of memory": "ran out of memory", "Short of memory": "is short of memory", Unhealthy: "fails its health check", "Nearly out of memory": "is nearly out of memory" };
/** Ports of databases and queues: a browser has no use for them. */
const NOT_WEB = new Set([22, 1433, 1521, 3306, 5432, 5672, 6379, 9092, 11211, 27017]);
const MIN = 60e3, HOUR = 60 * MIN, KEEP = 60;
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
export const span = (ms) => (ms < 90e3 ? `${Math.max(0, Math.round(ms / 1000))} seconds` : ms < 90 * MIN ? plural(Math.round(ms / MIN), "minute") : ms < 48 * HOUR ? plural(Math.round(ms / HOUR), "hour") : plural(Math.round(ms / 864e5), "day"));
const worst = (list) => (list.includes("bad") ? "bad" : list.includes("warn") ? "warn" : "ok");

/** Docker is off: nothing is wrong with that, so it stays quiet. */
export const asleep = (why) => ({ level: "ok", text: why === "missing" ? "Docker isn't on this computer, so there is nothing to watch" : why === "silent" ? "Docker doesn't answer right now. It may be starting" : "Docker isn't running, so there is nothing to watch", data: { engine: "off" } });

/** seen: { ps, stats, look, disk: {free, total, bytes, drive}, df, runs, total }; memory: what the last call gave back. */
export function judge({ seen, memory = {}, now }) {
  const problems = [], stats = new Map(seen.stats.map((s) => [s.Name, s])), look = new Map(seen.look.map((l) => [l.name.replace(/^\//, ""), l])), next = { hist: {}, back: {}, hot: {}, oom: {} }, all = [], temporary = [];
  const say = (level, text, ask, more = {}) => problems.push({ level, text: line(text, 200), name: null, short: null, what: null, ...more, ask });
  let used = 0;
  for (const p of seen.ps) {
    const name = p.name, l = look.get(name) ?? {}, s = stats.get(name), own = isOwn(name, p.deck), running = p.state === "running", c = { name: line(name, 80), image: line(p.image, 80), state: p.state, health: running ? p.health || "none" : "none", level: "ok", note: "", restarts: l.restarts ?? 0, ports: published(p.ports).slice(0, 6).map((x) => ({ at: x.proto !== "tcp" ? `localhost:${x.host}/${x.proto}` : NOT_WEB.has(x.inside) ? `localhost:${x.host}` : `http://localhost:${x.host}`, inside: x.inside })) };
    const flag = (level, note, text, what) => { c.level = worst([c.level, level]); c.note ||= note; say(level, text, ASK[note](c.name), { name: c.name, short: SHORT[note], what }); };
    if (s) {
      c.cpu = Math.round(parseFloat(s.CPUPerc) || 0); c.mem = bytes(s.MemUsage?.split("/")[0]); used += c.mem;
      if (l.memory) { c.limit = l.memory; c.full = Math.round((c.mem / l.memory) * 100); }
      const h = [...(memory.hist?.[name] ?? []).filter((x) => now - x[0] < 3 * HOUR), [now, c.cpu, Math.round(c.mem / 1e6)]].slice(-KEEP);
      next.hist[name] = h;
      if (h.length > 1) c.hist = h.map((x) => [Math.round((now - x[0]) / MIN), x[1], x[2]]);
    }
    const up = running ? now - Date.parse(l.started) : 0, ended = running ? 0 : now - Date.parse(l.finished);
    if (running && up >= 0) c.up = span(up); else if (ended > 0 && ended < 3650 * 864e5) { c.ago = span(ended); c.code = l.code; }
    if (own && p.kind !== "service") { /* a sandbox tells its agent itself what went wrong */ }
    else {
      const back = [...(memory.back?.[name] ?? []).filter((x) => now - x[0] < 10 * MIN), [now, c.restarts]].slice(-12), more = c.restarts - back[0][1];
      next.back[name] = back;
      if ((p.state === "restarting" && c.restarts >= 2) || more >= 3 || (running && c.restarts >= 3 && up < 2 * MIN && more > 0)) flag("bad", "Keeps crashing", `${c.name} keeps crashing: Docker has restarted it ${plural(c.restarts, "time")}`, `Docker has restarted it ${plural(c.restarts, "time")}, and it stops again each time.`);
      else if (l.oom && !running && ended < HOUR) flag("bad", "Out of memory", `${c.name} was stopped because it ran out of memory ${span(ended)} ago`, `Its memory ran out ${span(ended)} ago, and that stopped it.`);
      else if (l.oom && running && now - (next.oom[name] = memory.oom?.[name] ?? now) < HOUR) flag("warn", "Short of memory", `Memory ran out in ${c.name}: a program inside was stopped, the container goes on`, "Its memory ran out, and a program inside was stopped. The container itself goes on."); // Docker keeps this mark as long as it runs, so it is said for an hour
      else if (running && p.health === "unhealthy") flag("warn", "Unhealthy", `${c.name} runs, but fails its own health check${l.failing ? ` (${l.failing} times in a row)` : ""}`, `It runs, but its own health check fails${l.failing > 1 ? `, ${l.failing} times in a row` : ""}.`);
      if (c.full >= 90) { next.hot[name] = (memory.hot?.[name] ?? 0) + 1; if (next.hot[name] >= 2) flag("warn", "Nearly out of memory", `${c.name} uses ${c.full}% of the memory it may have. At 100% it is stopped`, `It uses ${c.full}% of the memory it may have. At 100% it is stopped.`); } // one look can be a peak
    }
    if (own) { const left = Number(p.expires) * 1000 - now; temporary.push({ name: c.name, kind: p.kind === "service" ? "service" : p.kind === "repro" ? "version test" : "sandbox", what: line(p.what, 100), project: line(p.project, 60), left: left > 0 ? span(left) : null, state: p.state, port: c.ports[0]?.at.replace("http://", "") ?? null, mem: c.mem ?? 0 }); }
    all.push({ ...c, project: own ? null : line(p.project, 60) || "", own });
  }
  if (seen.total && used / seen.total > 0.9) say("warn", `The containers together use ${Math.round((used / seen.total) * 100)}% of the memory Docker has`, "Which containers use the most memory, and which can the user stop?");
  const d = seen.disk;
  if (d?.free != null && d.free < 10e9) say(d.free < 3e9 ? "bad" : "warn", `Only ${size(d.free)} free on ${d.drive}, where Docker keeps everything`, "What can safely be removed from Docker?");
  const groups = new Map();
  for (const c of all.filter((x) => !x.own)) { const k = c.project; delete c.project; delete c.own; groups.set(k, [...(groups.get(k) ?? []), c]); }
  const rank = (c) => ({ bad: 0, warn: 1, ok: 2 })[c.level] * 10 + (c.state === "running" ? 0 : 1), projects = [...groups].map(([name, items]) => ({ name, items: items.sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name)) })).sort((a, b) => rank(a.items[0]) - rank(b.items[0]) || (a.name === "") - (b.name === "") || a.name.localeCompare(b.name));
  const theirs = all.filter((c) => !temporary.some((t) => t.name === c.name)), on = theirs.filter((c) => c.state === "running").length, level = worst(problems.map((p) => p.level));
  problems.sort((a, b) => (a.level === "bad" ? 0 : 1) - (b.level === "bad" ? 0 : 1));
  const text = problems.length ? `${problems[0].text}${problems.length > 1 ? `, and ${plural(problems.length - 1, "more problem")}` : ""}` : `${on ? `${plural(on, "container")} ${on === 1 ? "runs" : "run"}, all well` : "No container runs"}${temporary.length ? `; ${plural(temporary.length, "MnM sandbox or service", "MnM sandboxes and services")} open` : ""}`;
  const data = { engine: "on", running: on, stopped: theirs.filter((c) => !["running", "restarting"].includes(c.state)).length, used, total: seen.total, cpus: seen.cpus, problems: problems.slice(0, 12), projects, temporary: temporary.slice(0, 20), disk: { free: d?.free ?? null, drive: d?.drive ?? null, takes: d?.bytes ?? null, ...(seen.room ?? { safe: null, ask: null }) } };
  return { status: { level, text: text.slice(0, 200), data: fit(data) }, memory: next };
}
/** Under 48 KB: first the lines over time get coarser, then stopped containers go. */
export function fit(data) {
  const big = () => Buffer.byteLength(JSON.stringify(data)) > 46000, items = data.projects.flatMap((p) => p.items);
  for (let step = 2; big() && step <= 8; step *= 2) for (const c of items) if (c.hist?.length > 8) c.hist = c.hist.filter((_, i, a) => i % 2 === 0 || i === a.length - 1);
  if (big()) for (const c of items) delete c.hist;
  while (big()) { const p = data.projects.findLast((x) => x.items.length); if (!p) break; p.items.pop(); data.more = (data.more ?? 0) + 1; }
  data.projects = data.projects.filter((p) => p.items.length);
  return data;
}
/** Adds to each container in trouble why it is so. why(name) looks for real; known: what the last looks found, which holds for ten minutes. */
export async function explain(problems, known = {}, now, why) {
  const next = {};
  let looks = 0;
  await Promise.all(problems.filter((p) => p.name).map(async (p) => {
    p.cause = p.sure = null;
    if (p.short === SHORT["Nearly out of memory"]) return; // what is wrong says it all
    let k = known[p.name];
    if (!k || k.short !== p.short || now - k.at > 10 * MIN) {
      if (looks++ >= 3) return; // the next look goes on
      const main = await why(p.name).then((r) => r.findings[0], () => null);
      k = { at: now, short: p.short, cause: main?.sure >= 60 ? line(main.cause, 220) : null, sure: main?.sure >= 85 };
    }
    next[p.name] = k; p.cause = k.cause; p.sure = k.sure;
  }));
  return next;
}
