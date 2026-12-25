// Why a container is down, restarting, unhealthy or unreachable, from facts already collected. Pure: no clock, no files, no Docker.
// Each finding: id, sure (0 to 100), cause, evidence (lines), fix. What is merely worth knowing goes in notes and is never called a problem.
import { loopback } from "./ports.mjs";

export function exitMeaning(code) {
  const known = { 0: "ended normally", 1: "the program ended with an error of its own", 2: "wrong use of a command, or an error of the program", 125: "Docker itself could not start it", 126: "the command was found but can't be run (no right to execute, or a folder)",
    127: "the command was not found", 134: "the program gave up by itself (abort)", 137: "killed at once (signal 9): out of memory, or stopped the hard way", 139: "crashed on a wrong memory access (signal 11)", 143: "asked to stop (signal 15), as docker stop does", 255: "ended with an error, or Docker itself went away under it" };
  return known[code] ?? (code > 128 && code < 160 ? `ended by signal ${code - 128}` : "the program ended with an error of its own");
}
/** From the program's own words: [id, sure, pattern, cause, fix]. The first group of the pattern is put in place of $1. */
const WORDS = [
  ["arch", 97, /exec format error/i, "The image or program is made for another kind of processor, or the start script has no #! line", "Build or pull for this computer: --platform linux/$ARCH. For a script: put #!/bin/sh on its first line."],
  ["crlf", 97, /(?:\\r|\^M|\r)['"’]?: (?:no such file|bad interpreter|not found)|env: ['‘]?\S+(?:\\r|\r)|illegal option -\s*$|: not found\s*\r|set: -\r/i, "The start script has Windows line endings, so Linux looks for a program whose name ends in an invisible character", "Save the script with LF endings, add `*.sh text eol=lf` to .gitattributes, and build again."],
  ["dependency", 88, /(?:ECONNREFUSED|connection refused|could not connect to server|can't connect to (?:mysql|local)|connection to server at|failed to connect to|no such host|getaddrinfo (?:ENOTFOUND|EAI_AGAIN)|name or service not known|temporary failure in name resolution|could not translate host name)(.*)/i, "It gave up because something it needs could not be reached", "Give that service a health check and use `depends_on: {<service>: {condition: service_healthy}}`, or let the program try again. Inside a container use the service's name, not localhost."],
  ["module", 90, /(?:ModuleNotFoundError: No module named|ImportError: cannot import name|Cannot find module|Error: Cannot find package|ClassNotFoundException:|error while loading shared libraries:)\s*['"]?([^'"\s:]+)/i, "The image lacks something the program needs: $1", "Add it to the image: install the dependency, or check COPY, WORKDIR and .dockerignore. Then build again."],
  ["envmissing", 88, /(superuser password is not specified|database is uninitialized and password option is not specified|(?:environment variable|env var|variable)\s+\S+\s+(?:is |was )?(?:not set|required|missing|must be set)|missing required env\w*|KeyError: '[A-Z][A-Z0-9_]+')/i, "A setting it can't do without is missing", "Pass the variable with -e NAME or under environment: in the compose file."],
  ["disk", 92, /no space left on device/i, "The disk of Docker is full", "Look at `room` for what is safe to remove, and at how full the drive is."],
  ["inuse", 86, /(?:EADDRINUSE|address already in use)(.*)/i, "Inside the container two programs want the same port", "Start only one of them, or give one another port."],
  ["rights", 82, /(?:permission denied|EACCES|operation not permitted|read-only file system)(.*)/i, "It may not read, write or run something", "Give the files the right owner in the image (COPY --chown), make the script executable (chmod +x), or mount the folder writable if it has to write there."],
  ["heap", 90, /(JavaScript heap out of memory|java\.lang\.OutOfMemoryError|MemoryError\b|cannot allocate memory)/i, "The program itself ran out of the memory it was allowed", "Raise the program's own limit and the container's together, or make it use less."],
  ["config", 70, /((?:invalid|unknown|unrecognized) (?:option|argument|flag|configuration)\b.*|\[emerg\].*|(?:syntax|parse) error.*)/i, "Its settings or command line are wrong", "Correct what the line names."],
];
const LOUD = /error|fatal|panic|exception|traceback|failed|cannot|can't|denied|refused|not found|no such|killed|emerg|critical/i;
/** The lines that say something: loud ones, and the very last. */
export function useful(log, count = 8) {
  const keep = new Set();
  for (let i = log.length - 1; i >= 0 && keep.size < count - 2; i--) if (LOUD.test(log[i])) keep.add(i);
  for (let i = Math.max(0, log.length - 2); i < log.length; i++) keep.add(i);
  return [...keep].sort((a, b) => a - b).map((i) => log[i]);
}
const mb = (n) => (n >= 1024 ** 3 ? `${(n / 1024 ** 3).toFixed(1)} GB` : `${Math.round(n / 1024 ** 2)} MB`);
const ago = (ms) => (ms < 1500 ? "a second" : ms < 120e3 ? `${Math.max(0, Math.round(ms / 1000))} seconds` : ms < 72e5 ? `${Math.round(ms / 6e4)} minutes` : ms < 1728e5 ? `${Math.round(ms / 36e5)} hours` : `${Math.round(ms / 864e5)} days`);

/** f: see facts() in why.mjs. */
export function diagnose(f) {
  const found = [], notes = [], add = (id, sure, cause, evidence, fix) => { if (!found.some((x) => x.id === id)) found.push({ id, sure, cause, evidence: evidence.filter(Boolean), fix }); };
  const err = f.error ?? "", log = f.log ?? [], running = f.state === "running", never = f.state === "created", looping = f.state === "restarting" || (running && f.restarts >= 3 && f.upMs < 600e3);
  const down = !running && !(f.state === "paused"), code = f.exitCode;
  const said = `State: ${f.state}${down && !never ? `, exit code ${code}: ${exitMeaning(code)}` : ""}${f.restarts ? `, restarted ${f.restarts} times` : ""}`;
  const stopped = down && !never && !looping && [0, 143, 130].includes(code) && !f.oom;
  const sick = running && !looping && f.health === "unhealthy";
  const troubled = (down && !stopped) || looping || sick || !!f.oom;

  if (f.state === "paused") add("paused", 100, "It is paused, so it answers nothing", [said], `Whoever paused it can go on with: docker unpause ${f.name}`);
  // Out of memory
  if (f.oom && running && !looping) add("oomchild", 95, `Memory ran out${f.memory ? ` at the limit of ${mb(f.memory)}` : ""}: Linux killed a program inside, while the container itself goes on`, [said, "Docker recorded OOMKilled: true on a container that still runs"], "Look in its log for what stopped. Give it more memory, or run less at once in it.");
  else if (f.oom) add("oom", 99, `Out of memory: Linux killed it${f.memory ? ` at its limit of ${mb(f.memory)}` : ". It has no limit of its own, so all of Docker's memory was used up"}`, [said, "Docker recorded OOMKilled: true"], f.memory ? "Give it more memory (--memory, or mem_limit in compose), or make the program use less. Measure its peak with `lab` first." : "Set a limit on the greedy container, or give Docker more memory (.wslconfig on Windows, Settings > Resources on a Mac).");
  else if (code === 137 && down) add("killed", 45, f.memory ? "It was killed from outside: stopped the hard way, or the memory ran out in a child process" : "It was killed from outside: stopped the hard way, or Docker as a whole ran out of memory", [said, "Docker did not record that it ran out of memory"], "If nobody stopped it: watch its memory while it runs. If `docker stop` did it, the program ignores the stop signal: handle SIGTERM, or start it with --init.");

  // Ports it could not get
  const clash = /port is already allocated|address already in use|ports are not available|only one usage of each socket|access permissions/i.test(err), named = /:(\d+)(?: failed| ->|: bind)/.exec(err)?.[1];
  for (const h of f.holders ?? []) {
    if (!never && !clash) continue;
    if (named && clash && Number(named) !== h.port) continue;
    const who = h.kind === "container" ? `the container ${h.name}` : h.kind === "reserved" ? h.name : `the program ${h.name}${h.pid ? ` (process ${h.pid})` : ""}`;
    add("port", clash ? 99 : 90, `Port ${h.port} of this computer is taken by ${who}`, [said, clash ? `Docker said: ${err}` : "It was made but never started, and the port it asks for is in use"], `Use another port, for example -p ${h.port + 1}:${h.inside}, or ask the user whether ${h.kind === "container" ? "that container" : "that program"} may stop.`);
  }
  if (clash && !found.some((x) => x.id === "port")) add("port", 90, `Port ${named ?? "it asks for"} was taken when it was started; now it is free`, [`Docker said: ${err}`], `Start it again: docker start ${f.name}`);

  // The start command and its script
  const e = f.entry, missing = /no such file or directory|executable file not found|not found in \$PATH/i.test(err) || log.slice(-3).some((l) => /^exec \S+: no such file or directory/i.test(l));
  if (e?.crlf && (down || looping)) add("crlf", 99, `The start script ${e.path} has Windows line endings, so Linux can't find the program its first line names`, [said, `The file starts with ${e.shebang} followed by a carriage return`, log.at(-1)], "Save the script with LF endings, add `*.sh text eol=lf` to .gitattributes, and build again.");
  else if ((down || looping) && missing) {
    if (e?.found && e.shebang) add("interpreter", 95, `The start script ${e.path} is there, but the program that its first line names (${e.shebang.replace(/^#!\s*/, "")}) isn't in the image`, [said, err || log.at(-1)], "Use a shell that the image has (#!/bin/sh on Alpine), or install the one it names.");
    else if (e?.found) add("loader", 80, `${e.path} is there, but what it needs to run is not: it was built for another Linux (glibc against musl) or another processor`, [said, err || log.at(-1)], "Build it in the same kind of image as it runs in, or as a static program.");
    else if (/mount|not a directory/i.test(err) && !/exec:/.test(err)) add("mount", 90, "Something that has to be mounted isn't there", [said, `Docker said: ${err}`], "Check the path on the left of the mount.");
    else add("nocommand", 97, `The command it has to start isn't in the image: ${/exec: "([^"]+)"/.exec(err)?.[1] ?? e?.path ?? f.path}`, [said, err ? `Docker said: ${err}` : log.at(-1)], "Check the spelling, COPY and WORKDIR. A mount over the folder hides what the image had there.");
  }
  if (/permission denied/i.test(err) && /exec/i.test(err)) add("notexec", 96, `The start command may not be run: ${/exec: "([^"]+)"/.exec(err)?.[1] ?? f.path}`, [said, `Docker said: ${err}`], "Make it executable in the Dockerfile: COPY --chmod=755, or RUN chmod +x.");
  if (/not a directory|is a directory|mounting .* to rootfs/i.test(err)) add("mount", 95, "A mount doesn't fit: a file on one side and a folder on the other. Docker makes an empty folder when the file on the left doesn't exist", [said, `Docker said: ${err}`], "Remove the empty folder it made, put the real file there, and start again.");
  for (const m of f.mounts ?? []) if (m.type === "bind" && m.exists === false) (troubled || never ? add : (id, s, cause) => notes.push(cause))("mountgone", 78, `The folder or file it mounts is not on this computer: ${m.source}`, [said, `It should appear at ${m.target}`], "Correct the path, or make the file. Give full paths.");
    else if (m.type === "bind" && m.empty && troubled) add("mountempty", 62, `What it mounts at ${m.target} is an empty folder: ${m.source}`, [said, "Docker makes such an empty folder by itself when the path is wrong"], "Check the path. An empty mount also hides the files the image had there.");
  if (f.imageArch && f.hostArch && f.imageArch !== f.hostArch) (down && !stopped ? add : (id, s, cause) => notes.push(cause))("arch", /exec format/i.test(`${err} ${log.join(" ")}`) ? 99 : 40, `The image is for ${f.imageArch} and this computer is ${f.hostArch}`, [said, log.at(-1)], `Get or build it for linux/${f.hostArch}.`);

  // Its own words. Old errors in the log of one that runs well are no problem.
  if (troubled || never) for (const [id, sure, re, cause, fix] of WORDS) {
    for (let i = log.length - 1; i >= 0; i--) {
      const m = re.exec(log[i]);
      if (!m) continue;
      const late = log.length - i <= 12;
      add(id, late ? sure : sure - 30, cause.replace("$1", m[1] ?? ""), [said, `It said: ${log[i]}`], fix.replace("$ARCH", f.hostArch ?? "amd64"));
      if (id === "dependency" && log.some((l) => re.test(l) && /127\.0\.0\.1|localhost|::1/.test(l))) { const x = found.find((y) => y.id === id); if (x) { x.cause = "It looks for another service on localhost, but inside a container localhost is the container itself"; x.fix = "Use the name of the other service in the compose file, or host.docker.internal for a program on this computer."; } }
      break;
    }
  }
  // Health
  if (sick) {
    const last = f.healthLog?.at(-1), text = last?.output ?? "", gone = last && ([126, 127].includes(last.exit) || /executable file not found|: not found|no such file/i.test(text));
    const evidence = [`State: running, but ${f.failing} health checks in a row failed`, `The check: ${f.healthTest}`, `It answered${last ? ` (exit ${last.exit})` : ""}: ${text || "nothing"}`];
    if (gone) add("healthtool", 97, "The health check itself can't run: its program isn't in the image. The service may well be fine", evidence, "Use a tool the image has (wget on Alpine, or the language itself), or install the one it names.");
    else if (/exceeded timeout|timed? ?out/i.test(text)) add("healthslow", 88, "The health check got no answer in time", evidence, "See whether the service is overloaded or hangs. A slow start needs a longer start_period.");
    else add("health", 85, "It runs, but its health check fails", evidence, /refused/i.test(text) ? "Nothing listens at the address the check asks. Compare the port with what the program listens on, below or in its log." : "Run the check by hand in the container and follow its answer.");
  }
  // Reachable?
  if (running && f.listeners) for (const p of f.ports ?? []) {
    if (p.proto !== "tcp" || f.network === "host") continue;
    const on = f.listeners.filter((l) => l.port === p.inside), open = f.listeners.filter((l) => !loopback(l.ip));
    if (on.length && on.every((l) => loopback(l.ip))) add("localhost", 98, `The program listens only on localhost inside the container, so port ${p.host} of this computer leads nowhere`, [`Inside: ${on.map((l) => `${l.ip}:${l.port}`).join(", ")}`, `Published: ${p.host} to ${p.inside}`], "Let the program listen on 0.0.0.0 (--host 0.0.0.0, HOST=0.0.0.0 or bind 0.0.0.0). To keep it private, publish on 127.0.0.1 instead: -p 127.0.0.1:...");
    else if (!on.length && f.upMs > 20e3) open.length ? add("wrongport", 90, `Port ${p.host} leads to ${p.inside} inside, but the program listens on ${[...new Set(open.map((l) => l.port))].slice(0, 5).join(", ")}`, [`Published: ${p.host} to ${p.inside}`, `Inside: ${open.slice(0, 6).map((l) => `${l.ip}:${l.port}`).join(", ")}`], `Publish the right one: -p ${p.host}:${open[0].port}`)
      : add("nolisten", 72, `Nothing listens on port ${p.inside} inside, though it has been up for ${ago(f.upMs)}`, [`Published: ${p.host} to ${p.inside}`, f.listeners.length ? "" : "No program inside listens on any port"], "See in its log whether it is still starting, or does something else than you think.");
  }
  // Ends at once
  if (looping && !found.length && code === 0) add("ends", 85, "Its main program ends normally at once, and Docker starts it again and again", [said, `Restart policy: ${f.policy}`], "Keep the main program in the foreground (nginx -g 'daemon off;', no & at the end), or don't restart a job that is meant to end.");
  if (never && !found.length) add("never", 60, "It was made but never started", [said, err && `Docker said: ${err}`], `Start it and look again: docker start ${f.name}`);
  if (err && !found.length) add("docker", 75, "Docker could not start it", [said, `Docker said: ${err}`], "Follow what Docker says.");
  if (code === 255 && down && !found.length && !log.some((l) => LOUD.test(l))) add("went", 50, "Docker itself was shut down or restarted while it ran", [said, "Nothing in its log speaks of an error"], `Start it again if it is still needed: docker start ${f.name}. With --restart unless-stopped it comes back by itself.`);
  if (troubled && !found.length) add("own", 35, code === 139 ? "It crashed on a wrong memory access" : "The program ended with an error of its own; the last lines of its log say most", [said], "Read the lines below. To try it by hand, run the same image in a `lab` with a shell.");

  const shown = running && !troubled ? log.filter((l) => /fatal|panic|error/i.test(l)).slice(-1).map((l) => `An old line in its log speaks of an error: ${l}`) : [];
  if (running && !troubled) notes.push(...shown);
  if (running && f.restarts && !looping) notes.push(`It was restarted ${f.restarts} times before; now it is up for ${ago(f.upMs)}`);
  if (running && f.exposed?.length && !f.ports?.length && f.network !== "host") notes.push(`It publishes no port, so only containers on its network reach it (${f.exposed.slice(0, 5).join(", ")})`);
  if (f.ports?.some((p) => ["0.0.0.0", "::", ""].includes(p.ip)) && running) notes.push("Its ports are open to your whole network, not only to this computer");
  found.sort((a, b) => b.sure - a.sure);
  // An error of the app next to a certain cause is mostly its echo.
  const main = found[0], rest = found.slice(1).filter((x) => x.sure >= 60 || main.sure < 60);
  const verdict = !main ? (stopped ? (code === 0 ? "It ended normally. Nothing is wrong" : "It was stopped from outside, the normal way. Nothing is wrong") : f.health === "starting" ? "It is still starting. Nothing is wrong so far" : `Nothing is wrong: it runs${f.health === "healthy" ? " and is healthy" : ""}, up for ${ago(f.upMs)}`) : main.cause;
  return { ok: !main, sure: !main ? null : main.sure >= 85 ? "certain" : main.sure >= 60 ? "likely" : "a guess", verdict, findings: main ? [main, ...rest] : [], notes, log: main ? useful(log) : [] };
}
