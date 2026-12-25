// The formulas against known answers: by hand, from tables, or worked out a second way.
import assert from "node:assert/strict";
import test from "node:test";
import { betaCdf, betaInv, logit, mean, meanInterval, random, rateInterval, sd, tCdf, tInv } from "../skill/lib/stats.mjs";
import { brier, calibration, coverage, crps, fit, logLoss, needed, quantileLoss, spans, verdict } from "../skill/lib/score.mjs";
import { correct, recalibrate } from "../skill/lib/calibrate.mjs";
import { disagreement, pool } from "../skill/lib/pool.mjs";
import { baseRates, bayes, consistent, failures, fermi, formula } from "../skill/lib/reason.mjs";
import { decide } from "../skill/lib/decide.mjs";
import { past, rates, worthOf } from "./simulate.mjs";
const near = (a, b, e = 1e-6) => assert.ok(Math.abs(a - b) <= e, `${a} is not ${b}`);

test("distributions match the tables", () => {
  near(tInv(0.975, 10), 2.228139, 1e-5); near(tInv(0.975, 1), 12.7062, 1e-3); near(tCdf(2, 5), 0.949030, 1e-6);
  near(betaCdf(0.3, 2, 5), 1 - (0.7 ** 6 + 6 * 0.3 * 0.7 ** 5), 1e-10); near(betaInv(0.5, 3, 3), 0.5);
  const [low, high] = rateInterval(9, 40, 0.95); near(betaCdf(low, 9.5, 31.5), 0.025); near(betaCdf(high, 9.5, 31.5), 0.975);
  assert.deepEqual(rateInterval(0, 10)[0], 0);
  const r = random(4), x = Array.from({ length: 40000 }, () => r.normal()); near(mean(x), 0, 0.02); near(sd(x), 1, 0.02);
});
test("scores by hand", () => {
  near(brier({ yes: 0.7, no: 0.3 }, "yes"), 0.09); near(brier({ yes: 0.7, no: 0.3 }, "no"), 0.49);
  near(brier({ a: 0.5, b: 0.3, c: 0.2 }, "a"), (0.25 + 0.09 + 0.04) / 2); near(logLoss({ yes: 0.5, no: 0.5 }, "no"), Math.log(2));
  near(quantileLoss({ 10: 0, 50: 5, 90: 10 }, 8), (2 * (0.1 * 8 + 0.5 * 3 + 0.1 * 2)) / 3);
});
test("CRPS: exact for a cloud, and the known value of a normal distribution", () => {
  const s = [1, 4, 6], y = 3, slow = mean(s.map((x) => Math.abs(x - y))) - mean(s.flatMap((a) => s.map((b) => Math.abs(a - b)))) / 2;
  near(crps(s, y), slow, 1e-12);
  const r = random(2); near(crps(Array.from({ length: 100000 }, () => r.normal()), 0), (Math.SQRT2 - 1) / Math.sqrt(Math.PI), 0.004); // Gneiting and Raftery 2007
});
test("honest numbers score best", () => {
  const cost = (p) => 0.3 * brier({ yes: p, no: 1 - p }, "yes") + 0.7 * brier({ yes: p, no: 1 - p }, "no");
  for (const p of [0.1, 0.25, 0.35, 0.6]) assert.ok(cost(0.3) < cost(p));
});
test("a forecast counts for as long as it stood", () => {
  const f = [{ at: "2026-01-01T00:00:00.000Z" }, { at: "2026-01-04T00:00:00.000Z" }, { at: "2026-01-20T00:00:00.000Z" }], s = spans(f, f[0].at, "2026-01-11T00:00:00.000Z");
  assert.equal(s.length, 2); near(s[0].w, 0.3); near(s[1].w, 0.7);
  assert.deepEqual(spans(f, f[2].at, f[2].at), [{ f: f[2], w: 1 }]);
});
test("the calibration fit finds the truth, and shrinks when there is little", () => {
  const r = random(9), big = past(r, { n: 20000, slope: 2, shift: 0.6 }).flatMap((x) => x.pairs), m = fit(big, 3);
  near(m.b, 0.5, 0.04); near(m.a, -0.3, 0.05); // logit(said) = 0.6 + 2 t, so t = -0.3 + 0.5 logit(said)
  const few = past(r, { n: 6, slope: 2 }).flatMap((x) => x.pairs), gap = (pull) => Math.abs(fit(few, pull).b - 1); assert.ok(gap(0.1) < gap(0.5) && gap(0.5) < gap(50) && gap(0.01) < 0.01);
  near(correct(0.9, { a: 0, b: 1 }), 0.9);
});
test("verdicts: a perfect forecaster is seen, none is given on few, skill isn't made up", () => {
  const r = random(21), T = 300;
  assert.equal(verdict(past(r, { n: 19 })).verdict, "too few"); assert.equal(verdict(past(r, { n: 19 })).need, 1);
  assert.equal(verdict(past(r, { n: 60, center: -9, spread: 0.1 })).verdict, "too few", "all ended in no: nothing was tested");
  assert.ok(rates(T, () => past(r, { n: 160 }), (x) => verdict(x).verdict === "better") > 0.85);
  assert.ok(rates(T, () => past(r, { n: 80, slope: 0, noise: 0.6, base: (_, q) => 1 / (1 + Math.exp(-0.6 * q.normal())) }), (x) => ["better", "worse"].includes(verdict(x).verdict)) < 0.1);
  near(needed(0.05, 0.2), Math.ceil((2.8 * 4) ** 2), 0);
});
test("calibration: the calibrated one is left alone, the overconfident one is caught", () => {
  const r = random(5), T = 300, off = (x) => !["fits", "too few"].includes(calibration(x).verdict);
  assert.ok(rates(T, () => past(r, { n: 80 }), off) < 0.1);
  assert.ok(rates(T, () => past(r, { n: 80, slope: 2.5 }), (x) => calibration(x).verdict === "overconfident") > 0.85);
  assert.equal(calibration(past(r, { n: 25 })).verdict, "too few");
});
test("the correction helps the overconfident, and hardly touches the calibrated", () => {
  const r = random(6), run = (how) => Array.from({ length: 120 }, () => worthOf(r, how)), bad = run({ n: 100, slope: 2.5 }), good = run({ n: 100 });
  assert.ok(bad.filter((x) => x.used).length > 95); assert.ok(bad.every((x) => x.gain >= 0)); assert.ok(mean(bad.map((x) => x.gain)) > 0.06);
  assert.ok(good.filter((x) => x.used).length < 12); assert.ok(mean(good.map((x) => x.gain)) > -0.003);
  assert.equal(recalibrate(past(r, { n: 39, slope: 3 })).verdict, "too few");
});
test("the correction learns from the numbers before an earlier correction, or it would correct twice", () => {
  const r = random(8), items = past(r, { n: 300, slope: 2.2 }), first = recalibrate(items);
  const later = items.map((x) => ({ ...x, pairs: x.pairs.map((p) => ({ ...p, p: correct(p.p, first.map) })) }));
  assert.deepEqual(recalibrate(later).map, first.map); assert.equal(calibration(later).verdict, "fits");
});
test("coverage of ranges", () => {
  const make = (k, n) => Array.from({ length: n }, (_, i) => ({ covered: i < k ? 1 : 0 }));
  assert.equal(coverage(make(24, 30)).verdict, "fits"); assert.equal(coverage(make(12, 30)).verdict, "ranges too narrow"); assert.equal(coverage(make(100, 100)).verdict, "ranges too wide"); assert.equal(coverage(make(2, 8)).verdict, "too few");
});
test("pooling in log odds", () => {
  const q = { type: "yesno" }, a = [{ by: "a", p: 0.8 }, { by: "b", p: 0.5 }];
  near(pool(q, a).p, 2 / 3); near(pool(q, a, { weights: { a: 3, b: 1 } }).p, 1 / (1 + 4 ** -0.75)); near(logit(pool(q, a, { d: 2 }).p), 2 * logit(2 / 3));
  const c = pool({ type: "choice", options: ["x", "y"] }, [{ by: "a", probs: { x: 0.8, y: 0.2 } }, { by: "b", probs: { x: 0.5, y: 0.5 } }]); near(c.probs.x, 2 / 3); near(c.probs.x + c.probs.y, 1);
  assert.deepEqual(pool({ type: "number" }, [{ by: "a", quantiles: { 10: 0, 50: 10, 90: 20 } }, { by: "b", quantiles: { 10: 10, 50: 30, 90: 60 } }]), { quantiles: { 10: 5, 50: 20, 90: 40 } });
  assert.equal(disagreement(q, [{ p: 0.2 }, { p: 0.7 }]).level, "high"); assert.equal(disagreement(q, [{ p: 0.5 }, { p: 0.55 }]).level, "low"); assert.equal(disagreement(q, [{ p: 0.01 }, { p: 0.12 }]).level, "high", "1% and 12% are far apart");
});
test("Bayes: the textbook test for a rare illness, and evidence with one cause", () => {
  near(bayes(0.01, [{ name: "test", lr: 0.8 / 0.096 }]).use, 0.0776, 1e-4); // Eddy 1982
  const r = bayes(0.5, [{ name: "a", lr: 4, group: "g" }, { name: "b", lr: 3, group: "g" }]); near(r.naive, 12 / 13); near(r.use, 0.8); assert.ok(r.notes.length); near(bayes(0.2, [{ name: "a", lr: 3, group: "g" }, { name: "b", lr: 1 / 3, group: "g" }]).use, 0.2);
  assert.ok(bayes(0.5, [2, 2, 2].map((lr) => ({ name: "x", lr }))).notes.some((n) => /same way/.test(n)));
});
test("base rates", () => {
  const r = baseRates([{ name: "a", k: 5, n: 20, w: 1 }, { name: "b", k: 60, n: 100, w: 1 }]); near(r.rate, 1 / (1 + Math.exp(-(logit(5.5 / 21) + logit(60.5 / 101)) / 2))); assert.ok(r.notes.some((n) => /disagree/.test(n)));
  assert.ok(baseRates([{ name: "a", k: 0, n: 30, w: 1 }]).rate > 0);
});
test("Fermi: products of lognormals have an exact answer", () => {
  const r = fermi("a * b / c", { a: { low: 10, high: 1000, shape: "lognormal" }, b: { low: 1, high: 4, shape: "lognormal" }, c: { low: 2, high: 2 } }, { draws: 60000 });
  near(Math.log(r.p50), Math.log(100), 0.03); const s = Math.hypot(Math.log(100), Math.log(4)) / 2; near(Math.log(r.p95 / r.p50), s, 0.05);
  assert.equal(r.drivers[0].name, "a"); assert.ok(r.drivers[0].narrower > 0.6 && r.drivers.length === 2);
  assert.throws(() => fermi("a/b", { a: { low: 1, high: 2, shape: "normal" } }), /No range for b/);
});
test("the calculator knows its order and runs no code", () => {
  const f = (t, v = {}) => formula(t).run(v); near(f("2+3*4^2/8-1"), 7); near(f("-2^2"), -4); near(f("2^3^2"), 512); near(f("(1-a)*1e3", { a: 0.5 }), 500); near(f("2*-3"), -6);
  for (const t of ["process.exit()", "a[0]", "1 2", "(1", "", "a=>1", "`x`"]) assert.throws(() => formula(t), Error, t);
});
test("consistency: what must be caught, and what must not", () => {
  const n = (p, kind, parts) => consistent(p, [{ kind, parts }]).length;
  assert.equal(n({ A: 0.6, B: 0.5 }, "implies", ["A", "B"]), 1); assert.equal(n({ A: 0.5, B: 0.6 }, "implies", ["A", "B"]), 0);
  assert.equal(n({ A: 0.3, B: 0.2 }, "deadlines", ["A", "B"]), 1); assert.equal(n({ A: 0.5, B: 0.4, C: 0.2 }, "one", ["A", "B", "C"]), 1); assert.equal(n({ A: 0.5, B: 0.3, C: 0.2 }, "one", ["A", "B", "C"]), 0);
  assert.equal(n({ A: 0.8, B: 0.7, C: 0.4 }, "and", ["A", "B", "C"]), 1); assert.equal(n({ A: 0.8, B: 0.7, C: 0.56 }, "and", ["A", "B", "C"]), 0); // at least 0.5
  assert.equal(n({ A: 0.3, B: 0.2, C: 0.6 }, "or", ["A", "B", "C"]), 1); assert.equal(n({ A: 0.7, G: 0.9, B: 0.5 }, "given", ["A", "G", "B"]), 1); assert.equal(n({ A: 0.6, B: 0.3 }, "most", ["A", "B"]), 0);
  assert.ok(failures(0.9, [{ p: 0.2 }, { p: 0.2 }]).clash); assert.ok(!failures(0.7, [{ p: 0.1 }, { p: 0.1 }]).clash);
});
test("decisions: umbrella by hand, with regret, the flip and the worth of knowing", () => {
  const d = { options: ["take", "leave"], outcomes: [{ name: "rain", p: 0.3 }, { name: "dry", p: 0.7 }], payoff: { take: { rain: 0, dry: -1 }, leave: { rain: -10, dry: 0 } } }, r = decide(d);
  assert.equal(r.pick, "take"); near(r.options[0].ev, -0.7); near(r.options[1].ev, -3); near(r.perfect, 0.7); near(r.flip.at, 1 / 11, 1e-5); assert.equal(r.flip.to, "leave"); assert.equal(r.options[0].regret, 1); assert.equal(r.leastRegret, "take");
  // A report that is right 9 times in 10: 0.3*0.9*0 + ... worked out by hand below.
  const i = decide({ ...d, info: [{ name: "report", cost: 0.1, signals: { wet: { rain: 0.9, dry: 0.1 }, sun: { rain: 0.1, dry: 0.9 } } }] }).info[0]; near(i.worth, Math.max(-0.07, -2.7) + Math.max(-0.63, -0.3) + 0.7);
  assert.equal(decide({ ...d, range: { rain: [0.2, 0.5] } }).verdict, "forecast doesn't matter"); assert.equal(decide({ ...d, range: { rain: [0.05, 0.5] } }).verdict, "depends on the forecast");
  const never = decide({ ...d, payoff: { take: { rain: 1, dry: 1 }, leave: { rain: 0, dry: 0 } } }); assert.equal(never.verdict, "forecast doesn't matter"); assert.deepEqual(never.dominated, ["leave"]); assert.equal(never.perfect, 0);
  assert.throws(() => decide({ ...d, outcomes: [{ name: "rain", p: 0.3 }, { name: "dry", p: 0.5 }] }), /add up to 80/);
});
test("dislike of risk: the sure amount matches the formula, also for big losses", () => {
  const d = { options: ["bet", "keep"], outcomes: [{ name: "win", p: 0.6 }, { name: "lose", p: 0.4 }], payoff: { bet: { win: 100, lose: -100 }, keep: { win: 0, lose: 0 } } };
  assert.equal(decide(d).pick, "bet"); const r = decide({ ...d, risk: 100 }); assert.equal(r.pick, "keep"); near(r.options[0].worth, -100 * Math.log(0.6 * Math.exp(-1) + 0.4 * Math.exp(1)));
  assert.ok(Number.isFinite(decide({ ...d, risk: 0.01 }).options[0].worth));
});
test("ten questions on one event are one piece of evidence, for calibration and ranges too", () => {
  const items = Array.from({ length: 40 }, (_, i) => ({ group: `g${i % 4}`, covered: i % 2, pairs: [{ p: 0.9, raw: 0.9, o: i % 2, w: 1 }] }));
  assert.deepEqual([calibration(items).n, calibration(items).verdict, coverage(items).n, coverage(items).verdict], [4, "too few", 4, "too few"]);
  // Every question asked three times: the same verdict as asked once, no surer.
  const once = past(random(3), { n: 80, slope: 2.5 }), a = calibration(once), b = calibration([...once, ...once, ...once]);
  assert.equal(b.n, 80); near(b.pValue, a.pValue, 1e-9);
});
