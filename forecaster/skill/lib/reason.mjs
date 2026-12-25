// Aids for thinking: base rates, Fermi estimates, Bayes, and whether a set of probabilities can all be true at once.
import { clamp, correlation, expit, logit, mean, quantile, random, ranks, rateInterval, sum } from "./stats.mjs";

/** Reference classes, each `{ name, k, n, w }`. The answer is a weighted middle in log odds with the honest spread around it. */
export function baseRates(classes) {
  const rows = classes.map((c) => { const [low, high] = rateInterval(c.k, c.n); return { ...c, rate: c.k / c.n, soft: (c.k + 0.5) / (c.n + 1), low, high }; });
  const w = sum(rows.map((r) => r.w)), rate = expit(sum(rows.map((r) => r.w * logit(r.soft))) / w), notes = [];
  if (rows.length < 2) notes.push("Only one reference class. Take a second, wider or narrower: the choice of the class is usually the biggest error");
  const lo = Math.min(...rows.map((r) => r.soft)), hi = Math.max(...rows.map((r) => r.soft));
  if (rows.length > 1 && logit(hi) - logit(lo) > Math.log(3)) notes.push("The classes disagree by more than a factor of 3 in odds. Say which one this case really belongs to, and why");
  for (const r of rows) { if (r.n < 10) notes.push(`"${r.name}" rests on ${r.n} cases`); if (!r.k || r.k === r.n) notes.push(`"${r.name}" never saw the other answer: that isn't 0% or 100%, ${(r.soft * 100).toFixed(1)}% is used`); }
  return { rate, low: Math.min(...rows.map((r) => r.low)), high: Math.max(...rows.map((r) => r.high)), rows, notes };
}

/** Bayes in odds. `evidence`: `{ name, lr, group }`; items of one group say much the same thing. */
export function bayes(prior, evidence) {
  const steps = [], groups = new Map();
  let odds = logit(prior);
  for (const e of evidence) { odds += Math.log(e.lr); steps.push({ ...e, after: expit(odds) }); if (e.group) groups.set(e.group, [...(groups.get(e.group) ?? []), e]); }
  // Of evidence that shares a cause only the strongest is sure to be new, on each side: a piece against isn't dropped for one in favour.
  let careful = logit(prior) + sum(evidence.filter((e) => !e.group).map((e) => Math.log(e.lr)));
  for (const g of groups.values()) { const l = g.map((e) => Math.log(e.lr)); careful += Math.max(0, ...l) + Math.min(0, ...l); }
  const notes = [], up = evidence.filter((e) => e.lr > 1).length, same = Math.max(up, evidence.filter((e) => e.lr < 1).length), grouped = [...groups.values()].some((g) => g.length > 1);
  if (grouped) notes.push("Some evidence shares a cause. Multiplying it all counts the same news twice, so use the careful number");
  else if (same >= 3) notes.push(`${same} pieces point the same way and none is marked as related. If they come from the same source or cause, mark them (--same 1,2)`);
  for (const e of evidence) if (e.lr > 20 || e.lr < 0.05) notes.push(`"${e.name}" has a ratio of ${e.lr}. That is as strong as a good medical test: would you really see it so rarely if the answer were the other one?`);
  if (!evidence.some((e) => e.lr > 1) || !evidence.some((e) => e.lr < 1)) if (evidence.length > 1) notes.push("All evidence points one way. Look for the best piece against it");
  return { naive: expit(odds), careful: expit(careful), use: grouped ? expit(careful) : expit(odds), steps, notes };
}

/** A small calculator for formulas: numbers, names, + - * / ^ and brackets. It never runs code. */
export function formula(text) {
  const tokens = text.match(/\d+(?:\.\d+)?(?:e[+-]?\d+)?|\.\d+|[a-z_]\w*|[-+*/^()]|\S/gi) ?? [], names = new Set();
  if (tokens.length > 200) throw new Error("The formula is too long");
  let i = 0;
  const take = (t) => tokens[i] === t && ++i;
  const atom = () => {
    const t = tokens[i++];
    if (t === undefined) throw new Error("The formula ends too early");
    if (t === "(") { const e = add(); if (!take(")")) throw new Error("A bracket isn't closed"); return e; }
    if (/^[\d.]/.test(t)) { const n = Number(t); return () => n; }
    if (/^[a-z_]\w*$/i.test(t)) { names.add(t); return (v) => v[t]; }
    throw new Error(`"${t}" isn't allowed in a formula. Use names, numbers, + - * / ^ and brackets`);
  };
  const power = () => { const a = atom(); if (!take("^")) return a; const b = unary(); return (v) => a(v) ** b(v); };
  const unary = () => { if (take("-")) { const a = unary(); return (v) => -a(v); } return power(); };
  const mul = () => { let a = unary(); for (;;) { const l = a; if (take("*")) { const r = unary(); a = (v) => l(v) * r(v); } else if (take("/")) { const r = unary(); a = (v) => l(v) / r(v); } else return a; } };
  const add = () => { let a = mul(); for (;;) { const l = a; if (take("+")) { const r = mul(); a = (v) => l(v) + r(v); } else if (take("-")) { const r = mul(); a = (v) => l(v) - r(v); } else return a; } };
  const run = add();
  if (i < tokens.length) throw new Error(`Didn't understand the formula from "${tokens[i]}" on`);
  return { run, names: [...names] };
}
const Z90 = 1.6448536269514722;
/** Draws from what somebody is 90% sure of. Positive ranges are skewed (lognormal) by default, as sizes and counts are. */
function sampler({ low, high, shape }, rnd) {
  if (low === high) return () => low;
  if (shape === "uniform") return () => low + (high - low) * rnd();
  if (shape === "lognormal") { const a = Math.log(low), b = Math.log(high), m = (a + b) / 2, s = (b - a) / (2 * Z90); return () => Math.exp(m + s * rnd.normal()); }
  if (shape === "share") { const a = logit(low), b = logit(high), m = (a + b) / 2, s = (b - a) / (2 * Z90); return () => expit(m + s * rnd.normal()); }
  const m = (low + high) / 2, s = (high - low) / (2 * Z90);
  return () => m + s * rnd.normal();
}
/** Monte Carlo over a formula. `vars`: `{ name: { low, high, shape } }`, each a 90% range. */
export function fermi(expression, vars, { draws = 20000, seed = 1, over } = {}) {
  const f = formula(expression), missing = f.names.filter((n) => !Object.hasOwn(vars, n)), spare = Object.keys(vars).filter((n) => !f.names.includes(n));
  if (missing.length) throw new Error(`No range for ${missing.join(", ")}. Add --var "${missing[0]}=low..high"`);
  if (spare.length) throw new Error(`${spare.join(", ")} isn't in the formula`);
  for (const [n, v] of Object.entries(vars)) {
    if (!(v.low <= v.high)) throw new Error(`${n}: the low end is above the high end`);
    if (v.shape === "lognormal" && v.low <= 0) throw new Error(`${n}: a lognormal range has to be above 0`);
    if (v.shape === "share" && !(v.low > 0 && v.high < 1)) throw new Error(`${n}: a share lies between 0 and 1`);
  }
  const rnd = random(seed), columns = Object.fromEntries(f.names.map((n) => { const draw = sampler(vars[n], rnd); return [n, Array.from({ length: draws }, draw)]; }));
  const middles = Object.fromEntries(f.names.map((n) => [n, quantile([...columns[n]].sort((a, b) => a - b), 0.5)]));
  const go = (fixed) => { const row = {}, out = new Array(draws); for (let i = 0; i < draws; i++) { for (const n of f.names) row[n] = n === fixed ? middles[n] : columns[n][i]; out[i] = f.run(row); } return out; };
  const result = go(), bad = result.filter((x) => !Number.isFinite(x)).length;
  if (bad) throw new Error(`${bad} of ${draws} draws gave no number (a division by something that can be 0?). Narrow that range or keep it above 0 with :lognormal`);
  const s = [...result].sort((a, b) => a - b), at = (x) => quantile(s, x), width = at(0.95) - at(0.05), order = ranks(result);
  // What would be gained by knowing one input exactly: how much narrower the answer gets.
  const drivers = f.names.filter((n) => vars[n].low !== vars[n].high).map((n) => { const t = go(n).sort((a, b) => a - b); return { name: n, narrower: clamp(1 - (quantile(t, 0.95) - quantile(t, 0.05)) / width, 0, 1), rank: correlation(ranks(columns[n]), order) }; }).sort((a, b) => b.narrower - a.narrower);
  return { p5: at(0.05), p10: at(0.1), p50: at(0.5), p90: at(0.9), p95: at(0.95), mean: mean(result), drivers, chance: over === undefined ? null : result.filter((x) => x > over).length / draws, draws, seed };
}

/** Finds probabilities that can't all be true. `p`: name to number. Rules: `{ kind, parts }`. */
export function consistent(p, rules, slack = 0.005) {
  const problems = [], P = (n) => { if (!Object.hasOwn(p, n)) throw new Error(`No probability for "${n}"`); return p[n]; }, f = (x) => `${(x * 100).toFixed(1)}%`;
  const say = (rule, why, fix) => problems.push({ rule, why, fix });
  const band = (rule, x, lo, hi, name) => { if (x < lo - slack || x > hi + slack) say(rule, `${name} is ${f(x)}, but the parts only allow ${f(Math.max(0, lo))} to ${f(Math.min(1, hi))}`, `Move ${name} into that range, or change a part`); };
  for (const [n, x] of Object.entries(p)) if (!(x >= 0 && x <= 1)) say(n, `${n} is ${x}`, "A probability lies between 0 and 1");
  for (const { kind, parts } of rules) {
    const v = parts.map(P), t = sum(v), list = parts.join(", ");
    if (kind === "implies") { if (v[0] > v[1] + slack) say(`${parts[0]} implies ${parts[1]}`, `${parts[0]} (${f(v[0])}) can't be likelier than ${parts[1]} (${f(v[1])}): whenever the first happens, so does the second`, `Lower ${parts[0]} or raise ${parts[1]}`); }
    else if (kind === "deadlines") { for (let i = 1; i < v.length; i++) if (v[i - 1] > v[i] + slack) say("deadlines", `${parts[i - 1]} (${f(v[i - 1])}) has the earlier deadline but a higher chance than ${parts[i]} (${f(v[i])})`, "More time can only raise the chance"); }
    else if (kind === "one") { if (Math.abs(t - 1) > slack) say("exactly one", `${list} add up to ${f(t)}, not 100%`, `Divided by their sum: ${parts.map((n, i) => `${n} ${f(v[i] / t)}`).join(", ")}`); }
    else if (kind === "most") { if (t > 1 + slack) say("at most one", `${list} exclude each other but add up to ${f(t)}`, "Together they can't be over 100%"); }
    else if (kind === "and") { const [a, b, x] = v; band("and", x, a + b - 1, Math.min(a, b), parts[2]); }
    else if (kind === "or") { const [a, b, x] = v; band("or", x, Math.max(a, b), a + b, parts[2]); }
    else if (kind === "given") { const [a, given, x] = v; band("given", x, a * given, a * given + 1 - a, parts[2]); } // P(B) from P(A), P(B given A)
    else throw new Error(`Unknown rule "${kind}"`);
  }
  return problems;
}
/** A premortem's ways to fail, as if each came on its own, next to what the forecast leaves for failure. */
export function failures(p, ways) {
  const together = 1 - ways.reduce((s, w) => s * (1 - w.p), 1), left = 1 - p;
  return { together, left, clash: together > left + 0.03, text: `Your ways it can go wrong add up to about ${(together * 100).toFixed(0)}%, the forecast leaves ${(left * 100).toFixed(0)}% for it` };
}
