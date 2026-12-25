// The statistics behind "is B really better than A". Pure maths; test/stats.test.mjs checks each formula against known answers and by simulation.

const LANCZOS = [676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
function lgamma(x) {
  if (x < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * x)) - lgamma(1 - x);
  const t = x + 6.5, s = LANCZOS.reduce((a, c, i) => a + c / (x + i), 0.99999999999980993);
  return 0.5 * Math.log(2 * Math.PI) + (x - 0.5) * Math.log(t) - t + Math.log(s);
}
/** The regularized incomplete beta function by its continued fraction (Numerical Recipes 6.4). */
function ibeta(x, a, b) {
  if (x <= 0) return 0;
  if (x >= 1) return 1;
  const front = Math.exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * Math.log(x) + b * Math.log(1 - x));
  if (x > (a + 1) / (a + b + 2)) return 1 - ibeta(1 - x, b, a);
  const tiny = 1e-300, not0 = (v) => (Math.abs(v) < tiny ? tiny : v);
  let c = 1, d = 1 / not0(1 - ((a + b) * x) / (a + 1)), h = d;
  for (let m = 1; m < 500; m++) {
    const e = (m * (b - m) * x) / ((a + 2 * m - 1) * (a + 2 * m)), o = (-(a + m) * (a + b + m) * x) / ((a + 2 * m) * (a + 2 * m + 1));
    d = 1 / not0(1 + e * d); c = not0(1 + e / c); h *= d * c;
    d = 1 / not0(1 + o * d); c = not0(1 + o / c);
    const step = d * c;
    h *= step;
    if (Math.abs(step - 1) < 1e-14) break;
  }
  return (front * h) / a;
}
/** Two-sided p of a t value. */
export const tP = (t, df) => (!Number.isFinite(t) ? 0 : ibeta(df / (df + t * t), df / 2, 0.5));
/** The t that leaves `p` outside on both sides together. */
export function tInv(p, df) {
  let lo = 0, hi = 1;
  while (tP(hi, df) > p && hi < 1e12) hi *= 2;
  for (let i = 0; i < 200 && hi - lo > 1e-12 * hi; i++) { const m = (lo + hi) / 2; if (tP(m, df) > p) lo = m; else hi = m; }
  return (lo + hi) / 2;
}
/** The z that leaves `p` outside on both sides together. */
export const zInv = (p) => tInv(p, 1e7);

export const mean = (a) => a.reduce((x, y) => x + y, 0) / a.length;
export const sd = (a) => { const m = mean(a); return a.length < 2 ? NaN : Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / (a.length - 1)); };
/** Mean with its t interval; one value has none. */
export function interval(a, alpha = 0.05) {
  const m = mean(a), h = a.length < 2 ? null : (tInv(alpha, a.length - 1) * sd(a)) / Math.sqrt(a.length);
  return { n: a.length, mean: m, sd: a.length < 2 ? null : sd(a), lo: h === null ? null : m - h, hi: h === null ? null : m + h };
}

/** Always the same random numbers for the same seed, so an answer can be repeated (mulberry32). */
export function random(seed) {
  let s = seed >>> 0;
  return () => { s = (s + 0x6d2b79f5) >>> 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

/** Paired t-test on the differences. */
export function paired(d) {
  const s = sd(d), se = s / Math.sqrt(d.length), m = mean(d), df = d.length - 1;
  return { mean: m, sd: s, se, df, p: se === 0 ? (m === 0 ? 1 : 0) : tP(m / se, df) };
}
/** Welch's t-test: two groups without pairs, and maybe with another spread. */
export function welch(a, b) {
  const va = sd(a) ** 2 / a.length, vb = sd(b) ** 2 / b.length, se = Math.sqrt(va + vb), m = mean(b) - mean(a);
  const df = se === 0 ? a.length + b.length - 2 : (va + vb) ** 2 / (va ** 2 / (a.length - 1) + vb ** 2 / (b.length - 1));
  return { mean: m, sd: Math.sqrt((sd(a) ** 2 + sd(b) ** 2) / 2) * Math.SQRT2, se, df, p: se === 0 ? (m === 0 ? 1 : 0) : tP(m / se, df) };
}
/** Sign-flip test: if there were no effect, each difference could as well have the other sign. Exact up to 16 pairs, by chance draws above. */
export function signFlip(d, draws = 20000) {
  const seen = Math.abs(d.reduce((a, b) => a + b, 0)) * (1 - 1e-12), n = d.length;
  let hits = 0;
  if (n <= 16) {
    for (let mask = 0; mask < 2 ** n; mask++) { let s = 0; for (let i = 0; i < n; i++) s += mask & (1 << i) ? -d[i] : d[i]; if (Math.abs(s) >= seen) hits++; }
    return hits / 2 ** n;
  }
  const r = random(7);
  for (let k = 0; k < draws; k++) { let s = 0; for (const x of d) s += r() < 0.5 ? -x : x; if (Math.abs(s) >= seen) hits++; }
  return (hits + 1) / (draws + 1);
}
/** Percentile bootstrap interval of the mean. Too narrow for few values, so `compare` shows it only from 10 on. */
export function bootstrap(d, alpha = 0.05, draws = 10000, seed = 1) {
  const r = random(seed), all = Array.from({ length: draws }, () => { let s = 0; for (let i = 0; i < d.length; i++) s += d[Math.floor(r() * d.length)]; return s / d.length; }).sort((x, y) => x - y);
  return [all[Math.floor((alpha / 2) * draws)], all[Math.min(draws - 1, Math.ceil((1 - alpha / 2) * draws))]];
}
/** Pairs needed to see an effect of `effect` with 80% chance: the normal formula with Guenther's correction for t. */
export function pairsFor(effect, spread, alpha = 0.05, power = 0.8) {
  if (!(Math.abs(effect) > 0)) return Infinity;
  const za = zInv(alpha), zb = zInv(2 * (1 - power));
  return Math.max(3, Math.ceil(((za + zb) * spread / effect) ** 2 + za ** 2 / 2));
}
/** Holm's correction: each p as it counts after looking at all of them. */
export function holm(ps) {
  const order = ps.map((p, i) => [p, i]).sort((a, b) => a[0] - b[0]), out = Array(ps.length);
  let top = 0;
  order.forEach(([p, i], k) => { top = Math.max(top, Math.min(1, p * (ps.length - k))); out[i] = top; });
  return out;
}

const MANY = 50, sig = (x) => String(Number(x.toPrecision(3)));
/**
 * Is B better than A? `a` and `b`: [{ seed, value }]. `goal`: "max" or "min". `useful`: the smallest gain worth having, in the metric's own unit; 1% of A when left out.
 * `variants`: how many versions were tried before this one was picked. `looks`: how often the same pair was judged while seeds were being added, this time too.
 * verdict: "real", "small" (real, but less than useful), "worse", "noise" or "more" (with `need`: seeds to add on each side).
 */
export function compare({ a, b, goal = "max", useful, variants = 1, looks = 1, alpha = 0.05 }) {
  const sign = goal === "min" ? -1 : 1, clean = (all) => all.filter((r) => Number.isFinite(r.value));
  const lost = a.length + b.length - clean(a).length - clean(b).length;
  // The same seed run three times is one draw of luck, not three: it counts once, with its mean.
  const once = (all) => { const by = new Map(); clean(all).forEach((r, i) => { const k = r.seed == null ? `none ${i}` : `seed ${r.seed}`; by.set(k, [...(by.get(k) ?? []), r]); }); return [...by.values()].map((rs) => ({ seed: rs[0].seed, value: mean(rs.map((r) => r.value)) })); };
  const A = once(a), B = once(b);
  const bySeed = new Map(A.filter((r) => r.seed !== null && r.seed !== undefined).map((r) => [String(r.seed), r.value])), used = new Set();
  const pairs = B.flatMap((r) => { const s = String(r.seed); if (r.seed == null || !bySeed.has(s) || used.has(s)) return []; used.add(s); return [{ seed: s, a: bySeed.get(s), b: r.value }]; });
  const isPaired = pairs.length >= 3 && pairs.length >= 0.6 * Math.min(A.length, B.length);
  const va = isPaired ? pairs.map((p) => p.a) : A.map((r) => r.value), vb = isPaired ? pairs.map((p) => p.b) : B.map((r) => r.value), n = Math.min(va.length, vb.length);
  const strict = alpha / Math.max(1, variants) / Math.max(1, looks);
  const base = { paired: isPaired, n, a: va.length ? interval(va) : null, b: vb.length ? interval(vb) : null, variants, looks, alpha: strict, lost, goal };
  const least = useful ?? 0.01 * Math.abs(base.a?.mean ?? 0), assumed = useful === undefined;
  if (n < 3) return { ...base, useful: least, assumed, verdict: "more", need: 3 - n, effect: n ? sign * (mean(vb) - mean(va)) : null, lo: null, hi: null, p: null, text: `${n || "No"} seed${n === 1 ? "" : "s"} on each side can't tell a gain from luck. Run ${3 - n} more on each side, better 5` };
  const d = pairs.map((p) => sign * (p.b - p.a)), t = isPaired ? paired(d) : welch(va.map((x) => sign * x), vb.map((x) => sign * x));
  const h = tInv(strict, t.df) * t.se, lo = t.mean - h, hi = t.mean + h, plainH = tInv(alpha, t.df) * t.se;
  const more = { ...base, useful: least, assumed, effect: t.mean, lo, hi, p: t.p, corrected: Math.min(1, t.p * variants * looks), flip: isPaired ? signFlip(d) : null, boot: isPaired && n >= 10 ? bootstrap(d, strict) : null, effectSd: t.sd ? t.mean / t.sd : null };
  const by = `${sig(t.mean)} (${sig(lo)} to ${sig(hi)})`;
  const say = (verdict, text, extra) => ({ ...more, verdict, text, ...extra });
  // Seeds that change nothing at all mean that the seed isn't used, not that there is no noise.
  if (t.se === 0 && new Set(va).size === 1 && new Set(vb).size === 1) return say("more", "Every seed gave the very same number, so the seed isn't used, or these are copies of one run. Fix that first", { need: 3, same: true });
  if (t.p < strict && t.mean > 0) return hi < least ? say("small", `Real, but too small to matter: better by ${by}, and ${sig(least)} was the least that is useful`) : say("real", `Real: better by ${by}${lo < least && t.mean < least ? `, though maybe less than the useful ${sig(least)}` : ""}`);
  if (t.p < strict && t.mean < 0) return say("worse", `Worse by ${sig(-t.mean)} (${sig(-hi)} to ${sig(-lo)})`);
  if (t.mean + plainH < least) return say("noise", `No useful gain: the difference is ${by}, and even the best case is under the useful ${sig(least)}`);
  // What is needed to see the least useful gain, or the gain that shows so far when that is bigger. The spread of few seeds is itself uncertain.
  const total = pairsFor(Math.max(least, t.mean), t.sd, strict) , need = Math.max(1, total - n);
  if (total > MANY) return say("noise", `Can't be told from noise: ${by}. It would take about ${Number.isFinite(total) ? total : "endless"} seeds on each side to see a gain this small`, { need });
  return say("more", `Not clear yet: ${by}. Run about ${need} more seed${need === 1 ? "" : "s"} on each side`, { need });
}

/** How much a best score is lifted by luck alone after `looks` tries on the same `n` test examples: the mean of the best of k normals is at most sd * root(2 ln k). */
export const luck = (score, n, looks) => (looks < 2 ? 0 : Math.sqrt((score * (1 - score)) / n) * Math.sqrt(2 * Math.log(looks)));
