// A throwaway sandbox: a command in a fresh container that can't reach the network, the project (only read) or Docker, with limits, and that ends by itself.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { docker, must, pull, start, Trouble } from "./docker.mjs";
import { line, mask } from "./mask.mjs";
import { extraLabels, freshName, isOwn, labels, mine, remove } from "./own.mjs";
import { at, note } from "./store.mjs";

/** Runs as the first program in the container. The clock is in here, so the sandbox ends on time also when the agent, this tool or Docker's client is gone.
 *  When this script ends, Linux ends everything else in the container. */
const KEEPER = `limit=$1; mode=$2; shift 2
if [ "$mode" = copy ]; then
  mkdir -p /work && (cd /project && tar -cf - $DECK_SKIP .) | (cd /work && tar -xof -) || { echo "Could not copy the project: the image needs tar" >&2; echo "125 0 copy" > /out/.mnm-lab; exit 125; }
fi
[ "$mode" = plain ] || cd /work
unset DECK_SKIP
"$@" &
p=$!
( sleep "$limit"; echo 1 > /out/.mnm-late; kill -TERM $p; sleep 3; kill -KILL $p; sleep 1; kill -KILL $$ ) 2>/dev/null &
t=$!
trap 'kill -TERM $p' TERM INT
wait $p; code=$?
while kill -0 $p 2>/dev/null; do wait $p; code=$?; done
kill $t 2>/dev/null
echo "$code $(grep '^oom_kill ' /sys/fs/cgroup/memory.events 2>/dev/null)" > /out/.mnm-lab
exit $code`;

const HIDE = /^(\.env(\..+)?|\.npmrc|\.pypirc|\.netrc|id_(rsa|dsa|ecdsa|ed25519)|.+\.(pem|key|p12|pfx)|credentials(\.json)?|service-account.*\.json|\.git-credentials)$/i, SHOWN = /\.(example|sample|template|dist)$/i;
/** Files of the project that usually hold secrets. The sandbox gets an empty file in place of each. */
export function secretFiles(root, max = 40) {
  const list = [], walk = (dir, deep) => {
    let kids; try { kids = fs.readdirSync(dir, { withFileTypes: true }); } catch { return; }
    for (const k of kids) {
      if (list.length >= max) return;
      if (k.isDirectory()) { if (deep < 5 && !["node_modules", ".git", ".venv", "venv", "target", "dist"].includes(k.name)) walk(path.join(dir, k.name), deep + 1); }
      else if (k.isFile() && HIDE.test(k.name) && !SHOWN.test(k.name)) list.push(path.relative(root, path.join(dir, k.name)).replaceAll("\\", "/"));
    }
  };
  walk(root, 0);
  return list;
}
export function projectFolder(given) {
  const p = path.resolve(given), real = fs.existsSync(p) ? fs.realpathSync(p) : null;
  if (!real || !fs.statSync(real).isDirectory()) throw new Trouble(`There is no folder ${given}`, "", 2);
  if (real === path.parse(real).root || `${os.homedir()}${path.sep}`.toLowerCase().startsWith(`${real}${path.sep}`.toLowerCase())) throw new Trouble("That folder holds far more than a project, and maybe keys", "Give the folder of the project itself", 2);
  if (process.platform !== "win32" && /^\/(run|var\/run|proc|sys|dev|etc)(\/|$)/.test(real)) throw new Trouble("That folder belongs to the system: Docker's own socket can be in there, and a mount that is only read doesn't close it", "Give the folder of the project itself", 2);
  return real;
}
// The value is a line of CSV, so a comma or quote in a path needs quotes around it.
const field = (f) => (/[",]/.test(f) ? `"${f.replaceAll('"', '""')}"` : f);
const mount = (source, target, ro) => ["--mount", ["type=bind", field(`source=${source}`), field(`target=${target}`), ...(ro ? ["readonly"] : [])].join(",")];

/** What every sandbox gets, whatever is asked. */
export const LOCKED = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--init", "--ulimit", "nofile=4096:4096"];
/** Installing packages changes owners and users (apt, dpkg). The set-up step may do that inside its own container; the real run may not. */
export const SETUP_CAPS = ["CHOWN", "SETUID", "SETGID", "DAC_OVERRIDE", "FOWNER"].flatMap((c) => ["--cap-add", c]);
export function limits({ cpus = 2, memory = "1g", pids = 256 } = {}) {
  if (!(cpus > 0 && cpus <= os.cpus().length)) throw new Trouble("--cpus: more than 0, and not more than this computer has", "", 2);
  if (!/^\d+[mg]$/i.test(memory)) throw new Trouble("--memory: such as 512m or 2g", "", 2);
  if (!(pids >= 5 && pids <= 5000)) throw new Trouble("--pids: from 5 to 5000", "", 2);
  return ["--cpus", String(cpus), "--memory", memory, "--memory-swap", memory, "--pids-limit", String(pids)];
}
export const clock = (text, or, max = 86400) => { if (text === undefined) return or; const m = /^(\d+(?:\.\d+)?)(s|m|h)?$/.exec(String(text)), s = m ? Number(m[1]) * { s: 1, m: 60, h: 3600 }[m[2] ?? "s"] : NaN; if (!(s >= 1 && s <= max)) throw new Trouble(`A time such as 90s, 10m or 1h, at most ${max / 3600} hours`, "", 2); return Math.round(s); };

/** An own network without a way out, on which only the sandbox and the service are. */
async function join(service) {
  const c = (await mine()).find((x) => x.name === service && x.kind === "service");
  if (!c) throw new Trouble(`There is no MnM service called ${service}`, "service list shows them", 2);
  const net = `${c.name}-net`;
  if (!(await docker(["network", "inspect", net])).ok) await must(["network", "create", "--internal", "--label", "mnm.deck=1", "--label", `mnm.deck.for=${c.name}`, ...extraLabels(), net]);
  const r = await docker(["network", "connect", "--alias", "service", net, c.name]);
  if (!r.ok && !/already exists/i.test(r.err)) throw new Trouble(line(r.err));
  return net;
}
/** Names that would change Docker's own program when they stand in its environment: another PATH, another engine. They hold no secrets, so they go in the command line. */
const CLIENT = /^(path|pathext|home|userprofile|homedrive|homepath|systemroot|windir|comspec|temp|tmp|tmpdir|appdata|localappdata|program\w*|\w*_proxy|(ld|dyld|docker|buildx|buildkit|compose|containers|ssl|ssh|xdg|go)_\w*|go(debug|gc|traceback|maxprocs|memlimit))$/i;
/** The arguments of docker run for a sandbox. */
export function plan(name, o) {
  const env = {}, args = ["run", "--rm", "--name", name, "--hostname", "lab", ...labels(name, o.kind ?? "lab", o.seconds + 60, { what: line(o.what ?? o.command.join(" "), 100), ...(o.project ? { project: line(path.basename(o.project), 60) } : {}) }), ...LOCKED, ...(o.setUp ? SETUP_CAPS : []), ...limits(o),
    "--network", o.network ?? "none", "--tmpfs", "/tmp:size=512m,mode=1777", ...mount(o.out, "/out"), "-e", "HOME=/tmp", "-e", "CI=1"];
  if (o.gpus) args.push("--gpus", o.gpus === true ? "all" : o.gpus);
  if (o.user) args.push("--user", o.user);
  if (o.project) {
    args.push(...mount(o.project, "/project", true), "-w", o.copy || o.keep ? "/" : "/project");
    if (!o.withSecrets) for (const f of secretFiles(o.project)) args.push(...mount(o.blank, `/project/${f}`, true));
    if (o.copy) args.push("-e", `DECK_SKIP=${["./.git", ...(o.withModules ? [] : ["./node_modules", "./.venv"])].map((x) => `--exclude=${x}`).join(" ")}`);
  }
  for (const e of o.env ?? []) { const i = e.indexOf("="), k = i < 0 ? e : e.slice(0, i); if (!/^[A-Za-z_]\w*$/.test(k)) throw new Trouble("--env NAME=value, or --env NAME for one that is set here", "", 2); if (i >= 0 && CLIENT.test(k)) { args.push("-e", e); continue; } if (i >= 0) env[k] = e.slice(i + 1); args.push("-e", k); }
  if (o.direct) args.push(o.image, ...o.command);
  else args.push("--entrypoint", "sh", o.image, "-c", KEEPER, "mnm-lab", String(o.seconds), o.project && o.copy ? "copy" : o.keep ? "keep" : "plain", ...o.command);
  return { args, env };
}
/** A second clock on this computer, for images without a shell and for code that ends the first one. */
export function guard(name, seconds) { const me = fileURLToPath(import.meta.url), child = spawn(process.execPath, [me, "guard", name, String(seconds)], { detached: true, stdio: "ignore", windowsHide: true }); child.on("error", () => {}); child.unref(); return child; }

async function prepare(o) {
  const name = freshName(o.kind === "repro" ? "repro" : "lab"), out = path.dirname(at("labs", name, "out", "x")), blank = at("labs", name, "blank");
  fs.writeFileSync(blank, "");
  fs.chmodSync(out, 0o777);
  return { name, out, blank };
}
/** Runs to its end: {name, code, ms, late, oom, stdout, stderr, out}. onText hears the output as it comes. */
export async function runLab(o, onText) {
  await pull(o.image, o.say);
  const place = await prepare(o), { name, out } = place;
  let image = o.image, setup = null;
  if (o.setup) { setup = await prepareImage(o, name, place); if (setup.code) { fs.rmSync(path.dirname(out), { recursive: true, force: true }); return { name, setup: true, ...setup, out: null }; } image = setup.image; }
  const network = o.use ? await join(o.use) : o.net ? "bridge" : "none";
  const { args, env } = plan(name, { ...o, ...place, image, network, copy: o.copy && !setup, keep: o.project && o.copy && !!setup });
  const t0 = Date.now(), child = start(args, { env });
  const second = guard(name, o.seconds + 8);
  let stdout = "", stderr = "", cut = false, stop = null;
  const take = (which) => (d) => { const s = d.toString("utf8"); onText?.(s, which); if (which === "out") stdout += s; else stderr += s; if (stdout.length > 4e5) { stdout = stdout.slice(-2e5); cut = true; } if (stderr.length > 4e5) { stderr = stderr.slice(-2e5); cut = true; } };
  child.stdout.on("data", take("out")); child.stderr.on("data", take("err"));
  const quit = () => { stop = true; docker(["rm", "-f", "-v", name]).then(() => child.kill()); };
  process.once("SIGINT", quit).once("SIGTERM", quit);
  const far = setTimeout(() => { docker(["rm", "-f", "-v", name]); }, (o.seconds + 6) * 1000);
  const code = await new Promise((done) => { child.on("error", () => done(125)); child.on("close", done); });
  second.kill(); // it has nothing left to do
  clearTimeout(far); process.off("SIGINT", quit).off("SIGTERM", quit);
  const ms = Date.now() - t0, tell = (f) => { try { return fs.readFileSync(path.join(out, f), "utf8").trim(); } catch { return ""; } };
  const report = tell(".mnm-lab"), late = !!tell(".mnm-late") || ms > o.seconds * 1000 + 2500;
  // The count stands also when only a child was killed and the command went on.
  const oom = Number(/oom_kill (\d+)/.exec(report)?.[1] ?? 0) > 0 || (!report && code === 137 && !late && !stop);
  if (setup?.image) await docker(["rmi", "-f", setup.image]);
  return { name, code: late ? 124 : code, ms, late, oom, stdout, stderr, cut, out, started: !!report || late || o.direct || code !== 125 };
}
/** Installs what the command needs, with the network on, in a container of its own. What comes out is an image for the real run, which has no network. */
async function prepareImage(o, name, place) {
  const step = freshName("setup"), image = step, { args, env } = plan(step, { ...o, ...place, kind: "lab", setUp: true, network: "bridge", seconds: o.setupSeconds ?? 600, command: ["sh", "-c", o.setup], what: `set-up: ${o.setup}`, use: undefined, gpus: undefined });
  args.splice(args.indexOf("--rm"), 1);
  o.say?.("Setting up, with the network on");
  const t0 = Date.now(), r = await docker(args, { env, timeout: ((o.setupSeconds ?? 600) + 15) * 1000, max: 2e5 }), late = fs.existsSync(path.join(place.out, ".mnm-late"));
  for (const f of [".mnm-lab", ".mnm-late"]) fs.rmSync(path.join(place.out, f), { force: true });
  let made = r;
  if (r.ok && !late) made = await docker(["commit", "--change", "LABEL mnm.deck.image=1", step, image], { timeout: 300000 });
  await docker(["rm", "-f", "-v", step]);
  return made.ok && !late ? { image, code: 0 } : { code: late ? 124 : r.code || 125, late, oom: false, ms: Date.now() - t0, stdout: r.out, stderr: made === r ? r.err : made.err, started: true };
}
/** Copies plain files out of a results folder: no links, nothing for a .git folder (a hook in there would run on this computer), not too much, and nothing that is there already unless told. */
export function takeOut(from, to, { force = false, maxFiles = 2000, maxBytes = 200e6 } = {}) {
  const done = { files: 0, bytes: 0, skipped: [] }, target = path.resolve(to);
  const walk = (dir, rel) => {
    for (const k of fs.readdirSync(dir)) {
      if (!rel && k.startsWith(".mnm-la")) continue;
      const src = path.join(dir, k), name = path.join(rel, k), dst = path.join(target, name), st = fs.lstatSync(src);
      if (st.isDirectory()) { walk(src, name); continue; }
      const no = !st.isFile() ? "not a plain file" : /(^|[\\/])\.git[. ]*([\\/]|$)/i.test(name) ? "git runs programs from there" : !path.resolve(dst).startsWith(target + path.sep) ? "leads out of the folder" : done.files >= maxFiles ? "too many files" : done.bytes + st.size > maxBytes ? "too big" : fs.existsSync(dst) && !force ? "is there already" : null;
      if (no) { if (done.skipped.length < 20) done.skipped.push(`${line(name, 80)}: ${no}`); continue; }
      try {
        // A link in the target folder must not carry the file elsewhere.
        fs.mkdirSync(path.dirname(dst), { recursive: true });
        if (!`${fs.realpathSync(path.dirname(dst))}${path.sep}`.startsWith(`${fs.realpathSync(target)}${path.sep}`)) throw new Error("leads out of the folder");
        if (fs.existsSync(dst) && fs.lstatSync(dst).isSymbolicLink()) throw new Error("the target is a link");
        fs.copyFileSync(src, dst); done.files++; done.bytes += st.size;
      } catch (e) { done.skipped.push(`${line(name, 80)}: ${line(e.message, 80)}`); }
    }
  };
  if (fs.existsSync(from)) { fs.mkdirSync(target, { recursive: true }); walk(from, ""); }
  return done;
}
export const results = (out) => { try { return fs.readdirSync(out, { recursive: true }).filter((f) => !f.startsWith(".mnm-la")).length; } catch { return 0; } };
export const forget = (name) => fs.rmSync(path.dirname(at("labs", name, "x")), { recursive: true, force: true });

/** One run with a verdict, as the command prints it. */
export async function lab(o, onText) {
  const r = await runLab(o, onText), secs = (r.ms / 1000).toFixed(1), where = r.setup ? "The set-up" : "The command";
  const verdict = r.late ? `${where} was stopped at its time limit` : r.oom ? `${where} ran out of memory at ${o.memory ?? "1g"}${r.code ? "" : ", though it ended with 0: a part of it was killed"}` : r.code === 0 ? `It passed in ${secs} seconds` : r.code === 125 ? "Docker could not run it" : `${where} failed with exit code ${r.code}`;
  const evidence = [`Image ${line(o.image, 100)}, ${o.cpus ?? 2} processors, ${o.memory ?? "1g"} memory, ${o.use ? `only the service ${o.use} on its network` : o.net ? "with the network" : "no network"}${o.gpus ? ", with the GPU" : ""}`];
  let next = "", files = null;
  if (r.out && o.out) { files = takeOut(r.out, o.out, o); evidence.push(`${files.files} files copied to ${path.resolve(o.out)}${files.skipped.length ? `; left: ${files.skipped.join("; ")}` : ""}`); }
  else if (r.out && results(r.out)) evidence.push(`${results(r.out)} files left in /out: ${r.out} (kept for a day)`);
  const all = `${r.stdout}\n${r.stderr}`;
  if (r.setup) { onText?.(r.stdout.slice(-6000), "out"); onText?.(r.stderr.slice(-6000), "err"); } // it ran unseen
  if (r.late) next = "Raise --time, or find what hangs";
  else if (r.oom) next = "Raise --memory, or make it use less";
  else if (r.code === 125 && /exec: "sh"|sh.*not found/i.test(all)) next = "The image has no shell: add --direct (then only this computer's clock ends it)";
  else if (r.code === 127) next = "The image lacks that command: take another image, or install it with --setup";
  else if (r.code && !o.net && !o.use && /could not resolve|name resolution|ENOTFOUND|EAI_AGAIN|network is unreachable|failed to establish a new connection|bad address|ENETUNREACH/i.test(all)) next = "It wants the internet, which a sandbox doesn't have. Install packages with --setup \"...\"; only if the command itself needs it, add --net";
  else if (r.code && /read-only file system/i.test(all) && o.project && !o.copy) next = "The project can only be read. Add --copy to work on a copy, and write results to /out";
  else if (r.code) next = "Read the output above";
  if (!r.out || !results(r.out) || o.out) forget(r.name);
  note({ what: "lab", image: line(o.image, 80), command: line(o.command.join(" "), 120), code: r.code, ms: r.ms, late: r.late, oom: r.oom, project: o.project ? line(path.basename(o.project), 60) : null });
  return { ok: r.code === 0 && !r.oom, verdict, evidence, next, exit: r.oom && !r.code ? 137 : r.code < 0 || r.code > 255 || r.code === null ? 1 : r.code, data: { code: r.code, seconds: Number(secs), late: r.late, oom: r.oom, files, stdout: mask(r.stdout).slice(-20000), stderr: mask(r.stderr).slice(-20000), cut: r.cut } };
}
/** Stays open for several commands. */
export async function open(o) {
  await pull(o.image, o.say);
  const place = await prepare(o), network = o.use ? await join(o.use) : o.net ? "bridge" : "none";
  const { args, env } = plan(place.name, { ...o, ...place, network, command: ["sleep", String(o.seconds + 30)], what: "open sandbox" });
  args.splice(1, 0, "-d");
  await must(args, { env, timeout: 60000 });
  if (o.direct) guard(place.name, o.seconds);
  return place;
}
export async function own(name, kind) { const c = (await mine()).find((x) => x.name === name && (!kind || x.kind === kind)); if (!c || !isOwn(c.name, c.label)) throw new Trouble(`There is no open MnM ${kind ?? "container"} called ${line(name, 60)}`, `${kind ?? "lab"} list shows them`, 2); return c; }
export const outOf = (name) => path.dirname(at("labs", name, "out", "x"));

// Started by guard(): waits, then removes that one container. It looks now and then whether that is still there, so it doesn't stay for nothing.
if (process.argv[2] === "guard" && process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [, , , name, seconds] = process.argv, end = Date.now() + Number(seconds) * 1000, find = async () => { try { return (await mine()).filter((c) => c.name === name); } catch { return null; } }; // null: Docker doesn't answer now
  for (let left = end - Date.now(); left > 0; left = end - Date.now()) { await new Promise((r) => setTimeout(r, Math.min(left, 60000))); const c = await find(); if (c && !c.length) process.exit(); }
  await remove((await find()) ?? []);
}
