// Turns the lab's records into what the dashboard shows and what is worth a warning. No clock and no files of its own, so it can be tested.
import { fallen, layers, next, RANK, settle, unstated, why } from "./skill/lib/graph.mjs";
import { board } from "./skill/extremal.mjs";

const DAY = 86400000, ROOM = 47000;
export const plain = (t, most) => { const s = String(t ?? "").replace(/[\p{Cc}\p{Cf}\u2028\u2029\s]+/gu, " ").trim(); return s.length > most ? `${s.slice(0, most - 3)}...` : s; };
const some = (list, n = 3) => (list.length > n ? `${list.slice(0, n).join(", ")} and ${list.length - n} more` : list.join(", "));
const time = (t) => Date.parse(t) || 0, newest = (a, b) => time(b.at) - time(a.at);

/** One map for the screen. */
export function chart(m, words = 200) {
  const at = settle(m.lemmas), goal = m.lemmas[m.goal] ? m.goal : Object.keys(m.lemmas)[0], steps = next(m.lemmas, goal), broke = fallen(m.lemmas), odd = unstated(m.lemmas);
  const count = {};
  for (const id of Object.keys(m.lemmas)) count[at[id].real] = (count[at[id].real] ?? 0) + 1;
  // A big map shows the claim's own lemmas, the nearest first.
  let keep = m.lemmas;
  const ids = Object.keys(m.lemmas);
  if (ids.length > 60) { const near = [], seen = new Set([goal]); for (let row = [goal]; row.length;) { near.push(...row); row = [...new Set(row.flatMap((id) => m.lemmas[id].needs ?? []))].filter((n) => m.lemmas[n] && !seen.has(n)); row.forEach((n) => seen.add(n)); } keep = Object.fromEntries(near.slice(0, 60).map((id) => [id, m.lemmas[id]])); }
  return {
    name: m.name, claim: plain(m.claim, 400), goal, state: at[goal]?.real ?? "open", own: at[goal]?.own ?? "open", because: at[goal]?.because ?? [], assumes: at[goal]?.assumes ?? [], count, hidden: ids.length - Object.keys(keep).length,
    at: ids.map((id) => m.lemmas[id].at).sort().at(-1) ?? m.at, rows: layers(keep),
    nodes: Object.fromEntries(Object.entries(keep).map(([id, l]) => [id, { text: plain(l.statement, words), own: at[id].own, real: at[id].real, because: at[id].because, needs: (l.needs ?? []).filter((n) => keep[n]), by: plain(l.by, 30), at: l.at,
      evidence: l.evidence ? { id: plain(l.evidence.id, 30), tool: plain(l.evidence.tool, 20), claim: plain(l.evidence.claim, words) } : null, why: plain(l.why, words), stated: (l.stated ?? []).map((s) => plain(s.what, 160)), read: (l.agreed ?? []).map((a) => plain(a.by, 30)) }])),
    next: steps.slice(0, 4).map((s) => ({ id: s.id, state: s.state, why: why(s), text: plain(m.lemmas[s.id].statement, 160) })),
    broke: broke.map((b) => ({ id: b.id, on: b.broken })), unstated: odd.slice(0, 6).map((u) => ({ id: u.id, what: plain(u.what, 200) })), unstatedAll: odd.length,
  };
}

/** `now`: a time in ms. Old troubles stop warning after two weeks without a change. */
export function judge({ maps = [], bounds = [], found = [], sequences = [], activity = [], demo = false, real = null }, now) {
  const last = (m) => Object.values(m.lemmas).reduce((t, l) => Math.max(t, time(l.at)), time(m.at)), whole = maps.filter((m) => m.lemmas && Object.keys(m.lemmas).length).sort((a, b) => last(b) - last(a));
  const build = (words) => whole.slice(0, 6).map((m) => chart(m, words));
  let charts = build(200);
  const limits = board(bounds), all = { maps: whole.length, settled: limits.filter((b) => b.settled).length, bounds: limits.length, found: found.length, sequences: sequences.length };
  const hits = [...found].sort(newest), named = [...sequences].sort(newest), done = [...activity].sort(newest);
  const pack = (nMaps, n) => ({
    demo, counts: all, maps: charts.slice(0, nMaps), moreMaps: Math.max(0, whole.length - nMaps),
    bounds: limits.slice(0, n).map((b) => ({ ...b, problem: plain(b.problem, 60), means: plain(b.means, 100), history: b.history.slice(-24), trail: undefined, low: b.low && { ...b.low, source: plain(b.low.source, 80) }, high: b.high && { ...b.high, source: plain(b.high.source, 80) } })),
    found: hits.slice(0, n).map((f) => ({ claim: plain(f.claim, 160), where: plain(f.where, 100), case: plain(f.case, 160), how: plain(f.how, 60), exact: f.exact !== false, smallest: !!f.smallest, at: f.at, by: plain(f.by, 30), evidence: plain(f.evidence, 30) })),
    sequences: named.slice(0, n).map((s) => ({ terms: plain(s.terms, 90), id: /^A\d{6,7}$/.test(s.id ?? "") ? s.id : "", name: plain(s.name, 120), via: plain(s.via, 40), rule: plain(s.rule, 140), held: Number(s.held) || 0, at: s.at })),
    activity: done.slice(0, 14).map((a) => ({ at: a.at, tool: plain(a.tool, 12), verdict: plain(a.verdict, 12), text: plain(a.text, 150), by: plain(a.by, 30) })),
  });
  let data = pack(4, 12);
  for (const [m, n, words] of [[3, 10, 140], [2, 8, 90], [1, 6, 60], [1, 4, 30]]) { if (JSON.stringify(data).length <= ROOM) break; charts = build(words); data = pack(m, n); }

  const say = (level, text) => ({ level, text: plain(text, 200), data });
  if (demo) return real && real.level !== "ok" ? say(real.level, real.text) : say("ok", "This is example data. Your own records are safe and come back when you remove it.");
  const clash = limits.find((b) => b.clash);
  if (clash) return say("bad", `The bounds of ${clash.problem} contradict each other: at least ${clash.lower} and at most ${clash.upper}. One of them is wrong.`);
  const live = charts.filter((c) => now - time(c.at) < 14 * DAY);
  for (const c of live) if (c.broke.length) return say("warn", `${c.name}: ${some([...new Set(c.broke.flatMap((b) => b.on))])} broke, and ${some(c.broke.map((b) => b.id))} rest${c.broke.length === 1 ? "s" : ""} on it.`);
  for (const c of live) if (c.unstated.length) return say("warn", `${c.name}: ${c.unstated[0].id} rests on something nobody stated: ${c.unstated[0].what}`);
  const parts = [];
  if (charts[0]) { const c = charts[0], total = Object.values(c.count).reduce((a, b) => a + b, 0); parts.push(`${c.name}: the claim is ${c.state}${c.assumes.length ? " under assumptions" : ""}, ${c.count.proved ?? 0} of ${total} parts proved`); }
  if (found.length) parts.push(`${found.length} claim${found.length === 1 ? "" : "s"} broken`);
  if (limits.length) parts.push(`${all.settled} of ${limits.length} bound problems settled`);
  if (sequences.length) parts.push(`${sequences.length} sequence${sequences.length === 1 ? "" : "s"} or constants named`);
  return say("ok", parts.length ? `${parts.join("; ")}.` : "No maths yet.");
}
export { RANK };
