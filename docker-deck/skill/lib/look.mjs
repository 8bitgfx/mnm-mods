// One look at all containers for the watch: names, state, health, use. Reads no environment, no logs and no commands.
import { bytes, docker, engineOff, rows } from "./docker.mjs";
import { diskImage } from "./doctor.mjs";
import { notes } from "./store.mjs";

const L = (n) => `{{json (.Label "${n}")}}`;
const PS = `{"name":{{json .Names}},"image":{{json .Image}},"state":{{json .State}},"status":{{json .Status}},"ports":{{json .Ports}},"project":${L("com.docker.compose.project")},"deck":${L("mnm.deck.id")},"kind":${L("mnm.deck.kind")},"expires":${L("mnm.deck.expires")},"what":${L("mnm.deck.what")},"mnmProject":${L("mnm.deck.project")}}`;
const ONE = '{"name":{{json .Name}},"restarts":{{json .RestartCount}},"oom":{{json .State.OOMKilled}},"code":{{json .State.ExitCode}},"started":{{json .State.StartedAt}},"finished":{{json .State.FinishedAt}},"memory":{{json .HostConfig.Memory}},"failing":{{if .State.Health}}{{json .State.Health.FailingStreak}}{{else}}0{{end}}}';

/** null and why, or everything judge.mjs needs. old: {at, value} of the disk sums, which are only asked for now and then. */
export async function look(old, now) {
  const ps = await docker(["ps", "-a", "--format", PS], { timeout: 12000 });
  if (!ps.ok) return { off: ps.missing ? "missing" : ps.late ? "silent" : engineOff(ps) ? "off" : null, error: ps.err };
  const list = rows(ps.out).map((p) => ({ ...p, project: p.project || p.mnmProject, health: /\((healthy|unhealthy|health: starting)\)/.exec(p.status)?.[1].replace("health: ", "") ?? "" })), some = list.slice(0, 150), on = some.filter((p) => p.state === "running").map((p) => p.name);
  const due = !old || now - old.at > 15 * 6e4;
  const [stats, one, info, df] = await Promise.all([
    on.length ? docker(["stats", "--no-stream", "--format", '{"Name":{{json .Name}},"CPUPerc":{{json .CPUPerc}},"MemUsage":{{json .MemUsage}}}', ...on], { timeout: 20000 }) : { out: "" },
    // One that is removed at this moment fails the command, but the others are printed.
    some.length ? docker(["container", "inspect", "--format", ONE, ...some.map((p) => p.name)], { timeout: 15000 }) : { out: "" },
    docker(["info", "--format", '{"total":{{json .MemTotal}},"cpus":{{json .NCPU}}}'], { timeout: 10000 }),
    due ? docker(["system", "df", "--format", "{{json .}}"], { timeout: 30000 }) : null,
  ]);
  let disk = old?.value ?? null, at = old?.at ?? 0;
  if (df?.ok) { const r = Object.fromEntries(rows(df.out).map((x) => [x.Type, { bytes: bytes(x.Size), count: Number(x.TotalCount) || 0, active: Number(x.Active) || 0 }])); disk = { images: r.Images, containers: r.Containers, volumes: r["Local Volumes"], cache: r["Build Cache"] }; at = now; }
  let i = {}; try { i = JSON.parse(info.out); } catch { /* goes without */ }
  return { seen: { ps: list, stats: rows(stats.out), look: rows(one.out), disk: diskImage(), df: disk, total: i.total ?? 0, cpus: i.cpus ?? 0, notes: notes() }, df: { at, value: disk } };
}
