// Hides secrets in text before anybody sees it, and makes untrusted text safe to print. Pure.
const STAR = "***";
/** Is this the name of something that holds a secret? */
export const secretName = (name) => /pass(word|wd|phrase)?($|[_\W\d])|passw|secret|token|api_?key|apikey|access_?key|private_?key|encryption_?key|signing_?key|credential|(^|_)auth($|_)|(^|_)pwd($|_)|(^|_)dsn$|conn(ection)?_?str/i.test(String(name).replace(/[-.]/g, "_"))
  && !/_file$|_path$|_url_?host$|token_?(limit|count|type|ttl)|max_?tokens?|tokeni[sz]er|_expir|_length$/i.test(String(name).replace(/[-.]/g, "_"));

/** Values that look like a real key whatever they are called. */
export const TOKENS = [
  ["an AWS key", /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/], ["a GitHub token", /\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b/],
  ["a GitLab token", /\bglpat-[A-Za-z0-9_-]{18,}/], ["an API key", /\bsk-[A-Za-z0-9_-]{20,}/], ["a Stripe key", /\b[rs]k_live_[A-Za-z0-9]{16,}/], ["a Slack token", /\bxox[abeoprs]-[A-Za-z0-9-]{10,}/],
  ["a Google key", /\bAIza[0-9A-Za-z_-]{35}/], ["a Hugging Face token", /\bhf_[A-Za-z0-9]{30,}/], ["an npm token", /\bnpm_[A-Za-z0-9]{36}/],
  ["a signed token", /\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}/], ["a private key", /-----BEGIN [A-Z ]*PRIVATE KEY-----/],
];
const ALL = TOKENS.map(([, re]) => new RegExp(re.source, "g"));
const PEM = /-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(-----END [A-Z ]*PRIVATE KEY-----|$)/g;

export function mask(text) {
  let s = String(text ?? "").replace(PEM, STAR);
  for (const re of ALL) s = s.replace(re, STAR);
  s = s.replace(/([a-z][a-z0-9+.-]*:\/\/[^\s:/@]*):[^\s/@]+@/gi, `$1:${STAR}@`);
  s = s.replace(/\b(authorization["']?\s*[:=]\s*["']?(?:bearer|basic|token)?|bearer)\s+[^\s"',]+/gi, `$1 ${STAR}`);
  // NAME=value, "name": "value", name: value
  s = s.replace(/([A-Za-z_][\w.-]{1,60})(["']?\s*[:=]\s*)("(?:[^"\\]|\\.)*"|'[^']*'|[^\s"',;&|)\]}]+)/g, (all, name, mid, value) => (secretName(name) && !/^\$/.test(value) ? `${name}${mid}${STAR}` : all));
  // --password value, --requirepass value
  return s.replace(/(--?[A-Za-z][\w-]*)(\s+)(?!-)("[^"]*"|'[^']*'|[^\s"',\]]+)/g, (all, name, gap, value) => (secretName(name.replace(/^-+/, "")) || /^--requirepass$/i.test(name) ? `${name}${gap}${STAR}` : all));
}
/** One safe line: no colours, no control or direction characters, no secrets, capped. */
export const line = (text, max = 220) => {
  // eslint-disable-next-line no-control-regex
  const s = mask(String(text ?? "").replace(/\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)?/g, "").replace(/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]+/g, " ")).replace(/\s+/g, " ").trim();
  return s.length > max ? `${s.slice(0, max - 1)}…` : s;
};
export const lines = (text, count = 40, max = 220) => mask(String(text ?? "")).split(/\r?\n/).map((l) => line(l, max)).filter(Boolean).slice(-count);
