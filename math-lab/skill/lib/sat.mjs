// A small SAT solver (conflict-driven clause learning) that writes down its proof, so that a "no" can be checked by somebody else.
// Literals are +v and -v, v from 1. The proof is in the usual DRUP form: learned clauses, and "d" for dropped ones.

function luby(i) { let k = 1; while ((1 << k) - 1 < i + 1) k++; while ((1 << k) - 1 !== i + 1) { i -= (1 << (k - 1)) - 1; k = 1; while ((1 << k) - 1 < i + 1) k++; } return 1 << (k - 1); }

/** { state: "sat" | "unsat" | "unknown", model, proof, conflicts }. `until`: a time from Date.now() at which it gives up. */
export function solve(vars, clauses, { until = Infinity, proof = true, seed = 1, most = 40e6 } = {}) {
  const L = (l) => (l > 0 ? l << 1 : (-l << 1) | 1), out = (x) => (x & 1 ? -(x >> 1) : x >> 1);
  const value = new Int8Array(2 * vars + 2), level = new Int32Array(vars + 1), reason = new Array(vars + 1).fill(null), trail = [], marks = [], phase = new Int8Array(vars + 1), seen = new Uint8Array(vars + 1);
  const act = new Float64Array(vars + 1), heap = [], at = new Int32Array(vars + 1).fill(-1), watch = Array.from({ length: 2 * vars + 2 }, () => []), learned = [], lines = [];
  let head = 0, inc = 1, conflicts = 0, size = 0, state = seed >>> 0 || 1;
  const random = () => ((state = (Math.imul(state, 1664525) + 1013904223) >>> 0) / 4294967296);
  const note = (text) => { if (proof) { lines.push(text); size += text.length + 1; } };

  const swap = (i, j) => { const a = heap[i], b = heap[j]; heap[i] = b; heap[j] = a; at[b] = i; at[a] = j; };
  const rise = (i) => { while (i > 0) { const p = (i - 1) >> 1; if (act[heap[p]] >= act[heap[i]]) break; swap(i, p); i = p; } };
  const sink = (i) => { for (;;) { let c = 2 * i + 1; if (c >= heap.length) break; if (c + 1 < heap.length && act[heap[c + 1]] > act[heap[c]]) c++; if (act[heap[c]] <= act[heap[i]]) break; swap(i, c); i = c; } };
  const push = (v) => { if (at[v] < 0) { at[v] = heap.length; heap.push(v); rise(at[v]); } };
  const pop = () => { const v = heap[0], z = heap.pop(); at[v] = -1; if (heap.length) { heap[0] = z; at[z] = 0; sink(0); } return v; };
  const bump = (v) => { if ((act[v] += inc) > 1e100) { for (let i = 1; i <= vars; i++) act[i] *= 1e-100; inc *= 1e-100; } if (at[v] >= 0) rise(at[v]); };
  const set = (l, why) => { value[l] = 1; value[l ^ 1] = -1; const v = l >> 1; level[v] = marks.length; reason[v] = why; phase[v] = l & 1; trail.push(l); };
  const undo = (to) => { while (trail.length > marks[to]) { const l = trail.pop(); value[l] = value[l ^ 1] = 0; reason[l >> 1] = null; push(l >> 1); } marks.length = to; head = trail.length; };
  const done = (state, model = null) => ({ state, model, conflicts, proof: proof && state === "unsat" ? lines.join("\n") : null });

  for (const raw of clauses) {
    const c = [...new Set(raw)];
    if (c.some((l) => c.includes(-l))) continue;
    const w = c.map(L);
    for (const l of w) act[l >> 1] += 1 / 2 ** Math.min(20, w.length);
    if (!w.length) return done("unsat");
    if (w.length === 1) { if (value[w[0]] < 0) { note("0"); return done("unsat"); } if (!value[w[0]]) set(w[0], null); } else { watch[w[0]].push(w); watch[w[1]].push(w); }
  }
  for (let v = 1; v <= vars; v++) { phase[v] = 1; push(v); }

  const propagate = () => {
    while (head < trail.length) {
      const no = trail[head++] ^ 1, ws = watch[no];
      let j = 0;
      for (let i = 0; i < ws.length; i++) {
        const c = ws[i];
        if (c.dead) continue;
        if (c[0] === no) { c[0] = c[1]; c[1] = no; }
        if (value[c[0]] > 0) { ws[j++] = c; continue; }
        let k = 2;
        while (k < c.length && value[c[k]] < 0) k++;
        if (k < c.length) { c[1] = c[k]; c[k] = no; watch[c[1]].push(c); continue; }
        ws[j++] = c;
        if (value[c[0]] < 0) { while (++i < ws.length) ws[j++] = ws[i]; ws.length = j; return c; }
        set(c[0], c);
      }
      ws.length = j;
    }
    return null;
  };
  const learn = (clash) => {
    const c = [0], clear = [];
    let open = 0, i = trail.length - 1, l = -1, why = clash;
    do {
      for (const q of why) if (q !== l && !seen[q >> 1] && level[q >> 1] > 0) { seen[q >> 1] = 1; clear.push(q >> 1); bump(q >> 1); if (level[q >> 1] === marks.length) open++; else c.push(q); }
      while (!seen[trail[i] >> 1]) i--;
      l = trail[i--]; why = reason[l >> 1]; seen[l >> 1] = 0;
    } while (--open > 0);
    c[0] = l ^ 1;
    const kept = [c[0], ...c.slice(1).filter((q) => { const r = reason[q >> 1]; return !r || r.some((x) => x !== (q ^ 1) && !seen[x >> 1] && level[x >> 1] > 0); })];
    for (const v of clear) seen[v] = 0;
    let back = 0;
    for (let k = 1; k < kept.length; k++) if (level[kept[k] >> 1] > back) { back = level[kept[k] >> 1]; [kept[1], kept[k]] = [kept[k], kept[1]]; }
    kept.lbd = new Set(kept.map((q) => level[q >> 1])).size;
    return [kept, back];
  };
  const thin = () => { // forget half of the learned clauses that tie many levels together
    learned.sort((a, b) => a.lbd - b.lbd || a.length - b.length);
    const keep = [];
    learned.forEach((c, i) => { if (c.lbd <= 2 || i < learned.length / 2 || reason[c[0] >> 1] === c) keep.push(c); else { c.dead = true; note(`d ${c.map(out).join(" ")} 0`); } });
    learned.length = 0; learned.push(...keep);
  };

  let round = 0, room = 100 * luby(0), limit = Math.max(4000, clauses.length / 3);
  for (;;) {
    const clash = propagate();
    if (clash) {
      if (!marks.length) { note("0"); return done("unsat"); }
      conflicts++; room--;
      const [c, back] = learn(clash);
      note(`${c.map(out).join(" ")} 0`);
      undo(back);
      if (c.length === 1) set(c[0], null); else { watch[c[0]].push(c); watch[c[1]].push(c); learned.push(c); set(c[0], c); }
      inc /= 0.95;
      if (conflicts % 256 === 0 && (Date.now() > until || size > most)) return done("unknown");
      continue;
    }
    if (room <= 0) { room = 100 * luby(++round); if (marks.length) undo(0); if (learned.length > limit) { thin(); limit *= 1.1; } continue; }
    let v = 0;
    while (heap.length && value[(v = pop()) << 1]) v = 0;
    if (!v || value[v << 1]) { if (trail.length === vars) return done("sat", Array.from({ length: vars + 1 }, (_, i) => value[i << 1] > 0)); continue; }
    if (random() < 0.01) phase[v] ^= 1;
    if ((trail.length & 1023) === 0 && Date.now() > until) return done("unknown");
    marks.push(trail.length);
    set((v << 1) | phase[v], null);
  }
}
