// What the two answers of the colab command mean. No clock and no files of its own, so it can be tested.
const HOUR = 3600000, SHORT = 3; // hours of units left that are worth a warning
const number = (text, name) => { const m = new RegExp(`${name}:\\s*([\\d.,]+)`, "i").exec(text); return m ? Number(m[1].replaceAll(",", "")) : NaN; };
const span = (h) => (h < 1 ? `${Math.max(1, Math.round(h * 60))} minutes` : h < 48 ? `${Math.round(h)} hour${Math.round(h) === 1 ? "" : "s"}` : `${Math.round(h / 24)} days`);

/** `idleSince`: since when a GPU has been on without an MnM run, in ms, or null. Returns the status, and the new `idleSince`. */
export function judge({ sessions, usage, runs, idleSince = null, now }) {
  const balance = number(usage, "Current balance"), rate = number(usage, "Usage rate"), count = number(usage, "Active assignments");
  if ([balance, rate, count].some(Number.isNaN)) return { idleSince, level: "bad", text: "The colab command answered something this mod doesn't know" };
  const on = count > 0 || rate > 0 || !/No active sessions/i.test(sessions), gpu = on ? (/\b(?:H100|A100|L4|T4|V100|G4|P100|K80|TPU)\b/.exec(sessions)?.[0] ?? null) : null;
  const since = on && !runs ? idleSince ?? now : null, idle = since === null ? 0 : (now - since) / HOUR, left = rate > 0 ? balance / rate : null;
  const units = `${Math.floor(balance).toLocaleString("en-US")} units left`, what = gpu ?? "A Colab session";
  const data = { on, gpu, count: on ? Math.max(1, count) : 0, balance, rate, hoursLeft: left, idleHours: idle };
  const say = (level, text) => ({ level, text, data, idleSince: since });
  if (!on) return say("ok", `No GPU is on. ${units}.`);
  if (left !== null && left < SHORT) return say("warn", `${what} is on and your units last only about ${span(left)} more.`);
  if (idle > 1) return say("warn", `${what} has been on for ${span(idle)} without an MnM run. ${units}.`);
  return say("ok", `${what} is on${left === null ? "" : `, enough for about ${span(left)}`}. ${units}.`);
}
