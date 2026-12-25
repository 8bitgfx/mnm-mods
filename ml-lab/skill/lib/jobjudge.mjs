// What the end of a log says about a job. No clock and no files of its own, so it can be tested.
import { health } from "./curves.mjs";
import { parse } from "./lognumbers.mjs";
import { plain, round } from "./store.mjs";
export { parse };

const MINUTE = 60000, HOUR = 60 * MINUTE, DAY = 24 * HOUR;
const SETTLED = 2 * MINUTE; // a job that ended a moment ago may still be marked done
const POINTS = 120, SHOWN = 60, JOBS = 20, CURVE = 400;

export const span = (ms) => { const m = ms / MINUTE, h = m / 60, say = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`; return m < 59.5 ? say(Math.max(1, Math.round(m)), "minute") : h < 47.5 ? say(Math.round(h), "hour") : say(Math.round(h / 24), "day"); };

/** How far it is, 0 to 1, or null. Learns whether steps start again with each epoch. */
function share({ epoch, step }, total, k) {
  if (epoch?.n === 0) k.zero = true;
  const most = total ?? step?.total;
  if (!step || !most) return !step && epoch?.total ? Math.min(1, epoch.n / epoch.total) : null;
  const s = Math.min(1, step.n / most), E = epoch?.total;
  if (total && (!step.total || step.total === total)) return s;
  if (step.inEpoch) return null;
  if (!E || E === 1) return s;
  if (s < (epoch.n - 1) / E - 0.02 || s > (epoch.n + 1) / E + 0.02) k.perEpoch = true;
  return k.perEpoch ? Math.min(1, Math.max(0, (epoch.n - (k.zero ? 0 : 1) + s) / E)) : epoch.n > 1 ? s : null;
}

function left(points, now) {
  const run = points.filter((p) => p.v !== null), z = run.at(-1);
  let i = run.length - 1;
  while (i > 0 && run[i - 1].v <= run[i].v) i--;
  const same = run.slice(i), a = same.findLast((p) => z.t - p.t >= HOUR / 2) ?? same[0];
  if (same.length < 3 || z.t - a.t < 2 * MINUTE || z.v <= a.v) return null;
  return Math.max(0, ((1 - z.v) * (z.t - a.t)) / (z.v - a.v) - (now - z.t));
}

/** Adds what is new in a log's points to a curve that is kept over many looks. Thins it evenly, so windows of points stay windows of time. */
function grow(old, found, at) {
  const c = { gap: 0, pts: [], ...old }, xs = found.map((p) => [at(p), round(p.y, 5) ?? p.y]).filter(([x, y]) => x !== null && Number.isFinite(y));
  if (c.pts.length && xs.length && xs.at(-1)[0] < c.pts.at(-1)[0]) { c.pts = []; c.gap = 0; } // the job began again in the same log
  for (const p of xs) if (!c.pts.length || (p[0] > c.pts.at(-1)[0] && p[0] - c.pts.at(-1)[0] >= c.gap * 0.999)) c.pts.push(p);
  while (c.pts.length > CURVE) { c.pts = c.pts.filter((_, i) => i % 2 === 0); c.gap = Math.max(c.gap * 2, (c.pts.at(-1)[0] - c.pts[0][0]) / (c.pts.length - 1)); }
  return c;
}

/**
 * `job`: { name, total, quiet, added, done, exit, stopped, ckptEvery, host }. `log`: { text, cut, changed, size }, or null when there is none. `alive`: null when nobody gave a process.
 * `ckpt`: { at } the newest checkpoint, or null when nobody said where they are. `known`: what this returned as `known` last time. `drop`: it is old enough to be forgotten.
 */
export function judge({ job, log, alive = null, ckpt = null, known, now }) {
  const k = { points: [], ...known }, quiet = (job.quiet ?? 15) * MINUTE, ended = Number.isInteger(job.exit);
  // Some systems are late with a file's time, so a new size counts too.
  if (log && known && log.size !== k.size) k.grew = now;
  // After sleep, or when MnM was closed, a job gets its quiet time anew.
  if (known && now - k.looked > 5 * MINUTE) k.awake = now;
  k.looked = now; k.size = log?.size;
  const changed = Math.min(now, Math.max(log?.changed ?? 0, k.grew ?? 0, job.added)), silent = now - changed, waited = now - Math.max(changed, k.awake ?? 0);

  const saw = parse(log?.text ?? "", { cut: log?.cut, total: job.total ?? null, done: ended });
  if (saw.step?.sure) k.sure = true;
  if (saw.step && (saw.step.sure || !k.sure)) k.step = saw.step;
  if (saw.epoch) k.epoch = saw.epoch;
  const [older, newest] = [saw.losses.at(-2), saw.losses.at(-1)], loss = saw.losses.findLast(Number.isFinite) ?? k.loss ?? null, val = saw.vals.findLast((p) => Number.isFinite(p.y))?.y ?? k.val ?? null, v = share(k, job.total, k);
  k.loss = loss; k.val = val;
  const step = k.step, most = job.total ?? step?.total ?? null, p = { t: changed, v, n: step?.n ?? k.epoch?.n ?? null, loss }, z = k.points.at(-1);
  if (log && (v !== null || loss !== null) && (!z || z.v !== p.v || z.n !== p.n || z.loss !== p.loss)) k.points = [...k.points, p];
  if (k.points.length > POINTS) k.points = k.points.filter((_, i, all) => i % 2 === 0 || i === all.length - 1);

  // One number along the bottom: steps when there are any, else epochs, else simply the order of the looks.
  const numbered = saw.curve.some((c) => c.s !== null) || k.bySteps, each = k.perEpoch || step?.inEpoch;
  if (saw.curve.some((c) => c.s !== null)) k.bySteps = true;
  const x = (c) => (c.e === undefined || (c.s === null && c.e === null) ? null : !numbered ? c.e : each && c.e !== null && most ? round((c.e - (k.zero ? 0 : 1)) * most + (c.s ?? most), 9) : c.s);
  if (saw.curve.some((c) => x(c) !== null)) k.curve = grow(k.curve, saw.curve, x);
  else if (loss !== null && loss !== k.curve?.pts.at(-1)?.[1]) { k.count = (k.count ?? 0) + 1; k.curve = grow(k.curve, [{ y: loss }], () => k.count); }
  // A validation line often names only its epoch, or nothing: then it belongs to the training's place at that moment.
  const vx = (c) => x(c) ?? (c.s === null && numbered && !each ? k.curve?.pts.at(-1)?.[0] ?? null : null);
  if (saw.vals.length) k.vals = grow(k.vals, saw.vals.every((c) => x(c) === null) ? saw.vals.slice(-1) : saw.vals, vx);

  const gone = alive === false && silent >= SETTLED, last = v !== null && (v >= 1 || (step && most && v === step.n / most && step.n >= most - 1));
  const nearly = v !== null && step && most && v === step.n / most && step.gap <= most / 10 && step.n + step.gap >= most; // it only prints every so many steps
  const finished = job.exit === 0 || (saw.end && silent >= SETTLED) || (gone && (last || nearly)) || (last && waited >= quiet);
  const survived = saw.trouble && (saw.trouble.ended || saw.trouble.after >= (alive ? 1 : 3));
  const where = [k.epoch?.total ? `epoch ${k.epoch.n} of ${k.epoch.total}` : !most && k.epoch ? `epoch ${k.epoch.n}` : "", step ? `step ${step.n}${most ? ` of ${most}` : ""}` : ""].filter(Boolean).join(", "), at = where && `, at ${where}`;
  const eta = left(k.points, now), name = plain(job.name, 40) || "A job";
  const speeds = k.points.slice(1).flatMap((q, i) => { const o = k.points[i], d = q.v !== null && o.v !== null ? q.v - o.v : q.n - o.n; return q.t > o.t && d > 0 ? [d / (q.t - o.t)] : []; });
  const notes = health({ curve: k.curve?.pts, vals: k.vals?.pts, speeds });
  const age = ckpt ? now - Math.max(ckpt.at ?? 0, job.added) : null;
  if (ckpt && job.ckptEvery && age > 2.5 * job.ckptEvery * MINUTE) notes.push({ id: "checkpoint", level: "warn", text: `${ckpt.at ? "no new checkpoint" : "no checkpoint at all"} for ${span(age)}, and one was due every ${span(job.ckptEvery * MINUTE)}` });

  const say = (level, state, text) => {
    const live = state === "running";
    return {
      known: k, drop: now - job.added > 14 * DAY || (job.done && now - job.done > 2 * DAY) || (state === "finished" && silent > 2 * DAY),
      level, text: `${name}: ${text}`,
      data: { name, level, state, text, where, share: job.done || state === "finished" ? 1 : v, loss, last: level === "ok" ? "" : saw.last, losses: thin((k.curve?.pts ?? []).map((q) => q[1])),
        val, eta: live && eta !== null ? Math.round(eta / MINUTE) : null, curve: thinPairs(k.curve?.pts), vals: thinPairs(k.vals?.pts), notes: live || state === "stuck" ? notes : notes.filter((q) => q.id === "overfitting"), error: state === "failed" ? saw.error : null,
        ckptAge: ckpt?.at ? Math.round((now - ckpt.at) / MINUTE) : null },
    };
  };
  if (job.stopped) return say("ok", "stopped", `stopped on request${at}`);
  if (job.done && !job.exit) return say("ok", "done", "done");
  const why = saw.error?.error ? `: ${saw.error.error.slice(0, 90)}${saw.error.where ? ` (${saw.error.where})` : ""}` : "";
  if (saw.trouble && !survived && job.exit !== 0) return say("bad", "failed", `${saw.trouble.kind === "memory" ? "the GPU ran out of memory" : "it crashed with a Python error"}${at}${why}`);
  if (saw.losses.length && !Number.isFinite(newest) && !Number.isFinite(older ?? NaN)) return say("bad", "failed", `the loss is ${Number.isNaN(newest) ? "nan" : "infinite"}${at}`);
  if (job.exit) return say("bad", "failed", `it ended with exit code ${job.exit}${at}`);
  if (finished) return say("ok", "finished", "finished");
  if (gone) return say(most || k.epoch?.total ? "bad" : "warn", "dead", `its process is gone${at || ", and the log doesn't say it finished"}`);
  if (job.waiting) return say("ok", "waiting", "waiting for room on the GPU");
  if (waited >= quiet) return say("warn", "stuck", log ? `nothing new in its log for ${span(silent)}${at}` : job.host ? `can't read its log on ${plain(job.host, 40)}` : "its log file isn't there");
  const worry = notes.find((q) => q.level !== "ok");
  if (worry) return say("warn", "running", `${worry.text}${at}`);
  return say("ok", "running", [where || (log ? "running, no steps in its log yet" : "waiting for its log"), loss === null ? "" : `loss ${Number(loss.toPrecision(3))}`, eta === null ? "" : `about ${span(eta)} left`].filter(Boolean).join(", "));
}
const every = (all, most) => { const by = Math.ceil(all.length / most) || 1; return all.filter((_, i) => (all.length - 1 - i) % by === 0); };
const thin = (all) => every(all, SHOWN).map((x) => Number(x.toPrecision(4)));
export const thinPairs = (all = [], most = SHOWN) => every(all, most).map(([a, b]) => [Number(a.toPrecision(6)), Number(b.toPrecision(4))]);

/** All jobs in one status, the worst first. */
export function together(jobs) {
  const RANK = { bad: 0, warn: 1 }, rank = (j) => RANK[j.level] ?? (["running", "waiting"].includes(j.data.state) ? 2 : 3), all = [...jobs].sort((a, b) => rank(a) - rank(b));
  if (!all.length) return { level: "ok", text: "No long jobs to watch.", data: { jobs: [], more: 0 } };
  const sick = all.filter((j) => j.level !== "ok").length, more = sick ? sick - 1 : all.length - 1;
  const rest = !more ? "" : sick ? ` ${more} more ${more === 1 ? "has" : "have"} trouble.` : ` ${more} more ${more === 1 ? "is" : "are"} fine.`;
  return { level: all[0].level, text: `${all[0].text}.${rest}`, data: { jobs: all.slice(0, JOBS).map((j) => j.data), more: Math.max(0, all.length - JOBS) } };
}
