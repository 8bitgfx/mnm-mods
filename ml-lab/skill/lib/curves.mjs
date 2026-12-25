// What the shape of a training says: diverging, flat, overfitting, slower. Medians of windows, so noise alone sets nothing off. No clock and no files.
const sorted = (a) => [...a].sort((x, y) => x - y);
export const median = (a) => { const s = sorted(a), m = s.length >> 1; return !s.length ? NaN : s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
/** Noise from one point to the next as a standard deviation. 1.4826 turns a MAD into one, the root of 2 undoes the difference. */
export function noiseOf(y) {
  const d = y.slice(1).map((v, i) => v - y[i]), m = median(d);
  return d.length < 4 ? 0 : (1.4826 * median(d.map((v) => Math.abs(v - m)))) / Math.SQRT2;
}
const windows = (y, size) => { const out = []; for (let i = 0; i + size <= y.length; i++) out.push(median(y.slice(i, i + size))); return out; };

/** `curve` and `vals`: [[x, y], ...]. Returns [{ id, level, text }]. */
export function health({ curve = [], vals = [], speeds = [] }) {
  const notes = [], y = curve.map((p) => p[1]).filter(Number.isFinite), n = y.length;
  let diverging = false;
  if (n >= 15) {
    const size = 5, all = windows(y, size), now = all.at(-1), best = Math.min(...all), sd = noiseOf(y), range = Math.max(...all.slice(0, 3)) - best;
    // Well above its own best, by more than the noise and by a good part of all it had learned, and not just one spike.
    const up = now - best, floor = Math.max(5 * sd, 0.3 * range, 0.5 * Math.abs(best));
    const lately = all.slice(-size);
    if (up > floor && lately.every((v) => v - best > floor * 0.6)) { diverging = true; notes.push({ id: "diverging", level: "warn", text: `the loss climbs again: ${say(best)} at its best, ${say(now)} now` }); }
  }
  if (!diverging && n >= 30) {
    const part = y.slice(-Math.floor(n * 0.4)), third = Math.floor(part.length / 3), a = part.slice(0, third), b = part.slice(-third), sd = noiseOf(y);
    const gain = median(a) - median(b), whole = Math.max(...windows(y, 5)) - Math.min(...windows(y, 5));
    // The error of a median of k points is about 1.25 sd / root k.
    if (third >= 4 && gain < Math.max(0.01 * whole, 0.003 * Math.abs(median(a))) && Math.abs(gain) <= Math.max(3 * 1.25 * sd * Math.sqrt(2 / third), 0.01 * whole)) notes.push({ id: "plateau", level: "ok", text: "the loss has been flat for the last 40% of what was seen" });
  }
  const v = vals.map((p) => p[1]);
  if (v.length >= 6 && v.every(Number.isFinite)) {
    let i = 0;
    for (let k = 1; k < v.length; k++) if (v[k] < v[i]) i = k;
    const after = v.slice(i + 1), sd = noiseOf(v), late = median(after.slice(-3));
    const trainFell = n >= 6 ? median(y.slice(-3)) <= median(y.slice(Math.floor(n / 2), Math.floor(n / 2) + 3)) + noiseOf(y) : true;
    if (after.length >= 4 && after.slice(-3).every((k) => k > v[i]) && late - v[i] > Math.max(4 * sd, 0.03 * Math.abs(v[i])) && trainFell && !diverging) {
      notes.push({ id: "overfitting", level: "warn", text: `validation was best at ${vals[i][0]} (${say(v[i])}) and is ${say(late)} now, while the training loss still falls: overfitting. Keep the checkpoint from ${vals[i][0]}` });
    }
  }
  if (speeds.length >= 8) {
    const now = median(speeds.slice(-3)), usual = median(speeds.slice(0, -3));
    if (usual > 0 && now < 0.5 * usual && speeds.slice(-3).every((s) => s < 0.6 * usual)) notes.push({ id: "slow", level: "warn", text: `it runs at ${Math.round((now / usual) * 100)}% of its earlier speed` });
  }
  return notes;
}
const say = (x) => String(Number(x.toPrecision(3)));
