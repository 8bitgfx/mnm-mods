// What the book means for the user right now: one line and a level. No clock and no files, so it can be tested.
import { openRound, START, state, verify } from "./skill/lib/book.mjs";
import { decide } from "./skill/lib/decide.mjs";
import { current } from "./skill/lib/pool.mjs";
import { fitSize, view } from "./skill/lib/view.mjs";

const many = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;
/** A decision with today's chances, when its outcomes follow questions of the book. */
function fresh(b, d) {
  let moved = false;
  const outcomes = d.decision.outcomes.map((o) => {
    const [id, ...opt] = String(o.from ?? "").trim().split(/\s+/), q = b.questions.get(id.toUpperCase()), want = opt.join(" ").toLowerCase();
    if (!q || openRound(b, q)) return o;
    const f = current(q), k = f?.probs && Object.keys(f.probs).find((x) => x.toLowerCase() === want), p = f?.p !== undefined ? (want === "no" ? 1 - f.p : f.p) : k ? f.probs[k] : o.p;
    if (p !== o.p) moved = true;
    return { ...o, p };
  });
  try {
    const r = decide({ ...d.decision, outcomes: moved ? outcomes : d.decision.outcomes }), info = r.info[0];
    return { id: d.id, title: d.title, unit: d.decision.unit ?? "", pick: r.pick, was: d.pick === r.pick ? null : d.pick, verdict: r.verdict, options: r.options.map((o) => ({ name: o.name, value: Number(o.worth.toPrecision(5)), worst: o.worst })), flip: r.flip && { name: r.flip.name, at: r.flip.at, p: r.flip.p, to: r.flip.to }, info: info ? { name: info.name, worth: Number(info.worth.toPrecision(4)), cost: info.cost, limit: info.limit } : null };
  } catch { return { id: d.id, title: d.title, unit: "", pick: d.pick, was: null, verdict: "its chances no longer add up to 100%: work it out again", options: [], flip: null, info: null }; }
}
/** `entries`: the real book. `demo`: the example book or null. `memory`: what the last look gave back. */
export function judge({ entries, demo = null, series = [], demoSeries = [], memory = {}, now }) {
  const check = verify(entries, memory.head), b = state(entries), mine = view(b, now, series), notes = [];
  let level = "ok";
  const add = (l, text) => { if (l === "bad" || level === "ok") level = l; notes.push([l === "bad" ? 0 : 1, text]); };
  if (!check.ok) add("bad", `The forecast book was altered: ${check.problems[0].why}`);
  const due = mine.open.filter((q) => q.due), stale = mine.open.filter((q) => q.stale), slips = mine.people.filter((p) => p.slip), turned = (mine.decisions = mine.decisions.map((d) => fresh(b, d))).filter((d) => d.was);
  if (due.length) add("warn", `${many(due.length, "question")} due for an answer (${due.slice(0, 3).map((q) => q.id).join(", ")}${due.length > 3 ? ", ..." : ""})`);
  if (slips.length) add("warn", `${slips[0].by} has lately been ${slips[0].slip}`);
  if (turned.length) add("warn", `The forecast now changes decision ${turned[0].id} to "${turned[0].pick}"`);
  if (stale.length) add("warn", `${many(stale.length, "forecast")} not looked at for long (${stale.slice(0, 3).map((q) => q.id).join(", ")})`);
  const quiet = mine.asked ? `${many(mine.open.length, "open question")}, ${mine.resolved} resolved${mine.people[0] && mine.people[0].verdict === "better" ? `, best: ${mine.people[0].by}` : ""}` : "No forecasts yet";
  const text = notes.length ? notes.sort((a, z) => a[0] - z[0]).map((n) => n[1]).join(". ") : quiet;
  let shown = mine;
  if (demo) { const d = state(demo); shown = view(d, now, demoSeries); shown.decisions = shown.decisions.map((x) => fresh(d, x)); }
  const data = fitSize({ demo: Boolean(demo), own: mine.asked, altered: check.ok ? null : check.problems.slice(0, 3), head: check.head === START ? null : check.head.slice(0, 16), notes: notes.map((n) => n[1].slice(0, 200)), now, ...shown });
  // A cut book has to stay a warning, so the old head is kept until the book fits again.
  return { status: { level, text: (demo ? `Demo on the dashboard. ${text}` : text).slice(0, 200), data }, memory: { head: check.ok ? (check.head === START ? "" : check.head) : memory.head ?? "" } };
}
