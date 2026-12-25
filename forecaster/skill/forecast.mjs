#!/usr/bin/env node
// The forecast book on the command line: ask, forecast, resolve, score, and the thinking aids around it. Node 22 only, no installs.
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { parseArgs } from "node:util";
import { append, bookFile, commitment, dataDir, load, nextId, openRound, START, state, verify } from "./lib/book.mjs";
import { chance, outcome, outcomeText, percent, review, time, value, valueText } from "./lib/questions.mjs";
import { forecasters, MIN, report, scoreOne, verdict } from "./lib/score.mjs";
import { correct, recalibrate } from "./lib/calibrate.mjs";
import { current, disagreement, earned, pool, stretch } from "./lib/pool.mjs";
import { baseRates, bayes, consistent, failures, fermi } from "./lib/reason.mjs";
import { check as checkDecision, decide } from "./lib/decide.mjs";
import { caution, one, search } from "./lib/markets.mjs";
import { write as writeEvidence } from "./lib/evidence.mjs";
import { questionRow } from "./lib/view.mjs";

const OK = 0, USE = 1, NOT_YET = 2, SENT_BACK = 3, ALTERED = 4;
class Stop extends Error { constructor(text, code = USE, data = {}) { super(text); this.code = code; this.data = data; } }
const need = (x, text) => { if (!x) throw new Stop(text); return x; };
const text = (x, n, what) => { const t = String(x ?? "").replace(/[\u0000-\u0008\u000b-\u001f\u007f]+/g, " ").trim(); if (t.length > n) throw new Stop(`${what} is ${t.length} characters long, at most ${n}`); return t; };
const who = (o) => { const by = text(need(o.by, "--by is missing: who makes this forecast, such as a model's name, an agent's role or a person"), 60, "--by"); if (/^(base|fifty|market)$|^team:/i.test(by)) throw new Stop(`"${by}" is kept for the book itself. Take another name`); return by; };
const number = (x, what, lo = -Infinity, hi = Infinity) => { const n = Number(x); if (String(x).trim() === "" || !Number.isFinite(n) || n < lo || n > hi) throw new Stop(`${what} has to be a number${lo > -Infinity ? ` from ${lo}` : ""}${hi < Infinity ? ` to ${hi}` : ""}`); return n; };
const short = (x) => (x === null || x === undefined ? "-" : Math.abs(x) >= 1e6 || (x && Math.abs(x) < 0.001) ? x.toExponential(2) : Number(x.toPrecision(4)).toLocaleString("en-US", { maximumFractionDigits: 6 }));
const cut = (t, n) => (t.length > n ? `${t.slice(0, n - 1).trimEnd()}…` : t);

let demo = false;
const open = () => { const { entries, torn } = load(bookFile(demo)); return { entries, torn, check: verify(entries), ...state(entries) }; };
const find = (b, id) => b.questions.get(String(need(id, "Which question? Give its number, such as Q3")).toUpperCase()) ?? (() => { throw new Stop(`There is no question ${text(id, 20, "The number")}. "list" shows all`); })();
const change = (make) => { if (demo) throw new Stop("The demo can't be changed. Leave --demo out to write in the real book"); return append(make); };
const hidden = (b, q) => Boolean(openRound(b, q));
const said = (q) => `${q.id} ${q.text}`;
const splitLast = (x, sep) => { const at = x.lastIndexOf(sep); return at < 0 ? [x.trim(), ""] : [x.slice(0, at).trim(), x.slice(at + sep.length).trim()]; };

const S = { type: "string" }, B = { type: "boolean" }, M = { type: "string", multiple: true };
// Each command: how to use it, its options, and what it does. It returns { text, data, code?, next? }.
const commands = {
  ask: {
    use: `ask "<question?>" --type yesno|choice|number|date --rules "<what counts>" --source "<who decides>" --otherwise "<if the source is silent>" --close 2027-01-31
    [--resolve <date the answer is known>] [--options "A|B|Other"] [--exhaustive] [--unit USD] [--topic ai] [--group <same event>]
    [--base 0.2 --base-why "<class, k of n>"] [--words-ok "<why>"]   Exit 3: sent back, with what is missing`,
    options: { type: S, rules: S, source: S, otherwise: S, close: S, resolve: S, options: S, exhaustive: B, unit: S, topic: S, group: S, base: S, "base-why": S, "words-ok": S },
    run(o, [t]) {
      const now = Date.now(), q = { text: text(t, 300, "The question"), type: o.type ?? "yesno", rules: text(o.rules, 2000, "--rules"), source: text(o.source, 400, "--source"), otherwise: text(o.otherwise, 200, "--otherwise"), close: time(o.close) ?? "", resolve: o.resolve ? time(o.resolve) ?? "" : time(o.close) ?? "", options: o.options?.split("|").map((x) => text(x, 80, "An option")).filter(Boolean), exhaustive: o.exhaustive, unit: o.unit && text(o.unit, 30, "--unit"), topic: text(o.topic ?? "general", 40, "--topic").toLowerCase(), group: o.group && text(o.group, 60, "--group").toLowerCase(), wordsOk: o["words-ok"] && text(o["words-ok"], 200, "--words-ok"), base: undefined, baseWhy: undefined };
      const missing = review(q, now);
      if (o.close && !q.close) missing.push(`--close: "${cut(o.close, 30)}" is no date like 2027-01-31.`);
      if (o.resolve && !q.resolve) missing.push(`--resolve: "${cut(o.resolve, 30)}" is no date like 2027-01-31.`);
      if (q.type !== "choice") { delete q.options; delete q.exhaustive; }
      if (missing.length) throw new Stop(`Sent back: this question couldn't be resolved clearly.\n${missing.map((m) => `- ${m}`).join("\n")}\nNext: repair these and ask again. Nothing was written.`, SENT_BACK, { missing });
      if (o.base) {
        if (!(o["base-why"] ?? "").trim()) throw new Stop("--base needs --base-why: which cases it was counted from, such as \"9 of 40 earlier launches\"", SENT_BACK);
        q.base = value(q, { p: o.base, probs: o.base, quantiles: o.base }); q.baseWhy = text(o["base-why"], 300, "--base-why");
      }
      const norm = (x) => x.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
      const [e] = change((b) => { const twin = [...b.questions.values()].find((x) => !x.resolution && norm(x.text) === norm(q.text)); if (twin) throw new Stop(`${twin.id} asks the same and is still open. Forecast on that one`, USE, { id: twin.id }); return { kind: "question", id: nextId(b.questions, "Q"), ...q }; });
      return { text: `${e.id} is in the book: ${e.text}\nCloses ${e.close.slice(0, 10)}, answer due ${e.resolve.slice(0, 10)}. ${e.source} decides.${q.base ? "" : "\nNo base rate given. Without one it is compared with how often such questions ended in yes before."}`, data: { id: e.id, hash: e.hash }, next: `forecast.mjs base --class "<cases like this>: 9/40" for a base rate, then forecast.mjs forecast ${e.id} --p <0..1> --by <you> --why "<reasons>"` };
    },
  },
  forecast: {
    use: `forecast Q3 --by <who> --why "<reasons>" [--kind model|agent|person] --p 0.7 | --probs "A=0.5|B=0.3|Other=0.2" | --quantiles "10=120,50=150,90=210"
    [--recalibrate]   A new one replaces your last, which stays in the book. --recalibrate corrects by your own past, when that is proven`,
    options: { by: S, why: S, kind: S, p: S, probs: S, quantiles: S, recalibrate: B },
    run(o, [id]) {
      const by = who(o), why = text(need(o.why, "--why is missing: the reasons, in a sentence or two"), 1500, "--why"), kind = o.kind ?? "agent";
      if (why.length < 10) throw new Stop("--why needs a real reason (at least 10 characters)");
      if (!["model", "agent", "person"].includes(kind)) throw new Stop("--kind is model, agent or person");
      let was = null, note = "";
      const [e] = change((b) => {
        const q = find(b, id), now = new Date().toISOString();
        if (q.resolution) throw new Stop(`${q.id} is resolved already`);
        if (now > q.close) throw new Stop(`${q.id} closed on ${q.close.slice(0, 10)}. A forecast now wouldn't be one`);
        const r = openRound(b, q);
        if (r) throw new Stop(`${q.id} has a blind team round (${r.id}). ${r.members.includes(by) ? `Hand yours in with: team add ${r.id} --by "${by}" ...` : "Forecasts outside it wait until it is opened"}`);
        const v = value(q, o);
        if (o.recalibrate) {
          if (q.type !== "yesno") throw new Stop("--recalibrate works for yes/no questions only");
          const fix = recalibrate(report([...b.questions.values()], by).items);
          if (fix.use) { v.raw = v.p; v.p = correct(v.p, fix.map); note = `Corrected from ${percent(v.raw)} to ${percent(v.p)}, as your past forecasts ask for.`; } else note = `Not corrected: ${fix.why}.`;
        }
        was = q.forecasts.filter((f) => f.by === by).at(-1);
        return { kind: "forecast", q: q.id, by, who: kind, why, ...v };
      });
      const q = find(open(), id);
      return { text: [`${q.id}: ${by} says ${valueText(q, e)}${was ? `, before that ${valueText(q, was)}` : ""}`, note].filter(Boolean).join("\n"), data: { ...e }, next: was ? `forecast.mjs show ${q.id}` : `forecast.mjs premortem ${q.id} --way "<how it goes wrong>=0.1" to test it` };
    },
  },
  list: {
    use: "list [--all] [--due] [--topic ai]   Open questions with their latest numbers", options: { all: B, due: B, topic: S },
    run(o) {
      const b = open(), now = Date.now(), rows = [...b.questions.values()].filter((q) => (o.all || !q.resolution) && (!o.topic || q.topic === o.topic.toLowerCase())).map((q) => questionRow(b, q, now)).filter((r) => !o.due || r.due);
      return { text: rows.length ? rows.map((r) => `${r.id}  ${r.resolved ? `resolved: ${r.resolved}` : r.due ? "DUE" : `${r.days} days left`}  ${r.blind ? "blind round open" : r.latest.length ? r.latest.map((f) => `${f.by} ${f.text}`).join("; ") : "no forecast yet"}\n    ${r.text}`).join("\n") : o.due ? "Nothing is due" : "No open questions", data: { questions: rows }, next: o.due && rows.length ? "look the answers up at the source, then forecast.mjs resolve" : undefined };
    },
  },
  show: {
    use: "show Q3   All about one question: rules, every forecast, evidence, answer", options: {},
    run(o, [id]) {
      const b = open(), q = find(b, id), blind = hidden(b, q), lines = [said(q), `Rules: ${q.rules}`, `Decided by: ${q.source}. Otherwise: ${q.otherwise}`, `Closes ${q.close.slice(0, 10)}, answer due ${q.resolve.slice(0, 10)}. Topic ${q.topic}`];
      if (q.base) lines.push(`Base rate: ${valueText(q, q.base)} (${q.baseWhy})`);
      if (blind) { const r = openRound(b, q); lines.push(`Blind team round ${r.id}: ${Object.keys(r.sealed).length} of ${r.members.length} are in. All numbers are hidden until it opens.`); }
      else for (const f of q.forecasts) lines.push(`${f.at.slice(0, 16).replace("T", " ")}  ${f.by}: ${valueText(q, f)}  ${f.why ?? ""}`);
      for (const p of q.prices) if (!blind) lines.push(`${p.at.slice(0, 10)}  market ${percent(p.p)} (${p.site})`);
      for (const e of q.evidence) lines.push(`Evidence: ${e.text} (${e.source})${e.lr ? `, ratio ${e.lr}` : ""}`);
      if (!blind) for (const m of q.premortems) lines.push(`Could go wrong: ${m.ways.map((w) => `${w.name}${w.p ? ` ${percent(w.p)}` : ""}`).join("; ")}`);
      if (q.resolution) lines.push(`ANSWER: ${outcomeText(q, q.resolution.outcome)} (${q.resolution.source}), by ${q.resolution.by}${q.history.length ? `. Corrected ${q.history.length} time(s)` : ""}`);
      const { forecasts, prices, premortems, ...rest } = q;
      return { text: lines.join("\n"), data: blind ? { ...rest, blind: true } : q };
    },
  },
  resolve: {
    use: `resolve Q3 --answer yes|no|<option>|<number>|<date>|after|void --source "<page or file you looked at>" --saw "<what it says>" --by <who>
    [--known 2027-01-20 (when the answer was out; forecasts after it don't count)] [--early (before the due date)] [--correct "<why the earlier answer was wrong>"]`,
    options: { answer: S, source: S, saw: S, by: S, known: S, early: B, correct: S },
    run(o, [id]) {
      const by = who(o), source = text(need(o.source, "--source is missing: where you looked. An answer without a source isn't one"), 500, "--source"), saw = text(need(o.saw, "--saw is missing: what the source says, in its own words"), 1000, "--saw");
      if (source.length < 4 || saw.length < 8) throw new Stop("--source and --saw have to say something somebody else can check");
      if (/\b(i (think|guess|assume|believe)|probably|presumably|my guess|from memory|as far as i know|should have|unknown)\b/i.test(`${source} ${saw}`)) throw new Stop("That reads like a guess. Look at the source, or leave the question due and tell the user", SENT_BACK);
      const [e] = change((b) => {
        const q = find(b, id), now = new Date().toISOString(), known = o.known ? time(o.known) : undefined;
        if (o.known && !known) throw new Stop("--known has to be a date like 2027-01-20");
        // A day given without a time means its end, which is still ahead when it is today.
        const when = known && known > now && known.slice(0, 10) <= new Date(Date.now() + 86400000).toISOString().slice(0, 10) ? now : known;
        if (when > now) throw new Stop("--known is in the future");
        if (when && when < q.at) throw new Stop("--known is before the question was asked. Then it was never a forecast: use --answer void");
        if (q.resolution && !o.correct) throw new Stop(`${q.id} is resolved: ${outcomeText(q, q.resolution.outcome)}. To change it add --correct "<why it was wrong>"`);
        if (!q.resolution && openRound(b, q)) throw new Stop(`${q.id} has a blind round that isn't open yet. First: team close ${openRound(b, q).id} --why "..."`);
        if (!q.resolution && now < q.resolve && !o.early) throw new Stop(`${q.id} is due on ${q.resolve.slice(0, 10)}. When the answer is certain already, add --early and --known <date>`);
        if (o.early && now < q.resolve && !when) throw new Stop("--early needs --known: the day the answer was out");
        return { kind: "resolve", q: q.id, outcome: outcome(q, need(o.answer, "--answer is missing")), source, saw, by, known: when, correct: o.correct && text(o.correct, 400, "--correct"), own: q.forecasts.some((f) => f.by === by) || undefined };
      });
      const b = open(), q = find(b, id), all = [...b.questions.values()], rows = forecasters([q]).map((f) => ({ by: f, s: scoreOne(q, f, { all }) }));
      return { text: [`${q.id} is resolved: ${outcomeText(q, e.outcome)}`, ...rows.map(({ by: f, s }) => (e.outcome === "void" ? null : !s ? `${f}: not scored, it came after the answer was known` : s.log !== undefined ? `${f}: Brier ${s.loss.toFixed(3)}${s.base !== null ? `, base rate ${s.base.toFixed(3)}` : ""} (0 is perfect)` : `${f}: ${s.covered >= 0.5 ? "inside" : "outside"} the 80% range`)).filter(Boolean), e.own ? "Note: the one who resolved it also forecast on it. That is kept in the book" : ""].filter(Boolean).join("\n"), data: { id: q.id, outcome: e.outcome, scores: rows.map(({ by: f, s }) => ({ by: f, loss: s?.loss ?? null, base: s?.base ?? null })) }, next: `one question says little about skill: forecast.mjs score` };
    },
  },
  evidence: {
    use: `evidence Q3 --text "<what you found>" --source "<where>" [--lr 3 | --lr 0.6/0.2] [--same <cause>]   Kept with the question
    --lr: how much likelier you'd see this if the answer were yes (over 1: for, under 1: against)`, options: { text: S, source: S, lr: S, same: S, by: S },
    run(o, [id]) {
      const t = text(need(o.text, "--text is missing"), 800, "--text"), source = text(need(o.source, "--source is missing: where this comes from"), 400, "--source"), lr = o.lr === undefined ? undefined : ratio(o.lr);
      change((b) => { const q = find(b, id); if (q.resolution) throw new Stop(`${q.id} is resolved already`); return { kind: "evidence", q: q.id, text: t, source, lr, same: o.same && text(o.same, 60, "--same"), by: o.by && text(o.by, 60, "--by") }; });
      const q = find(open(), id), all = q.evidence.filter((e) => e.lr);
      return { text: `Kept with ${q.id}: ${q.evidence.length} piece(s) of evidence, ${all.length} with a ratio`, data: { count: q.evidence.length }, next: all.length ? `forecast.mjs bayes ${q.id} --prior <base rate> puts them together` : undefined };
    },
  },
  premortem: {
    use: `premortem Q3 --way "<how your forecast turns out wrong>=0.1" (repeat) [--sign "<what you'd see first>"] [--by <who>]   Imagine it went wrong and say why`, options: { way: M, sign: M, by: S },
    run(o, [id]) {
      const ways = need(o.way, "--way is missing: say at least two ways").map((x) => { const [name, p] = splitLast(x, "="); return p ? { name: text(name, 200, "A way"), p: chance(p, name) } : { name: text(x, 200, "A way") }; });
      if (ways.length < 2) throw new Stop("Name at least two ways. The first one is usually the obvious one");
      const signs = (o.sign ?? []).map((s) => text(s, 200, "A sign"));
      change((b) => ({ kind: "premortem", q: find(b, id).id, ways, signs, by: o.by && text(o.by, 60, "--by") }));
      const b = open(), q = find(b, id), f = hidden(b, q) ? null : q.forecasts.filter((x) => !o.by || x.by === o.by).at(-1), rated = ways.filter((w) => w.p), res = q.type === "yesno" && f && rated.length ? failures(Math.max(f.p, 1 - f.p), rated) : null;
      return { text: [`Kept with ${q.id}: ${ways.length} ways it can go wrong`, res && `${res.text}.${res.clash ? " Both can't be right: lower the forecast's certainty, or the ways" : " They fit together"}`, signs.length ? `Look out for: ${signs.join("; ")}` : ""].filter(Boolean).join("\n"), data: { ways, signs, ...res }, code: res?.clash ? SENT_BACK : OK, next: res?.clash ? `forecast.mjs forecast ${q.id} with a number you can defend against this list` : undefined };
    },
  },
  market: {
    use: `market search "<words>" | market get <link or polymarket:slug, kalshi:TICKER, manifold:slug> | market keep Q3 <link> [--flip]
    Public prices, read without a key, to compare with. Nothing here trades. --flip: the market's yes is your no`, options: { flip: B },
    async run(o, [what, ...rest]) {
      const line = (m) => `${percent(m.p)}  ${m.question}\n      ${m.site}:${m.id}  closes ${m.closes.slice(0, 10)}  ${short(m.volume)} ${m.unit} traded${m.bid !== null && m.ask !== null ? `  bid ${percent(m.bid)} ask ${percent(m.ask)}` : ""}`;
      if (what === "search") {
        const { found, failed } = await search(need(rest.join(" ").trim(), "What to look for?")), sad = failed.map((f) => `${f.site} didn't answer: ${f.why}`);
        if (!found.length) return { text: [...sad, failed.length === 2 ? "No market could be read" : "No open yes/no market on that"].join("\n"), data: { found, failed }, code: NOT_YET, next: "try other words, or make the forecast without a price" };
        return { text: [...found.map(line), ...sad, "Kalshi can't be searched by words: give a link to one of its pages."].join("\n"), data: { found, failed }, next: "read its rules (market get), then market keep Q3 <site:id>" };
      }
      if (what !== "get" && what !== "keep") throw new Stop(commands.market.use);
      const ref = need(what === "get" ? rest[0] : rest[1], "Which market? Give its link or site:id");
      if (what === "keep") { const q = find(open(), rest[0]); if (q.type !== "yesno") throw new Stop("Prices are only kept for yes/no questions"); }
      const m = await one(ref);
      if (!m) throw new Stop("There is no such market", NOT_YET);
      if (m.p === null) throw new Stop("That market has no usable price", NOT_YET);
      const notes = caution(m);
      if (what === "get") return { text: [line(m), `Rules (their words): ${cut(m.rules, 700)}`, ...notes.map((n) => `- ${n}`)].join("\n"), data: { ...m, notes } };
      if (!m.open) throw new Stop("That market is closed, so its price is no forecast any more", NOT_YET);
      const p = Math.min(0.999, Math.max(0.001, o.flip ? 1 - m.p : m.p));
      let blind = false;
      change((b) => { const q = find(b, rest[0]); blind = hidden(b, q); if (q.resolution || new Date().toISOString() > q.close) throw new Stop(`${q.id} is closed`); return { kind: "price", q: q.id, p, site: m.site, id: m.id, volume: m.volume, flip: o.flip || undefined, url: m.url }; });
      return { text: [`${rest[0].toUpperCase()}: ${blind ? "the price is kept and shown when the blind round opens" : `market price ${percent(p)} kept (${m.site})`}`, ...(blind ? [] : notes.map((n) => `- ${n}`))].join("\n"), data: blind ? { blind } : { p, site: m.site, notes }, next: "score --against market compares you with it, over the time after this price" };
    },
  },
  score: {
    use: `score [--by <who>] [--topic ai] [--against base|fifty|market|<other forecaster>] [--mode average|first|last]
    average: each forecast counts for as long as it stood. Exit 2: too few resolved questions for a verdict`, options: { by: S, topic: S, against: S, mode: S, evidence: S, rejected: B },
    run(o) {
      const b = open(), all = [...b.questions.values()], names = o.by ? [o.by] : forecasters(all), against = o.against ?? "base", mode = o.mode ?? "average";
      if (!["average", "first", "last"].includes(mode)) throw new Stop("--mode is average, first or last");
      if (!b.check.ok) throw new Stop(`No verdict: the book was altered. ${b.check.problems[0].why} (line ${b.check.problems[0].line})`, ALTERED, b.check);
      if (!["base", "fifty", "market"].includes(against) && !forecasters(all).includes(against)) throw new Stop(`Nobody called "${cut(against, 40)}" has forecast. There are: ${forecasters(all).join(", ") || "none"}`);
      const list = names.filter((n) => n !== against), rows = list.map((n) => report(all, n, { against, topic: o.topic?.toLowerCase(), mode, rows: Math.max(1, list.length) })).filter((r) => r.n);
      if (!rows.length) return { text: `No resolved forecasts to score yet. A verdict needs ${MIN} independent resolved questions`, data: { rows: [], need: MIN }, code: NOT_YET, next: "forecast.mjs list --due" };
      const say = (r) => { const c = r.chances, k = r.calibration, out = [`${r.by}${r.topic ? ` on ${r.topic}` : ""}: ${c.verdict === "too few" ? "TOO FEW TO TELL" : c.verdict.toUpperCase()}`];
        if (c.questions) out.push(`  Brier ${c.loss.toFixed(3)} against ${c.base.toFixed(3)} for ${{ base: "the base rate", fifty: "always 50%", market: "the market" }[against] ?? against}, log ${r.log.toFixed(3)}, ${c.questions} questions`, c.low !== null ? `  Gain ${c.gain.toFixed(3)}, ${(c.level * 100).toFixed(1)}% range ${c.low.toFixed(3)} to ${c.high.toFixed(3)}` : "");
        out.push(`  ${c.why}`, `  Calibration: ${k.verdict}. ${k.why}`);
        if (k.sharpness !== null) out.push(`  Sharpness: ${(k.sharpness * 100).toFixed(0)} points away from 50% on average`);
        if (r.coverage) out.push(`  Ranges: ${r.coverage.verdict}. ${r.coverage.why}${r.numbers?.questions ? `. Range loss ${r.numbers.loss.toFixed(3)} against ${r.numbers.base.toFixed(3)}: ${r.numbers.verdict}` : ""}`);
        return out.filter(Boolean).join("\n"); };
      const enough = rows.some((r) => r.chances.verdict !== "too few" || (r.numbers && r.numbers.verdict !== "too few")), data = { against, mode, rows: rows.map(({ items, ...r }) => r) };
      const file = o.evidence && writeEvidence(o.evidence, `score-${o.by ?? "all"}-${against}`, { kind: "score", at: new Date().toISOString(), verdict: rows.some((r) => r.chances.verdict === "worse") ? "fail" : enough ? "pass" : "unproven", rejected: o.rejected || undefined, text: rows.map((r) => `${r.by}: ${r.chances.verdict}`).join("; "), head: b.check.head, command: `forecast.mjs score --against ${against}`, result: data.rows.map((r) => ({ by: r.by, n: r.n, brier: r.brier, verdict: r.chances.verdict })) });
      return { text: [rows.map(say).join("\n"), file && `Evidence: ${file}`].filter(Boolean).join("\n"), data, code: enough ? OK : NOT_YET, next: rows.some((r) => ["overconfident", "underconfident", "too high", "too low"].includes(r.calibration.verdict)) ? "forecast.mjs recalibrate --by <who>" : "resolve what is due; questions of one event should share a --group" };
    },
  },
  recalibrate: {
    use: "recalibrate --by <who> [--p 0.9]   A correction learned from their own past, only when it also helped on questions it hadn't seen. Exit 2: none", options: { by: S, p: S },
    run(o) {
      const b = open(), by = need(o.by, "--by is missing"), items = report([...b.questions.values()], by).items, r = recalibrate(items), p = o.p === undefined ? null : value({ type: "yesno" }, { p: o.p }).p;
      if (!b.check.ok) throw new Stop("The book was altered, so nothing is learned from it", ALTERED, b.check);
      const table = r.use ? [0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95].map((x) => `${percent(x)} -> ${percent(correct(x, r.map))}`).join(", ") : "";
      return { text: r.use ? `${by}: correct your numbers. ${r.why}\n${table}${p ? `\n${percent(p)} becomes ${percent(correct(p, r.map))}` : ""}` : `${by}: no correction (${r.verdict}). ${r.why}${p ? `\n${percent(p)} stays ${percent(p)}` : ""}`, data: { ...r, p, corrected: p && r.use ? correct(p, r.map) : p }, code: r.use || r.verdict === "not needed" ? OK : NOT_YET, next: r.use ? "add --recalibrate to forecast, with your own number in --p. Don't correct by hand: then the book would correct it twice" : undefined };
    },
  },
  team: {
    use: `team open Q3 --members "a,b,c" | team add R1 --by a --p 0.7 --why "..." | team close R1 --why "<why without the missing>" | team show R1
    [--weights equal|history]   Blind: nobody sees a number until all are in. Then they are pooled and the disagreement is told`,
    options: { members: S, by: S, why: S, kind: S, p: S, probs: S, quantiles: S, weights: S },
    run(o, [what, id]) {
      if (what === "open") {
        const members = [...new Set(need(o.members, "--members is missing: the names, separated by commas").split(",").map((x) => who({ by: x.trim() })))], weights = o.weights ?? "equal";
        if (members.length < 2 || members.length > 12) throw new Stop("A team has 2 to 12 different members");
        if (!["equal", "history"].includes(weights)) throw new Stop("--weights is equal or history");
        const [e] = change((b) => { const q = find(b, id); if (q.resolution || new Date().toISOString() > q.close) throw new Stop(`${q.id} is closed`); if (openRound(b, q)) throw new Stop(`${q.id} already has an open round: ${openRound(b, q).id}`); return { kind: "round", id: nextId(b.rounds, "R"), q: q.id, members, weights }; });
        return { text: `${e.id}: a blind round on ${e.q} with ${members.join(", ")}. Each hands in one number and can't change it until all are in.`, data: { id: e.id }, next: `each member alone, without talking first: forecast.mjs team add ${e.id} --by "<name>" --p <0..1> --why "<reasons>"` };
      }
      const round = (b) => b.rounds.get(String(need(id, "Which round? Such as R1")).toUpperCase()) ?? (() => { throw new Stop("There is no such round"); })();
      const box = (r) => path.join(dataDir(), "sealed", r.id);
      // Kept coded so that nobody reads a number by accident. It is no safe: a member who opens the file on purpose can.
      const read = (r, by) => { const s = r.sealed[by]; let m; try { m = JSON.parse(Buffer.from(fs.readFileSync(path.join(box(r), `${s.commit}.sealed`), "utf8"), "base64").toString("utf8")); } catch { throw new Stop(`The sealed forecast of ${by} is gone or damaged. Close the round without it: team close ${r.id} --why "..."`, ALTERED); } if (commitment(m.nonce, m.body) !== s.commit) throw new Stop(`The sealed forecast of ${by} was changed after it was handed in`, ALTERED); return m; };
      const reveal = (b, r, members, left) => {
        const q = b.questions.get(r.q), answers = members.map((m) => m.body), all = [...b.questions.values()], hist = r.weights === "history" ? earned(all, answers.map((a) => a.by)) : { weights: null, why: "equal weights" }, ext = q.type === "yesno" ? stretch(b.rounds, b.questions) : { d: 1, why: "" };
        const v = pool(q, answers, { weights: hist.weights, d: ext.d }), dis = disagreement(q, answers);
        return { kind: "reveal", round: r.id, q: r.q, members, left, pool: { by: "team:pool", who: "team", why: [`Pooled from ${answers.length}`, hist.why, ext.why, dis.text].filter(Boolean).join(". "), ...v, d: ext.d, weights: hist.weights ?? undefined, disagreement: dis.level } };
      };
      const told = (b, r) => { const q = b.questions.get(r.q), dis = disagreement(q, r.answers), low = (a) => a.p ?? a.quantiles?.[50] ?? 0, far = [...r.answers].sort((x, y) => low(x) - low(y));
        return { text: [said(q), ...r.answers.map((a) => `  ${a.by}: ${valueText(q, a)}  ${a.why}`), `Together: ${valueText(q, r.pool)}`, `  ${r.pool.why}`, `Disagreement: ${dis.level}. ${dis.text}`, r.left?.length ? `Without: ${r.left.join(", ")}` : "", new Set(r.answers.map((a) => a.by.split(/[/:]/)[0])).size < r.answers.length ? "Some members share a model. Their errors are alike, so this counts for less than the number of heads" : ""].filter(Boolean).join("\n"), data: { round: r.id, q: q.id, answers: r.answers, pool: r.pool, disagreement: dis }, next: dis.level === "high" ? `${far[0].by} and ${far.at(-1).by} should each answer the other's best reason. Then open a second round` : `forecast.mjs show ${q.id}` }; };
      if (what === "show") { const b = open(), r = round(b); if (r.open) return { text: `${r.id} on ${r.q} is blind. In: ${Object.keys(r.sealed).join(", ") || "nobody"}. Missing: ${r.members.filter((m) => !r.sealed[m]).join(", ")}`, data: { round: r.id, in: Object.keys(r.sealed), missing: r.members.filter((m) => !r.sealed[m]) } }; return told(b, r); }
      if (what === "add") {
        const by = who(o), why = text(need(o.why, "--why is missing: the reasons"), 1500, "--why"), nonce = crypto.randomBytes(16).toString("hex");
        if (why.length < 10) throw new Stop("--why needs a real reason (at least 10 characters)");
        let missing = [];
        change((b) => {
          const r = round(b), q = b.questions.get(r.q);
          if (!r.open) throw new Stop(`${r.id} is open already. Change your number with: forecast ${r.q}`);
          if (!r.members.includes(by)) throw new Stop(`"${by}" isn't in ${r.id}. Its members: ${r.members.join(", ")}`);
          if (r.sealed[by]) throw new Stop(`${by} has handed in already. The first number stands until the round opens`);
          if (q.resolution || new Date().toISOString() > q.close) throw new Stop(`${q.id} is closed`);
          const body = JSON.parse(JSON.stringify({ by, who: o.kind ?? "agent", why, ...value(q, o) })), commit = commitment(nonce, body), dir = box(r), file = path.join(dir, `${commit}.sealed`);
          fs.mkdirSync(dir, { recursive: true });
          fs.writeFileSync(`${file}.tmp`, Buffer.from(JSON.stringify({ nonce, body })).toString("base64")); fs.renameSync(`${file}.tmp`, file);
          missing = r.members.filter((m) => m !== by && !r.sealed[m]);
          const mine = { kind: "sealed", round: r.id, q: r.q, by, commit };
          return missing.length ? mine : [mine, reveal(b, r, r.members.map((m) => (m === by ? { nonce, body } : read(r, m))), [])];
        });
        const b = open(), r = round(b);
        return missing.length ? { text: `${r.id}: ${by} is in. Waiting for ${missing.join(", ")}. No numbers are shown until then.`, data: { round: r.id, missing } } : told(b, r);
      }
      if (what === "close") {
        const why = text(need(o.why, "--why is missing: why it opens without the missing members"), 300, "--why");
        change((b) => { const r = round(b); if (!r.open) throw new Stop(`${r.id} is open already`); const members = [], left = []; for (const m of r.members) { if (!r.sealed[m]) { left.push(m); continue; } try { members.push(read(r, m)); } catch { left.push(m); } } return members.length ? { ...reveal(b, r, members, left), closedWhy: why } : { kind: "reveal", round: r.id, q: r.q, members: [], left: r.members, closedWhy: why }; });
        const b = open(), r = round(b);
        return r.pool ? told(b, r) : { text: `${r.id} is closed. Nobody had handed in a number.`, data: { round: r.id } };
      }
      throw new Stop(commands.team.use);
    },
  },
  base: {
    use: `base --class "launches of this team: 9/40" --class "all such projects: 120/900:2"   Base rate from classes of similar cases. k/n, then an optional weight`, options: { class: M },
    run(o) {
      const rows = need(o.class, commands.base.use).map((c) => { const m = /^(.+):\s*(\d+)\s*\/\s*(\d+)(?::(\d+(?:\.\d+)?))?\s*$/.exec(c); if (!m) throw new Stop(`"${cut(c, 60)}" should look like "name: 9/40"`); const [k, n, w] = [Number(m[2]), Number(m[3]), Number(m[4] ?? 1)]; if (!n || k > n || !w) throw new Stop(`"${cut(m[1], 60)}": ${k} of ${n} can't be`); return { name: text(m[1], 100, "A class"), k, n, w }; });
      const r = baseRates(rows);
      return { text: [...r.rows.map((x) => `${x.name}: ${x.k} of ${x.n} = ${percent(x.rate)}, 90% range ${percent(x.low)} to ${percent(x.high)}`), `Start from ${percent(r.rate)}. Anywhere from ${percent(r.low)} to ${percent(r.high)} fits the classes`, ...r.notes.map((n) => `- ${n}`)].join("\n"), data: r, next: "adjust for what is special about this case, with evidence that has a ratio: forecast.mjs bayes" };
    },
  },
  fermi: {
    use: `fermi "users * share * price" --var "users=1e5..4e5" --var "share=0.01..0.05:share" --var "price=20" [--over 1e6] [--seed 1]
    Each range is what you are 90% sure of. Shapes: lognormal (when above 0), normal, uniform, share (between 0 and 1)`, options: { var: M, over: S, seed: S },
    run(o, [f]) {
      const vars = Object.fromEntries((o.var ?? []).map((x) => { const m = /^\s*([a-z_]\w*)\s*=\s*([-+.\de]+?)(?:\.\.([-+.\de]+))?(?::(lognormal|normal|uniform|share))?\s*$/i.exec(x); if (!m) throw new Stop(`"${cut(x, 60)}" should look like "users=100..400"`); const low = number(m[2], m[1]), high = m[3] === undefined ? low : number(m[3], m[1]); return [m[1], { low, high, shape: m[4] ?? (low > 0 ? "lognormal" : "normal") }]; }));
      const r = fermi(need(f, commands.fermi.use), vars, { seed: number(o.seed ?? 1, "--seed", 0, 4e9), over: o.over === undefined ? undefined : number(o.over, "--over") }), top = r.drivers[0];
      return { text: [`About ${short(r.p50)}, 90% range ${short(r.p5)} to ${short(r.p95)}`, r.chance !== null ? `Chance of more than ${short(Number(o.over))}: ${percent(r.chance)}` : "", ...r.drivers.map((d) => `  Knowing ${d.name} exactly would make the range ${(d.narrower * 100).toFixed(0)}% narrower`), top ? `Find out more about ${top.name} first.` : "", "The inputs are drawn as if independent. If two rise together, the real range is wider."].filter(Boolean).join("\n"), data: r, next: `as a forecast: --quantiles "10=${Number(r.p10.toPrecision(4))},50=${Number(r.p50.toPrecision(4))},90=${Number(r.p90.toPrecision(4))}"` };
    },
  },
  bayes: {
    use: `bayes [Q3] --prior 0.2 --lr "strong demo=3" --lr "team left=0.2/0.6" [--same 1,2]   With Q3 it takes the evidence kept there
    ratio: chance to see it if yes, divided by the chance to see it if no. --same: pieces with one cause`, options: { prior: S, lr: M, same: M },
    run(o, [id]) {
      const kept = id ? find(open(), id).evidence.filter((e) => e.lr).map((e) => ({ name: cut(e.text, 80), lr: e.lr, group: e.same })) : [];
      const typed = (o.lr ?? []).map((x, i) => { const [a, b] = splitLast(x, "="); return b ? { name: text(a, 100, "Evidence"), lr: ratio(b) } : { name: `evidence ${i + 1}`, lr: ratio(a) }; }), all = [...kept, ...typed];
      (o.same ?? []).forEach((s, g) => s.split(",").forEach((n) => { const e = all[number(n, "--same", 1, all.length) - 1]; e.group = `same ${g + 1}`; }));
      if (!all.length) throw new Stop("No evidence with a ratio. Add --lr \"name=3\"");
      const r = bayes(value({ type: "yesno" }, { p: need(o.prior, "--prior is missing: the base rate to start from") }).p, all);
      return { text: [`Start: ${o.prior}`, ...r.steps.map((s) => `  ${s.name}: x${short(s.lr)} -> ${percent(s.after)}${s.group ? `  (${s.group})` : ""}`), `Answer: ${percent(r.use)}${r.use !== r.naive ? ` (all multiplied it would be ${percent(r.naive)})` : ""}`, ...r.notes.map((n) => `- ${n}`)].join("\n"), data: r, next: "forecast.mjs forecast with this number, and the evidence as --why" };
    },
  },
  consistent: {
    use: `consistent --p A=0.6 --p B=0.5 --p Both=0.4 --rule "both: A,B,Both"   Can these all be true? A name such as Q3 takes the book's number (--by <who>)
    rules: "implies: A,B"  "deadlines: early,later"  "one: A,B,C" (exactly one)  "most: A,B" (at most one)  "and: A,B,Both"  "or: A,B,Either"  "given: A,BifA,B"
    Exit 3: they contradict each other`, options: { p: M, rule: M, by: S },
    run(o) {
      const p = Object.fromEntries((o.p ?? []).map((x) => { const [k, v] = splitLast(x, "="); return [text(k, 60, "A name"), chance(v, k)]; }));
      const rules = need(o.rule, commands.consistent.use).map((r) => { const at = r.indexOf(":"), kind = r.slice(0, at).trim().toLowerCase().replace("both", "and"), parts = r.slice(at + 1).split(",").map((x) => x.trim()).filter(Boolean), n = { implies: 2, and: 3, or: 3, given: 3 }[kind]; if (at < 0 || !["implies", "deadlines", "one", "most", "and", "or", "given"].includes(kind) || (n ? parts.length !== n : parts.length < 2)) throw new Stop(`Didn't understand the rule "${cut(r, 60)}"\n${commands.consistent.use}`); return { kind, parts }; });
      const b = open();
      for (const n of rules.flatMap((r) => r.parts)) if (!Object.hasOwn(p, n) && /^Q\d+$/i.test(n)) { const q = find(b, n); if (hidden(b, q)) throw new Stop(`${q.id} has a blind round, so its number can't be read`); const f = o.by ? q.forecasts.filter((x) => x.by === o.by).at(-1) : current(q); if (f?.p === undefined) throw new Stop(`${q.id} has no yes/no forecast${o.by ? ` by ${o.by}` : ""}`); p[n] = f.p; }
      const bad = consistent(p, rules);
      return bad.length ? { text: `These can't all be true:\n${bad.map((x) => `- ${x.why}. ${x.fix}`).join("\n")}`, data: { ok: false, problems: bad }, code: SENT_BACK, next: "change the number you are least sure of" } : { text: `No contradiction in ${rules.length} rule(s). That doesn't make them right`, data: { ok: true, problems: [] } };
    },
  },
  decide: {
    use: `decide <file.json> [--keep] [--evidence <project>] | decide close D1 --chose "<option>" --how "<what came of it>" | decide example
    Expected value, regret, where the choice flips and what is worth finding out. --keep puts it in the book and on the dashboard`, options: { keep: B, chose: S, how: S, evidence: S },
    run(o, [file, id]) {
      if (file === "example") return { text: JSON.stringify(EXAMPLE, null, 2), data: EXAMPLE };
      if (file === "close") { const chose = text(need(o.chose, "--chose is missing"), 100, "--chose"); const [e] = change((b) => { const d = b.decisions.get(String(id).toUpperCase()); if (!d) throw new Stop("There is no such decision"); if (d.closed) throw new Stop("It is closed already"); if (!d.decision.options.includes(chose)) throw new Stop(`--chose is one of: ${d.decision.options.join(", ")}`); return { kind: "decided", id: d.id, chose, how: text(o.how, 500, "--how") }; }); return { text: `${e.id} is closed: ${chose}`, data: e }; }
      let d; try { d = JSON.parse(fs.readFileSync(need(file, commands.decide.use), "utf8").replace(/^\ufeff/, "")); } catch (e) { if (e instanceof Stop) throw e; throw new Stop(`Can't read ${file}: ${e.code === "ENOENT" ? "it isn't there" : e.message}. "decide example" prints one to change`); }
      const b = open(); // An outcome can follow a question of the book: "from": "Q3" or "from": "Q3 no".
      for (const x of Array.isArray(d.outcomes) ? d.outcomes : []) if (x?.from) x.p = fromBook(b, x.from);
      const r = decide(d), f = r.flip, kept = o.keep && change((s) => ({ kind: "decision", id: nextId(s.decisions, "D"), title: text(d.title || need(null, "title is missing in the file"), 160, "title"), decision: trim(d), result: { pick: r.pick, verdict: r.verdict } }))[0];
      const u = d.unit ? ` ${cut(String(d.unit), 12)}` : "", lines = [`Take "${r.pick}"${r.tie ? " (a tie with another option)" : ""}.`];
      for (const x of [...r.options].sort((a, c) => c.worth - a.worth)) lines.push(`  ${x.name}: expected ${short(x.ev)}${u}${d.risk ? `, worth ${short(x.worth)} to somebody who dislikes risk` : ""}, worst case ${short(x.worst)}, most regret ${short(x.regret)}`);
      if (r.dominated.length) lines.push(`Never best, drop: ${r.dominated.join(", ")}`);
      if (r.leastRegret !== r.pick) lines.push(`Least possible regret: "${r.leastRegret}". Think of it when this can't be repeated or undone`);
      if (r.verdict === "forecast doesn't matter") lines.push(r.always ? `"${r.pick}" is best whatever happens. The forecast doesn't change the decision` : `The forecast would have to leave the range you gave before the choice changes. A better forecast isn't worth much here`);
      if (f && r.verdict !== "forecast doesn't matter") lines.push(`It flips to "${f.to}" when "${f.name}" is ${f.at > f.p ? "above" : "below"} ${percent(f.at)} (now ${percent(f.p)})${Math.abs(f.at - f.p) < 0.1 ? ". That is close: a better forecast is worth the work" : ""}`);
      lines.push(`Knowing the outcome beforehand would be worth at most ${short(r.perfect)}${u}`);
      for (const i of r.info) lines.push(`  ${i.name}: worth ${i.limit ? "at most " : ""}${short(i.worth)}, costs ${short(i.cost)}: ${i.net > 0 ? "find it out first" : "not worth it"}${i.limit ? " (upper limit; give its signals for the real worth)" : ""}`);
      if (d.risk && r.info.length) lines.push("The worth of finding out is counted without the dislike of risk.");
      if (kept) lines.push(`Kept as ${kept.id}`);
      if (o.evidence) lines.push(`Evidence: ${writeEvidence(o.evidence, `decision-${d.title ?? "x"}`, { kind: "decision", at: new Date().toISOString(), verdict: "pass", text: `Take ${r.pick}. ${r.verdict}`, command: "forecast.mjs decide", result: { pick: r.pick, verdict: r.verdict, flip: r.flip } }, [file])}`);
      return { text: lines.join("\n"), data: { ...r, id: kept?.id }, next: r.info[0]?.net > 0 ? `find out first: ${r.info[0].name}` : kept ? `when it is done: decide close ${kept.id} --chose "..."` : undefined };
    },
  },
  export: {
    use: "export Q3 --evidence <project>   Writes the question, its rules and the latest number for a report. Refer to it there as [Q3]", options: { evidence: S, by: S },
    run(o, [id]) {
      const b = open(), q = find(b, id), project = need(o.evidence, "--evidence <project folder> is missing");
      if (hidden(b, q)) throw new Stop(`${q.id} has a blind round that isn't open yet`);
      const f = o.by ? q.forecasts.filter((x) => x.by === o.by).at(-1) : current(q);
      if (!f) throw new Stop(`${q.id} has no forecast${o.by ? ` by ${o.by}` : ""} yet`, NOT_YET);
      if (!b.check.ok) throw new Stop("The book was altered. Repair that first: verify", ALTERED, b.check);
      const file = writeEvidence(project, q.id, { kind: "forecast", at: new Date().toISOString(), verdict: "pass", text: `${f.by}: ${valueText(q, f)}`, question: { id: q.id, hash: q.hash, text: q.text, rules: q.rules, source: q.source, otherwise: q.otherwise, close: q.close }, forecast: { by: f.by, p: f.p, probs: f.probs, quantiles: f.quantiles }, resolved: q.resolution ? outcomeText(q, q.resolution.outcome) : undefined, head: b.check.head, command: `forecast.mjs export ${q.id}` });
      return { text: `${file}\nIn the report write: ${valueText(q, f)} [${q.id}]`, data: { file, id: q.id, p: f.p } };
    },
  },
  verify: {
    use: "verify [--head <hash you kept>]   Was anything changed after it was written? Exit 4: yes", options: { head: S },
    run(o) {
      const { entries, torn } = load(bookFile(demo)), r = verify(entries, o.head);
      if (!r.ok) throw new Stop(`The book was altered:\n${r.problems.map((p) => `- line ${p.line}: ${p.why}`).join("\n")}\nNext: get ${bookFile(demo)} back from a backup. Scores aren't given until then.`, ALTERED, r);
      return { text: `Nothing was changed: ${r.count} entries follow each other${o.head ? ", and the hash you kept is in it" : ""}.${torn ? " The last line was never finished and doesn't count." : ""}\nHead: ${r.head}\nThis can't show a book rewritten from the start. ${o.head ? "" : "For that keep the head somewhere else, such as in a commit or a message, and check it later with --head."}`, data: { ...r, head: r.head === START ? null : r.head } };
    },
  },
  demo: {
    use: "demo load | demo remove   Example data on the dashboard, in a book of its own", options: {},
    async run(o, [what]) {
      const d = await import("./lib/demo.mjs");
      if (what === "load") { const n = d.loadDemo(Date.now()); return { text: `The demo is on the dashboard: ${n} made-up entries. Your own book isn't touched.`, data: { entries: n }, next: "look with --demo, such as: forecast.mjs score --demo" }; }
      if (what === "remove") { d.removeDemo(); return { text: "The demo is gone.", data: {} }; }
      throw new Stop(commands.demo.use);
    },
  },
};
function ratio(t) {
  const m = /^\s*([\d.]+%?)\s*\/\s*([\d.]+%?)\s*$/.exec(t);
  if (m) { const a = chance(m[1], "The first chance"), b = chance(m[2], "The second chance"); if (!a || !b) throw new Stop("A chance of 0 in a ratio would prove the answer. Use a small number"); return a / b; }
  return number(t, "The ratio", 0.0001, 10000);
}
function fromBook(b, ref) {
  const [id, ...opt] = String(ref).trim().split(/\s+/), q = find(b, id), f = current(q), want = opt.join(" ").toLowerCase();
  if (hidden(b, q)) throw new Stop(`${q.id} has a blind round that isn't open yet`);
  if (!f) throw new Stop(`${q.id} has no forecast yet`);
  if (f.p !== undefined) return want === "no" ? 1 - f.p : f.p;
  const k = f.probs && Object.keys(f.probs).find((x) => x.toLowerCase() === want);
  if (!k) throw new Stop(`"${cut(String(ref), 40)}": say which answer, such as "${q.id} yes"`);
  return f.probs[k];
}
/** Only what the calculation uses goes in the book, cut to size. */
function trim(d) {
  checkDecision(d);
  const out = { options: d.options, outcomes: d.outcomes.map(({ name, p, from }) => ({ name, p, from })), payoff: Object.fromEntries(d.options.map((a) => [a, Object.fromEntries(d.outcomes.map((x) => [x.name, d.payoff[a][x.name]]))])), unit: d.unit && cut(String(d.unit), 12), risk: d.risk, range: d.range, info: (d.info ?? []).slice(0, 8).map(({ name, cost, signals }) => ({ name, cost, signals })) };
  if (JSON.stringify(out).length > 12000) throw new Stop("The decision is too big to keep. Shorten the names");
  return out;
}
const EXAMPLE = { title: "Ship now or test one more week", unit: "k USD", options: ["Ship now", "Test a week"], outcomes: [{ name: "No serious bug", p: 0.8 }, { name: "Serious bug", p: 0.2 }], payoff: { "Ship now": { "No serious bug": 100, "Serious bug": -150 }, "Test a week": { "No serious bug": 80, "Serious bug": 40 } }, range: { "Serious bug": [0.05, 0.35] }, info: [{ name: "One day of load tests", cost: 3, signals: { fails: { "No serious bug": 0.1, "Serious bug": 0.7 }, passes: { "No serious bug": 0.9, "Serious bug": 0.3 } } }] };

const HELP = `The forecast book. Every command: --json for data, --demo to read the example book.
Exit codes: 0 done, 1 used wrongly, 2 not enough yet for a verdict, 3 sent back or contradictory, 4 the book was altered.

${Object.values(commands).map((c) => `  ${c.use}`).join("\n")}`;
async function main(argv) {
  const [name, ...rest] = argv, json = argv.includes("--json");
  const out = (o, code) => { if (json) console.log(JSON.stringify({ ok: code === OK, code, ...o })); else { const t = [o.text, o.next && `Next: ${o.next}`].filter(Boolean).join("\n"); (code === USE ? console.error : console.log)(t); } process.exitCode = code; };
  if (!name || name === "help" || name === "--help" || name === "-h") { console.log(HELP); process.exitCode = name ? OK : USE; return; }
  const c = Object.hasOwn(commands, name) ? commands[name] : null;
  if (!c) return out({ text: `There is no command "${cut(name, 30)}". There are: ${Object.keys(commands).join(", ")}` }, USE);
  try {
    // "--p -1" would read as an option, so what follows an option that takes a value is glued to it.
    const glued = []; for (let i = 0; i < rest.length; i++) { const k = /^--([a-z-]+)$/.exec(rest[i])?.[1]; if (k && c.options[k]?.type === "string" && i + 1 < rest.length) glued.push(`${rest[i]}=${rest[++i]}`); else glued.push(rest[i]); }
    const { values, positionals } = parseArgs({ args: glued, allowPositionals: true, options: { ...c.options, json: B, demo: B, help: { type: "boolean", short: "h" } } });
    if (values.help) { console.log(c.use); return; }
    demo = Boolean(values.demo);
    const r = await c.run(values, positionals);
    out({ text: r.text, next: r.next, data: r.data }, r.code ?? OK);
  } catch (e) {
    if (e instanceof Stop) return out({ text: e.message, data: e.data }, e.code);
    out({ text: e.message.split("\n")[0].slice(0, 1500) }, USE);
  }
}
await main(process.argv.slice(2));
