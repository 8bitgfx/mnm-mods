// What the answers of nvidia-smi mean. No clock and no files of its own, so it can be tested.
const MINUTE = 60000, KEEP = 180 * MINUTE, GAP = 10 * MINUTE; // after a gap nobody knows what the GPU did, so idle time starts again
const FULL = 95, HOT = 85, HELD = 25, BUSY = 5, IDLE = 30;
const POINTS = 1440; // for all GPUs together, so the answer stays far under MnM's 50 KB
export const GPU_FIELDS = "uuid,index,name,memory.used,memory.total,utilization.gpu,temperature.gpu", APP_FIELDS = "gpu_uuid,used_memory,process_name";

const rows = (csv) => csv.split(/\r?\n/).filter((l) => l.trim()).map((l) => l.split(",").map((c) => c.trim()));
/** "[N/A]", "[Not Supported]" and the like become null. */
const number = (text) => (/^\d+(\.\d+)?$/.test(text ?? "") ? Number(text) : null);
const gb = (mib) => (mib / 1024).toFixed(1);
const span = (ms) => { const m = Math.round(ms / MINUTE); return m < 120 ? `${m} minutes` : `${Math.floor(m / 60)} hours`; };

/** The programs that hold the most memory on one GPU, without their folders. Empty when nvidia-smi doesn't tell. */
function holders(apps, uuid) {
  const sum = new Map();
  for (const [gpu, used, ...rest] of apps) {
    const name = rest.join(",").split(/[\\/]/).at(-1), mib = number(used);
    if (gpu === uuid && mib && name && !name.startsWith("[")) sum.set(name, (sum.get(name) ?? 0) + mib);
  }
  return [...sum].sort((a, b) => b[1] - a[1]).slice(0, 3).map(([name, mib]) => ({ name: name.slice(0, 40), gb: gb(mib) }));
}

/** `gpus` and `apps`: what nvidia-smi said. `memory`: what the last call gave back. Returns the status and the new memory. */
export function judge({ gpus, apps = "", memory = {}, now }) {
  const found = rows(gpus).filter((r) => r.length === GPU_FIELDS.split(",").length), programs = rows(apps), next = {};
  if (!found.length) return { memory, status: { level: "bad", text: "nvidia-smi found no NVIDIA GPU" } };
  const list = found.map(([uuid, index, full, ...values]) => {
    const [used, total, load, temp] = values.map(number).map((v) => v && Math.round(v)), mem = used !== null && total ? Math.round((used / total) * 1000) / 10 : null;
    const key = uuid.startsWith("GPU-") ? uuid : index, was = memory[key] ?? {};
    const points = (was.points ?? []).filter(([at]) => at < now && now - at <= KEEP);
    const idle = mem > HELD && load !== null && load < BUSY, seen = now - (points.at(-1)?.[0] ?? 0) <= GAP;
    const since = idle ? (seen && was.idleSince) || now : null;
    points.push([now, mem === null ? null : Math.round(mem), load]);
    next[key] = { idleSince: since, points: points.slice(-KEEP / MINUTE) };

    const name = `${found.length > 1 ? `GPU ${index}, ` : ""}${full.replace(/^NVIDIA (GeForce )?/, "")}`, top = holders(programs, uuid);
    const facts = [mem !== null && `${gb(used)} of ${Math.round(total / 1024)} GB used`, temp !== null && `${temp} °C`, load !== null && `${load}% busy`].filter(Boolean).join(", ");
    const notes = [
      mem > FULL && "Memory is almost full",
      temp >= HOT && "It is very hot",
      since !== null && now - since > IDLE * MINUTE && `Memory is held, but it has done almost nothing for ${span(now - since)}`,
    ].filter(Boolean).join(". ");
    const history = next[key].points.slice(-Math.floor(POINTS / found.length)).map(([at, ...both]) => [Math.round((now - at) / MINUTE), ...both]);
    return {
      name, level: !facts ? "bad" : notes ? "warn" : "ok", note: facts ? notes : "nvidia-smi gives no numbers for it", facts,
      used: mem === null ? null : gb(used), free: mem === null ? null : Number(gb(total - used)), total: mem === null ? null : Math.round(total / 1024), mem, load, temp, programs: top, history,
    };
  });
  const rank = ["bad", "warn", "ok"], worst = [...list].sort((a, b) => rank.indexOf(a.level) - rank.indexOf(b.level));
  let text = "", said = 0;
  for (const g of worst) {
    const one = `${g.name}: ${[g.note, g.facts].filter(Boolean).join(". ")}`;
    if (said && text.length + one.length > 180) break;
    text += (said++ ? "; " : "") + one;
  }
  if (said < list.length) text += `; ${list.length - said} more`;
  return { memory: next, status: { level: worst[0].level, text: text.slice(0, 200), data: { gpus: list.map(({ facts, ...g }) => g) } } };
}
