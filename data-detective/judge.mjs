// What the records say together: which data is well, which findings stand, which tries held up. No clock and no files of its own, so it can be tested.
const HOUR = 3600000, RANK = { bad: 0, warn: 1, ok: 2 }, TRUST = { strong: 0, fair: 1, weak: 2, "not supported": 3 };
const SHOW = { datasets: 24, findings: 30, alerts: 8 };
const base = (p) => plain(String(p ?? "").split(/[\\/]/).at(-1), 50);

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

/** One of five words for how sure a finding is. `turned down` by the user's agent counts as fallen apart. */
export function stamp(f, stale) {
  if (f.rejected) return "Fell apart";
  if (stale) return stale === "differs" ? "Fell apart" : "Data changed since";
  if (f.state === "association only" || list(f.why).some((w) => /a link and not a cause/.test(w))) return "Association only";
  return { strong: "Holds up", fair: "Holds up", weak: "Shaky" }[f.trust] ?? "Fell apart";
}
const FIRST = ["Data changed since", "Holds up", "Association only", "Shaky", "Fell apart"];

/** The way back from a file: what it was cleaned from, and what that took out. */
function origin(sha, lineage, stats) {
  const l = lineage.filter((x) => sha && x.output?.sha256 === sha).sort((a, b) => (finite(b.at) ?? 0) - (finite(a.at) ?? 0))[0];
  if (!l) return null;
  return { file: base(list(l.inputs)[0]?.path), steps: list(l.steps).length, in: finite(l.rows_in), out: finite(l.rows_out), old: list(l.inputs).some((i) => stats[i.path] && !same(stats[i.path], i)) };
}
/** The x-ray made by skill/lib/film.py. */
const film = (d) => list(d.columns).slice(0, 40).filter((c) => typeof c?.name === "string").map((c) => ({ name: plain(c.name, 40), ...(c.level in RANK && { level: c.level }), ...Object.fromEntries(["empty", "wrong", "twice"].filter((k) => /^\d{1,16}$/.test(c[k])).map((k) => [k, c[k]])) }));

export function view({ datasets = [], findings = [], ledger = [], checks = [], lineage = [], stats = {}, now }) {
  const alerts = [], tell = (level, text) => alerts.push({ level, text: plain(text, 190) }), ago = (t) => Math.max(0, Math.round((now - (finite(t) ?? now)) / 60000));
  const issue = (i) => ({ level: i.level, code: plain(i.code, 30), column: i.column ? plain(i.column, 40) : null, text: plain(i.text, 190) });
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
      id: d.id, name, level: ["ok", "warn", "bad"].includes(d.level) ? d.level : "warn", state, looked: ago(d.looked), issues: list(d.issues).slice(0, 12).map(issue), tables: list(d.tables).length, rows: finite(list(d.tables)[0]?.rows), cols: finite(list(d.tables)[0]?.cols), columns: film(d), from: origin(d.sha256, lineage, stats), cleaned: base(lineage.find((l) => d.sha256 && list(l.inputs).some((i) => i.sha256 === d.sha256))?.output?.path) || null,
      contract: check ? { level: current ? check.level : "old", breaches: broken.slice(0, 6).map(issue), checked: ago(check.at) } : null,
    };
  });
  const found = findings.map((f) => {
    const moved = list(f.inputs).filter((i) => !same(stats[i.path], i)), stale = moved.length ? (moved.every((i) => stats[i.path] && !stats[i.path].gone) ? "changed" : "gone") : f.rederived?.ok === false ? "differs" : null;
    if (stale && !f.rejected) tell("warn", stale === "differs" ? `A number doesn't come out again: ${plain(f.say, 100)}` : `The data behind a finding ${stale === "gone" ? "is gone" : "changed"}: ${plain(f.say, 100)}`);
    const trust = f.trust in TRUST ? f.trust : "not supported";
    return { id: plain(f.id, 12), say: plain(f.say, 260), trust, stamp: stamp(f, stale), why: list(f.why).slice(0, 4).map((w) => plain(w, 120)), value: typeof f.value === "string" ? plain(f.value, 40) : finite(f.value), low: finite(f.low), high: finite(f.high), show: plain(f.show, 8), kind: plain(f.kind, 12), rejected: !!f.rejected, stale, age: ago(f.at), stands: !stale && !f.rejected && TRUST[trust] < 2, unit: plain(f.unit, 12), moved: moved.slice(0, 2).map((i) => base(i.path)), files: list(f.inputs).slice(0, 3).map((i) => base(i.path)), from: list(f.inputs).map((i) => origin(i.sha256, lineage, stats)).find(Boolean) ?? null };
  });
  const tried = tries(ledger);
  for (const l of lineage) if (list(l.inputs).some((i) => stats[i.path] && !same(stats[i.path], i))) tell("warn", `${base(l.output?.path)} was cleaned from an older ${base(list(l.inputs)[0]?.path)}: run the recipe again`);
  alerts.sort((a, b) => RANK[a.level] - RANK[b.level]);
  const stand = found.filter((f) => f.stands).length, held = tried.filter((t) => t.state === "held").length;
  return {
    counts: { datasets: data.length, findings: found.length, stand, again: found.filter((f) => f.stale && !f.rejected).length, tried: tried.length, held, raw: tried.filter((t) => t.p < 0.05).length },
    alerts: alerts.slice(0, SHOW.alerts), more: Math.max(0, alerts.length - SHOW.alerts), level: alerts[0]?.level ?? "ok",
    datasets: data.sort((a, b) => trouble(a) - trouble(b) || RANK[a.level] - RANK[b.level] || a.looked - b.looked).slice(0, SHOW.datasets),
    findings: found.sort((a, b) => FIRST.indexOf(a.stamp) - FIRST.indexOf(b.stamp) || TRUST[a.trust] - TRUST[b.trust] || a.age - b.age).slice(0, SHOW.findings),
  };
}
/** Files that somebody has to do something about come first, then sick ones. */
const trouble = (d) => (d.contract?.breaches.length ? 0 : d.state !== "same" || d.from?.old ? 1 : d.level === "ok" ? 4 : d.cleaned ? 3 : 2);

/** MnM takes 50 KB. The lists are sorted, so what is cut is what matters least. */
function fit(data) {
  const size = () => new TextEncoder().encode(JSON.stringify(data)).length;
  for (let round = 0; round < 12 && size() > 45000; round++) for (const k of ["datasets", "findings"]) if (size() > 45000) data[k] = data[k].slice(0, Math.max(3, Math.ceil(data[k].length * 0.75)));
  return data;
}

/** The status MnM shows. `data` is null as long as nothing was looked at. */
export function report(v) {
  const c = v.counts;
  if (!(c.datasets + c.findings + c.tried)) return { level: "ok", text: "Nothing looked at yet.", data: null };
  const text = v.alerts.length ? `${v.alerts[0].text.replace(/\.$/, "")}.${v.alerts.length + v.more > 1 ? ` ${v.alerts.length + v.more - 1} more.` : ""}`
    : `${many(c.stand, "finding")} ${c.stand === 1 ? "stands" : "stand"}, ${c.held} of ${say(c.tried)} tries held up, ${many(c.datasets, "dataset")} unchanged.`;
  return { level: v.level, text: plain(text, 200), data: fit({ ...v }) };
}
