// Prints a status line exactly as watch.mjs would, made up: node tests/example.mjs [trouble|well|one|many|dirty|empty|off]. For pictures and tests; the mod itself never runs it.
import { pathToFileURL } from "node:url";
import { asleep, explain, judge } from "../judge.mjs";

const M = 6e4, H = 36e5, MB = 1024 ** 2;
const CAUSES = { "webshop-worker-1": [90, "The image lacks something the program needs: stripe"], "photos-web-1": [72, "Nothing listens on port 80 inside, though it has been up for 5 hours"] };

/** What skill/lib/look.mjs would see, and an hour of memory. */
export function seenExample(scene, now) {
  const ago = (ms) => new Date(now - ms).toISOString();
  const c = (project, name, image, more = {}) => ({ ps: { name, image, project, state: "running", status: "", health: "", ports: "", deck: "", kind: "", expires: "", what: "", ...more.ps }, look: { name: `/${name}`, restarts: 0, oom: false, code: 0, started: ago(5 * H), finished: ago(5 * H), memory: 0, failing: 0, ...more.look }, use: more.use });
  const off = (project, name, image, days) => c(project, name, image, { ps: { state: "exited" }, look: { finished: ago(days * 24 * H) } });
  const own = (name, kind, what, project, left, use, ports = "") => c(project, name, "x", { ps: { deck: name, kind, what, ports, expires: String((now + left) / 1000) }, use });
  const well = scene !== "trouble", web = [
    c("webshop", "webshop-api-1", "webshop-api:1.8", { ps: { ports: "127.0.0.1:8000->8000/tcp", health: "healthy" }, look: { memory: 512 * MB }, use: [42, 301] }),
    c("webshop", "webshop-db-1", "postgres:18.7", { ps: { health: "healthy", ports: "127.0.0.1:5432->5432/tcp" }, use: [8, 488] }),
    c("webshop", "webshop-worker-1", "webshop-api:1.8", { look: well ? { memory: 256 * MB } : { restarts: 14, started: ago(20e3), memory: 256 * MB }, use: [well ? 12 : 96, 120] }),
    c("webshop", "webshop-search-1", "search:9.2", { look: { memory: 1024 * MB }, use: [31, well ? 540 : 1006] }),
    off("webshop", "webshop-migrate-1", "webshop-api:1.8", 1),
    c("photos", "photos-web-1", "nginx:1.29-alpine", { ps: { ports: "0.0.0.0:8080->80/tcp", health: well ? "healthy" : "unhealthy" }, look: { failing: well ? 0 : 6 }, use: [0, 12] }),
    c("photos", "photos-redis-1", "redis:8.4-alpine", { use: [1, 90] }),
    off("", "old-experiment", "python:3.13-slim", 9),
  ];
  const many = () => ["billing", "webshop", "photos", "monitoring", "a-project-with-a-very-long-name-indeed", "mail", ""].flatMap((p, k) => Array.from({ length: [14, 11, 9, 8, 7, 6, 5][k] }, (_, i) => (i % 5 === 4 ? off(p, `${p || "loose"}-job-${i}-1`, "job:1", i) : c(p, `${p || "loose"}-service-${i}-1`, "service:1", { look: k === 1 && i === 2 ? { restarts: 40, started: ago(9e3) } : k === 0 && i === 3 ? { oom: true } : {}, use: [(i * 13) % 100, 30 + ((i * 97 + k * 41) % 260)] }))));
  const dirty = () => [c("x".repeat(70), "y".repeat(90), "registry.example.com/team/".repeat(4), { ps: { health: "unhealthy", ports: Array.from({ length: 9 }, (_, i) => `0.0.0.0:${8000 + i}->80${i}/tcp`).join(", ") }, look: { failing: 123456, restarts: 98765, memory: 9e12 }, use: [12800, 5e6] }), c("", "no-numbers", "", {}), c("", "made", "a", { ps: { state: "created" }, look: { finished: "0001-01-01T00:00:00Z" } }), c("", "paused", "a", { ps: { state: "paused" } })];
  const list = scene === "empty" ? [] : [...(scene === "one" ? [web[1]] : scene === "many" ? many() : scene === "dirty" ? dirty() : web),
    ...(scene === "one" ? [] : [own("mnm-postgres-4f1a2c", "service", "postgres", "webshop", 2.6 * H, [2, 41], "127.0.0.1:55012->5432/tcp"), own("mnm-lab-09be77", "lab", "pytest -x tests", "webshop", 7 * M, [99, 160])])];
  const wave = (i, k) => Math.sin(i / (3 + (k % 4))) * 0.18 + Math.sin(i / 1.7 + k) * 0.08, hist = {};
  if (scene !== "many") list.forEach((x, k) => { if (x.use) hist[x.ps.name] = Array.from({ length: 59 }, (_, i) => [now - (59 - i) * M, Math.max(0, Math.round(x.use[0] * (1 + wave(i, k)))), Math.round(x.use[1] * (x.ps.name.includes("search") ? 0.45 + (0.53 * i) / 59 : 1 + wave(i, k) / 6))]); });
  return {
    seen: { ps: list.map((x) => x.ps), look: list.map((x) => x.look), stats: list.filter((x) => x.use).map((x) => ({ Name: x.ps.name, CPUPerc: `${x.use[0]}%`, MemUsage: `${x.use[1]}MiB / 16GiB` })), total: 16e9, cpus: 8, disk: { found: true, bytes: 74e9, free: 118e9, total: 931e9, drive: "C:" }, room: { safe: scene === "one" ? 3e8 : 18.2e9, ask: 23e9 } },
    memory: { hist, back: { "webshop-worker-1": [[now - 8 * M, 6]], "webshop-service-2-1": [[now - 8 * M, 6]] }, hot: { "webshop-search-1": 4 } },
  };
}
export async function example(scene = "trouble", now = Date.now()) {
  if (scene === "off") return asleep("off");
  const { status } = judge({ ...seenExample(scene, now), now });
  await explain(status.data.problems, {}, now, async (name) => ({ findings: CAUSES[name] ? [{ sure: CAUSES[name][0], cause: CAUSES[name][1] }] : [] }));
  return status;
}
if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) console.log(JSON.stringify(await example(process.argv[2])));
