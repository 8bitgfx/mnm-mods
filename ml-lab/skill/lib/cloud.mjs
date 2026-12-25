// Looks at RunPod and Colab, each only when it is set up and it is time again. Keeps the last answers. Only looks; stopping is in the mod's own stop.mjs.
import * as colab from "./colab.mjs";
import * as money from "./money.mjs";
import * as api from "./runpod-api.mjs";
import * as runpod from "./runpod-judge.mjs";
import { at, read, write } from "./store.mjs";

const EVERY = { runpod: 110000, colab: 290000 }, AGAIN = 6 * 3600000; // a colab that fails may want a sign-in: don't keep knocking

export async function pods(signal) {
  const all = await api.pods(signal);
  await Promise.all(all.filter(runpod.isOn).slice(0, 30).map(async (p) => { p.runtime = await api.runtime(p.id, signal); }));
  return all;
}
/** { runpod, colab, money }; the first two are null when they aren't set up. `fresh`: ask now. */
export async function look({ now = Date.now(), fresh = false } = {}) {
  const was = read(at("cloud.json"), {}), next = { ...was }, due = (k) => fresh || !was[k] || now - was[k].asked > (was[k].failed && k === "colab" ? AGAIN : EVERY[k]);
  if (!api.hasKey()) delete next.runpod;
  else if (due("runpod")) {
    try {
      const signal = AbortSignal.timeout(35000), [all, balance] = await Promise.all([pods(signal), api.balance(signal)]);
      next.runpod = { ...runpod.judge({ pods: all, balance, memory: was.runpod?.memory, now }), asked: now };
    } catch (e) { next.runpod = { level: "bad", text: api.why(e), memory: was.runpod?.memory, asked: now }; }
  }
  if (!colab.there()) delete next.colab;
  else if (due("colab")) {
    try { next.colab = { ...await colab.look(), asked: now }; }
    catch (e) { next.colab = { level: was.colab?.data ? "warn" : "ok", failed: true, text: `Colab can't be asked: ${e.message}`, asked: now }; }
  }
  const settings = read(at("settings.json"), {}), on = next.runpod?.data?.pods ?? [], rate = (next.runpod?.data?.rate ?? 0) + (next.colab?.data?.rate ?? 0) * money.UNIT;
  // Count only fresh answers: an old one says nothing about now.
  if (next.runpod?.asked === now || next.colab?.asked === now || !was.spend) next.spend = money.spend(was.spend, { pods: next.runpod?.asked === now && next.runpod.data ? on : undefined, units: next.colab?.asked === now && next.colab.data ? next.colab.data.rate : undefined, now });
  write(at("cloud.json"), next);
  const strip = (x) => x && (({ memory, asked, ...rest }) => ({ ...rest, age: Math.round((now - asked) / 60000) }))(x);
  return { runpod: strip(next.runpod) ?? null, colab: strip(next.colab) ?? null, money: next.runpod || next.colab || settings.budget ? money.judge({ memory: next.spend, budget: settings.budget, now, rate }) : null };
}
