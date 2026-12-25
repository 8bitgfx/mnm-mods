// Google Colab through its own command: what is on, and how many units are left. The command doesn't tell what the GPU does:
// its IDLE only means that no command of this computer runs there. A training left in the background looks the same, so nothing here is ever called idle or stopped as idle.
import { execFile } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const SHORT = 3; // hours of units left that are worth a warning
const number = (text, name) => { const m = new RegExp(`${name}:\\s*([\\d.,]+)`, "i").exec(text); return m ? Number(m[1].replaceAll(",", "")) : NaN; };
const span = (h) => (h < 1 ? `${Math.max(1, Math.round(h * 60))} minutes` : h < 48 ? `${Math.round(h)} hour${Math.round(h) === 1 ? "" : "s"}` : `${Math.round(h / 24)} days`);

/** The lines "[name] endpoint | Hardware: T4 | Shape: ... | Variant: GPU | Status: IDLE". "?" is a session this computer didn't start, such as one in the browser. */
export const lines = (text) => [...text.matchAll(/^\[([^\]\n]{1,80})\]\s+(\S{1,200})\s*\|\s*Hardware:\s*([\w-]+)(.*)$/gm)].map(([, name, endpoint, gpu, rest]) => ({ name, endpoint, gpu, status: /Status:\s*(BUSY|IDLE)/.exec(rest)?.[1].toLowerCase() ?? null }));

/** `sessions`, `status`, `usage`: what the three commands printed. Pure. */
export function judge({ sessions, status = "", usage }) {
  const balance = number(usage, "Current balance"), rate = number(usage, "Usage rate"), count = number(usage, "Active assignments");
  if ([balance, rate, count].some(Number.isNaN)) return { level: "bad", text: "The colab command answered something this mod doesn't know" };
  const known = new Map(lines(status).map((s) => [s.endpoint, s.status]));
  const all = lines(sessions).slice(0, 20).map((s) => ({ ...s, status: known.get(s.endpoint) ?? null }));
  const on = count > 0 || rate > 0 || !/No active sessions/i.test(sessions), gpu = on ? (/\b(?:H100|A100|L4|T4|V100|G4|P100|K80|TPU|v\de1)\b/i.exec(sessions)?.[0].toUpperCase() ?? null) : null, left = rate > 0 ? balance / rate : null;
  const units = `${Math.floor(balance).toLocaleString("en-US")} units left`, what = gpu ?? "A Colab session";
  const data = { on, gpu, count: on ? Math.max(1, count) : 0, balance, rate, hoursLeft: left, sessions: all };
  const say = (level, text) => ({ level, text, data });
  if (!on) return say("ok", `No Colab GPU is on. ${units}.`);
  if (left !== null && left < SHORT) return say("warn", `${what} on Colab is on and your units last only about ${span(left)} more.`);
  return say("ok", `${what} on Colab is on${left === null ? "" : `, enough for about ${span(left)}`}. ${units}.`);
}

const command = () => { const name = process.platform === "win32" ? "colab.exe" : "colab"; return [...(process.env.PATH ?? "").split(path.delimiter).filter(Boolean), path.join(os.homedir(), ".local/bin")].map((d) => path.join(d, name)).find((f) => fs.existsSync(f)); };
/** The command, but only when the user has used it before: a first call would open a browser to sign in, and a watch must not do that. MNM_LAB_COLAB is for tests: "off", or a script to ask instead. */
export function there() {
  const other = process.env.MNM_LAB_COLAB;
  if (other) return other === "off" ? null : [process.execPath, other];
  const c = command();
  return c && fs.existsSync(path.join(os.homedir(), ".config", "colab-cli", "sessions.json")) ? [c] : null;
}
export const ask = ([file, ...first], args, timeout = 40000) => new Promise((done, no) => execFile(file, [...first, ...args], { timeout, windowsHide: true, env: { ...process.env, COLUMNS: "200", PYTHONIOENCODING: "utf-8" } }, (e, out, err) =>
  (e ? no(new Error(e.killed ? "it took too long" : (err || out || e.message).trim().split("\n").at(-1).trim().slice(0, 150))) : done(out))));
/** Asks all three. The status is extra. */
export async function look() {
  const c = there();
  if (!c) return null;
  const [sessions, usage] = await Promise.all([ask(c, ["sessions"]), ask(c, ["usage"])]), status = /No active sessions/i.test(sessions) ? "" : await ask(c, ["status"], 15000).catch(() => "");
  return judge({ sessions, status, usage });
}
