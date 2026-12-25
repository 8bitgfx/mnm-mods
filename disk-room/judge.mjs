// What the numbers mean. No clock and no files of its own, so it can be tested.
export const GB = 1024 ** 3, HOUR = 3600000;
const DAY = 24 * HOUR, LOW = 30 * GB, SHARE = 0.05, EMPTY = 5 * GB, SOON = 3 * DAY, WORTH = 14 * DAY; // a disk that is full in 3 days is worth a warning, in 14 a mention

export const size = (b) => (b >= 1000 * GB ? `${(b / GB / 1024).toFixed(1)} TB` : b >= 10 * GB ? `${Math.floor(b / GB)} GB` : b >= GB ? `${(Math.floor(b / GB * 10) / 10).toFixed(1)} GB` : `${Math.floor(b / 1024 ** 2)} MB`);
const span = (ms) => (ms < 1.5 * HOUR ? "an hour" : ms < 2 * DAY ? `${Math.round(ms / HOUR)} hours` : `${Math.round(ms / DAY)} days`);

/** The samples to keep: those of the last day, at least 5 minutes apart. */
export function remember(old, sample) {
  const kept = old.filter((s) => s.at <= sample.at && s.at > sample.at - DAY);
  return kept.length && sample.at - kept.at(-1).at < 5 * 60000 ? kept : [...kept, sample].slice(-300);
}

/** In how many ms the disk is full, or null. Needs 6 hours of samples, and a loss in both halves of them: one big download is no trend. */
export function fullIn(history, { at, free }) {
  const first = history[0];
  if (history.length < 12 || at - first.at < 6 * HOUR) return null;
  const middle = (first.at + at) / 2, mid = history.reduce((a, b) => (Math.abs(b.at - middle) < Math.abs(a.at - middle) ? b : a));
  if (Math.abs(mid.at - middle) > (at - first.at) / 4) return null; // the computer was off for most of it
  const pace = Math.min((first.free - mid.free) / (mid.at - first.at), (mid.free - free) / (at - mid.at));
  return pace > 0 && free / pace <= WORTH ? free / pace : null;
}

const RANK = { ok: 0, warn: 1, bad: 2 };
/** `disks`: [{ name, free, total, history }], the home's first. `caches`: [{ name, bytes, done, free }]. Returns the status. */
export function judge({ disks, caches, now }) {
  const seen = disks.map(({ name, free, total, history }) => {
    const full = fullIn(history, { at: now, free });
    return { name, free, total, full, level: free < EMPTY ? "bad" : free < Math.min(LOW, total * SHARE) || (full !== null && full < SOON) ? "warn" : "ok" };
  });
  const list = caches.filter((c) => c.bytes >= 1024 ** 2).sort((a, b) => b.bytes - a.bytes), sum = list.reduce((n, c) => n + c.bytes, 0), done = caches.every((c) => c.done);
  const worst = [...seen].sort((a, b) => RANK[b.level] - RANK[a.level] || (a.full ?? Infinity) - (b.full ?? Infinity))[0];
  const pace = worst.full === null ? "" : ` At this pace it is full in about ${span(worst.full)}.`;
  const room = worst.level === "ok" && !pace ? `${seen.slice(0, 3).map((d) => `${size(d.free)} free on ${d.name}`).join(", ")}.` : `${worst.level === "ok" ? "" : "Only "}${size(worst.free)} free on ${worst.name}.${pace}`;
  return { level: worst.level, text: `${room}${sum ? ` Caches take ${done ? "" : "at least "}${size(sum)}.` : ""}`, data: { disks: seen, caches: list, sum, done } };
}
