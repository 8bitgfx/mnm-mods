// Looks at the free room every time, and at the caches a few times a day. Only looks: it removes and changes nothing outside its own data folder.
import { execFile } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { caches } from "./caches.mjs";
import { GB, HOUR, judge, remember } from "./judge.mjs";
import { measureAll } from "./measure.mjs";
import { read, write } from "./store.mjs";
import { TOOLS, whereIs } from "./tools.mjs";

const AGAIN = 6 * HOUR, BUDGET = 20000, SMALL = 20 * GB; // a smaller drive beside the home's is a recovery or boot part
const now = Date.now(), win = process.platform === "win32", home = os.homedir();
const inTime = (job, ms) => Promise.race([job, new Promise((ok) => setTimeout(ok, ms, null))]);

/** The letters of the fixed local drives. Asking takes a moment, so only with the caches. */
const letters = () => new Promise((done) => execFile(path.join(process.env.SystemRoot ?? "C:\\Windows", "System32/WindowsPowerShell/v1.0/powershell.exe"),
  ["-NoProfile", "-NonInteractive", "-Command", "[IO.DriveInfo]::GetDrives() | Where-Object DriveType -eq Fixed | ForEach-Object Name"], { timeout: 8000, windowsHide: true },
  (e, out) => done(e ? null : out.split(/\s+/).filter((d) => /^[A-Z]:\\$/i.test(d)))));

async function room(place, name) {
  const s = await inTime(fs.promises.statfs(place).catch(() => null), 3000);
  return s && s.blocks ? { name, free: s.bavail * s.bsize, total: s.blocks * s.bsize } : null;
}

const state = read(), old = state.sizes ?? {};
const list = caches({ env: process.env, home, platform: process.platform }), due = list.filter((c) => !(now - old[c.id]?.at < AGAIN));
if (due.length) {
  const [drives] = await Promise.all([win ? letters() : [], ...due.map(async (c) => { const dir = TOOLS[c.id] && await whereIs(TOOLS[c.id]); if (dir) c.dirs = [dir]; })]);
  if (drives) state.drives = drives;
  state.sizes = { ...old, ...await inTime(measureAll(due, old, BUDGET), BUDGET + 8000) };
}

const mine = win ? path.parse(home).root.toUpperCase() : home;
const others = (state.drives ?? []).filter((d) => d.toUpperCase() !== mine);
const disks = (await Promise.all([room(home, win ? mine.slice(0, 2) : "your disk"), ...others.map((d) => room(d, d.slice(0, 2)))])).filter((d, i) => d && (i === 0 || d.total >= SMALL));
let status;
if (!disks.length) status = { level: "bad", text: "The computer doesn't say how much room is left" };
else {
  const history = state.history ?? {};
  status = judge({ disks: disks.map((d) => ({ ...d, history: history[d.name] ?? [] })), caches: list.map(({ id, name, free }) => ({ id, name, free, bytes: state.sizes?.[id]?.bytes ?? 0, done: state.sizes?.[id]?.done ?? false })), now });
  state.history = Object.fromEntries(disks.map((d) => [d.name, remember(history[d.name] ?? [], { at: now, free: d.free })]));
}
write(state);
process.stdout.write(`${JSON.stringify(status)}\n`, () => process.exit()); // a disk that doesn't answer shouldn't keep it alive
