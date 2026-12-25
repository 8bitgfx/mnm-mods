// What makes a question good enough to be scored later, and what a forecast on it may look like.
export const TYPES = ["yesno", "choice", "number", "date"];
export const LEVELS = [10, 50, 90]; // every forecast of a number or date has these three, so that all are scored the same way
const DAY = 86400000;
/** "2027-01-31" is the end of that day in UTC. A full time is taken as it is. Null when it is no date. */
export function time(text) {
  const t = String(text ?? "").trim();
  if (/^\d{4}-\d\d-\d\d$/.test(t)) { const d = new Date(`${t}T23:59:59.000Z`); return Number.isNaN(+d) || d.toISOString().slice(0, 10) !== t ? null : d.toISOString(); }
  if (!/^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:\d\d)$/.test(t)) return null;
  const d = new Date(t);
  return Number.isNaN(+d) ? null : d.toISOString();
}
/** Dates as days since 1970 at noon, so that a day is one number. */
export const day = (text) => { const m = /^\d{4}-\d\d-\d\d/.exec(String(text)); const t = m && Date.parse(`${m[0]}T12:00:00Z`); return m && !Number.isNaN(t) && new Date(t).toISOString().slice(0, 10) === m[0] ? t / DAY : null; };
export const dayText = (n) => new Date(n * DAY).toISOString().slice(0, 10);

// Words two honest people can read differently. They pass when the rules put a number, a list or a definition on them.
const VAGUE = "significant(?:ly)?|substantial(?:ly)?|major(?! (?:championships?|league|tournaments?))|soon|successful(?:ly)?|success|popular|widely|widespread|better|worse|good|bad|large|small|(?<!how )many|few|big|considerabl[ey]|meaningful(?:ly)?|mostly|improve[ds]?|serious(?:ly)?|strong(?:ly)?|likely|generally|noticeabl[ey]|reasonabl[ey]|important|dominant|mainstream|fail|failure|take off|catch on|enough|(?:remain|stay|be|too|still) (?:high|low)|often|rarely|effective(?:ly)?|affordable|smart(?:er)?|easier|easy|a lot|escalate[sd]?|work out|works out|fit in|go(?:es)? well|well received|happy|satisfied|strong(?:er)?|weak(?:er)?|quickly|slowly|normal|stable|respected|famous|safe|accurate|useful|valuable|ready";
const vague = new RegExp(`\\b(${VAGUE})\\b`, "gi");
const WHEN = /\b(by|before|until|through|during|in|on|within|at the end of|as of|between|after)\b[^?]{0,40}(\b\d{4}\b|\b(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\b|\b(q[1-4]|monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|tomorrow|week|month|year|quarter|days?|hours?)\b)/i;

const CHECKABLE = /\d|\b(pages?|reports?|reported|lists?|listed|announce[sd]?|announcement|publish(?:es|ed)?|release[sd]?|records?|recorded|minutes|vote[sd]?|sign(?:s|ed)|states?|stated|shows?|shown|says|win|wins|won|results?|final|official(?:ly)?|file[sd]?|passes|passed|exits?|command|count|index|price|register(?:ed)?|court|law|percent|above|below|at least|more than|fewer than|less than)\b/i;
const DATE = /\b(20\d\d|(january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2})\b/i;

/** What is missing or unclear in a question, as sentences that say how to repair it. Empty: it can be resolved. */
export function review(q, now) {
  const missing = [], text = (q.text ?? "").trim(), rules = (q.rules ?? "").trim(), close = q.close && Date.parse(q.close), known = q.resolve && Date.parse(q.resolve);
  if (text.length < 15) missing.push("The question itself: one full sentence, at least 15 characters.");
  else if (!text.endsWith("?")) missing.push("The question has to be a question that ends in \"?\", not a statement.");
  if (!TYPES.includes(q.type)) missing.push(`--type: one of ${TYPES.join(", ")}.`);
  if (rules.length < 30) missing.push("--rules: exactly what counts for each answer, so that two strangers would resolve it the same way (at least 30 characters).");
  else if (!CHECKABLE.test(rules)) missing.push("--rules say nothing somebody could look up: a number, a date, or what a page, a file or an official says (\"Yes if the release page lists 5.0\").");
  if ((q.source ?? "").trim().length < 4) missing.push("--source: who or what decides: a page, a file, a command, an institution.");
  if ((q.otherwise ?? "").trim().length < 2) missing.push("--otherwise: what it becomes when the source says nothing, disappears or the thing is cancelled, such as \"no\" or \"void\".");
  if (!close) missing.push("--close: the last day a forecast can be made, as 2027-01-31.");
  else if (close <= now) missing.push("--close is in the past. A forecast has to come before the answer.");
  if (close && known && known < close) missing.push("--resolve (when the answer is known) can't be before --close.");
  if (close && close > now + 50 * 365.25 * DAY) missing.push("--close is more than 50 years away: nobody will resolve it. Take an earlier sign of it.");
  if (text && ![text, rules].some((t) => WHEN.test(t) || DATE.test(t))) missing.push("By when? Put the date in the question or the rules (\"by 31 January 2027\").");
  if (q.type === "choice") {
    const o = q.options ?? [];
    if (o.length < 2 || o.length > 20) missing.push("--options: 2 to 20 answers, separated by |.");
    if (new Set(o.map((x) => x.toLowerCase())).size !== o.length) missing.push("Two of the options are the same.");
    if (!q.exhaustive && !o.some((x) => /^(other|another|none|neither|something else|someone else|any other)/i.test(x))) missing.push("What if it is none of these? Add an option \"Other\", or --exhaustive when one of them has to happen.");
  }
  if (q.type === "number" && !(q.unit ?? "").trim()) missing.push("--unit: what the number counts, such as USD, users, percent.");
  if (q.type === "yesno" && /\band\/or\b/i.test(text)) missing.push("\"and/or\" makes it two questions. Ask them apart, or say in the rules which combination counts.");
  if (!q.wordsOk) {
    const used = [...new Set([...text.matchAll(vague)].map((m) => m[0].toLowerCase()))].filter((w) => !defined(w, rules));
    if (used.length) missing.push(`${used.map((w) => `"${w}"`).join(", ")} can be read in more than one way. Replace it with something to measure, or define it in the rules ("${used[0]}" means ...). When it is part of a name, add --words-ok "<why>".`);
    // Long rules explain themselves, and "soon" in a side remark harms nothing. In a short rule the vague word is the rule.
    const inRules = rules.length > 200 ? [] : [...new Set([...rules.matchAll(vague)].map((m) => m[0].toLowerCase()))].filter((w) => !used.includes(w) && !defined(w, rules));
    if (inRules.length) missing.push(`The rules use ${inRules.map((w) => `"${w}"`).join(", ")} without saying what it means.`);
  }
  return missing;
}
const defined = (word, rules) => new RegExp(`["']?\\b${word}\\b["']?\\s*(means|is defined as|counts as|=|:|\\(|if|when)`, "i").test(rules);

const share = (text) => { const t = String(text).trim(), n = Number(t.replace(/%$/, "")); return t === "" || !Number.isFinite(n) ? null : t.endsWith("%") ? n / 100 : n; };
/** 0.7 or 70%. Not 70: that could be a mistake for 0.7. */
export function chance(text, what = "The probability") {
  const p = share(text);
  if (p === null) throw new Error(`${what} has to be a number such as 0.7 or 70%`);
  if (p > 1 || p < 0) throw new Error(`${what} is ${text}. Write it as 0.7 or 70%`);
  return p;
}
/** What somebody typed as a forecast, checked against the question. Throws a sentence that says what is wrong. */
export function value(q, { p, probs, quantiles }) {
  if (q.type === "yesno") {
    if (p === undefined) throw new Error("A yes/no question takes --p 0.7");
    const x = chance(p);
    if (x < 0.0001 || x > 0.9999) throw new Error("0% and 100% say that nothing could ever change your mind. Use at least 0.01% and at most 99.99%");
    return { p: x };
  }
  const pairs = (text, what) => String(text ?? "").split(q.type === "choice" ? "|" : ",").filter((x) => x.trim()).map((x) => { const at = q.type === "choice" ? x.lastIndexOf("=") : x.search(/[=:]/); if (at < 0) throw new Error(`${what}: "${x.trim().slice(0, 40)}" has no "="`); return [x.slice(0, at).trim(), x.slice(at + 1).trim()]; });
  if (q.type === "choice") {
    if (!probs) throw new Error(`This question takes --probs "${q.options.map((o) => `${o}=0.${Math.floor(10 / q.options.length)}`).join("|")}"`);
    const given = new Map(pairs(probs, "--probs").map(([k, v]) => [k.toLowerCase(), chance(v, k)])), out = {};
    for (const o of q.options) { if (!given.has(o.toLowerCase())) throw new Error(`"${o}" has no probability`); out[o] = given.get(o.toLowerCase()); given.delete(o.toLowerCase()); }
    if (given.size) throw new Error(`"${[...given.keys()][0]}" is not one of the options: ${q.options.join(", ")}`);
    const total = Object.values(out).reduce((s, x) => s + x, 0);
    if (Math.abs(total - 1) > 0.0051) throw new Error(`The probabilities add up to ${(total * 100).toFixed(1)}%, not 100%`);
    if (Object.values(out).some((x) => x < 0.0001)) throw new Error("Give every option at least 0.01%: 0 means it can't happen at all");
    for (const o of q.options) out[o] /= total;
    return { probs: out };
  }
  if (!quantiles) throw new Error(`This question takes --quantiles "${q.type === "date" ? "10=2027-02-01,50=2027-04-01,90=2027-09-01" : "10=120,50=150,90=210"}": the values you think it stays under with 10%, 50% and 90% chance`);
  const got = {};
  for (const [k, v] of pairs(quantiles, "--quantiles")) {
    const level = Number(k.replace(/%$/, "")), x = q.type === "date" ? day(v) : v === "" ? NaN : Number(v);
    if (!(level > 0 && level < 100)) throw new Error(`"${k}" is no percentage between 0 and 100`);
    if (x === null || !Number.isFinite(x)) throw new Error(`"${v}" is no ${q.type === "date" ? "date like 2027-02-01" : "number"}`);
    got[level] = x;
  }
  for (const l of LEVELS) if (!(l in got)) throw new Error(`The ${l}% value is missing. 10, 50 and 90 are always needed`);
  const order = Object.keys(got).map(Number).sort((a, b) => a - b);
  for (let i = 1; i < order.length; i++) if (got[order[i]] < got[order[i - 1]]) throw new Error(`The ${order[i]}% value is below the ${order[i - 1]}% value`);
  if (got[90] === got[10]) throw new Error("The 10% and 90% values are the same: that is no range");
  return { quantiles: got };
}
/** The answer as it is kept: 1 or 0, an option, a number, or a day ("after" when it hadn't happened by the close). */
export function outcome(q, text) {
  const t = String(text ?? "").trim(), low = t.toLowerCase();
  if (low === "void") return "void";
  if (q.type === "yesno") { if (low === "yes") return 1; if (low === "no") return 0; throw new Error("The answer is yes, no or void"); }
  if (q.type === "choice") { const o = q.options.find((x) => x.toLowerCase() === low); if (!o) throw new Error(`The answer is one of: ${q.options.join(", ")}, or void`); return o; }
  if (q.type === "number") { if (t === "" || !Number.isFinite(Number(t))) throw new Error("The answer is a plain number, or void"); return Number(t); }
  if (low === "after") return "after";
  const d = day(t);
  if (d === null) throw new Error("The answer is a date like 2027-02-01, \"after\" when it had not happened by the close date, or void");
  return d;
}
const pct = (p) => { const x = p * 100; return `${x >= 99.95 || (x < 1 && x > 0) || (x > 99 && x < 100) ? Number(x.toFixed(2)) : Number(x.toFixed(1))}%`; };
export const percent = pct;
const show = (q, x) => (q.type === "date" ? dayText(x) : `${Number(x.toPrecision(6))}`);
export function valueText(q, v) {
  if (v.p !== undefined) return pct(v.p);
  if (v.probs) return Object.entries(v.probs).sort((a, b) => b[1] - a[1]).map(([o, p]) => `${o} ${pct(p)}`).join(", ");
  return `${show(q, v.quantiles[50])} (80% range ${show(q, v.quantiles[10])} to ${show(q, v.quantiles[90])})${q.unit ? ` ${q.unit}` : ""}`;
}
export const outcomeText = (q, o) => (o === "void" ? "void" : q.type === "yesno" ? (o ? "yes" : "no") : q.type === "date" ? (o === "after" ? "not by the close" : dayText(o)) : `${o}${q.unit ? ` ${q.unit}` : ""}`);
