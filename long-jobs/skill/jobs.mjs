// Adds a job to the Long jobs mod, marks it done, or lists them. This file is copied next to the skill, so it stands alone.
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";

const folder = path.join(process.env.MNM_HOME || path.join(os.homedir(), ".mnm"), "mods-data", "long-jobs", "jobs");
const stop = (why) => { console.error(why); process.exit(1); };
const alive = (pid) => { try { process.kill(pid, 0); return true; } catch (e) { return e.code !== "ESRCH"; } }; // signal 0 only asks
const all = () => (fs.existsSync(folder) ? fs.readdirSync(folder) : []).filter((f) => f.endsWith(".json")).flatMap((f) => { try { return [{ file: path.join(folder, f), job: JSON.parse(fs.readFileSync(path.join(folder, f), "utf8")) }]; } catch { return []; } });
const save = (file, job) => { fs.mkdirSync(folder, { recursive: true }); fs.writeFileSync(`${file}.tmp`, JSON.stringify(job)); fs.renameSync(`${file}.tmp`, file); };
const whole = (text, what) => (text === undefined ? undefined : /^[1-9]\d{0,14}$/.test(text) ? Number(text) : stop(`${what} has to be a whole number above 0`));
const USE = `node jobs.mjs add --name <name> --log <file> [--pid <n>] [--total <steps>] [--quiet <minutes>]
node jobs.mjs done <name>
node jobs.mjs list`;

let args;
try { args = parseArgs({ allowPositionals: true, options: Object.fromEntries(["name", "log", "pid", "total", "quiet"].map((o) => [o, { type: "string" }])) }); } catch (e) { stop(`${e.message}\n${USE}`); }
const { values: o, positionals: [what, ...rest] } = args, name = (o.name ?? rest.join(" ")).trim(), old = all().find((x) => x.job.name === name);

if (what === "add") {
  if (!name || !o.log) stop(USE);
  if (name.length > 40) stop("Take a name of at most 40 characters");
  const pid = whole(o.pid, "--pid"), log = path.resolve(o.log);
  if (pid && !alive(pid)) stop(`There is no process ${pid} here. In Git Bash $! is another number: take $(cat /proc/$!/winpid). For a job in WSL, a container or on another computer leave --pid out.`);
  if (old && !old.job.done && old.job.pid && old.job.pid !== pid && alive(old.job.pid)) stop(`"${name}" is a job that still runs. Take another name.`);
  save(old?.file ?? path.join(folder, `${crypto.createHash("sha256").update(name).digest("hex").slice(0, 16)}.json`), { name, log, pid, total: whole(o.total, "--total"), quiet: whole(o.quiet, "--quiet") ?? 15, added: Date.now() });
  console.log(`Watching "${name}": ${log}${fs.existsSync(log) ? "" : " (not there yet)"}`);
} else if (what === "done") {
  if (!old) stop(`There is no job "${name}"`);
  save(old.file, { ...old.job, done: Date.now() });
  console.log(`"${name}" is marked done`);
} else if (what === "list") {
  for (const { job } of all()) console.log(`${job.name}${job.done ? " (done)" : ""}: ${job.log}`);
  if (!all().length) console.log("No jobs");
} else stop(USE);
