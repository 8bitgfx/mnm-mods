// The sums of the paper book: positions, profit, limits, and whether an edge is fading. No clock, no files, no network, so it can be tested.
export const DAY = 86400000, ALARM = 4;
const sum = (all) => all.reduce((a, b) => a + b, 0);

/** Average-cost bookkeeping. A fill: { symbol, qty (minus sells), price, fee, mid }. */
export function positions(fills) {
  const book = new Map(); let realized = 0, fees = 0, traded = 0, slip = 0, slipped = 0;
  for (const f of fills) {
    if (!(f.price > 0) || !Number.isFinite(f.qty) || f.qty === 0) continue;
    const p = book.get(f.symbol) ?? { symbol: f.symbol, source: f.source, qty: 0, avg: 0 }, same = p.qty === 0 || Math.sign(p.qty) === Math.sign(f.qty);
    if (same) p.avg = (p.avg * Math.abs(p.qty) + f.price * Math.abs(f.qty)) / (Math.abs(p.qty) + Math.abs(f.qty));
    else {
      const closed = Math.min(Math.abs(f.qty), Math.abs(p.qty));
      realized += closed * (f.price - p.avg) * Math.sign(p.qty);
      if (Math.abs(f.qty) > Math.abs(p.qty)) p.avg = f.price; // it went through zero to the other side
    }
    p.qty += f.qty; p.source = f.source ?? p.source;
    if (Math.abs(p.qty * f.price) < 1e-9) { p.qty = 0; p.avg = 0; }
    book.set(f.symbol, p);
    fees += f.fee ?? 0; traded += Math.abs(f.qty * f.price);
    if (f.mid > 0) { slip += Math.abs(f.qty) * (f.price - f.mid) * Math.sign(f.qty) + (f.fee ?? 0); slipped += Math.abs(f.qty * f.mid); }
  }
  return { open: [...book.values()].filter((p) => p.qty !== 0), realized, fees, traded, costBp: slipped ? (slip / slipped) * 1e4 : null };
}

/** What the book is worth. prices: { "source:SYMBOL": { price, at } }. */
export function value(capital, fills, prices) {
  const b = positions(fills), rows = b.open.map((p) => { const q = prices[`${p.source}:${p.symbol}`], price = q?.price ?? p.avg; return { ...p, price, at: q?.at ?? null, worth: p.qty * price, profit: p.qty * (price - p.avg) }; });
  const equity = capital + b.realized - b.fees + sum(rows.map((r) => r.profit));
  return { equity, rows, realized: b.realized, fees: b.fees, traded: b.traded, costBp: b.costBp, gross: equity > 0 ? sum(rows.map((r) => Math.abs(r.worth))) / equity : 0, net: equity > 0 ? sum(rows.map((r) => r.worth)) / equity : 0, biggest: equity > 0 ? Math.max(0, ...rows.map((r) => Math.abs(r.worth))) / equity : 0 };
}

/** One mark a day, the last one; oldest first. A lost day only makes a longer step. */
export function days(marks) {
  const last = new Map();
  for (const m of marks) if (Number.isFinite(m?.equity) && /^\d{4}-\d\d-\d\d$/.test(m.day ?? "")) { const was = last.get(m.day); if (!was || m.at >= was.at) last.set(m.day, m); }
  return [...last.values()].sort((a, b) => (a.day < b.day ? -1 : 1));
}
export function returns(list) {
  return list.slice(1).map((m, i) => ({ r: list[i].equity > 0 ? m.equity / list[i].equity - 1 : 0, k: Math.max(1, Math.round((Date.parse(m.day) - Date.parse(list[i].day)) / DAY)) }));
}

/**
 * Is the edge still there? Page's sequential test: each day adds the log of how much better "no edge at all" explains the day than "as the backtest
 * promised", never below zero; at ALARM it is called. It can be looked at every day without the false alarms of looking often.
 * expect: { mean, sd } a day and { drawdowns: [[days, depth]] } from the judge.
 */
export function decay(list, expect) {
  const r = returns(list), n = sum(r.map((x) => x.k));
  if (!expect || !(expect.sd > 0) || !(expect.mean > 0)) return { state: "no expectation", days: n };
  // Live swings wider than promised count as they are: fewer false alarms.
  const own = r.length >= 30 ? Math.sqrt(sum(r.map((x) => x.r ** 2 / x.k)) / r.length) : 0, sd = Math.max(expect.sd, own), mu = expect.mean;
  let s = 0; const path = [];
  for (const x of r) { s = Math.max(0, s + (x.k * mu * mu - 2 * x.r * mu) / (2 * sd * sd)); path.push(s); }
  let top = 1, value = 1, low = 0; const start = list[0]?.equity ?? 1;
  for (const m of list) { value = m.equity / start; top = Math.max(top, value); low = Math.min(low, value / top - 1); }
  const table = expect.drawdowns ?? [], row = table.find(([d]) => d >= Math.max(1, n)) ?? table.at(-1), deep = !!row && n >= 5 && low < row[1];
  const live = r.length ? sum(r.map((x) => x.r)) / n : 0, need = Math.round((2 * (ALARM - 1)) / (mu / sd) ** 2);
  return {
    state: s >= ALARM ? "faded" : deep ? "too deep" : s >= ALARM * 0.75 ? "doubtful" : n < 20 ? "too early" : need > 1500 ? "too weak to tell" : "holding",
    score: s, limit: ALARM, path, days: n, drawdown: low, healthy: row?.[1] ?? null, live: live * 365.25, promised: mu * 365.25, need, swings: own ? own / expect.sd : null,
  };
}

export const LIMITS = { max_drawdown: 0.2, max_gross: 2, max_net: 1.5, max_position: 1, max_day_loss: 0.05, stale_hours: 36 };
/** The limits for the whole book. now: { drawdown, gross, net, biggest, day } as shares of the capital. */
export function limits(now, set) {
  const l = { ...LIMITS, ...Object.fromEntries(Object.entries(set ?? {}).filter(([k, v]) => k in LIMITS && v > 0)) };
  return [["Drawdown", Math.abs(Math.min(0, now.drawdown)), l.max_drawdown, true], ["Loss today", Math.abs(Math.min(0, now.day)), l.max_day_loss, true], ["All positions", now.gross, l.max_gross], ["Long minus short", Math.abs(now.net), l.max_net], ["Biggest position", now.biggest, l.max_position]]
    .map(([name, is, most, money]) => ({ name, is, most, level: is > most ? (money ? "bad" : "warn") : is > 0.8 * most ? "near" : "ok" }));
}

/** The trades that bring a book to the wanted weights. Tiny ones are left out: they only cost. */
export function trades(state, weights, prices, sources, small = 0.005) {
  const have = new Map(state.rows.map((r) => [r.symbol, r.qty])), out = [];
  for (const s of new Set([...have.keys(), ...Object.keys(weights)])) {
    const q = prices[`${sources[s]}:${s}`]?.price;
    if (!(q > 0)) { out.push({ symbol: s, missing: true }); continue; }
    const want = ((weights[s] ?? 0) * state.equity) / q, qty = want - (have.get(s) ?? 0);
    if (Math.abs(qty * q) >= small * state.equity || (want === 0 && qty !== 0)) out.push({ symbol: s, qty });
  }
  return out;
}
