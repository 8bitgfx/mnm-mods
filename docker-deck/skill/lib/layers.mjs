// Looks through the layers of an image for files that hold secrets, also ones a later layer deleted. Reads the stream of `docker save`; writes nothing to disk and shows names only.
import { createGunzip, createZstdDecompress } from "node:zlib";
import { PassThrough } from "node:stream";
import { start } from "./docker.mjs";
import { line, TOKENS } from "./mask.mjs";

const RISKY = /(^|\/)(\.env(\.(?!example|sample|template|dist)[^/]+)?|\.npmrc|\.pypirc|\.netrc|\.git-credentials|id_(rsa|dsa|ecdsa|ed25519)|\.aws\/credentials|\.docker\/config\.json|\.kube\/config|[^/]*service-account[^/]*\.json)$/;
const USUAL = /^(usr\/(share|lib|local\/lib|lib64)|lib|var\/lib)\//;
const num = (b, at, n) => (b[at] & 0x80 ? Number(b.readBigUInt64BE(at + n - 8)) : parseInt(b.toString("latin1", at, at + n).replace(/\0.*$/s, "").trim() || "0", 8));

/** Goes through a tar as it streams. onFile gets a name and may ask for the content: a function of (chunk or null at the end). */
export async function tar(stream, onFile) {
  let b = Buffer.alloc(0), left = 0, pad = 0, take = null, long = null;
  for await (const chunk of stream) {
    b = b.length ? Buffer.concat([b, chunk]) : chunk;
    for (;;) {
      if (left > 0) { const n = Math.min(left, b.length); if (!n) break; if (take) await take(b.subarray(0, n)); b = b.subarray(n); left -= n; if (left) break; if (take) await take(null); take = null; }
      if (pad > 0) { const n = Math.min(pad, b.length); b = b.subarray(n); pad -= n; if (pad) break; }
      if (b.length < 512) break;
      const h = b.subarray(0, 512); b = b.subarray(512);
      if (!h[0]) continue;
      const text = (at, n) => h.toString("utf8", at, at + n).replace(/\0.*$/s, ""), type = String.fromCharCode(h[156] || 48), prefix = /^ustar/.test(text(257, 6)) ? text(345, 155) : "";
      left = num(h, 124, 12); pad = (512 - (left % 512)) % 512;
      if (type === "L" || type === "x") { const parts = []; take = (d) => { if (d) { if (parts.length < 64) parts.push(Buffer.from(d)); } else { const s = Buffer.concat(parts).toString("utf8"); long = type === "L" ? s.replace(/\0.*$/s, "") : /\d+ path=([^\n]*)\n/.exec(s)?.[1] ?? long; } }; if (!left) take = null; continue; }
      const name = (long ?? (prefix ? `${prefix}/${text(0, 100)}` : text(0, 100))).replace(/^\.?\//, ""); long = null;
      take = type === "0" || type === "7" ? (await onFile(name, left)) ?? null : null;
      if (!left) { if (take) await take(null); take = null; }
    }
  }
}
/** One layer: which risky files it brings or removes. */
async function layer(stream, id, found, count, gones) {
  await tar(stream, (raw, size) => {
    count.files++;
    const gone = /(^|\/)\.wh\.([^/]+)$/.exec(raw), name = raw.replace(/\.wh\.([^/]+)$/, "$1");
    if (gone) { if (gones.length < 1e5) gones.push({ layer: id, name: gone[2] === ".wh..opq" ? raw.replace(/\/?[^/]*$/, "") : name }); return null; }
    if (RISKY.test(name) && !USUAL.test(name) && size > 0) {
      const f = { name: line(name, 160), path: name, layer: id, deleted: false, size, token: null };
      found.push(f);
      let got = "";
      return (d) => { if (d && got.length < 65536) got += d.toString("latin1"); else if (!d) f.token = TOKENS.find(([, re]) => re.test(got))?.[0] ?? null; };
    }
    return null;
  });
}
export async function scanLayers(image, { timeout = 300000 } = {}) {
  const child = start(["save", image]), found = [], gones = [], count = { files: 0 };
  let err = "", late = false;
  const clock = setTimeout(() => { late = true; child.kill("SIGKILL"); }, timeout);
  child.stderr.on("data", (d) => { err += d; });
  const ended = new Promise((r) => { child.on("close", r); child.on("error", (e) => { err += e.message; r(-1); }); });
  let manifest = "";
  await tar(child.stdout, (name) => {
    if (name === "manifest.json") return (d) => { if (d && manifest.length < 1e6) manifest += d.toString("utf8"); };
    if (!/^blobs\/sha256\/|layer\.tar$/.test(name)) return null;
    let sink = null, job = null, head = Buffer.alloc(0);
    return async (chunk) => {
      let d = chunk;
      if (d === null) { if (job) { sink.end(); await job; } return; }
      if (!job) {
        d = head = Buffer.concat([head, d]); // a chunk can be a single byte, too short to tell what it is
        if (d.length < 4) return;
        const kind = d[0] === 0x1f && d[1] === 0x8b ? "gzip" : d.readUInt32LE(0) === 0xfd2fb528 ? "zstd" : d[0] === 0x7b ? null : "tar"; // "{" is one of the image's own JSON files
        if (!kind) return;
        sink = kind === "gzip" ? createGunzip() : kind === "zstd" ? createZstdDecompress() : new PassThrough();
        sink.on("error", () => {});
        job = layer(sink, name.replace(/\/layer\.tar$/, "").split("/").at(-1), found, count, gones).catch(() => {});
      }
      if (!sink.destroyed && !sink.write(Buffer.from(d))) await Promise.race([new Promise((r) => sink.once("drain", r)), job]);
    };
  });
  const code = await ended;
  clearTimeout(clock);
  // The layers come in any order; the manifest says which lies on which. What a later one hides is still in the image.
  let order = []; try { order = JSON.parse(manifest)[0].Layers.map((l) => l.replace(/\/layer\.tar$/, "").split("/").at(-1)); } catch { /* said below as not complete */ }
  for (const f of found) f.deleted = gones.some((g) => order.indexOf(g.layer) > order.indexOf(f.layer) && (g.name === f.path || f.path.startsWith(`${g.name}/`)));
  for (const f of found) { delete f.path; f.layer = f.layer.slice(0, 12); }
  return { found, ...count, complete: code === 0 && !late && order.length > 0, error: code === 0 ? "" : late ? "it took too long" : line(err) };
}
