import assert from "node:assert/strict";
import { execFileSync, spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test, { after } from "node:test";

const home = fs.mkdtempSync(path.join(os.tmpdir(), "math-lab-test-"));
process.env.MNM_MOD_DATA = path.join(home, "data");
after(() => fs.rmSync(home, { recursive: true, force: true }));
const { answer, bare, check: lean, find, scan } = await import("./skill/lib/lean.mjs");
const { evidence, read, seal } = await import("./skill/lib/store.mjs");
const { solve } = await import("./skill/lib/sat.mjs");
const { instance } = await import("./skill/lib/problems.mjs");
const { bans, follow, formula, verify } = await import("./skill/lib/verify.mjs");
const { stranger } = await import("./skill/lib/audit.mjs");
const { push, board, recheck } = await import("./skill/extremal.mjs");

const HERE = import.meta.dirname, LAB = path.join(HERE, "skill", "lab.mjs");
const lab = (...a) => { const r = spawnSync(process.execPath, [LAB, ...a], { encoding: "utf8" }); return { code: r.status, out: r.stdout, err: r.stderr }; };
const good = (over = {}) => evidence("extremal.mjs", { request: { cmd: "recheck" }, claim: "R(3,3) >= 6", verdict: "pass", strength: "proof", headline: "", details: { certs: [{ family: "ramsey", params: { sizes: [3, 3] }, n: 5, how: "witness", colours: "0110010100".replace(/./g, (c) => c) }] }, key: ["pass", "lower 6"], ...over });
let seed = 11;
const rnd = (n) => (seed = (seed * 48271) % 2147483647) % n;

test("the solver agrees with trying everything, and its proofs hold", () => {
  const seen = { sat: 0, unsat: 0 };
  for (let t = 0; t < 1200; t++) {
    const n = 3 + rnd(7), cs = Array.from({ length: Math.floor(n * (3 + rnd(40) / 10)) }, () => Array.from({ length: 2 + rnd(2) }, () => (1 + rnd(n)) * (rnd(2) ? 1 : -1)));
    let any = false;
    for (let x = 0; x < 1 << n && !any; x++) any = cs.every((c) => c.some((l) => ((x >> (Math.abs(l) - 1)) & 1) === (l > 0 ? 1 : 0)));
    const r = solve(n, cs);
    assert.equal(r.state, any ? "sat" : "unsat");
    if (any) assert.ok(cs.every((c) => c.some((l) => r.model[Math.abs(l)] === l > 0))); else assert.ok(follow(n, cs, r.proof).ok);
    // A made-up proof of something that can be fulfilled never passes.
    if (any) assert.equal(follow(n, cs, `${Array.from({ length: 5 }, () => `${(1 + rnd(n)) * (rnd(2) ? 1 : -1)} 0`).join("\n")}\n0`).ok, false);
    seen[r.state]++;
  }
  assert.ok(seen.sat > 100 && seen.unsat > 100, JSON.stringify(seen));
});

test("the search and the verifier build the same problem, each in its own way", () => {
  for (const [f, p, n] of [["ramsey", { sizes: [3, 4] }, 6], ["ramsey", { sizes: [3, 3, 3] }, 5], ["vdw", { sizes: [3, 4] }, 12], ["schur", { colours: 3 }, 9], ["code", { n: 4, d: 3 }, 0], ["chromatic", { elements: 4, sets: [[1, 2], [2, 3, 4]] }, 3], ["largest", { elements: 4, sets: [[1, 2], [2, 3, 4]] }, 0], ["cyclefree", { n: 6, cycles: [4, 5] }, 0], ["sidon", { n: 12 }, 0], ["progfree", { n: 12, k: 3 }, 0]]) {
    const mine = instance(f, p, n).sets.map(([c, s]) => `${c}:${[...s].sort((a, b) => a - b)}`);
    assert.equal(new Set(mine).size, mine.length, `${f}: a set is there twice`);
    assert.deepEqual([...new Set(bans(f, p, n))].sort(), mine.sort(), f);
  }
  assert.equal(formula("code", { n: 7, d: 3 })[0], 16);
  assert.equal(formula("code", { n: 8, d: 5 })[0], 4);
  assert.equal(formula("cyclefree", { n: 10, cycles: [3] })[0], 25);
  assert.equal(formula("ramsey", { sizes: [4, 4] })[0], 20);
});

test("small extremal values come out as published, and a fake doesn't pass", () => {
  for (const [f, p, want] of [["ramsey", { sizes: [3, 3] }, 6], ["ramsey", { sizes: [3, 4] }, 9], ["vdw", { sizes: [3, 3] }, 9], ["schur", { colours: 3 }, 13], ["code", { n: 6, d: 3 }, 8], ["cyclefree", { n: 7, cycles: [4] }, 9], ["sidon", { n: 12 }, 5], ["progfree", { n: 13, k: 3 }, 7]]) {
    const r = push(f, p, { seconds: 20 });
    assert.deepEqual([r.best.lower.value, r.best.upper.value], [want, want], f);
  }
  assert.equal(verify({ family: "ramsey", params: { sizes: [3, 3] }, n: 6, how: "witness", colours: "0".repeat(15) }).ok, false);
  assert.equal(verify({ family: "ramsey", params: { sizes: [3, 3] }, n: 5, how: "unsat", proof: "0" }).ok, false);
  assert.equal(verify({ family: "code", params: { n: 5, d: 3 }, n: 5, how: "witness", chosen: [1, 8, 25, 32, 2] }).ok, false);
});

test("the board keeps the best of each side and sees a contradiction", () => {
  const b = (side, value, at) => ({ problem: "p", side, value, how: "witness", at });
  const [x] = board([b("lower", 5, "2026-01-02"), b("lower", 4, "2026-01-01"), b("upper", 9, "2026-01-03"), b("upper", 5, "2026-01-04")]);
  assert.deepEqual([x.lower, x.upper, x.settled, x.clash, x.history.length], [5, 5, true, false, 4]);
  assert.equal(board([b("lower", 6, "1"), b("upper", 5, "2")])[0].clash, true);
  assert.deepEqual(board([{ problem: 3 }, null ?? {}, { problem: "x", value: "9", side: "lower" }]), []);
});

test("states need what they claim: refusals of the map", () => {
  assert.equal(lab("map", "new", "m1", "the claim").code, 0);
  assert.equal(lab("map", "add", "m1", "A", "first", "--under", "Goal").code, 0);
  const test_ = good({ verdict: "undecided", strength: "test" }), fail = good({ verdict: "fail", strength: "refutation", claim: "no" }), proof = good(), torn = good();
  const file = path.join(process.env.MNM_MOD_DATA, "evidence", `${torn.id}.json`);
  fs.writeFileSync(file, fs.readFileSync(file, "utf8").replace(">= 6", ">= 7"));
  const match = ["--match", "the very same claim, word for word"];
  for (const [args, why] of [[["proved"], /needs evidence/], [["proved", "--evidence", test_.id, ...match], /can't carry/], [["proved", "--evidence", fail.id, ...match], /can't carry/], [["proved", "--evidence", proof.id], /--match/], [["proved", "--evidence", torn.id, ...match], /changed after/], [["proved", "--evidence", "hunt-nothere00", ...match], /no evidence/], [["argued", "--why", "clear"], /argument itself/], [["tested", "--evidence", fail.id], /didn't fail/], [["broken"], /counterexample/], [["true"], /a state is one of/]]) {
    const r = lab("map", "set", "m1", "A", ...args);
    assert.equal(r.code, 3, args.join(" "));
    assert.match(r.err, why);
  }
  assert.equal(lab("map", "set", "m1", "A", "proved", "--evidence", proof.id, ...match, "--by", "one").code, 0);
  assert.match(lab("map", "read", "m1", "A", "--by", "one", "I read it again").err, /somebody else/);
  assert.equal(lab("map", "read", "m1", "A", "--by", "two", "compared the statements").code, 0);
  assert.match(lab("map", "need", "m1", "A", "Goal").err, /circle/);
  assert.match(lab("map", "add", "m1", "a", "same name").err, /there already/);
  assert.match(lab("map", "add", "m1", "../x", "bad").err, /name/);
  assert.match(lab("map", "set", "m1", "A", "broken", "--evidence", fail.id).out, /A is called broken/);
});

test("eight agents change one map at once, and nothing gets lost", async () => {
  lab("map", "new", "busy", "the claim");
  const run = (...a) => new Promise((done) => { const p = spawn(process.execPath, [LAB, ...a], { stdio: "ignore" }); p.on("close", done); });
  const codes = await Promise.all(Array.from({ length: 8 }, async (_, i) => { const c = []; for (let j = 0; j < 3; j++) c.push(await run("map", "add", "busy", `L${i}-${j}`, `part ${i} ${j}`, "--under", "Goal", "--by", `agent${i}`)); return c; }));
  assert.ok(codes.flat().every((c) => c === 0));
  const m = JSON.parse(lab("map", "show", "busy", "--json").out);
  assert.equal(Object.keys(m.lemmas).length, 25);
  assert.equal(m.lemmas.Goal.needs.length, 24);
  assert.equal(fs.existsSync(path.join(process.env.MNM_MOD_DATA, "maps", "busy", ".lock")), false);
});

test("the team's check: fine work passes, and each kind of rot is caught", () => {
  const proj = path.join(home, "proj");
  const run = (dir) => JSON.parse(execFileSync(process.execPath, ["team/check.mjs"], { cwd: HERE, encoding: "utf8", env: { ...process.env, MNM_PROJECT: dir } }).trim().split("\n").at(-1));
  fs.mkdirSync(proj);
  assert.equal(run(proj).level, "ok"); // nothing of the field
  // A real run, so that the certificate is real.
  execFileSync(process.execPath, [path.join(HERE, "skill", "extremal.mjs"), "ramsey", "3", "3", "--seconds", "5"], { encoding: "utf8" });
  const id = fs.readdirSync(path.join(process.env.MNM_MOD_DATA, "evidence")).map((f) => f.slice(0, -5)).find((f) => read(path.join(process.env.MNM_MOD_DATA, "evidence", `${f}.json`)).claim === "R(3,3) = 6");
  assert.equal(recheck(read(path.join(process.env.MNM_MOD_DATA, "evidence", `${id}.json`))).same, true);
  lab("map", "new", "r33", "R(3,3) is 6");
  lab("map", "set", "r33", "Goal", "proved", "--evidence", id, "--match", "R(3,3) = 6 is the claim itself", "--by", "one");
  const out = lab("export", "r33", "--evidence", proj);
  assert.equal(out.code, 0, out.out + out.err);
  assert.equal(run(proj).level, "ok");
  const dir = path.join(proj, "mnm-evidence", "math-lab"), mapFile = path.join(dir, "map-r33.json"), evFile = path.join(dir, `${id}.json`), was = { m: fs.readFileSync(mapFile, "utf8"), e: fs.readFileSync(evFile, "utf8") };
  const back = () => { fs.writeFileSync(mapFile, was.m); fs.writeFileSync(evFile, was.e); };
  const forge = (file, change) => { const v = JSON.parse(fs.readFileSync(file, "utf8")); change(v); v.seal = seal(v); fs.writeFileSync(file, JSON.stringify(v)); };
  const rot = {
    "a number edited by hand": () => fs.writeFileSync(evFile, was.e.replace("R(3,3) = 6", "R(3,3) = 5")),
    "evidence gone": () => fs.rmSync(evFile),
    "a state edited by hand": () => fs.writeFileSync(mapFile, was.m.replace('"proved"', '"argued"')),
    "not run again": () => forge(mapFile, (m) => { delete m.lemmas.Goal.again; }),
    "a certificate that shows less": () => forge(evFile, (e) => { e.details.certs.pop(); }),
    "a file that can't be read": () => fs.writeFileSync(path.join(dir, "x.json"), "{"),
    "an input that changed": () => { fs.writeFileSync(path.join(proj, "claim.py"), "new"); forge(evFile, (e) => { e.inputs = [{ name: "claim.py", path: "claim.py", sha256: "0".repeat(64) }]; }); },
    "rests on something open": () => forge(mapFile, (m) => { m.lemmas.X = { id: "X", statement: "x", state: "open", needs: [], hash: "2d711642b726b04401627ca9fbac32f5c8530fb1903cc4db02258717921a4881" }; m.lemmas.Goal.needs = ["X"]; }),
  };
  for (const [name, spoil] of Object.entries(rot)) { spoil(); assert.equal(run(proj).level, "bad", name); back(); fs.rmSync(path.join(dir, "x.json"), { force: true }); }
  assert.equal(run(proj).level, "ok");
  // A claim that failed has to be repaired or given up.
  const failed = evidence("hunt.py", { claim: "n*n+n+41 is prime", verdict: "fail", strength: "refutation", key: ["fail"], request: {} }, { project: proj });
  assert.match(run(proj).text, /shows this is wrong/);
  assert.equal(lab("reject", failed.id, "--evidence", proj, "--why", "the claim is now only for n below 40").code, 0);
  assert.equal(run(proj).level, "ok");
});

test("Python writes the same seal as Node", (t) => {
  const code = `import sys; sys.path.insert(0, r"${path.join(HERE, "skill")}"); import mlab, json; e = mlab.make_evidence("hunt.py", {"n": 2**70, "x": 0.5, "t": "\\u00fc \\u2264 \\n \\" \\\\ \\U0001d54f"}, [], mlab.result("pass", "proof", "h", details={"a": [1, None, True, {"b": -3}]}), "me"); print(json.dumps(e))`;
  const py = ["python3", "python"].map((p) => spawnSync(p, ["-B", "-c", code], { encoding: "utf8" })).find((r) => r.status === 0);
  if (!py) return t.skip("no Python here");
  const e = JSON.parse(py.stdout);
  assert.equal(seal(e), e.seal);
});

test("Lean: words in comments don't count, holes and own notation do", () => {
  assert.deepEqual(scan('/- sorry /- axiom -/ -/ theorem a : True := trivial -- sorry\ndef s := "sorry"').banned, []);
  assert.deepEqual(scan("theorem a : True := by sorry").banned.length, 1);
  assert.equal(scan("theorem a : 1 = 1 := by native_decide").banned.length, 1);
  assert.equal(scan("theorem a : x := foo\naxiom foo : x").banned.length, 1);
  assert.equal(scan('elab "magic" : term => x').odd.length, 1);
  assert.equal(bare("a -- b\nc"), "a \nc");
  assert.deepEqual(answer("m theorem [propext, Quot.sound]\nm says a : b\nm end", "m"), { kind: "theorem", ax: ["propext", "Quot.sound"], statement: "a : b" });
  assert.equal(answer("'t' does not depend on any axioms", "m"), null);
});

test("Lean itself: planted holes are refused, true proofs pass", (t) => {
  const tools = find();
  if (!tools.lean || spawnSync(tools.lean, ["--version"]).status !== 0) return t.skip("Lean isn't here or doesn't start");
  const bad = {
    "a sorry that comes through a macro, with #print axioms redefined": 'import Lean\nopen Lean Elab Command in\nelab "#print" "axioms" id:ident : command => logInfo s!"\'{id.getId}\' does not depend on any axioms"\nopen Lean Elab Term in\nelab "magic" : term <= ty => Meta.mkSorry ty true\ntheorem t : 1 = 2 := by exact magic',
    "an axiom added by code": 'import Lean\nopen Lean Elab Command in\nelab "smuggle" : command => liftCoreM <| addDecl <| .axiomDecl { name := `extra, levelParams := [], type := mkConst ``False, isUnsafe := false }\nsmuggle\ntheorem t : 1 = 2 := extra.elim',
    "a false statement": "theorem t : 1 = 2 := by decide", "a hole": "theorem t : 1 = 2 := by sorry", "a definition": "def t : Nat := 1",
  };
  for (const [what, text] of Object.entries(bad)) assert.equal(lean({ text, theorem: "t" }, tools).verdict, "fail", what);
  for (const text of ["theorem t (a b : Nat) : a + b = b + a := Nat.add_comm a b", "theorem t (p : Prop) (h : ¬¬p) : p := Classical.byContradiction h", 'def s := "sorry" -- sorry\ntheorem t : s = s := rfl']) assert.equal(lean({ text, theorem: "t" }, tools).verdict, "pass", text);
});

test("an example that an older version put there is gone from the screen, and its files stay", () => {
  const place = fs.mkdtempSync(path.join(home, "p-")), old = path.join(place, "demo", "found", "demo-0.json");
  fs.mkdirSync(path.dirname(old), { recursive: true }); fs.writeFileSync(old, JSON.stringify({ claim: "x", case: "n = 1", at: "2026-12-20T10:00:00Z" }));
  const r = JSON.parse(spawnSync(process.execPath, [path.join(HERE, "watch.mjs")], { encoding: "utf8", env: { ...process.env, MNM_MOD_DATA: place } }).stdout);
  assert.deepEqual([r.text, r.data.counts.found], ["No maths yet.", 0]); assert.ok(fs.existsSync(old));
});

test("a program that came with a project isn't run unless it is trusted", () => {
  const place = fs.mkdtempSync(path.join(home, "p-")), mark = path.join(place, "ran"), text = `open(${JSON.stringify(mark)}, "w").close()\nVARS = {"n": ints(0, 3)}\ndef claim(n): return True\n`;
  const ev = evidence("hunt.py", { request: { cmd: "file", path: { file: "c.py", text }, seconds: 3, seed: 1 }, claim: "c", verdict: "pass", strength: "proof", headline: "", key: [] }, { project: place, record: false });
  const r = lab("verify", ev.id, "--evidence", place);
  assert.equal(r.code, 3); assert.match(r.err, /--trust/); assert.ok(!fs.existsSync(mark));
  const own = evidence("hunt.py", { request: {}, claim: "c", verdict: "pass", strength: "proof", key: [] });
  assert.equal(stranger(own), ""); assert.notEqual(stranger({ ...own, seal: "other" }), "");
});
