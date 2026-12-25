// The independent verifier. It shares no code with the search: it builds each problem anew from its definition, looks at a witness directly,
// and replays an "impossible" proof step by step. A bound counts only when this says yes.
//
// Numbering, the one thing both sides agree on. Edges of n vertices: (0,1) (0,2) .. (0,n-1) (1,2) .., from 1. Other elements: from 1 in their own order.
// Two colours: variable e is true for colour 0. More colours: variable (e-1)*k+c+1. "Largest" problems: variable e is true when e is chosen, then
// counters for i = 1..E and j = 1..m, variable E+(i-1)*m+j: "at least j of the first i are chosen".
// Shortcuts by symmetry that a proof may use: Ramsey, colours of the edges at vertex 0 come in order (rename the other vertices); equal colours, element 1 has colour 0;
// codes hold the zero word (add one word to all); forbidden cycles, vertex 0 is joined to 1..d (rename); colouring, a given clique has colours 0, 1, 2 ...

const choose = (n, k) => { let r = 1n; for (let i = 1n; i <= BigInt(k); i++) r = (r * (BigInt(n) - BigInt(k) + i)) / i; return Number(r); };
const isqrt = (n) => { let x = BigInt(Math.floor(Math.sqrt(Number(n)))); while (x * x > n) x--; while ((x + 1n) * (x + 1n) <= n) x++; return x; };
const whole = (v, lo, hi) => Number.isInteger(v) && v >= lo && v <= hi;
const pairs = (n) => { const id = Array.from({ length: n }, () => new Array(n).fill(0)); let e = 0; for (let a = 0; a < n; a++) for (let b = a + 1; b < n; b++) id[a][b] = id[b][a] = ++e; return { id, count: e }; };
const ones = (x) => { let c = 0; while (x) { x &= x - 1; c++; } return c; };

/** Whether vertices hold a clique of size t in the graph given by joined(a,b). Returns it, or null. */
function clique(n, t, joined) {
  const go = (picked, from) => { if (picked.length === t) return picked; for (let v = from; v <= n - (t - picked.length); v++) if (picked.every((p) => joined(p, v))) { const r = go([...picked, v], v + 1); if (r) return r; } return null; };
  return go([], 0);
}
/** A cycle of exactly this length, or null. */
function cycle(n, len, joined) {
  const go = (way) => { if (way.length === len) return joined(way[0], way.at(-1)) ? way : null; for (let v = way[0] + 1; v < n; v++) if (!way.includes(v) && joined(way.at(-1), v)) { const r = go([...way, v]); if (r) return r; } return null; };
  for (let s = 0; s < n; s++) { const r = go([s]); if (r) return r; }
  return null;
}
function* cyclesOf(n, len) { // each once: starts at its smallest, second smaller than last
  function* go(way) { if (way.length === len) { if (way[1] < way.at(-1)) yield way; return; } for (let v = way[0] + 1; v < n; v++) if (!way.includes(v)) yield* go([...way, v]); }
  for (let s = 0; s < n; s++) yield* go([s]);
}
function* subsetsOf(n, t) { function* go(p, from) { if (p.length === t) { yield p; return; } for (let v = from; v < n; v++) yield* go([...p, v], v + 1); } yield* go([], 0); }

// Each family: fine(params), elements(params, n), broken(params, n, colour or chosen) says what is wrong with a witness, clauses(params, n) every ban as [colour, elements].
const FAMILIES = {
  ramsey: { // R(s1..sk): the least n at which every colouring of the edges has a clique of size s_c in colour c
    kind: "colour", step: 1, fine: (p) => p.sizes?.length >= 2 && p.sizes.length <= 5 && p.sizes.every((s) => whole(s, 2, 12)), colours: (p) => p.sizes.length, count: (p, n) => (n * (n - 1)) / 2,
    broken(p, n, colour) { const { id } = pairs(n); for (let c = 0; c < p.sizes.length; c++) { const q = clique(n, p.sizes[c], (a, b) => colour[id[a][b]] === c); if (q) return `vertices ${q.join(", ")} are a clique in colour ${c}`; } return null; },
    *bans(p, n) { const { id } = pairs(n); for (let c = 0; c < p.sizes.length; c++) for (const q of subsetsOf(n, p.sizes[c])) { const s = []; for (let i = 0; i < q.length; i++) for (let j = i + 1; j < q.length; j++) s.push(id[q[i]][q[j]]); yield [c, s]; } },
    *symmetry(p, n, lit) { const k = p.sizes.length; for (let v = 1; v + 1 < n; v++) for (let low = 0; low < k; low++) for (let high = low + 1; high < k; high++) { if (k === 2) yield [v, -(v + 1)]; else yield [-lit(v, high), -lit(v + 1, low)]; } },
    formula: (p) => (p.sizes.length === 2 ? [choose(p.sizes[0] + p.sizes[1] - 2, p.sizes[0] - 1), "Erdos and Szekeres: at most C(s+t-2, s-1)"] : null),
  },
  vdw: { // W(t1..tk): the least n at which every colouring of 1..n has t_c steps of an arithmetic progression in colour c
    kind: "colour", step: 1, fine: (p) => p.sizes?.length >= 2 && p.sizes.length <= 6 && p.sizes.every((s) => whole(s, 2, 12)), colours: (p) => p.sizes.length, count: (p, n) => n,
    broken(p, n, colour) { for (let a = 1; a <= n; a++) { const c = colour[a], t = p.sizes[c]; for (let d = 1; a + (t - 1) * d <= n; d++) { let i = 1; while (i < t && colour[a + i * d] === c) i++; if (i === t) return `${a} in steps of ${d} is one-coloured`; } } return null; },
    *bans(p, n) { for (let c = 0; c < p.sizes.length; c++) for (let d = 1; (p.sizes[c] - 1) * d < n; d++) for (let a = 1; a + (p.sizes[c] - 1) * d <= n; a++) yield [c, Array.from({ length: p.sizes[c] }, (_, i) => a + i * d)]; },
    *symmetry(p, n, lit) { if (new Set(p.sizes).size === 1) yield [lit(1, 0)]; }, formula: () => null,
  },
  schur: { // S(k): the greatest n for which 1..n can have k colours without x + y = z in one colour
    kind: "colour", step: 0, fine: (p) => whole(p.colours, 1, 6), colours: (p) => p.colours, count: (p, n) => n,
    broken(p, n, colour) { for (let z = 2; z <= n; z++) for (let x = 1; 2 * x <= z; x++) if (colour[x] === colour[z] && colour[z - x] === colour[z]) return `${x} + ${z - x} = ${z} in one colour`; return null; },
    *bans(p, n) { for (let c = 0; c < p.colours; c++) for (let x = 1; x <= n; x++) for (let y = x; x + y <= n; y++) yield [c, x === y ? [x, 2 * x] : [x, y, x + y]]; },
    *symmetry(p, n, lit) { yield [lit(1, 0)]; },
    formula(p) { let f = 1, s = 1; for (let i = p.colours; i >= 1; i--) { f *= i; s += f; } return [s - 1, "Schur: less than e times k!"]; },
  },
  chromatic: { // the fewest colours so that none of the sets (edges, when of two) is one-coloured
    kind: "colours", fine: (p) => whole(p.elements, 1, 5000) && p.sets?.length <= 200000 && p.sets.every((s) => s.length >= 2 && s.every((e) => whole(e, 1, p.elements)) && new Set(s).size === s.length), count: (p) => p.elements,
    broken(p, k, colour) { const s = p.sets.find((s) => s.every((e) => colour[e] === colour[s[0]])); return s ? `${s.join(", ")} have one colour` : null; },
    *bans(p, k) { for (let c = 0; c < k; c++) for (const s of p.sets) yield [c, s]; },
    formula: () => null,
  },
  code: { // A(n,d): the most binary words of length n that differ from each other in at least d places
    kind: "largest", fine: (p) => whole(p.n, 1, 16) && whole(p.d, 1, p.n), count: (p) => 2 ** p.n,
    broken(p, set) { for (let i = 0; i < set.length; i++) for (let j = 0; j < i; j++) if (ones((set[i] - 1) ^ (set[j] - 1)) < p.d) return `words ${set[j] - 1} and ${set[i] - 1} are too close`; return null; },
    *bans(p) { for (let a = 0; a < 2 ** p.n; a++) for (let b = a + 1; b < 2 ** p.n; b++) if (ones(a ^ b) < p.d) yield [0, [a + 1, b + 1]]; },
    *symmetry() { yield [1]; },
    formula({ n, d }) {
      const all = [[2 ** (n - d + 1), "Singleton"]], [m, e] = d % 2 ? [n, d] : [n - 1, d - 1]; // A(n, 2t) = A(n-1, 2t-1)
      let ball = 0; for (let i = 0; i <= (e - 1) / 2; i++) ball += choose(m, i);
      all.push([Math.floor(2 ** m / ball), "Hamming"]);
      const [N, D] = d % 2 ? [n + 1, d + 1] : [n, d];
      if (2 * D > N) all.push([2 * Math.floor(D / (2 * D - N)), "Plotkin"]); else if (2 * D === N) all.push([4 * D, "Plotkin"]);
      return all.sort((a, b) => a[0] - b[0])[0];
    },
  },
  cyclefree: { // the most edges on n vertices without a cycle of the given lengths
    kind: "largest", fine: (p) => whole(p.n, 1, 40) && p.cycles?.length && p.cycles.every((c) => whole(c, 3, 8)), count: (p) => (p.n * (p.n - 1)) / 2,
    broken(p, set) { const { id } = pairs(p.n), on = new Set(set); for (const c of p.cycles) { const w = cycle(p.n, c, (a, b) => on.has(id[a][b])); if (w) return `${w.join(", ")} is a cycle of ${c}`; } return null; },
    *bans(p) { const { id } = pairs(p.n); for (const c of p.cycles) for (const w of cyclesOf(p.n, c)) yield [0, w.map((v, i) => id[v][w[(i + 1) % c]])]; },
    *symmetry(p) { for (let v = 1; v + 1 < p.n; v++) yield [v, -(v + 1)]; },
    formula({ n, cycles }) {
      const all = [[(n * (n - 1)) / 2, "all pairs"]];
      if (cycles.includes(3)) all.push([Math.floor((n * n) / 4), "Mantel: at most n*n/4"]);
      if (cycles.includes(4)) all.push([Number((BigInt(n) + isqrt(BigInt(n * n * Math.max(0, 4 * n - 3)))) / 4n), "Reiman: at most n(1+sqrt(4n-3))/4"]);
      return all.sort((a, b) => a[0] - b[0])[0];
    },
  },
  sidon: { // the most numbers of 1..n with all pair sums different
    kind: "largest", fine: (p) => whole(p.n, 1, 200), count: (p) => p.n,
    broken(p, set) { const sums = new Map(); for (let i = 0; i < set.length; i++) for (let j = 0; j <= i; j++) { const s = set[i] + set[j]; if (sums.has(s)) return `${set[j]} + ${set[i]} = ${sums.get(s)}`; sums.set(s, `${set[j]} + ${set[i]}`); } return null; },
    *bans(p) { for (let a = 1; a <= p.n; a++) for (let b = a + 1; b <= p.n; b++) for (let c = b; c <= p.n; c++) { const d = b + c - a; if (d > c && d <= p.n) yield [0, b === c ? [a, b, d] : [a, b, c, d]]; } },
    *symmetry() {},
    formula({ n }) { let k = 1; while (((k + 1) * k) / 2 <= n - 1) k++; return [k, "differences: k(k-1)/2 is at most n-1"]; },
  },
  progfree: { // the most numbers of 1..n without k of them in an arithmetic progression
    kind: "largest", fine: (p) => whole(p.n, 1, 500) && whole(p.k, 3, 12), count: (p) => p.n,
    broken(p, set) { const on = new Set(set); for (const a of set) for (let d = 1; a + (p.k - 1) * d <= p.n; d++) { let i = 1; while (i < p.k && on.has(a + i * d)) i++; if (i === p.k) return `${a} in steps of ${d}`; } return null; },
    *bans(p) { for (let a = 1; a <= p.n; a++) for (let d = 1; a + (p.k - 1) * d <= p.n; d++) yield [0, Array.from({ length: p.k }, (_, i) => a + i * d)]; },
    *symmetry() {}, formula: ({ n }) => [n, "all of them"],
  },
  largest: { // the most elements with none of the given sets chosen whole
    kind: "largest", fine: (p) => whole(p.elements, 1, 5000) && p.sets?.length <= 200000 && p.sets.every((s) => s.length >= 1 && s.every((e) => whole(e, 1, p.elements)) && new Set(s).size === s.length), count: (p) => p.elements,
    broken(p, set) { const on = new Set(set), s = p.sets.find((s) => s.every((e) => on.has(e))); return s ? `the forbidden set ${s.join(", ")} is in it` : null; },
    *bans(p) { for (const s of p.sets) yield [0, s]; },
    *symmetry() {}, formula: (p) => [p.elements, "all of them"],
  },
};
export const families = Object.keys(FAMILIES);
export const kindOf = (family) => FAMILIES[family]?.kind;
export const formula = (family, params) => (FAMILIES[family]?.fine(params) ? FAMILIES[family].formula(params) : null);

/** Every forbidden set, as text: only for the test that holds the two sides against each other. */
export const bans = (family, params, n) => [...FAMILIES[family].bans(params, n)].map(([c, s]) => `${c}:${[...s].sort((a, b) => a - b)}`);

/** The clauses that say "there is a witness of size n". */
function clausesOf(cert) {
  const F = FAMILIES[cert.family], p = cert.params, n = cert.n, E = F.count(p, n), out = [];
  if (F.kind === "largest") {
    const m = n, s = (i, j) => E + (i - 1) * m + j;
    for (const [, els] of F.bans(p)) out.push(els.map((e) => -e));
    out.push(...F.symmetry(p));
    for (let i = 1; i <= E; i++) for (let j = 1; j <= m; j++) {
      if (i === 1) { out.push(j === 1 ? [-s(1, 1), 1] : [-s(1, j)]); continue; }
      out.push([-s(i, j), s(i - 1, j), i]);
      if (j > 1) out.push([-s(i, j), s(i - 1, j), s(i - 1, j - 1)]);
    }
    if (m > 0) out.push([s(E, m)]);
    return { vars: E + E * m, clauses: out };
  }
  const k = F.kind === "colours" ? n : F.colours(p), lit = k === 2 ? (e, c) => (c === 0 ? e : -e) : (e, c) => (e - 1) * k + c + 1;
  for (const [c, els] of F.bans(p, n)) out.push(els.map((e) => -lit(e, c)));
  if (k !== 2) for (let e = 1; e <= E; e++) out.push(Array.from({ length: k }, (_, c) => lit(e, c)));
  if (F.kind === "colours") {
    const q = cert.clique ?? [], joined = new Set(p.sets.filter((s) => s.length === 2).map((s) => [...s].sort((a, b) => a - b).join()));
    for (let i = 0; i < q.length; i++) for (let j = 0; j < i; j++) if (!joined.has([q[i], q[j]].sort((a, b) => a - b).join())) throw new Error("the given clique is none");
    if (q.length > k) return { vars: E * k, clauses: [[]] };
    q.forEach((e, c) => out.push([lit(e, c)]));
  } else out.push(...F.symmetry(p, n, lit));
  return { vars: k === 2 ? E : E * k, clauses: out };
}

/** Follows a proof: each learned clause has to lead to a contradiction by plain unit steps when denied. */
export function follow(vars, clauses, proof, until = Infinity) {
  const val = new Int8Array(vars + 1), watch = new Map(), trail = [], byText = new Map();
  const is = (l) => (l > 0 ? val[l] : -val[-l]), see = (l, c) => { const w = watch.get(l); if (w) w.push(c); else watch.set(l, [c]); };
  const put = (l) => { val[Math.abs(l)] = l > 0 ? 1 : -1; trail.push(l); };
  let head = 0, over = false;
  const run = () => {
    while (head < trail.length) {
      const no = -trail[head++], ws = watch.get(no);
      if (!ws) continue;
      let keep = 0, clash = false;
      for (let i = 0; i < ws.length; i++) {
        const c = ws[i];
        if (c.gone) continue;
        if (clash) { ws[keep++] = c; continue; }
        if (c[0] === no) { c[0] = c[1]; c[1] = no; }
        if (is(c[0]) === 1) { ws[keep++] = c; continue; }
        let t = 2;
        while (t < c.length && is(c[t]) === -1) t++;
        if (t < c.length) { c[1] = c[t]; c[t] = no; see(c[1], c); continue; }
        ws[keep++] = c;
        if (is(c[0]) === -1) clash = true; else put(c[0]);
      }
      ws.length = keep;
      if (clash) return true;
    }
    return false;
  };
  const text = (c) => [...c].sort((a, b) => a - b).join(" ");
  const add = (raw, remember) => { // at the ground level: what is false now stays false
    const c = [...new Set(raw)];
    if (c.some((l) => c.includes(-l))) return;
    c.sort((a, b) => (is(a) === -1) - (is(b) === -1));
    if (!c.length || is(c[0]) === -1) { over = true; return; }
    if (c.length > 1) { see(c[0], c); see(c[1], c); if (remember) { const t = text(c); byText.set(t, [...(byText.get(t) ?? []), c]); } }
    if ((c.length === 1 || is(c[1]) === -1) && is(c[0]) === 0) { put(c[0]); if (run()) over = true; }
  };
  for (const c of clauses) { if (c.some((l) => !Number.isInteger(l) || !l || Math.abs(l) > vars)) return { ok: false, why: "a clause names an unknown variable" }; add(c, false); if (over) return { ok: true, steps: 0 }; }
  let steps = 0;
  for (const line of proof.split("\n")) {
    const drop = line.startsWith("d "), lits = (drop ? line.slice(2) : line).trim().split(/\s+/).map(Number);
    if (lits.pop() !== 0 || lits.some((l) => !Number.isInteger(l) || !l || Math.abs(l) > vars)) return { ok: false, why: `line ${steps + 1} of the proof can't be read` };
    if (drop) { const t = text(lits), c = byText.get(t)?.pop(); if (c && !(is(c[0]) === 1 && trail.includes(c[0]))) c.gone = true; continue; }
    if ((++steps & 255) === 0 && Date.now() > until) return { ok: false, late: true, why: "there was no time to follow the whole proof" };
    const base = trail.length;
    let clash = false;
    for (const l of lits) { if (is(l) === 1) { clash = true; break; } if (is(l) === 0) put(-l); }
    clash ||= run();
    while (trail.length > base) val[Math.abs(trail.pop())] = 0;
    head = trail.length;
    if (!clash) return { ok: false, why: `step ${steps} of the proof doesn't follow` };
    if (!lits.length) return { ok: true, steps };
    add(lits, true);
    if (over) return { ok: true, steps };
  }
  return { ok: false, why: "the proof stops before a contradiction" };
}

/** { ok, side, value, why }: which bound a certificate really shows. It never trusts the value written beside it. */
export function verify(cert, { until = Infinity } = {}) {
  const no = (why, more = {}) => ({ ok: false, why, ...more }), F = FAMILIES[cert?.family];
  if (!F || !cert.params || !F.fine(cert.params)) return no("unknown problem, or numbers out of range");
  const p = cert.params, n = cert.n, step = F.step ?? 0;
  if (cert.how === "formula") { const f = F.formula(p); return f ? { ok: true, side: "upper", value: f[0], why: f[1] } : no("there is no formula for this problem"); }
  if (!whole(n, 0, 5000)) return no("the size is missing");
  if (cert.how === "witness") {
    if (F.kind === "largest") {
      const set = cert.chosen;
      if (!Array.isArray(set) || set.length !== n || new Set(set).size !== n || !set.every((e) => whole(e, 1, F.count(p)))) return no("the witness doesn't have the size it claims");
      const bad = F.broken(p, [...set].sort((a, b) => a - b));
      return bad ? no(bad) : { ok: true, side: "lower", value: n, why: `${n} were given and every condition holds` };
    }
    const E = F.count(p, n), k = F.kind === "colours" ? n : F.colours(p), text = cert.colours;
    if (typeof text !== "string" || text.length !== E || !/^[0-9a-z]*$/.test(text)) return no("the witness doesn't colour everything");
    const colour = [-1, ...[...text].map((c) => parseInt(c, 36))];
    if (colour.some((c, i) => i && c >= k)) return no("the witness uses too many colours");
    const bad = F.broken(p, n, colour);
    return bad ? no(bad) : F.kind === "colours" ? { ok: true, side: "upper", value: n, why: `a colouring with ${n} colours was given and holds` } : { ok: true, side: "lower", value: n + step, why: `a colouring for ${n} was given and holds` };
  }
  if (cert.how === "unsat") {
    if (typeof cert.proof !== "string") return no("the proof isn't here");
    let made;
    try { made = clausesOf(cert); } catch (e) { return no(e.message); }
    const r = follow(made.vars, made.clauses, cert.proof, until);
    if (!r.ok) return no(r.why, r.late ? { late: true } : {});
    return F.kind === "colours" ? { ok: true, side: "lower", value: n + 1, why: `${n} colours are impossible, proof of ${r.steps} steps followed` } : { ok: true, side: "upper", value: F.kind === "largest" ? n - 1 : n - 1 + step, why: `${n} is impossible, proof of ${r.steps} steps followed` };
  }
  return no("this kind of certificate can't be checked");
}
