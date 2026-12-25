// Asks RunPod which pods are on and how much money is left. Only looks: it changes nothing there.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as api from "./api.mjs";
import { isOn, judge } from "./judge.mjs";

const file = path.join(process.env.MNM_MOD_DATA ?? os.tmpdir(), "runpod-memory.json");
const before = () => { try { return JSON.parse(fs.readFileSync(file, "utf8")); } catch { return null; } };

await api.main(fileURLToPath(import.meta.url), 40000, async (signal) => {
  const [pods, balance] = await Promise.all([api.pods(signal), api.balance(signal)]);
  await Promise.all(pods.filter(isOn).slice(0, 30).map(async (p) => { p.runtime = await api.runtime(p.id, signal); }));
  const { memory, ...status } = judge({ pods, balance, runs: JSON.parse(process.env.MNM_RUNS || "[]").length, memory: before(), now: Date.now() });
  if (memory) fs.writeFileSync(file, JSON.stringify(memory));
  return status;
});
