// Puts off the idle sleep for less than a minute, once. Changes no power settings; whatever it starts ends by itself.
import { execFile, spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { LOW, macBattery, tooLow, windowsAnswer } from "./judge.mjs";

const SECONDS = "50"; // the watch comes every 30

const run = (file, args) => new Promise((done, no) => execFile(file, args, { timeout: 20000, windowsHide: true }, (e, out, err) =>
  (e ? no(new Error(e.killed ? "it took too long" : (err || e.message).trim().split("\n")[0])) : done(out))));

// ES_SYSTEM_REQUIRED (1) without ES_CONTINUOUS "simply resets the idle timer", so nothing has to stay running. 0 back means it failed.
// https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-setthreadexecutionstate
// GetSystemPowerStatus fills 12 bytes: the first is 0 on battery, the third is the percent (255: unknown).
// https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-system_power_status
const SCRIPT = `
try {
  $k = Add-Type -PassThru -Namespace StayAwake -Name Kernel -ErrorAction Stop -MemberDefinition '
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
  if (!mac && process.platform !== "linux") throw new Error("this mod only knows Windows, macOS and Linux");
  const battery = mac ? macBattery(await run("pmset", ["-g", "batt"]).catch(() => "")) : linuxBattery();
  if (tooLow(battery)) return { battery };
  if (mac) await leave("caffeinate", ["-i", "-t", SECONDS]);
  // "sleep" is there for desktops that ignore "idle". It can also refuse a sleep the user asks for, while it holds.
  else await leave("systemd-inhibit", ["--what=idle:sleep", "--who=MnM", "--why=An MnM run is on", "sleep", SECONDS]);
  return { battery };
}
