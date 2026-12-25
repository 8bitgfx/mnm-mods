// Puts everything together for the screen and for `status`: jobs, GPU, leases, experiments, sweeps, cloud.
import { thinPairs, together } from "./jobjudge.mjs";
import * as L from "./ledger.mjs";
import { at, list, plain, read, round } from "./store.mjs";

/** The experiments for the leaderboard, judged against their baseline where they name one. Pure. */
export function experimentRows(all, most = 40) {
  const by = new Map(all.map((x) => [x.id, x]));
  return L.board(all.slice(0, 200)).slice(0, most).map(({ x, ...f }) => {
    const base = x.baseline && by.get(x.baseline), c = base && L.good(base).length && L.good(x).length ? L.against(base, x, { all }) : null;
    return { id: x.id, name: plain(x.name, 50), project: plain(x.project, 40), hypothesis: plain(x.hypothesis || x.change, 160), metric: plain(x.metric, 30), goal: x.goal, n: f.seeds, values: L.good(x).slice(0, 12).map((r) => round(r.value, 5)), mean: round(f.mean, 5), lo: round(f.lo, 5), hi: round(f.hi, 5), failed: f.failed, hours: round(f.hours, 3), usd: f.usd ? round(f.usd, 3) : null,
      verdict: x.verdict, note: plain(x.note, 120), baseline: base ? plain(base.name, 50) : null, isBase: all.some((o) => o.baseline === x.id), against: c && { verdict: c.verdict, effect: round(c.effect, 3), lo: round(c.lo, 3), hi: round(c.hi, 3), need: c.need ?? null }, at: x.at };
  });
}

export function sweepRows(dir = at("sweeps"), now = Date.now()) {
  return list(dir).map((name) => read(`${dir}/${name}/state.json`)).filter((s) => typeof s?.name === "string").sort((a, b) => (b.updated ?? 0) - (a.updated ?? 0)).slice(0, 5).map((s) => sweepRow(s, now));
}
export const sweepRow = (s, now) => ({ name: plain(s.name, 40), metric: plain(s.metric, 30), goal: s.goal, phase: ["searching", "confirming"].includes(s.phase) && now - s.updated > 5 * 60000 ? "stopped" : plain(s.phase, 20), done: s.done, pruned: s.pruned, failed: s.failed, max: s.max, hours: round(s.hours, 3), maxHours: s.maxHours, usd: round(s.usd, 3), maxUsd: s.maxUsd ?? null,
  best: round(s.best, 5), params: plain(Object.entries(s.params ?? {}).map(([k, v]) => `${k} ${typeof v === "number" ? Number(v.toPrecision(3)) : v}`).join(", "), 200), trials: thinPairs((s.trials ?? []).filter((t) => Number.isFinite(t[1])), 80), importance: Object.entries(s.importance ?? {}).slice(0, 6).map(([k, v]) => [plain(k, 24), round(v, 2)]), confirmed: s.confirmed ? { mean: round(s.confirmed.mean, 5), lo: round(s.confirmed.lo, 5), hi: round(s.confirmed.hi, 5), n: s.confirmed.n, verdict: plain(s.confirmed.verdict, 20), text: plain(s.confirmed.text, 200) } : null });

const LEVEL = { bad: 0, warn: 1, ok: 2 };
/** One status from the parts. The worst comes first in words; every part keeps its own place in `data`. */
export function status({ jobs = [], gpu = null, leases = null, rows = [], sweeps = [], cloud = {}, awake = null }) {
  const j = together(jobs), said = [];
  if (jobs.length) said.push([j.level, j.text]);
  if (gpu && gpu.level !== "ok") said.push([gpu.level, `${gpu.text}.`]);
  for (const c of [cloud.money, cloud.runpod, cloud.colab]) if (c && c.level !== "ok") said.push([c.level, c.text]);
  if (awake?.level && awake.level !== "ok") said.push([awake.level, awake.text]);
  said.sort((a, b) => LEVEL[a[0]] - LEVEL[b[0]]);
  if (!said.length) said.push(["ok", [gpu ? gpu.text : "No NVIDIA GPU here", cloud.runpod?.data?.count ? cloud.runpod.text : "", rows.length ? `${rows.length} experiments in the ledger` : "No jobs yet"].filter(Boolean).join(". ")]);
  const data = { jobs: j.data.jobs, more: j.data.more, gpus: gpu?.data?.gpus ?? [], gpuNote: gpu ? "" : "No NVIDIA GPU here", leases: leases?.held ?? [], queue: leases?.queue ?? [], rooms: leases?.rooms ?? [], experiments: rows, sweeps, runpod: cloud.runpod ?? null, colab: cloud.colab ?? null, money: cloud.money ?? null, awake };
  return { level: said[0][0], text: plain(said[0][1] + (said.length > 1 && said[1][0] !== "ok" ? ` Also: ${said[1][1]}` : ""), 200), data: small(data) };
}
/** MnM takes 50 KB. Curves lose points first, then the lists their ends. */
export function small(data, most = 30000) {
  const size = () => Buffer.byteLength(JSON.stringify(data));
  for (const points of [40, 24, 12]) {
    if (size() <= most) return data;
    for (const j of data.jobs) { j.curve = thinPairs(j.curve, points); j.vals = thinPairs(j.vals, points); j.losses = j.losses.slice(-points); }
    for (const g of data.gpus) g.history = g.history.filter((_, i, a) => (a.length - 1 - i) % 2 === 0);
  }
  while (size() > most && data.experiments.length > 10) data.experiments = data.experiments.slice(0, -5);
  while (size() > most && data.jobs.length > 3) { data.jobs = data.jobs.slice(0, -1); data.more++; }
  return data;
}
