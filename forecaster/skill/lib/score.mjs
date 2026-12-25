// Scores forecasts that have an answer, compares them with baselines, and says when there is too little to tell.
// Brier here is half the sum over all answers of (forecast - what happened) squared: 0 is perfect, 0.25 is always saying 50% on yes/no.
import { clamp, expit, logit, mean, meanInterval, rateInterval, sum } from "./stats.mjs";
import { day, LEVELS } from "./questions.mjs";

export const MIN = 20, MIN_EACH = 5, MIN_CALIBRATION = 30;
export const brier = (probs, happened) => sum(Object.entries(probs).map(([o, p]) => (p - (o === happened ? 1 : 0)) ** 2)) / 2;
/** Surprise in natural units: 0 is perfect, 0.693 is always saying 50%. */
export const logLoss = (probs, happened) => -Math.log(probs[happened]);
/** Pinball loss: under or over, weighted by the level. */
export const pinball = (level, q, y) => (y >= q ? level * (y - q) : (1 - level) * (q - y));
/** Twice the mean pinball loss over 10, 50 and 90%. With ever more levels this becomes the CRPS. */
export const quantileLoss = (quantiles, y) => (2 * sum(LEVELS.map((l) => pinball(l / 100, quantiles[l], y)))) / LEVELS.length;
/** The CRPS of a cloud of samples, exact. Sorting makes it quick. */
export function crps(samples, y) {
  const s = [...samples].sort((a, b) => a - b), n = s.length;
  return sum(s.map((x) => Math.abs(x - y))) / n - sum(s.map((x, i) => (2 * i - n + 1) * x)) / (n * n);
}

export const asProbs = (q, v) => (q.type === "yesno" ? { yes: v.p, no: 1 - v.p } : v.probs);
const happened = (q) => (q.type === "yesno" ? (q.resolution.outcome ? "yes" : "no") : q.resolution.outcome);
/** Dates past the close all count as the close, for the forecast and the answer alike. The limit was fixed beforehand, so honesty still scores best. */
function numeric(q, quantiles) {
  if (q.type !== "date") return { quantiles, y: q.resolution.outcome };
  const end = day(q.close), cut = (x) => Math.min(x, end);
  return { quantiles: Object.fromEntries(Object.entries(quantiles).map(([l, x]) => [l, cut(x)])), y: q.resolution.outcome === "after" ? end : cut(q.resolution.outcome) };
}
/** The last moment that counts: the close, or when the answer was out, whichever came first. */
export const lastMoment = (q) => { const known = q.resolution?.known ?? q.resolution?.at; return known && known < q.close ? known : q.close; };

/** How long each forecast stood between two moments, as shares that add up to 1. */
export function spans(list, from, to) {
  const a = Date.parse(from), b = Date.parse(to), rows = list.map((f) => [Math.max(a, Date.parse(f.at)), f]).filter(([at]) => at <= b);
  if (!rows.length) return [];
  if (b <= a) return [{ f: rows.at(-1)[1], w: 1 }];
  const out = rows.map(([at, f], i) => ({ f, w: ((rows[i + 1]?.[0] ?? b) - at) / (b - a) }));
  if (sum(out.map((x) => x.w)) <= 0) return [{ f: rows.at(-1)[1], w: 1 }];
  return out.filter((x) => x.w > 0);
}

const versions = (q, by) => q.forecasts.filter((f) => f.by === by && f.at <= q.close);
/** The yes share among questions on the topic that were resolved before this one was asked, never after: a baseline can't know the future. */
export function pastRate(q, all) {
  const known = all.filter((x) => x.type === "yesno" && x.topic === q.topic && typeof x.resolution?.outcome === "number" && x.resolution.at < q.at);
  return (known.filter((x) => x.resolution.outcome === 1).length + 1) / (known.length + 2);
}
/** Who a forecaster is compared with, as a list of forecasts over time. Null when there is none for this question. */
export function rival(q, against, all) {
  if (against === "fifty") return q.type === "yesno" ? [{ at: q.at, p: 0.5 }] : q.type === "choice" ? [{ at: q.at, probs: Object.fromEntries(q.options.map((o) => [o, 1 / q.options.length])) }] : null;
  if (against === "base") {
    if (q.base) return [{ at: q.at, ...q.base }];
    return q.type === "yesno" ? [{ at: q.at, p: pastRate(q, all) }] : q.type === "choice" ? rival(q, "fifty", all) : null;
  }
  if (against === "market") return q.type === "yesno" && q.prices.length ? q.prices.map((x) => ({ at: x.at, p: clamp(x.p, 0.001, 0.999) })) : null;
  const list = versions(q, against);
  return list.length ? list : null;
}
const which = (list, mode) => (mode === "first" ? list.slice(0, 1) : mode === "last" ? list.slice(-1) : list);

/** One forecaster on one resolved question, next to a rival over exactly the same stretch of time. Null when it can't be scored. */
export function scoreOne(q, by, { against = "base", all = [], mode = "average" } = {}) {
  if (!q.resolution || q.resolution.outcome === "void") return null;
  const end = lastMoment(q), mine = versions(q, by).filter((f) => f.at <= end), other = rival(q, against, all)?.filter((f) => f.at <= end);
  if (!mine.length) return null;
  const from = other?.length && other[0].at > mine[0].at ? other[0].at : mine[0].at;
  const use = mode === "average" ? spans(mine, from, end) : [{ f: which(mine, mode)[0], w: 1 }];
  const them = !other?.length ? null : mode === "average" ? spans(other, from, end) : [{ f: other.filter((f) => f.at <= use[0].f.at).at(-1) ?? other[0], w: 1 }];
  const over = (list, loss) => sum(list.map(({ f, w }) => w * loss(f)));
  const item = { id: q.id, text: q.text, topic: q.topic, group: q.group || q.id, type: q.type, at: q.resolution.at, by };
  if (q.type === "yesno" || q.type === "choice") {
    const y = happened(q), b = (f) => brier(asProbs(q, f), y), l = (f) => logLoss(asProbs(q, f), y);
    Object.assign(item, { loss: over(use, b), log: over(use, l), base: them && over(them, b), baseLog: them && over(them, l), onRight: over(use, (f) => asProbs(q, f)[y]) });
    if (q.type === "yesno") item.pairs = use.map(({ f, w }) => ({ p: f.p, raw: f.raw ?? f.p, o: y === "yes" ? 1 : 0, w }));
  } else {
    const l = (f) => { const n = numeric(q, f.quantiles); return quantileLoss(n.quantiles, n.y); }, width = q.base ? q.base.quantiles[90] - q.base.quantiles[10] : null;
    // Dollars and days can't be added up. Each question is measured in widths of its own baseline's 80% range.
    Object.assign(item, { plain: over(use, l), loss: width ? over(use, l) / width : null, base: them && width ? over(them, l) / width : null, covered: over(use, (f) => { const n = numeric(q, f.quantiles); return n.y >= n.quantiles[10] && n.y <= n.quantiles[90] ? 1 : 0; }) });
  }
  return item;
}
export const forecasters = (questions) => [...new Set(questions.flatMap((q) => q.forecasts.map((f) => f.by)))].sort();

/** Questions of one group (the same event, seen twice) are one piece of evidence. */
export function byGroup(items, get) {
  const groups = new Map();
  for (const x of items) groups.set(x.group, [...(groups.get(x.group) ?? []), get(x)]);
  return [...groups.values()].map(mean);
}
/** How many independent questions it takes to see a difference like this one 4 times out of 5. */
export const needed = (m, s) => (m && s ? Math.max(MIN, Math.ceil(((1.96 + 0.84) * s / Math.abs(m)) ** 2)) : MIN);

/** Better or worse than the rival, or honestly unknown. `rows`: how many such verdicts are given side by side, so each has to be surer. */
export function verdict(items, { rows = 1, name = "the baseline" } = {}) {
  const both = items.filter((x) => x.loss !== null && x.base !== null && x.base !== undefined), gains = byGroup(both, (x) => x.base - x.loss), level = 1 - 0.05 / rows;
  const n = gains.length, i = meanInterval(gains, level), loss = both.length ? mean(both.map((x) => x.loss)) : null, base = both.length ? mean(both.map((x) => x.base)) : null;
  const out = { n, questions: both.length, loss, base, gain: i.mean, low: i.low, high: i.high, level, skill: base ? 1 - loss / base : null, need: null, verdict: "too few", why: "" };
  if (n < MIN) { out.need = MIN - n; out.why = `${n} independent resolved question${n === 1 ? "" : "s"}. No verdict before ${MIN}: ${MIN - n} more needed`; return out; }
  const yn = both.filter((x) => x.type === "yesno"), yes = yn.filter((x) => x.pairs[0].o).length, rare = Math.min(yes, yn.length - yes);
  // All "no" makes everybody who says "rarely" look sharp: without a few of each answer nothing was tested.
  if (yn.length > both.length / 2 && rare < MIN_EACH) { out.need = MIN_EACH - rare; out.why = `Only ${rare} of ${yn.length} ended in ${yes < yn.length - yes ? "yes" : "no"}. At least ${MIN_EACH} of each are needed`; return out; }
  const total = needed(i.mean, i.sd);
  if (i.low > 0) return { ...out, verdict: "better", why: `Better than ${name}: the gain stays above zero over the whole ${(level * 100).toFixed(level > 0.99 ? 1 : 0)}% range` };
  if (i.high < 0) return { ...out, verdict: "worse", why: `Worse than ${name}: use ${name} instead until this changes` };
  return { ...out, verdict: "unclear", need: Math.max(1, total - n), why: `No clear difference from ${name} yet. If the gain is really this size, about ${total > 5000 ? "more than 5000" : total} questions would show it` };
}

/** Fits logit(true chance) = a + b * logit(said), pulled towards a = 0 and b = 1 as strongly as `pull` (a standard deviation) says. */
export function fit(pairs, pull = 0.5) {
  let a = 0, b = 1;
  const k = 1 / (pull * pull), value = (a, b) => sum(pairs.map(({ p, o, w = 1 }) => { const e = a + b * logit(p); return w * (o ? Math.log1p(Math.exp(-e)) : Math.log1p(Math.exp(e))); })) + (k / 2) * (a * a + (b - 1) ** 2);
  let now = value(a, b);
  for (let i = 0; i < 60; i++) {
    let ga = k * a, gb = k * (b - 1), haa = k, hab = 0, hbb = k;
    for (const { p, o, w = 1 } of pairs) { const x = logit(p), m = expit(a + b * x), v = w * m * (1 - m), r = w * (m - o); ga += r; gb += r * x; haa += v; hab += v * x; hbb += v * x * x; }
    const det = haa * hbb - hab * hab, da = (hbb * ga - hab * gb) / det, db = (haa * gb - hab * ga) / det;
    let step = 1, next;
    while ((next = value(a - step * da, b - step * db)) > now + 1e-12 && step > 1e-6) step /= 2;
    a -= step * da; b -= step * db;
    if (Math.abs(now - next) < 1e-12) break;
    now = next;
  }
  return { a, b };
}
/** How much each question counts: those of one group share one vote, or ten bets on one event look like ten proofs. */
function votes(items) {
  const size = new Map(), key = (x) => x.group ?? x;
  for (const x of items) size.set(key(x), (size.get(key(x)) ?? 0) + 1);
  return { n: size.size, of: (x) => 1 / size.get(key(x)) };
}
/** Do the percentages mean what they say? Curve, and a likelihood ratio test of a = 0 and b = 1 (two degrees of freedom). */
export function calibration(items, key = "p") {
  const yn = items.filter((x) => x.pairs), vote = votes(yn), pairs = yn.flatMap((x) => x.pairs.map((r) => ({ ...r, p: r[key], w: r.w * vote.of(x) })));
  const n = vote.n, yes = sum(yn.filter((x) => x.pairs[0].o).map(vote.of)), bins = [];
  for (let i = 0; i < 10; i++) {
    const rows = pairs.filter((r) => Math.min(9, Math.floor(r.p * 10 + 1e-9)) === i), w = sum(rows.map((r) => r.w));
    if (w > 0) { const k = sum(rows.map((r) => r.w * r.o)); bins.push({ from: i / 10, said: sum(rows.map((r) => r.w * r.p)) / w, came: k / w, n: w, range: rateInterval(k, w) }); }
  }
  const out = { n, yes, bins, verdict: "too few", a: null, b: null, pValue: null, sharpness: n ? sum(pairs.map((r) => r.w * Math.abs(r.p - 0.5))) / n : null };
  if (n < MIN_CALIBRATION || Math.min(yes, n - yes) < MIN_EACH) return { ...out, need: Math.ceil(Math.max(MIN_CALIBRATION - n, MIN_EACH - Math.min(yes, n - yes)) - 1e-9), why: `${n} independent yes/no questions resolved, ${Math.round(yes)} of them yes. At least ${MIN_CALIBRATION}, with ${MIN_EACH} of each answer, are needed to judge calibration` };
  const { a, b } = fit(pairs, 3), like = (a, b) => sum(pairs.map(({ p, o, w }) => { const e = a + b * logit(p); return -w * (o ? Math.log1p(Math.exp(-e)) : Math.log1p(Math.exp(e))); }));
  const pValue = Math.min(1, Math.exp(-(like(a, b) - like(0, 1)))), said = sum(pairs.map((r) => r.w * r.p)) / n, came = yes / n;
  Object.assign(out, { a, b, pValue, said, came });
  if (pValue >= 0.05) return { ...out, verdict: "fits", why: "No sign that the percentages are off. That is not proof that they are right" };
  if (b < 0.85) return { ...out, verdict: "overconfident", why: `Too sure: what was called very likely or unlikely was less so. Pull numbers towards 50% (slope ${b.toFixed(2)}, 1 is right)` };
  if (b > 1.18) return { ...out, verdict: "underconfident", why: `Too careful: the numbers could go further from 50% (slope ${b.toFixed(2)}, 1 is right)` };
  return { ...out, verdict: said > came ? "too high" : "too low", why: `Said ${(said * 100).toFixed(0)}% on average, ${(came * 100).toFixed(0)}% came true` };
}
/** How often the answer fell in the 10 to 90% range. It should be 80%. */
export function coverage(items) {
  const rows = items.filter((x) => x.covered !== undefined), vote = votes(rows), n = vote.n;
  if (!n) return null;
  const k = sum(rows.map((x) => x.covered * vote.of(x))), [low, high] = rateInterval(k, n, 0.95), few = n < 15;
  return { n, share: k / n, low, high, verdict: few ? "too few" : low > 0.8 ? "ranges too wide" : high < 0.8 ? "ranges too narrow" : "fits", why: few ? `${n} ranges resolved, at least 15 needed` : `${Math.round((k / n) * 100)}% of the answers fell in the 80% range` };
}

/** Everything there is to say about one forecaster. */
export function report(questions, by, { against = "base", topic = "", mode = "average", rows = 1 } = {}) {
  const items = questions.filter((q) => !topic || q.topic === topic).map((q) => scoreOne(q, by, { against, all: questions, mode })).filter(Boolean).sort((a, b) => (a.at < b.at ? -1 : 1));
  const chances = items.filter((x) => x.log !== undefined), numbers = items.filter((x) => x.covered !== undefined);
  const name = { base: "the base rate", fifty: "always saying 50%", market: "the market price" }[against] ?? against;
  return { by, against, topic, n: items.length, items, brier: chances.length ? mean(chances.map((x) => x.loss)) : null, log: chances.length ? mean(chances.map((x) => x.log)) : null, ...{ chances: verdict(chances, { rows, name }), numbers: numbers.length ? verdict(numbers, { rows, name }) : null }, calibration: calibration(chances), coverage: coverage(numbers) };
}
