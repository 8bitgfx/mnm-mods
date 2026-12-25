// Git in a folder that may come from a stranger. Its own .git/config can name programs that a plain `git status` or `git diff` runs; here none of them does.
import { execFileSync } from "node:child_process";
import { onPath } from "./docker.mjs";

/** The environment for git in `root`, with every program that the folder's config names switched off. A diff needs --no-ext-diff and --no-textconv as well. Your own global settings, such as Git LFS, stay. */
export function quiet(root) {
  const env = { ...process.env, GIT_OPTIONAL_LOCKS: "0", GIT_NO_LAZY_FETCH: "1", GIT_TERMINAL_PROMPT: "0" };
  let n = Number(env.GIT_CONFIG_COUNT) || 0;
  const set = (key, value) => { env[`GIT_CONFIG_KEY_${n}`] = key; env[`GIT_CONFIG_VALUE_${n}`] = value; env.GIT_CONFIG_COUNT = String(++n); };
  set("core.fsmonitor", "false");
  set("core.hooksPath", "/dev/null");
  let named = [];
  try { named = execFileSync(onPath("git") ?? "git", ["-C", root, "config", "-z", "--show-scope", "--name-only", "--get-regexp", "^filter\\..*\\.(clean|process|required)$"], { env, encoding: "utf8", timeout: 15000, windowsHide: true, stdio: ["ignore", "pipe", "ignore"] }).split("\0"); } catch {} // it has none, or there is no git
  for (let i = 0; i + 1 < named.length; i += 2) if (named[i] === "local" || named[i] === "worktree") set(named[i + 1], named[i + 1].endsWith(".required") ? "false" : "");
  return env;
}
