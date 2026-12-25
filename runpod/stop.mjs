// Stops every pod that is on, and looks again to see which really are off. It never terminates or deletes one.
import { fileURLToPath } from "node:url";
import * as api from "./api.mjs";
import { isOn, nameOf, stopped } from "./judge.mjs";

await api.main(fileURLToPath(import.meta.url), 90000, async (signal) => {
  const tried = await Promise.all((await api.pods(signal)).filter(isOn).map(async (p) => {
    const t = { id: p.id, name: nameOf(p), why: null };
    // Neither can be stopped this way: `cluster` and `locked` in https://api.runpod.io/v2/openapi.json
    if (p.cluster) t.why = "part of a cluster";
    else if (p.locked) t.why = "locked on RunPod";
    else await api.stop(p.id, signal).catch((e) => { t.why = e.message; });
    return t;
  }));
  // An order that was taken isn't a pod that is off yet.
  for (let left = 6; tried.some((t) => !t.why) && left; left--) {
    const on = await api.pods(signal).then((all) => new Set(all.filter(isOn).map((p) => p.id)), () => null);
    const waiting = tried.filter((t) => !t.why && (!on || on.has(t.id)));
    if (!waiting.length) break;
    if (left === 1) for (const t of waiting) t.why = on ? "told to stop, but still on" : "told to stop, but I couldn't check";
    else await new Promise((ok) => setTimeout(ok, Number(process.env.MNM_RUNPOD_PAUSE ?? 3000)));
  }
  return stopped(tried);
});
