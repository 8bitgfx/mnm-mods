// Talks to RunPod's REST API v2, with the key that MnM puts in the environment (`needs` in mod.json). The key goes only into the Authorization header; no error text here repeats what a program or a server said.
// v1 (rest.runpod.io) is gone: https://docs.runpod.io/api-reference-v2/migrate-from-v1.md. All fields: https://api.runpod.io/v2/openapi.json

const NAME = "RUNPOD_API_KEY";
const said = (message) => Object.assign(new Error(message), { plain: true });
const NO_KEY = { level: "warn", text: `Add your RunPod key: ⋯ > Keys, name it ${NAME}` };

/** Another address is only for tests, and only over https or on this computer: the key goes there. */
function base() {
  const url = process.env.MNM_RUNPOD_API || "https://api.runpod.io/v2";
  if (!/^(https:\/\/|http:\/\/127\.0\.0\.1[:/])/.test(url)) throw said("MNM_RUNPOD_API must begin with https:// or http://127.0.0.1");
  return url.replace(/\/$/, "");
}
const WHY = { 401: "RunPod doesn't accept your key. Save a new one under ⋯ > Keys", 403: "Your RunPod key isn't allowed to do this", 409: "RunPod says it can't be stopped now", 429: "RunPod got too many requests. It works again soon" };

async function ask(where, { signal, ...how }) {
  let r;
  try {
    r = await fetch(base() + where, { ...how, redirect: "error", signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]), headers: { Authorization: `Bearer ${process.env[NAME].trim()}`, "Content-Type": "application/json" } });
    if (r.ok) return await r.json();
  } catch (e) {
    if (e.plain) throw e;
    throw said(r ? "RunPod answered something this mod doesn't know" : "Can't reach RunPod. Check your internet connection");
  }
  throw Object.assign(said(WHY[r.status] ?? `RunPod has a problem (error ${r.status})`), { status: r.status });
}

/** Every pod, also those of clusters, because they cost too: https://docs.runpod.io/api-reference-v2/pods/list-pods.md */
export async function pods(signal) {
  const all = [];
  for (let cursor, page = 0; page < 20; page++) {
    const got = await ask(`/pods?includeClusterPods=true${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`, { signal });
    if (!Array.isArray(got?.pods)) throw said("RunPod answered something this mod doesn't know");
    all.push(...got.pods);
    if (!got.pagination?.hasNextPage) break;
    cursor = got.pagination.nextCursor;
  }
  return all;
}
/** Only a pod asked for by itself has `runtime`: its uptime and GPU use. Null when that can't be had. */
export const runtime = (id, signal) => ask(`/pods/${encodeURIComponent(id)}`, { signal }).then((p) => p?.runtime ?? null, () => null);
/** { balanceAmount, billingMode }, or null when this key may not read it: https://docs.runpod.io/api-reference-v2/billing/get-the-account-balance.md */
export const balance = (signal) => ask("/billing/balance", { signal }).catch((e) => { if ([403, 404].includes(e.status)) return null; throw e; });
/** https://docs.runpod.io/api-reference-v2/pods/trigger-a-pod-state-transition.md */
export const stop = (id, signal) => ask(`/pods/${encodeURIComponent(id)}/action`, { method: "POST", body: JSON.stringify({ action: "stop" }), signal });

/** Runs `work` with a key, for at most `limit` ms, and prints the one line MnM reads. */
export async function main(limit, work) {
  let status;
  try { status = process.env[NAME]?.trim() ? await work(AbortSignal.timeout(limit)) : NO_KEY; }
  catch (e) { status = { level: "bad", text: e.plain ? e.message : "This mod ran into a problem of its own" }; }
  console.log(JSON.stringify(status));
}
