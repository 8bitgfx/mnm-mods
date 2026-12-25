// Reads progress, losses, metrics and errors out of the text of a log. No clock and no files, so it can be tested.
import { plain } from "./store.mjs";

const NUM = "[-+]?(?:\\d+\\.?\\d*|\\.\\d+)(?:e[-+]?\\d+)?", OTHER = "(?<![a-z_/])(?<!\\b(?:eval|evaluation|val|valid|validation|test)\\s+)";
const EPOCH = new RegExp(`${OTHER}epoch["']?\\s*[:=#]?\\s*\\[?\\s*(\\d+(?:\\.\\d+)?)(?:\\s*(?:/|of)\\s*(\\d+))?`, "i");
const STEP = new RegExp(`${OTHER}(?:global[_ ]?|train(?:ing)?[_ /]?)?(?:step|iter|iteration)["']?\\s*[:=#]?\\s*\\[?\\s*(\\d+)(?![\\d.]*\\d|\\s*(?:s|ms|it)\\b)(?:\\s*(?:/|of)\\s*(\\d+))?`, "i");
const TOTAL = /["']?\b(?:total|max)_steps["']?\s*[:=]\s*(\d+)/i;
const VALUE = `(\\s*[:=]\\s*|\\s+)(?:tensor\\()?["']?([-+]?(?:nan|inf(?:inity)?)\\b|${NUM})`;
const LOSS = new RegExp(`${OTHER}(?:(?:train(?:ing)?|avg|average|mean|total)[_ /]?)?loss["']?${VALUE}`, "i");
const VAL = new RegExp(`(?<![a-z])(?:eval(?:uation)?|val(?:id(?:ation)?)?|test)[_ /-]?loss["']?${VALUE}`, "i");
const BAR = /^(.*?)\d+%\|[^|]*\|\s*(\d+)\/(\d+)\s*\[/; // tqdm
const KERAS = /^\s*(\d+)\/(\d+)\s+[[━]/, SHARE = /\[\s*(\d+)\/\s*(\d+)\s*\(\s*\d+(?:\.\d+)?%\)\]/; // "450/1000 [====>", "[640/60000 (1%)]"
const SIDE = /\b(?:eval\w*|valid\w*|val|test\w*|predict\w*|sampl\w*|download\w*|load\w*|fetch\w*|map|filter|token\w*|sav\w*|generat\w*|cach\w*)\b/i; // bars that aren't the training
const TRACE = /\bTraceback \(most recent call last\):/, MEMORY = /CUDA out of memory|\b(?:cuda\.)?OutOfMemoryError\b/;
const END = /\b(?:training|job|run|fine-?tuning) (?:is |was |has )?(?:now )?(?:complete|completed|finished|done)\b/i, DONE = /^\W*(?:all )?(?:done|finished|completed?)\W*$/i;

const number = (text) => (/nan/i.test(text) ? NaN : /inf/i.test(text) ? (text.startsWith("-") ? -Infinity : Infinity) : Number(text));
const linesOf = (text) => text.replace(/\0/g, "").replace(/\x1b\[[\d;?]*[A-Za-z]/g, "").split(/[\r\n]+/); // \0: PowerShell writes UTF-16

/** Reads the end of a log. `cut`: it doesn't start at the start of the file. `done`: nobody writes to it any more, so its last line is whole. */
export function parse(text, { cut = false, total = null, done = false } = {}) {
  const raw = linesOf(text);
  if (cut && raw.length > 1) raw.shift();
  if (!done && raw.length > 1 && !/[\]}]\s*$/.test(raw.at(-1))) raw.pop(); // maybe half a line; a finished one leaves "" here
  const lines = raw.filter((l) => l.trim()).map((l) => l.slice(0, 2000));
  const steps = [], losses = [], marks = [], curve = [], vals = [];
  let epoch = null, trouble = null, end = null, x = null;
  lines.forEach((line, at) => {
    const bar = BAR.exec(line), side = bar && SIDE.test(bar[1]);
    if (side) return;
    const e = EPOCH.exec(line), l = LOSS.exec(line), w = VAL.exec(line);
    const own = bar && /\bepochs?\W*$/i.test(bar[1]); // the bar counts epochs
    const s = own ? null : bar ? [0, bar[2], bar[3]] : STEP.exec(line) ?? KERAS.exec(line) ?? SHARE.exec(line);
    if (own) epoch = { n: Number(bar[2]), total: Number(bar[3]), at };
    else if (e) epoch = { n: Number(e[1]), total: e[2] ? Number(e[2]) : null, at };
    if (s) steps.push({ n: Number(s[1]), total: Number(s[2] ?? TOTAL.exec(line)?.[1] ?? 0) || null, at });
    if (own || e || s) x = { e: epoch?.n ?? null, s: s ? Number(s[1]) : null };
    // "loss nan" in a sentence is no number that was measured.
    const measured = (m) => m && (Number.isFinite(number(m[2])) || /[:=]/.test(m[1]) || s || e);
    if (measured(l)) { losses.push(number(l[2])); curve.push({ ...x, y: number(l[2]) }); }
    if (measured(w)) vals.push({ ...x, y: number(w[2]) });
    if (own || e || s) marks.push({ at, key: `${own ? bar[2] : e?.[1]}/${s?.[1]}` });
    if (TRACE.test(line)) trouble = { kind: "crash", at };
    else if (MEMORY.test(line)) trouble = { kind: "memory", at };
    else if ((END.test(line) && !e) || (DONE.test(line) && marks.length)) end = at;
  });
  // The training is the biggest count: a bar over a small test set in between is not.
  const alone = Math.max(0, ...steps.filter((s) => !s.total).map((s) => s.n)), right = steps.filter((s) => s.total === total);
  const counts = steps.filter((s) => !s.total || s.total >= alone), most = Math.max(0, ...counts.map((s) => s.total ?? 0)) || null;
  const mine = total && right.length ? right : total && steps.some((s) => !s.total) ? steps.filter((s) => !s.total) : counts.filter((s) => s.total === most);
  const step = mine.at(-1) ?? null, before = mine.findLast((s) => s.n < step.n);
  return {
    epoch, losses, curve, vals, end: end !== null && end >= (marks.at(-1)?.at ?? 0), last: plain(lines.at(-1), 160), error: trouble ? errorOf(lines.slice(Math.max(0, trouble.at - 40))) : null,
    step: step && { n: step.n, total: step.total, sure: !total || !step.total || step.total === total, gap: before ? step.n - before.n : 0, inEpoch: epoch !== null && epoch.total === null && epoch.at === step.at && !!step.total },
    // `after`: how much new progress there was since. A bar prints itself once more when a program crashes.
    trouble: trouble && { ...trouble, after: new Set(marks.filter((m) => m.at > trouble.at && !marks.some((b) => b.at < trouble.at && b.key === m.key)).map((m) => m.key)).size, ended: end !== null && end > trouble.at },
  };
}

const FRAME = /^\s*File "(.+?)", line (\d+)(?:, in (.+))?/, LIBRARY = /site-packages|dist-packages|[\\/]lib[\\/]python\d|<frozen|[\\/]Lib[\\/](?!.*site)|multiprocessing/;
/** The two or three lines of a Python error that matter: where in the user's own code, that line, and the error itself. */
export function errorOf(lines) {
  const from = lines.findLastIndex((l) => TRACE.test(l)), block = from < 0 ? lines : lines.slice(from + 1);
  let frame = null, own = null, error = null;
  for (let i = 0; i < block.length; i++) {
    const f = FRAME.exec(block[i]);
    if (f) {
      const code = block[i + 1] && !FRAME.test(block[i + 1]) && !/^\s*[~^]+\s*$/.test(block[i + 1]) ? plain(block[i + 1], 120) : "";
      frame = { file: f[1].split(/[\\/]/).slice(-2).join("/").slice(0, 80), line: Number(f[2]), code };
      if (!LIBRARY.test(f[1])) own = frame;
    } else if (/^(?:[\w.]+\.)?(?:[A-Z]\w*)?(?:Error|Exception|Interrupt|Exit|Warning|Iteration)\b/.test(block[i].trim()) || (MEMORY.test(block[i]) && !error)) error = plain(block[i], 300);
  }
  const w = own ?? frame;
  return error || w ? { where: w ? `${w.file}, line ${w.line}` : "", code: w?.code ?? "", error: error ?? "" } : null;
}

const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
/** Every value of one metric that a log prints as "name: 0.9", "name=0.9" or JSON. */
export function valuesOf(text, metric) {
  const m = new RegExp(`(?<![\\w/])${escape(metric)}["']?\\s*[:=]\\s*(?:tensor\\()?["']?([-+]?(?:nan|inf(?:inity)?)\\b|${NUM})\\s*(%?)`, "gi");
  return linesOf(text).flatMap((l) => [...l.slice(0, 4000).matchAll(m)].map((x) => number(x[1])));
}
