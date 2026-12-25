// The data folder of Quant Desk, shared by the paper book, the watch and the demo; and reading prices, never sending an order.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

// An empty setting counts as none: as a path it would mean the folder somebody happens to work in.
export const home = () => process.env.MNM_MOD_DATA || path.join(process.env.MNM_HOME || path.join(os.homedir(), ".mnm"), "mods-data", "quant-desk");
export const slug = (t) => String(t).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 48) || "x";
export const read = (file, fallback = null) => { try { return JSON.parse(fs.readFileSync(file, "utf8").replace(/^\ufeff/, "")); } catch { return fallback; } };
export const list = (dir, end = ".json") => { try { return fs.readdirSync(dir).filter((f) => f.endsWith(end)).sort(); } catch { return []; } };
export const all = (dir, most = 500) => list(dir).slice(-most).map((f) => read(path.join(dir, f))).filter((x) => x && typeof x === "object");
export const lines = (file) => { try { return fs.readFileSync(file, "utf8").split("\n").flatMap((l) => { try { return l.trim() ? [JSON.parse(l)] : []; } catch { return []; } }); } catch { return []; } };
export function write(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = `${file}.${process.pid}.${Math.random().toString(36).slice(2, 8)}.tmp`;
  fs.writeFileSync(tmp, typeof value === "string" ? value : `${JSON.stringify(value, null, 1)}\n`);
  for (let i = 0; ; i++) try { fs.renameSync(tmp, file); return; } catch (e) { // Windows refuses while somebody reads it
    if (i > 20 || !["EPERM", "EACCES", "EBUSY"].includes(e.code)) { fs.rmSync(tmp, { force: true }); throw e; }
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 40);
  }
}
/** One whole line in one write, so several agents can add at once. */
export const add = (file, row) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.appendFileSync(file, `${JSON.stringify(row)}\n`); };

/** The paper strategies with their fills and marks. */
export function papers(root = home()) {
  const dir = path.join(root, "paper"); let names = [];
  try { names = fs.readdirSync(dir); } catch {}
  return names.flatMap((id) => { const s = read(path.join(dir, id, "strategy.json")); return s?.id === id && s.capital > 0 ? [{ ...s, fills: lines(path.join(dir, id, "fills.jsonl")), marks: lines(path.join(dir, id, "marks.jsonl")) }] : []; });
}

const get = async (url) => { const r = await fetch(url, { headers: { "User-Agent": "quant-desk/1.0", Accept: "*/*" }, signal: AbortSignal.timeout(12000) }); if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); };
const ASK = {
  async binance(s) { const j = await get(`https://data-api.binance.vision/api/v3/ticker/bookTicker?symbol=${encodeURIComponent(s)}`); return { bid: +j.bidPrice, ask: +j.askPrice, at: Date.now() }; },
  async coinbase(s) { const j = await get(`https://api.exchange.coinbase.com/products/${encodeURIComponent(s)}/ticker`); return { bid: +j.bid, ask: +j.ask, at: Date.parse(j.time) }; },
  async yahoo(s) { const m = (await get(`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(s)}?range=1d&interval=1d`)).chart.result[0].meta; return { price: m.regularMarketPrice, at: m.regularMarketTime * 1000 }; },
  async fx(s) { const j = await get(`https://api.frankfurter.dev/v1/latest?base=${encodeURIComponent(s.slice(0, 3))}&symbols=${encodeURIComponent(s.slice(3))}`); return { price: j.rates[s.slice(3)], at: Date.parse(`${j.date}T14:15:00Z`) }; },
};
export const SOURCES = Object.keys(ASK);
/** Prices for [{ source, symbol }], each once. What doesn't answer is left out and named. */
export async function quotes(want) {
  const keys = [...new Map(want.filter((w) => ASK[w.source]).map((w) => [`${w.source}:${w.symbol}`, w])).entries()], out = {}, failed = [];
  for (let i = 0; i < keys.length; i += 8) await Promise.all(keys.slice(i, i + 8).map(async ([key, w]) => {
    try {
      const q = await ASK[w.source](w.symbol), price = q.price ?? (q.bid + q.ask) / 2;
      if (!(price > 0)) throw new Error("no price");
      out[key] = { price, bid: q.bid ?? null, ask: q.ask ?? null, at: q.at };
    } catch { failed.push(w.symbol); }
  }));
  return { prices: out, failed };
}
/** Gets prices for open positions only, keeps them, and writes the day's mark of each book whose prices are fresh. Returns what failed. */
export async function mark(root, books, now, { positions, value }) {
  const file = path.join(root, "prices.json"), known = read(file, {}), open = books.filter((b) => !b.stopped).map((b) => ({ b, p: positions(b.fills).open })), want = open.flatMap((x) => x.p);
  if (!open.length) return { prices: known, failed: [] };
  const { prices, failed } = want.length ? await quotes(want) : { prices: {}, failed: [] }, now_ = { ...known, ...prices };
  if (Object.keys(prices).length) write(file, now_);
  for (const { b, p } of open) {
    if (!b.fills.length || p.some((x) => !(now - (now_[`${x.source}:${x.symbol}`]?.at ?? 0) < 5 * 86400000))) continue;
    const v = value(b.capital, b.fills, now_), row = { day: new Date(now).toISOString().slice(0, 10), at: new Date(now).toISOString(), equity: Math.round(v.equity * 100) / 100 };
    // One line an hour is enough; the last of the day counts.
    if (now - Date.parse(b.marks.at(-1)?.at ?? 0) > 3300000) { add(path.join(root, "paper", b.id, "marks.jsonl"), row); b.marks.push(row); } else b.marks.push(row);
  }
  return { prices: now_, failed };
}
