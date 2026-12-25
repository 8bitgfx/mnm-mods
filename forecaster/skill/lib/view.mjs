// What the dashboard shows, worked out from the book. No clock and no files here, so it can be tested.
import { mean } from "./stats.mjs";
import { openRound } from "./book.mjs";
import { current } from "./pool.mjs";
import { outcomeText, valueText } from "./questions.mjs";
import { calibration, forecasters, report } from "./score.mjs";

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

function person(all, by, rows) {
  const r = report(all, by, { rows }), c = r.chances, cal = r.calibration, scored = r.items.filter((x) => x.log !== undefined && x.base !== null);
  let mine = 0, base = 0;
  const course = scored.map((x, i) => { mine += x.loss; base += x.base; return [Date.parse(x.at), r3(mine / (i + 1)), r3(base / (i + 1))]; }).slice(4);
  const topics = [...new Set(scored.map((x) => x.topic))].map((topic) => { const s = scored.filter((x) => x.topic === topic); return { topic: cut(topic, 24), n: s.length, brier: r3(mean(s.map((x) => x.loss))), base: r3(mean(s.map((x) => x.base))) }; }).sort((a, b) => b.n - a.n).slice(0, 5);
  // Looked at again after each answer, so the bar is high: at 0.01 one in five steady forecasters was accused within 100 questions.
  const recent = r.items.filter((x) => x.pairs).slice(-40), now = recent.length === 40 && r.items.filter((x) => x.pairs).length >= 60 ? calibration(recent) : null;
  return { by: cut(by, 40), n: r.n, brier: r3(c.loss), base: r3(c.base), gain: r3(c.gain), low: r3(c.low), high: r3(c.high), verdict: c.verdict, why: c.why, log: r3(r.log), sharp: r3(cal.sharpness), calibration: cal.verdict, calibrationWhy: cal.why, curve: cal.bins.map((x) => [r3(x.said), r3(x.came), Math.round(x.n * 10) / 10, r3(x.range[0]), r3(x.range[1])]), coverage: r.coverage && { n: r.coverage.n, share: r3(r.coverage.share), verdict: r.coverage.verdict, why: r.coverage.why }, course: thin(course, 40), topics,
    slip: now && now.pValue < 0.002 ? now.verdict : null };
}
export function view(b, now, series = []) {
  const all = [...b.questions.values()], open = all.filter((q) => !q.resolution), done = all.filter((q) => q.resolution && q.resolution.outcome !== "void"), names = forecasters(done).map((by) => ({ by, n: done.filter((q) => q.forecasts.some((f) => f.by === by)).length })).sort((x, y) => y.n - x.n).slice(0, 10);
  const people = names.map(({ by }) => person(all, by, names.length)).filter((p) => p.n).sort((a, z) => (z.verdict === "too few" ? -9 : z.gain ?? -9) - (a.verdict === "too few" ? -9 : a.gain ?? -9));
  const rows = open.map((q) => {
    const row = questionRow(b, q, now), tracks = row.blind || q.type !== "yesno" ? [] : row.latest.slice(-3).map(({ by }) => ({ by: cut(by, 40), points: thin(q.forecasts.filter((f) => f.by === by).map((f) => [Date.parse(f.at), r3(f.p)]), 25) }));
    return { ...row, latest: row.latest.slice(-6).map((f) => ({ ...f, by: cut(f.by, 40), text: cut(f.text, 120) })), text: cut(q.text, 220), rules: cut(q.rules, 260), source: cut(q.source, 100), asked: Date.parse(q.at), close: Date.parse(q.close), answer: q.resolve.slice(0, 10), base: q.base ? cut(valueText(q, q.base), 80) : null, market: row.blind ? null : r3(q.prices.at(-1)?.p), tracks };
  }).sort((a, z) => (z.due - a.due) || a.close - z.close);
  const last = (q, by) => q.forecasts.filter((f) => f.by === by && f.at <= (q.resolution.known ?? q.close)).at(-1);
  const surprises = done.filter((q) => q.type === "yesno" || q.type === "choice").flatMap((q) => forecasters([q]).flatMap((by) => { const f = last(q, by); if (!f) return []; const right = q.type === "yesno" ? (q.resolution.outcome ? f.p : 1 - f.p) : f.probs[q.resolution.outcome]; return [{ id: q.id, text: cut(q.text, 160), by: cut(by, 40), gave: r3(right), answer: outcomeText(q, q.resolution.outcome) }]; })).filter((x) => x.gave < 0.3).sort((a, z) => a.gave - z.gave).slice(0, 6);
  const changes = open.filter((q) => q.type === "yesno" && !openRound(b, q)).flatMap((q) => forecasters([q]).flatMap((by) => { const f = q.forecasts.filter((x) => x.by === by); return f.slice(1).map((x, i) => ({ id: q.id, text: cut(q.text, 140), by: cut(by, 40), from: r3(f[i].p), to: r3(x.p), at: Date.parse(x.at), why: cut(x.why, 160) })); })).filter((x) => Math.abs(x.to - x.from) >= 0.05).sort((a, z) => z.at - a.at).slice(0, 6);
  const decisions = [...b.decisions.values()].filter((d) => !d.closed).slice(-6).map((d) => ({ id: d.id, title: cut(d.title, 160), pick: d.result.pick, decision: d.decision }));
  return { asked: all.length, open: rows, resolved: done.length, people, surprises, changes, decisions, series: series.slice(0, 4) };
}
/** Cuts what matters least until it fits what MnM takes. */
export function fitSize(data, max = 47000) {
  const size = () => Buffer.byteLength(JSON.stringify(data)), steps = [() => data.series.splice(2), () => { for (const q of data.open.slice(12)) { q.tracks = []; q.rules = ""; } }, () => data.open.splice(40), () => data.people.splice(6), () => { for (const q of data.open) q.tracks = []; }, () => data.open.splice(15), () => data.series.splice(0), () => data.decisions.splice(2), () => data.people.splice(3), () => data.open.splice(6)];
  for (const s of steps) { if (size() <= max) break; s(); data.trimmed = true; }
  return data;
}
