// How big and how safe an image is: lint of the Dockerfile, the size of each layer, a real build with its time and size, and before against after.
import fs from "node:fs";
import path from "node:path";
import { bytes, docker, must, rows, Trouble } from "./docker.mjs";
import { lint, realSecret } from "./dockerfile.mjs";
import { writeEvidence } from "./evidence.mjs";
import { scanLayers } from "./layers.mjs";
import { line } from "./mask.mjs";
import { extraLabels, freshName } from "./own.mjs";
import { load, note, save } from "./store.mjs";

const read = (f) => { try { return fs.readFileSync(f, "utf8"); } catch { return null; } };
export function findDockerfile(target, file) {
  const p = path.resolve(target ?? "."), isFile = fs.existsSync(p) && fs.statSync(p).isFile(), dir = isFile ? path.dirname(p) : p, f = file ? path.resolve(file) : isFile ? p : ["Dockerfile", "Containerfile"].map((n) => path.join(dir, n)).find(fs.existsSync);
  if (!f || !fs.existsSync(f)) throw new Trouble(`There is no Dockerfile in ${target}`, "Give the folder, or --file <Dockerfile>", 2);
  return { dir, file: f, ignore: read(`${f}.dockerignore`) ?? read(path.join(dir, ".dockerignore")) };
}
/** What would go to the builder, and the big things in it that no image needs. */
export function context(dir, ignore) {
  const out = (ignore ?? "").split(/\r?\n/).map((l) => l.trim().replace(/^\*\*\/|^\/|\/$/g, "")), waste = [];
  let sum = 0, files = 0;
  const weigh = (d) => { let n = 0; try { for (const k of fs.readdirSync(d, { withFileTypes: true })) { if (++files > 60000) return n; const p = path.join(d, k.name); if (k.isDirectory()) n += weigh(p); else if (k.isFile()) n += fs.statSync(p).size; } } catch { /* not ours to read */ } return n; };
  for (const k of fs.readdirSync(dir, { withFileTypes: true })) { const p = path.join(dir, k.name), n = k.isDirectory() ? weigh(p) : k.isFile() ? fs.statSync(p).size : 0; if (out.includes(k.name)) continue; sum += n; if (/^(\.git|node_modules|\.venv|venv|target|dist|build|coverage|__pycache__|\.next|\.pytest_cache|mnm-notes)$/.test(k.name) && n > 1e6) waste.push({ name: k.name, bytes: n }); }
  return { bytes: sum, waste, files };
}
export async function layersOf(image) {
  const r = await must(["history", "--no-trunc", "--format", "{{json .}}", image]);
  return rows(r.out).map((l) => { const text = String(l.CreatedBy ?? ""), given = [...text.matchAll(/(?:^\|\d+ |\s)([A-Za-z_]\w*)=(\S+)/g)].filter((m) => realSecret(m[1], m[2])).map((m) => m[1]), env = /^(?:ENV|ARG) ([A-Za-z_]\w*)=(.*)/.exec(text); return { bytes: bytes(l.Size), what: line(text.replace(/^(RUN )?\|\d+ (?:[A-Za-z_]\w*=\S* )*/, "$1").replace(/^\/bin\/sh -c (#\(nop\)\s+)?/, "").replace(/^RUN \/bin\/sh -c/, "RUN").replace(/ # buildkit$/, ""), 140), secrets: [...new Set([...given, ...(env && realSecret(env[1], env[2]) ? [env[1]] : [])])] }; });
}
export async function lookAtImage(image, { deep = false } = {}) {
  await must(["image", "inspect", "--format", "{{.Id}}", image]);
  const all = await layersOf(image), total = all.reduce((a, l) => a + l.bytes, 0), user = (await docker(["image", "inspect", "--format", '{{json (index .Config "User")}}', image])).out.trim().replaceAll('"', ""), findings = [];
  const names = [...new Set(all.flatMap((l) => l.secrets))];
  if (names.length) findings.push({ id: "secret", level: "bad", what: `The image's history holds the value of ${names.join(", ")}, for everybody who has the image`, fix: "Build again with RUN --mount=type=secret, and change that secret: it has leaked." });
  if (!user || user === "null" || user === "<no value>" || /^(root|0)(:|$)/.test(user)) findings.push({ id: "root", level: "warn", what: "It runs as root", fix: "End the Dockerfile with a USER other than root." });
  const undone = all.filter((l) => /\brm -rf?\b/.test(l.what) && l.bytes < 1e6 && !/install|add |curl|wget/.test(l.what));
  if (undone.length) findings.push({ id: "rmlayer", level: "warn", what: `"${undone[0].what.slice(0, 80)}" frees nothing: the files stay in the layer below`, fix: "Remove files in the same RUN that made them." });
  let scan = null;
  if (deep) { scan = await scanLayers(image); for (const f of scan.found) findings.push({ id: "secretfile", level: "bad", what: `/${f.name} is in layer ${f.layer}${f.deleted ? ", though a later layer deletes it: it can still be read" : ""}${f.token ? `, with ${f.token} in it` : ""}`, fix: "Keep it out with .dockerignore and RUN --mount=type=secret. If the image was shared, change what is in the file." }); }
  return { image, total, user: user || "root", layers: all, findings, scan };
}
/** Builds for real and measures. The image is removed again unless it gets a name of the user's. */
export async function build(target, { file, tag, evidence, keep, args = [], say = () => {}, timeout = 1500 } = {}) {
  const d = findDockerfile(target, file), name = tag ?? `${freshName("build")}:latest`;
  for (const a of args) if (realSecret(a.split("=")[0], a.split("=").slice(1).join("="))) throw new Trouble("A secret as a build argument stays in the image", "Use RUN --mount=type=secret in the Dockerfile", 2);
  say(`Building ${path.basename(d.file)}`);
  const cmd = ["build", "--progress", "plain", "-f", d.file, "-t", name, ...(tag ? [] : ["--label", "mnm.deck.image=1", ...extraLabels()]), ...args.flatMap((a) => ["--build-arg", a]), d.dir], t0 = Date.now();
  const r = await docker(cmd, { timeout: timeout * 1000, max: 3e5 }), ms = Date.now() - t0;
  if (r.missing || (!r.ok && /docker daemon|error during connect/i.test(r.err))) await must(["version"]);
  const log = `${r.out}\n${r.err}`, cached = (log.match(/^#\d+ CACHED/gm) ?? []).length, steps = new Set([...log.matchAll(/^#(\d+) \[[^\]]*\d+\/\d+\]/gm)].map((m) => m[1])).size;
  const inputs = [d.file, ...[path.join(d.dir, ".dockerignore"), `${d.file}.dockerignore`].filter(fs.existsSync)], key = path.resolve(d.file).toLowerCase(), old = load("builds.json", {})[key] ?? null;
  let look = null;
  if (r.ok) look = await lookAtImage(name);
  if (r.ok && !tag && !keep) await docker(["rmi", name]);
  const now = { bytes: look?.total ?? 0, ms, cached, steps, at: Date.now(), ok: r.ok };
  if (r.ok) { const all = load("builds.json", {}); all[key] = now; save("builds.json", Object.fromEntries(Object.entries(all).sort((a, b) => b[1].at - a[1].at).slice(0, 100))); }
  note({ what: "build", name: line(`${path.basename(d.dir)}/${path.basename(d.file)}`, 80), code: r.ok ? 0 : 1, ms, bytes: now.bytes, before: old?.bytes ?? null });
  const proof = evidence ? writeEvidence(path.resolve(evidence), "build", { verdict: r.ok ? "pass" : "fail", command: `docker build -f ${path.basename(d.file)} .`, size: now.bytes, seconds: Math.round(ms / 100) / 10 }, inputs) : null;
  return { ok: r.ok, name: tag || keep ? name : null, ...now, old, look, proof, late: r.late, log: log.split("\n").filter((l) => /error|failed|not found|^#\d+ [\d.]+ .*(cannot|denied)/i.test(l)).slice(-8).map((l) => line(l)) };
}
export async function compare(before, after) {
  const [a, b] = [await lookAtImage(before), await lookAtImage(after)], less = a.total - b.total;
  return { before: a, after: b, less, percent: a.total ? Math.round((less / a.total) * 100) : 0 };
}
export const report = (file, ignore) => lint(read(file) ?? "", { ignore });
