// Reads public prices of prediction markets, to compare a forecast with. There is no code here that could trade, and no key is used.
const HOSTS = { polymarket: "https://gamma-api.polymarket.com", kalshi: "https://api.elections.kalshi.com/trade-api/v2", manifold: "https://api.manifold.markets/v0" };
const clean = (t, n = 300) => String(t ?? "").replace(/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e]+/g, " ").replace(/\s+/g, " ").trim().slice(0, n);
const num = (x) => (x === null || x === undefined || x === "" || !Number.isFinite(Number(x)) ? null : Number(x));
const list = (x) => { if (Array.isArray(x)) return x; try { const v = JSON.parse(x); return Array.isArray(v) ? v : []; } catch { return []; } };
const safe = (p) => (p !== null && p >= 0 && p <= 1 ? p : null);

export function fromPolymarket(m) {
  const names = list(m.outcomes), prices = list(m.outcomePrices), yes = names.findIndex((x) => /^yes$/i.test(x));
  if (yes < 0) return null; // two teams instead of yes and no: which side is meant can't be guessed
  const bid = safe(num(m.bestBid)), ask = safe(num(m.bestAsk));
  return { site: "polymarket", id: clean(m.slug, 200), question: clean(m.question), p: safe(num(prices[yes])), bid, ask, volume: num(m.volume), unit: "USD", closes: clean(m.endDate, 30), open: m.closed !== true, rules: clean(m.description, 1200), url: `https://polymarket.com/market/${encodeURIComponent(clean(m.slug, 200))}` };
}
export function fromKalshi(m) {
  const bid = safe(num(m.yes_bid_dollars)), ask = safe(num(m.yes_ask_dollars)), last = safe(num(m.last_price_dollars)), two = bid !== null && ask !== null && ask > bid && ask - bid <= 0.2;
  return { site: "kalshi", id: clean(m.ticker, 100), question: clean(`${m.title ?? ""}${m.yes_sub_title && !String(m.title).includes(m.yes_sub_title) ? ` (${m.yes_sub_title})` : ""}`), p: two ? (bid + ask) / 2 : last || null, bid, ask, volume: num(m.volume_fp), unit: "contracts", closes: clean(m.close_time, 30), open: m.status === "active" || m.status === "open", rules: clean(m.rules_primary, 1200), url: `https://kalshi.com/markets/${encodeURIComponent(clean(m.ticker, 100).split("-")[0].toLowerCase())}` };
}
export function fromManifold(m) {
  if (m.outcomeType !== "BINARY") return null;
  const at = Number(m.closeTime);
  return { site: "manifold", id: clean(m.slug, 200), question: clean(m.question), p: safe(num(m.probability)), bid: null, ask: null, volume: num(m.volume), unit: "play money", closes: Number.isFinite(at) && Math.abs(at) < 8e15 ? new Date(at).toISOString() : "", open: m.isResolved !== true, rules: clean(m.textDescription, 1200), url: /^https:\/\/manifold\.markets\//.test(m.url) ? clean(m.url, 300) : "" };
}
async function get(url) {
  let r;
  try { r = await fetch(url, { headers: { accept: "application/json" }, redirect: "error", signal: AbortSignal.timeout(20000) }); } catch (e) { throw new Error(`${new URL(url).host} can't be reached (${e.name === "TimeoutError" ? "no answer in 20 seconds" : clean(e.cause?.code ?? e.message, 80)})`); }
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`${new URL(url).host} answered ${r.status}${r.status === 429 ? ": too many questions, wait a minute" : ""}`);
  const text = await r.text();
  if (text.length > 2e7) throw new Error("The answer was too big");
  try { return JSON.parse(text); } catch { throw new Error(`${new URL(url).host} didn't answer with JSON`); }
}
/** Words to look for. Kalshi has no open search by words, so it is only read by ticker. */
export async function search(words, limit = 8) {
  const q = encodeURIComponent(words.slice(0, 200)), jobs = {
    polymarket: async () => ((await get(`${HOSTS.polymarket}/public-search?q=${q}&limit_per_type=${limit}&events_status=active`))?.events ?? []).flatMap((e) => (e.markets ?? []).map(fromPolymarket)),
    manifold: async () => ((await get(`${HOSTS.manifold}/search-markets?term=${q}&limit=${limit}&filter=open&contractType=BINARY`)) ?? []).map(fromManifold),
  };
  const failed = [], found = [];
  await Promise.all(Object.entries(jobs).map(async ([site, run]) => { try { found.push(...(await run()).filter((m) => m && m.open && m.p !== null).slice(0, limit)); } catch (e) { failed.push({ site, why: e.message }); } }));
  return { found, failed };
}
/** One market by link, or as "polymarket:slug", "kalshi:TICKER", "manifold:slug". */
export async function one(ref) {
  let site, id;
  const short = /^(polymarket|kalshi|manifold):([\w.-]+)$/i.exec(ref);
  if (short) [site, id] = [short[1].toLowerCase(), short[2]];
  else {
    let u; try { u = new URL(ref); } catch { throw new Error('Give a link, or "polymarket:slug", "kalshi:TICKER" or "manifold:slug"'); }
    const parts = u.pathname.split("/").filter(Boolean);
    site = /(^|\.)polymarket\.com$/.test(u.hostname) ? "polymarket" : /(^|\.)manifold\.markets$/.test(u.hostname) ? "manifold" : /(^|\.)kalshi\.com$/.test(u.hostname) ? "kalshi" : null;
    if (!site) throw new Error("Only polymarket.com, kalshi.com and manifold.markets can be read without a key");
    id = parts.at(-1);
    if (site === "kalshi") id = id?.toUpperCase();
    if (!/^[\w.-]+$/.test(id ?? "")) throw new Error("There is no market in that link");
  }
  if (site === "manifold") { const m = await get(`${HOSTS.manifold}/slug/${id}`); const x = m && fromManifold(m); if (m && !x) throw new Error("That market isn't a yes/no question"); return x; }
  if (site === "kalshi") {
    const m = await get(`${HOSTS.kalshi}/markets/${id.toUpperCase()}`);
    if (m?.market) return fromKalshi(m.market);
    const e = await get(`${HOSTS.kalshi}/events/${id.toUpperCase()}?with_nested_markets=true`), all = e?.event?.markets ?? e?.markets ?? [];
    if (all.length > 1) throw new Error(`That page has ${all.length} markets. Take one: ${all.slice(0, 12).map((x) => `kalshi:${clean(x.ticker, 60)}`).join(", ")}`);
    return all[0] ? fromKalshi(all[0]) : null;
  }
  const m = (await get(`${HOSTS.polymarket}/markets?slug=${id}`))?.[0];
  if (m) { const x = fromPolymarket(m); if (!x) throw new Error("That market isn't a yes/no question"); return x; }
  const e = (await get(`${HOSTS.polymarket}/events?slug=${id}`))?.[0], all = (e?.markets ?? []).filter((x) => !x.closed);
  if (all.length > 1) throw new Error(`That page has ${all.length} markets. Take one: ${all.slice(0, 12).map((x) => `polymarket:${clean(x.slug, 90)}`).join(", ")}`);
  return all[0] ? fromPolymarket(all[0]) : null;
}
/** What to keep in mind with a price, in a sentence each. */
export function caution(m) {
  const out = [];
  if (m.site === "manifold") out.push("Play money: weaker evidence than a price people pay for");
  if (m.site !== "manifold" && (m.volume ?? 0) < 10000) out.push("Little was traded, so few people looked at it");
  if (m.bid !== null && m.ask !== null && m.ask - m.bid > 0.05) out.push(`Buyers and sellers are ${((m.ask - m.bid) * 100).toFixed(0)} points apart: the real price is somewhere in between`);
  if (m.p < 0.05 || m.p > 0.95) out.push("Prices near 0 or 100% lean towards 50%: nobody ties up money for so little");
  out.push("Compare its rules with yours: a small difference in wording can be the whole gap");
  return out;
}
