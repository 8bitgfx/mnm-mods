// Is Docker itself well: the program, the engine, the context, WSL, memory and the disk image. Changes nothing and doesn't start anything.
import { execFile } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { docker, engineOff, program, rows, size } from "./docker.mjs";
import { line } from "./mask.mjs";

const win = process.platform === "win32";
// WSL writes two bytes for each letter.
const wsl = (args) => new Promise((done) => execFile(path.join(process.env.SystemRoot ?? "C:\\Windows", "System32", "wsl.exe"), args, { timeout: 10000, windowsHide: true, encoding: "buffer" }, (e, out) => { const b = out ?? Buffer.alloc(0); done(b.includes(0) ? b.toString("utf16le") : b.toString("utf8")); }));
/** The file that holds all of Docker's images and volumes, and the room left on its drive. */
export function diskImage() {
  const home = os.homedir(), places = win ? [path.join(process.env.LOCALAPPDATA ?? "", "Docker/wsl/disk/docker_data.vhdx"), path.join(process.env.LOCALAPPDATA ?? "", "Docker/wsl/data/ext4.vhdx")] : process.platform === "darwin" ? [path.join(home, "Library/Containers/com.docker.docker/Data/vms/0/data/Docker.raw")] : [];
  const file = places.find((p) => fs.existsSync(p)) ?? null, where = file ? path.dirname(file) : win ? path.parse(home).root : fs.existsSync("/var/lib/docker") ? "/var/lib/docker" : "/";
  let bytes = null, free = null, total = null;
  try { const s = fs.statSync(file); bytes = s.blocks && !win ? s.blocks * 512 : s.size; } catch { /* moved elsewhere in the settings, or Linux */ }
  try { const s = fs.statfsSync(where); free = s.bavail * s.bsize; total = s.blocks * s.bsize; } catch { /* unknown */ }
  return { found: !!file, bytes, free, total, drive: win ? path.parse(where).root.slice(0, 2) : where };
}
export async function doctor() {
  const checks = [], say = (level, what, fix = "") => checks.push({ level, what, fix }), v = await docker(["version", "--format", "{{json .}}"], { timeout: 15000 });
  if (v.missing) { say("bad", "There is no docker program on this computer", "Install Docker Desktop: https://docs.docker.com/get-started/get-docker/"); return { checks }; }
  let ver = null; try { ver = JSON.parse(v.out); } catch { /* engine off */ }
  const off = !v.ok && engineOff(v);
  if (v.ok && ver?.Server) say("ok", `${program()} ${ver.Client?.Version ?? ""} talks to engine ${ver.Server.Version} (${ver.Server.Os}/${ver.Server.Arch})`);
  else say("bad", v.late ? "The engine doesn't answer" : off ? "The engine isn't running" : `The engine gives an error: ${line(v.err)}`, off ? "The user has to start Docker Desktop. If it hangs at starting: quit it, run `wsl --shutdown`, start it again (that also stops other WSL systems, so ask first)." : "");
  const contexts = rows((await docker(["context", "ls", "--format", "{{json .}}"])).out), now = contexts.find((c) => c.Current === true || c.Current === "true");
  if (now) say(/^(ssh|tcp):/.test(now.DockerEndpoint ?? "") ? "warn" : "ok", `Context ${line(now.Name, 60)}${contexts.length > 1 ? `, of ${contexts.length}` : ""}`, /^(ssh|tcp):/.test(now.DockerEndpoint ?? "") ? "It works on another computer: be sure that is meant." : "");
  if (process.env.DOCKER_HOST) say("warn", "DOCKER_HOST is set, and goes before the context", "Unset it if that isn't meant.");
  if (win) {
    const list = (await wsl(["-l", "-v"])).split(/\r?\n/).map((l) => /^\s*\*?\s*(\S+)\s+(\S+)\s+(\d)\s*$/.exec(l)).filter(Boolean), d = list.find((m) => m[1] === "docker-desktop");
    if (d) say(d[3] === "2" ? "ok" : "warn", `WSL ${d[3]}: docker-desktop is ${d[2].toLowerCase()}`, d[3] === "2" ? "" : "wsl --set-version docker-desktop 2"); else say(v.ok ? "ok" : "warn", "WSL has no docker-desktop system; it may use Hyper-V");
    let conf = ""; try { conf = fs.readFileSync(path.join(os.homedir(), ".wslconfig"), "utf8"); } catch { /* defaults */ }
    say("ok", /^\s*memory\s*=/im.test(conf) ? `.wslconfig gives WSL ${line(/^\s*memory\s*=\s*(.+)$/im.exec(conf)[1], 20)} of memory` : "No memory limit in .wslconfig: WSL takes at most half of this computer's");
  }
  if (v.ok) {
    const i = await docker(["info", "--format", '{"cpus":{{json .NCPU}},"mem":{{json .MemTotal}},"driver":{{json .Driver}},"warnings":{{json .Warnings}},"running":{{json .ContainersRunning}},"root":{{json .SecurityOptions}}}']);
    try { const o = JSON.parse(i.out); say(o.mem < 3.5e9 ? "warn" : "ok", `Docker has ${o.cpus} processors and ${size(o.mem)} memory; ${o.running} containers run`, o.mem < 3.5e9 ? "That is little: raise it in .wslconfig or under Settings > Resources." : ""); for (const w of (o.warnings ?? []).slice(0, 4)) say("warn", line(w)); } catch { /* another engine */ }
    const p = await docker(["buildx", "version"]), c = await docker(["compose", "version", "--short"]);
    say(p.ok ? "ok" : "warn", p.ok ? `buildx ${line(p.out.split(" ")[1] ?? "", 30)}` : "There is no buildx, so builds are slow and have no secret mounts"); say(c.ok ? "ok" : "warn", c.ok ? `compose ${line(c.out, 30)}` : "There is no docker compose");
  }
  const d = diskImage();
  if (d.free !== null) say(d.free < 3e9 ? "bad" : d.free < 10e9 ? "warn" : "ok", `${d.bytes ? `Docker's disk image is ${size(d.bytes)}; ` : ""}${size(d.free)} free on ${d.drive}`, d.free < 10e9 ? "See `room` for what is safe to remove." : "");
  return { checks, disk: d };
}
