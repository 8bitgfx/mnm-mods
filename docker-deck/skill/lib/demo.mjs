// Made-up data that shows what the dashboard can do. While it is on, nothing real is shown with it; it ends by itself after two hours.
import fs from "node:fs";
import path from "node:path";
import { folder, load, save } from "./store.mjs";

export const LASTS = 2 * 36e5;
export const demoOn = (now) => { const at = load("demo.json")?.at; return typeof at === "number" && now - at < LASTS && now >= at - 6e4; };
export const setDemo = (on, now) => { if (on) save("demo.json", { at: now }); else fs.rmSync(path.join(folder(), "demo.json"), { force: true }); };
/** The same shape as skill/lib/look.mjs gives, and the memory of an hour. */
export function demoLook(now) {
  const ago = (ms) => new Date(now - ms).toISOString(), M = 6e4, H = 36e5, MB = 1024 ** 2;
  const c = (project, name, image, more = {}) => ({ ps: { name, image, project, state: "running", health: "", ports: "", deck: "", kind: "", expires: "", what: "", ...more.ps }, look: { name, restarts: 0, oom: false, code: 0, started: ago(5 * H), finished: ago(5 * H), memory: 0, failing: 0, ...more.look }, use: more.use });
  const list = [
    c("webshop", "webshop-api-1", "webshop-api:1.8", { ps: { ports: "127.0.0.1:8000->8000/tcp", health: "healthy" }, look: { memory: 512 * MB }, use: [42, 301] }),
    c("webshop", "webshop-db-1", "postgres:18.7", { ps: { health: "healthy", ports: "127.0.0.1:5432->5432/tcp" }, use: [8, 188] }),
    c("webshop", "webshop-worker-1", "webshop-api:1.8", { look: { restarts: 14, started: ago(20e3), memory: 256 * MB }, use: [96, 120] }),
    c("webshop", "webshop-search-1", "search:9.2", { look: { memory: 1024 * MB }, use: [31, 1006] }),
    c("photos", "photos-web-1", "nginx:1.29-alpine", { ps: { ports: "0.0.0.0:8080->80/tcp", health: "unhealthy" }, look: { failing: 6 }, use: [0, 12] }),
    c("photos", "photos-redis-1", "redis:8.4-alpine", { use: [1, 9] }),
    c("", "old-experiment", "python:3.13-slim", { ps: { state: "exited" }, look: { finished: ago(9 * 24 * H) } }),
    c("webshop", "mnm-postgres-4f1a2c", "postgres:18.7-alpine", { ps: { ports: "127.0.0.1:55012->5432/tcp", deck: "mnm-postgres-4f1a2c", kind: "service", what: "postgres", expires: String((now + 2.6 * H) / 1000) }, use: [2, 41] }),
    c("webshop", "mnm-lab-09be77", "python:3.14-slim", { ps: { deck: "mnm-lab-09be77", kind: "lab", what: "pytest -x tests", expires: String((now + 7 * M) / 1000) }, use: [99, 160] }),
  ];
  const wave = (i, k) => Math.sin(i / (3 + (k % 4))) * 0.18 + Math.sin(i / 1.7 + k) * 0.08, hist = {};
  list.forEach((x, k) => { if (x.use && x.ps.kind !== "lab") hist[x.ps.name] = Array.from({ length: 59 }, (_, i) => [now - (59 - i) * M, Math.max(0, Math.round(x.use[0] * (1 + wave(i, k)))), Math.round(x.use[1] * (k === 3 ? 0.45 + (0.53 * i) / 59 : 1 + wave(i, k) / 6))]); });
  return { seen: { ps: list.map((x) => x.ps), look: list.map((x) => x.look), stats: list.filter((x) => x.use).map((x) => ({ Name: x.ps.name, CPUPerc: `${x.use[0]}%`, MemUsage: `${x.use[1]}MB / 16GB` })), total: 16e9, cpus: 8, disk: { found: true, bytes: 74e9, free: 118e9, total: 931e9, drive: "C:" }, df: { images: { bytes: 41e9, count: 23, active: 6 }, containers: { bytes: 0.6e9, count: 9, active: 8 }, volumes: { bytes: 9.4e9, count: 7, active: 3 }, cache: { bytes: 18e9, count: 212, active: 0 } },
    notes: [{ at: now - 3 * H, what: "build", name: "webshop/Dockerfile", code: 0, ms: 81000, bytes: 1.21e9, before: null }, { at: now - 2 * H, what: "build", name: "webshop/Dockerfile", code: 0, ms: 34000, bytes: 0.198e9, before: 1.21e9 }, { at: now - 70 * M, what: "repro", command: "python -m pytest -q", code: 1, ms: 61000, table: [["3.10", 0], ["3.11", 1], ["3.12", 1], ["3.13", 1], ["3.14", 1]].map(([v, ok]) => ({ image: `python:${v}-slim`, result: ok ? "passed" : "failed", seconds: 9 })) }, { at: now - 25 * M, what: "lab", command: "npm test", code: 0, ms: 14200 }, { at: now - 12 * M, what: "lab", command: "python train.py --quick", code: 137, ms: 48000, oom: true }] }, memory: { hist, back: { "webshop-worker-1": [[now - 8 * M, 6]] }, hot: { "webshop-search-1": 4 } } };
}
