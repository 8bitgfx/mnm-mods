// Asks the colab command what is on and how many units are left. Only looks: it starts, stops and changes nothing.
import { execFile } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { judge } from "./judge.mjs";

const name = process.platform === "win32" ? "colab.exe" : "colab";
const colab = [...(process.env.PATH ?? "").split(path.delimiter).filter(Boolean), path.join(os.homedir(), ".local/bin")].map((d) => path.join(d, name)).find((f) => fs.existsSync(f));
const ask = (what) => new Promise((done, no) => execFile(colab, [what], { timeout: 45000, windowsHide: true, env: { ...process.env, COLUMNS: "200" } }, (e, out, err) =>
  (e ? no(new Error(e.killed ? "it took too long" : (err || out || e.message).trim().split("\n").at(-1).trim())) : done(out))));

const file = path.join(process.env.MNM_MOD_DATA ?? os.tmpdir(), "idle.json");
const before = () => { try { return JSON.parse(fs.readFileSync(file, "utf8")).since; } catch { return null; } };

let status;
if (!colab) status = { level: "bad", text: "The colab command isn't on this computer" };
else try {
  const [sessions, usage] = await Promise.all([ask("sessions"), ask("usage")]);
  const { idleSince, ...rest } = judge({ sessions, usage, runs: JSON.parse(process.env.MNM_RUNS ?? "[]").length, idleSince: before(), now: Date.now() });
  fs.writeFileSync(file, JSON.stringify({ since: idleSince }));
  status = rest;
} catch (e) { status = { level: "bad", text: `The colab command failed: ${e.message}` }; }
console.log(JSON.stringify(status));
