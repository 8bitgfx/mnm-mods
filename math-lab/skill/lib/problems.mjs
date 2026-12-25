// The search side of extremal problems: what may not happen, as sets of elements, for the SAT solver and for local search. lib/verify.mjs builds the same anew, on purpose.
const comb = (n, k) => { const out = [], p = []; const go = (from) => { if (p.length === k) { out.push([...p]); return; } for (let v = from; v <= n - (k - p.length); v++) { p.push(v); go(v + 1); p.pop(); } }; go(0); return out; };
export const edge = (n, a, b) => (a < b ? a * n - (a * (a + 1)) / 2 + (b - a) : edge(n, b, a));
const MOST = 3e6, ways = (n, k) => { let r = 1; for (let i = 1; i <= k; i++) r = (r * (n - k + i)) / i; return r; };
const fits = (n) => { if (n > MOST) throw new RangeError("too big: over 3 million forbidden sets"); };
const popcount = (x) => { x -= (x >> 1) & 0x55555555; x = (x & 0x33333333) + ((x >> 2) & 0x33333333); return (((x + (x >> 4)) & 0x0f0f0f0f) * 0x01010101) >> 24; };

/** { E, k, sets: [[colour, elements]], units: [clauses for symmetry], turn } `turn`: element -> orbit when everything is shifted round, for finds with that symmetry. */
export function instance(family, p, n) {
  const sets = [], add = (c, s) => { sets.push([c, s]); if (sets.length > MOST) fits(sets.length); };
  if (family === "ramsey") {
    const E = (n * (n - 1)) / 2, k = p.sizes.length;
    fits(p.sizes.reduce((t, s) => t + ways(n, s) * (s * (s - 1)) / 10, 0));
    p.sizes.forEach((s, c) => { for (const q of comb(n, s)) { const e = []; for (let i = 0; i < s; i++) for (let j = i + 1; j < s; j++) e.push(edge(n, q[i], q[j])); add(c, e); } });
    const turn = new Int32Array(E + 1);
    for (let a = 0; a < n; a++) for (let b = a + 1; b < n; b++) turn[edge(n, a, b)] = Math.min(b - a, n - b + a);
    const units = [];
    for (let v = 1; v + 1 < n; v++) if (k === 2) units.push([v, -(v + 1)]); else for (let c = 0; c < k; c++) for (let d = c + 1; d < k; d++) units.push([-((v - 1) * k + d + 1), -(v * k + c + 1)]);
    return { E, k, sets, units, turn, orbits: Math.floor(n / 2) };
  }
  if (family === "vdw") {
    const k = p.sizes.length;
    p.sizes.forEach((t, c) => { for (let a = 1; a <= n; a++) for (let d = 1; a + (t - 1) * d <= n; d++) add(c, Array.from({ length: t }, (_, i) => a + i * d)); });
    return { E: n, k, sets, units: p.sizes.every((s) => s === p.sizes[0]) ? [[1]] : [] };
  }
  if (family === "schur") {
    for (let c = 0; c < p.colours; c++) for (let z = 2; z <= n; z++) for (let x = 1; 2 * x <= z; x++) add(c, 2 * x === z ? [x, z] : [x, z - x, z]);
    return { E: n, k: p.colours, sets, units: [[1]] };
  }
  if (family === "chromatic") { for (let c = 0; c < n; c++) for (const s of p.sets) add(c, s); return { E: p.elements, k: n, sets, units: [] }; }
  if (family === "code") {
    const N = 2 ** p.n, near = [];
    for (let x = 1; x < N; x++) if (popcount(x) < p.d) near.push(x);
    for (let a = 0; a < N; a++) for (const x of near) if ((a ^ x) > a) add(0, [a + 1, (a ^ x) + 1]);
    return { E: N, sets, units: [[1]] };
  }
  if (family === "cyclefree") {
    fits(p.cycles.reduce((t, c) => t + ways(p.n, c) * ways(c - 1, c - 1) * (c < 6 ? 12 : 400), 0) / 12);
    const seen = new Set();
    for (const c of new Set(p.cycles)) for (const q of comb(p.n, c)) for (const order of rings(c)) { const s = order.map((v, i) => edge(p.n, q[v], q[order[(i + 1) % c]])).sort((x, y) => x - y), key = s.join(); if (!seen.has(key)) { seen.add(key); add(0, s); } }
    const units = [];
    for (let v = 1; v + 1 < p.n; v++) units.push([v, -(v + 1)]);
    return { E: (p.n * (p.n - 1)) / 2, sets, units };
  }
  if (family === "sidon") { for (let d = 1; d < p.n; d++) for (let a = 1; a + d <= p.n; a++) for (let b = a + d; b + d <= p.n; b++) add(0, [...new Set([a, a + d, b, b + d])]); return { E: p.n, sets, units: [] }; }
  if (family === "progfree") { for (let d = 1; (p.k - 1) * d < p.n; d++) for (let a = 1; a + (p.k - 1) * d <= p.n; a++) add(0, Array.from({ length: p.k }, (_, i) => a + i * d)); return { E: p.n, sets, units: [] }; }
  if (family === "largest") { for (const s of p.sets) add(0, s); return { E: p.elements, sets, units: [] }; }
  throw new RangeError(`unknown problem ${family}`);
}
const rings = (c) => { const out = []; const go = (w, left) => { if (!left.length) { if (w[1] < w.at(-1)) out.push(w); return; } left.forEach((v, i) => go([...w, v], left.toSpliced(i, 1))); }; go([0], Array.from({ length: c - 1 }, (_, i) => i + 1)); return out; };

/** Clauses for "it can be coloured" or, with `size`, "that many can be chosen". */
export function clauses(inst, size = null) {
  const { E, k, sets } = inst, out = [];
  if (size !== null) {
    for (const [, s] of sets) out.push(s.map((e) => -e));
    const v = (i, j) => E + (i - 1) * size + j;
    for (let i = 1; i <= E; i++) for (let j = 1; j <= size; j++) {
      const c = [-v(i, j)];
      if (i > 1) c.push(v(i - 1, j));
      if (i > 1 || j === 1) out.push([...c, i]); else out.push(c);
      if (i > 1 && j > 1) out.push([...c, v(i - 1, j - 1)]);
    }
    out.push([v(E, size)], ...inst.units);
    return { vars: E * (size + 1), clauses: out };
  }
  const l = (e, c) => (k === 2 ? (c ? -e : e) : (e - 1) * k + c + 1);
  for (const [c, s] of sets) out.push(s.map((e) => -l(e, c)));
  if (k !== 2) for (let e = 1; e <= E; e++) out.push(Array.from({ length: k }, (_, c) => l(e, c)));
  return { vars: k === 2 ? E : E * k, clauses: [...out, ...inst.units] };
}
export function colours(inst, model) {
  let t = "";
  for (let e = 1; e <= inst.E; e++) { let c = 0; if (inst.k === 2) c = model[e] ? 0 : 1; else while (c < inst.k - 1 && !model[(e - 1) * inst.k + c + 1]) c++; t += c.toString(36); }
  return t;
}
/** The same problem when a shift round the circle has to leave it alone: far fewer unknowns, and many record holders look like that. */
export function turned(inst) {
  const seen = new Set(), sets = [];
  for (const [c, s] of inst.sets) { const o = [...new Set(s.map((e) => inst.turn[e]))].sort((a, b) => a - b), key = `${c}:${o}`; if (!seen.has(key)) { seen.add(key); sets.push([c, o]); } }
  return { E: inst.orbits, k: inst.k, sets, units: [], back: (text) => Array.from({ length: inst.E }, (_, i) => text[inst.turn[i + 1] - 1]).join("") };
}

const dice = (seed) => { let s = seed >>> 0 || 1; return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; }; };
function index(inst) {
  const of = Array.from({ length: inst.E + 1 }, () => []);
  inst.sets.forEach(([, s], i) => { for (const e of s) of[e].push(i); });
  return of;
}

/** Simulated annealing over colourings, always on an element of a set that breaks the rules. A colouring without any, as text, or null. */
export function anneal(inst, until, seed = 1) {
  const { E, k, sets } = inst, rnd = dice(seed), of = index(inst), colour = new Int8Array(E + 1), count = new Int32Array(sets.length), bad = [], where = new Int32Array(sets.length).fill(-1);
  const drop = (i) => { const z = bad.pop(), p = where[i]; if (z !== i) { bad[p] = z; where[z] = p; } where[i] = -1; };
  for (let round = 0; Date.now() < until; round++) {
    for (let e = 1; e <= E; e++) colour[e] = Math.floor(rnd() * k);
    bad.length = 0; where.fill(-1);
    sets.forEach(([c, s], i) => { count[i] = s.reduce((n, e) => n + (colour[e] === c), 0); if (count[i] === s.length) { where[i] = bad.length; bad.push(i); } });
    const cost = (e, to) => { let d = 0; const from = colour[e]; for (const i of of[e]) { const [c, s] = sets[i]; if (c === from && count[i] === s.length) d--; else if (c === to && count[i] === s.length - 1) d++; } return d; };
    const steps = 20000 + 200 * E * (1 + round);
    for (let t = 0; t < steps && bad.length; t++) {
      if ((t & 255) === 0 && Date.now() > until) return null;
      const heat = 0.9 * (1 - t / steps) + 0.12, [, s] = sets[bad[Math.floor(rnd() * bad.length)]], e = s[Math.floor(rnd() * s.length)], to = (colour[e] + 1 + Math.floor(rnd() * (k - 1))) % k, d = cost(e, to);
      if (d > 0 && rnd() >= Math.exp(-d / heat)) continue;
      const from = colour[e];
      colour[e] = to;
      for (const i of of[e]) { const [c, q] = sets[i]; if (c === from) { if (count[i]-- === q.length) drop(i); } else if (c === to && ++count[i] === q.length) { where[i] = bad.length; bad.push(i); } }
    }
    if (!bad.length) return Array.from({ length: E }, (_, i) => colour[i + 1].toString(36)).join("");
  }
  return null;
}

/** A big choice without a forbidden set: adds what fits, else swaps one in for one out, and shakes now and then. */
export function gather(inst, goal, until, seed = 1, better = () => {}) {
  const { E, sets } = inst, rnd = dice(seed), of = index(inst), on = new Uint8Array(E + 1), count = new Int32Array(sets.length), block = new Int32Array(E + 1), last = new Int32Array(E + 1);
  let size = 0, best = [];
  const missing = (i) => { for (const e of sets[i][1]) if (!on[e]) return e; return 0; };
  const add = (e) => { on[e] = 1; size++; for (const i of of[e]) { const n = sets[i][1].length; if (count[i] === n - 1) block[e]--; if (++count[i] === n - 1) block[missing(i)]++; } };
  const cutOut = (e) => { on[e] = 0; size--; for (const i of of[e]) { const n = sets[i][1].length; if (count[i] === n - 1) block[missingBut(i, e)]--; if (--count[i] === n - 1) block[e]++; } };
  const missingBut = (i, not) => { for (const e of sets[i][1]) if (!on[e] && e !== not) return e; return 0; };
  sets.forEach(([, s]) => { if (s.length === 1) block[s[0]]++; });
  for (let t = 1; ; t++) {
    if ((t & 31) === 0 && Date.now() > until) break;
    const free = [], one = [];
    for (let e = 1; e <= E; e++) if (!on[e]) { if (block[e] === 0) free.push(e); else if (block[e] === 1 && t - last[e] > 7 + size / 4) one.push(e); }
    if (free.length) { const e = free[Math.floor(rnd() * free.length)]; add(e); last[e] = t; }
    else if (one.length && rnd() > 0.005) {
      const e = one[Math.floor(rnd() * one.length)], i = of[e].find((i) => count[i] === sets[i][1].length - 1), inside = sets[i][1].filter((x) => x !== e);
      if (!inside.length) { last[e] = t + 1e9; continue; }
      const x = inside[Math.floor(rnd() * inside.length)];
      cutOut(x); last[x] = t; add(e); last[e] = t;
    } else { const all = []; for (let e = 1; e <= E; e++) if (on[e]) all.push(e); for (let j = Math.max(1, Math.floor(size * (0.05 + 0.3 * rnd()))); j > 0 && all.length; j--) { const e = all.splice(Math.floor(rnd() * all.length), 1)[0]; cutOut(e); last[e] = t; } }
    if (size > best.length) { best = []; for (let e = 1; e <= E; e++) if (on[e]) best.push(e); better(best); if (best.length >= goal) break; }
  }
  return best;
}
