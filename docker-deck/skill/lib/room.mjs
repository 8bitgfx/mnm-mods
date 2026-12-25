// What takes room in Docker, and what of it is safe to remove. The judging is pure; volumes are never called safe.
import { bytes, docker, must } from "./docker.mjs";
import { line } from "./mask.mjs";
import { mine } from "./own.mjs";

export const DAY = 864e5;
/** The clean-up the button runs too: old builds without a name, the user's too, and old cache. An old build doesn't come back, so the button asks first. */
export const TIDY = [["image", "prune", "-f"], ["builder", "prune", "-f", "--filter", "until=168h"]];

/** d: `docker system df -v` as one object. It calls an image fetched by its digest nameless too, so what is really a leftover (loose) and the names come from Docker's own list. */
export function judgeRoom(d, { now = 0, ours = [], loose = new Set(), names = new Map() } = {}) {
  const images = d.Images ?? [], tag = (i) => (i.Repository !== "<none>" ? `${i.Repository}:${i.Tag}` : names.get(i.ID) ?? ""), when = (t) => Date.parse(String(t).replace(/ [A-Z]{2,5}$/, "").replace(/^(\S+) (\S+) ([+-]\d{2})(\d{2})$/, "$1T$2$3:$4")) || 0;
  const dangling = images.filter((i) => loose.has(i.ID) && Number(i.Containers) === 0), unused = images.filter((i) => !loose.has(i.ID) && Number(i.Containers) === 0), used = images.filter((i) => Number(i.Containers) !== 0);
  const cache = d.BuildCache ?? [], old = cache.filter((c) => String(c.InUse) !== "true" && String(c.Shared) !== "true" && now - when(c.LastUsedAt || c.CreatedAt) > 7 * DAY), stopped = (d.Containers ?? []).filter((c) => ["exited", "dead", "created"].includes(c.State));
  const sum = (l, f) => l.reduce((a, x) => a + bytes(x[f]), 0), mount = (v) => Number(v.Links) > 0;
  const volumes = (d.Volumes ?? []).map((v) => ({ name: line(v.Name, 80), bytes: bytes(v.Size), used: mount(v), named: !/^[0-9a-f]{64}$/.test(v.Name) })).sort((a, b) => b.bytes - a.bytes);
  const part = (id, what, n, b, verdict, why, command = "") => ({ id, what, count: n, bytes: b, verdict, why, command });
  return { volumes, parts: [
    part("dangling", "Images without a name", dangling.length, sum(dangling, "UniqueSize"), "safe", "Older builds that lost their name to a newer one; no container uses them. They don't come back", "docker image prune"),
    part("oldcache", "Build cache not used for a week", old.length, sum(old, "Size"), "safe", "Docker makes it again; the next build is slower once", "docker builder prune --filter until=168h"),
    part("mnm", "MnM sandboxes and services past their time", ours.length, 0, "safe", "MnM made them to be thrown away", "deck.mjs clean"),
    part("cache", "Newer build cache", cache.length - old.length, Math.max(0, sum(cache, "Size") - sum(old, "Size")), "ask", "It keeps today's builds quick"),
    part("stopped", "Stopped containers", stopped.length, sum(stopped, "Size"), "ask", "What was written inside them is lost, logs too", "docker rm <name>"),
    part("unused", "Images no container uses", unused.length, sum(unused, "UniqueSize"), "ask", "One from a registry can be fetched again; one built here only if its Dockerfile is still there", "docker rmi <image>"),
    part("used", "Images in use", used.length, sum(used, "UniqueSize"), "keep", "Containers need them"),
    part("volumes", "Volumes", volumes.length, volumes.reduce((a, v) => a + v.bytes, 0), "never", "Databases and other data live there. Nobody can get it back. Only the user can say that one may go"),
  ], images: images.map((i) => ({ name: line(tag(i) || "(no name)", 80), bytes: bytes(i.Size), own: bytes(i.UniqueSize), used: Number(i.Containers) !== 0 })).sort((a, b) => b.own - a.own).slice(0, 12) };
}
export async function room() {
  const r = await must(["system", "df", "-v", "--format", "{{json .}}"], { timeout: 45000, max: 3e7 }), now = Date.now(), ours = (await mine()).filter((c) => c.expires * 1000 < now);
  const loose = new Set((await must(["images", "-q", "--no-trunc", "--filter", "dangling=true"])).out.split("\n").filter(Boolean)), names = new Map((await must(["images", "--no-trunc", "--format", "{{.ID}} {{.Repository}}"])).out.split("\n").map((l) => l.trim().split(" ")).filter((x) => x[1] && x[1] !== "<none>"));
  return judgeRoom(JSON.parse(r.out), { now, ours, loose, names });
}
/** Runs the safe clean-up. more: extra filters, which the tests use to stay with their own things. */
export async function tidy(more = (process.env.MNM_DECK_TIDY_ONLY ?? "").split(",").filter(Boolean)) {
  let freed = 0; const trouble = [];
  for (const t of TIDY) { if (more.length && t[0] === "builder") continue; const r = await docker([...t, ...more.flatMap((f) => ["--filter", f])], { timeout: 50000 }); if (!r.ok) trouble.push(r.late ? `${t[0]} clean-up took too long` : line(r.err)); freed += bytes(/Total(?: reclaimed space)?:\s*(.+)/.exec(r.out)?.[1]); }
  return { freed, trouble };
}
