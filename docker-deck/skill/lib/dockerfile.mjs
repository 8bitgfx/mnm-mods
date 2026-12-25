// Reads a Dockerfile and says what makes the image big, slow to build or unsafe. Pure.
import { secretName, TOKENS } from "./mask.mjs";

const WORDS = new Set("ADD ARG CMD COPY ENTRYPOINT ENV EXPOSE FROM HEALTHCHECK LABEL MAINTAINER ONBUILD RUN SHELL STOPSIGNAL USER VOLUME WORKDIR".split(" "));
/** Instructions with their line, stage and flags. Knows continued lines, comments in between, the escape directive and here-documents. */
export function parse(text) {
  const src = text.replace(/^\ufeff/, "").split(/\r?\n/), esc = /^#\s*escape\s*=\s*`/im.test(src.slice(0, 3).join("\n")) ? "`" : "\\", list = [], stages = [], comments = new Map();
  for (let i = 0; i < src.length; i++) {
    if (/^\s*#/.test(src[i])) { comments.set(i + 1, src[i].replace(/^\s*#\s*/, "")); continue; }
    if (!src[i].trim()) continue;
    const from = i;
    let s = src[i].trimEnd();
    while (s.endsWith(esc) && i + 1 < src.length) { s = s.slice(0, -1); i++; while (i < src.length && (/^\s*#/.test(src[i]) || !src[i].trim()) && i + 1 < src.length) i++; s += ` ${src[i].trim()}`; }
    const m = /^\s*([A-Za-z]+)\s+([\s\S]*)$/.exec(s), op = m?.[1].toUpperCase();
    if (!m || !WORDS.has(op)) continue;
    let rest = m[2].trim(), body = "";
    if (["RUN", "COPY", "ADD"].includes(op)) for (const h of rest.matchAll(/<<-?\s*["']?(\w+)["']?/g)) { while (++i < src.length && src[i].trim() !== h[1]) body += `${src[i]}\n`; }
    const flags = {};
    for (let f; (f = /^--([\w-]+)(?:=("[^"]*"|\S+))?\s*/.exec(rest)); rest = rest.slice(f[0].length)) flags[f[1]] = f[2] ?? true;
    const one = { op, args: rest, body, flags, line: from + 1, stage: stages.length - 1 };
    if (op === "FROM") { const f = /^(\S+)(?:\s+AS\s+(\S+))?/i.exec(rest); stages.push({ image: f?.[1] ?? "", name: f?.[2]?.toLowerCase() ?? null, line: from + 1 }); one.stage = stages.length - 1; }
    list.push(one);
  }
  return { list, stages, comments };
}
const pairs = (args) => (/^\S+=/.test(args) ? [...args.matchAll(/([A-Za-z_][\w.-]*)=("(?:[^"\\]|\\.)*"|'[^']*'|\S*)/g)].map((m) => [m[1], m[2].replace(/^["']|["']$/g, "")]) : [[args.split(/\s+/)[0], args.replace(/^\S+\s*/, "")]]);
const PLACE = /^(|x+|\*+|<.*>|\$.*|(your|my|some|the)[-_ ].*|change[-_ ]?me.*|changeit|placeholder.*|example.*|dummy.*|fake.*|test(ing)?|secret|password|passw0rd|postgres|root|admin|user|guest|dev|local|none|null|true|false|todo|replace.*|build[-_ ]?time.*|minioadmin|rabbitmq|mysql|redis|app|\/run\/secrets\/.*|\/.*|https?:\/\/[^@]*)$/i;
/** A real value, not an example, a reference or a path. */
export const realSecret = (name, value) => { const v = String(value ?? "").trim().replace(/^["']|["']$/g, ""), or = /^\$\{\w+:?[-=](.*)\}$/.exec(v); return or ? realSecret(name, or[1]) : secretName(name) && v.length >= 6 && !PLACE.test(v); };
const tokenIn = (s) => TOKENS.find(([, re]) => re.test(s))?.[0];

/** Secrets written into a Dockerfile: [{line, what}]. Values are never given back. */
export function secretsIn({ list }) {
  const out = [];
  for (const i of list) {
    const all = `${i.args}\n${i.body}`, token = tokenIn(all);
    if (token) out.push({ line: i.line, what: `${token} is written in ${i.op}` });
    else if (["ENV", "ARG", "LABEL"].includes(i.op)) { for (const [k, v] of pairs(i.args)) if (realSecret(k, v)) out.push({ line: i.line, what: `${i.op} ${k} holds a secret, and everybody with the image can read it` }); }
    else if (i.op === "RUN") { const m = [...all.matchAll(/(?:^|[\s;&(])(?:export\s+)?([A-Za-z_]\w*)=("[^"]*"|'[^']*'|[^\s;&|]+)/g)].find((x) => realSecret(x[1], x[2])); if (m) out.push({ line: i.line, what: `RUN sets ${m[1]} to a real value, which stays in the image's history` }); else if (/[a-z]+:\/\/[^\s:/@$]+:[^\s@/$]{6,}@/i.test(all)) out.push({ line: i.line, what: "RUN uses an address with a password in it, which stays in the image's history" }); }
    if (["COPY", "ADD"].includes(i.op) && !i.flags.from && /(^|[\s/])(\.env(\.(?!example|sample|template)\S+)?|\.npmrc|id_rsa|id_ed25519|\.netrc|\S+\.pem)(\s|$)/.test(i.args)) out.push({ line: i.line, what: `${i.op} puts a file with secrets into the image: use RUN --mount=type=secret` });
  }
  return out;
}
const BUILDERS = /\b(gcc|g\+\+|build-base|build-essential|make|cmake|cargo|rustc|golang|openjdk-\d+-jdk\S*|maven|gradle|python3?-dev|linux-headers)\b/;
/** Every remark: {id, level: bad|warn|info, line, what, fix}. ignore: the text of .dockerignore, or null when there is none. */
export function lint(text, { ignore = null } = {}) {
  const d = parse(text), out = [], say = (id, level, line, what, fix) => out.push({ id, level, line, what, fix });
  if (!d.stages.length) return { ...d, findings: [{ id: "empty", level: "bad", line: 1, what: "There is no FROM, so this isn't a Dockerfile that builds", fix: "Start with FROM and a pinned image" }] };
  for (const s of secretsIn(d)) say("secret", "bad", s.line, s.what, "Give it at build time with RUN --mount=type=secret, or at run time as an environment variable. Then change that secret: it has leaked.");
  const args = Object.fromEntries(d.list.filter((i) => i.op === "ARG" && i.stage < 0).flatMap((i) => pairs(i.args)));
  for (const [n, s] of d.stages.entries()) {
    const image = s.image.replace(/\$\{?(\w+)(?::-([^}]*))?\}?/g, (all, k, or) => args[k] || or || "$");
    if (image === "scratch" || d.stages.slice(0, n).some((x) => x.name === image.toLowerCase())) continue;
    if (image.includes("$") && !image.includes(":")) { say("unknownbase", "info", s.line, `Which image ${s.image} is depends on a build argument without a default`, "Give the ARG a pinned default."); continue; }
    const tag = image.split("@")[0].split("/").at(-1).split(":")[1];
    if (image.includes("@sha256:")) continue;
    if (!tag || tag === "latest") say("unpinned", "warn", s.line, `The base ${image} is not pinned, so the next build can be another system`, "Name a version, such as node:22.23-slim; for a release also its @sha256 digest.");
    else if (/^\d+$/.test(tag.split("-")[0])) say("loose", "info", s.line, `The base ${image} moves within a whole major version`, "Name the minor version too.");
  }
  const lastStage = d.stages.length - 1, last = d.list.filter((i) => i.stage === lastStage), user = last.filter((i) => i.op === "USER").at(-1);
  if (d.stages[lastStage].image !== "scratch" && (!user || /^(root|0)(:|$)/.test(user.args)) && !/nonroot|distroless.*nonroot|chainguard/.test(d.stages[lastStage].image)) say("root", "warn", user?.line ?? d.stages[lastStage].line, "The program runs as root in the container", "Add a user and end with USER, for example USER node, or USER 1000.");
  for (let n = 0; n < d.stages.length; n++) {
    const st = d.list.filter((i) => i.stage === n), runs = st.filter((i) => i.op === "RUN"), broad = st.find((i) => ["COPY", "ADD"].includes(i.op) && !i.flags.from && /^(\.|\.\/|\[\s*"\.\/?")(\s|,)/.test(i.args));
    const install = runs.find((i) => /\b(npm (ci|i|install)|yarn( install)?($|\s)|pnpm (i|install)|bun install|pip3? install|uv (sync|pip)|poetry install|bundle install|composer install|go mod download|cargo (build|fetch)|mvn |gradle )/.test(i.args + i.body));
    if (broad && install && broad.line < install.line && !/pip3? install\s+(?!-r)[\w=.-]+\s*$/.test(install.args)) say("order", "warn", broad.line, `Everything is copied before the packages are installed (line ${install.line}), so each small change installs them all again`, "Copy only the package files (package*.json, requirements.txt, go.mod) first, install, then COPY the rest.");
    for (const r of runs) {
      const t = r.args + r.body, final = n === lastStage;
      if (/apt-get update/.test(t) && !/apt-get .*install/s.test(t)) say("aptupdate", "warn", r.line, "apt-get update stands alone, so a later build can use an old list", "Put update and install in the same RUN.");
      if (final && /apt-get .*install/s.test(t) && !/rm -rf\s+\S*\/var\/lib\/apt|--mount=type=cache/.test(t) && !r.flags.mount) say("aptlists", "warn", r.line, "The package lists stay in the layer (some 20 to 50 MB)", "End that same RUN with: && rm -rf /var/lib/apt/lists/*");
      if (final && /apt-get .*install/s.test(t) && !/--no-install-recommends/.test(t)) say("recommends", "info", r.line, "apt-get also installs what is only recommended", "Add --no-install-recommends.");
      if (final && /\bpip3? install/.test(t) && !/--no-cache-dir/.test(t) && !r.flags.mount && !d.list.some((i) => i.op === "ENV" && /PIP_NO_CACHE_DIR/.test(i.args))) say("pipcache", "info", r.line, "pip's cache stays in the layer", "Add --no-cache-dir, or --mount=type=cache,target=/root/.cache/pip.");
      if (/\bapk add/.test(t) && !/--no-cache/.test(t)) say("apkcache", "info", r.line, "apk's index stays in the layer", "Use apk add --no-cache.");
      if (/\bnpm (i|install)\b(?!\s+(-g|--global))/.test(t) && !/npm (i|install)\s+[a-z@]/.test(t)) say("npmci", "info", r.line, "npm install may take other versions than the lock file", "Use npm ci.");
      if (/(curl|wget)[^|]*\|\s*(sudo\s+)?(ba|z)?sh\b/.test(t)) say("pipesh", "warn", r.line, "It runs a script straight from the internet, whatever that is on the day", "Download a fixed version and compare its sha256 before running it.");
      if (/chmod\s+(-R\s+)?777/.test(t)) say("chmod777", "warn", r.line, "Everybody may write there (chmod 777)", "Give the files to the user that needs them.");
      if (final && d.stages.length === 1 && BUILDERS.test(t) && /install|add/.test(t) && !/\b(purge|apk del|apt-get remove)\b/.test(t)) say("multistage", "warn", r.line, "Compilers and build tools stay in the finished image", "Build in a first stage and COPY --from it only the result into a small base.");
    }
    for (const a of st.filter((i) => i.op === "ADD" && !i.flags.checksum && /^https?:/.test(i.args))) say("addurl", "warn", a.line, "ADD takes a file from the internet without checking it", "Use ADD --checksum=sha256:... .");
  }
  if (d.stages.length === 1 && /^(golang|rust|maven|gradle|gcc)\b/.test(d.stages[0].image.split("/").at(-1))) say("multistage", "warn", d.stages[0].line, `The finished image carries all of ${d.stages[0].image}, compiler included`, "Build there, then COPY --from it the result into a small base such as gcr.io/distroless/static or alpine.");
  const cmd = last.filter((i) => ["CMD", "ENTRYPOINT"].includes(i.op)).at(-1);
  if (cmd && !cmd.args.startsWith("[") && !/^exec\s/.test(cmd.args)) say("shellform", "info", cmd.line, `${cmd.op} runs through a shell, so docker stop doesn't reach the program and has to kill it after 10 seconds`, `Write it as a list: ${cmd.op} ["program", "argument"].`);
  if (d.list.some((i) => ["COPY", "ADD"].includes(i.op) && !i.flags.from && /^(\.|\.\/)\s/.test(i.args))) {
    if (ignore === null) say("noignore", "warn", 1, "There is no .dockerignore, so .git, node_modules and .env files go to the builder and into the image", "Add one with .git, node_modules, .env*, and what the build makes.");
    else { const rules = ignore.split(/\r?\n/).map((l) => l.trim()), lacks = [[".git", /^(\*\*\/)?\.git\/?$|^\.\*$|^\*$/], [".env", /^(\*\*\/)?\.env(\*|\.\*)?$|^\.\*$|^\*$/]].filter(([, re]) => !rules.some((l) => re.test(l))).map(([n]) => n); if (lacks.length) say("ignorelacks", "info", 1, `.dockerignore doesn't leave out ${lacks.join(" and ")}`, "Add them if the project has them."); }
  }
  const rank = { bad: 0, warn: 1, info: 2 };
  return { ...d, findings: out.sort((a, b) => rank[a.level] - rank[b.level] || a.line - b.line) };
}
