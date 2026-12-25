// Made-up forecasters whose true quality is known, to count how often the verdicts are right. `node test/simulate.mjs` prints the rates in limits.md.
import { clamp, expit, logit, random } from "../skill/lib/stats.mjs";
import { calibration, coverage, verdict } from "../skill/lib/score.mjs";
import { correct, recalibrate } from "../skill/lib/calibrate.mjs";

/** `n` resolved yes/no questions. `slope`: 1 says the truth, 2 is far too sure. `noise`: errors in log odds. `base`: what the baseline says. */
export function past(rnd, { n, slope = 1, noise = 0, shift = 0, spread = 1.2, center = 0, base = (t) => expit(center) }) {
  return Array.from({ length: n }, (_, i) => {
    const t = center + spread * rnd.normal(), o = rnd() < expit(t) ? 1 : 0, p = clamp(expit(shift + slope * t + noise * rnd.normal()), 0.001, 0.999), b = base(t, rnd);
    return { id: `Q${i}`, group: `Q${i}`, type: "yesno", at: String(i).padStart(6, "0"), truth: expit(t), loss: (p - o) ** 2, log: 0, base: (b - o) ** 2, pairs: [{ p, raw: p, o, w: 1 }] };
  });
}
export function rates(times, make, says) { let k = 0; for (let i = 0; i < times; i++) if (says(make(i))) k++; return k / times; }
const ll = (p, t) => -(t * Math.log(p) + (1 - t) * Math.log(1 - p)); // the expected log loss when the true chance is t
/** What the correction does on new questions, by the true chances: above 0 it helped. 0 when none was given. */
export function worthOf(rnd, how) { const r = recalibrate(past(rnd, how)); if (!r.use) return { used: false, gain: 0 }; const fresh = past(rnd, { ...how, n: 400 }); return { used: true, gain: fresh.reduce((s, x) => s + ll(x.pairs[0].p, x.truth) - ll(correct(x.pairs[0].p, r.map), x.truth), 0) / fresh.length }; }

if (process.argv[1]?.endsWith("simulate.mjs")) {
  const pct = (x) => `${(x * 100).toFixed(1)}%`, N = 1000;
  for (const n of [20, 40, 80, 160]) {
    const r = random(n);
    // No skill: says the base rate give or take, exactly as good on average as the baseline, which errs by as much.
    const same = () => past(r, { n, slope: 0, noise: 0.6, base: (_, q) => expit(0.6 * q.normal()) }), rare = () => past(r, { n, slope: 0, shift: -2.6, noise: 0, center: -2.2, spread: 0.01, base: () => expit(-1.9) });
    console.log(`n=${n}  skill: false alarm ${pct(rates(N, same, (x) => ["better", "worse"].includes(verdict(x).verdict)))}, "better" for a perfect forecaster ${pct(rates(N, () => past(r, { n }), (x) => verdict(x).verdict === "better"))}, for a good but noisy one ${pct(rates(N, () => past(r, { n, noise: 0.7, slope: 1 }), (x) => verdict(x).verdict === "better"))}; rare event, too low number called better ${pct(rates(N, rare, (x) => verdict(x).verdict === "better"))}`);
    const off = (x) => !["fits", "too few"].includes(calibration(x).verdict);
    console.log(`      calibration: false alarm ${pct(rates(N, () => past(r, { n }), off))}; caught: slope 1.5 ${pct(rates(N, () => past(r, { n, slope: 1.5 }), off))}, slope 2.5 ${pct(rates(N, () => past(r, { n, slope: 2.5 }), off))}, 0.7 too high ${pct(rates(N, () => past(r, { n, shift: 0.7 }), off))}`);
    for (const [name, how] of [["calibrated", { n }], ["overconfident 1.8", { n, slope: 1.8 }], ["overconfident 2.5", { n, slope: 2.5 }], ["careful 0.5", { n, slope: 0.5 }]]) { const a = Array.from({ length: 400 }, () => worthOf(r, how)), used = a.filter((x) => x.used); console.log(`      correction, ${name}: given ${pct(used.length / 400)}, mean gain in log score ${(a.reduce((s, x) => s + x.gain, 0) / 400).toFixed(4)}, made worse ${pct(used.filter((x) => x.gain < 0).length / 400)}`); }
  }
}
