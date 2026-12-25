// A book as it could look after a year: made-up questions and forecasters, a fixed random seed. For the tests and for pictures.
// `node test/example.mjs` prints the watch's line for it, `few` for one that has just begun, `empty` for none, `many` for one with dirty data.
import { commitment, seal, START } from "../skill/lib/book.mjs";
import { clamp, expit, logit, random } from "../skill/lib/stats.mjs";
import { judge } from "../judge.mjs";

const DAY = 86400000, iso = (ms) => new Date(ms).toISOString(), endOf = (ms) => `${iso(ms).slice(0, 10)}T23:59:59.000Z`, date = (ms) => iso(ms).slice(0, 10);
const spoken = (ms) => new Date(ms).toLocaleDateString("en-GB", { timeZone: "UTC", day: "numeric", month: "long", year: "numeric" });
const THINGS = [["software", ["Birch", "Cedar", "Maple", "Rowan", "Alder"], (n, d) => [`Will ${n} publish version ${1 + (n.length % 4)}.0 by ${d}?`, `Yes if the release page of ${n} shows a final version, not a preview, by ${d}.`, "the project's release page"]],
  ["business", ["Northwind", "Bluefin", "Larkspur", "Quarry", "Tidemark"], (n, d) => [`Will ${n} announce a new chief executive by ${d}?`, `Yes if ${n} itself names a new chief executive in a press release dated up to ${d}.`, "the company's press page"]],
  ["policy", ["Aster", "Verano", "Kestrel", "Ostrava", "Lumen"], (n, d) => [`Will the city of ${n} pass its new transport plan by ${d}?`, `Yes if the council's minutes record a vote in favour of the plan by ${d}.`, "the council's minutes"]]];
export function exampleEntries(now, seed = 91) {
  const rnd = random(seed), events = [], put = (at, body) => events.push({ at, body }), ask = (id, at, close, q) => put(at, { kind: "question", id, type: "yesno", otherwise: "no", close: endOf(close), resolve: endOf(close), ...q });
  const near = (x) => clamp(x, 0.01, 0.99), round = (p) => Math.round(near(p) * 100) / 100;
  // Three characters: one a bit too sure, one far too sure, one that is right about its own doubt.
  const people = [["opus/base-rates", "model", (x) => 1.25 * x + 0.35 * rnd.normal()], ["gpt/news", "model", (x) => 2.4 * x + 0.5 * rnd.normal()], ["Ada", "person", (x) => 0.9 * x + 0.4 * rnd.normal()]];
  const why = ["The team missed its last two dates", "Two of the three conditions are already met", "The last statement was vague about the date", "Similar cases took about twice as long", "A date is now on the official page"];
  let n = 0;
  for (let i = 0; i < 78; i++) {
    const id = `Q${++n}`, [topic, names, make] = THINGS[i % 3], asked = now - (330 - i * 3.6) * DAY + rnd() * DAY, close = asked + (20 + rnd() * 25) * DAY, truth = clamp(-0.5 + 1.5 * rnd.normal(), -3.5, 3.5), [text, rules, source] = make(names[Math.floor(rnd() * 5)], spoken(close)), yes = rnd() < expit(truth);
    ask(id, asked, close, { text, rules, source, topic, ...(i % 2 ? { base: { p: 0.38 }, baseWhy: "38 of 100 similar cases" } : {}) });
    for (const [by, who, lean] of people) for (let k = 0; k < 2; k++) put(asked + (0.2 + k * 9 + rnd()) * DAY, { kind: "forecast", q: id, by, who, why: why[Math.floor(rnd() * 5)], p: round(expit(lean(truth * (0.75 + 0.25 * k)))) });
    if (i % 3 === 1) put(asked + 0.1 * DAY, { kind: "price", q: id, site: "polymarket", id: "birch-5", p: round(expit(truth + 0.3 * rnd.normal())), volume: 50000 });
    put(Math.min(close + DAY, now - 0.2 * DAY), { kind: "resolve", q: id, outcome: yes ? 1 : 0, source, saw: "The page says so", by: "opus/base-rates", known: endOf(close) });
  }
  for (let i = 0; i < 18; i++) {
    const id = `Q${++n}`, asked = now - (300 - i * 13) * DAY, close = asked + 25 * DAY, mid = 80 + 60 * rnd(), y = Math.round(mid + 14 * rnd.normal());
    ask(id, asked, close, { type: "number", text: `How many tickets will the ${THINGS[1][1][i % 5]} desk close in the week that ends ${spoken(close)}?`, rules: `The count on the desk's own weekly page for the week ending ${spoken(close)}.`, source: "the desk's weekly page", unit: "tickets", topic: "business", base: { quantiles: { 10: 65, 50: 108, 90: 155 } }, baseWhy: "the last 50 weeks" });
    for (const [by, who, width] of [["opus/base-rates", "model", 19], ["gpt/news", "model", 8]]) { const m = Math.round(mid + 5 * rnd.normal()); put(asked + (1 + rnd()) * DAY, { kind: "forecast", q: id, by, who, why: why[3], quantiles: { 10: m - width, 50: m, 90: m + width } }); }
    put(close + DAY, { kind: "resolve", q: id, outcome: y, source: "the desk's weekly page", saw: "The page says so", by: "opus/base-rates", known: endOf(close) });
  }
  const open = [["Will Birch publish version 5.0 by DATE?", "software", 60, 24, [0.35, 0.42, 0.4, 0.58, 0.71]], ["Will the city of Aster open its second tram line by DATE?", "policy", 75, 51, [0.6, 0.55, 0.38, 0.3]], ["Will Northwind buy a rival by DATE?", "business", 40, 88, [0.12, 0.1, 0.15]], ["Will Lumen's council publish its budget by DATE?", "policy", 90, 40, [0.8]], ["Will Cedar drop support for its oldest version by DATE?", "software", 35, -2, [0.5, 0.64, 0.8]]];
  for (const [t, topic, ago, left, ps] of open) {
    const id = `Q${++n}`, asked = now - ago * DAY, close = now + left * DAY, stop = ps.length === 1 ? 6 : Math.min(ago - 2, ago + left - 1);
    ask(id, asked, close, { text: t.replace("DATE", spoken(close)), rules: `Yes if the official page says so, dated up to ${spoken(close)}.`, source: "the official page", topic, base: { p: 0.3 }, baseWhy: "12 of 40 similar cases" });
    ps.forEach((p, k) => { const at = asked + DAY + (k * (stop - 1) * DAY) / Math.max(1, ps.length - 1); put(at, { kind: "forecast", q: id, by: "opus/base-rates", who: "model", why: why[k], p }); if (ps.length > 1) put(at + 0.3 * DAY, { kind: "forecast", q: id, by: "gpt/news", who: "model", why: why[(k + 1) % 5], p: round(expit(1.7 * logit(p))) }); });
    if (ps.length > 3) put(asked + 2 * DAY, { kind: "price", q: id, site: "polymarket", id: "birch-5", p: round(ps.at(-1) - 0.12), volume: 80000 });
  }
  const more = (at, q, left, says) => { const id = `Q${++n}`; ask(id, now - at * DAY, now + left * DAY, { source: "the official page", ...q }); says.forEach(([ago, by, v], k) => put(now - ago * DAY, { kind: "forecast", q: id, by, who: "model", why: why[k % 5], ...v })); };
  const three = (a, b, c) => ({ quantiles: { 10: a, 50: b, 90: c } }), to = (d) => Math.floor((now + d * DAY) / DAY) + 0.5;
  more(50, { type: "number", text: `How many people will sign up for the beta by ${spoken(now + 17 * DAY)}?`, rules: `The count on the sign-up page at the end of ${spoken(now + 17 * DAY)}.`, unit: "people", topic: "business", base: three(400, 1500, 5200), baseWhy: "six earlier betas" }, 17, [[45, "opus/base-rates", three(700, 1700, 4100)], [30, "gpt/news", three(1500, 2300, 3600)], [16, "opus/base-rates", three(1500, 2200, 3300)], [5, "opus/base-rates", three(2050, 2480, 2950)]]);
  more(60, { type: "date", text: "When will the new bridge in Lumen open to traffic, up to the end of next year?", rules: "The first day on which the city's page says that cars may cross.", topic: "policy", base: three(to(20), to(150), to(330)), baseWhy: "11 bridges of this size" }, 130, [[52, "opus/base-rates", three(to(30), to(120), to(290))], [24, "opus/base-rates", three(to(45), to(96), to(200))], [6, "gpt/news", three(to(60), to(84), to(128))]]);
  more(33, { type: "choice", options: ["Rowan", "Alder", "Maple", "Other"], text: `Which framework will the survey name as most used on ${spoken(now + 66 * DAY)}?`, rules: "The first place in the table of the yearly survey.", topic: "software" }, 66, [[30, "opus/base-rates", { probs: { Rowan: 0.4, Alder: 0.35, Maple: 0.15, Other: 0.1 } }], [9, "gpt/news", { probs: { Rowan: 0.62, Alder: 0.22, Maple: 0.1, Other: 0.06 } }]]);
  const blind = `Q${++n}`, body = { by: "opus/base-rates", who: "model", why: "Hidden until the round opens", p: 0.44 };
  ask(blind, now - 3 * DAY, now + 30 * DAY, { text: `Will Tidemark open its new plant by ${spoken(now + 30 * DAY)}?`, rules: `Yes if its press page says that the plant works, dated up to ${spoken(now + 30 * DAY)}.`, source: "the company's press page", topic: "business" });
  put(now - 2 * DAY, { kind: "round", id: "R1", q: blind, members: ["opus/base-rates", "gpt/news", "Ada"], weights: "equal" });
  put(now - 1.5 * DAY, { kind: "sealed", round: "R1", q: blind, by: "opus/base-rates", commit: commitment("nonce", body) });
  const birch = `Q${n - 8}`;
  put(now - 4 * DAY, { kind: "decision", id: "D1", title: "Move to Birch 5.0 this quarter, or stay", decision: { unit: "days", options: ["Prepare now", "Wait"], outcomes: [{ name: "5.0 is out in time", p: 0.58, from: `${birch} yes` }, { name: "5.0 is late", p: 0.42, from: `${birch} no` }], payoff: { "Prepare now": { "5.0 is out in time": 12, "5.0 is late": -14 }, Wait: { "5.0 is out in time": 0, "5.0 is late": 0 } }, info: [{ name: "Ask the maintainers for a date", cost: 0.5, signals: { "a firm date": { "5.0 is out in time": 0.8, "5.0 is late": 0.2 }, "no date": { "5.0 is out in time": 0.2, "5.0 is late": 0.8 } } }] }, result: { pick: "Prepare now", verdict: "clear" } });
  put(now - 3 * DAY, { kind: "decision", id: "D2", title: "Sign the office lease for one year or three", decision: { unit: "k", options: ["One year", "Three years"], outcomes: [{ name: "Team grows", p: 0.45 }, { name: "Team stays", p: 0.55 }], payoff: { "One year": { "Team grows": -40, "Team stays": -30 }, "Three years": { "Team grows": -70, "Team stays": -22 } }, info: [] }, result: { pick: "One year", verdict: "close call" } });
  const entries = [];
  events.sort((a, b) => a.at - b.at).forEach(({ at, body }) => entries.push(seal({ at: iso(at), ...body }, entries.at(-1)?.hash ?? START, entries.length + 1)));
  return entries;
}
export function exampleSeries(now) {
  const rnd = random(5), y = (i) => 120 + 0.35 * i + 18 * Math.sin((2 * Math.PI * i) / 7), start = now - 59 * DAY;
  return { name: "Daily sign-ups", at: iso(now), model: "ets", verdict: "better", why: "The forecast beat repeating last week in the test on days it hadn't seen", coverage: 0.81, history: Array.from({ length: 60 }, (_, i) => ({ t: date(start + i * DAY), y: y(i) + 7 * rnd.normal() })), forecast: Array.from({ length: 14 }, (_, k) => ({ t: date(now + (k + 1) * DAY), mid: y(60 + k), low: y(60 + k) - 9 - 0.4 * k, high: y(60 + k) + 9 + 0.4 * k })) };
}
/** The status line exactly as the watch prints it: it comes from the same judge. */
export function example(kind = "full", now = Date.now()) {
  let entries = exampleEntries(now), series = [exampleSeries(now)].map((s) => ({ ...s, history: s.history.map((r) => [r.t, r.y]), forecast: s.forecast.map((r) => [r.t, r.mid, r.low, r.high]) }));
  if (kind === "empty") { entries = []; series = []; }
  if (kind === "few" || kind === "many") {
    series = [];
    const of = (e) => Number(String(e.q ?? e.id).slice(1)), long = "Will the Interdepartmental Committee for Transregional Infrastructure Harmonisation (Donaudampfschifffahrtselektrizitätenhauptbetriebswerkbauunterbeamtengesellschaft) publish ";
    const keep = kind === "few" ? entries.filter((e) => /^(question|forecast|price|resolve)$/.test(e.kind) && ((of(e) > 6 && of(e) <= 13) || of(e) === 98)) : entries;
    const body = keep.map(({ n, prev, hash, ...e }) => e);
    if (kind === "many") for (let i = 0; i < 40; i++) {
      const at = new Date(now - 60000).toISOString(), id = `Q${500 + i}`, close = endOf(now + (3 + i * i * 2) * DAY), number = i % 5 === 1;
      body.push({ at, kind: "question", id, type: number ? "number" : "yesno", text: i % 7 ? `Will item ${i} be done by ${close.slice(0, 10)}?` : `${long}report ${i} by ${close.slice(0, 10)}?`, rules: "Yes if the page says so by the day it closes.", source: "https://example.org/a/very/long/address/that/never/seems/to/end/and/has/no/spaces/at/all", otherwise: "no", topic: "general", close, resolve: close, ...(number && { unit: "US dollars of revenue" }) });
      if (i % 3) body.push({ at, kind: "forecast", q: id, by: "a-forecaster-with-an-extremely-long-name-that-never-ends", why: "x", ...(number ? { quantiles: { 10: -3e9, 50: 1.234e12, 90: 9.9e13 } } : { p: [0.0004, 0.9996, 0.5, 0.05, 0.93][i % 5] }) });
    }
    entries = []; for (const e of body) entries.push(seal(e, entries.at(-1)?.hash ?? START, entries.length + 1));
  }
  if (kind === "altered") entries[40] = { ...entries[40], p: 0.99 };
  return judge({ entries, series, now }).status;
}
if (process.argv[1]?.endsWith("example.mjs")) console.log(JSON.stringify(example(process.argv[2])));
