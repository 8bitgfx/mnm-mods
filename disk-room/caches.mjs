// Which caches there are, and where each tool keeps its own by default. Every place comes from the tool's own docs or source.
import path from "node:path";

/** `dirs`: where to look, given by `env`, `home` and `platform`. `free`: what the user can run to make room, or null where the tool has no command for it. */
export function caches({ env, home, platform }) {
  const win = platform === "win32", mac = platform === "darwin", p = win ? path.win32 : path.posix;
  const at = (base, ...more) => p.join(base.replace(/^~(?=$|[\\/])/, home), ...more);
  const local = env.LOCALAPPDATA || at(home, "AppData", "Local"), xdg = env.XDG_CACHE_HOME || at(home, ".cache"); // Hugging Face and torch use .cache on Windows too
  const system = (name) => (win ? null : mac ? at(home, "Library", "Caches", name) : at(xdg, name));
  const hf = env.HF_HOME || at(xdg, "huggingface");
  const pnpm = env.PNPM_HOME || (env.XDG_DATA_HOME ? at(env.XDG_DATA_HOME, "pnpm") : win ? at(local, "pnpm") : mac ? at(home, "Library", "pnpm") : at(home, ".local", "share", "pnpm"));
  const npm = env.npm_config_cache || env.NPM_CONFIG_CACHE || (win ? at(local, "npm-cache") : at(home, ".npm"));
  const ollama = env.OLLAMA_MODELS ? [env.OLLAMA_MODELS] : [at(home, ".ollama", "models"), ...(platform === "linux" ? ["/usr/share/ollama/.ollama/models"] : [])];
  return [
    { id: "hf-hub", name: "Hugging Face models and data", dirs: [env.HF_HUB_CACHE || at(hf, "hub")], free: "hf cache rm <name>" },
    { id: "hf-datasets", name: "Hugging Face prepared datasets", dirs: [env.HF_DATASETS_CACHE || at(hf, "datasets")], free: null },
    { id: "ollama", name: "Ollama models", dirs: ollama, free: "ollama rm <model>" },
    { id: "torch", name: "PyTorch hub", dirs: [at(env.TORCH_HOME || at(xdg, "torch"), "hub")], free: null },
    { id: "pip", name: "pip", dirs: [env.PIP_CACHE_DIR || (win ? at(local, "pip", "Cache") : env.XDG_CACHE_HOME ? at(xdg, "pip") : system("pip"))], free: "pip cache purge" },
    { id: "uv", name: "uv", dirs: [env.UV_CACHE_DIR || (win ? at(local, "uv", "cache") : at(xdg, "uv"))], free: "uv cache prune" },
    { id: "npm", name: "npm", dirs: [at(npm, "_cacache")], free: "npm cache clean --force" },
    { id: "npx", name: "npx", dirs: [at(npm, "_npx")], free: "npm cache npx rm --force" },
    { id: "pnpm", name: "pnpm", dirs: [at(pnpm, "store")], free: "pnpm store prune" },
    { id: "yarn", name: "Yarn 1", dirs: [env.YARN_CACHE_FOLDER || (win ? at(local, "Yarn", "Cache") : env.XDG_CACHE_HOME ? at(xdg, "yarn") : system(mac ? "Yarn" : "yarn"))], free: "yarn cache clean" },
    { id: "playwright", name: "Playwright browsers", dirs: [env.PLAYWRIGHT_BROWSERS_PATH || (win ? at(local, "ms-playwright") : mac ? system("ms-playwright") : at(home, ".cache", "ms-playwright"))], free: "npx playwright uninstall --all" },
    { id: "cargo", name: "Cargo packages", dirs: [at(env.CARGO_HOME || at(home, ".cargo"), "registry")], free: null },
    { id: "go", name: "Go modules", dirs: [env.GOMODCACHE || at((env.GOPATH || at(home, "go")).split(p.delimiter)[0], "pkg", "mod")], free: "go clean -modcache" },
    { id: "nuget", name: "NuGet packages", dirs: [env.NUGET_PACKAGES || at(home, ".nuget", "packages")], free: "dotnet nuget locals global-packages --clear" },
  ].map((c) => ({ ...c, dirs: c.dirs.map((d) => at(d)) }));
}
