// What the mod remembers between two looks: the sizes, the drives and the free room of the last day.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const file = path.join(process.env.MNM_MOD_DATA ?? os.tmpdir(), "disk-room.json");
export const read = () => { try { return JSON.parse(fs.readFileSync(file, "utf8")) ?? {}; } catch { return {}; } };
export const write = (state) => { fs.writeFileSync(`${file}.new`, JSON.stringify(state)); fs.renameSync(`${file}.new`, file); };
