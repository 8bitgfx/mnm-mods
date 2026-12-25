// What MnM made in Docker: how it is marked, listed and removed. Nothing without all three marks is ever touched.
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { docker, must, rows } from "./docker.mjs";
import { folder } from "./store.mjs";

const PREFIX = process.env.MNM_DECK_PREFIX ?? "mnm-";
/** More labels for everything it makes, such as "mnm.test=1". */
const EXTRA = (process.env.MNM_DECK_LABELS ?? "").split(",").filter(Boolean);
export const freshName = (kind) => `${PREFIX}${kind}-${randomBytes(3).toString("hex")}`;
export const extraLabels = () => EXTRA.flatMap((l) => ["--label", l]);
export const labels = (name, kind, seconds, more = {}) => ["--label", "mnm.deck=1", "--label", `mnm.deck.id=${name}`, "--label", `mnm.deck.kind=${kind}`, "--label", `mnm.deck.expires=${Math.floor(Date.now() / 1000) + seconds}`,
  ...Object.entries(more).flatMap(([k, v]) => ["--label", `mnm.deck.${k}=${v}`]), ...extraLabels()];

const F = ["mnm.deck.id", "mnm.deck.kind", "mnm.deck.expires", "mnm.deck.what", "mnm.deck.project"];
const FORMAT = `{"id":"{{.ID}}","name":"{{.Names}}","state":"{{.State}}","image":{{json .Image}},"ports":{{json .Ports}},"l":[${F.map((l) => `{{json (.Label "${l}")}}`).join(",")}]}`;
/** An image made from a sandbox hands its labels on to containers of the user. So the label must also name this very container. */
export const isOwn = (name, id) => !!id && name === id && name.startsWith(PREFIX);
export async function mine() {
  const r = await must(["ps", "-a", "--no-trunc", "--filter", "label=mnm.deck=1", "--format", FORMAT]);
  return rows(r.out).map(({ l, ...c }) => ({ ...c, label: l[0], kind: l[1], expires: Number(l[2]) || 0, what: l[3], project: l[4] })).filter((c) => isOwn(c.name, c.label));
}
export async function remove(list) {
  let gone = 0;
  for (const c of list) if ((await docker(["rm", "-f", "-v", c.id], { timeout: 40000 })).ok) gone++;
  return gone;
}
/** Networks that joined a sandbox to a service, once nobody is on them, and leftover images of a set-up step. */
async function rest(all) {
  const nets = await docker(["network", "ls", "--filter", "label=mnm.deck=1", "--format", "{{.Name}}"]);
  for (const n of nets.out.split("\n").filter((x) => x.startsWith(PREFIX))) {
    const service = await docker(["network", "inspect", n, "--format", '{{index .Labels "mnm.deck.for"}}']);
    if (service.ok && !all.some((c) => c.name === service.out.trim())) await docker(["network", "rm", n]);
  }
  const images = await docker(["images", "--filter", "label=mnm.deck.image=1", "--format", "{{.Repository}}"]);
  for (const i of new Set(images.out.split("\n").filter((x) => x.startsWith(`${PREFIX}setup-`)))) if (!all.some((c) => i.endsWith(c.name.slice(-6)))) await docker(["rmi", i]);
}
/** Removes what is past its time. Runs at the start of most commands, so nothing stays for long after an agent died. */
export async function sweep({ all = false } = {}) {
  const list = await mine(), now = Date.now() / 1000;
  const old = list.filter((c) => all || (c.expires && c.expires < now)), gone = await remove(old), left = list.filter((c) => !old.includes(c));
  await rest(left);
  try { // folders for results, of sandboxes that are gone for a day
    for (const d of fs.readdirSync(path.join(folder(), "labs"))) { const p = path.join(folder(), "labs", d); if (!left.some((c) => c.name === d) && Date.now() - fs.statSync(p).mtimeMs > 864e5) fs.rmSync(p, { recursive: true, force: true }); }
  } catch { /* none yet */ }
  return { gone, left, names: old.map((c) => c.name) };
}
