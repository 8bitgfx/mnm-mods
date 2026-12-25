// A lock between processes that a crash can't leave shut. No built-in of Node locks a file, so this one goes by numbers:
// whoever creates the next number holds it. Taking over from a dead holder is the same exclusive create, so two can't both win.
import fs from "node:fs";
import path from "node:path";
import { alive, list, sleep } from "./store.mjs";

const LONG = 60000; // the work under the lock takes milliseconds: later its process id belongs to somebody else
const numbers = (dir) => list(dir).filter((f) => /^\d+$/.test(f)).map(Number).sort((a, b) => a - b);

function free(dir, n) {
  const file = path.join(dir, String(n));
  try {
    const text = fs.readFileSync(file, "utf8"), age = Date.now() - fs.statSync(file).mtimeMs;
    if (text === "done") return true;
    const pid = Number(text);
    return pid ? !alive(pid) || age > LONG : age > 5000; // empty: created this very moment, or its writer died
  } catch { return false; } // gone: somebody is ahead, look again
}

/** Runs `work` while nobody else with the same `dir` does. */
export async function locked(dir, work, patience = 20000) {
  fs.mkdirSync(dir, { recursive: true });
  const until = Date.now() + patience;
  for (;;) {
    const all = numbers(dir), top = all.at(-1) ?? 0;
    if (!top || free(dir, top)) {
      const mine = top + 1, file = path.join(dir, String(mine));
      let got = false;
      try { fs.writeFileSync(file, String(process.pid), { flag: "wx" }); got = true; } catch (e) { if (!["EEXIST", "EPERM", "EACCES", "EBUSY"].includes(e.code)) throw e; }
      if (got && numbers(dir).at(-1) === mine) {
        try {
          for (const n of numbers(dir)) if (n < mine) fs.rmSync(path.join(dir, String(n)), { force: true });
          return await work();
        } finally { fs.writeFileSync(file, "done"); }
      }
      if (got) fs.rmSync(file, { force: true }); // a slow start: newer ones came and tidied up meanwhile
    }
    if (Date.now() > until) throw new Error("The lab's lock stayed taken. Try again");
    await sleep(5 + Math.random() * 25);
  }
}
