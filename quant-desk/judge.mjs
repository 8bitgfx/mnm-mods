// What the watch says about the desk's records. No clock and no files of its own, so it can be tested.
import { DAY, days, decay, limits, value } from "./skill/book.mjs";

const SHOWN = 40, HOUR = 3600000;
const plain = (t, most) => String(t ?? "").replace(/[\p{Cc}\p{Cf}\s]+/gu, " ").trim().slice(0, most);
const n = (x, d = 4) => (Number.isFinite(x) ? Number(x.toPrecision(d)) : null);
const thin = (all, most) => { const x = (Array.isArray(all) ? all : []).filter(Number.isFinite); return x.length <= most ? x.map((v) => n(v)) : Array.from({ length: most }, (_, i) => n(x[Math.round((i * (x.length - 1)) / (most - 1))])); };
/** The same places of a list that `thin` takes, for the days that belong to a curve. */
const spread = (all, most) => (all.length <= most ? all : Array.from({ length: most }, (_, i) => all[Math.round((i * (all.length - 1)) / (most - 1))]));
const pct = (x) => `${(100 * x).toFixed(Math.abs(x) < 0.1 ? 1 : 0)}%`;
const KINDS = ["real", "unproven", "luck", "broken"], STEP = { "1h": 1, "4h": 4, "1d": 24, "1w": 168 };

/** The value of the whole book day by day. A strategy counts with its capital until its first mark. */
function together(papers) {
  const lists = papers.map((p) => ({ capital: p.capital, marks: days(p.marks) })), all = [...new Set(lists.flatMap((l) => l.marks.map((m) => m.day)))].sort(), at = lists.map(() => 0);
  return all.map((day) => ({ day, equity: lists.reduce((sum, l, i) => { while (l.marks[at[i]]?.day <= day) at[i]++; return sum + (l.marks[at[i] - 1]?.equity ?? l.capital); }, 0) }));
}

/**
 * records: { verdicts, papers (with fills and marks), prices, targets, limits, graves, datasets, tries }. failed: symbols without a price just now.
 * Returns { level, text, data } as MnM wants it.
 */
export function judge({ records, now, failed = [] }) {
  const { verdicts = [], papers = [], prices = {}, targets = {}, graves = [], datasets = [], tries = 0 } = records, notes = [];
  /** `ask` is what to do about it: words for an agent, or that it settles by itself. */
  const say = (level, text, ask) => notes.push({ level, text: plain(text, 200), ask: plain(ask, 200) });
  const active = papers.filter((p) => !p.stopped), values = new Map(papers.map((p) => [p.id, value(p.capital, p.fills, prices)]));
  const stale = (records.limits?.stale_hours > 0 ? records.limits.stale_hours : 36) * HOUR;

  const life = (p) => {
    const before = notes.length;
    const v = values.get(p.id), marks = days(p.marks), d = decay(marks, p.expect), t = targets[p.id];
    if (!p.stopped) {
      if (d.state === "faded") say("warn", `${p.name}: the edge has faded. ${d.days} days on paper look more like no edge than like the backtest`, `Tell an agent: Stop ${p.name} and find out why`);
      if (d.state === "too deep") say("warn", `${p.name}: its paper drawdown of ${pct(-d.drawdown)} is deeper than 99 of 100 healthy runs`, `Tell an agent: Stop ${p.name} and find out why`);
      if (v.costBp > 1.5 * (p.expect?.cost_bp ?? Infinity) && p.fills.length >= 20) say("warn", `${p.name}: each trade costs ${v.costBp.toFixed(0)} bp, the backtest counted ${p.expect.cost_bp.toFixed(0)}`, `Tell an agent: Judge ${p.name} again with the costs it really has`);
      const old = v.rows.filter((r) => !(now - (r.at ?? 0) < stale + (r.source === "yahoo" || r.source === "fx" ? 3 * DAY : 0)));
      if (old.length) say("warn", `${p.name}: the price of ${old.slice(0, 3).map((r) => r.symbol).join(", ")} is old, so its value is too`, "New prices are tried every 5 minutes. If it stays, tell an agent: Find out why there is no new price");
      const step = (STEP[p.interval] ?? 24) * HOUR;
      if (t && now - Date.parse(t.bar_end) > 3 * step + stale) say("warn", `${p.name}: its signal is from ${String(t.bar_end).slice(0, 10)}`, `Tell an agent: Get fresh data for ${p.name} and rebalance it on paper`);
      else if (!t && p.fills.length === 0 && now - Date.parse(p.started) > 3 * DAY) say("warn", `${p.name} is on paper but never traded`, `Tell an agent: Work out today's weights for ${p.name} and fill them on paper`);
    }
    return { stopped: !!p.stopped, look: notes.length > before, since: p.started?.slice(0, 10), days: d.days, state: p.stopped ? "stopped" : d.state, score: n(d.score ?? 0, 3), alarm: d.limit ?? null, live: n(d.live), promised: n(d.promised), need: d.need ?? null, capital: p.capital, equity: n(v.equity, 8), profit: n(v.equity / p.capital - 1), curve: thin(marks.map((m) => m.equity / p.capital), 60), began: marks[0]?.day ?? null, last: marks.at(-1)?.day ?? null, fills: p.fills.length, costBp: n(v.costBp, 3), costPlan: n(p.expect?.cost_bp, 3) };
  };
  const rank = (s) => (s.paper && !s.paper.stopped ? (s.paper.look ? -1 : 0) : s.killed ? 9 : 1 + KINDS.indexOf(s.kind));
  const known = new Map(papers.map((p) => [p.id, p])), sheets = verdicts.map((v) => {
    const m = v.measures ?? {}, p = known.get(v.id); known.delete(v.id);
    return {
      id: v.id, name: plain(v.name, 50), idea: plain(v.idea, 160), kind: KINDS.includes(v.kind) ? v.kind : "unproven", cause: plain(v.cause, 30), why: (v.reasons ?? []).slice(0, 4).map((r) => plain(r, 260)), good: (v.good ?? []).slice(0, 4).map((r) => plain(r, 200)), change: plain(v.change, 240), killed: v.killed?.slice(0, 10) ?? null, at: v.at?.slice(0, 20) ?? null, data: plain(v.data, 40), from: v.from, to: v.to,
      sharpe: n(m.sharpe, 3), low: n(m.interval?.[0], 3), high: n(m.interval?.[1], 3), chance: n(m.dsr, 3), hurdle: n(m.hurdle, 3), trials: m.trials ?? null, cagr: n(v.metrics?.cagr, 3), dd: n(v.metrics?.max_drawdown, 3), late: n(v.stress?.["one bar late"], 3), double: n(v.stress?.["costs x2"], 3), before: n(v.gross_sharpe, 3), capacity: v.capacity?.halves_at ?? null,
      equity: thin(v.equity, 80), bench: thin(v.bench, 80), down: thin(v.drawdown, 80), paper: p ? life(p) : null,
    };
  });
  for (const p of known.values()) sheets.push({ id: p.id, name: plain(p.name, 50), kind: KINDS.includes(p.verdict) ? p.verdict : "unproven", why: [], good: [], equity: [], bench: [], down: [], paper: life(p) });
  sheets.sort((a, b) => rank(a) - rank(b) || (a.at < b.at ? 1 : -1));

  // The whole paper book against its limits.
  let book = null;
  if (active.length) {
    const curve = together(active), capital = active.reduce((s, p) => s + p.capital, 0), equity = active.reduce((s, p) => s + values.get(p.id).equity, 0), today = new Date(now).toISOString().slice(0, 10), before = curve.findLast((c) => c.day < today)?.equity ?? capital;
    const by = new Map(); for (const p of active) for (const r of values.get(p.id).rows) { const x = by.get(r.symbol) ?? { symbol: plain(r.symbol, 20), qty: 0, worth: 0, profit: 0, price: r.price, at: r.at, who: [] }; x.qty += r.qty; x.worth += r.worth; x.profit += r.profit; x.who.push(plain(p.name, 30)); by.set(r.symbol, x); }
    const rows = [...by.values()].sort((a, b) => Math.abs(b.worth) - Math.abs(a.worth)), top = Math.max(capital, ...curve.map((c) => c.equity)), share = (x) => (equity > 0 ? x / equity : 0);
    const now_ = { drawdown: Math.min(0, equity / top - 1), day: before > 0 ? equity / before - 1 : 0, gross: share(rows.reduce((s, r) => s + Math.abs(r.worth), 0)), net: share(rows.reduce((s, r) => s + r.worth, 0)), biggest: share(Math.max(0, ...rows.map((r) => Math.abs(r.worth)))) }, lines = limits(now_, records.limits);
    for (const l of lines) if (l.level === "bad" || l.level === "warn") say(l.level, `Over a limit: ${l.name.toLowerCase()} is ${pct(l.is)}, the most is ${pct(l.most)}`, ["Drawdown", "Loss today"].includes(l.name) ? "Tell an agent: Show me what lost the money on paper, and whether to go on" : "Tell an agent: Bring the paper book back inside its limits");
    const past = curve.filter((c) => c.day < today);
    book = { capital, equity: n(equity, 8), ...Object.fromEntries(Object.entries(now_).map(([k, v]) => [k, n(v)])), curve: spread([...past.map((c) => n(c.equity / capital, 7)), n(equity / capital, 7)], 120), days: spread([...past.map((c) => c.day), today], 120), since: curve[0]?.day ?? null, limits: lines.map((l) => ({ ...l, is: n(l.is) })), positions: rows.slice(0, 25).map((r) => ({ ...r, qty: n(r.qty, 5), worth: n(r.worth, 6), profit: n(r.profit, 5), share: n(share(r.worth), 3), price: n(r.price, 6), who: r.who.slice(0, 3) })), more: Math.max(0, rows.length - 25) };
  }
  if (failed.length) say("warn", `No price just now for ${failed.slice(0, 4).join(", ")}`, "It is tried again in 5 minutes. Until then the last price counts");
  // Only data that something on paper lives on is worth an alarm; the rest is shown.
  const problems = datasets.flatMap((d) => (d.problems ?? []).map((p) => ({ data: plain(d.name, 40), level: p.level === "bad" ? "bad" : "warn", text: plain(p.text, 200) }))).sort((a, b) => (a.level === b.level ? 0 : a.level === "bad" ? -1 : 1));

  const data = {
    empty: !sheets.length && !graves.length && !datasets.length && !tries, tries, notes: notes.sort((a, b) => (a.level === b.level ? 0 : a.level === "bad" ? -1 : 1)).slice(0, 8), book, strategies: sheets.slice(0, SHOWN), latest: sheets.filter((s) => s.at).reduce((a, b) => (a && a.at >= b.at ? a : b), null)?.id ?? null, more: Math.max(0, sheets.length - SHOWN),
    count: Object.fromEntries(KINDS.map((k) => [k, sheets.filter((s) => s.kind === k && !s.killed).length])), graves: graves.slice().sort((a, b) => (a.at < b.at ? 1 : -1)).slice(0, 20).map((g) => ({ at: String(g.at).slice(0, 10), name: plain(g.name, 60), why: plain(g.why, 260), cause: plain(g.cause, 30) })), buried: graves.length, problems: problems.slice(0, 10), problemsMore: Math.max(0, problems.length - 10), datasets: datasets.length,
  };
  // MnM takes 50 KB. Too much? The last strategies lose their details first, then their place; the ones on paper stand in front.
  const big = () => Buffer.byteLength(JSON.stringify(data)) > 46000;
  for (let i = data.strategies.length - 1; i > 0 && big(); i--) { const s = data.strategies[i]; data.strategies[i] = { ...s, brief: true, idea: s.idea?.slice(0, 80), why: s.why.slice(0, 1), good: [], change: "", equity: thin(s.equity, 24), bench: [], down: [], paper: s.paper && { ...s.paper, curve: [] } }; }
  while (data.strategies.length > 1 && big()) { data.strategies.pop(); data.more++; }
  const level = notes.some((x) => x.level === "bad") ? "bad" : notes.length ? "warn" : "ok", c = data.count;
  const fine = data.empty ? "Nothing researched yet" : `${[active.length && `${active.length} on paper, ${pct(book.equity / book.capital - 1)} so far`, c.real && `${c.real} real edge${c.real > 1 ? "s" : ""}`, c.unproven && `${c.unproven} unproven`, `${tries} tries, ${graves.length} killed`].filter(Boolean).join(". ")}`;
  return { level, text: plain(notes.length ? `${data.notes[0].text}${notes.length > 1 ? `. ${notes.length - 1} more` : ""}` : fine, 200), data };
}
