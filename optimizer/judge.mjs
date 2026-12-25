// What a saved problem says, for the panel. No clock and no files of its own, so it can be tested.
const MINUTE = 60, HOUR = 60 * MINUTE, DAY = 24 * HOUR;
const SHOWN = 10, ROOM = 46000, SILENT = 90; // a solve writes every 5 s
const KEPT = 7 * DAY; // after that a finished problem leaves the screen; its record stays for the agents

export const plain = (text, most = 160) => String(text ?? "").replace(/[\p{Cc}\p{Cf}\u2028\u2029\s]+/gu, " ").trim().slice(0, most);
const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const list = (v, most) => (Array.isArray(v) ? v.slice(0, most) : []);
const span = (s) => (s < 90 ? `${Math.max(1, Math.round(s))} seconds` : s < 90 * MINUTE ? `${Math.round(s / MINUTE)} minutes` : s < 36 * HOUR ? `${Math.round(s / HOUR)} hours` : `${Math.round(s / DAY)} days`);
export const say = (v) => (v === null ? "none" : Number(v.toPrecision(6)).toLocaleString("en-US", { maximumFractionDigits: 6 }));
export const percent = (g) => (g === 0 ? "0%" : g < 0.001 ? "less than 0.1%" : `${Number((100 * g).toPrecision(2))}%`);

/** One saved record -> { level, text, state, card }. `now` in seconds. */
export function judge(r, now) {
  const name = plain(r.name, 60) || "A problem", value = num(r.value), bound = num(r.bound), gap = num(r.gap), started = num(r.started) ?? now, ended = num(r.ended), beat = num(r.beat) ?? started;
  const ran = Math.max(0, (r.state === "running" ? beat : ended ?? beat) - started), limit = num(r.limit), check = r.check ?? {};
  const history = list(r.history, 200).filter((h) => Array.isArray(h) && num(h[0]) !== null).map((h) => [h[0], num(h[1]), num(h[2])]);
  const close = gap === null ? "" : gap <= 1e-6 ? "" : `at most ${percent(gap)} better is possible`;
  const best = value === null ? "" : `best ${say(value)}`;
  const out = (level, state, text) => ({ level, state, text });
  let s;
  if (r.state === "running" && now - beat > SILENT) s = out("bad", "dead", `it ended without a word ${span(now - beat)} ago${value === null ? "" : "; its best plan so far is kept"}`);
  else if (r.state === "running") {
    const still = ran - (history.at(-1)?.[0] ?? 0);
    if (r.step) s = out("ok", "running", `${best ? `${best}; ` : ""}${plain(r.step, 60)}`);
    else if (value === null && limit && ran > limit / 2 && ran > 30) s = out("warn", "stuck", `no plan yet that keeps every rule, after ${span(ran)}. Ask an agent which rules clash`);
    else if (value !== null && still > Math.max(10 * MINUTE, (limit ?? 0) / 4)) s = out("warn", "stuck", `nothing better for ${span(still)}, ${close || "no limit yet"}. It may be good enough, or need another solver`);
    else s = out("ok", "running", [best || "looking for a first plan", close].filter(Boolean).join(", "));
  } else if (r.state === "failed") s = out("warn", "failed", `it stopped with an error: ${plain(r.error, 110)}`);
  else if (check.verdict === "fail") s = out("bad", "wrong", `don't use this plan, the independent check failed: ${plain(check.problems?.[0], 110)}`);
  else if (r.status === "infeasible") s = out("warn", "impossible", r.conflict?.found && list(r.conflict.rules, 1).length ? `no plan can keep every rule: ${r.conflict.rules.length === 1 ? plain(r.conflict.rules[0], 80) : `${r.conflict.rules.length} rules clash`}` : "no plan can keep every rule");
  else if (r.status === "unbounded") s = out("warn", "endless", "the goal can get better without end, so a limit is missing");
  else if (value === null) s = out("warn", "none", "no plan found in time");
  else if (r.no_goal) s = out("ok", "best", "a plan that keeps every rule");
  else if (r.status === "optimal") s = out("ok", "best", `${say(value)}, proven best`);
  else s = out("ok", "found", `${say(value)}, ${close || "not proven, and no limit is known"}`);
  const tiny = check.tiny ?? {}, passed = check.verdict === "pass";
  const card = {
    id: plain(r.id, 60), name, kind: plain(r.kind, 20), size: plain(String(r.size ?? "").replaceAll("_", " "), 60), level: s.level, state: s.state, text: s.text, value, bound, gap, up: !!r.up, ran, limit, noGoal: !!r.no_goal, ago: ended ? Math.max(0, now - ended) : null, stopped: !!r.stopped,
    goals: Object.entries(r.goals ?? {}).slice(0, 5).map(([k, v]) => [plain(k, 30), num(v)]), solver: plain(r.solver, 60), took: num(r.seconds) ?? ran, notes: list(r.notes, 3).map((n) => plain(n, 160)),
    check: check.verdict ? { ok: passed, level: passed ? "ok" : check.verdict === "fail" ? "bad" : "warn", text: check.verdict === "fail" ? "The independent check failed" : passed ? value === null ? "There is no plan to check, so the model itself was tested" : "Every rule and the value were worked out again from the input, apart from the model" : "Only the arithmetic was checked. Nobody checked that the model is right", problems: list(check.problems, 5).map((p) => plain(p, 180)), cases: num(tiny.cases) ?? 0, agreed: num(tiny.agreed) ?? 0 } : null,
    costly: list(r.costly, 6).map((c) => ({ rule: plain(c.rule, 90), without: num(c.without), endless: !!c.endless, by: num(c.by), looser: num(c.looser), sure: c.sure !== false })).filter((c) => c.endless || c.without > 0),
    levers: list(r.levers, 5).map((l) => ({ what: plain(l.what, 70), value: num(l.value), better: num(l.better), none: l.status === "infeasible", sure: !!l.sure })),
    conflict: r.status === "infeasible" && r.conflict?.found ? { rules: list(r.conflict.short ?? r.conflict.rules, 10).map((x) => plain(x, 140)), more: Math.max(0, ((r.conflict.short ?? r.conflict.rules)?.length ?? 0) - 10), count: r.conflict.rules?.length ?? 0, minimal: !!r.conflict.minimal, why: plain(r.conflict.why, 160), give: list(r.conflict.relax?.give, 6).map((g) => ({ rule: plain(g.rule, 110), by: num(g.by), to: num(g.to) })), proven: !!r.conflict.relax?.proven } : null,
    pareto: r.pareto?.points?.length ? { names: list(r.pareto.names, 3).map((n) => plain(n, 30)), up: list(r.pareto.senses, 3).map((x) => x === "max"), points: list(r.pareto.points, 60).map((p) => list(p, 3).map(num)), knee: num(r.pareto.knee), complete: !!r.pareto.complete, proven: !!r.pareto.proven } : null,
    noise: num(r.noise?.share) === null ? null : { by: num(r.noise.by), share: num(r.noise.share), breaks: plain(r.noise.breaks?.[0]?.[0], 140), safe: r.noise.safe ? { value: num(r.noise.safe.value), share: num(r.noise.safe.share) } : null },
    repair: r.repair?.rows?.length ? { least: num(r.repair.least), of: num(r.repair.of), rows: list(r.repair.rows, 5).map((x) => [num(x[0]), num(x[1]), !!x[2]]) } : null,
    picture: picture(r.picture),
  };
  return { ...s, name, card, fresh: r.state === "running" ? now - beat < DAY : now - (ended ?? started) < DAY, age: r.state === "running" ? now - beat : now - (ended ?? started) };
}

/** A drawing with everything in it checked and cut to size. */
export function picture(p) {
  if (!p || typeof p !== "object") return null;
  const n = (v) => Number((num(v) ?? 0).toPrecision(5)), cut = (v, most) => { const s = plain(v, 200); return s.length > most ? `${s.slice(0, most - 1).trimEnd()}…` : s; }, t = (v) => cut(v, 24), long = (v) => cut(v, 44), a = (v, m) => list(v, m).filter(Array.isArray);
  if (p.type === "routes") return { type: "routes", depot: list(p.depot, 2).map(n), routes: list(p.routes, 24).map((r) => ({ name: t(r?.name), stops: a(r?.stops, 60).map((s) => [t(s[0]), n(s[1]), n(s[2])]) })), skipped: a(p.skipped, 30).map((s) => [t(s[0]), n(s[1]), n(s[2])]) };
  if (p.type === "gantt") return { type: "gantt", rows: list(p.rows, 30).map(long), bars: a(p.bars, 160).map((b) => [long(b[0]), n(b[1]), n(b[2]), long(b[3])]) };
  if (p.type === "roster") return { type: "roster", days: list(p.days, 31).map((d) => plain(d, 8)), shifts: list(p.shifts, 8).map(t), people: a(p.people, 40).map((x) => [long(x[0]), list(x[1], 31).map((s) => (s === null || s === undefined ? null : t(s)))]) };
  if (p.type === "boxes") return { type: "boxes", width: n(p.width), height: n(p.height), boxes: a(p.boxes, 150).map((b) => [t(b[0]), ...b.slice(1, 5).map(n)]) };
  if (p.type === "bins") return { type: "bins", more: Math.max(0, (p.bins?.length ?? 0) - 24), bins: a(p.bins, 24).map((b) => [t(b[0]), n(b[1]), a(b[2], 20).map((i) => [t(i[0]), n(i[1]), n(i[2])])]) };
  if (p.type === "bars") return { type: "bars", unit: t(p.unit), most: num(p.most), bars: a(p.bars, 24).map((b) => [long(b[0]), n(b[1]), n(b[2])]) };
  if (p.type === "links") return { type: "links", links: a(p.links, 60).map((l) => [long(l[0]), long(l[1]), num(l[2])]), off: list(p.off, 12).map(t) };
  if (p.type === "list") return { type: "list", rows: a(p.rows, 24).map((r) => [long(r[0]), plain(typeof r[1] === "number" ? say(r[1]) : r[1], 160)]) };
  return null;
}

/** All of them as one status, what needs somebody first, then what is running, then the newest. */
export function together(records, now) {
  const RANK = { bad: 0, warn: 1, ok: 2 }, turn = (j) => (j.fresh && j.level === "bad" ? 0 : j.card.state === "running" || j.card.state === "stuck" ? 1 : j.fresh && j.level === "warn" ? 2 : 3);
  const every = records.map((r) => ({ ...judge(r, now), at: num(r.started) ?? 0 })), all = every.filter((j) => j.age < KEPT).sort((a, b) => turn(a) - turn(b) || b.at - a.at);
  const loud = all.filter((j) => j.fresh && j.level !== "ok").sort((a, b) => RANK[a.level] - RANK[b.level]), first = loud[0] ?? all[0];
  const text = first ? `${first.name}: ${first.text}.${loud.length > 1 ? ` ${loud.length - 1} more need a look.` : ""}` : "No plans at the moment.";
  const data = { problems: all.slice(0, SHOWN).map((j) => j.card), more: Math.max(0, all.length - SHOWN), old: every.length - all.length, running: all.filter((j) => ["running", "stuck"].includes(j.card.state)).length };
  // The panel gets 50 KB at most: the drawings of the last go first, then their curves.
  for (const key of ["picture", "pareto", "notes"]) for (let i = data.problems.length - 1; i >= 0 && size(data) > ROOM; i--) { if (key === "picture" && data.problems[i].picture) data.problems[i].cut = true; data.problems[i][key] = key === "notes" ? [] : null; }
  while (size(data) > ROOM) { data.problems.pop(); data.more++; }
  return { level: loud[0]?.level ?? "ok", text: plain(text, 200), data };
}
const size = (d) => Buffer.byteLength(JSON.stringify(d));
