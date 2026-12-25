// The end of a log on another computer, over the user's own ssh and ssh config. Only reads there, and never asks for a password.
import { execFile } from "node:child_process";
import { program, stop } from "./store.mjs";

export const TAIL = 64 * 1024;
/** A name from ~/.ssh/config or user@host. One that begins with "-" would be an option for ssh. */
export const hostOk = (h) => (/^[A-Za-z0-9][\w.@:-]{0,100}$/.test(h) ? h : stop(`"${h}" is no name of an ssh host`));
const quoted = (s) => `'${s.replaceAll("'", "'\\''")}'`;
/** What is run there: the size, whether the process lives, and the end of the log. Plain sh, for Linux and macOS. */
export const script = (log, pid) => `f=${quoted(log)}; if [ -f "$f" ]; then wc -c < "$f"; else echo none; fi; ${pid ? `if kill -0 ${Number(pid)} 2>/dev/null; then echo alive; else echo gone; fi` : "echo unknown"}; tail -c ${TAIL} < "$f" 2>/dev/null`;

/** { text, cut, size, changed, alive } or null when the log or the computer can't be reached. `changed` is unknown: a new size tells it. */
export function answer(out) {
  const m = /^\s*(\d+|none)\s*\n(alive|gone|unknown)\n?/.exec(out);
  if (!m || m[1] === "none") return { log: null, alive: m ? { alive: true, gone: false }[m[2]] ?? null : null };
  return { log: { text: out.slice(m[0].length), size: Number(m[1]), cut: Number(m[1]) > TAIL, changed: 0 }, alive: { alive: true, gone: false }[m[2]] ?? null };
}
const ssh = (args) => new Promise((ok) => execFile(program("ssh"), args, { timeout: 20000, windowsHide: true, maxBuffer: 1e6 }, (e, out) => ok(e && !out ? null : out)));
export async function look(job, run = ssh) {
  const out = await run(["-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "--", hostOk(job.host), script(job.log, job.pid)]);
  return out === null ? { log: null, alive: null } : answer(out);
}
