// The three tools with a clean-up of their own, and how to ask them something. Only the commands below are ever run.
import { exec } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

export const TOOLS = {
  npm: { names: ["npm"], where: "config get cache", clean: "cache clean --force", inside: "_cacache" },
  uv: { names: ["uv"], where: "cache dir", clean: "cache prune", inside: "" },
  pip: { names: ["pip", "pip3"], where: "cache dir", clean: "cache purge", inside: "" },
};

/** The name this tool goes by here, or undefined when it isn't on the PATH. */
export function found({ names }) {
  const ends = process.platform === "win32" ? [".exe", ".cmd", ".bat"] : [""], dirs = (process.env.PATH ?? "").split(path.delimiter).filter(Boolean);
  return names.find((n) => dirs.some((d) => ends.some((e) => fs.statSync(path.join(d, n + e), { throwIfNoEntry: false })?.isFile())));
}

/** { ok, late, said, all }. Through a shell, because npm is a .cmd file on Windows. */
export const ask = (command, timeout) => new Promise((done) => exec(command, { timeout, windowsHide: true, maxBuffer: 1 << 26, env: { ...process.env, NO_COLOR: "1", NPM_CONFIG_UPDATE_NOTIFIER: "false", PIP_DISABLE_PIP_VERSION_CHECK: "1" } }, (e, out, err) => done({ ok: !e, late: !!e?.killed, said: out, all: `${out}\n${err}` })));

/** Where the tool itself says its cache is, which also knows its settings files. Null when it doesn't say. */
export async function whereIs(tool, timeout = 8000) {
  const name = found(tool);
  if (!name) return null;
  const { ok, said } = await ask(`${name} ${tool.where}`, timeout), dir = said.trim().split(/\r?\n/).at(-1).trim();
  return ok && path.isAbsolute(dir) ? path.join(dir, tool.inside) : null;
}
