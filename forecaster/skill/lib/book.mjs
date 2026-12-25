// The forecast book: one append-only file where every line carries the hash of the line before it.
// What that proves: a line that was changed, removed or put in between later no longer fits, and the check says where.
// What it doesn't: somebody who rewrites the whole file from a point on gets a chain that fits again. Only a head hash kept
// elsewhere (a commit, a message) shows that. The times are this computer's clock, and names are what the writer said.
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const START = "0".repeat(64);
export const dataDir = () => process.env.MNM_MOD_DATA || path.join(process.env.MNM_HOME || path.join(os.homedir(), ".mnm"), "mods-data", "forecaster");
export const bookFile = (demo = false) => path.join(dataDir(), demo ? "demo-book.jsonl" : "book.jsonl");
export const sha = (text) => crypto.createHash("sha256").update(text).digest("hex");
/** The same text for the same content, whatever the order of the keys. */
export const canonical = (v) => (Array.isArray(v) ? `[${v.map(canonical).join(",")}]` : v && typeof v === "object" ? `{${Object.keys(v).filter((k) => v[k] !== undefined).sort().map((k) => `${JSON.stringify(k)}:${canonical(v[k])}`).join(",")}}` : JSON.stringify(v));
export const seal = (body, prev, n) => { const e = { n, ...body, prev }; return { ...e, hash: sha(canonical(e)) }; };
export const commitment = (nonce, body) => sha(`${nonce}\n${canonical(body)}`);

/** The lines of a book as entries; `torn` is a last line that was never written to its end. */
export function parse(text) {
  const lines = text.split("\n"), torn = lines.pop(), entries = [];
  for (const line of lines) { let e = null; try { e = JSON.parse(line); } catch {} entries.push(e && typeof e === "object" && !Array.isArray(e) ? e : { broken: true }); }
  return { entries, torn };
}
export function load(file = bookFile()) {
  let text = "";
  try { text = fs.readFileSync(file, "utf8"); } catch (e) { if (e.code !== "ENOENT") throw e; }
  return parse(text);
}
/** Follows the chain and the rules that hold for each entry. `head`: a hash somebody kept, which has to be in it. */
export function verify(entries, head = "") {
  const problems = [], close = new Map(), resolved = new Set(), sealed = new Map();
  let prev = START, at = "";
  const wrong = (i, why) => { if (problems.length < 20) problems.push({ line: i + 1, why }); };
  entries.forEach((e, i) => {
    if (e.broken) { wrong(i, "this line can't be read"); return; }
    const { hash, ...rest } = e;
    if (e.n !== i + 1) wrong(i, `it says it is number ${String(e.n).slice(0, 12)}; a line was removed or put in`);
    if (e.prev !== prev) wrong(i, "it doesn't follow the line before it");
    if (sha(canonical(rest)) !== hash) wrong(i, "its content was changed after it was written");
    if (!(Date.parse(e.at) >= 0) || e.at < at) wrong(i, "its time is before the line above");
    if (e.kind === "question") close.set(e.id, e.close);
    if (e.kind === "forecast" && close.has(e.q) && (e.at > close.get(e.q) || resolved.has(e.q))) wrong(i, `a forecast on ${String(e.q).slice(0, 9)} after it closed`);
    if (e.kind === "resolve") resolved.add(e.q);
    if (e.kind === "sealed") sealed.set(`${e.round} ${e.by}`, e.commit);
    if (e.kind === "reveal") for (const m of e.members ?? []) if (sealed.get(`${e.round} ${m.body?.by}`) !== commitment(m.nonce, m.body)) wrong(i, "a team member's number isn't the one that was sealed");
    prev = typeof hash === "string" ? hash : prev; at = e.at ?? at;
  });
  if (head && head !== START && !entries.some((e) => e.hash === head)) wrong(entries.length - 1, "the hash that was kept elsewhere isn't in this book: it was rewritten or cut");
  return { ok: !problems.length, count: entries.length, head: entries.at(-1)?.hash ?? START, problems };
}

const nap = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
/** One writer at a time. A lock left by a program that died is taken over after 30 seconds. */
function locked(file, work) {
  const lock = `${file}.lock`, mine = `${process.pid}-${crypto.randomUUID()}`, until = Date.now() + 40000;
  fs.mkdirSync(path.dirname(file), { recursive: true });
  for (;;) {
    try { fs.writeFileSync(lock, mine, { flag: "wx" }); break; } catch (e) {
      if (!["EEXIST", "EPERM", "EACCES", "EBUSY"].includes(e.code)) throw e;
      try { if (Date.now() - fs.statSync(lock).mtimeMs > 30000) { fs.renameSync(lock, `${lock}.${mine}`); fs.rmSync(`${lock}.${mine}`, { force: true }); continue; } } catch {}
      if (Date.now() > until) throw new Error(`the book is held by another program (${lock})`);
      nap(15 + Math.random() * 30);
    }
  }
  try { return work(); } finally { try { if (fs.readFileSync(lock, "utf8") === mine) fs.rmSync(lock, { force: true }); } catch {} }
}
/** `make(state, entries)` gives the new entries, decided while nobody else can write. Returns them sealed. */
export function append(make, { file = bookFile(), now = Date.now() } = {}) {
  return locked(file, () => {
    let { entries, torn } = load(file);
    if (torn) { // A program died in the middle of a line. That line was never confirmed to anybody: it is kept aside.
      fs.appendFileSync(`${file}.torn`, `${torn}\n`);
      const whole = fs.readFileSync(file); fs.truncateSync(file, whole.lastIndexOf(10) + 1);
    }
    const last = entries.at(-1), at = [new Date(now).toISOString(), last?.at ?? ""].sort().at(-1); // never before the last line, also when the clock went back
    let prev = last?.hash ?? START, n = entries.length;
    const made = [make(state(entries), entries)].flat().filter(Boolean).map((body) => { const e = seal({ at, ...body }, prev, ++n); prev = e.hash; return e; });
    if (made.length) fs.appendFileSync(file, made.map((e) => `${JSON.stringify(e)}\n`).join(""));
    return made;
  });
}

/** What the book says now: questions with all they have, rounds and decisions. */
export function state(entries) {
  const questions = new Map(), rounds = new Map(), decisions = new Map();
  for (const e of entries) {
    if (e.broken) continue;
    const q = questions.get(e.q);
    if (e.kind === "question") questions.set(e.id, { ...e, forecasts: [], prices: [], evidence: [], premortems: [], rounds: [], history: [], resolution: null });
    else if (e.kind === "decision") decisions.set(e.id, { ...e, closed: null });
    else if (e.kind === "decided") { const d = decisions.get(e.id); if (d) d.closed = e; }
    else if (!q) continue;
    else if (e.kind === "forecast") q.forecasts.push(e);
    else if (e.kind === "price") q.prices.push(e);
    else if (e.kind === "evidence") q.evidence.push(e);
    else if (e.kind === "premortem") q.premortems.push(e);
    else if (e.kind === "resolve") { if (q.resolution) q.history.push(q.resolution); q.resolution = e; }
    else if (e.kind === "round") { rounds.set(e.id, { ...e, sealed: {}, open: true }); q.rounds.push(e.id); }
    else if (e.kind === "sealed") { const r = rounds.get(e.round); if (r) r.sealed[e.by] = { at: e.at, commit: e.commit }; }
    else if (e.kind === "reveal") {
      const r = rounds.get(e.round); if (!r) continue;
      Object.assign(r, { open: false, revealedAt: e.at, left: e.left, members: r.members, answers: e.members.map((m) => m.body), pool: e.pool });
      for (const m of e.members) q.forecasts.push({ ...m.body, q: e.q, round: e.round, at: r.sealed[m.body.by]?.at ?? e.at });
      if (e.pool) q.forecasts.push({ ...e.pool, q: e.q, round: e.round, at: e.at });
      q.forecasts.sort((a, b) => (a.at < b.at ? -1 : a.at > b.at ? 1 : 0));
    }
  }
  return { questions, rounds, decisions };
}
export const openRound = (book, q) => q.rounds.map((id) => book.rounds.get(id)).find((r) => r?.open && !q.resolution);
export const nextId = (map, letter) => `${letter}${Math.max(0, ...[...map.keys()].map((k) => Number(k.slice(1)) || 0)) + 1}`;
