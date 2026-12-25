// Who may use how much of the GPU. An agent reserves memory before it starts, so two can't both count on the same free 10 GB.
// It is an agreement between the agents that use this tool: a program that doesn't ask is only seen by the memory it takes.
import path from "node:path";
import { cards } from "./gpujudge.mjs";
import { locked } from "./lock.mjs";
import { askGpus } from "./smi.mjs";
import { alive, at, newId, plain, read, sleep, stop, write } from "./store.mjs";

export const MARGIN = 0.7; // GB left over: every CUDA process needs some for itself, and screens take more now and then
const MINUTE = 60000, file = () => at("leases.json"), lock = () => at("lock-leases");
const gb = (mib) => mib / 1024, one = (x) => Math.round(x * 10) / 10;

/** Leases and requests whose owner still lives. One with a process lives as long as any of its processes does, and never past its time. */
export const living = (all, now, isAlive = alive) => all.filter((l) => l.until > now && (!l.pids?.length || l.pids.some((p) => isAlive(p) !== false)));

/**
 * How much each card has to give. `cards`: [{ index, used, total }] in MiB. `outside`: per card the memory in use when nobody held a lease, in GB.
 * What leases may still take isn't in `used` yet, so free memory alone says too much.
 */
export function room(cards, leases, outside = {}) {
  return cards.map((c) => {
    const mine = leases.filter((l) => l.gpu === c.index), held = mine.reduce((n, l) => n + l.gb, 0), used = gb(c.used ?? 0), total = gb(c.total ?? 0);
    const other = mine.length ? Math.max(outside[c.index] ?? 0, used - held) : used;
    return { gpu: c.index, total, other, held, whole: mine.some((l) => l.whole), leases: mine.length, free: Math.max(0, total - other - held - MARGIN) };
  });
}

/** Whether `want` ({ gb | whole, gpu? }) fits now. `ahead`: requests that came before it and still wait; nobody passes them on their card. */
export function choose(want, rooms, ahead = []) {
  const wanted = rooms.filter((r) => want.gpu === undefined || r.gpu === want.gpu);
  if (!wanted.length) return { no: want.gpu === undefined ? "There is no NVIDIA GPU here" : `There is no GPU ${want.gpu}`, never: true };
  const most = Math.max(...wanted.map((r) => r.total - MARGIN));
  if (!want.whole && want.gb > most) return { no: `No card here has ${want.gb} GB: the most is ${one(most)} GB`, never: true };
  const queued = wanted.filter((r) => !ahead.some((a) => a.gpu === undefined || a.gpu === r.gpu));
  // A whole card may have a screen on it, but not somebody's model.
  const fits = queued.filter((r) => !r.whole && (want.whole ? !r.leases && r.other <= 0.35 * r.total : r.free >= want.gb)).sort((a, b) => a.free - b.free); // the fullest one that is enough, so a big job still finds room
  if (fits.length) return { gpu: fits[0].gpu, gb: want.whole ? one(fits[0].total - fits[0].other - MARGIN) : want.gb };
  if (!queued.length) return { no: `${ahead.length} ${ahead.length === 1 ? "request waits" : "requests wait"} in front of this one` };
  const best = queued.sort((a, b) => b.free - a.free)[0];
  return { no: best.whole ? `GPU ${best.gpu} is reserved as a whole` : want.whole ? `GPU ${best.gpu} has ${one(best.held)} GB reserved and ${one(best.other)} GB in use by others` : `GPU ${best.gpu} has ${one(best.free)} GB to give: ${one(best.held)} GB are reserved and ${one(best.other)} GB in use by others` };
}

const load = (now) => { const s = read(file(), {}); return { outside: s.outside ?? {}, held: living(s.held ?? [], now), queue: living(s.queue ?? [], now) }; };
async function look() { const said = await askGpus(); return said ? cards(said.gpus) .map((c) => ({ ...c, index: Number(c.index) })) : []; }
/** Remembers what others use while no lease is out: later that can't be told apart any more. */
function learn(s, seen) { for (const c of seen) if (!s.held.some((l) => l.gpu === c.index)) s.outside[c.index] = gb(c.used ?? 0); }

/** Everything as it is now: { held, queue, rooms }. */
export async function state(seen) {
  const now = Date.now(), all = seen ?? await look();
  return locked(lock(), () => { const s = load(now); learn(s, all); write(file(), s); return { ...s, rooms: room(all, s.held, s.outside) }; });
}
/**
 * Reserves. `want`: { gb } or { whole: true }, and maybe gpu. `who`: a name the user understands. `pids`: whoever they belong to; when all are gone the lease ends.
 * `minutes`: how long it holds at most. `wait`: minutes to queue for it. Returns the lease; throws with the reason when it can't be had.
 */
export async function take({ want, who, pids = [], minutes = 30, wait = 0, onWait }) {
  const id = newId("l"), end = Date.now() + wait * MINUTE, asked = Date.now();
  for (let told = false; ; ) {
    const seen = await look(), now = Date.now();
    const got = await locked(lock(), () => {
      const s = load(now);
      learn(s, seen);
      const me = s.queue.findIndex((q) => q.id === id), ahead = me < 0 ? s.queue : s.queue.slice(0, me), found = choose(want, room(seen, s.held, s.outside), ahead);
      s.queue = s.queue.filter((q) => q.id !== id || (!found.never && found.gpu === undefined));
      let lease = null;
      if (found.gpu !== undefined) s.held.push(lease = { id, gpu: found.gpu, gb: found.gb, ...(want.whole && { whole: true }), who: plain(who, 60) || "somebody", pids, since: now, until: now + minutes * MINUTE });
      else if (!found.never && now < end) {
        const mine = { id, ...want, who: plain(who, 60) || "somebody", pids: [process.pid], since: asked, until: end + MINUTE };
        if (me < 0) s.queue.push(mine);
      } else s.queue = s.queue.filter((q) => q.id !== id);
      write(file(), s);
      return lease ?? found;
    });
    if (got.id) return got;
    if (got.never || Date.now() >= end) stop(`${got.no}${wait && !got.never ? `. Still so after ${wait} minutes` : ""}`);
    if (!told) { onWait?.(got.no); told = true; }
    await sleep(Math.min(3000, Math.max(50, end - Date.now())));
  }
}
const change = (id, work) => locked(lock(), () => { const s = load(Date.now()), l = s.held.find((x) => x.id === id); const r = l ? work(l, s) : null; if (l) write(file(), s); return r; });
/** Keeps a lease alive, and may hand it to other processes. False when it is gone. */
export const renew = (id, minutes = 30, pids) => change(id, (l) => { l.until = Date.now() + minutes * MINUTE; if (pids) l.pids = pids; return true; }).then(Boolean);
export const release = (id) => change(id, (l, s) => { s.held = s.held.filter((x) => x !== l); return true; }).then(Boolean);
