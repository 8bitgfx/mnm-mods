// node --test disk-room/judge.test.mjs. Runs stand-ins for npm, uv and pip on a PATH of its own, never the real ones. The mod itself never runs this file.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import { caches } from "./caches.mjs";
import { fullIn, GB, HOUR, judge, remember } from "./judge.mjs";
import { sizeOf } from "./measure.mjs";

const NOW = 100 * HOUR, win = process.platform === "win32", tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "disk-room-")));
after(() => fs.rmSync(tmp, { recursive: true, force: true }));
const past = (free) => Array.from({ length: 24 }, (_, i) => ({ at: NOW - (24 - i) * HOUR / 2, free: free(12 - i / 2) })); // free(hours ago)
const disk = (free, more) => ({ name: "C:", free: free * GB, total: 900 * GB, history: [], ...more });
const level = (...disks) => judge({ disks, caches: [], now: NOW }).level;

test("warns under 30 GB or 5%, whichever is smaller, and is bad under 5 GB", () => {
  assert.deepEqual([level(disk(31)), level(disk(29)), level(disk(4.9))], ["ok", "warn", "bad"]);
  assert.deepEqual([level(disk(11, { total: 200 * GB })), level(disk(9, { total: 200 * GB }))], ["ok", "warn"]);
  const s = judge({ disks: [disk(200), disk(4, { name: "D:" })], caches: [], now: NOW });
  assert.deepEqual([s.level, s.text], ["bad", "Only 4.0 GB free on D:."]);
});
test("says when a disk is full only with a steady loss and enough samples", () => {
  const now = { at: NOW, free: 40 * GB }, steady = past((h) => (40 + h) * GB);
  assert.equal(Math.round(fullIn(steady, now) / HOUR), 40);
  assert.match(judge({ disks: [disk(40, { history: steady })], caches: [], now: NOW }).text, /full in about 40 hours/);
  assert.equal(level(disk(40, { history: steady })), "warn");
  assert.equal(fullIn(steady.slice(-10), now), null, "5 hours is too short");
  assert.equal(fullIn(past((h) => (h > 3 ? 90 : 40) * GB), now), null, "one download");
  assert.equal(fullIn(past(() => 30 * GB), now), null, "it grew");
  assert.equal(fullIn([...steady.slice(0, 11), steady.at(-1)].map((s, i) => (i < 11 ? { ...s, at: NOW - 24 * HOUR + i } : s)), now), null, "off for most of it");
});
test("the history stays short", () => {
  let h = [];
  for (let at = 0; at < 60 * HOUR; at += 60000) h = remember(h, { at, free: 1 });
  assert.ok(h.length <= 289 && h[0].at > 35 * HOUR);
});
test("caches are sorted, and an unfinished one makes it at least", () => {
  const c = (id, gb, done = true) => ({ id, name: id, bytes: gb * GB, done, free: null }), s = judge({ disks: [disk(200)], caches: [c("a", 1), c("b", 20, false), c("none", 0)], now: NOW });
  assert.deepEqual([s.text, s.data.caches.map((x) => x.id)], ["200 GB free on C:. Caches take at least 21 GB.", ["b", "a"]]);
});
test("knows the default places and the settings that move them", () => {
  const where = (platform, home, env = {}) => Object.fromEntries(caches({ env, home, platform }).map((c) => [c.id, c.dirs[0]]));
  const w = where("win32", "C:\\u", { LOCALAPPDATA: "C:\\u\\L" }), l = where("linux", "/u"), m = where("darwin", "/u");
  assert.deepEqual([w["hf-hub"], w.pip, w.uv, w.npm, w.ollama], ["C:\\u\\.cache\\huggingface\\hub", "C:\\u\\L\\pip\\Cache", "C:\\u\\L\\uv\\cache", "C:\\u\\L\\npm-cache\\_cacache", "C:\\u\\.ollama\\models"]);
  assert.deepEqual([l.pip, l.uv, l.npm, l.torch, l.pnpm], ["/u/.cache/pip", "/u/.cache/uv", "/u/.npm/_cacache", "/u/.cache/torch/hub", "/u/.local/share/pnpm/store"]);
  assert.deepEqual([m.pip, m.uv, m.yarn, m.playwright], ["/u/Library/Caches/pip", "/u/.cache/uv", "/u/Library/Caches/Yarn", "/u/Library/Caches/ms-playwright"]);
  const o = where("linux", "/u", { HF_HOME: "/big/hf", OLLAMA_MODELS: "/big/o" });
  assert.deepEqual([o["hf-hub"], o.ollama, where("linux", "/u", { HF_HOME: "/x", HF_HUB_CACHE: "~/h" })["hf-hub"]], ["/big/hf/hub", "/big/o", "/u/h"]);
});
test("counts a file once, follows no link out, and stops in time", async () => {
  const dir = path.join(tmp, "cache"), out = path.join(tmp, "out"), big = Buffer.alloc(1 << 20, 1);
  fs.mkdirSync(path.join(dir, "deep"), { recursive: true }); fs.mkdirSync(out);
  fs.writeFileSync(path.join(dir, "deep/a"), big); fs.writeFileSync(path.join(out, "b"), big);
  fs.linkSync(path.join(dir, "deep/a"), path.join(dir, "same"));
  fs.symlinkSync(out, path.join(dir, "link"), "junction");
  const s = await sizeOf(dir, Infinity);
  assert.ok(s.done && s.bytes >= 1 << 20 && s.bytes < 1.5 * (1 << 20), `${s.bytes}`);
  assert.equal((await sizeOf(dir, 0)).done, false);
  assert.deepEqual(await sizeOf(path.join(tmp, "no"), Infinity), { bytes: 0, done: true, exists: false });
});

/** Runs clean.mjs with only `tools` on the PATH: name -> [what it answers to "where", its exit code for the clean-up]. Each writes down what it was asked. */
function clean(id, tools) {
  const bin = fs.mkdtempSync(path.join(tmp, "bin-")), log = path.join(bin, "log"), data = path.join(bin, "data");
  fs.mkdirSync(data); fs.writeFileSync(path.join(data, "disk-room.json"), JSON.stringify({ sizes: { npm: { at: 1 }, uv: { at: 1 }, pip: { at: 1 } } }));
  for (const [name, [dir, code]] of Object.entries(tools)) {
    const file = path.join(bin, win ? `${name}.cmd` : name);
    fs.writeFileSync(file, win ? `@echo off\r\necho %*>>"${log}"\r\nif "%2"=="get" echo ${dir}\r\nif "%2"=="dir" echo ${dir}\r\nif "%2"=="get" exit /b 0\r\nif "%2"=="dir" exit /b 0\r\nexit /b ${code}\r\n` : `#!/bin/sh\necho "$*" >> "${log}"\ncase "$2" in get|dir) echo "${dir}"; exit 0;; esac\nexit ${code}\n`, { mode: 0o755 });
  }
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => k.toUpperCase() !== "PATH"));
  const r = spawnSync(process.execPath, [fileURLToPath(new URL("clean.mjs", import.meta.url)), id], { env: { ...env, PATH: bin, MNM_MOD_DATA: data }, encoding: "utf8" });
  return { ...JSON.parse(r.stdout.trim().split("\n").at(-1)), asked: fs.existsSync(log) ? fs.readFileSync(log, "utf8").trim().split(/\r?\n/).map((l) => l.trim()) : [], sizes: Object.keys(JSON.parse(fs.readFileSync(path.join(data, "disk-room.json"), "utf8")).sizes) };
}
test("a button runs only the tool's own clean-up, and has the cache measured again", () => {
  const dir = path.join(tmp, "npmcache"); fs.mkdirSync(path.join(dir, "_cacache"), { recursive: true });
  const npm = clean("npm", { npm: [dir, 0] });
  assert.equal(npm.level, "ok"); assert.match(npm.text, /^npm cleaned its cache/);
  assert.deepEqual([npm.asked, npm.sizes], [["config get cache", "cache clean --force"], ["uv", "pip"]]);
  assert.deepEqual(clean("uv", { uv: [dir, 0] }).asked, ["cache dir", "cache prune"]);
  assert.deepEqual(clean("pip", { pip3: [dir, 0] }).asked, ["cache dir", "cache purge"]);
});
test("a missing tool, an empty place and an error are said plainly", () => {
  const none = clean("uv", {});
  assert.deepEqual([none.level, none.text], ["warn", "There is no uv command on this computer, so nothing was removed."]);
  assert.deepEqual(clean("uv", { uv: [path.join(tmp, "nowhere"), 0] }).asked, ["cache dir"]);
  assert.equal(clean("pip", { pip: [tmp, 3] }).level, "bad");
  assert.equal(clean("rm", {}).level, "bad");
});
