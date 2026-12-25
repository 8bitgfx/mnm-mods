// Which ports are taken and by whom, on the host and inside a container. Only reads.
import { execFile } from "node:child_process";
import net from "node:net";
import path from "node:path";
import { docker, rows } from "./docker.mjs";
import { line } from "./mask.mjs";

const win = process.platform === "win32", sys = (f) => path.join(process.env.SystemRoot ?? "C:\\Windows", "System32", f);
const ask = (cmd, args) => new Promise((done) => execFile(cmd, args, { timeout: 8000, windowsHide: true, maxBuffer: 8e6 }, (e, out) => done(out ?? "")));

/** Lines of /proc/net/tcp and tcp6 to the addresses that listen. Pure. */
export function listeners(text) {
  const list = [];
  for (const l of String(text).split("\n")) {
    const m = /^\s*\d+:\s+([0-9A-F]{8}|[0-9A-F]{32}):([0-9A-F]{4})\s+\S+\s+0A\s/i.exec(l);
    if (!m) continue;
    const port = parseInt(m[2], 16), h = m[1].toUpperCase();
    // The kernel writes each group of 4 bytes with the last one first.
    const ip = h.length === 8 ? h.match(/../g).reverse().map((x) => parseInt(x, 16)).join(".") : /^0+$/.test(h) ? "::" : h === "00000000000000000000000001000000" ? "::1" : h.startsWith("0000000000000000FFFF0000") ? h.slice(24).match(/../g).reverse().map((x) => parseInt(x, 16)).join(".") : "ipv6";
    if (ip === "127.0.0.11") continue; // Docker's own name server
    if (!list.some((x) => x.ip === ip && x.port === port)) list.push({ ip, port });
  }
  return list;
}
export const loopback = (ip) => ip === "::1" || ip.startsWith("127.");
/** "0.0.0.0:8080->80/tcp, [::]:8080->80/tcp" as Docker writes it. Pure. */
export function published(text) {
  const list = [];
  for (const m of String(text ?? "").matchAll(/(\[[^\]]*\]|[\d.]+):(\d+)(?:-(\d+))?->(\d+)(?:-(\d+))?\/(\w+)/g)) {
    const n = Math.min(Number(m[3] ?? m[2]) - Number(m[2]), 30);
    for (let i = 0; i <= n; i++) { const p = { ip: m[1].replace(/[[\]]/g, ""), host: Number(m[2]) + i, inside: Number(m[4]) + i, proto: m[6] }; if (!list.some((x) => x.host === p.host && x.proto === p.proto)) list.push(p); }
  }
  return list;
}
/** Who holds a port of this computer: a container, else a program. null: free. */
export async function holder(port, except = "") {
  const ps = await docker(["ps", "--format", '{"name":{{json .Names}},"ports":{{json .Ports}}}']);
  const c = rows(ps.out).find((x) => x.name !== except && published(x.ports).some((p) => p.host === port));
  if (c) return { kind: "container", name: line(c.name, 80) };
  if (win) {
    const l = (await ask(sys("netstat.exe"), ["-ano", "-p", "TCP"])).split("\n").map((x) => x.trim().split(/\s+/)).find((x) => x[1]?.endsWith(`:${port}`) && /:0$/.test(x[2] ?? ""));
    if (l) { const name = /^"([^"]+)"/.exec((await ask(sys("tasklist.exe"), ["/FI", `PID eq ${Number(l[4])}`, "/FO", "CSV", "/NH"])).trim())?.[1]; return { kind: "program", name: line(name ?? "a program", 80), pid: Number(l[4]) }; }
    const kept = (await ask(sys("netsh.exe"), ["interface", "ipv4", "show", "excludedportrange", "protocol=tcp"])).split("\n").map((x) => /^\s*(\d+)\s+(\d+)/.exec(x)).find((x) => x && port >= Number(x[1]) && port <= Number(x[2]));
    return kept ? { kind: "reserved", name: `Windows, which keeps ports ${kept[1]} to ${kept[2]} for itself` } : null;
  }
  const out = process.platform === "darwin" ? await ask("lsof", ["-nP", `-iTCP:${port}`, "-sTCP:LISTEN", "-Fpc"]) : await ask("ss", ["-ltnpH", `sport = :${port}`]);
  if (out.trim()) return { kind: "program", name: line(/^c(.+)$/m.exec(out)?.[1] ?? /users:\(\("([^"]+)"/.exec(out)?.[1] ?? "a program", 80), pid: Number(/^p(\d+)$/m.exec(out)?.[1] ?? /pid=(\d+)/.exec(out)?.[1]) || null };
  return null;
}
export const answers = (port, host = "127.0.0.1") => new Promise((done) => { const s = net.connect({ port, host, timeout: 2000 }); const end = (v) => { s.destroy(); done(v); }; s.on("connect", () => end(true)).on("error", () => end(false)).on("timeout", () => end(false)); });
