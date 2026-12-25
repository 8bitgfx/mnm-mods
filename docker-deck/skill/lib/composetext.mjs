// What the text of a compose file gives away without Docker: secrets in it, and rights that reach out of the container. Pure.
import { realSecret } from "./dockerfile.mjs";
import { TOKENS } from "./mask.mjs";

export const isCompose = (name) => /^(docker-)?compose([.-][\w.-]+)?\.ya?ml$/i.test(name);
export const isDockerfile = (name) => /^((Dockerfile|Containerfile)(\.[\w.-]+)?|[\w.-]+\.(dockerfile|containerfile))$/i.test(name) && !/\.(dockerignore|md|txt|j2|tmpl|template)$/i.test(name);
const unquote = (v) => v.replace(/\s+#.*$/, "").trim().replace(/^["']|["']$/g, "");
/** A comment on the same line, or on lines right above, of at least three words. That is a reason; "TODO" isn't. */
function reason(lines, i) {
  const words = (s) => (s.match(/[\p{L}\d]{2,}/gu) ?? []).length >= 3 && !/^\s*(todo|fixme)\b/i.test(s);
  const same = /\s#\s*(.+)$/.exec(lines[i])?.[1];
  if (same && words(same)) return true;
  for (let k = i - 1; k >= 0 && /^\s*#/.test(lines[k]); k--) if (words(lines[k].replace(/^\s*#+/, ""))) return true;
  return false;
}
/** [{id: secret|privileged|socket, line, what}] */
export function readCompose(text) {
  const out = [], lines = text.replace(/^\ufeff/, "").split(/\r?\n/);
  lines.forEach((raw, i) => {
    if (/^\s*#/.test(raw)) return;
    const s = raw.replace(/\s+#.*$/, ""), token = TOKENS.find(([, re]) => re.test(s))?.[0];
    const m = /^\s*(?:-\s+)?["']?([A-Za-z_][\w.-]*)["']?\s*(?::\s+|=)(.+)$/.exec(s), item = /^\s*-\s+["']([A-Za-z_]\w*)=(.*)["']\s*$/.exec(s), pair = item ?? m;
    if (token) out.push({ id: "secret", line: i + 1, what: `${token} is written in it` });
    else if (pair && realSecret(pair[1], unquote(pair[2]))) out.push({ id: "secret", line: i + 1, what: `${pair[1]} holds a real value` });
    else { const url = /[a-z][a-z0-9+]*:\/\/[^\s:/@]*:([^\s@/]+)@/i.exec(s); if (url && realSecret("password", url[1])) out.push({ id: "secret", line: i + 1, what: "An address has a password in it" }); }
    if (/^\s*(-\s+)?["']?privileged["']?\s*:\s*["']?(true|yes|on)\b/i.test(s) && !reason(lines, i)) out.push({ id: "privileged", line: i + 1, what: "privileged gives the container the whole computer" });
    if (/docker\.sock\b|docker_engine\b/.test(s) && !reason(lines, i)) out.push({ id: "socket", line: i + 1, what: "With Docker's socket the container can do anything to this computer" });
  });
  return out;
}
