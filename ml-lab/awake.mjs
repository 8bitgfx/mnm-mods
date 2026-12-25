// Puts off the idle sleep for a moment, once. Changes no power settings; whatever it starts ends by itself. Only used after the user turned it on.
// The same as in the mod "Stay awake"; each mod has to stand on its own.
import { execFile, spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const LOW = 20; // percent of battery under which the computer may sleep
const SECONDS = "90"; // the watch comes every 60
/** `battery`: percent left while on battery, or null on mains power or when it can't be told. */
export const tooLow = (battery) => battery !== null && battery < LOW;
/** What macOS (`pmset -g batt`) says, as `battery` above. */
export function macBattery(text) { const percent = /'Battery Power'/.test(text) && /(\d+)%/.exec(text); return percent ? Number(percent[1]) : null; }
/** What the Windows script printed: "low <percent>", or "held <return value>", where 0 is a failure. */
export function windowsAnswer(text) {
  const [, word, n] = /^(low|held) (\d+)\s*$/.exec(text.trim()) ?? [];
  if (word === "low") return { battery: Number(n) };
  if (word === "held" && Number(n) !== 0) return { battery: null };
  throw new Error(word ? "Windows refused the call" : `PowerShell said: ${text.trim().split("\n")[0].slice(0, 120) || "nothing"}`);
}
/** What to tell. `on`: the user turned it on. `jobs`: how many run. */
export function awakeSays({ on, jobs, battery = null, error = null }) {
  const say = (level, text, holding = false) => ({ on, holding, level, text: text.slice(0, 200) });
  if (!on) return say("ok", "The computer may fall asleep during a job");
  if (!jobs) return say("ok", "It stays awake while a job runs. None runs now");
  if (error) return say("warn", `Can't keep the computer awake: ${error}`);
  if (tooLow(battery)) return say("warn", `The battery is at ${battery}%, so the computer may sleep`);
  return say("ok", `Keeping the computer awake for ${jobs} job${jobs === 1 ? "" : "s"}`, true);
}

const run = (file, args) => new Promise((done, no) => execFile(file, args, { timeout: 20000, windowsHide: true }, (e, out, err) =>
  (e ? no(new Error(e.killed ? "it took too long" : (err || e.message).trim().split("\n")[0])) : done(out))));

// ES_SYSTEM_REQUIRED (1) without ES_CONTINUOUS "simply resets the idle timer", so nothing has to stay running. 0 back means it failed.
// https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-setthreadexecutionstate
// GetSystemPowerStatus fills 12 bytes: the first is 0 on battery, the third is the percent (255: unknown).
// https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-system_power_status
const SCRIPT = `
try {
  $k = Add-Type -PassThru -Namespace MlLab -Name Kernel -ErrorAction Stop -MemberDefinition '
    [DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);
    [DllImport("kernel32.dll")] public static extern bool GetSystemPowerStatus(byte[] status);'
  $s = New-Object byte[] 12
  if ($k::GetSystemPowerStatus($s) -and $s[0] -eq 0 -and $s[2] -lt ${LOW}) { "low $($s[2])" }
  else { "held $($k::SetThreadExecutionState(1))" }
} catch { "$_" }`;

const windows = async () => windowsAnswer(await run(
  path.join(process.env.SystemRoot ?? "C:\\Windows", "System32/WindowsPowerShell/v1.0/powershell.exe"), ["-NoProfile", "-NonInteractive", "-Command", SCRIPT]));

/** Starts a program that holds the computer awake until it ends. Fails when it ends at once. */
const leave = (file, args) => new Promise((done, no) => {
  const child = spawn(file, args, { detached: true, stdio: ["ignore", "ignore", "pipe"] });
  let said = "";
  child.stderr.on("data", (d) => { said += d; });
  child.on("error", (e) => no(new Error(e.code === "ENOENT" ? `this computer has no ${file} command` : e.message)));
  child.on("close", (code) => no(new Error(said.trim().split("\n")[0] || `${file} ended at once (${code})`)));
  setTimeout(() => { child.stderr.destroy(); child.unref(); done(); }, 1000);
});

function linuxBattery() {
  const root = "/sys/class/power_supply";
  try {
    for (const name of fs.readdirSync(root)) {
      const read = (what) => { try { return fs.readFileSync(path.join(root, name, what), "utf8").trim(); } catch { return ""; } };
      // scope is "Device" for the battery of a mouse or keyboard.
      if (read("type") === "Battery" && read("scope") !== "Device" && read("status") === "Discharging" && read("capacity")) return Number(read("capacity"));
    }
  } catch { /* no such folder: no battery to look at */ }
  return null;
}

/** Holds, unless the battery is low. Returns { battery }, or throws with the reason. */
export async function hold() {
  if (process.platform === "win32") return windows();
  const mac = process.platform === "darwin";
  if (!mac && process.platform !== "linux") throw new Error("the lab only knows Windows, macOS and Linux");
  const battery = mac ? macBattery(await run("pmset", ["-g", "batt"]).catch(() => "")) : linuxBattery();
  if (tooLow(battery)) return { battery };
  if (mac) await leave("caffeinate", ["-i", "-t", SECONDS]);
  // "sleep" is there for desktops that ignore "idle". It can also refuse a sleep the user asks for, while it holds.
  else await leave("systemd-inhibit", ["--what=idle:sleep", "--who=MnM", "--why=A job runs in ML Lab", "sleep", SECONDS]);
  return { battery };
}
