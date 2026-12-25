#!/usr/bin/env node
// The paper book. Everything here is pretend money: it reads public prices and writes files. There is no code that could send an order.
import path from "node:path";
import * as B from "./book.mjs";
import { SOURCES, add, home, mark, papers, quotes, read, slug, write } from "./store.mjs";

const HELP = `The paper book: pretend fills at real prices. It can't place a real order.

node paper.mjs start <strategy>                  begin with what the judge promised (needs a verdict; --capital 100000)
node paper.mjs rebalance <strategy>              fill towards the weights that "quant.py target" wrote
node paper.mjs fill <strategy> <symbol> <qty>    one fill; minus sells (--price, --source ${SOURCES.join("|")})
node paper.mjs mark                              look up prices of open positions and write today's value
node paper.mjs report [<strategy>]               positions, profit, live against promised, edge decay
node paper.mjs stop <strategy> --why "<why>"     close it on paper and stop
--json for one line of JSON. Exit code: 0 fine, 1 something needs attention, 2 can't.`;
const args = process.argv.slice(2), opts = {}, words = [];
for (let i = 0; i < args.length; i++) { const a = args[i]; if (a === "--json" || a === "--help" || a === "-h") opts[a.replace(/^-+/, "")] = true; else if (a.startsWith("--")) opts[a.slice(2)] = args[++i]; else words.push(a); }
const [cmd, who, ...rest] = words, root = home(), now = Date.now();
class Problem extends Error {}
const pct = (x, d = 1) => (Number.isFinite(x) ? `${(100 * x).toFixed(d)}%` : "n/a"), money = (x) => x.toLocaleString("en-US", { maximumFractionDigits: 0 });
const say = (r, code = 0) => { if (opts.json) console.log(JSON.stringify(r)); else { console.log(r.title); for (const l of r.lines ?? []) console.log(`  ${l}`); console.log(`\nVERDICT: ${r.verdict}`); if (r.next) console.log(`NEXT: ${r.next}`); } process.exitCode = code; };
const one = () => { const id = slug(who ?? ""), b = papers(root).find((p) => p.id === id); if (!b) throw new Problem(`no paper strategy '${who ?? ""}'. There are: ${papers(root).map((p) => p.id).join(", ") || "none"}`); return b; };
const fill = (b, symbol, qty, source, q, given) => {
  const side = Math.sign(qty), base = given ?? (side > 0 ? q.ask : q.bid) ?? q.price, bp = b.costs ?? {};
  // At the other side of the book, plus the slippage and fee the judge counted; without a book the half spread too.
  const price = given ?? base * (1 + side * ((bp.slippage ?? 1) + (q.bid ? 0 : bp.half_spread ?? 2)) * 1e-4), row = { at: new Date(now).toISOString(), symbol, source, qty, price, mid: q?.price ?? null, fee: Math.abs(qty) * price * (bp.fee ?? 1) * 1e-4 };
  add(path.join(root, "paper", b.id, "fills.jsonl"), row); b.fills.push(row); return `${side > 0 ? "bought" : "sold"} ${Math.abs(qty).toPrecision(5)} ${symbol} at ${price.toPrecision(7)}`;
};

const DO = {
  start() {
    const id = slug(who ?? ""), v = read(path.join(root, "verdicts", `${id}.json`)), file = path.join(root, "paper", id, "strategy.json");
    if (!v) throw new Problem(`the judge has no verdict on '${who ?? ""}'. Run: quant.py judge <file> --data <name>`);
    if (read(file) && !read(file).stopped) throw new Problem(`${id} is on paper already`);
    if (read(file)) throw new Problem(`${id} was on paper before and its record stays as it is. Judge it again under a new --name`);
    if (["luck", "broken"].includes(v.kind) && !opts.why) throw new Problem(`the judge called it ${v.kind}: ${v.reasons?.[0] ?? ""} If you still want to watch it, say --why`);
    const capital = Number(opts.capital ?? 100000); if (!(capital > 0)) throw new Problem("--capital must be above zero");
    if (!SOURCES.includes(v.source) && !opts.source) console.error("note: its data has no live source, so give fills and prices by hand, or --source");
    write(file, { id, name: v.name, capital, started: new Date(now).toISOString(), expect: v.expect, costs: v.costs, source: opts.source ?? v.source, symbols: v.symbols, interval: v.interval, verdict: v.kind, why: opts.why ?? "", stopped: null });
    say({ title: `${v.name} is on paper with ${money(capital)}`, lines: [`promised: ${pct(v.expect.mean * 365.25)} a year after pulling the backtest's ${pct(v.expect.backtest_mean * 365.25)} towards zero, swings of ${pct(v.expect.sd * Math.sqrt(365.25))}`], verdict: "started", next: `quant.py target <file> --data <fresh data>, then: node paper.mjs rebalance ${id}` });
  },
  async rebalance() {
    const b = one(), t = read(path.join(root, "targets", `${b.id}.json`)); if (b.stopped) throw new Problem(`${b.id} was stopped`);
    if (!t) throw new Problem(`no wanted weights for ${b.id}. Run: quant.py target <file> --data <fresh data> --name ${b.id}`);
    const step = { "1h": 1, "4h": 4, "1d": 24, "1w": 168 }[t.interval] ?? 1, age = (now - Date.parse(t.bar_end)) / 3600000;
    if (age > step * (b.source === "yahoo" ? 4 : 1.5) && !opts.old) throw new Problem(`the weights are from a bar that ended ${age.toFixed(0)} hours ago. Get fresh data and run target again`);
    const src = Object.fromEntries([...Object.keys(t.weights), ...B.positions(b.fills).open.map((p) => p.symbol)].map((s) => [s, b.fills.findLast((f) => f.symbol === s)?.source ?? b.source])), { prices, failed } = await quotes(Object.entries(src).map(([symbol, source]) => ({ symbol, source })));
    if (failed.length) throw new Problem(`no price for ${failed.join(", ")}. Nothing was filled`);
    const v = B.value(b.capital, b.fills, prices), todo = B.trades(v, t.weights, prices, src, Number(opts.small ?? 0.005)), lacking = todo.filter((x) => x.missing);
    if (lacking.length) throw new Problem(`no price for ${lacking.map((x) => x.symbol).join(", ")}. Nothing was filled`);
    const did = todo.map((x) => fill(b, x.symbol, x.qty, src[x.symbol], prices[`${src[x.symbol]}:${x.symbol}`])); await mark(root, [b], now, B);
    say({ title: `${b.name}: ${did.length} paper fill${did.length === 1 ? "" : "s"}`, lines: did, verdict: did.length ? "filled on paper" : "nothing to do: already where it should be", next: "Again after the next bar." });
  },
  async fill() {
    const b = one(), [symbol, q] = rest, qty = Number(q), source = opts.source ?? b.source, given = opts.price === undefined ? undefined : Number(opts.price);
    if (!symbol || !Number.isFinite(qty) || qty === 0) throw new Problem("fill <strategy> <symbol> <qty>; minus sells");
    if (given !== undefined && !(given > 0)) throw new Problem("--price must be above zero");
    if (b.stopped) throw new Problem(`${b.id} was stopped`);
    const { prices } = await quotes([{ source, symbol }]), at = prices[`${source}:${symbol}`]; if (!at && !given) throw new Problem(`no price for ${symbol} from ${source}; give --price`);
    say({ title: b.name, lines: [fill(b, symbol, qty, source, at, given)], verdict: "filled on paper" });
  },
  async mark() { const books = papers(root), { failed } = await mark(root, books, now, B); say({ title: `${books.filter((b) => !b.stopped).length} paper strategies marked`, lines: failed.length ? [`no price for ${failed.join(", ")}`] : [], verdict: failed.length ? "some prices are missing" : "up to date" }, failed.length ? 1 : 0); },
  report() {
    const books = who ? [one()] : papers(root), prices = read(path.join(root, "prices.json"), {}), rows = [], lines = [];
    for (const b of books) {
      const v = B.value(b.capital, b.fills, prices), d = B.decay(B.days(b.marks), b.expect); rows.push({ id: b.id, stopped: b.stopped, ...v, decay: { ...d, path: undefined } });
      lines.push(`${b.name}${b.stopped ? " (stopped)" : ""}: ${money(v.equity)} of ${money(b.capital)}, ${pct(v.equity / b.capital - 1, 2)}. ${b.fills.length} fills${v.costBp === null ? "" : `, each cost ${v.costBp.toFixed(1)} bp, ${b.expect?.cost_bp?.toFixed?.(1) ?? "?"} promised`}`, ...v.rows.map((r) => `   ${r.symbol}: ${r.qty.toPrecision(5)} at ${r.avg.toPrecision(6)}, now ${r.price.toPrecision(6)}, ${r.profit >= 0 ? "+" : ""}${money(r.profit)}`));
      lines.push(d.state === "no expectation" ? "   no promise to hold it against" : `   edge: ${d.state} after ${d.days} days (score ${d.score.toFixed(1)}, alarm at ${d.limit}). Live ${pct(d.live)} a year, promised ${pct(d.promised)}. To see a dead edge takes about ${d.need} days`);
    }
    const sick = rows.filter((r) => !r.stopped && ["faded", "too deep"].includes(r.decay.state));
    say({ title: `On paper: ${books.length}`, lines, verdict: sick.length ? `${sick.map((r) => r.id).join(", ")}: the edge looks gone` : books.length ? "nothing alarming" : "nothing on paper yet", next: sick.length ? "Stop it, find out what changed, and kill it or judge it again on the new time alone." : books.length ? "" : "node paper.mjs start <a judged strategy>", books: rows }, sick.length ? 1 : 0);
  },
  async stop() {
    const b = one(); if (b.stopped) throw new Problem(`${b.id} was stopped already`); if (!opts.why || opts.why.length < 8) throw new Problem("say --why, in a sentence");
    const open = B.positions(b.fills).open, { prices } = await quotes(open), known = read(path.join(root, "prices.json"), {}), did = [];
    for (const p of open) { const q = prices[`${p.source}:${p.symbol}`]; did.push(fill(b, p.symbol, -p.qty, p.source, q, q ? undefined : known[`${p.source}:${p.symbol}`]?.price ?? p.avg)); }
    await mark(root, [b], now, B); const { fills, marks, ...s } = b; write(path.join(root, "paper", b.id, "strategy.json"), { ...s, stopped: new Date(now).toISOString(), stopWhy: opts.why.slice(0, 400) });
    say({ title: `${b.name} stopped`, lines: did, verdict: `ended at ${money(B.value(b.capital, fills, known).equity)} of ${money(b.capital)}`, next: `Dead? quant.py kill ${b.id} --why "..."` });
  },
};
try {
  if (opts.help || opts.h || !cmd) console.log(HELP);
  else if (!DO[cmd]) throw new Problem(`no command '${cmd}'. See --help`);
  else await DO[cmd]();
} catch (e) { if (opts.json) console.log(JSON.stringify({ error: e.message })); else console.error(e instanceof Problem ? `Can't: ${e.message}` : e); process.exitCode = 2; }
