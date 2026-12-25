// What the end of a log says about a job. No clock and no files of its own, so it can be tested.
const MINUTE = 60000, HOUR = 60 * MINUTE, DAY = 24 * HOUR;
const SETTLED = 2 * MINUTE; // a job that ended a moment ago may still be marked done
const POINTS = 120, SHOWN = 60, JOBS = 20;

const NUM = "[-+]?(?:\\d+\\.?\\d*|\\.\\d+)(?:e[-+]?\\d+)?", OTHER = "(?<![a-z_/])(?<!\\b(?:eval|evaluation|val|valid|validation|test)\\s+)";
const EPOCH = new RegExp(`${OTHER}epoch["']?\\s*[:=#]?\\s*\\[?\\s*(\\d+(?:\\.\\d+)?)(?:\\s*(?:/|of)\\s*(\\d+))?`, "i");
const STEP = new RegExp(`${OTHER}(?:global[_ ]?|train(?:ing)?[_ /]?)?(?:step|iter|iteration)["']?\\s*[:=#]?\\s*\\[?\\s*(\\d+)(?![\\d.]*\\d|\\s*(?:s|ms|it)\\b)(?:\\s*(?:/|of)\\s*(\\d+))?`, "i");
const TOTAL = /["']?\b(?:total|max)_steps["']?\s*[:=]\s*(\d+)/i;
const LOSS = new RegExp(`${OTHER}(?:(?:train(?:ing)?|avg|average|mean|total)[_ /]?)?loss["']?(\\s*[:=]\\s*|\\s+)(?:tensor\\()?["']?([-+]?(?:nan|inf(?:inity)?)\\b|${NUM})`, "i");
const BAR = /^(.*?)\d+%\|[^|]*\|\s*(\d+)\/(\d+)\s*\[/; // tqdm
const KERAS = /^\s*(\d+)\/(\d+)\s+[[━]/, SHARE = /\[\s*(\d+)\/\s*(\d+)\s*\(\s*\d+(?:\.\d+)?%\)\]/; // "450/1000 [====>", "[640/60000 (1%)]"
const SIDE = /\b(?:eval\w*|valid\w*|val|test\w*|predict\w*|sampl\w*|download\w*|load\w*|fetch\w*|map|filter|token\w*|sav\w*|generat\w*|cach\w*)\b/i; // bars that aren't the training
const TRACE = /\bTraceback \(most recent call last\):/, MEMORY = /CUDA out of memory|\b(?:cuda\.)?OutOfMemoryError\b/;
const END = /\b(?:training|job|run|fine-?tuning) (?:is |was |has )?(?:now )?(?:complete|completed|finished|done)\b/i, DONE = /^\W*(?:all )?(?:done|finished|completed?)\W*$/i;

/** One plain line of text that came from a log. */
export const plain = (text, most) => String(text ?? "").replace(/[\p{Cc}\p{Cf}\u2028\u2029\s]+/gu, " ").trim().slice(0, most);
export const span = (ms) => { const m = ms / MINUTE, h = m / 60, say = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`; return m < 59.5 ? say(Math.max(1, Math.round(m)), "minute") : h < 47.5 ? say(Math.round(h), "hour") : say(Math.round(h / 24), "day"); };
const number = (text) => (/nan/i.test(text) ? NaN : /inf/i.test(text) ? (text.startsWith("-") ? -Infinity : Infinity) : Number(text));

/** Reads the end of a log. `cut`: it doesn't start at the start of the file. */
export function parse(text, { cut = false, total = null } = {}) {
  const raw = text.replace(/\0/g, "").replace(/\x1b\[[\d;?]*[A-Za-z]/g, "").split(/[\r\n]+/); // \0: PowerShell writes UTF-16
  if (cut && raw.length > 1) raw.shift();
  if (raw.length > 1 && !/[\]}]\s*$/.test(raw.at(-1))) raw.pop(); // maybe half a line; a finished one leaves "" here
  const lines = raw.filter((l) => l.trim()).map((l) => l.slice(0, 2000));
  const steps = [], losses = [], marks = [];
  let epoch = null, trouble = null, end = null;
  lines.forEach((line, at) => {
    const bar = BAR.exec(line), side = bar && SIDE.test(bar[1]);
    if (side) return;
    const e = EPOCH.exec(line), l = LOSS.exec(line);
    const own = bar && /\bepochs?\W*$/i.test(bar[1]); // the bar counts epochs
    const s = own ? null : bar ? [0, bar[2], bar[3]] : STEP.exec(line) ?? KERAS.exec(line) ?? SHARE.exec(line);
    if (own) epoch = { n: Number(bar[2]), total: Number(bar[3]), at };
    else if (e) epoch = { n: Number(e[1]), total: e[2] ? Number(e[2]) : null, at };
    if (s) steps.push({ n: Number(s[1]), total: Number(s[2] ?? TOTAL.exec(line)?.[1] ?? 0) || null, at });
    // "loss nan" in a sentence is no number that was measured.
    if (l && (Number.isFinite(number(l[2])) || /[:=]/.test(l[1]) || s || e)) losses.push(number(l[2]));
    if (own || e || s) marks.push({ at, key: `${own ? bar[2] : e?.[1]}/${s?.[1]}` });
    if (TRACE.test(line)) trouble = { kind: "crash", at };
    else if (MEMORY.test(line)) trouble = { kind: "memory", at };
    else if ((END.test(line) && !e) || (DONE.test(line) && marks.length)) end = at;
  });
  // The training is the biggest count: a bar over a small test set in between is not.
  const alone = Math.max(0, ...steps.filter((s) => !s.total).map((s) => s.n)), right = steps.filter((s) => s.total === total);
  const counts = steps.filter((s) => !s.total || s.total >= alone), most = Math.max(0, ...counts.map((s) => s.total ?? 0)) || null;
  const mine = total && right.length ? right : total && steps.some((s) => !s.total) ? steps.filter((s) => !s.total) : counts.filter((s) => s.total === most);
  const step = mine.at(-1) ?? null, before = mine.findLast((s) => s.n < step.n);
  return {
    epoch, losses, end: end !== null && end >= (marks.at(-1)?.at ?? 0), last: plain(lines.at(-1), 160),
    step: step && { n: step.n, total: step.total, sure: !total || !step.total || step.total === total, gap: before ? step.n - before.n : 0, inEpoch: epoch !== null && epoch.total === null && epoch.at === step.at && !!step.total },
    // `after`: how much new progress there was since. A bar prints itself once more when a program crashes.
    trouble: trouble && { ...trouble, after: new Set(marks.filter((m) => m.at > trouble.at && !marks.some((b) => b.at < trouble.at && b.key === m.key)).map((m) => m.key)).size, ended: end !== null && end > trouble.at },
  };
}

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

/**
 * `job`: { name, total, quiet, added, done }. `log`: { text, cut, changed, size }, or null when there is none. `alive`: null when nobody gave a process.
 * `known`: what this returned as `known` last time. `drop`: it is old enough to be forgotten.
 */
export function judge({ job, log, alive = null, known, now }) {
  const k = { points: [], ...known }, quiet = (job.quiet ?? 15) * MINUTE;
  // Some systems are late with a file's time, so a new size counts too.
  if (log && known && log.size !== k.size) k.grew = now;
  // After sleep, or when MnM was closed, a job gets its quiet time anew.
  if (known && now - k.looked > 5 * MINUTE) k.awake = now;
  k.looked = now; k.size = log?.size;
  const changed = Math.min(now, Math.max(log?.changed ?? 0, k.grew ?? 0, job.added)), silent = now - changed, waited = now - Math.max(changed, k.awake ?? 0);

  const saw = parse(log?.text ?? "", { cut: log?.cut, total: job.total ?? null });
  if (saw.step?.sure) k.sure = true;
  if (saw.step && (saw.step.sure || !k.sure)) k.step = saw.step;
  if (saw.epoch) k.epoch = saw.epoch;
  const [older, newest] = [saw.losses.at(-2), saw.losses.at(-1)], loss = saw.losses.findLast(Number.isFinite) ?? k.loss ?? null, v = share(k, job.total, k);
  k.loss = loss;
  const step = k.step, most = job.total ?? step?.total ?? null, p = { t: changed, v, n: step?.n ?? k.epoch?.n ?? null, loss }, z = k.points.at(-1);
  if (log && (v !== null || loss !== null) && (!z || z.v !== p.v || z.n !== p.n || z.loss !== p.loss)) k.points = [...k.points, p];
  if (k.points.length > POINTS) k.points = k.points.filter((_, i, all) => i % 2 === 0 || i === all.length - 1);

  const gone = alive === false && silent >= SETTLED, last = v !== null && (v >= 1 || (step && most && v === step.n / most && step.n >= most - 1));
  const nearly = v !== null && step && most && v === step.n / most && step.gap <= most / 10 && step.n + step.gap >= most; // it only prints every so many steps
  const finished = (saw.end && silent >= SETTLED) || (gone && (last || nearly)) || (last && waited >= quiet);
  const survived = saw.trouble && (saw.trouble.ended || saw.trouble.after >= (alive ? 1 : 3));
  const where = [k.epoch?.total ? `epoch ${k.epoch.n} of ${k.epoch.total}` : !most && k.epoch ? `epoch ${k.epoch.n}` : "", step ? `step ${step.n}${most ? ` of ${most}` : ""}` : ""].filter(Boolean).join(", "), at = where && `, at ${where}`;
  const eta = left(k.points, now), name = plain(job.name, 40) || "A job";

  const say = (level, state, text) => ({
    known: k, drop: now - job.added > 14 * DAY || (job.done && now - job.done > 2 * DAY) || (state === "finished" && silent > 2 * DAY),
    level, text: `${name}: ${text}`,
    data: { name, level, state, text, where, share: job.done || state === "finished" ? 1 : v, loss, last: level === "ok" ? "" : saw.last, losses: thin(k.points.map((x) => x.loss).filter((x) => x !== null)) },
  });
  if (job.done) return say("ok", "done", "done");
  if (saw.trouble && !survived) return say("bad", "failed", `${saw.trouble.kind === "memory" ? "the GPU ran out of memory" : "it crashed with a Python error"}${at}`);
  if (saw.losses.length && !Number.isFinite(newest) && !Number.isFinite(older ?? NaN)) return say("bad", "failed", `the loss is ${Number.isNaN(newest) ? "nan" : "infinite"}${at}`);
  if (finished) return say("ok", "finished", "finished");
  if (gone) return say(most || k.epoch?.total ? "bad" : "warn", "dead", `its process is gone${at || ", and the log doesn't say it finished"}`);
  if (waited >= quiet) return say("warn", "stuck", log ? `nothing new in its log for ${span(silent)}${at}` : "its log file isn't there");
  return say("ok", "running", [where || (log ? "running, no steps in its log yet" : "waiting for its log"), loss === null ? "" : `loss ${Number(loss.toPrecision(3))}`, eta === null ? "" : `about ${span(eta)} left`].filter(Boolean).join(", "));
}
const thin = (all) => { const by = Math.ceil(all.length / SHOWN) || 1; return all.filter((_, i) => (all.length - 1 - i) % by === 0).map((x) => Number(x.toPrecision(4))); };

/** All jobs in one status, the worst first. */
export function together(jobs) {
  const RANK = { bad: 0, warn: 1 }, rank = (j) => RANK[j.level] ?? (j.data.state === "running" ? 2 : 3), all = [...jobs].sort((a, b) => rank(a) - rank(b));
  if (!all.length) return { level: "ok", text: "No long jobs to watch.", data: { jobs: [], more: 0 } };
  const sick = all.filter((j) => j.level !== "ok").length, more = sick ? sick - 1 : all.length - 1;
  const rest = !more ? "" : sick ? ` ${more} more ${more === 1 ? "has" : "have"} trouble.` : ` ${more} more ${more === 1 ? "is" : "are"} fine.`;
  return { level: all[0].level, text: `${all[0].text}.${rest}`, data: { jobs: all.slice(0, JOBS).map((j) => j.data), more: Math.max(0, all.length - JOBS) } };
}
