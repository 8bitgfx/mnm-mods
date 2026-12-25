// One look at all containers for the watch: names, state, health, use, and what room could be freed. Reads no environment, no logs and no commands.
import { bytes, docker, engineOff, rows } from "./docker.mjs";
import { diskImage } from "./doctor.mjs";
import { room } from "./room.mjs";

const L = (n) => `{{json (.Label "${n}")}}`;
const PS = `{"name":{{json .Names}},"image":{{json .Image}},"state":{{json .State}},"status":{{json .Status}},"ports":{{json .Ports}},"project":${L("com.docker.compose.project")},"deck":${L("mnm.deck.id")},"kind":${L("mnm.deck.kind")},"expires":${L("mnm.deck.expires")},"what":${L("mnm.deck.what")},"mnmProject":${L("mnm.deck.project")}}`;
const ONE = '{"name":{{json .Name}},"restarts":{{json .RestartCount}},"oom":{{json .State.OOMKilled}},"code":{{json .State.ExitCode}},"started":{{json .State.StartedAt}},"finished":{{json .State.FinishedAt}},"memory":{{json .HostConfig.Memory}},"failing":{{if .State.Health}}{{json .State.Health.FailingStreak}}{{else}}0{{end}}}';

/** null and why, or everything judge.mjs needs. old: {at, value} of the room, which is only asked for now and then. */
export async function look(old, now) {
  const ps = await docker(["ps", "-a", "--format", PS], { timeout: 12000 });
  if (!ps.ok) return { off: ps.missing ? "missing" : ps.late ? "silent" : engineOff(ps) ? "off" : null, error: ps.err };
  const list = rows(ps.out).map((p) => ({ ...p, project: p.project || p.mnmProject, health: /\((healthy|unhealthy|health: starting)\)/.exec(p.status)?.[1].replace("health: ", "") ?? "" })), some = list.slice(0, 150), on = some.filter((p) => p.state === "running").map((p) => p.name);
  const due = !old || now - old.at > 15 * 6e4;
  const [stats, one, info, parts] = await Promise.all([
    on.length ? docker(["stats", "--no-stream", "--format", '{"Name":{{json .Name}},"CPUPerc":{{json .CPUPerc}},"MemUsage":{{json .MemUsage}}}', ...on], { timeout: 20000 }) : { out: "" },
    // One that is removed at this moment fails the command, but the others are printed.
    some.length ? docker(["container", "inspect", "--format", ONE, ...some.map((p) => p.name)], { timeout: 15000 }) : { out: "" },
    docker(["info", "--format", '{"total":{{json .MemTotal}},"cpus":{{json .NCPU}}}'], { timeout: 10000 }),
    due ? room().then((r) => r.parts, () => null) : null,
  ]);
  const sum = (verdict) => parts.filter((p) => p.verdict === verdict).reduce((n, p) => n + p.bytes, 0), left = parts ? { at: now, value: { safe: sum("safe"), ask: sum("ask") } } : old;
  let i = {}; try { i = JSON.parse(info.out); } catch { /* goes without */ }
  return { seen: { ps: list, stats: rows(stats.out), look: rows(one.out), disk: diskImage(), room: left?.value ?? null, total: i.total ?? 0, cpus: i.cpus ?? 0 }, room: left };
}
