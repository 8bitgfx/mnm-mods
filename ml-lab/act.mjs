// The buttons. Stopping pods and sessions happens only here, only when the user pressed and confirmed. Nothing is ever terminated or deleted.
import fs from "node:fs";
import * as cloud from "./skill/lib/cloud.mjs";
import * as colab from "./skill/lib/colab.mjs";
import * as api from "./skill/lib/runpod-api.mjs";
import { isIdle, isOn, nameOf, stopped } from "./skill/lib/runpod-judge.mjs";
import { at, plain, read, write } from "./skill/lib/store.mjs";

const what = process.argv[2];

async function stopPods(idle, signal) {
  const all = (await cloud.pods(signal)).filter(isOn), memory = read(at("cloud.json"), {}).runpod?.memory;
  const tried = await Promise.all(all.filter((p) => !idle || isIdle(p, memory, Date.now())).map(async (p) => {
    const t = { id: p.id, name: nameOf(p), why: null };
    // Neither can be stopped this way: `cluster` and `locked` in https://api.runpod.io/v2/openapi.json
    if (p.cluster) t.why = "part of a cluster";
    else if (p.locked) t.why = "locked on RunPod";
    else await api.stop(p.id, signal).catch((e) => { t.why = api.why(e); });
    return t;
  }));
  // An order that was taken isn't a pod that is off yet.
  for (let left = 6; tried.some((t) => !t.why) && left; left--) {
    const on = await api.pods(signal).then((now) => new Set(now.filter(isOn).map((p) => p.id)), () => null);
    const waiting = tried.filter((t) => !t.why && (!on || on.has(t.id)));
    if (!waiting.length) break;
    if (left === 1) for (const t of waiting) t.why = on ? "told to stop, but still on" : "told to stop, but I couldn't check";
    else await new Promise((ok) => setTimeout(ok, Number(process.env.MNM_RUNPOD_PAUSE ?? 3000)));
  }
  return tried;
}
/** Only for "Stop all": Colab doesn't tell what its GPU does, so none of it can be called idle. */
async function stopColab() {
  const c = colab.there();
  if (!c) return [];
  const said = await colab.look(), all = said.data?.sessions ?? [], tried = [];
  if (!said.data) return [{ name: "Colab", why: said.text }];
  for (const s of all) tried.push(await colab.ask(c, ["stop", "-s", s.name === "?" ? s.endpoint : s.name], 25000).then(() => ({ name: `${s.gpu} on Colab`, why: null }), (e) => ({ name: `${s.gpu} on Colab`, why: plain(e.message, 60) })));
  return tried;
}
async function stop(idle) {
  if (idle && !api.hasKey()) return { level: "warn", text: "Only RunPod tells what a GPU does, and it isn't set up here. Nothing was stopped." };
  if (!api.hasKey() && !colab.there()) return { level: "warn", text: "Neither RunPod nor Colab is set up here, so there is nothing to stop." };
  const signal = AbortSignal.timeout(85000), parts = await Promise.all([
    api.hasKey() ? stopPods(idle, signal).catch((e) => [{ name: "RunPod", why: api.why(e) }]) : [],
    idle ? [] : stopColab().catch((e) => [{ name: "Colab", why: plain(e.message, 80) }])]);
  return stopped(parts.flat(), idle ? "Nothing has been idle for half an hour, so nothing was stopped." : undefined);
}
const settings = (v) => write(at("settings.json"), { ...read(at("settings.json"), {}), ...v });
const DO = {
  "stop-idle": () => stop(true),
  "stop-all": () => stop(false),
  "awake-on": () => { settings({ awake: true }); return { level: "ok", text: "The computer stays awake while a job runs, unless its battery gets low." }; },
  "awake-off": () => { settings({ awake: false }); return { level: "ok", text: "The computer may fall asleep again, also during a job." }; },
  "demo-on": () => { write(at("demo.json"), { on: Date.now() }); return { level: "ok", text: "The demo is loaded. Everything in it is made up." }; },
  "demo-off": () => { fs.rmSync(at("demo.json"), { force: true }); return { level: "ok", text: "The demo is gone. Your own records were never touched." }; },
};
let said;
try { said = await (DO[what] ?? (() => ({ level: "bad", text: "There is no such button" })))(); } catch (e) { said = { level: "bad", text: `It didn't work: ${plain(e.message, 150)}` }; }
console.log(JSON.stringify(said));
