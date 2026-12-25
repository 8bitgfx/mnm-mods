// What the screen shows, worked out from the book. No clock and no files here, so it can be tested.
import { expit, logit } from "./stats.mjs";
import { openRound } from "./book.mjs";
import { current } from "./pool.mjs";
import { outcomeText, valueText } from "./questions.mjs";
import { calibration, forecasters, MIN, MIN_CALIBRATION, report } from "./score.mjs";

const DAY = 86400000, cut = (t, n) => { const s = String(t ?? ""); return s.length > n ? `${s.slice(0, n - 1).trimEnd()}…` : s; }, r3 = (x) => (x === null || x === undefined ? null : Math.round(x * 1000) / 1000);
/** Old when nobody looked at it for a quarter of its life, and at least a week. */
export const staleAfter = (q) => Math.max(7 * DAY, (Date.parse(q.close) - Date.parse(q.at)) / 4);

export function questionRow(b, q, now) {
  const round = openRound(b, q), latest = new Map();
  if (!round) for (const f of q.forecasts) { latest.delete(f.by); latest.set(f.by, f); }
  const close = Date.parse(q.close), due = !q.resolution && Date.parse(q.resolve) <= now, last = q.forecasts.at(-1);
  return { id: q.id, text: q.text, topic: q.topic, type: q.type, days: Math.max(0, Math.ceil((close - now) / DAY)), closed: close <= now, due, late: due ? Math.floor((now - Date.parse(q.resolve)) / DAY) : 0, resolved: q.resolution ? outcomeText(q, q.resolution.outcome) : null,
    blind: round ? { id: round.id, in: Object.keys(round.sealed).length, of: round.members.length } : null, stale: !round && !due && close > now && Boolean(last) && now - Date.parse(last.at) > staleAfter(q) ? Math.floor((now - Date.parse(last.at)) / DAY) : 0,
    now: round ? null : nowOf(q), latest: [...latest.values()].map((f) => ({ by: f.by, text: valueText(q, f), p: f.p ?? null })) };
}
function nowOf(q) { const f = current(q); return f && { by: f.by, p: f.p ?? null, text: valueText(q, f) }; }
const thin = (list, n) => (list.length <= n ? list : list.filter((_, i) => i === list.length - 1 || i % Math.ceil(list.length / (n - 1)) === 0));
const TOGETHER = "All together";

/** The one number to draw: the chance of yes, of the option `top`, or the middle with its 80% range. */
const point = (v, top) => (v.quantiles ? [r5(v.quantiles[50]), r5(v.quantiles[10]), r5(v.quantiles[90])] : [r3(v.p ?? v.probs[top])]);
const r5 = (x) => Number(x.toPrecision(7));
/** What the book said over time: [when, value, low, high]. For chances low and high are the furthest apart anybody stood, for numbers the 80% range. */
function course(q, top) {
  const latest = new Map();
  return q.forecasts.map((f, i) => {
    latest.set(f.by, f);
    const v = point(current({ ...q, forecasts: q.forecasts.slice(0, i + 1) }), top), each = [...latest.values()].filter((x) => x.by !== "team:pool").map((x) => point(x, top)[0]);
    return [Date.parse(f.at), ...(v.length > 1 ? v : [v[0], Math.min(v[0], ...each), Math.max(v[0], ...each)])];
  });
}
/** The same questions as if one forecaster had said what the book showed at each moment. */
const together = (questions) => questions.map((q) => ({ ...q, forecasts: q.forecasts.map((f, i) => ({ ...current({ ...q, forecasts: q.forecasts.slice(0, i + 1) }), by: TOGETHER, at: f.at })) }));

function person(all, by, rows) {
  const r = report(all, by, { rows }), c = r.chances, cal = r.calibration, judged = cal.b !== null;
  // Looked at again after each answer, so the bar is high: at 0.01 one in five steady forecasters was accused within 100 questions.
  const recent = r.items.filter((x) => x.pairs).slice(-40), now = recent.length === 40 && r.items.filter((x) => x.pairs).length >= 60 ? calibration(recent) : null;
  return { by: cut(by, 40), n: r.n, gain: r3(c.gain), low: r3(c.low), high: r3(c.high), verdict: c.verdict, need: c.need, judged: Math.round(c.n), calibration: { verdict: cal.verdict, n: Math.round(cal.n), need: cal.need ?? null, a: r3(cal.a), b: r3(cal.b), says: judged ? says(cal) : null },
    ranges: r.coverage && { n: Math.round(r.coverage.n), share: r3(r.coverage.share), verdict: r.coverage.verdict }, slip: now && now.pValue < 0.002 ? now.verdict : null, bins: cal.bins.map((x) => [r3(x.said), r3(x.came), Math.round(x.n * 10) / 10, r3(x.range[0]), r3(x.range[1])]) };
}
/** The verdict as one example: when it says 80%, how often does it happen? At 20% instead when the error is there. */
function says({ a, b, verdict }) {
  const at = (p) => expit(a + b * logit(p)), high = at(0.8), low = at(0.2), off = verdict === "overconfident" ? [0.8 - high, low - 0.2] : verdict === "underconfident" ? [high - 0.8, 0.2 - low] : [1, 0];
  return off[0] >= off[1] ? [0.8, r3(high)] : [0.2, r3(low)];
}
export function view(b, now, series = []) {
  const all = [...b.questions.values()], open = all.filter((q) => !q.resolution), done = all.filter((q) => q.resolution && q.resolution.outcome !== "void"), names = forecasters(done).map((by) => ({ by, n: done.filter((q) => q.forecasts.some((f) => f.by === by)).length })).sort((x, y) => y.n - x.n).slice(0, 10), rows = names.length + (names.length > 1 ? 1 : 0);
  const people = names.map(({ by }) => person(all, by, rows)).filter((p) => p.n).sort((a, z) => (z.verdict === "too few" ? -9 : z.gain ?? -9) - (a.verdict === "too few" ? -9 : a.gain ?? -9)).map(({ bins, ...p }) => p);
  const whole = person(together(done.filter((q) => q.forecasts.length)), TOGETHER, rows);
  const list = open.map((q) => {
    const { now: said, latest, id, topic, type, closed, due, late, blind, stale } = questionRow(b, q, now), f = blind ? null : current(q), top = f?.probs && Object.entries(f.probs).sort((x, y) => y[1] - x[1])[0][0], last = blind ? null : q.forecasts.at(-1);
    return { id, topic: cut(topic, 40), type, text: cut(q.text, 300), unit: q.unit ? cut(q.unit, 30) : null, closed, due, late, blind, stale, asked: Date.parse(q.at), close: Date.parse(q.close), answer: Date.parse(q.resolve), rules: cut(q.rules, 260), source: cut(q.source, 100), base: q.base && !blind ? point(q.base, top) : null, market: blind ? null : r3(q.prices.at(-1)?.p),
      now: f && { by: cut(said.by, 40), v: point(f, top), option: top ? cut(top, 80) : null, others: f.probs ? Object.entries(f.probs).filter(([o]) => o !== top).sort((x, y) => y[1] - x[1]).slice(0, 4).map(([o, p]) => [cut(o, 60), r3(p)]) : [] },
      why: last?.why ? cut(last.why, 200) : null, latest: latest.slice(-6).map((x) => ({ by: cut(x.by, 40), text: cut(x.text, 120) })), course: blind ? [] : thin(course(q, top), 25) };
  }).sort((a, z) => (z.due - a.due) || a.answer - z.answer);
  const last = (q, by) => q.forecasts.filter((f) => f.by === by && f.at <= (q.resolution.known ?? q.close)).at(-1), seen = new Set();
  const surprises = done.filter((q) => q.type === "yesno" || q.type === "choice").flatMap((q) => forecasters([q]).flatMap((by) => { const f = last(q, by); if (!f) return []; const right = q.type === "yesno" ? (q.resolution.outcome ? f.p : 1 - f.p) : f.probs[q.resolution.outcome]; return [{ id: q.id, text: cut(q.text, 200), by: cut(by === "team:pool" ? "the team" : by, 40), gave: r3(right), answer: cut(outcomeText(q, q.resolution.outcome), 60) }]; })).filter((x) => x.gave < 0.3).sort((a, z) => a.gave - z.gave).filter((x) => !seen.has(x.id) && seen.add(x.id)).slice(0, 5);
  const decisions = [...b.decisions.values()].filter((d) => !d.closed).slice(-6).map((d) => ({ id: d.id, title: cut(d.title, 160), pick: d.result.pick, decision: d.decision }));
  return { asked: all.length, open: list, resolved: done.length, needs: { calibration: MIN_CALIBRATION, verdict: MIN }, whole: whole.n ? whole : null, people, surprises, decisions, series: series.slice(0, 4) };
}
/** Cuts what matters least until it fits what MnM takes. */
export function fitSize(data, max = 47000) {
  const size = () => Buffer.byteLength(JSON.stringify(data)), plain = (from) => { for (const q of data.open.slice(from)) { q.course = q.course.slice(-1); q.latest = []; q.rules = ""; q.source = ""; q.why = null; } };
  const steps = [() => data.series.splice(2), () => plain(12), () => data.open.splice(40), () => data.people.splice(6), () => data.open.splice(20), () => plain(6), () => data.series.splice(0), () => data.decisions.splice(2), () => data.people.splice(3), () => data.open.splice(6)];
  for (const s of steps) { if (size() <= max) break; s(); data.trimmed = true; }
  return data;
}
