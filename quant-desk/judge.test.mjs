// node --test quant-desk/judge.test.mjs. Asks nobody and writes only in a throwaway folder. The mod itself never runs this file.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { choose, judge } from "./judge.mjs";
import { days, decay, limits, positions, trades, value } from "./skill/book.mjs";
import { check } from "./team/check.mjs";

const here = path.dirname(fileURLToPath(import.meta.url)), DAY = 86400000, NOW = Date.parse("2026-06-01T12:00:00Z"), near = (a, b, t = 1e-9) => assert.ok(Math.abs(a - b) <= t, `${a} instead of ${b}`);
const fill = (symbol, qty, price, more) => ({ symbol, source: "binance", qty, price, fee: 0, ...more });
/** Even random numbers from a seed, then the bell curve. */
const bell = (seed) => { let a = seed >>> 0; const u = () => { a = (a + 0x6d2b79f5) >>> 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; return () => Math.sqrt(-2 * Math.log(1 - u())) * Math.cos(2 * Math.PI * u()); };
const marks = (n, next, end = NOW) => { let e = 100000; return Array.from({ length: n + 1 }, (_, i) => { if (i) e *= 1 + next(i); const at = new Date(end - (n - i) * DAY).toISOString(); return { day: at.slice(0, 10), at, equity: e }; }); };

test("average cost: adding, closing part, going through zero", () => {
  let b = positions([fill("A", 2, 100), fill("A", 2, 110), fill("A", -1, 120)]);
  assert.deepEqual([b.open[0].qty, b.open[0].avg, b.realized], [3, 105, 15]);
  b = positions([fill("A", 2, 100), fill("A", -5, 90)]);
  assert.deepEqual([b.open[0].qty, b.open[0].avg, b.realized], [-3, 90, -20]);
  assert.equal(positions([fill("A", 2, 100), fill("A", -2, 90)]).open.length, 0);
  const v = value(1000, [fill("A", -2, 100, { fee: 1 })], { "binance:A": { price: 90, at: NOW } });
  assert.deepEqual([v.equity, v.net < 0, Math.round(v.gross * 1000)], [1019, true, Math.round((180 / 1019) * 1000)]);
  near(positions([fill("A", 1, 100.1, { mid: 100, fee: 0.1 })]).costBp, 20, 1e-6);
});
test("rebalancing: only what is worth a trade, and a lost price stops it", () => {
  const v = value(1000, [fill("A", 5, 100), fill("B", 1, 100)], { "binance:A": { price: 100 }, "binance:B": { price: 100 } }), prices = { "binance:A": { price: 100 }, "binance:B": { price: 100 }, "binance:C": { price: 10 } }, src = { A: "binance", B: "binance", C: "binance", D: "binance" };
  assert.deepEqual(trades(v, { A: 0.501, C: -0.2 }, prices, src), [{ symbol: "B", qty: -1 }, { symbol: "C", qty: -20 }]);
  assert.deepEqual(trades(v, { A: 0.5, B: 0.1, D: 0.1 }, prices, src), [{ symbol: "D", missing: true }]);
});
test("one mark a day, the last one, and lost days make a longer step", () => {
  const list = days([{ day: "2026-01-02", at: "2", equity: 2 }, { day: "2026-01-01", at: "1", equity: 1 }, { day: "2026-01-02", at: "1", equity: 9 }, { day: "x" }, null]);
  assert.deepEqual(list.map((m) => m.equity), [1, 2]);
  assert.equal(decay([{ day: "2026-01-01", at: "1", equity: 1 }, { day: "2026-01-11", at: "2", equity: 1 }], { mean: 0.001, sd: 0.01 }).days, 10);
});
test("the edge alarm: a dead edge is found, a healthy one is left alone", () => {
  const sd = 0.16 / Math.sqrt(365.25), mean = (2 * 0.16) / 365.25, run = (seed, drift) => { const g = bell(seed); return decay(marks(730, () => drift + sd * g()), { mean, sd, drawdowns: [[1000, -0.9]] }).score; };
  const over = (drift) => { let hits = 0; for (let s = 1; s <= 200; s++) { const g = bell(s * 7919 + 13), all = marks(730, () => drift + sd * g()), d = decay(all, { mean, sd }); if (d.path.some((x) => x >= d.limit)) hits++; } return hits / 200; };
  const alarm = over(0), falseAlarm = over(mean);
  assert.ok(alarm > 0.65, `found ${alarm}`); assert.ok(falseAlarm < 0.12, `false ${falseAlarm}`); assert.ok(Number.isFinite(run(3, 0)));
});
test("a drawdown no healthy run shows is an alarm at once; nothing promised, nothing to say", () => {
  const e = { mean: 0.0005, sd: 0.01, drawdowns: [[20, -0.05], [60, -0.09]] };
  assert.equal(decay(marks(10, (i) => (i === 9 ? -0.07 : 0)), e).state, "too deep");
  assert.equal(decay(marks(10, () => 0), e).state, "too early");
  assert.equal(decay(marks(10, () => 0), { mean: -1, sd: 1 }).state, "no expectation");
});
test("limits: money lost is bad, too much held is a warning", () => {
  const l = limits({ drawdown: -0.25, day: -0.01, gross: 2.5, net: -1.3, biggest: 0.1 }, { max_drawdown: 0.2, max_gross: -4 });
  assert.deepEqual(l.map((x) => x.level), ["bad", "ok", "warn", "near", "ok"]);
});

const paper = (over) => ({ id: "x", name: "X", capital: 100000, started: "2026-01-01T00:00:00Z", interval: "1d", source: "binance", stopped: null, expect: { mean: 0.0005, sd: 0.01, cost_bp: 13, drawdowns: [[500, -0.5]] }, fills: [fill("BTC", 1, 50000)], marks: marks(60, () => 0.0004), ...over });
const look = (records, more) => judge({ records, now: NOW, ...more }), fresh = { "binance:BTC": { price: 51000, at: NOW } };
test("the watch: quiet when fine, and says what is wrong when not", () => {
  assert.deepEqual([look({}).level, look({}).data.empty], ["ok", true]);
  const ok = look({ papers: [paper()], prices: fresh }); assert.equal(ok.level, "ok", ok.text); assert.match(ok.text, /1 on paper/); assert.equal(ok.data.book.positions[0].symbol, "BTC");
  assert.match(look({ papers: [paper()], prices: { "binance:BTC": { price: 51000, at: NOW - 3 * DAY } } }).text, /price of BTC is old/);
  assert.equal(look({ papers: [paper()], prices: { "binance:BTC": { price: 20000, at: NOW } } }).level, "bad");
  assert.match(look({ papers: [paper({ marks: marks(700, () => -0.0012) })], prices: fresh }).data.notes.map((n) => n.text).join(), /edge has faded/);
  assert.match(look({ papers: [paper()], prices: fresh, targets: { x: { bar_end: "2026-05-01T00:00:00Z" } } }).text, /signal is from 2026-05-01/);
  assert.equal(look({ papers: [paper({ stopped: "2026-02-01T00:00:00Z", marks: marks(700, () => -0.0012) })] }).level, "ok");
  assert.match(look({}, { failed: ["ETH"] }).text, /No price just now for ETH/);
  assert.match(look({ papers: [paper({ source: "yahoo", fills: [fill("AAPL", 1, 100, { source: "yahoo" })] })], prices: { "yahoo:AAPL": { price: 101, at: NOW - 3 * DAY } } }).text, /on paper/); // a weekend isn't stale
});
test("small whatever is in the records, and strange text stays text", () => {
  const long = "\u0007<img src=x>\n".repeat(500), v = (i) => ({ id: `s${i}`, name: long, idea: long, kind: "luck", reasons: Array(20).fill(long), good: Array(20).fill(long), change: long, equity: Array(5000).fill(1.23456789), bench: Array(5000).fill(1.2), drawdown: Array(5000).fill(-0.1), at: "2026-01-01" });
  const s = look({ verdicts: Array.from({ length: 200 }, (_, i) => v(i)), papers: Array.from({ length: 30 }, (_, i) => paper({ id: `s${i}`, marks: marks(900, () => 0.001) })), graves: Array.from({ length: 300 }, () => ({ at: "2026-01-01", name: long, why: long })), datasets: Array.from({ length: 300 }, () => ({ name: long, problems: [{ level: "bad", text: long }] })), prices: fresh });
  assert.ok(Buffer.byteLength(JSON.stringify(s)) < 50000, `${JSON.stringify(s).length}`); assert.ok(s.text.length <= 200 && !/[\u0007\n]/.test(s.data.strategies[0].name));
});
test("the demo never hides real trouble and never makes any", () => {
  const demo = look({ papers: [paper({ marks: marks(700, () => -0.0012) })], prices: fresh }, { demo: true }), none = look({}), sick = look({ papers: [paper()], prices: { "binance:BTC": { price: 20000, at: NOW } } });
  assert.deepEqual([choose(none, demo).level, choose(none, demo).data.demo, choose(sick, demo).level, choose(sick, null)], ["ok", true, "bad", sick]);
});
test("demo: goes in, shows, and comes out without a trace", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "qd-")), run = (...a) => JSON.parse(spawnSync(process.execPath, a, { cwd: here, env: { ...process.env, MNM_MOD_DATA: dir }, encoding: "utf8" }).stdout.trim().split("\n").at(-1));
  try {
    fs.writeFileSync(path.join(dir, "mine.txt"), "x");
    assert.equal(run("skill/demo.mjs", "load").level, "ok"); const s = run("watch.mjs");
    assert.ok(s.level === "ok" && s.data.demo && s.data.strategies.length >= 5 && s.data.book && s.data.graves.length && s.data.problems.length); assert.ok(s.data.notes.some((n) => /faded/.test(n.text)));
    run("skill/demo.mjs", "remove"); assert.equal(run("watch.mjs").data.empty, true); assert.ok(!fs.existsSync(path.join(dir, "demo")) && fs.existsSync(path.join(dir, "mine.txt")));
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test("honest-backtest: planted projects, those it must stop and those it must not", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "qd-")), sha = (x) => createHash("sha256").update(x).digest("hex"), code = "PARAMS = {}\ndef signal(d):\n    return d.close * 0\n", put = (f, t) => { fs.mkdirSync(path.dirname(path.join(dir, f)), { recursive: true }); fs.writeFileSync(path.join(dir, f), t); };
  const proof = (over = {}) => { const raw = `${JSON.stringify({ mod: "quant-desk", made: "2026-01-01T00:00:00Z", verdict: "real", cause: "", rejected: false, inputs: [{ file: "s/a.py", sha256: sha(code) }, { file: "p.csv", sha256: sha("1\n") }], seal: "", ...over }, null, 1)}\n`; put("mnm-evidence/quant-desk/a.json", raw.replace('"seal": ""', `"seal": "${sha(raw)}"`)); };
  const says = (level, words) => { const r = check(dir); assert.equal(r.level, level, r.text); assert.match(r.text, words); };
  try {
    put("app/signal.py", "import signal\ndef handler(d):\n    pass\n"); put("README.md", "A Sharpe ratio is a number"); says("ok", /No trading/); // nothing of the field
    put("s/a.py", code); put("p.csv", "1\n"); says("bad", /no fresh verdict/);
    proof(); says("ok", /real edge/); put("s/a.py", code.replaceAll("\n", "\r\n")); says("ok", /real edge/); // a checkout on Windows
    proof({ verdict: "unproven" }); says("ok", /unproven, so call it that/);
    proof({ verdict: "luck", cause: "tries" }); says("bad", /judged luck/); proof({ verdict: "broken", rejected: true }); says("ok", /rejected/);
    proof(); put("s/a.py", `${code}# changed`); says("bad", /no fresh verdict/); put("s/a.py", code); put("p.csv", "2\n"); says("bad", /p\.csv changed/); put("p.csv", "1\n");
    proof({ verdict: "luck" }); const f = "mnm-evidence/quant-desk/a.json"; put(f, fs.readFileSync(path.join(dir, f), "utf8").replace('"luck"', '"real"')); says("bad", /changed by hand/);
    proof({ inputs: [{ file: "../x.py", sha256: "0" }] }); says("bad", /outside/); put(f, "{"); says("bad", /can't be read/);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});
test("nothing in the mod can send an order", () => {
  const files = fs.readdirSync(here, { recursive: true }).filter((f) => /\.(mjs|py)$/.test(f) && !/test\.mjs$/.test(f)).map((f) => fs.readFileSync(path.join(here, f), "utf8")).join("\n");
  assert.ok(!/api\/v3\/order|\/v5\/order|createOrder|create_order|place_order|X-MBX-APIKEY|CB-ACCESS|hmac/i.test(files)); assert.ok(!/method:\s*["'](POST|PUT|DELETE)/i.test(files));
});
test("demo: no setting makes it take somebody's folder", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "qd-")), mine = path.join(dir, "demo", "app.js"), run = (what, env) => spawnSync(process.execPath, [path.join(here, "skill/demo.mjs"), what], { cwd: dir, encoding: "utf8", env: { ...process.env, ...env } }).status;
  try {
    fs.mkdirSync(path.dirname(mine)); fs.writeFileSync(mine, "x");
    assert.equal(run("remove", { MNM_MOD_DATA: "", MNM_HOME: path.join(dir, "mnm") }), 0); assert.ok(fs.existsSync(mine));
    for (const what of ["load", "remove"]) { assert.equal(run(what, { MNM_MOD_DATA: dir }), 1); assert.ok(fs.existsSync(mine)); }
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});
