// From chances to a choice: expected value, regret, when the choice flips, and what is worth finding out first.
import { sum } from "./stats.mjs";
const best = (xs) => xs.indexOf(Math.max(...xs));

/** Checks what somebody wrote as a decision. Throws a sentence that says what to repair. */
export function check(d) {
  const fail = (t) => { throw new Error(t); };
  if (!Array.isArray(d?.options) || d.options.length < 2 || d.options.length > 12) fail("options: 2 to 12 things you can choose. Doing nothing is one of them");
  if (!Array.isArray(d.outcomes) || d.outcomes.length < 2 || d.outcomes.length > 12) fail("outcomes: 2 to 12 things that can happen, each { name, p }");
  const names = d.outcomes.map((o) => o?.name);
  if (new Set(d.options).size !== d.options.length || new Set(names).size !== names.length) fail("Two options or outcomes have the same name");
  if (names.some((n) => typeof n !== "string" || !n) || d.options.some((n) => typeof n !== "string" || !n)) fail("Every option and outcome needs a name");
  for (const o of d.outcomes) if (!(o.p >= 0 && o.p <= 1)) fail(`"${o.name}" needs p between 0 and 1`);
  const t = sum(d.outcomes.map((o) => o.p));
  if (Math.abs(t - 1) > 0.0051) fail(`The outcomes add up to ${(t * 100).toFixed(1)}%. They have to cover everything once`);
  for (const a of d.options) for (const o of names) if (!Number.isFinite(d.payoff?.[a]?.[o])) fail(`payoff: "${a}" when "${o}" is missing or no number`);
  if (d.risk !== undefined && !(d.risk > 0)) fail("risk: the amount you could lose without it hurting much, above 0");
  for (const i of d.info ?? []) {
    if (typeof i.name !== "string") fail("Every info needs a name");
    if (i.signals) for (const o of names) { const s = sum(Object.values(i.signals).map((l) => l?.[o] ?? NaN)); if (!(Math.abs(s - 1) < 0.0051)) fail(`info "${i.name}": the chances of its signals when "${o}" have to add up to 1`); }
  }
  return d;
}
/** `d`: options, outcomes with p, payoff[option][outcome], and maybe risk, info and range (how far each p could be off). */
export function decide(d) {
  check(d);
  const names = d.outcomes.map((o) => o.name), t = sum(d.outcomes.map((o) => o.p)), p = d.outcomes.map((o) => o.p / t), pay = d.options.map((a) => names.map((o) => d.payoff[a][o]));
  const ev = pay.map((row) => sum(row.map((x, i) => x * p[i])));
  // With a risk tolerance big losses hurt more than in proportion. The value is the sure amount that feels the same.
  const top = d.risk ? Math.max(...pay.flat().map((x) => -x / d.risk)) : 0;
  const worth = d.risk ? pay.map((row) => -d.risk * (top + Math.log(sum(row.map((x, i) => p[i] * Math.exp(-x / d.risk - top)))))) : ev;
  const value = (w) => (d.risk ? pay.map((row) => -d.risk * (top + Math.log(sum(row.map((x, i) => w[i] * Math.exp(-x / d.risk - top)))))) : pay.map((row) => sum(row.map((x, i) => x * w[i]))));
  const pick = best(worth), ideal = names.map((_, i) => Math.max(...pay.map((r) => r[i]))), regret = pay.map((r) => r.map((x, i) => ideal[i] - x)), worst = regret.map((r) => Math.max(...r));
  const careful = worst.indexOf(Math.min(...worst)), dominated = d.options.filter((_, a) => pay.some((r, b) => b !== a && r.every((x, i) => x >= pay[a][i]) && r.some((x, i) => x > pay[a][i])));
  const always = pay[pick].every((x, i) => x >= ideal[i] - 1e-12);
  const flips = names.map((name, i) => {
    // The chance of one outcome moves, the others keep their proportions. Where does another option become best?
    const at = (x) => p.map((v, j) => (j === i ? x : p[i] === 1 ? (1 - x) / (p.length - 1) : (v * (1 - x)) / (1 - p[i]))), same = (x) => { const v = value(at(x)); return v[pick] >= Math.max(...v) - 1e-9 * Math.max(1, ...v.map(Math.abs)); };
    const edge = (to) => { let last = p[i]; for (let k = 1; k <= 400; k++) { const x = p[i] + ((to - p[i]) * k) / 400; if (!same(x)) { let a = last, b = x; for (let j = 0; j < 50; j++) { const m = (a + b) / 2; if (same(m)) a = m; else b = m; } const v = value(at(b + (to > p[i] ? 1e-6 : -1e-6))); return { at: b, to: d.options[best(v)] }; } last = x; } return null; };
    return { name, p: p[i], up: p[i] < 1 ? edge(1) : null, down: p[i] > 0 ? edge(0) : null };
  });
  const perfect = sum(ideal.map((x, i) => x * p[i])) - ev[best(ev)];
  const info = (d.info ?? []).map((k) => {
    // Without a table of signals it counts as perfect knowledge: an upper limit of what it can be worth.
    const gain = !k.signals ? perfect : sum(Object.values(k.signals).map((l) => Math.max(...pay.map((r) => sum(r.map((x, i) => x * p[i] * l[names[i]])))))) - Math.max(...ev);
    return { name: k.name, worth: Math.max(0, gain), cost: k.cost ?? 0, net: Math.max(0, gain) - (k.cost ?? 0), limit: !k.signals };
  }).sort((a, b) => b.net - a.net);
  const flip = flips.flatMap((x) => [x.up, x.down].filter(Boolean).map((e) => ({ name: x.name, p: x.p, ...e }))).sort((a, b) => Math.abs(a.at - a.p) - Math.abs(b.at - b.p))[0] ?? null;
  const range = d.range ?? {}, inside = flips.filter((x) => { const r = range[x.name]; return r && ((x.up && x.up.at <= r[1]) || (x.down && x.down.at >= r[0])); });
  const verdict = always || !flip ? "forecast doesn't matter" : Object.keys(range).length ? (inside.length ? "depends on the forecast" : "forecast doesn't matter") : Math.abs(flip.at - flip.p) < 0.1 ? "close call" : "clear";
  return { pick: d.options[pick], options: d.options.map((name, a) => ({ name, ev: ev[a], worth: worth[a], worst: Math.min(...pay[a]), regret: worst[a], expectedRegret: sum(regret[a].map((x, i) => x * p[i])) })), leastRegret: d.options[careful], dominated, flips, flip, perfect, info, verdict, always, tie: worth.some((x, a) => a !== pick && Math.abs(x - worth[pick]) < 1e-9) };
}
