// A correction learned from a forecaster's own past. It is only handed out when it also helped on questions it hadn't seen.
import { clamp, expit, logit, mean, sd, tInv } from "./stats.mjs";
import { calibration, fit } from "./score.mjs";

export const MIN_RECAL = 40;
export const PULL = 0.5; // how far a and b may drift from "change nothing" without much evidence
export const correct = (p, { a, b }) => clamp(expit(a + b * logit(p)), 0.0001, 0.9999);
const loss = (pairs, map) => pairs.reduce((s, { p, o, w }) => { const x = map ? correct(p, map) : p; return s - w * Math.log(o ? x : 1 - x); }, 0);

/** `items`: resolved yes/no questions with their pairs, oldest first. Learns from the numbers before any earlier correction. */
export function recalibrate(items, { folds = 10 } = {}) {
  const yn = items.filter((x) => x.pairs).map((x) => ({ group: x.group, pairs: x.pairs.map((r) => ({ ...r, p: r.raw ?? r.p })) }));
  const groups = [...new Set(yn.map((x) => x.group))], n = groups.length, before = calibration(items, "raw");
  const no = (verdict, why, more = {}) => ({ use: false, verdict, why, n, map: null, ...more });
  const yes = yn.filter((x) => x.pairs[0].o).length, rare = Math.min(yes, yn.length - yes);
  if (n < MIN_RECAL || rare < MIN_RECAL / 5) return no("too few", `${n} independent yes/no questions resolved, ${rare} of the rarer answer. A correction needs ${MIN_RECAL} and ${MIN_RECAL / 5}`, { need: Math.max(MIN_RECAL - n, MIN_RECAL / 5 - rare) });
  if (before.pValue >= 0.05) return no("not needed", "The percentages fit what happened. A correction would only add noise");
  // Whole groups are left out together, or the test would see its own answers.
  const gains = groups.map(() => 0);
  for (let k = 0; k < folds; k++) {
    const out = new Set(groups.filter((_, i) => i % folds === k)), map = fit(yn.filter((x) => !out.has(x.group)).flatMap((x) => x.pairs), PULL);
    for (const x of yn) if (out.has(x.group)) gains[groups.indexOf(x.group)] += loss(x.pairs) - loss(x.pairs, map);
  }
  const gain = mean(gains), low = gain - (tInv(0.75, n - 1) * sd(gains)) / Math.sqrt(n), map = fit(yn.flatMap((x) => x.pairs), PULL);
  if (low <= 0) return no("not proven", "The percentages look off, but a correction didn't clearly help on questions it hadn't seen", { gain, low, tried: map });
  return { use: true, verdict: before.verdict, why: `${before.why}. On questions it hadn't seen the correction made the log score better by ${gain.toFixed(3)} on average`, n, map, gain, low };
}
