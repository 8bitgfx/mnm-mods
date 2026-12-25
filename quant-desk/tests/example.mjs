// Prints a status line of the watch from made-up records, for tests and pictures: node tests/example.mjs [usual | trouble | none-on-paper | many | one | empty | broken]. The mod itself never runs this file.
// The records look like those of the real tools, and the real judge.mjs reads them, so the line always has the watch's shape.
import path from "node:path";
import { fileURLToPath } from "node:url";
import { judge } from "../judge.mjs";

const DAY = 86400000, iso = (t) => new Date(t).toISOString(), date = (t) => iso(t).slice(0, 10), r2 = (x, d = 2) => Number(x.toFixed(d));
/** The bell curve from a seed, so that every run draws the same picture. */
const bell = (seed) => { let a = seed >>> 0; const u = () => { a = (a + 0x6d2b79f5) >>> 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; return () => Math.sqrt(-2 * Math.log(1 - u())) * Math.cos(2 * Math.PI * u()); };
/** `n` steps that end near `end`: a walk pulled onto its line. */
const walk = (seed, n, end, rough) => { const g = bell(seed), w = [0]; for (let i = 1; i < n; i++) w.push(w[i - 1] + g() * rough); const off = w.at(-1); return w.map((x, i) => Math.exp(x + ((Math.log(end) - off) * i) / (n - 1))); };
const falls = (e) => { let top = 0; return e.map((x) => { top = Math.max(top, x); return x / top - 1; }); };

const IDEAS = [
  ["Slow flows", "Buys what big funds are still buying, by their reported flows. They need weeks to fill an order, and pay for the hurry.", "real", 2.46, 1.13, 1.7, 0.012],
  ["Follow the flows", "Buys what big funds bought last week, sells what they left. The hurried seller pays us.", "real", 2.93, 1.13, 2.23, 0.016],
  ["Funding squeeze", "Is paid by crowded bitcoin longs when funding runs hot, and holds the coin against it.", "real", 1.91, 1.06, 1.58, 0.013],
  ["Slow trend", "Long after a good half year. Investors are slow to believe a change.", "unproven", 0.48, 1.17, 1.28, 0.03],
  ["Weekend gap", "Buys the Friday sell-off in bitcoin and lets go on Monday.", "unproven", 0.94, 1.12, 1.35, 0.024],
  ["Crossing averages", "Two moving averages that cross.", "luck", 0.23, 1.13, 1.11, 0.04],
  ["Yesterday's losers", "Buys what fell yesterday, sells what rose.", "broken", -0.73, 1.13, 0.6, 0.02],
  ["Early bird", "Buys before the good weeks.", "broken", 0.93, 1.13, 1.58, 0.03],
];
const WHY = {
  real: (s, h) => [`Sharpe ${s}, and the best of 112 worthless tries is expected to show ${h}.`, "It made money in 4 of 4 equal periods.", "The same positions at random other times do as well in only 0.2% of the cases.", `With twice the costs the Sharpe is still ${r2(s * 0.92)}.`],
  unproven: () => ["Even as a single try it isn't clear: the chance that its true Sharpe is above zero is 86%, wanted 95%.", "It lost money in 2 of 4 equal periods."],
  luck: () => ["Without its 5 best bars of 1899 there is no profit.", "Only 17% of the settings close to these keep half its Sharpe. It is a peak, not a plateau.", "It lost money in 2 of 4 equal periods."],
  broken: (s) => [`Costs eat it: Sharpe 2.34 before costs, ${s} after.`],
};
const CHANGE = { real: "Trade it on paper. Real fills that fall behind this expectation will show as edge decay on the dashboard.", unproven: "A stronger effect. At this Sharpe no realistic amount of data settles it.", luck: "Many more independent bets, on more symbols or a longer time.", broken: "Trade less often, or show from real fills that your costs are lower." };
const slug = (t) => t.toLowerCase().replace(/[^a-z0-9]+/g, "-");

function verdict([name, idea, kind, sharpe, hurdle, end, rough], i, now) {
  const equity = walk(40 + i, 120, end, rough), bench = walk(7, 120, 1.92, 0.035), down = falls(equity), year = end ** (1 / 5.2) - 1, sd = Math.max(0.002, year / Math.max(sharpe, 0.3) / 19.1);
  return {
    id: slug(name), name, at: iso(now - (i + 1) * 7 * 3600000), idea, kind, cause: kind === "broken" ? "costs" : kind === "luck" ? "lucky days" : "", reasons: name === "Early bird" ? ["It looks into the future: with later bars removed, 1209 of 1900 checked signals change."] : WHY[kind](sharpe, hurdle), good: kind === "real" ? [] : ["With twice the costs the Sharpe is still above zero."].slice(kind === "broken" ? 1 : 0), notes: [], change: CHANGE[kind],
    data: "majors", symbols: ["BTC", "ETH", "SOL", "LINK"], source: "by hand", interval: "1d", from: date(now - 1899 * DAY), to: date(now - DAY),
    measures: { sharpe, trials: 112, dsr: sharpe > 1.5 ? 0.999 : 0.2, hurdle, interval: [r2(sharpe - 0.72), r2(sharpe + 0.71)] }, metrics: { cagr: year, max_drawdown: Math.min(...down) }, stress: { "costs x2": r2(sharpe - 0.14), "one bar late": r2(sharpe - 0.24) }, gross_sharpe: name === "Yesterday's losers" ? 2.34 : r2(sharpe + 0.17), capacity: { halves_at: kind === "real" ? 25000000 : null },
    equity, bench, drawdown: down, expect: { mean: year / 365.25, sd, backtest_mean: (year * 1.05) / 365.25, drawdowns: [[60, -0.09], [500, -0.14]], cost_bp: 4 },
  };
}
const paper = (v, now, n, end, fills, seed) => ({ id: v.id, name: v.name, capital: 100000, started: iso(now - n * DAY), expect: v.expect, costs: {}, source: v.source, symbols: v.symbols, interval: "1d", verdict: v.kind, stopped: null, fills: fills.map(([symbol, qty, price]) => ({ at: iso(now - 9 * DAY), symbol, source: v.source, qty, price, mid: price * 0.9998, fee: 2 })), marks: walk(seed, n + 1, end, 0.0026).map((e, i) => { const t = now - (n - i) * DAY - 60000; return { day: date(t), at: iso(t), equity: r2(1e5 * e) }; }) });

/** The records the watch would find on disk. */
export function records(kind = "usual", now = Date.now()) {
  if (kind === "empty") return {};
  let verdicts = IDEAS.map((x, i) => verdict(x, i, now)); const bird = verdicts.at(-1), killed = iso(now - 6 * DAY);
  bird.killed = killed;
  const graves = [["Early bird", "It compared each day with an average that held later days. Made from the past only, nothing was left.", "look-ahead", 6], ["Month-end effect", "Real before 2010 on US shares, but here a third of the costs. Fourteen bets a year are too few to see it.", "", 21], ["Pairs: SOL and ETH", "They ran together for two years by chance. After the split it lost for five months in a row.", "tries", 40]].map(([name, why, cause, ago]) => ({ id: slug(name), at: iso(now - ago * DAY), name, idea: "", why, cause }));
  const datasets = [{ name: "majors", problems: [] }, { name: "old-export", problems: [{ level: "bad", text: "LINK: 1 prices jump and come straight back, first on 2024-03-30" }, { level: "warn", text: "The times have no time zone and are taken as UTC. If they are local, import again with --tz" }] }];
  const last = { "by hand:BTC": { price: 97250, at: now }, "by hand:ETH": { price: 3480, at: now }, "by hand:SOL": { price: kind === "trouble" ? 160 : 201.4, at: now }, "by hand:LINK": { price: 23.15, at: now } };
  // Fills whose profit today joins the marks of the days before.
  let papers = [paper(verdicts[0], now, 420, 0.973, [["BTC", 0.8, 98200], ["LINK", -2200, 22.28]], 5), paper(verdicts[1], now, 150, 1.074, [["ETH", 32, 3390], ["SOL", 400, 190.1]], 11), paper(verdicts[2], now, 64, 1.021, [["BTC", 0.55, 94000], ["ETH", -8, 3520]], 23)];
  if (kind === "none-on-paper") papers = [];
  if (kind === "one") return { verdicts: [verdicts[3]], tries: 1 };
  if (kind === "many") {
    verdicts = Array.from({ length: 40 }, (_, i) => ({ ...verdicts[i % 7], id: i < 7 ? verdicts[i].id : `x${i}`, name: i % 9 === 4 ? "Cross-sectional twelve-minus-one momentum, sector neutral" : `${verdicts[i % 7].name} ${i}`, measures: i % 6 === 5 ? {} : verdicts[i % 7].measures, killed: null })); papers[0].capital *= 1e4; for (const m of papers[0].marks) m.equity *= 1e4;
    verdicts[5].equity = []; verdicts[6].reasons = null; verdicts[4].metrics = null;
  }
  return { verdicts, papers, prices: last, limits: { max_drawdown: 0.15, max_gross: 1.5, max_net: 1, max_position: 0.5, max_day_loss: 0.03 }, targets: Object.fromEntries(papers.map((p) => [p.id, { strategy: p.id, bar_end: iso(now - 0.4 * DAY), interval: "1d" }])), graves, datasets, tries: 115 };
}
export const example = (kind = "usual", now = Date.now()) => (kind === "broken" ? { level: "bad", text: "Quant Desk couldn't look: EACCES: permission denied, open 'verdicts/slow-flows.json'" } : judge({ records: records(kind, now), now }));
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) console.log(JSON.stringify(example(process.argv[2])));
