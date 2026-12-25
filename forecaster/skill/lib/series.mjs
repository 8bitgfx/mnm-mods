// Reads the time series that series.py saved, for the dashboard. They are files somebody could have damaged, so each field is checked.
import fs from "node:fs";
import path from "node:path";
import { dataDir } from "./book.mjs";
const text = (x, n) => String(x ?? "").slice(0, n), n5 = (x) => (Number.isFinite(x) ? Number(x.toPrecision(5)) : null);
export function readSeries(folder) {
  const dir = path.join(dataDir(), folder);
  let names = [];
  try { names = fs.readdirSync(dir).filter((f) => f.endsWith(".json")).slice(0, 100); } catch {}
  return names.flatMap((f) => { try {
    const file = path.join(dir, f); if (fs.statSync(file).size > 500000) return [];
    const s = JSON.parse(fs.readFileSync(file, "utf8")), rows = (x, k) => (Array.isArray(x) ? x : []).map((r) => k.map((c, i) => (i ? n5(r[c]) : text(r[c], 19))));
    return [{ name: text(s.name, 60), at: text(s.at, 30), model: text(s.model, 30), verdict: text(s.verdict, 30), why: text(s.why, 300), coverage: n5(s.coverage), history: rows(s.history, ["t", "y"]).slice(-60), forecast: rows(s.forecast, ["t", "mid", "low", "high"]).slice(0, 40) }];
  } catch { return []; } }).sort((a, b) => (a.at < b.at ? 1 : -1)).slice(0, 4);
}
