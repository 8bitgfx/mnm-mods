// The experiment ledger: what was tried, why, what came out and what it cost. Only ever added to, so a failure stays readable and two agents can write at once.
import { compare, interval } from "./stats.mjs";
import { append, at, lines, newId, plain, sha, stop } from "./store.mjs";

const file = () => at("ledger.jsonl");
export const VERDICTS = ["supported", "rejected", "inconclusive", "failed", "open"];
const now = () => Date.now();

/** Folds the lines into experiments, the newest first. Pure. */
export function fold(events) {
  const all = new Map();
  for (const e of events) {
    if (e.t === "exp" && typeof e.id === "string") all.set(e.id, { ...e, runs: [], verdict: "open", looks: {} });
    const x = all.get(e.exp ?? e.id);
    if (!x) continue;
    if (e.t === "run") { const old = e.run ? x.runs.findIndex((r) => r.run === e.run) : -1; if (old >= 0) x.runs[old] = { ...x.runs[old], ...e }; else x.runs.push(e); }
    if (e.t === "set") Object.assign(x, e.values, { changed: e.at });
    if (e.t === "look") x.looks[e.against] = [...new Set([...(x.looks[e.against] ?? []), e.n])];
  }
  return [...all.values()].reverse();
}
export const experiments = () => fold(lines(file()));
export function find(id, all = experiments()) {
  const found = all.filter((x) => x.id === id || x.name === id);
  if (found.length > 1 && !found.some((x) => x.id === id)) stop(`${found.length} experiments are called "${id}". Use one of the ids: ${found.slice(0, 5).map((x) => x.id).join(", ")}`);
  return found.find((x) => x.id === id) ?? found[0] ?? stop(`There is no experiment "${id}". See: exp list`);
}

/** `values`: { name, hypothesis, change, metric, goal, baseline, project, print, tags }. */
export function create(values) {
  const x = { t: "exp", id: newId("e"), at: now() };
  for (const k of ["name", "hypothesis", "change", "metric", "baseline", "project", "print", "tags"]) if (values[k]) x[k] = plain(values[k], ["hypothesis", "change"].includes(k) ? 600 : 160);
  x.goal = values.goal === "min" ? "min" : "max";
  if (Number.isFinite(values.useful)) x.useful = values.useful;
  if (values.variants > 1) x.variants = values.variants;
  append(file(), x);
  return x;
}
/** One training with one seed. value null: it failed, and that stays in the ledger too. */
export const addRun = (exp, r) => append(file(), { t: "run", exp, at: now(), ...r });
export const set = (id, values) => append(file(), { t: "set", id, at: now(), values });
export const look = (id, against, n) => append(file(), { t: "look", id, against, n, at: now() });

/** The same work with another seed belongs to the same experiment: this tells whether it is the same work. */
export const printOf = ({ command, seed, config, code }) => sha(JSON.stringify([command.map((c) => (seed === undefined ? c : c.replace(new RegExp(`(?<![\\d.])${seed}(?![\\d.])`, "g"), "{seed}"))), config ?? "", code ?? ""])).slice(0, 16);

export const good = (x) => x.runs.filter((r) => Number.isFinite(r.value));
export function facts(x) {
  const v = good(x).map((r) => r.value), sum = (k) => x.runs.reduce((n, r) => n + (Number.isFinite(r[k]) ? r[k] : 0), 0);
  return { ...(v.length ? interval(v) : { n: 0, mean: null, sd: null, lo: null, hi: null }), seeds: new Set(good(x).map((r) => r.seed ?? r.run ?? r.at)).size, failed: x.runs.filter((r) => r.failed).length, hours: sum("hours"), usd: sum("usd") };
}

/** Judges `b` against `a` from the ledger. Counts how often they were judged already with other seeds, and how many versions were tried against the same baseline. */
export function against(a, b, { useful, variants, all = experiments() } = {}) {
  if (a.metric && b.metric && a.metric !== b.metric) stop(`They don't have the same metric: ${a.metric} and ${b.metric}`);
  const n = Math.min(good(a).length, good(b).length), seen = b.looks?.[a.id] ?? [], looks = new Set([...seen.filter((x) => x >= 3), ...(n >= 3 ? [n] : [])]).size || 1;
  const tried = variants ?? Math.max(b.variants ?? 1, all.filter((x) => x.baseline === a.id && x.metric === b.metric && good(x).length).length, 1);
  return { ...compare({ a: good(a), b: good(b), goal: b.goal ?? a.goal, useful: useful ?? b.useful ?? a.useful, variants: tried, looks }), seenBefore: seen };
}
/** What the verdict of a comparison means for the hypothesis. */
export const MEANS = { real: "supported", small: "supported", worse: "rejected", noise: "rejected", more: "inconclusive" };

const COMMON = new Set("the a an and or of to in on for with is are be was it its this that than then from by at as if not no use using used more less better improve improves improved will should would could does do did we our try model training train against too help so more very just only".split(" "));
const words = (text) => (String(text).toLowerCase().match(/[a-z][a-z0-9]*|\d+(?:\.\d+)?(?:e-?\d+)?/g) ?? []).filter((w) => !COMMON.has(w)).map((w) => w.replace(/(?:ings?|ed|es|s|e)$/, (end, i) => (i >= 3 ? "" : end)).replace(/([b-df-hj-np-tv-z])\1$/, "$1")); // overfitting, overfits: overfit
const textOf = (x) => [x.name, x.hypothesis, x.change, x.tags].filter(Boolean).join(" ");
/** Earlier experiments about the same thing, by the words they share; rare words count most. It knows no synonyms. */
export function similar(query, all, most = 5) {
  const docs = all.map((x) => new Set(words(textOf(x)))), q = [...new Set(words(query))], df = new Map();
  for (const d of docs) for (const w of d) df.set(w, (df.get(w) ?? 0) + 1);
  // A word that no experiment has says little about which one is like it.
  const weight = (w) => (df.has(w) ? Math.log(1 + docs.length / df.get(w)) : 1.2), whole = q.reduce((n, w) => n + weight(w), 0);
  // One word in common, such as "gradient", is chance.
  const enough = (d) => q.filter((w) => d.has(w)).length >= Math.min(2, q.length - 1 || 1);
  return all.map((x, i) => ({ x, score: whole && enough(docs[i]) ? q.reduce((n, w) => n + (docs[i].has(w) ? weight(w) : 0), 0) / whole : 0 })).filter((s) => s.score >= 0.3).sort((a, b) => b.score - a.score).slice(0, most);
}

/** The best first, for each project and metric. */
export function board(all, { metric, project } = {}) {
  const rows = all.filter((x) => (!metric || x.metric === metric) && (!project || x.project === project)).map((x) => ({ x, ...facts(x) }));
  return rows.sort((p, q) => String(p.x.metric).localeCompare(String(q.x.metric)) || (p.mean === null) - (q.mean === null) || (p.x.goal === "min" ? p.mean - q.mean : q.mean - p.mean));
}
