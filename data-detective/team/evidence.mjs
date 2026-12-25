// Judges the proofs that finding add --evidence left in a project. No files and no clock of its own, so it can be tested.
// This stops mistakes: old data, a changed number, a claim that failed its own test. It does not stop somebody who wants to cheat: they can read here how the seal is made.
import { createHash } from "node:crypto";

const flat = (x) => {
  if (Array.isArray(x)) return x.map(flat);
  if (x && typeof x === "object") return Object.keys(x).sort((a, b) => (a < b ? -1 : 1)).map((k) => [k, flat(x[k])]);
  if (typeof x !== "number") return x;
  return Number.isInteger(x) && Math.abs(x) < 2 ** 53 ? String(x) : x.toExponential(12).replace(/e([+-])(\d)$/, "e$10$2"); // as Python writes it
};
/** The same as seal() in skill/lib/common.py. */
export const seal = (record) => { const { seal: _, ...body } = record; return createHash("sha256").update(JSON.stringify(flat(body))).digest("hex"); };

const plain = (t, most = 90) => { const s = String(t ?? "").replace(/[\p{Cc}\p{Cf}\u2028\u2029\s]+/gu, " ").trim(); return s.length > most ? `${s.slice(0, most - 3)}...` : s; };

/** A proof comes with the project, so it may come from a stranger: opening \\their-server\x would send them this user's Windows sign-in. */
export const afar = (r) => [...(Array.isArray(r?.inputs) ? r.inputs.map((i) => i?.path) : []), ...(Array.isArray(r?.argv) ? r.argv : [])].some((p) => /^(~\/|--[\w-]+=)?[\\/](\?\?)?[\\/]/.test(String(p)));

/** What is wrong with one proof, or null. `hashes`: path as in the record -> sha256 now, null when the file is gone, undefined when nobody could look. */
export function wrong(file, r, hashes) {
  const name = `${plain(r?.say, 70) || file}`;
  if (!r || typeof r !== "object" || typeof r.id !== "string" || !Array.isArray(r.inputs) || !Array.isArray(r.argv) || typeof r.seal !== "string") return `${file} is no proof this tool wrote`;
  if (file !== `${r.id}.json` || seal(r) !== r.seal) return `"${name}": its proof was changed by hand. Make it again with finding add --evidence`;
  if (afar(r)) return `"${name}": its data is on a network share, which isn't opened for a check. Copy it into the project and make the finding again`;
  if (!r.inputs.length) return `"${name}": no data behind it`;
  for (const i of r.inputs) {
    if (hashes[i.path] === null) return `"${name}": ${plain(i.path)} is gone`;
    if (hashes[i.path] !== undefined && hashes[i.path] !== i.sha256) return `"${name}": ${plain(i.path)} changed since. Work it out again`;
  }
  if (!r.rejected && (r.trust === "not supported" || !["strong", "fair", "weak"].includes(r.trust))) return `"${name}": the data doesn't support it. Take it out, or keep it as rejected with --rejected`;
  return null;
}

/** Is the number in a text this value, rounded as it is written there? The same as near() in skill/lib/report.py. */
export function near(written, value) {
  const text = written.replaceAll(",", ""), w = Number(text);
  if (!Number.isFinite(w)) return false;
  const places = text.split(".")[1]?.length ?? 0, digits = text.replace(/\D/g, ""), zeros = places ? 0 : digits.length - digits.replace(/0+$/, "").length;
  return Math.abs(Math.abs(w) - Math.abs(value)) <= 0.5 * 10 ** (places ? -places : zeros) * 1.0001;
}

/** Numbers in a report marked [dd:id] that their proof doesn't give. */
export function tags(name, text, proofs) {
  const out = [];
  for (const m of text.matchAll(/\[dd:([\w-]{1,40})\]/g)) {
    const r = proofs.get(m[1]), before = text.slice(Math.max(0, m.index - 80), m.index).split("\n").at(-1);
    if (!r) { out.push(`${name}: [dd:${m[1]}] has no proof in mnm-evidence`); continue; }
    if (typeof r.value !== "number") continue;
    const numbers = before.match(/\d[\d,]*(?:\.\d+)?/g) ?? [], last = numbers.at(-1);
    if (last && ![r.value, r.value * 100, r.value / 1e3, r.value / 1e6].some((v) => numbers.some((n) => near(n, v)))) out.push(`${name}: ${last} is written before [dd:${r.id}], but the data gives ${Number(r.value.toPrecision(6))}`);
  }
  return out;
}

export function together(faults, { proofs, tagged, again }) {
  if (faults.length) return { level: "bad", text: plain(`${faults.length > 1 ? `${faults.length} numbers don't hold. ` : ""}${faults[0]}`, 200), data: { faults: faults.slice(0, 20).map((f) => plain(f, 300)) } };
  if (!proofs) return { level: "ok", text: "No recorded findings in this project, nothing to check." };
  return { level: "ok", text: `${proofs} finding${proofs === 1 ? "" : "s"} with unchanged data and an intact proof${tagged ? `, ${tagged} tagged number${tagged === 1 ? "" : "s"} in reports fit` : ""}; ${again}.` };
}
