// What RunPod's answers mean. No clock, network or files of its own, so it can be tested.
const MIN = 60000, HOUR = 60 * MIN, SHORT = 3, LAZY = 5; // hours of money, and % of GPU use, that are worth a warning
const GAP = 10 * MIN; // after a longer break in looking, nobody knows what the GPU did meanwhile
// Dollars per GB and hour: https://docs.runpod.io/pods/pricing.md#storage-pricing
const DISK = 0.1 / 730, STOPPED = 0.2 / 730;
const count = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;
const span = (h) => (h < 1 ? count(Math.max(0, Math.round(h * 60)), "minute") : h < 48 ? count(Math.round(h), "hour") : count(Math.round(h / 24), "day"));
const usd = (n) => `${n < 0 ? "-" : ""}$${Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const short = (name) => (name.length > 30 ? `${name.slice(0, 29)}…` : name);
const number = (n) => typeof n === "number" && Number.isFinite(n);
const sum = (list, of) => list.reduce((n, x) => n + of(x), 0);

/** The states in which a pod can be stopped: https://docs.runpod.io/api-reference-v2/pods/trigger-a-pod-state-transition.md */
export const isOn = (pod) => ["PROVISIONING", "STARTING", "RUNNING"].includes(pod.status);
export const nameOf = (pod) => short(String(pod.name || pod.id));

/** The busiest GPU in %, or null when RunPod doesn't say it for every one. */
function useOf(runtime) {
  const all = runtime?.gpus?.map((g) => g?.util) ?? [];
  return all.length && all.every(number) ? Math.max(...all) : null;
}

/** `pods` as in the API, with `runtime` where it is known. `balance` null: the key may not read it. `memory`: what this returned last time. */
export function judge({ pods, balance, runs, memory, now }) {
  const on = pods.filter(isOn), off = pods.filter((p) => p.status === "EXITED"), broken = pods.filter((p) => p.status === "ERROR").length;
  if (!on.every((p) => number(p.cost)) || (balance && !number(balance.balanceAmount))) return { memory, level: "bad", text: "RunPod answered something this mod doesn't know" };
  const lastRun = runs ? now : memory?.lastRun ?? 0, steady = now - (memory?.at ?? 0) <= GAP, lazy = {};
  const cards = on.map((p) => {
    const uptime = p.runtime?.uptime, began = Date.parse(p.startedAt) || (number(uptime) ? now - uptime * 1000 : now), use = useOf(p.runtime);
    if (use !== null && use < LAZY) lazy[p.id] = Math.max(began, (steady && memory.lazy?.[p.id]) || now);
    return { name: nameOf(p), gpu: p.gpu ? `${(p.gpu.count ?? 1) > 1 ? `${p.gpu.count} × ` : ""}${String(p.gpu.id).replace(/^NVIDIA (GeForce )?/, "")}` : null, starting: p.status !== "RUNNING",
      cost: p.cost, hours: Math.max(0, now - began) / HOUR, use, lazyHours: lazy[p.id] ? (now - lazy[p.id]) / HOUR : 0, alone: runs ? 0 : (now - Math.max(began, lastRun)) / HOUR };
  });
  const rate = sum(cards, (c) => c.cost), disk = (p) => p.mounts?.persistent?.size ?? 0, stored = sum(off, disk) * STOPPED;
  const money = balance?.balanceAmount ?? null, invoice = balance?.billingMode === "POSTPAID"; // invoiced: a low balance stops nothing
  const left = on.length && money !== null && !invoice ? Math.max(0, money) / (rate + stored + sum(on, (p) => (p.disk ?? 0) + disk(p)) * DISK) : null;
  const hoursLeft = Number.isFinite(left) ? left : null;

  const warnings = [];
  // What happens at $0: https://docs.runpod.io/pods/pricing.md#account-limits
  if (hoursLeft !== null && hoursLeft < SHORT) warnings.push(`Your money lasts only about ${span(hoursLeft)}. At $0 RunPod stops your pods and deletes those without a network volume.`);
  for (const c of cards) if (c.lazyHours > 0.5) warnings.push(`${c.name} has hardly used its GPU for ${span(c.lazyHours)}, at ${usd(c.cost)} an hour.`);
  for (const c of cards) if (c.alone > 1 && c.lazyHours <= 0.5) warnings.push(`${c.name} has been on for ${span(c.hours)} and no MnM run is going, at ${usd(c.cost)} an hour.`);
  // https://docs.runpod.io/runpodctl/reference/runpodctl-pod.md: "still exist and may still incur charges"
  if (broken) warnings.push(`${count(broken, "pod")} stopped with an error and may still cost money. Look on RunPod's website.`);

  const funds = money === null ? "This key can't read your balance." : invoice ? "You pay by invoice." : `${usd(money)} left${hoursLeft === null ? "" : `, enough for about ${span(hoursLeft)}`}.`;
  const storage = off.length ? `${count(off.length, "stopped pod")}${stored ? `: the disks cost about ${usd(stored * 730)} a month.` : "."}` : "";
  const plain = [on.length ? `${count(on.length, "pod")} on, ${usd(rate)} an hour.` : "No pod is on.", funds, storage].filter(Boolean).join(" ");
  const text = warnings.length ? `${warnings[0]}${warnings.length > 1 ? ` And ${count(warnings.length - 1, "more warning")}.` : ""}` : plain;
  // 30 cards at most, and no field of a pod but these: its env can hold secrets.
  return { memory: { at: now, lastRun, lazy }, level: warnings.length ? "warn" : "ok", text,
    data: { count: on.length, rate, balance: money, invoice, hoursLeft, storage, warnings: warnings.slice(0, 10), pods: cards.slice(0, 30).map(({ alone, lazyHours, ...c }) => c) } };
}

/** How stopping went. `tried`: [{ name, why }], `why` null for one that is off now. */
export function stopped(tried) {
  const off = tried.filter((t) => !t.why), still = tried.filter((t) => t.why), names = (list, f) => list.slice(0, 3).map(f).join(", ") + (list.length > 3 ? ` and ${list.length - 3} more` : "");
  if (!tried.length) return { level: "ok", text: "No pod was on, so there was nothing to stop." };
  if (!still.length) return { level: "ok", text: `Stopped: ${names(off, (t) => t.name)}.` };
  return { level: "bad", text: `Not stopped: ${names(still, (t) => `${t.name} (${t.why})`)}.${off.length ? ` Stopped: ${names(off, (t) => t.name)}.` : ""}` };
}
