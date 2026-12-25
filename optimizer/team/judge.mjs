// What a piece of evidence is worth. No files and no clock, so it can be tested.
// This stops mistakes: a plan that is out of date, a failed check, "optimal" without a limit. Somebody who wants to cheat can still make up evidence.
import crypto from "node:crypto";

export const sha = (bytes) => crypto.createHash("sha256").update(Buffer.from(bytes).toString("latin1").replaceAll("\r\n", "\n"), "latin1").digest("hex");
export const plain = (text, most = 160) => String(text ?? "").replace(/[\p{Cc}\p{Cf}\u2028\u2029\s]+/gu, " ").trim().slice(0, most);

/** Is the last line still the hash of the rest? */
export function sealed(text) {
  const t = text.replaceAll("\r\n", "\n").trimEnd(), m = /"seal": "([0-9a-f]{64})"\n\}$/.exec(t);
  return !!m && crypto.createHash("sha256").update(`${t.slice(0, m.index)}"seal": ""\n}`, "utf8").digest("hex") === m[1];
}

/**
 * `text`: the evidence file. `hashes`: path -> the hash of that file now, or null when it is gone.
 * `again`: what the independent checker says when it is run now, { verdict, problems, value }, or null when it couldn't run.
 * Returns { level, text }: `bad` blocks, and the text says what to do.
 */
export function judge({ file, text, hashes, again = null }) {
  let e;
  try { e = JSON.parse(text); } catch { return { level: "bad", text: `${file} can't be read. Make it again with solve --evidence.` }; }
  if (e?.tool !== "optimizer" || typeof e.name !== "string") return { level: "bad", text: `${file} isn't evidence of the optimizer. Remove it, or make it with solve --evidence.` };
  const name = plain(e.name, 50), bad = (why) => ({ level: "bad", text: `${name}: ${why}` });
  if (!sealed(text)) return bad("the evidence was changed after it was made. Run the solve again with --evidence.");
  if (e.rejected) return { level: "ok", text: `${name}: rejected, so it doesn't count` };
  for (const f of [...(e.inputs ?? []), e.input, e.plan].filter(Boolean)) {
    if (f.outside) continue;
    const now = hashes[f.path];
    if (!now) return bad(`${plain(f.path, 80)} is gone. Put it back, or solve again with --evidence.`);
    if (now !== f.sha256) return bad(`${plain(f.path, 80)} changed since, so the answer is out of date. Solve again with --evidence.`);
  }
  const c = e.check ?? {}, near = (a, b) => Math.abs(a - b) <= 2e-6 * Math.max(1, Math.abs(a));
  if (c.verdict === "fail" || e.verdict !== "pass") return bad(`the plan failed its check${c.problems?.length ? ` (${plain(c.problems[0], 90)})` : ""}. Fix the model or the plan, or mark it with reject.`);
  if (c.tiny && c.tiny.agreed < c.tiny.cases) return bad("the model gives a wrong best on a tiny case. Fix the model.");
  if (e.claim === "infeasible") return { level: "ok", text: `${name}: proven that no plan keeps every rule` };
  if (!e.plan || typeof e.value !== "number") return bad("there is no plan in it. Give the solve more time.");
  if (e.claim === "optimal" && (typeof e.bound !== "number" || !near(e.value, e.bound))) return bad("it says optimal, and no proven limit meets the value. Say \"best found\" with the limit, or solve on.");
  if (typeof e.bound === "number" && (e.up ? e.value > e.bound : e.value < e.bound) && !near(e.value, e.bound)) return bad("its value is better than its own proven limit, so one of them is wrong. Solve again.");
  if (!c.independent || c.verdict !== "pass") return bad("only the arithmetic was checked, not whether the model is right. Write a checker and give it with --checker.");
  if (again?.verdict === "fail") return bad(`the independent check fails now: ${plain(again.problems?.[0], 110)}. Fix the model or the plan.`);
  if (again && again.verdict !== "pass") return bad(`the independent check can't read it now: ${plain(again.problems?.[0], 110)}. Solve again with --evidence.`);
  const state = e.claim === "optimal" ? "proven best" : typeof e.gap === "number" ? `at most ${(100 * e.gap).toPrecision(2)}% better is possible` : "no proven limit";
  const doubts = [!c.tiny?.cases && "never tried on a tiny case", (e.inputs ?? []).some((f) => f.outside) && "its input is outside the project, so nobody can see whether it changed", e.claim !== "optimal" && typeof e.bound !== "number" && "don't call it optimal"].filter(Boolean);
  return doubts.length ? { level: "warn", text: `${name}: ${state}; ${doubts.join("; ")}` } : { level: "ok", text: `${name}: ${state}` };
}

/** `again` on an answer: whether the independent checker ran just now. It can't without uv or for a model of one's own, and then nobody should read that it did. */
export function together(all, uses) {
  if (!all.length) return uses ? { level: "warn", text: `${plain(uses, 60)} uses a solver, and there is no evidence of what it found. Use solve --evidence <project>.` } : { level: "ok", text: "Nothing to optimize in here." };
  const bad = all.filter((a) => a.level === "bad"), warn = all.filter((a) => a.level === "warn"), first = bad[0] ?? warn[0], redone = all.filter((a) => a.again).length;
  return { level: first?.level ?? "ok", text: plain(first ? `${first.text}${(bad.length || warn.length) > 1 ? ` And ${(bad.length || warn.length) - 1} more.` : ""}` : `${all.length} ${all.length === 1 ? "answer" : "answers"} checked${redone === all.length ? " again" : `, ${redone} of them run again just now`}: ${all[0].text}`, 200), data: { answers: all.slice(0, 40) } };
}
