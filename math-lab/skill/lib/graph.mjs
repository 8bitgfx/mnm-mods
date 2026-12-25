// The proof map: what each lemma may call itself, and what that means for everything that rests on it. No clock and no files, so it can be tested.
/** From weak to strong. A claim is never stronger than the weakest thing it needs. */
export const RANK = { broken: 0, open: 1, assumed: 2, tested: 3, argued: 4, proved: 5 };
export const STATES = Object.keys(RANK);
/** What evidence of a given strength can carry at most. */
export const CARRIES = { proof: "proved", argument: "argued", test: "tested" };

export const okName = (id) => /^[A-Za-z][A-Za-z0-9_.-]{0,29}$/.test(id ?? "") && !/^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/i.test(id);

/** Every id that `id` needs, directly or not. */
export function under(map, id, seen = new Set()) {
  for (const n of map[id]?.needs ?? []) if (map[n] && !seen.has(n)) { seen.add(n); under(map, n, seen); }
  return seen;
}
export const over = (map, id) => Object.keys(map).filter((k) => k !== id && under(map, k).has(id));

/** The circle that a new need would close, or null. */
export function circle(map, from, to) {
  if (from === to) return [from, from];
  const walk = (id, way) => { if (id === from) return way; for (const n of map[id]?.needs ?? []) if (map[n] && !way.includes(n)) { const w = walk(n, [...way, n]); if (w) return w; } return null; };
  const w = walk(to, [to]);
  return w && [from, ...w];
}

/** Needs that got a new wording since this lemma was settled: its proof was about the old one. */
export const outdated = (map, id) => (map[id].needs ?? []).filter((n) => map[id].on?.[n] && map[n]?.hash && map[id].on[n] !== map[n].hash);

/**
 * What each lemma really is, given what it needs. `own`: what it says itself. `real`: after looking at its needs.
 * `because`: the ids that hold it down. A lemma that rests on a broken one is open again, not broken: only its proof fell.
 */
export function settle(map) {
  const out = {};
  const go = (id, way) => {
    if (out[id]) return out[id];
    const l = map[id], own = RANK[l?.state] === undefined ? "open" : l.state;
    if (!l) return { own: "open", real: "open", because: [id], assumes: [] };
    if (way.includes(id)) return { own, real: "open", because: [id], assumes: [], circle: true }; // a file changed by hand can hold a circle
    let real = own, because = [], assumes = own === "assumed" ? [id] : [], circled = false;
    const old = outdated(map, id);
    if (old.length && RANK[own] > RANK.assumed) { real = "open"; because = old; }
    if (own !== "broken") for (const n of l.needs ?? []) {
      const m = go(n, [...way, id]), worth = m.real === "broken" ? "open" : m.real;
      circled ||= !!m.circle;
      assumes = [...new Set([...assumes, ...m.assumes])];
      if (RANK[worth] < RANK[real]) { real = worth; because = []; }
      if (RANK[worth] === RANK[real] && RANK[worth] < RANK[own]) because.push(n);
    }
    const r = { own, real, because, assumes, ...(circled ? { circle: true } : {}) };
    if (!circled) out[id] = r;
    return way.length ? r : (out[id] = r);
  };
  for (const id of Object.keys(map)) go(id, []);
  return out;
}

/** Proofs that lost a lemma under them: they call themselves settled, and something broken is below. */
export const fallen = (map) => Object.keys(map).filter((id) => RANK[map[id].state] > RANK.assumed).map((id) => ({ id, broken: [...under(map, id)].filter((n) => map[n].state === "broken") })).filter((x) => x.broken.length);

/** Things a proof rests on that nobody wrote into the map. */
export function unstated(map) {
  const out = [];
  for (const [id, l] of Object.entries(map)) {
    if (l.state === "open" || l.state === "broken") continue;
    if (l.state === "assumed" && !l.stated?.length && over(map, id).some((k) => RANK[map[k].state] > RANK.assumed)) out.push({ id, what: `${id} is only assumed, and nobody said so with the claim` });
    for (const a of l.assumes ?? []) if (!(l.stated ?? []).some((s) => s.what === a)) out.push({ id, what: a });
    const below = under(map, id);
    for (const other of Object.keys(map)) {
      if (other === id || below.has(other) || other.length < 2) continue;
      if (new RegExp(`(^|[^\\w.-])${other.replace(/[.\\-]/g, "\\$&")}(?![\\w-])`).test(l.why ?? "")) out.push({ id, what: `its argument uses ${other}, which it doesn't list as needed` });
    }
    for (const n of l.needs ?? []) if (!map[n]) out.push({ id, what: `it needs ${n}, which isn't in the map` });
  }
  return out;
}

/**
 * Which lemma to work on. Only those that are weak in themselves count, and first those whose own needs are done.
 * The gain is measured: how many claims get stronger when this one alone is proved.
 */
export function next(map, goal) {
  const at = settle(map), lift = (m) => { const s = settle(m); return Object.keys(m).reduce((n, id) => n + (RANK[s[id].real] - RANK[at[id].real]), 0); };
  const serves = goal && map[goal] ? under(map, goal).add(goal) : new Set(Object.keys(map));
  return Object.keys(map).filter((id) => serves.has(id) && RANK[map[id].state] < RANK.argued).map((id) => {
    const l = map[id], ready = (l.needs ?? []).every((n) => RANK[at[n]?.real ?? "open"] >= RANK.argued), above = over(map, id).filter((k) => serves.has(k));
    const gain = lift({ ...map, [id]: { ...l, state: "proved" } });
    // With this one still open nothing else can make the goal more than open.
    const alone = goal && goal !== id && RANK[at[id].real] <= RANK[at[goal].real === "broken" ? "open" : at[goal].real] && [...serves].filter((k) => k !== goal && RANK[at[k].own] <= RANK[at[id].own] && RANK[at[k].own] < RANK.argued).length === 1;
    return { id, state: l.state, goal: id === goal, ready, above: above.length, gain, alone, score: (l.state === "broken" && above.length ? 1000 : 0) + (ready ? 100 : 0) + gain * 5 + above.length * 3 + (5 - RANK[l.state]) + (alone ? 50 : 0) };
  }).filter((x) => x.id !== goal || x.ready).sort((a, b) => b.score - a.score || (a.id < b.id ? -1 : 1));
}
export function why(n) {
  if (n.state === "broken") return `it is broken and ${n.above} other${n.above === 1 ? "" : "s"} rest${n.above === 1 ? "s" : ""} on it: repair it or find a way around`;
  if (n.goal) return n.state === "open" ? "all it needs is settled: write down how the claim follows from it" : "the claim itself is weaker than what it rests on: give the argument that joins its lemmas";
  const does = { open: "nothing backs it yet", assumed: "it is only assumed", tested: "it is only tested" }[n.state];
  return `${does}, ${n.above ? `${n.above} other${n.above === 1 ? " rests" : "s rest"} on it` : "nothing rests on it"}${n.alone ? ", and it is the last weak spot under the goal" : ""}${n.ready ? "" : ", but what it needs isn't settled either"}`;
}
