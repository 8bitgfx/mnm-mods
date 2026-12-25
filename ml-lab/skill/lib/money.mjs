// What the cloud has cost so far, day by day, and whether the user's budget holds. Pure: no clock and no files.
const HOUR = 3600000, WARN = 0.8;
export const UNIT = 0.1; // dollars for a Colab unit: 100 cost 9.99 when bought as such, https://colab.research.google.com/signup
const day = (t) => { const d = new Date(t); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }; // the user's own days
const usd = (n) => `$${n.toFixed(2)}`;

/** Adds what ran since the last look at each. `pods` or `units` undefined: that one wasn't asked now. A pod that is on now was on since it started; what came and went between two looks stays unseen. */
export function spend(memory, { pods, units, now }) {
  const days = { ...memory?.days }, was = { pods: memory?.pods ?? now, units: memory?.units ?? now }, add = (cost, from) => { const h = Math.max(0, now - from) / HOUR; if (cost > 0 && h > 0) days[day(now)] = (days[day(now)] ?? 0) + cost * h; };
  for (const p of pods ?? []) add(p.cost, Math.max(was.pods, now - p.hours * HOUR));
  if (units !== undefined && now - was.units < HOUR) add(units * UNIT, was.units); // after a longer break nobody knows whether Colab was on
  const kept = Object.fromEntries(Object.entries(days).sort().slice(-62));
  return { pods: pods ? now : was.pods, units: units !== undefined ? now : was.units, days: kept, total: (memory?.total ?? 0) + Object.keys(days).reduce((n, d) => n + days[d] - (memory?.days?.[d] ?? 0), 0) };
}
/** `budget`: { usd, per: "month" | "total", from } or null. Returns { spent, usd, per, share, days, level, text }. */
export function judge({ memory, budget, now, rate = 0 }) {
  const month = day(now).slice(0, 7), today = memory.days[day(now)] ?? 0, monthly = Object.entries(memory.days).filter(([d]) => d.startsWith(month)).reduce((n, [, x]) => n + x, 0);
  const list = Object.entries(memory.days).slice(-30).map(([d, x]) => [d, Math.round(x * 100) / 100]), base = { today: Math.round(today * 100) / 100, month: Math.round(monthly * 100) / 100, days: list, budget: null, level: "ok", text: "" };
  if (!budget?.usd) return base;
  const spent = budget.per === "total" ? memory.total - (budget.from ?? 0) : monthly, share = spent / budget.usd, hours = rate > 0 && share < 1 ? (budget.usd - spent) / rate : null;
  const of = `${usd(spent)} of the ${usd(budget.usd)} budget${budget.per === "total" ? "" : " for this month"}`;
  return { ...base, budget: { usd: budget.usd, per: budget.per, spent: Math.round(spent * 100) / 100, share: Math.round(share * 1000) / 1000, hours: hours && Math.round(hours * 10) / 10 }, level: share >= WARN ? "warn" : "ok",
    text: share >= 1 ? `The cloud budget is used up: ${of}. Nothing is stopped by itself.` : share >= WARN ? `The cloud has cost ${of}.` : "" };
}
