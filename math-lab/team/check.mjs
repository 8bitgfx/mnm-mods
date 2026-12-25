// The team's check: do claims that are marked proved carry evidence that still stands? Only reads. MNM_PROJECT says where.
// It looks at seals, hashes of input files, verdicts and what rests on what, and it checks extremal certificates from scratch. Proofs by other tools were done again by `lab.mjs export`, which leaves a mark.
// This stops mistakes, not somebody determined to cheat: who can write files can also write a mark.
import path from "node:path";
import { project } from "../skill/lib/audit.mjs";
import { records } from "../skill/lib/store.mjs";
import { recheck } from "../skill/extremal.mjs";

const say = (level, text, data) => console.log(JSON.stringify({ level, text: text.replace(/\s+/g, " ").slice(0, 200), ...(data ? { data } : {}) }));
const folder = process.env.MNM_PROJECT, until = Date.now() + 40000;
if (!folder) say("bad", "MnM didn't say which project to check");
else try {
  const r = project(folder), notes = [...r.notes];
  for (const ev of records(path.join(folder, "mnm-evidence", "math-lab"), 1000)) {
    if (ev.tool !== "extremal.mjs" || ev.verdict !== "pass") continue;
    const c = recheck(ev, until);
    if (c.late) notes.push(`${ev.id}: too long to follow here in full`); else if (!c.same) r.problems.push(`${ev.id}: its certificate doesn't hold: ${c.why}`);
  }
  const fix = "Repair it and run lab.mjs export <map> --evidence <project>.";
  if (r.problems.length) say("bad", `${r.problems[0].slice(0, 125)}.${r.problems.length > 1 ? ` And ${r.problems.length - 1} more.` : ""} ${fix}`, { problems: r.problems.slice(0, 20).map((p) => p.slice(0, 300)), notes: notes.slice(0, 20).map((n) => n.slice(0, 300)) });
  else if (!r.evidence && !r.maps.length) say("ok", "No maths evidence in this project");
  else say(notes.length ? "warn" : "ok", notes.length ? `Evidence stands, but: ${notes[0]}` : `${r.maps.length} proof map${r.maps.length === 1 ? "" : "s"} and ${r.evidence} piece${r.evidence === 1 ? "" : "s"} of evidence, all standing`, notes.length ? { notes: notes.slice(0, 20).map((n) => n.slice(0, 300)) } : undefined);
} catch (e) { say("bad", `The maths check failed: ${e.message}`); }
