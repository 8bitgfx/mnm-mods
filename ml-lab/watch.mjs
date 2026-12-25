// Looks at jobs, GPU, leases, experiments and cloud, and says what matters most. Writes only in its own data folder; it never touches a job, a pod or a session.
import fs from "node:fs";
import { awakeSays, hold } from "./awake.mjs";
import * as cloud from "./skill/lib/cloud.mjs";
import { demo } from "./skill/lib/demo.mjs";
import { experimentRows, status, sweepRows } from "./skill/lib/gather.mjs";
import { judge as judgeGpu } from "./skill/lib/gpujudge.mjs";
import { jobs as listed, lookAll } from "./skill/lib/jobs.mjs";
import { cards } from "./skill/lib/gpujudge.mjs";
import { experiments } from "./skill/lib/ledger.mjs";
import * as leases from "./skill/lib/leases.mjs";
import { settle } from "./skill/lib/runner.mjs";
import { askGpus } from "./skill/lib/smi.mjs";
import { at, plain, read, write } from "./skill/lib/store.mjs";

const now = Date.now(), trouble = [];
/** One part that fails must not hide the others. */
const part = async (name, work, none = null) => { try { return await work(); } catch (e) { trouble.push(`${name}: ${plain(e.message, 100)}`); return none; } };

const [jobs, gpu, clouds, rows, sweeps] = await Promise.all([
  part("jobs", async () => { const got = await lookAll(read(at("known.json"), {}), now); write(at("known.json"), got.known); for (const j of listed()) settle(j, got.all.find((x) => x.data.name === j.name)?.data.state); return got.all; }, []),
  part("the GPU", async () => {
    const said = await askGpus();
    if (!said) return null;
    const { memory, status: s } = judgeGpu({ ...said, memory: read(at("gpu.json"), {}), now });
    write(at("gpu.json"), memory);
    return { ...s, leases: await part("leases", () => leases.state(cards(said.gpus).map((c) => ({ ...c, index: Number(c.index) })))) };
  }),
  part("the cloud", () => cloud.look({ now }), {}),
  part("the ledger", () => experimentRows(experiments()), []),
  part("sweeps", () => sweepRows(at("sweeps"), now), []),
]);
const on = !!read(at("settings.json"), {}).awake, running = jobs.filter((j) => j.data.state === "running" && !j.data.host).length;
const held = on && running ? await hold().catch((e) => ({ error: e.message })) : {};
const said = status({ jobs, gpu, leases: gpu?.leases, rows, sweeps, cloud: clouds, awake: awakeSays({ on, jobs: running, ...held }) });
if (trouble.length) Object.assign(said, { level: said.level === "bad" ? "bad" : "warn", text: `The lab couldn't look at ${trouble[0]}. ${said.text}`.slice(0, 200) });
// Beside the real data and never in it, so an agent that waits for a job can't be fooled by an example.
if (fs.existsSync(at("demo.json"))) said.data.demo = demo(now);
console.log(JSON.stringify(said));
