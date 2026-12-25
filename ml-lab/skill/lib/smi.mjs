// Asks nvidia-smi. Only looks: it stops and changes nothing.
import { execFile } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { APP_FIELDS, GPU_FIELDS } from "./gpujudge.mjs";

const win = process.platform === "win32", { PATH = "", SystemRoot = "", ProgramFiles = "" } = process.env;
const extra = win ? [path.join(SystemRoot, "System32"), path.join(ProgramFiles, "NVIDIA Corporation/NVSMI")] : ["/usr/bin", "/usr/lib/wsl/lib"];
const find = () => process.env.MNM_LAB_SMI ?? [...PATH.split(path.delimiter).filter(Boolean), ...extra].map((d) => path.join(d, win ? "nvidia-smi.exe" : "nvidia-smi")).find((f) => fs.existsSync(f)); // another path is only for tests
const ask = (smi, query) => new Promise((done, no) => execFile(...(smi.endsWith(".mjs") ? [process.execPath, [smi, query]] : [smi, [query, "--format=csv,noheader,nounits"]]), { timeout: 20000, windowsHide: true, maxBuffer: 4e6 }, (e, out, err) =>
  (e ? no(new Error(e.killed ? "it took too long" : (out || err || e.message).trim().split("\n")[0].trim().slice(0, 150))) : done(out))));

/** { gpus, apps } as nvidia-smi says them, or null when this computer has none. Which programs hold memory is extra: without it the rest still counts. */
export async function askGpus() {
  const smi = find();
  if (!smi || !fs.existsSync(smi)) return null;
  const [gpus, apps] = await Promise.all([ask(smi, `--query-gpu=${GPU_FIELDS}`), ask(smi, `--query-compute-apps=${APP_FIELDS}`).catch(() => "")]);
  return { gpus, apps };
}
