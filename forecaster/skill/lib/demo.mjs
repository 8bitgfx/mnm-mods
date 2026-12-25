// Makes an example book: made-up questions, made-up forecasters, a fixed random seed. It lives in files of its own.
import fs from "node:fs";
import path from "node:path";
import { bookFile, commitment, dataDir, seal, START } from "./book.mjs";
import { clamp, expit, logit, random } from "./stats.mjs";

const DAY = 86400000, iso = (ms) => new Date(ms).toISOString(), endOf = (ms) => `${iso(ms).slice(0, 10)}T23:59:59.000Z`, date = (ms) => iso(ms).slice(0, 10);
const THINGS = [["software", ["Birch", "Cedar", "Maple", "Rowan", "Alder"], (n, d) => [`Will ${n} publish version ${1 + (n.length % 4)}.0 by ${d}?`, `Yes if the release page of ${n} shows a final version, not a preview, by ${d}.`, "the project's release page"]],
  ["business", ["Northwind", "Bluefin", "Larkspur", "Quarry", "Tidemark"], (n, d) => [`Will ${n} announce a new chief executive by ${d}?`, `Yes if ${n} itself names a new chief executive in a press release dated up to ${d}.`, "the company's press page"]],
  ["policy", ["Aster", "Verano", "Kestrel", "Ostrava", "Lumen"], (n, d) => [`Will the city of ${n} pass its new transport plan by ${d}?`, `Yes if the council's minutes record a vote in favour of the plan by ${d}.`, "the council's minutes"]]];
export function demoEntries(now) {
  const rnd = random(18), events = [], put = (at, body) => events.push({ at, body }), ask = (id, at, close, q) => put(at, { kind: "question", id, type: "yesno", otherwise: "no", close: endOf(close), resolve: endOf(close), ...q });
  const near = (x) => clamp(x, 0.01, 0.99), round = (p) => Math.round(near(p) * 100) / 100;
  // Three characters: one that is right about its own doubt, one that is far too sure, one that is careful.
  const people = [["model-a", "model", (x) => 0.95 * x + 0.35 * rnd.normal()], ["model-b", "model", (x) => 2.3 * x + 0.5 * rnd.normal()], ["Ada (demo)", "person", (x) => 0.6 * x + 0.4 * rnd.normal()]];
  const why = ["The team missed its last two dates", "Two of the three conditions are already met", "The last statement was vague about the date", "Similar cases took about twice as long", "A date is now on the official page"];
  let n = 0;
  for (let i = 0; i < 78; i++) {
    const id = `Q${++n}`, [topic, names, make] = THINGS[i % 3], asked = now - (330 - i * 3.6) * DAY + rnd() * DAY, close = asked + (20 + rnd() * 25) * DAY, truth = clamp(-0.5 + 1.5 * rnd.normal(), -3.5, 3.5), [text, rules, source] = make(names[Math.floor(rnd() * 5)], date(close)), yes = rnd() < expit(truth);
    ask(id, asked, close, { text, rules, source, topic, ...(i % 2 ? { base: { p: 0.38 }, baseWhy: "38 of 100 similar cases (made up)" } : {}) });
    for (const [by, who, lean] of people) for (let k = 0; k < 2; k++) put(asked + (0.2 + k * 9 + rnd()) * DAY, { kind: "forecast", q: id, by, who, why: why[Math.floor(rnd() * 5)], p: round(expit(lean(truth * (0.75 + 0.25 * k)))) });
    if (i % 3 === 1) put(asked + 0.1 * DAY, { kind: "price", q: id, site: "polymarket", id: "demo", p: round(expit(truth + 0.3 * rnd.normal())), volume: 50000 });
    put(Math.min(close + DAY, now - 0.2 * DAY), { kind: "resolve", q: id, outcome: yes ? 1 : 0, source, saw: "Made up for the demo", by: "model-a", known: endOf(close) });
  }
  for (let i = 0; i < 18; i++) {
    const id = `Q${++n}`, asked = now - (300 - i * 13) * DAY, close = asked + 25 * DAY, mid = 80 + 60 * rnd(), y = Math.round(mid + 14 * rnd.normal());
    ask(id, asked, close, { type: "number", text: `How many tickets will the ${THINGS[1][1][i % 5]} desk close in the week that ends ${date(close)}?`, rules: `The count on the desk's own weekly page for the week ending ${date(close)}.`, source: "the desk's weekly page", unit: "tickets", topic: "business", base: { quantiles: { 10: 65, 50: 108, 90: 155 } }, baseWhy: "the last 50 weeks (made up)" });
    for (const [by, who, width] of [["model-a", "model", 19], ["model-b", "model", 8]]) { const m = Math.round(mid + 5 * rnd.normal()); put(asked + (1 + rnd()) * DAY, { kind: "forecast", q: id, by, who, why: why[3], quantiles: { 10: m - width, 50: m, 90: m + width } }); }
    put(close + DAY, { kind: "resolve", q: id, outcome: y, source: "the desk's weekly page", saw: "Made up for the demo", by: "model-a", known: endOf(close) });
  }
  const open = [["Will Birch publish version 5.0 by DATE?", "software", 60, 24, [0.35, 0.42, 0.4, 0.58, 0.71]], ["Will the city of Aster open its second tram line by DATE?", "policy", 75, 51, [0.6, 0.55, 0.38, 0.3]], ["Will Northwind buy a rival by DATE?", "business", 40, 88, [0.12, 0.1, 0.15]], ["Will Lumen's council publish its budget by DATE?", "policy", 90, 40, [0.8]], ["Will Cedar drop support for its oldest version by DATE?", "software", 35, -2, [0.5, 0.64, 0.8]]];
  for (const [t, topic, ago, left, ps] of open) {
    const id = `Q${++n}`, asked = now - ago * DAY, close = now + left * DAY, stop = ps.length === 1 ? 6 : Math.min(ago - 2, ago + left - 1);
    ask(id, asked, close, { text: t.replace("DATE", date(close)), rules: `Yes if the official page says so, dated up to ${date(close)}.`, source: "the official page", topic, base: { p: 0.3 }, baseWhy: "12 of 40 similar cases (made up)" });
    ps.forEach((p, k) => { const at = asked + DAY + (k * (stop - 1) * DAY) / Math.max(1, ps.length - 1); put(at, { kind: "forecast", q: id, by: "model-a", who: "model", why: why[k], p }); if (ps.length > 1) put(at + 0.3 * DAY, { kind: "forecast", q: id, by: "model-b", who: "model", why: why[(k + 1) % 5], p: round(expit(1.7 * logit(p))) }); });
    if (ps.length > 3) put(asked + 2 * DAY, { kind: "price", q: id, site: "polymarket", id: "demo", p: round(ps.at(-1) - 0.12), volume: 80000 });
  }
  const blind = `Q${++n}`, body = { by: "model-a", who: "model", why: "Hidden until the round opens", p: 0.44 };
  ask(blind, now - 3 * DAY, now + 30 * DAY, { text: `Will Tidemark open its new plant by ${date(now + 30 * DAY)}?`, rules: `Yes if its press page says that the plant works, dated up to ${date(now + 30 * DAY)}.`, source: "the company's press page", topic: "business" });
  put(now - 2 * DAY, { kind: "round", id: "R1", q: blind, members: ["model-a", "model-b", "Ada (demo)"], weights: "equal" });
  put(now - 1.5 * DAY, { kind: "sealed", round: "R1", q: blind, by: "model-a", commit: commitment("demo", body) });
  const birch = `Q${n - 5}`;
  put(now - 4 * DAY, { kind: "decision", id: "D1", title: "Move to Birch 5.0 this quarter, or stay", decision: { unit: "days", options: ["Prepare now", "Wait"], outcomes: [{ name: "5.0 is out in time", p: 0.58, from: `${birch} yes` }, { name: "5.0 is late", p: 0.42, from: `${birch} no` }], payoff: { "Prepare now": { "5.0 is out in time": 12, "5.0 is late": -14 }, Wait: { "5.0 is out in time": 0, "5.0 is late": 0 } }, info: [{ name: "Ask the maintainers for a date", cost: 0.5, signals: { "a firm date": { "5.0 is out in time": 0.8, "5.0 is late": 0.2 }, "no date": { "5.0 is out in time": 0.2, "5.0 is late": 0.8 } } }] }, result: { pick: "Prepare now", verdict: "clear" } });
  put(now - 3 * DAY, { kind: "decision", id: "D2", title: "Sign the office lease for one year or three", decision: { unit: "k", options: ["One year", "Three years"], outcomes: [{ name: "Team grows", p: 0.45 }, { name: "Team stays", p: 0.55 }], payoff: { "One year": { "Team grows": -40, "Team stays": -30 }, "Three years": { "Team grows": -70, "Team stays": -22 } }, info: [] }, result: { pick: "One year", verdict: "close call" } });
  const entries = [];
  events.sort((a, b) => a.at - b.at).forEach(({ at, body }) => entries.push(seal({ at: iso(at), ...body }, entries.at(-1)?.hash ?? START, entries.length + 1)));
  return entries;
}
export function demoSeries(now) {
  const rnd = random(5), y = (i) => 120 + 0.35 * i + 18 * Math.sin((2 * Math.PI * i) / 7), start = now - 59 * DAY;
  return { name: "Demo: daily sign-ups", at: iso(now), model: "ets", verdict: "better", why: "The forecast beat repeating last week in the test on days it hadn't seen (made up)", coverage: 0.81, history: Array.from({ length: 60 }, (_, i) => ({ t: date(start + i * DAY), y: y(i) + 7 * rnd.normal() })), forecast: Array.from({ length: 14 }, (_, k) => ({ t: date(now + (k + 1) * DAY), mid: y(60 + k), low: y(60 + k) - 9 - 0.4 * k, high: y(60 + k) + 9 + 0.4 * k })) };
}
export function loadDemo(now) {
  const entries = demoEntries(now), file = bookFile(true), dir = path.join(dataDir(), "demo-series");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "demo.json"), JSON.stringify(demoSeries(now)));
  fs.writeFileSync(`${file}.tmp`, entries.map((e) => `${JSON.stringify(e)}\n`).join("")); fs.renameSync(`${file}.tmp`, file);
  return entries.length;
}
export function removeDemo() { fs.rmSync(bookFile(true), { force: true }); fs.rmSync(path.join(dataDir(), "demo-series"), { recursive: true, force: true }); }
