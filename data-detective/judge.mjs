// What the records say together: which data is well, which findings stand, which tries held up. No clock and no files of its own, so it can be tested.
const HOUR = 3600000, RANK = { bad: 0, warn: 1, ok: 2 }, TRUST = { strong: 0, fair: 1, weak: 2, "not supported": 3 };
const SHOW = { datasets: 16, findings: 24, tries: 40, lineage: 10, alerts: 8 }; // keeps real and demo data together far under MnM's 50 KB

export const plain = (text, most) => { const t = String(text ?? "").replace(/[\p{Cc}\p{Cf}\u2028\u2029\s]+/gu, " ").trim(); return t.length <= most ? t : `${t.slice(0, most - 3)}...`; };
const list = (x) => (Array.isArray(x) ? x : []), finite = (x) => (Number.isFinite(x) ? x : null), many = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const say = (n) => n.toLocaleString("en-US");

/** Holm's correction: the chance of even one false alarm in all of them. The same as in skill/lib/stats.py. */
export function holm(p) {
  const order = p.map((_, i) => i).sort((a, b) => p[a] - p[b]), out = [];
  let top = 0;
  order.forEach((at, rank) => { top = Math.max(top, (p.length - rank) * p[at]); out[at] = Math.min(1, top); });
  return out;
}

/** Every different question once, with its p after all tries on the same data. Each earlier look at a growing file counts as a try. */
export function tries(ledger) {
  const families = new Map();
  for (const r of ledger) {
    if (typeof r?.key !== "string" || !Number.isFinite(r.p)) continue;
    const f = families.get(r.family) ?? families.set(r.family, new Map()).get(r.family), q = f.get(r.key) ?? f.set(r.key, { shas: new Set() }).get(r.key);
    q.shas.add(r.sha);
    q.last = r;
  }
  return [...families.values()].flatMap((f) => {
    const all = [...f.values()], more = all.reduce((n, q) => n + q.shas.size - 1, 0), fixed = holm([...all.map((q) => q.last.p), ...Array(more).fill(1)]);
    return all.map(({ last }, i) => {
      const flag = list(last.flags)[0], raw = last.p < 0.05;
      return { question: plain(last.question, 120), p: last.p, fixed: fixed[i], at: finite(last.at) ?? 0, state: flag && raw ? "misleading" : fixed[i] < 0.05 ? "held" : raw ? "chance" : "nothing", of: all.length + more };
    });
  });
}

/** `stat`: what is known of a file now, { gone } or { size, mtime, sha } (sha null when it was not worked out). */
const same = (stat, was) => !!stat && !stat.gone && (stat.sha ? stat.sha === was.sha256 : stat.size === was.bytes && (was.mtime === undefined || Math.abs(stat.mtime - was.mtime) <= 1));

export function view({ datasets = [], findings = [], ledger = [], checks = [], lineage = [], stats = {}, now }) {
  const alerts = [], tell = (level, text) => alerts.push({ level, text: plain(text, 190) }), ago = (t) => Math.max(0, Math.round((now - (finite(t) ?? now)) / 60000));
  const data = datasets.filter((d) => typeof d.path === "string").map((d) => {
    const stat = stats[d.path], name = plain(d.name, 60), check = checks.find((c) => c.id === d.id), here = same(stat, d);
    let state = "same";
    if (!stat || stat.gone) { state = "gone"; tell("warn", `${name} is gone or can't be read`); }
    else if (!here) { state = "changed"; }
    const old = d.fresh_hours && stat?.mtime ? (now - stat.mtime) / HOUR : 0;
    if (d.fresh_hours && old > d.fresh_hours) { state = state === "same" ? "stale" : state; tell("warn", `${name} is ${Math.round(old) < 48 ? many(Math.round(old), "hour") : many(Math.round(old / 24), "day")} old, and should be newer than ${many(d.fresh_hours, "hour")}`); }
    const current = check && stat && !stat.gone && same(stat, check), broken = current ? list(check.breaches).filter((b) => b.level !== "note") : [];
    if (broken.length) tell(check.level === "bad" ? "bad" : "warn", `${name} broke its contract: ${broken[0].text}${broken.length > 1 ? ` (and ${broken.length - 1} more)` : ""}`);
    if (state === "changed" && !(current && !broken.length)) tell("warn", `${name} changed since somebody last looked at it`);
    return {
      id: d.id, name, level: ["ok", "warn", "bad"].includes(d.level) ? d.level : "warn", state, looked: ago(d.looked), issues: list(d.issues).slice(0, 5).map((i) => ({ level: i.level, text: plain(i.text, 190) })), tables: list(d.tables).slice(0, 4).map((t) => ({ name: plain(t.name, 40), rows: finite(t.rows), cols: finite(t.cols) })),
      contract: check ? { level: current ? check.level : "old", breaches: broken.slice(0, 4).map((b) => ({ level: b.level, text: plain(b.text, 180) })), drift: list(check.drift).filter((x) => Number.isFinite(x.size)).slice(0, 6).map((x) => ({ column: plain(x.column, 30), size: x.size })), checked: ago(check.at) } : null,
    };
  });
  const found = findings.map((f) => {
    const moved = list(f.inputs).filter((i) => !same(stats[i.path], i)), stale = moved.length ? (moved.every((i) => stats[i.path] && !stats[i.path].gone) ? "changed" : "gone") : f.rederived?.ok === false ? "differs" : null;
    if (stale && !f.rejected) tell("warn", stale === "differs" ? `A number doesn't come out again: ${plain(f.say, 100)}` : `The data behind a finding ${stale === "gone" ? "is gone" : "changed"}: ${plain(f.say, 100)}`);
    const trust = f.trust in TRUST ? f.trust : "not supported";
    return { id: plain(f.id, 12), say: plain(f.say, 260), trust, why: list(f.why).slice(0, 4).map((w) => plain(w, 90)), value: typeof f.value === "string" ? plain(f.value, 40) : finite(f.value), low: finite(f.low), high: finite(f.high), show: plain(f.show, 8), kind: plain(f.kind, 12), rejected: !!f.rejected, stale, age: ago(f.at), stands: !stale && !f.rejected && TRUST[trust] < 2, data: list(f.inputs).slice(0, 3).map((i) => plain(String(i.path).split(/[\\/]/).at(-1), 40)) };
  });
  const tried = tries(ledger);
  const chain = lineage.map((l) => {
    const out = l.output ?? {}, base = (p) => plain(String(p ?? "").split(/[\\/]/).at(-1), 50);
    return { from: list(l.inputs).map((i) => base(i.path)).slice(0, 4), recipe: base(l.recipe), to: base(out.path), in: finite(l.rows_in), out: finite(l.rows_out), at: finite(l.at) ?? 0, old: list(l.inputs).some((i) => stats[i.path] && !same(stats[i.path], i)), steps: list(l.steps).slice(0, 10).map((s) => ({ do: plain(s.do, 16), dropped: finite(s.dropped) ?? 0, did: plain(s.did, 90) })), findings: findings.filter((f) => list(f.inputs).some((i) => i.sha256 === out.sha256)).slice(0, 4).map((f) => plain(f.say, 110)) };
  });
  for (const l of chain) if (l.old) tell("warn", `${l.to} was cleaned from an older ${l.from[0] ?? "source"}: run the recipe again`);
  alerts.sort((a, b) => RANK[a.level] - RANK[b.level]);
  const stand = found.filter((f) => f.stands).length, held = tried.filter((t) => t.state === "held").length;
  return {
    counts: { datasets: data.length, findings: found.length, stand, again: found.filter((f) => f.stale && !f.rejected).length, tried: tried.length, held, raw: tried.filter((t) => t.p < 0.05).length },
    alerts: alerts.slice(0, SHOW.alerts), more: Math.max(0, alerts.length - SHOW.alerts), level: alerts[0]?.level ?? "ok",
    datasets: data.sort((a, b) => RANK[a.contract?.level] - RANK[b.contract?.level] || RANK[a.level] - RANK[b.level] || a.looked - b.looked).slice(0, SHOW.datasets),
    findings: found.sort((a, b) => a.rejected - b.rejected || TRUST[a.trust] - TRUST[b.trust] || a.age - b.age).slice(0, SHOW.findings),
    tries: tried.sort((a, b) => a.p - b.p).slice(0, SHOW.tries).map(({ at, ...t }) => t), lineage: chain.sort((a, b) => b.at - a.at).slice(0, SHOW.lineage).map(({ at, ...l }) => l),
  };
}

/** MnM takes 50 KB. The lists are sorted, so what is cut is what matters least. */
function fit(data) {
  const size = () => new TextEncoder().encode(JSON.stringify(data)).length;
  for (let round = 0; round < 8 && size() > 45000; round++) for (const v of [data.demo, data.real]) if (v && size() > 45000) for (const k of ["lineage", "tries", "datasets", "findings"]) v[k] = v[k].slice(0, Math.ceil(v[k].length * 0.6));
  return data;
}
const filled = (v) => !!v && v.counts.datasets + v.counts.findings + v.counts.tried > 0;

/** One status out of the user's own records and the demo's. The demo never sets the alarm off. */
export function together(real, demo) {
  if (!filled(real)) return { level: "ok", text: filled(demo) ? "Only the demo is loaded." : "Nothing looked at yet.", data: fit({ real: null, demo: filled(demo) ? { ...demo } : null }) };
  const c = real.counts, text = real.alerts.length ? `${real.alerts[0].text.replace(/\.$/, "")}.${real.alerts.length + real.more > 1 ? ` ${real.alerts.length + real.more - 1} more.` : ""}`
    : `${many(c.stand, "finding")} ${c.stand === 1 ? "stands" : "stand"}, ${c.held} of ${say(c.tried)} tries held up, ${many(c.datasets, "dataset")} unchanged.`;
  return { level: real.level, text: plain(text, 200), data: fit({ real: { ...real }, demo: filled(demo) ? { ...demo } : null }) };
}
