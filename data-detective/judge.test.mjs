// node --test data-detective/judge.test.mjs. Reads no data and writes nothing. The mod itself never runs this file.
import assert from "node:assert/strict";
import { test } from "node:test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { holm, report, tries, view } from "./judge.mjs";
import { dropExample } from "./store.mjs";
import { near, seal, tags, together as said, wrong } from "./team/evidence.mjs";
import { example } from "./tests/example.mjs";

const NOW = 1e12, HOUR = 3600000, P = "C:/x/a.csv";
const set = (over) => ({ id: "d1", name: "a.csv", path: P, sha256: "A", bytes: 5, mtime: 7, level: "ok", issues: [], tables: [{ name: "a", rows: 9, cols: 2 }], looked: NOW - HOUR, ...over });
const find = (over) => ({ id: "f1", say: "It is 3", value: 3, trust: "strong", why: [], argv: [], inputs: [{ path: P, sha256: "A", bytes: 5 }], at: NOW, ...over });
const line = (key, p, over) => ({ key, p, family: "d1", sha: "A", question: key, at: NOW, ...over });
const see = (over) => view({ datasets: [set()], findings: [find()], stats: { [P]: { size: 5, mtime: 7, sha: "A" } }, now: NOW, ...over });
const texts = (v) => v.alerts.map((a) => a.text);

test("unchanged data and its findings stand quietly", () => {
  const v = see(), s = report(v);
  assert.deepEqual([v.counts.stand, v.alerts.length, s.level], [1, 0, "ok"]);
  assert.match(s.text, /^1 finding stands/);
});
test("changed or missing data takes its findings down", () => {
  const v = see({ stats: { [P]: { size: 5, mtime: 9, sha: "B" } } });
  assert.deepEqual([v.counts.stand, v.counts.again, v.level], [0, 1, "warn"]);
  assert.ok(texts(v).some((t) => /changed: It is 3/.test(t)));
  assert.equal(see({ stats: { [P]: { gone: true } } }).findings[0].stale, "gone");
  assert.equal(see({ stats: { [P]: { size: 5, mtime: 9, sha: "A" } } }).counts.stand, 1, "a new time with the same content is no change");
  assert.equal(see({ findings: [find({ rederived: { ok: false } })] }).findings[0].stale, "differs");
});
test("a breach is bad only for the version that was checked", () => {
  const check = { id: "d1", sha256: "A", bytes: 5, mtime: 7, level: "bad", at: NOW, breaches: [{ level: "bad", text: "price is gone" }], drift: [{ column: "x", size: 0.3 }] };
  const v = see({ checks: [check] });
  assert.deepEqual([v.level, texts(v)[0]], ["bad", "a.csv broke its contract: price is gone"]);
  const later = see({ checks: [check], findings: [], stats: { [P]: { size: 6, mtime: 9, sha: "B" } } });
  assert.deepEqual([later.level, later.datasets[0].contract.level], ["warn", "old"]);
  const fine = see({ findings: [], checks: [{ ...check, sha256: "B", bytes: 6, mtime: 9, level: "ok", breaches: [] }], stats: { [P]: { size: 6, mtime: 9, sha: "B" } } });
  assert.equal(fine.level, "ok", "new data that keeps the contract is no alarm");
});
test("too old, only when somebody said how fresh it must be", () => {
  const stats = { [P]: { size: 5, mtime: NOW - 30 * HOUR, sha: "A" } };
  assert.equal(see({ stats }).alerts.length, 0);
  assert.match(texts(see({ stats, datasets: [set({ fresh_hours: 24 })] }))[0], /30 hours old/);
});
test("bad health of raw data is shown, but rings no alarm", () => {
  const v = see({ datasets: [set({ level: "bad", issues: [{ level: "bad", text: "codes" }] })] });
  assert.deepEqual([v.level, v.datasets[0].level], ["ok", "bad"]);
});
test("Holm as in Python, and tries counted for each dataset", () => {
  assert.deepEqual(holm([0.01, 0.04, 0.03, 0.005, 0.2]).map((x) => Number(x.toFixed(9))), [0.04, 0.09, 0.09, 0.025, 0.2]);
  const forty = Array.from({ length: 40 }, (_, i) => line(`q${i}`, (i + 1) / 41));
  assert.deepEqual(tries(forty).filter((t) => t.state === "held").length, 0);
  assert.equal(tries(forty).filter((t) => t.state === "chance").length, 2);
  assert.equal(tries([line("a", 0.001), line("b", 0.3, { family: "d2" })])[0].of, 1);
  assert.equal(tries([line("a", 0.2), line("a", 0.01)]).length, 1, "the same question on the same data is one try");
  assert.equal(tries([line("a", 0.2), line("a", 0.03, { sha: "B" })])[0].fixed, 0.06, "looking again after it grew is another");
  assert.equal(tries([line("a", 1e-9, { flags: ["turns-round"] })])[0].state, "misleading");
});
test("nothing looked at is nothing to show", () => assert.deepEqual(report(view({ now: NOW })), { level: "ok", text: "Nothing looked at yet.", data: null }));
test("the example has exactly the shape the screen draws", () => {
  const s = example(), keys = (x) => Object.keys(x).sort().join(" ");
  assert.equal(keys(s.data), "alerts counts datasets findings level more");
  assert.equal(keys(s.data.counts), "again datasets findings held raw stand tried");
  for (const f of s.data.findings) assert.equal(keys(f), "age files from high id kind low moved rejected say show stale stamp stands trust unit value why");
  for (const d of s.data.datasets) assert.equal(keys(d), "cleaned cols columns contract from id issues level looked name rows state tables");
  assert.equal(keys(s.data.findings.find((f) => f.from).from), "file in old out steps");
  assert.deepEqual([...new Set(s.data.findings.map((f) => f.stamp))], ["Data changed since", "Holds up", "Association only", "Shaky", "Fell apart"], "all five, and what needs a look first");
  assert.ok(s.data.datasets.some((d) => d.columns.some((c) => /^\d{16}$/.test(c.wrong) && c.twice)));
  assert.equal(s.data.datasets.find((d) => d.name === "orders_raw.csv").cleaned, "orders.csv");
});
test("a finding goes back to the raw file, and says when that has a newer version", () => {
  const lineage = [{ id: "l", inputs: [{ path: "C:/x/raw.csv", sha256: "R" }], output: { path: P, sha256: "A" }, steps: [{}, {}], rows_in: 9, rows_out: 7 }], stats = { [P]: { size: 5, mtime: 7, sha: "A" }, "C:/x/raw.csv": { size: 1, mtime: 1, sha: "NEW" } };
  assert.deepEqual(see({ lineage, stats }).findings[0].from, { file: "raw.csv", steps: 2, in: 9, out: 7, old: true });
});
test("example data an earlier version loaded goes, and only that", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "dd-old-")), old = path.join(dir, "demo");
  try {
    fs.mkdirSync(old); fs.writeFileSync(path.join(old, "mine.csv"), "a"); dropExample(dir);
    assert.ok(fs.existsSync(old), "without the mark it stays");
    fs.writeFileSync(path.join(old, "demo.json"), "{}"); fs.mkdirSync(path.join(dir, "datasets")); dropExample(dir);
    assert.deepEqual(fs.readdirSync(dir), ["datasets"]);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});
test("stays small, clean and alive with too much and with nonsense", () => {
  const long = "x\u0000\u202e ".repeat(500), stats = { [P]: { gone: true } };
  const v = view({ now: NOW, stats, datasets: Array.from({ length: 300 }, (_, i) => set({ columns: Array(200).fill({ name: long, level: "bad", empty: "9".repeat(16), wrong: "<b>", twice: "1".repeat(16) }), id: `d${i}`, name: long, issues: Array(20).fill({ level: "bad", text: long }) })), findings: Array.from({ length: 300 }, () => find({ say: long, why: Array(9).fill(long) })),
    ledger: Array.from({ length: 5000 }, (_, i) => line(`k${i}`, 0.5, { question: long })), lineage: Array.from({ length: 50 }, () => ({ id: "l", inputs: [{ path: P }], steps: Array(40).fill({ do: long, did: long }), output: { path: long } })) });
  const s = report(v);
  assert.ok(Buffer.byteLength(JSON.stringify(s.data)) < 50000, String(Buffer.byteLength(JSON.stringify(s.data))));
  assert.ok(s.text.length <= 200 && !/[\u0000\u202e]/.test(JSON.stringify(s)));
  view({ now: NOW, datasets: [{}, set({ issues: 3, tables: null })], findings: [{}, find({ inputs: null, trust: "surely" })], ledger: [{}, { key: "a" }], lineage: [{}], checks: [{}] });
});

// ---- the team's check
const proof = (over) => { const r = { id: "ab12", say: "It is 14.2", value: 14.21, trust: "fair", rejected: false, argv: ["ask"], inputs: [{ path: "a.csv", sha256: "A", bytes: 1 }], ...over }; return { ...r, seal: seal(r) }; };
test("the seal is the one Python makes", () => assert.equal(seal({ b: [1, 2.5, -0.1, 1e-9, 123456789.123, 1e300, true, null, 3.0], a: { é: 'x"\n', A: 0 }, seal: "x" }), "315c6c914ac86f6161c31931a0a28fd01546c9d4055288a5adccde5d5d7eaa0b"));
test("proofs: sound ones pass, edited, stale, refused ones don't", () => {
  assert.equal(wrong("ab12.json", proof(), { "a.csv": "A" }), null);
  assert.equal(wrong("ab12.json", proof({ trust: "not supported", rejected: true }), { "a.csv": "A" }), null);
  assert.match(wrong("ab12.json", { ...proof(), value: 15 }, { "a.csv": "A" }), /by hand/);
  assert.match(wrong("ab12.json", { ...proof({ trust: "not supported" }), trust: "strong" }, { "a.csv": "A" }), /by hand/);
  assert.match(wrong("other.json", proof(), { "a.csv": "A" }), /by hand/);
  assert.match(wrong("ab12.json", proof(), { "a.csv": "B" }), /changed since/);
  assert.match(wrong("ab12.json", proof(), { "a.csv": null }), /is gone/);
  assert.match(wrong("ab12.json", proof({ trust: "not supported" }), { "a.csv": "A" }), /doesn't support/);
  assert.match(wrong("ab12.json", proof({ inputs: [] }), {}), /no data/);
  assert.match(wrong("ab12.json", null, {}), /no proof/);
  for (const p of ["\\\\srv\\x.csv", "//srv/x.csv", "~///srv/x.csv", "\\??\\UNC\\srv\\x.csv"]) assert.match(wrong("ab12.json", proof({ inputs: [{ path: p, sha256: "A" }] }), {}), /network share/);
  assert.match(wrong("ab12.json", proof({ argv: ["contract", "check", "a.csv", "--contract=//srv/x"] }), { "a.csv": "A" }), /network share/);
});
test("numbers in a report are held against their proof, as they are rounded there", () => {
  const known = new Map([["ab12", proof()], ["share", proof({ id: "share", value: 0.1234 })], ["big", proof({ id: "big", value: 1234567 })]]);
  const say = (t) => tags("r.md", t, known);
  assert.deepEqual(say("Orders bring 14.2 EUR [dd:ab12], 12% [dd:share], in all 1,234,567 [dd:big] or 1.23 million [dd:big]."), []);
  assert.equal(say("Orders bring 15.2 EUR [dd:ab12]").length, 1);
  assert.equal(say("20% [dd:share]").length, 1);
  assert.match(say("7 [dd:nope]")[0], /no proof/);
  assert.ok(near("1,200", 1234) && !near("1,300", 1234) && near("-0.5", 0.52));
});
test("the check's last line", () => {
  assert.equal(said([], { proofs: 0 }).level, "ok");
  assert.equal(said(["x"], { proofs: 1 }).level, "bad");
  assert.ok(said(Array(50).fill("y".repeat(400)), { proofs: 1 }).text.length <= 200);
});
