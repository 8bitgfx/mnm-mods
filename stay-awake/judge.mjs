// When to keep the computer awake, and what to say about it. No clock, files or programs of its own, so it can be tested.
export const LOW = 20; // percent of battery under which the computer may sleep
export const HOURS = 2; // what the button gives

/** Whether there is a reason to stay awake: a run, or the user's own time that isn't over. */
export const wanted = ({ runs, until, now }) => runs > 0 || until > now;

/** `battery`: percent left while on battery, or null on mains power or when it can't be told. */
export const tooLow = (battery) => battery !== null && battery < LOW;

/** What macOS (`pmset -g batt`) says, as `battery` above. */
export function macBattery(text) {
  const percent = /'Battery Power'/.test(text) && /(\d+)%/.exec(text);
  return percent ? Number(percent[1]) : null;
}

/** What the Windows script in awake.mjs printed: "low <percent>", or "held <return value>", where 0 is a failure. */
export function windowsAnswer(text) {
  const [, word, n] = /^(low|held) (\d+)\s*$/.exec(text.trim()) ?? [];
  if (word === "low") return { battery: Number(n) };
  if (word === "held" && Number(n) !== 0) return { battery: null };
  throw new Error(word ? "Windows refused the call" : `PowerShell said: ${text.trim().split("\n")[0].slice(0, 120) || "nothing"}`);
}

/** `error`: why holding failed, if it did. `clock`: `until` as the user reads it. */
export function judge({ runs, until, now, battery = null, error = null, clock = "" }) {
  const say = (level, text, awake) => ({ level, text: text.slice(0, 200), data: { awake, runs, until: until > now ? until : null, battery } });
  if (!wanted({ runs, until, now })) return say("ok", "No run is on, so the computer may sleep", false);
  if (error) return say("bad", `Can't keep the computer awake: ${error}`, false);
  if (tooLow(battery)) return say("warn", `The battery is at ${battery}%, so the computer may sleep`, false);
  const why = [runs > 0 && `for ${runs} MnM run${runs === 1 ? "" : "s"}`, until > now && `until ${clock}, as you asked`].filter(Boolean);
  return say("ok", `Keeping the computer awake ${why.join(" and ")}`, true);
}
