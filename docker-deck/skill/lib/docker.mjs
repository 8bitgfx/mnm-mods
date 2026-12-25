// Runs the docker program (or podman) with a list of arguments, never through a shell. Everything that talks to Docker goes through here.
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { line } from "./mask.mjs";

/** The full path of a program. Windows looks in the current folder first, and that is often somebody's project: a docker.exe in there must not run. */
export const onPath = (name) => (process.env.PATH ?? "").split(path.delimiter).filter((d) => path.isAbsolute(d)).map((d) => path.join(d, process.platform === "win32" ? `${name}.exe` : name)).find((f) => fs.existsSync(f));
/** MNM_DECK_DOCKER names another program; a .mjs file is run with node, which the tests use. */
export const program = () => process.env.MNM_DECK_DOCKER || (onPath("docker") || !onPath("podman") ? "docker" : "podman");
const found = (bin) => (/[\\/]/.test(bin) ? bin : onPath(bin) ?? (process.platform === "win32" ? path.join(path.parse(process.execPath).root, `no-${bin}`) : bin)); // a path that isn't there gives ENOENT, which means "not installed"

/** Start it. Values of `env` go to the program's own environment, so that a password is never in a command line. */
export function start(args, { env = {}, stdio = ["ignore", "pipe", "pipe"], detached = false } = {}) {
  const bin = program(), script = bin.endsWith(".mjs");
  return spawn(script ? process.execPath : found(bin), script ? [bin, ...args] : args, { env: { ...process.env, DOCKER_CLI_HINTS: "false", ...env }, stdio, windowsHide: true, detached });
}
/** Runs to the end. input: text or an open file; output: an open file. Keeps the last `max` characters of each stream. */
export function docker(args, { env, timeout = 20000, input, output, max = 4e6 } = {}) {
  return new Promise((done) => {
    const child = start(args, { env, stdio: [input === undefined ? "ignore" : typeof input === "number" ? input : "pipe", output ?? "pipe", "pipe"] });
    let out = "", err = "", late = false, over = false;
    const clock = setTimeout(() => { late = true; child.kill("SIGKILL"); }, timeout);
    const end = (code, extra) => { if (over) return; over = true; clearTimeout(clock); done({ ok: code === 0 && !late, code, out, err, late, ...extra }); };
    child.stdout?.setEncoding("utf8").on("data", (d) => { out = (out + d).slice(-max); });
    child.stderr.setEncoding("utf8").on("data", (d) => { err = (err + d).slice(-max); });
    child.on("error", (e) => { err = e.message; end(-1, { missing: e.code === "ENOENT" }); });
    child.on("close", (code) => end(code));
    // A killed client can leave a helper that keeps the pipe open.
    child.on("exit", (code) => setTimeout(end, late ? 200 : 5000, code).unref());
    if (typeof input === "string" || Buffer.isBuffer(input)) { child.stdin.on("error", () => {}); child.stdin.end(input); }
  });
}
export const engineOff = (r) => r.missing || r.late || /cannot connect to the docker|failed to connect to the docker|error during connect|docker daemon running|docker desktop is (not|unable|starting)|dockerDesktopLinuxEngine|docker_engine.*(cannot find|not found)|dial unix .*docker\.sock|cannot connect to podman|is not running.*docker/i.test(r.err ?? "");
export class Trouble extends Error { constructor(message, next = "", code = 3) { super(message); this.next = next; this.code = code; } }
/** Like docker(), but a failure is thrown in plain words. */
export async function must(args, options) {
  const r = await docker(args, options);
  if (r.ok) return r;
  if (r.missing) throw new Trouble("There is no docker program on this computer", "Install Docker Desktop: https://docs.docker.com/get-started/get-docker/");
  if (engineOff(r)) throw new Trouble(r.late ? "Docker doesn't answer" : "Docker isn't running", "Ask the user to start Docker Desktop, then try again");
  throw new Trouble(line(r.err.trim().split("\n").filter((l) => l.trim() && !/^Run 'docker/.test(l)).slice(-3).join(" ") || `docker ${args[0]} ended with ${r.code}`, 500));
}
/** Docker prints one JSON object on a line, Podman one list. */
export function rows(text) {
  const s = text.trim();
  if (!s) return [];
  if (s.startsWith("[")) return JSON.parse(s);
  return s.split("\n").map((l) => { try { return JSON.parse(l); } catch { return null; } }).filter(Boolean);
}
/** Gets the image if it isn't here. Only this step uses the internet. */
export async function pull(image, say = () => {}) {
  if (/^-|^$/.test(image)) throw new Trouble(`"${line(image, 60)}" is no image`, "", 2); // docker would take it for an option
  if ((await docker(["image", "inspect", "--format", "{{.Id}}", image])).ok) return false;
  say(`Getting the image ${line(image, 100)}`);
  const r = await docker(["pull", "-q", image], { timeout: 900000 });
  if (/toomanyrequests|rate limit/i.test(r.err)) throw new Trouble("Docker Hub gives out no more images to this computer for now: its limit for downloads without an account is reached", "Use an image that is here already (docker images), wait up to six hours, or let the user sign in with docker login");
  if (/not found|manifest unknown|repository does not exist|pull access denied/i.test(r.err)) throw new Trouble(`There is no image ${line(image, 100)}, or it is private`, "Check the name and the version", 2);
  if (!r.ok) await must(["pull", "-q", image], { timeout: 900000 });
  return true;
}
export const UNITS = { b: 1, kb: 1e3, mb: 1e6, gb: 1e9, tb: 1e12, kib: 1024, mib: 1024 ** 2, gib: 1024 ** 3, tib: 1024 ** 4 };
/** "12.7GB" as Docker writes it, in bytes. */
export const bytes = (text) => { const m = /([\d.]+(?:e[+-]?\d+)?)\s*([kmgt]?i?b)\b/i.exec(text ?? ""); return m ? Math.round(Number(m[1]) * UNITS[m[2].toLowerCase()]) : 0; };
export const size = (n) => (n >= 1e12 ? `${(n / 1e12).toFixed(1)} TB` : n >= 1e10 ? `${Math.round(n / 1e9)} GB` : n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${Math.round(n / 1e6)} MB` : `${Math.max(0, Math.round(n / 1e3))} KB`);
