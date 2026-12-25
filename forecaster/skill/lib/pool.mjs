// Puts the forecasts of a team together, and says how far apart they were.
import { expit, logit, mean, sd, sum } from "./stats.mjs";
import { calibration, fit, scoreOne } from "./score.mjs";
import { recalibrate } from "./calibrate.mjs";

const evenly = (list, weights) => { const w = list.map((x) => weights?.[x.by] ?? 1), t = sum(w); if (!(t > 0) || w.some((x) => !(x >= 0))) throw new Error("Weights have to be 0 or more, and not all 0"); return w.map((x) => x / t); };
/** Weighted mean of log odds (choices: of logs, then made to add up to 1; numbers and dates: of each quantile). `d` stretches away from 50%. */
export function pool(q, answers, { weights, d = 1 } = {}) {
  const w = evenly(answers, weights);
  if (q.type === "yesno") return { p: Math.min(0.9999, Math.max(0.0001, expit(d * sum(answers.map((x, i) => w[i] * logit(x.p)))))) };
  if (q.type === "choice") {
    const raw = q.options.map((o) => Math.exp(d * sum(answers.map((x, i) => w[i] * Math.log(x.probs[o]))))), t = sum(raw), floor = raw.map((x) => Math.max(0.0001, x / t)), all = sum(floor);
    return { probs: Object.fromEntries(q.options.map((o, i) => [o, floor[i] / all])) };
  }
  const levels = Object.keys(answers[0].quantiles).filter((l) => answers.every((x) => l in x.quantiles));
  return { quantiles: Object.fromEntries(levels.map((l) => [l, sum(answers.map((x, i) => w[i] * x.quantiles[l]))])) };
}
/** The book's one number for a question: the last team result, or, when somebody spoke after it, the middle of everybody's latest. */
export function current(q) {
  const latest = new Map();
  for (const f of q.forecasts) latest.set(f.by, f);
  const last = q.forecasts.at(-1), own = [...latest.values()].filter((f) => f.by !== "team:pool");
  if (!last) return null;
  if (last.by === "team:pool" || own.length < 2) return { by: last.by === "team:pool" ? "the team" : last.by, ...pick(last) };
  return { by: `${own.length} together`, ...pool(q, own) };
}
const pick = ({ p, probs, quantiles }) => ({ p, probs, quantiles });
/** How far apart the members are, and whether that is much. */
export function disagreement(q, answers) {
  if (answers.length < 2) return { level: "none", text: "Only one forecast, so there is nothing to compare" };
  if (q.type === "yesno" || q.type === "choice") {
    const options = q.type === "yesno" ? ["yes"] : q.options, get = (x, o) => (q.type === "yesno" ? x.p : x.probs[o]);
    const widest = options.map((o) => { const v = answers.map((x) => get(x, o)); return { o, low: Math.min(...v), high: Math.max(...v), sd: sd(v.map(logit)) }; }).sort((a, b) => b.sd - a.sd)[0];
    const much = widest.high - widest.low > 0.3 || logit(widest.high) - logit(widest.low) > Math.log(9);
    const some = widest.high - widest.low > 0.12;
    return { level: much ? "high" : some ? "some" : "low", low: widest.low, high: widest.high, spread: widest.sd, text: `From ${(widest.low * 100).toFixed(0)}% to ${(widest.high * 100).toFixed(0)}%${q.type === "choice" ? ` on "${widest.o}"` : ""}` };
  }
  const mid = answers.map((x) => x.quantiles[50]), width = mean(answers.map((x) => x.quantiles[90] - x.quantiles[10])), gap = Math.max(...mid) - Math.min(...mid);
  const apart = answers.some((a) => answers.some((b) => a.quantiles[90] < b.quantiles[10]));
  return { level: apart || gap > width ? "high" : gap > width / 3 ? "some" : "low", low: Math.min(...mid), high: Math.max(...mid), text: apart ? "Two ranges don't even touch" : `The middles are ${(gap / width).toFixed(1)} times an average range apart` };
}
/** Weights from past scores, pulled hard towards equal. Equal while anybody has fewer than 20 resolved. */
export function earned(questions, members) {
  const rows = members.map((by) => ({ by, s: questions.map((q) => scoreOne(q, by, { against: "base", all: questions })).filter((x) => x && x.log !== undefined && x.base !== null) }));
  if (rows.some((r) => r.s.length < 20)) return { weights: null, why: "equal weights: not everybody has 20 resolved questions" };
  // The gain over each one's own baselines, so that who took the easy questions doesn't win by that.
  const g = rows.map((r) => ({ by: r.by, x: (r.s.length * mean(r.s.map((i) => i.base - i.loss))) / (r.s.length + 40) }));
  return { weights: Object.fromEntries(g.map(({ by, x }) => [by, Math.exp(8 * x)])), why: "weights from past scores, pulled towards equal" };
}
/** Whether pooled numbers of this team were too careful in the past. Only then are they stretched, and only as far as that showed. */
export function stretch(rounds, questions) {
  const items = [...rounds.values()].filter((r) => !r.open && r.answers?.length > 1).flatMap((r) => {
    const q = questions.get(r.q);
    if (q?.type !== "yesno" || typeof q.resolution?.outcome !== "number") return [];
    return [{ group: q.group || q.id, at: r.revealedAt, pairs: [{ p: pool(q, r.answers).p, raw: pool(q, r.answers).p, o: q.resolution.outcome, w: 1 }] }];
  });
  const r = recalibrate(items);
  if (r.use && calibration(items).verdict === "underconfident") {
    const b = fit(items.flatMap((x) => x.pairs), 0.5).b;
    return { d: Math.min(2.5, Math.max(1, b)), n: items.length, why: `stretched away from 50% by ${b.toFixed(2)}, learned from ${items.length} resolved rounds` };
  }
  return { d: 1, n: items.length, why: items.length < 40 ? `not stretched: ${items.length} resolved team rounds, 40 are needed to learn that` : "not stretched: the team's history doesn't support it" };
}
