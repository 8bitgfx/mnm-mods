// Asks nvidia-smi how the GPUs are. Only looks: it stops and changes nothing.
import { execFile } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { APP_FIELDS, GPU_FIELDS, judge } from "./judge.mjs";

const win = process.platform === "win32", { PATH = "", SystemRoot = "", ProgramFiles = "" } = process.env;
const extra = win ? [path.join(SystemRoot, "System32"), path.join(ProgramFiles, "NVIDIA Corporation/NVSMI")] : ["/usr/bin", "/usr/lib/wsl/lib"];
const smi = [...PATH.split(path.delimiter).filter(Boolean), ...extra].map((d) => path.join(d, win ? "nvidia-smi.exe" : "nvidia-smi")).find((f) => fs.existsSync(f));
const ask = (query) => new Promise((done, no) => execFile(smi, [query, "--format=csv,noheader,nounits"], { timeout: 20000, windowsHide: true, maxBuffer: 4e6 }, (e, out, err) =>
  (e ? no(new Error(e.killed ? "it took too long" : (out || err || e.message).trim().split("\n")[0].trim().slice(0, 150))) : done(out))));

const file = path.join(process.env.MNM_MOD_DATA ?? os.tmpdir(), "gpu-watch.json");
const before = () => { try { return JSON.parse(fs.readFileSync(file, "utf8")) ?? {}; } catch { return {}; } };

let status;
if (!smi) status = { level: "bad", text: "nvidia-smi isn't on this computer. It comes with the NVIDIA driver." };
else try {
  // Which programs hold memory is extra: without it the rest still counts.
  const [gpus, apps] = await Promise.all([ask(`--query-gpu=${GPU_FIELDS}`), ask(`--query-compute-apps=${APP_FIELDS}`).catch(() => "")]);
  const answer = judge({ gpus, apps, memory: before(), now: Date.now() });
  fs.writeFileSync(file, JSON.stringify(answer.memory));
  status = answer.status;
} catch (e) { status = { level: "bad", text: `nvidia-smi failed: ${e.message}` }; }
console.log(JSON.stringify(status));
