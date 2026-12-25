// The research part: statistics against published values and by simulation, the ledger with several writers, evidence, and the check of a team's claims.
import assert from "node:assert/strict";
import { execFileSync, spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { save } from "../skill/lib/evidence.mjs";
import * as L from "../skill/lib/ledger.mjs";
import { git as gitOf, hashPath, hidden } from "../skill/lib/record.mjs";
import * as S from "../skill/lib/stats.mjs";
import { plain, program, sha } from "../skill/lib/store.mjs";
import { claims, judge, wrong } from "../team/check.mjs";

const near = (a, b, by = 1e-3) => assert.ok(Math.abs(a - b) <= by, `${a} is not ${b}`), seeds = (v) => v.map((value, seed) => ({ seed, value }));
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "mod lab research "));
process.env.MNM_MOD_DATA = path.join(tmp, "data");
after(() => fs.rmSync(tmp, { recursive: true, force: true }));

test("t distribution, sample size and Holm against tables", () => {
  for (const [p, df, t] of [[0.05, 4, 2.776], [0.05, 10, 2.228], [0.01, 9, 3.25], [0.1, 1, 6.314], [0.05, 120, 1.98]]) { near(S.tInv(p, df), t); near(S.tP(t, df), p, 1e-4); }
  near(S.zInv(0.05), 1.95996, 1e-4);
  assert.deepEqual([S.pairsFor(0.5, 1), S.pairsFor(1, 1), S.pairsFor(0.8, 1)], [34, 10, 15]); // G*Power: matched pairs, two sides, 80%
  S.holm([0.01, 0.04, 0.03, 0.005]).forEach((p, i) => near(p, [0.03, 0.06, 0.06, 0.02][i], 1e-12));
});
test("paired, Welch and sign flip against known answers", () => {
  // Student's sleep data, as in R's t.test: paired t = -4.0621, p = 0.002833; Welch t = -1.8608, df = 17.776, p = 0.07939
  const a = [0.7, -1.6, -0.2, -1.2, -0.1, 3.4, 3.7, 0.8, 0, 2], b = [1.9, 0.8, 1.1, 0.1, -0.1, 4.4, 5.5, 1.6, 4.6, 3.4], d = b.map((x, i) => x - a[i]);
  near(S.paired(d).p, 0.002833, 1e-6); near(S.welch(a, b).p, 0.07939, 1e-5); near(S.welch(a, b).df, 17.776);
  assert.equal(S.signFlip([1, 2, 3, 4, 5]), 2 / 32);
  const [lo, hi] = S.bootstrap(d); assert.ok(lo > 0.7 && lo < 1.1 && hi > 2.1 && hi < 2.6);
});
test("compare: each verdict", () => {
  const base = seeds([0.8, 0.81, 0.79, 0.8, 0.805]), plus = (x) => base.map((r, i) => ({ seed: r.seed, value: r.value + x + [0.001, -0.001, 0.002, 0, -0.002][i] })), v = (b, o) => S.compare({ a: base, b, ...o }).verdict;
  assert.equal(v(plus(0.03)), "real"); assert.equal(v(plus(0.03), { goal: "min" }), "worse"); assert.equal(v(plus(0)), "noise");
  assert.equal(v(plus(0.004), { useful: 0.02 }), "small");
  assert.equal(S.compare({ a: seeds([0.8]), b: seeds([0.9]) }).verdict, "more");
  assert.equal(S.compare({ a: seeds([0.8, 0.8, 0.8]), b: seeds([0.9, 0.9, 0.9]) }).same, true, "seeds that change nothing aren't used");
  assert.equal(S.compare({ a: base, b: plus(0.03).map((r) => ({ ...r, seed: r.seed + 50 })) }).paired, false);
  assert.notEqual(v([{ seed: 0, value: 0.81 }, { seed: 1, value: 0.83 }, { seed: 2, value: 0.79 }, { seed: 3, value: 0.82 }, { seed: 4, value: 0.805 }], { variants: 20 }), "real");
});
test("compare: how often it is fooled, and how often it sees a true gain", () => {
  const r = S.random(5), g = () => Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r()), T = process.env.RATES ? 1500 : 300;
  /** Seeds share half of their variance, as the same data order and start do. The gain is in units of the spread of one run. */
  const pair = (n, gain) => { const a = [], b = []; for (let i = 0; i < n; i++) { const s = g() * 0.007; a.push({ seed: i, value: 0.8 + s + g() * 0.007 }); b.push({ seed: i, value: 0.8 + gain * 0.01 + s + g() * 0.007 }); } return { a, b }; };
  const rate = (f) => { let n = 0; for (let i = 0; i < T; i++) n += f(); return n / T; }, real = (x) => ["real", "small"].includes(x.verdict), one = (n, gain) => rate(() => real(S.compare({ ...pair(n, gain), useful: 0.005 })));
  // Ten versions that are all as good as the baseline, and the best one is shown.
  const best = (variants) => rate(() => { let top = null; const { a } = pair(5, 0); for (let k = 0; k < 10; k++) { const b = a.map((x) => ({ seed: x.seed, value: x.value + g() * 0.01 })), m = S.mean(b.map((x) => x.value)); if (!top || m > top.m) top = { m, b }; } return real(S.compare({ a, b: top.b, useful: 0.005, variants })); });
  // Seeds are added until it says yes, at most to 10.
  const peek = (honest) => rate(() => { const { a, b } = pair(10, 0); for (let n = 3; n <= 10; n++) if (real(S.compare({ a: a.slice(0, n), b: b.slice(0, n), useful: 0.005, looks: honest ? n - 2 : 1 }))) return 1; return 0; });
  const got = { null5: one(5, 0), null3: one(3, 0), gain1at5: one(5, 1), gain2at5: one(5, 2), gain2at3: one(3, 2), gain1at10: one(10, 1), best: best(10), bestNaive: best(1), peek: peek(true), peekNaive: peek(false) };
  if (process.env.RATES) console.log(JSON.stringify(got));
  assert.ok(got.null5 < 0.06 && got.null3 < 0.07 && got.best < 0.05 && got.peek < 0.08, JSON.stringify(got));
  assert.ok(got.gain2at5 > 0.75 && got.bestNaive > got.best * 2 && got.peekNaive > got.peek, JSON.stringify(got));
});
test("held-out luck: the bound is above the mean of the best of k equal models, and not far", () => {
  const r = S.random(3), n = 1000, p = 0.8;
  for (const k of [5, 20]) {
    let sum = 0;
    for (let t = 0; t < 120; t++) { let top = 0; for (let j = 0; j < k; j++) { let hit = 0; for (let i = 0; i < n; i++) hit += r() < p; top = Math.max(top, hit / n); } sum += top - p; }
    const bound = S.luck(p, n, k); assert.ok(sum / 120 <= bound && bound < 2 * (sum / 120), `${sum / 120} ${bound}`);
  }
  assert.equal(S.luck(0.8, 100, 1), 0);
});

// ---- the ledger
test("two sides from the ledger: looks and versions are counted by themselves", () => {
  const a = L.create({ name: "base", metric: "acc" }), b = L.create({ name: "new", metric: "acc", baseline: a.id }), c = L.create({ name: "other", metric: "acc", baseline: a.id });
  for (const [x, plus] of [[a, 0], [b, 0.05], [c, 0]]) for (let s = 0; s < 4; s++) L.addRun(x.id, { run: `${x.id}${s}`, seed: s, value: 0.8 + plus + s / 1000 + (plus && s % 2 ? 0.002 : 0) });
  L.addRun(b.id, { run: "dead", seed: 9, value: null, failed: "out of memory" });
  L.addRun(b.id, { run: `${b.id}0`, seed: 0, value: 0.851 }); // the same run again replaces
  L.look(b.id, a.id, 3);
  const all = L.experiments(), B = L.find("new", all), r = L.against(L.find("base", all), B, { all });
  assert.deepEqual([r.verdict, r.variants, r.looks, B.runs.length, L.facts(B).failed, L.facts(B).n], ["real", 2, 2, 5, 1, 4]);
  assert.throws(() => L.against(L.find("base", all), { ...B, metric: "loss" }), /same metric/);
  assert.throws(() => L.find("nothing", all), /no experiment/);
  assert.equal(L.board(all)[0].x.name, "new");
});
test("many writers at once lose nothing", async () => {
  const dir = path.join(tmp, "many"), code = `import { create, addRun } from ${JSON.stringify(new URL("../skill/lib/ledger.mjs", import.meta.url).href)}; const x = create({ name: "w" + process.pid, metric: "m", hypothesis: "x".repeat(500) }); for (let i = 0; i < 100; i++) addRun(x.id, { seed: i, value: i });`;
  await Promise.all(Array.from({ length: 6 }, () => new Promise((ok) => spawn(process.execPath, ["--input-type=module", "-e", code], { env: { ...process.env, MNM_MOD_DATA: dir } }).on("close", ok))));
  const all = L.fold(fs.readFileSync(path.join(dir, "ledger.jsonl"), "utf8").trim().split("\n").map((l) => JSON.parse(l)));
  assert.deepEqual(all.map((x) => x.runs.length), Array(6).fill(100));
});
const TRIED = [["dropout 0.5", "The model overfits, so more dropout should close the gap to validation"], ["cosine schedule", "Constant learning rate jumps around at the end; cosine decay should settle"], ["label smoothing 0.1", "Over-confident outputs hurt calibration"], ["mixup", "Mixing images makes the small dataset larger"], ["bigger batch 512", "Gradient noise is too high with batch 64"], ["adamw weight decay 0.05", "Weights grow without bound"], ["lora rank 64", "Rank 8 is too small to learn the style"], ["warmup 1000 steps", "Loss spikes in the first steps"], ["ema weights", "Averaged weights give smoother samples"], ["flash attention", "Attention takes half of the step time"], ["augment random crop", "Objects are always centred"], ["lower learning rate 1e-5", "Fine-tuning forgets the pretrained features"]].map(([name, hypothesis], i) => ({ id: `e${i}`, name, hypothesis, runs: [] }));
test("similar finds an earlier try in other words, and leaves new ideas alone", () => {
  const same = [["add dropout against overfitting", 0], ["use a cosine learning rate decay", 1], ["smooth the labels", 2], ["mix pairs of images", 3], ["increase batch size to 512", 4], ["stronger weight decay", 5], ["higher LoRA rank", 6], ["longer warmup, the loss spikes", 7], ["exponential moving average of the weights", 8], ["faster attention with flash", 9], ["random crops as augmentation", 10], ["smaller learning rate for fine-tuning", 11]];
  const fresh = ["replace the tokenizer", "train on synthetic captions", "distill from a larger teacher", "quantize to int8", "gradient checkpointing saves memory", "curriculum from easy to hard"];
  const hits = same.filter(([q, i]) => L.similar(q, TRIED).slice(0, 3).some((s) => s.x.id === `e${i}`)), wrongly = fresh.filter((q) => L.similar(q, TRIED).length);
  if (process.env.RATES) console.log(`similar: ${hits.length} of ${same.length} found, ${wrongly.length} of ${fresh.length} new ideas matched`, same.filter((s) => !hits.includes(s)).map((s) => s[0]), wrongly);
  assert.ok(hits.length >= 10 && wrongly.length <= 1);
});

// ---- evidence and the team's check
const proj = path.join(tmp, "project");
fs.mkdirSync(path.join(proj, "data"), { recursive: true });
fs.writeFileSync(path.join(proj, "train.py"), "print(1)\n"); fs.writeFileSync(path.join(proj, "data", "a.csv"), "x\n1\n"); fs.writeFileSync(path.join(proj, "data", "ä b.csv"), "x\n2\n");
const hashOf = (p) => hashPath(path.join(proj, p))?.hash ?? null;
const comparison = (over = {}) => { const values = { a: seeds([0.8, 0.81, 0.79, 0.8]), b: seeds([0.85, 0.862, 0.841, 0.85]) }, c = S.compare({ ...values, useful: 0.01, variants: 2, looks: 1 }); return { kind: "compare", name: "a vs b", verdict: c.verdict, ok: true, command: "compare", ids: ["e1", "e2"], goal: "max", useful: 0.01, variants: 2, looks: 1, values, inputs: [path.join(proj, "data")], ...over }; };
const put = (e) => fs.readFileSync(save(proj, e), "utf8"), CLAIM = ["Dropout improves val_acc from 80.1% to 82.0%."];
test("the check: a claim needs a comparison over seeds that still holds", () => {
  const good = put(comparison()), say = (files, lines) => judge({ files: files.map((t, i) => [`f${i}`, t]), lines, hashOf });
  assert.equal(say([], []).level, "ok"); assert.equal(say([], CLAIM).level, "bad"); assert.equal(say([good], CLAIM).level, "ok");
  assert.match(say([put(comparison({ ids: null }))], CLAIM).text, /isn't in the ledger/);
  assert.equal(say([put({ kind: "doctor", name: "d", verdict: "healthy", ok: true, command: "x" })], CLAIM).level, "bad", "a healthy training proves no gain");
  const outer = JSON.parse(good), edited = { ...outer, body: outer.body.replace("0.862", "0.962") };
  assert.match(wrong(JSON.stringify(edited), hashOf), /by hand/);
  assert.match(wrong(JSON.stringify({ ...edited, sha256: sha(edited.body) }), hashOf) || "same verdict", /same verdict|its seeds say/);
  const lie = put(comparison({ values: { a: seeds([0.8, 0.81, 0.79]), b: seeds([0.8, 0.79, 0.81]) }, verdict: "real" }));
  assert.match(wrong(lie, hashOf), /its seeds say/);
  assert.match(wrong(put({ kind: "leak", name: "l", verdict: "leak", ok: false, command: "x" }), hashOf), /found a leak/);
  assert.equal(wrong(put({ kind: "leak", name: "l", verdict: "leak", ok: false, command: "x", rejected: "old split" }), hashOf), "");
  assert.equal(wrong(good, hashOf), "");
  fs.appendFileSync(path.join(proj, "data", "a.csv"), "3\n");
  assert.match(wrong(good, hashOf), /has changed/);
});
test("the check: which lines are claims", () => {
  const yes = ["The new loss reduces validation loss from 0.41 to 0.36", "+2.1 points accuracy, better than the baseline", "Our model beats the baseline: F1 0.83 vs 0.79", "| cosine | val_acc 0.91 | improved by 0.02 |", "Accuracy increased to 93%", "This drops perplexity to 12.3", "AUC gains 0.01 over v2", "FID improved from 12 to 9"];
  const no = ["Accuracy should improve by 2%", "We expect a lower loss than 0.3", "The paper reported an accuracy better than 90%", "Goal: raise accuracy above 90%", "val_acc 0.80", "Improves the README in 3 places", "Reduces build time by 40%", "This is not better than the baseline: accuracy 0.80 vs 0.80", "Loss is computed over 3 heads", "> beats accuracy 90%", "No real gain in accuracy: 0.80 and 0.81", "Cuts memory by 2 GB", "TODO: check if accuracy improves with 3 seeds", "The loss of data was reduced to 0 by the backup", "Improve accuracy of the clock to 1 ms"];
  const caught = claims(yes).length, wrongly = claims(no);
  if (process.env.RATES) console.log(`claims: ${caught} of ${yes.length} caught, ${wrongly.length} of ${no.length} wrongly`, wrongly);
  assert.ok(caught === yes.length && wrongly.length <= 2, JSON.stringify([yes.filter((l) => !claims([l]).length), wrongly]));
});
test("a project's own git settings and programs never run", async () => {
  const evil = fs.mkdtempSync(path.join(os.tmpdir(), "ml-evil-")), hit = path.join(evil, "HIT").replaceAll("\\", "/"), git = (...a) => execFileSync("git", ["-C", evil, "-c", "user.name=t", "-c", "user.email=t@t", ...a], { stdio: "ignore" }), own = `sh -c 'echo x >> "${hit}"; cat'`;
  fs.writeFileSync(path.join(evil, "a.md"), "one\n"); fs.writeFileSync(path.join(evil, ".gitattributes"), "*.md filter=y diff=y\n");
  git("init", "-q"); git("add", "."); git("commit", "-qm", "x");
  for (const [k, v] of [["core.fsmonitor", `sh -c 'echo x >> "${hit}"'`], ["filter.y.clean", own], ["filter.y.required", "true"], ["diff.y.textconv", own]]) git("config", k, v);
  fs.writeFileSync(path.join(evil, "a.md"), "two\n"); fs.rmSync(hit, { force: true });
  const r = spawnSync(process.execPath, [path.resolve(import.meta.dirname, "../team/check.mjs")], { encoding: "utf8", env: { ...process.env, MNM_PROJECT: evil } });
  assert.equal(JSON.parse(r.stdout).level, "ok");
  assert.ok((await gitOf(evil)).info.dirty);
  assert.ok(!fs.existsSync(hit), "something of the project ran");
  if (process.platform === "win32") assert.ok(path.isAbsolute(program("git")) && path.isAbsolute(program("not-there")), "a bare name would be looked for in the project first");
  fs.rmSync(evil, { recursive: true, force: true });
});
test("compare: one seed run again and again is one seed", () => {
  const a = [1, 2, 3, 4, 5].map((seed) => ({ seed, value: 0.8 + seed / 1000 }));
  assert.equal(S.compare({ a, b: [1, 1, 1, 1].map((seed) => ({ seed, value: 0.9 })) }).verdict, "more");
  const again = [...a, a[0], a[1]].map((r) => ({ ...r, value: r.value + 0.05 }));
  assert.deepEqual([S.compare({ a, b: again }).n, S.compare({ a, b: again }).paired, S.compare({ a, b: again }).verdict], [5, true, "real"]);
  assert.equal(S.compare({ a: a.map(({ value }) => ({ value })), b: again.map(({ value }) => ({ value })) }).b.n, 7, "without seeds each counts");
});
test("a key that a log prints doesn't get on", () => {
  for (const k of ["sk-ant-api03-abcdefghijkl12345", "hf_abcdefghijklmnopqrstuvwxyz012345", "rpa_ABCDEFGHIJ0123456789XYZ", "ghp_a1B2a1B2a1B2a1B2a1B2a1B2"]) assert.equal(plain(`using key=${k} now`), "using key=*** now");
  assert.equal(plain("sk-learn-contrib-something-else task-12345678901234567890"), "sk-learn-contrib-something-else task-12345678901234567890");
});
test("a secret on a command line isn't recorded", () => {
  const kept = JSON.stringify(hidden(["python", "train.py", "--api-key", "abcdef123456", "--token=zzz999zzz", "hf_abcdefghijklmnopqrstuvwxyz012345", "--lr", "0.1"]));
  for (const s of ["abcdef123456", "zzz999zzz", "hf_abc"]) assert.ok(!kept.includes(s), kept);
  assert.ok(kept.includes("--lr") && kept.includes("0.1"));
});
const python = ["python3", "python"].find((p) => spawnSync(p, ["-c", "import sys; sys.exit(sys.version_info < (3, 9))"]).status === 0);
test("the Python tools make the same hashes and evidence", { skip: !python }, () => {
  const code = "import sys; sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True; import mnm_evidence as e; [print(e.hash_path(p)['hash']) for p in sys.argv[2:]]", files = [path.join(proj, "data"), path.join(proj, "train.py")];
  const r = spawnSync(python, ["-B", "-c", code, path.resolve(import.meta.dirname, "../skill"), ...files], { encoding: "utf8" });
  assert.deepEqual(r.stdout.trim().split(/\r?\n/), files.map((f) => hashPath(f).hash), r.stderr);
});
