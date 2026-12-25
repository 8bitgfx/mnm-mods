// The same command in several versions of an image, side by side.
import path from "node:path";
import { Trouble } from "./docker.mjs";
import { line, lines } from "./mask.mjs";
import { forget, runLab } from "./lab.mjs";
import { note } from "./store.mjs";

/** "python 3.10-3.14" to image names. Node: only the even ones, which live long. Pure. */
export function versions(what, range, variant = "slim") {
  const image = (v) => `${what}:${v}${variant && variant !== "full" ? `-${variant}` : ""}`;
  return range.split(",").flatMap((r) => {
    const m = /^(\d+)(?:\.(\d+))?-(\d+)(?:\.(\d+))?$/.exec(r.trim());
    if (!m) { if (!/^[\w.-]+$/.test(r.trim())) throw new Trouble("Versions such as 3.10-3.14, or 20,22,24", "", 2); return [image(r.trim())]; }
    if (m[2] !== undefined) { if (m[1] !== m[3] || m[4] === undefined) throw new Trouble("A range stays within one major version: 3.10-3.14", "", 2); return Array.from({ length: Math.max(0, m[4] - m[2] + 1) }, (_, i) => image(`${m[1]}.${Number(m[2]) + i}`)); }
    return Array.from({ length: Math.max(0, m[3] - m[1] + 1) }, (_, i) => Number(m[1]) + i).filter((v) => what !== "node" || v % 2 === 0).map((v) => image(v));
  });
}
/** The line that says why it failed, or the last one. */
const telling = (text, failed) => { const all = lines(text, 60, 160), i = failed ? all.findLastIndex((l) => /\b\w*(error|exception|fatal|not found|failed)\b/i.test(l)) : -1; return [all[i < 0 ? all.length - 1 : i] ?? ""]; };
export async function repro(images, o, say = () => {}) {
  if (images.length < 2 || images.length > 12) throw new Trouble("Give 2 to 12 versions", "repro python 3.10-3.14 -- python -V", 2);
  const table = [], wait = [...images.entries()];
  const work = async () => { for (let next = wait.shift(); next; next = wait.shift()) {
    const [i, image] = next;
    say(`Running in ${line(image, 80)}`);
    try { const r = await runLab({ ...o, image, kind: "repro" }); forget(r.name); table[i] = { image, code: r.code, seconds: Number((r.ms / 1000).toFixed(1)), result: r.late ? "too slow" : r.oom ? "out of memory" : r.code === 0 ? "passed" : r.setup ? "set-up failed" : r.code === 125 ? "could not run" : "failed", last: telling(`${r.stdout}\n${r.stderr}`, r.code) }; }
    catch (e) { table[i] = { image, code: 125, seconds: 0, result: "could not run", last: [line(e.message, 160)] }; }
  } };
  await Promise.all([work(), ...(o.jobs === 1 ? [] : [work()])]);
  const good = table.filter((t) => t.result === "passed"), broken = table.filter((t) => t.result === "could not run"), bad = table.filter((t) => !good.includes(t) && !broken.includes(t)), tags = (l) => l.map((t) => t.image.split(":").at(-1)).join(", ");
  const verdict = good.length === table.length ? `It passes in all ${table.length} versions` : !good.length && !broken.length ? `It fails in all ${table.length} versions, so the version is not the cause` : `It passes in ${good.length} of ${table.length}${bad.length ? `. It fails in ${tags(bad)}` : ""}${broken.length ? `. No answer for ${tags(broken)}` : ""}`;
  note({ what: "repro", command: line(o.command.join(" "), 120), project: o.project ? line(path.basename(o.project), 60) : null, code: good.length === table.length ? 0 : 1, ms: table.reduce((a, t) => a + t.seconds * 1000, 0), table: table.map((t) => ({ image: line(t.image, 60), result: t.result, seconds: t.seconds })) });
  return { ok: good.length === table.length, verdict, data: { table }, evidence: table.map((t) => `${t.image.padEnd(Math.max(...images.map((i) => i.length)))}  ${t.result.padEnd(13)} ${String(t.seconds).padStart(5)} s  ${t.last.at(-1) ?? ""}`), next: broken.length ? "A version that could not run says nothing about the command: see its message" : bad.length && good.length ? "Look at what changed between the last version that passes and the first that fails" : "", exit: broken.length ? 3 : bad.length ? 1 : 0 };
}
