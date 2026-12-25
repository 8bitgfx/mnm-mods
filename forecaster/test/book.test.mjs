// The book: what is sent back, what can't be changed, blind rounds, the watch and the team's check. Uses a folder of its own.
import assert from "node:assert/strict";
import { execFile, execFileSync, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test, { after, beforeEach } from "node:test";
import { fileURLToPath } from "node:url";
import { append, commitment, load, seal, START, state, verify } from "../skill/lib/book.mjs";
import { chance, outcome, review, time, value } from "../skill/lib/questions.mjs";
import { report, scoreOne } from "../skill/lib/score.mjs";
import { caution, fromKalshi, fromManifold, fromPolymarket } from "../skill/lib/markets.mjs";
import { example, exampleEntries, exampleSeries } from "./example.mjs";
import { recheck } from "../skill/lib/evidence.mjs";
import { judge } from "../judge.mjs";
import { claims, judgeProject } from "../team/judge.mjs";

const here = path.dirname(fileURLToPath(import.meta.url)), tool = path.join(here, "../skill/forecast.mjs"), home = fs.mkdtempSync(path.join(os.tmpdir(), "forecaster-test-")), DAY = 86400000;
let dir, n = 0;
beforeEach(() => { dir = path.join(home, String(++n)); fs.mkdirSync(dir); });
after(() => fs.rmSync(home, { recursive: true, force: true }));
const env = () => ({ ...process.env, MNM_MOD_DATA: dir }), book = () => path.join(dir, "book.jsonl");
const run = (...args) => { const r = spawnSync(process.execPath, [tool, ...args, "--json"], { env: env(), encoding: "utf8" }); return { status: r.status, ...JSON.parse(r.stdout) }; };
const soon = (d) => new Date(Date.now() + d * DAY).toISOString().slice(0, 10);
const ASK = ["ask", "Will Birch publish version 5.0 in time, by the close of this year?", "--rules", "Yes if the release page shows a final 5.0, no preview, by the close date", "--source", "the release page", "--otherwise", "no", "--close", soon(30), "--base", "0.3", "--base-why", "12 of 40"];
const day = (d) => Date.UTC(2026, 0, 1) + d * DAY, iso = (d) => new Date(day(d)).toISOString();
const chain = (list) => { const out = []; for (const [d, b] of list) out.push(seal({ at: iso(d), ...b }, out.at(-1)?.hash ?? START, out.length + 1)); return out; };
const Q = (more = {}) => ({ kind: "question", id: "Q1", type: "yesno", text: "Will it happen by May?", rules: "Yes if the page says so by the day it closes", source: "page", otherwise: "no", topic: "t", close: iso(100), resolve: iso(100), base: { p: 0.3 }, ...more });

test("questions: unclear ones are sent back, clear ones pass", () => {
  const good = { text: "Will Birch publish version 5.0 by 31 March 2027?", type: "yesno", rules: "Yes if the release page shows a final 5.0, no preview, up to that day", source: "birch.example/releases", otherwise: "no", close: "2027-03-31T23:59:59.000Z", resolve: "2027-03-31T23:59:59.000Z" }, now = Date.UTC(2026, 11, 1), back = (more) => review({ ...good, ...more }, now).length;
  for (const ok of [{}, { text: "Will the unemployment rate in Norway be above 4.5% in March 2027?" }, { type: "number", unit: "USD", text: "What will the price of copper be on 1 March 2027?" }, { type: "choice", options: ["A", "B", "Other"], text: "Who will win the vote in Aster in May 2027?" }, { text: "Will the project get a major release by March 2027?", rules: "\"major\" means a version number that ends in .0.0 on the release page" }, { text: "Will Big Lots open again by 2027-03-01?", wordsOk: "Big Lots is a name" }, { type: "date", text: "When will the bridge in Lumen open, up to the end of 2027?" }]) assert.equal(back(ok), 0, JSON.stringify([ok, review({ ...good, ...ok }, now)]));
  for (const bad of [{ text: "Will the launch be a big success by March 2027?" }, { text: "Will AI improve significantly in 2027?" }, { rules: "We will see" }, { source: "" }, { otherwise: "" }, { close: "2026-01-01T00:00:00.000Z" }, { close: "" }, { text: "Will they ship it?", rules: "Yes if they ship the thing to all customers" }, { type: "choice", options: ["A", "B"], text: "Who will win the vote in May 2027?" }, { type: "choice", options: ["A", "a", "Other"] }, { type: "number", text: "What will it cost in March 2027?" }, { text: "Birch will ship in March 2027" }, { text: "Will Birch and/or Cedar ship in March 2027?" }, { type: "maybe" }]) assert.ok(back(bad) > 0, JSON.stringify(bad));
});
test("what somebody types", () => {
  assert.equal(time("2027-02-30"), null); assert.equal(time("03/04/2027"), null); assert.equal(chance("70%"), 0.7); assert.throws(() => chance("70"), /0.7 or 70%/);
  const c = { type: "choice", options: ["A", "B"] }; assert.deepEqual(value(c, { probs: "a=60%|B=0.4" }), { probs: { A: 0.6, B: 0.4 } }); assert.throws(() => value(c, { probs: "A=0.6|B=0.6" }), /120/); assert.throws(() => value({ type: "yesno" }, { p: "1" }), /100%/);
  assert.throws(() => value({ type: "number" }, { quantiles: "10=5,50=4,90=9" }), /below/); assert.throws(() => value({ type: "number" }, { quantiles: "50=4,90=9" }), /10%/);
  assert.equal(outcome({ type: "date" }, "after"), "after"); assert.throws(() => outcome({ type: "yesno" }, "maybe"));
});
test("the chain: every change is seen, an honest book passes", () => {
  const e = exampleEntries(day(400)); assert.ok(verify(e).ok); const head = e.at(-1).hash;
  const f = e.findIndex((x) => x.kind === "forecast"), caught = (list, h) => !verify(list, h).ok;
  assert.ok(caught(e.map((x, i) => (i === f ? { ...x, p: 0.99 } : x))), "a changed number");
  assert.ok(caught(e.filter((_, i) => i !== f)), "a removed line"); assert.ok(caught([...e.slice(0, f), e[f + 1], e[f], ...e.slice(f + 2)]), "two lines swapped");
  const { hash, ...b } = e[f]; assert.ok(caught(e.map((x, i) => (i === f ? seal({ ...b, p: 0.99, prev: undefined, n: undefined }, b.prev, b.n) : x))), "changed, with its own hash repaired");
  assert.ok(!caught(e.slice(0, -5)), "a cut end fits on its own"); assert.ok(caught(e.slice(0, -5), head), "but not with the kept head");
  const again = []; for (const { hash: h, prev, n: k, ...x } of e.map((x, i) => (i === f ? { ...x, p: 0.99 } : x))) again.push(seal(x, again.at(-1)?.hash ?? START, again.length + 1));
  assert.ok(!caught(again), "a book rewritten from the start fits: the limit we tell"); assert.ok(caught(again, head));
  assert.ok(caught(chain([[0, Q({ close: iso(5) })], [6, { kind: "forecast", q: "Q1", by: "a", p: 0.9 }]])), "a forecast after the close");
});
test("a sealed team number can't be swapped before the round opens", () => {
  const body = { by: "a", p: 0.4 }, make = (shown) => chain([[0, Q()], [1, { kind: "round", id: "R1", q: "Q1", members: ["a"] }], [2, { kind: "sealed", round: "R1", q: "Q1", by: "a", commit: commitment("x", body) }], [3, { kind: "reveal", round: "R1", q: "Q1", members: [{ nonce: "x", body: shown }] }]]);
  assert.ok(verify(make(body)).ok); assert.ok(!verify(make({ ...body, p: 0.6 })).ok);
});
test("only what was said before the answer was out counts, on the same stretch as the rival", () => {
  const F = (d, by, p) => [d, { kind: "forecast", q: "Q1", by, p }], b = state(chain([[0, Q()], F(10, "a", 0.4), F(20, "a", 0.8), [40, { kind: "price", q: "Q1", p: 0.6 }], F(60, "a", 0.99), F(61, "late", 0.99), [101, { kind: "resolve", q: "Q1", outcome: 1, known: iso(50) }]])), q = b.questions.get("Q1"), near = (x, y) => assert.ok(Math.abs(x - y) < 1e-9, `${x} ${y}`);
  const s = scoreOne(q, "a", {}); near(s.loss, 0.25 * 0.36 + 0.75 * 0.04); near(s.base, 0.49); assert.equal(scoreOne(q, "late", {}), null);
  const m = scoreOne(q, "a", { against: "market" }); near(m.loss, 0.04); near(m.base, 0.16); near(scoreOne(q, "a", { mode: "first" }).loss, 0.36); near(scoreOne(q, "a", { mode: "last" }).loss, 0.04);
  assert.equal(scoreOne(q, "a", { against: "nobody" }).base, null);
});
test("dates: not by the close is an answer, and later dates all count the same", () => {
  const at = (d) => day(d) / DAY + 0.5, base = { quantiles: { 10: at(10), 50: at(60), 90: at(110) } }, make = (q50, out) => state(chain([[0, Q({ type: "date", base })], [1, { kind: "forecast", q: "Q1", by: "a", quantiles: { 10: at(90), 50: at(q50), 90: at(900) } }], [101, { kind: "resolve", q: "Q1", outcome: out }]])).questions.get("Q1");
  assert.equal(scoreOne(make(150, "after"), "a", {}).loss, scoreOne(make(700, "after"), "a", {}).loss); assert.ok(scoreOne(make(150, "after"), "a", {}).loss < scoreOne(make(150, at(20)), "a", {}).loss); assert.ok(Math.abs(scoreOne(make(150, "after"), "a", {}).covered - 1) < 1e-9);
});
test("questions about one event count once", () => {
  const list = []; for (let i = 0; i < 30; i++) list.push([i, Q({ id: `Q${i}`, group: i < 20 ? "same" : undefined })], [i + 0.1, { kind: "forecast", q: `Q${i}`, by: "a", p: 0.8 }]); for (let i = 0; i < 30; i++) list.push([101, { kind: "resolve", q: `Q${i}`, outcome: i % 2 }]);
  const r = report([...state(chain(list)).questions.values()], "a"); assert.equal(r.chances.n, 11); assert.equal(r.chances.verdict, "too few");
});
test("the command line, from question to answer", () => {
  assert.equal(run("ask", "Will it be good?").status, 3); assert.ok(!fs.existsSync(book()));
  assert.equal(run(...ASK).data.id, "Q1"); assert.equal(run(...ASK).status, 1, "the same question again");
  assert.equal(run("forecast", "Q1", "--by", "a", "--p", "0.4").status, 1, "without reasons"); assert.equal(run("forecast", "Q1", "--by", "a", "--p", "0.4", "--why", "Two blockers are closed").status, 0);
  assert.equal(run("forecast", "Q1", "--by", "team:x", "--p", "0.4", "--why", "Two blockers are closed").status, 1);
  const f = run("forecast", "Q1", "--by", "a", "--p", "0.6", "--why", "The last blocker is closed", "--recalibrate"); assert.match(f.text, /before that 40%/); assert.match(f.text, /Not corrected/);
  assert.equal(run("premortem", "Q1", "--way", "slips=0.5", "--way", "breaks=0.3").status, 3); assert.equal(run("evidence", "Q1", "--text", "a date on the page", "--source", "page", "--lr", "0.6/0.2").status, 0); assert.ok(Math.abs(run("bayes", "Q1", "--prior", "0.5").data.use - 0.75) < 1e-9);
  assert.equal(run("score").status, 2);
  const R = ["resolve", "Q1", "--answer", "yes", "--source", "the release page", "--by", "b"]; assert.equal(run(...R, "--saw", "5.0 is listed as final").status, 1, "not due yet"); assert.equal(run(...R, "--saw", "it probably came out", "--early", "--known", soon(0)).status, 3, "a guess"); assert.equal(run("resolve", "Q1", "--answer", "yes", "--by", "b", "--early").status, 1, "no source");
  assert.equal(run(...R, "--saw", "5.0 is listed as final", "--early", "--known", soon(0)).status, 0); assert.equal(run("forecast", "Q1", "--by", "a", "--p", "0.99", "--why", "I knew it all along").status, 1);
  assert.equal(run(...R, "--saw", "5.0 is listed as final").status, 1); assert.equal(run("resolve", "Q1", "--answer", "void", "--source", "the user", "--saw", "the page was a fake one", "--by", "b", "--correct", "wrong page").status, 0);
  const v = run("verify"); assert.equal(v.status, 0); assert.equal(run("verify", "--head", v.data.head).status, 0); assert.equal(run("verify", "--head", "f".repeat(64)).status, 4);
  fs.writeFileSync(book(), fs.readFileSync(book(), "utf8").replace('"p":0.4', '"p":0.7')); assert.equal(run("verify").status, 4); assert.equal(run("score").status, 4);
});
test("a blind round tells nobody a number until all are in", () => {
  run(...ASK); run("team", "open", "Q1", "--members", "a,b"); const why = ["--why", "Because of the last two dates"];
  assert.equal(run("forecast", "Q1", "--by", "c", "--p", "0.4", ...why).status, 1); assert.equal(run("team", "add", "R1", "--by", "c", "--p", "0.4", ...why).status, 1);
  const first = run("team", "add", "R1", "--by", "a", "--p", "0.8123", ...why); assert.equal(first.status, 0); assert.equal(run("team", "add", "R1", "--by", "a", "--p", "0.5", ...why).status, 1);
  const seen = [first, run("show", "Q1"), run("list"), run("team", "show", "R1"), run("export", "Q1", "--evidence", dir), execFileSync(process.execPath, [path.join(here, "../watch.mjs")], { env: env(), encoding: "utf8" }), fs.readFileSync(book(), "utf8"), ...fs.readdirSync(path.join(dir, "sealed/R1")).map((f) => fs.readFileSync(path.join(dir, "sealed/R1", f), "utf8"))];
  for (const s of seen) assert.doesNotMatch(JSON.stringify(s), /8123|81\.2/);
  const r = run("team", "add", "R1", "--by", "b", "--p", "0.5", ...why); assert.equal(r.status, 0); const o = 0.8123 / 0.1877; assert.ok(Math.abs(r.data.pool.p - Math.sqrt(o) / (1 + Math.sqrt(o))) < 1e-9); assert.equal(r.data.disagreement.level, "high"); assert.equal(r.data.pool.d, 1);
  assert.equal(run("verify").status, 0); assert.equal(run("forecast", "Q1", "--by", "a", "--p", "0.7", ...why).status, 0);
  run("team", "open", "Q1", "--members", "a,b"); run("team", "add", "R2", "--by", "a", "--p", "0.6", ...why); const c = run("team", "close", "R2", "--why", "b has no quota"); assert.deepEqual(c.data.answers.map((x) => x.by), ["a"]); assert.equal(run("verify").status, 0);
  run("team", "open", "Q1", "--members", "a,b"); assert.equal(run("team", "close", "R3", "--why", "nobody had time").status, 0); assert.equal(run("show", "Q1").status, 0);
});
test("many writers at once: no line is lost and the chain holds", async () => {
  run(...ASK); await Promise.all(Array.from({ length: 12 }, (_, i) => new Promise((ok, no) => execFile(process.execPath, [tool, "forecast", "Q1", "--by", `m${i}`, "--p", "0.5", "--why", "All at the same time"], { env: env() }, (e) => (e ? no(e) : ok())))));
  const { entries } = load(book()); assert.equal(entries.length, 13); assert.ok(verify(entries).ok); assert.ok(!fs.existsSync(`${book()}.lock`));
});
test("a line that was never finished is put aside, and the clock may go back", () => {
  append(() => ({ kind: "note" }), { file: book(), now: day(5) }); fs.appendFileSync(book(), '{"n":2,"kin'); append(() => ({ kind: "note" }), { file: book(), now: day(1) });
  const { entries } = load(book()); assert.equal(entries.length, 2); assert.ok(verify(entries).ok); assert.ok(fs.existsSync(`${book()}.torn`));
});
test("the watch: due, stale, altered, cut, and quiet when all is well", () => {
  const F = { kind: "forecast", q: "Q1", by: "a", p: 0.4, why: "x" }, look = (list, d, memory) => judge({ entries: chain(list), memory, now: day(d) });
  assert.equal(look([], 0).status.level, "ok"); assert.equal(look([[0, Q()], [1, F]], 10).status.level, "ok");
  assert.match(look([[0, Q()], [1, F]], 101).status.text, /due/); assert.match(look([[0, Q()], [1, F]], 40).status.text, /not looked at/);
  const all = chain([[0, Q()], [1, F]]), said = judge({ entries: all, now: day(2) }), cut = judge({ entries: all.slice(0, 1), memory: said.memory, now: day(3) }); assert.equal(cut.status.level, "bad"); assert.equal(judge({ entries: all.slice(0, 1), memory: cut.memory, now: day(4) }).status.level, "bad", "it stays bad");
  const D = { kind: "decision", id: "D1", title: "x", result: { pick: "go" }, decision: { options: ["go", "stay"], outcomes: [{ name: "y", p: 0.8, from: "Q1 yes" }, { name: "n", p: 0.2, from: "Q1 no" }], payoff: { go: { y: 1, n: -1 }, stay: { y: 0, n: 0 } } } };
  assert.match(look([[0, Q()], [1, F], [2, D]], 5).status.text, /changes decision D1 to "stay"/);
});
test("the watch: calibration that slips is told, a steady one isn't", () => {
  const make = (bad) => { const l = []; for (let i = 0; i < 80; i++) { const yes = i % 10 < 8 ? 1 : 0; l.push([i, Q({ id: `Q${i}`, close: iso(i + 0.5), resolve: iso(i + 0.5) })], [i + 0.1, { kind: "forecast", q: `Q${i}`, by: "a", p: bad && i >= 40 ? (i % 2 ? 0.97 : 0.03) : 0.8 }], [i + 0.6, { kind: "resolve", q: `Q${i}`, outcome: yes }]); } return judge({ entries: chain(l), now: day(90) }).status; };
  assert.match(make(true).text, /lately been overconfident/); assert.equal(make(false).level, "ok");
});
test("the screen's data is never over 50 KB", () => {
  const l = []; for (let i = 0; i < 300; i++) l.push([1, Q({ id: `Q${i}`, text: `Will ${"ü".repeat(280)}${i}?`, rules: "x".repeat(1900) })]); for (let k = 0; k < 10; k++) for (let i = 0; i < 300; i++) l.push([2 + k, { kind: "forecast", q: `Q${i}`, by: `m${k % 5}`, p: 0.1 + 0.05 * k, why: "ü".repeat(900) }]);
  const big = judge({ entries: chain(l), now: day(50) }).status; assert.ok(Buffer.byteLength(JSON.stringify(big.data)) < 50000); assert.ok(big.data.trimmed); assert.ok(big.text.length <= 200);
});
const watch = () => JSON.parse(execFileSync(process.execPath, [path.join(here, "../watch.mjs")], { env: env(), encoding: "utf8" }));
/** Which fields there are, without their values: lists by all that their items have. */
const shape = (x) => (Array.isArray(x) ? [...new Set(x.flatMap((y) => [shape(y)].flat()))].sort().map((s) => `[]${s}`) : x && typeof x === "object" ? Object.entries(x).flatMap(([k, v]) => [shape(v)].flat().map((s) => `.${k}${s}`)) : [""]);
test("the example has the watch's shape, and the shape the screen was drawn for", () => {
  const now = Date.now(); fs.writeFileSync(book(), exampleEntries(now).map((e) => `${JSON.stringify(e)}\n`).join("")); fs.mkdirSync(path.join(dir, "series")); fs.writeFileSync(path.join(dir, "series/a.json"), JSON.stringify(exampleSeries(now)));
  const real = watch(), made = example("full", now); assert.deepEqual(shape(real), shape(made)); assert.equal(real.text, made.text);
  assert.deepEqual(Object.keys(made.data), ["altered", "now", "asked", "open", "resolved", "needs", "whole", "people", "surprises", "decisions", "series"]);
  assert.deepEqual(Object.keys(made.data.open[0]), ["id", "topic", "type", "text", "unit", "closed", "due", "late", "blind", "stale", "asked", "close", "answer", "rules", "source", "base", "market", "now", "why", "latest", "course"]);
  assert.deepEqual(Object.keys(made.data.whole), ["by", "n", "gain", "low", "high", "verdict", "need", "judged", "calibration", "ranges", "slip", "bins"]); assert.deepEqual(Object.keys(made.data.decisions[0]), ["id", "title", "unit", "pick", "was", "verdict", "options", "flip", "info"]);
});
test("the course ends at today's number, and a blind round shows none", () => {
  for (const q of example().data.open) { if (q.blind) assert.deepEqual([q.now, q.course, q.latest], [null, [], []]); else { assert.deepEqual(q.course.at(-1).slice(1, 2), q.now.v.slice(0, 1)); for (const [, v, lo, hi] of q.course) assert.ok(lo <= v && v <= hi); } }
});
test("too few answers: how many are missing, and no example for a verdict nobody has", () => {
  const w = example("few").data.whole.calibration; assert.equal(w.says, null); assert.equal(w.n + w.need, 30); assert.deepEqual(example("full").data.whole.calibration.says[0], 0.8); assert.equal(example("empty").data.whole, null);
});
test("an old demo vanishes, and nothing else does", () => {
  fs.mkdirSync(path.join(dir, "demo-series")); fs.writeFileSync(path.join(dir, "demo-series/demo.json"), JSON.stringify(exampleSeries(1))); fs.writeFileSync(path.join(dir, "demo-series/mine.json"), "{}"); fs.writeFileSync(path.join(dir, "demo-book.jsonl"), exampleEntries(day(400)).map((e) => `${JSON.stringify(e)}\n`).join("")); run(...ASK);
  const s = watch(); assert.equal(s.data.asked, 1); assert.equal(s.data.series.length, 0); assert.ok(!fs.existsSync(path.join(dir, "demo-book.jsonl"))); assert.deepEqual(fs.readdirSync(path.join(dir, "demo-series")), ["mine.json"]); assert.ok(fs.existsSync(book()));
});
test("no buttons, no demo", () => {
  const mod = JSON.parse(fs.readFileSync(path.join(here, "../mod.json"), "utf8")); assert.equal(mod.actions, undefined); assert.ok(mod.app); assert.equal(run("demo", "load").status, 1);
});
test("market answers are read, cleaned and doubted", () => {
  const p = fromPolymarket({ question: "Will\u202e it\n rain?", slug: "x", outcomes: '["Yes", "No"]', outcomePrices: '["0.27", "0.73"]', bestBid: 0.2, bestAsk: 0.34, volume: "12", closed: false }); assert.equal(p.p, 0.27); assert.equal(p.question, "Will it rain?"); assert.equal(caution(p).length, 3);
  assert.equal(fromPolymarket({ outcomes: '["Lions", "Bears"]', outcomePrices: '["0.4","0.6"]' }), null); assert.equal(fromPolymarket({ outcomes: '["No", "Yes"]', outcomePrices: '["0.4","0.6"]' }).p, 0.6); assert.equal(fromPolymarket({ outcomes: '["Yes","No"]', outcomePrices: "broken" }).p, null);
  assert.ok(Math.abs(fromKalshi({ yes_bid_dollars: "0.1000", yes_ask_dollars: "0.1200", title: "t", status: "active" }).p - 0.11) < 1e-9); assert.equal(fromKalshi({ yes_bid_dollars: "0.0000", yes_ask_dollars: "1.0000", last_price_dollars: "0.0000" }).p, null, "nobody trades: no price");
  assert.equal(fromManifold({ outcomeType: "PERP" }), null); assert.equal(fromManifold({ outcomeType: "BINARY", probability: 0.4, url: "javascript:alert(1)" }).url, "");
});

// ---- the team's check ----
const project = () => { const p = path.join(dir, "project"); fs.mkdirSync(p, { recursive: true }); return p; };
const check = (p) => JSON.parse(execFileSync(process.execPath, [path.join(here, "../team/check.mjs")], { env: { ...env(), MNM_PROJECT: p }, encoding: "utf8" }));
test("the team's check, on planted projects", () => {
  const p = project(), say = (t, f = "forecast.md") => fs.writeFileSync(path.join(p, f), t); assert.equal(check(p).level, "ok");
  say("# Game\nA sword has a 30% chance to hit.", "README.md"); assert.equal(check(p).level, "ok", "no forecast report: not ours");
  say("Revenue grew 12% and margins 40%.\nTomorrow there is a 70% chance of rain."); assert.equal(check(p).level, "ok", "plain percentages and weather");
  say("There is a 60% chance that Birch ships in time."); assert.match(check(p).text, /points to no question/);
  run(...ASK); run("forecast", "Q1", "--by", "a", "--p", "0.6", "--why", "The last blocker is closed");
  say("There is a 60% chance [Q1] that Birch ships in time."); assert.match(check(p).text, /no evidence/);
  assert.equal(run("export", "Q1", "--evidence", p).status, 0); assert.equal(check(p).level, "ok"); say("A 40% chance that Birch is late [Q1]."); assert.equal(check(p).level, "ok", "the other side");
  say("There is an 80% chance [Q1] that Birch ships."); assert.match(check(p).text, /it says 80%/);
  say("There is a 60% chance [Q1] that Birch ships."); run("forecast", "Q1", "--by", "a", "--p", "0.3", "--why", "The date slipped again"); assert.match(check(p).text, /out of date/);
  run("export", "Q1", "--evidence", p); assert.match(check(p).text, /it says 60%/); say("There is a 30% chance [Q1] that Birch ships."); assert.equal(check(p).level, "ok");
  const f = path.join(p, "mnm-evidence/forecaster/Q1.json"), old = fs.readFileSync(f, "utf8"); fs.writeFileSync(f, old.replace("the release page", "my own guess")); assert.match(check(p).text, /edited/); fs.writeFileSync(f, old); assert.equal(check(p).level, "ok");
  assert.doesNotMatch(old, new RegExp(path.basename(home)), "no paths of this computer");
  fs.writeFileSync(book(), fs.readFileSync(book(), "utf8").replace('"p":0.6', '"p":0.7')); assert.match(check(p).text, /altered/);
});
test("evidence with a file: a changed input is seen", () => {
  const p = project(), d = path.join(p, "choice.json"); fs.writeFileSync(d, JSON.stringify(run("decide", "example").data)); const r = run("decide", d, "--keep", "--evidence", p); assert.equal(r.status, 0); assert.equal(r.data.id, "D1"); assert.equal(r.data.pick, "Test a week"); assert.equal(check(p).level, "ok");
  fs.appendFileSync(d, " "); assert.match(check(p).text, /changed since/); assert.equal(run("decide", "close", "D1", "--chose", "Ship now").status, 0); assert.equal(run("decide", "close", "D1", "--chose", "Ship now").status, 1);
  assert.deepEqual(recheck(p, { tool: "other" }).length, 1);
});
test("which words count as a chance", () => {
  const ps = (t) => claims(t).map((c) => c.p); assert.deepEqual(ps("a probability of 0.7 that"), [0.7]); assert.deepEqual(ps("The odds are about 35%."), [0.35]); assert.deepEqual(ps("70% likely"), [0.7]); assert.deepEqual(ps("`70% chance`\n```\n70% chance\n```"), []); assert.deepEqual(ps("CPU at 70%, 30% off, 5% of users"), []);
  assert.equal(judgeProject({ reports: [{ file: "CHANGELOG.md", text: "# Forecast\n50% chance" }], evidence: [], book: state([]), check: { ok: true } }).level, "ok");
});
test("the signs catch forecasting and leave weather, revenue and unit tests alone", () => {
  const { signs, experts } = JSON.parse(fs.readFileSync(path.join(here, "../mod.json"), "utf8")).team, fits = (g) => signs.some((s) => new RegExp(`\\b${s}\\b`, "i").test(g));
  for (const g of ["What is the probability that the bill passes by June?", "Compare our model with Polymarket", "Do a premortem of the launch", "Make a time series forecast from sales.csv", "How likely is it that the vendor folds?"]) assert.ok(fits(g), g);
  for (const g of ["Build a weather forecast widget", "Show the revenue forecast slide", "Assert the expected value of parse()", "Fix the knowledge base rate limiter", "Predict the next token faster", "Add odds and ends to the shop"]) assert.ok(!fits(g), g);
  assert.ok(signs.length >= 3 && signs.length <= 40 && experts.every((e) => e.eyes.length <= 240));
});
