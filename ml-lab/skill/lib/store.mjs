// Where the lab keeps its records, and safe ways to read and write them. Used by the skill's tools and by the watch.
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const data = () => process.env.MNM_MOD_DATA || path.join(process.env.MNM_HOME || path.join(os.homedir(), ".mnm"), "mods-data", "ml-lab");
export const at = (...parts) => path.join(data(), ...parts);
export const read = (file, none = null) => { try { return JSON.parse(fs.readFileSync(file, "utf8").replace(/^\ufeff/, "")) ?? none; } catch { return none; } };
/** All or nothing: a reader never sees half a file. */
export function write(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = `${file}.${process.pid}.${crypto.randomBytes(3).toString("hex")}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(value));
  for (let tries = 0; ; tries++) {
    try { return fs.renameSync(tmp, file); } catch (e) { // on Windows a reader can hold the file for a moment
      if (tries > 40 || !["EPERM", "EACCES", "EBUSY"].includes(e.code)) { fs.rmSync(tmp, { force: true }); throw e; }
      pause(5 + tries);
    }
  }
}
/** One line in one write, so lines of several agents never mix. */
export function append(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.appendFileSync(file, `${JSON.stringify(value)}\n`);
}
export function lines(file) {
  let text = "";
  try { text = fs.readFileSync(file, "utf8"); } catch {}
  return text.split("\n").flatMap((l) => { if (!l.trim()) return []; try { return [JSON.parse(l)]; } catch { return []; } });
}
export const list = (dir) => { try { return fs.readdirSync(dir); } catch { return []; } };
export const pause = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
export const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
export const sha = (text) => crypto.createHash("sha256").update(text).digest("hex");
export const newId = (letter) => `${letter}${Date.now().toString(36).slice(-6)}${crypto.randomBytes(2).toString("hex")}`;
export const alive = (pid) => { if (!pid) return null; try { process.kill(pid, 0); return true; } catch (e) { return e.code !== "ESRCH"; } }; // signal 0 only asks

/** One plain line of text that came from a log, a file or a server. */
export const plain = (text, most = 200) => String(text ?? "").replace(/[\p{Cc}\p{Cf}\u2028\u2029\s]+/gu, " ").trim().slice(0, most);
export const round = (x, digits = 4) => (typeof x === "number" && Number.isFinite(x) ? Number(x.toPrecision(digits)) : null);
/** A problem the user or agent can fix: told in one line, without a stack. */
export class Plain extends Error {}
export const stop = (why) => { throw new Plain(why); };
