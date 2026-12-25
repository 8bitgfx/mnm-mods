// Reads the desk's records and says how things stand. The only network use: public prices of positions that are open on paper. No orders, ever.
import path from "node:path";
import { judge } from "./judge.mjs";
import * as B from "./skill/book.mjs";
import { all, home, list, mark, papers, read, write } from "./skill/store.mjs";

/** How many different tries the ledger holds. Files never change, so each is read once. */
function count(root) {
  const file = path.join(root, "watch-tries.json"), was = read(file, {}), now = {}; let fresh = false;
  for (const f of list(path.join(root, "ledger"))) { now[f] = was[f] ?? (fresh = true, (read(path.join(root, "ledger", f))?.trials ?? []).map((t) => String(t.key).slice(0, 10))); }
  if (fresh) write(file, JSON.stringify(now));
  return new Set(Object.values(now).flat()).size;
}
const records = (root) => ({
  verdicts: all(path.join(root, "verdicts")).filter((v) => typeof v.id === "string"), papers: papers(root), prices: read(path.join(root, "prices.json"), {}), limits: read(path.join(root, "limits.json"), {}),
  targets: Object.fromEntries(all(path.join(root, "targets")).map((t) => [t.strategy, t])), graves: all(path.join(root, "graveyard")), datasets: all(path.join(root, "data")), tries: count(root),
});

let status;
try {
  const root = home(), now = Date.now(), r = records(root), { prices, failed } = await mark(root, r.papers, now, B);
  status = judge({ records: { ...r, prices }, now, failed });
} catch (e) { status = { level: "bad", text: `Quant Desk couldn't look: ${String(e.message).slice(0, 150)}` }; }
console.log(JSON.stringify(status));
