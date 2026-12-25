// Small statistics the rest leans on: distributions, intervals, a seeded random source.
export const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
export const logit = (p) => Math.log(p / (1 - p));
export const expit = (x) => 1 / (1 + Math.exp(-x));
export const sum = (a) => a.reduce((s, x) => s + x, 0);
export const mean = (a) => sum(a) / a.length;
export const sd = (a) => { const m = mean(a); return Math.sqrt(sum(a.map((x) => (x - m) ** 2)) / (a.length - 1)); };

/** Lanczos, good to about 1e-13. */
export function lgamma(x) {
  if (x < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * x)) - lgamma(1 - x);
  const c = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
  const t = x + 6.5;
  let a = c[0];
  for (let i = 1; i < 9; i++) a += c[i] / (x - 1 + i);
  return 0.5 * Math.log(2 * Math.PI) + (x - 0.5) * Math.log(t) - t + Math.log(a);
}
/** Regularised incomplete beta, by continued fraction (Lentz). */
export function betaCdf(x, a, b) {
  if (x <= 0) return 0;
  if (x >= 1) return 1;
  if (x > (a + 1) / (a + b + 2)) return 1 - betaCdf(1 - x, b, a);
  const tiny = 1e-300, front = Math.exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * Math.log(x) + b * Math.log(1 - x)) / a;
  let c = 1, d = 1 / (1 - ((a + b) * x) / (a + 1) || tiny), f = d;
  for (let m = 1; m < 500; m++) {
    let n = (m * (b - m) * x) / ((a + 2 * m - 1) * (a + 2 * m));
    d = 1 / (1 + n * d || tiny); c = 1 + n / c || tiny; f *= d * c;
    n = (-(a + m) * (a + b + m) * x) / ((a + 2 * m) * (a + 2 * m + 1));
    d = 1 / (1 + n * d || tiny); c = 1 + n / c || tiny;
    const step = d * c;
    f *= step;
    if (Math.abs(step - 1) < 1e-14) break;
  }
  return front * f;
}
/** The x where a rising function on [lo, hi] reaches `want`. */
export function solve(fn, want, lo, hi) {
  for (let i = 0; i < 200; i++) { const m = (lo + hi) / 2; if (fn(m) < want) lo = m; else hi = m; }
  return (lo + hi) / 2;
}
export const betaInv = (q, a, b) => solve((x) => betaCdf(x, a, b), q, 0, 1);
export const tCdf = (t, df) => { const half = betaCdf(df / (df + t * t), df / 2, 0.5) / 2; return t > 0 ? 1 - half : half; };
export const tInv = (q, df) => solve((t) => tCdf(t, df), q, -1000, 1000);
/** Jeffreys interval for k of n. The ends are 0 and 1 when nothing or everything happened. */
export function rateInterval(k, n, level = 0.9) {
  const tail = (1 - level) / 2;
  return [k <= 0 ? 0 : betaInv(tail, k + 0.5, n - k + 0.5), k >= n ? 1 : betaInv(1 - tail, k + 0.5, n - k + 0.5)];
}
/** Mean of independent values with a t interval. */
export function meanInterval(values, level = 0.95) {
  const n = values.length;
  if (!n) return { n, mean: null, low: null, high: null, sd: null };
  const m = mean(values);
  if (n < 2) return { n, mean: m, low: null, high: null, sd: null };
  const s = sd(values), h = tInv(1 - (1 - level) / 2, n - 1) * s / Math.sqrt(n);
  return { n, mean: m, low: m - h, high: m + h, sd: s };
}
/** Value at share q of a sorted list, with straight lines between points. */
export function quantile(sorted, q) {
  const at = (sorted.length - 1) * q, i = Math.floor(at);
  return i + 1 < sorted.length ? sorted[i] + (at - i) * (sorted[i + 1] - sorted[i]) : sorted[i];
}
/** Same seed, same numbers (mulberry32), so every run can be repeated. */
export function random(seed = 1) {
  let a = seed >>> 0;
  const next = () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  next.normal = () => Math.sqrt(-2 * Math.log(1 - next())) * Math.cos(2 * Math.PI * next());
  return next;
}
/** Ranks with ties shared, for a rank correlation. */
export function ranks(values) {
  const order = values.map((v, i) => [v, i]).sort((a, b) => a[0] - b[0]), out = new Array(values.length);
  for (let i = 0; i < order.length;) { let j = i; while (j < order.length && order[j][0] === order[i][0]) j++; for (let k = i; k < j; k++) out[order[k][1]] = (i + j - 1) / 2; i = j; }
  return out;
}
export function correlation(a, b) {
  const ma = mean(a), mb = mean(b);
  let ab = 0, aa = 0, bb = 0;
  for (let i = 0; i < a.length; i++) { const x = a[i] - ma, y = b[i] - mb; ab += x * y; aa += x * x; bb += y * y; }
  return aa && bb ? ab / Math.sqrt(aa * bb) : 0;
}
