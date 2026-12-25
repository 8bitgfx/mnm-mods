// Puts the shared engine into the packs' screens: a screen is one file, so each holds a copy. Run: node kit/build.mjs [pack ...]. With --check it only says which are old.
import fs from "node:fs";
import path from "node:path";

const here = import.meta.dirname, root = path.dirname(here), args = process.argv.slice(2), check = args.includes("--check"), only = args.filter((a) => a !== "--check");
const read = (f) => fs.readFileSync(f, "utf8").replace(/\r\n/g, "\n");
const parts = [["/* kit:css */", "/* end kit:css */", read(path.join(here, "screen.css"))], ["// kit:js", "// end kit:js", read(path.join(here, "screen.js"))]];
let old = 0;
for (const pack of only.length ? only : fs.readdirSync(root)) {
  const file = path.join(root, pack, "panel.html");
  if (!fs.existsSync(file)) continue;
  const was = read(file);
  let now = was;
  for (const [from, to, text] of parts) {
    const a = now.indexOf(from), b = now.indexOf(to, a);
    if (a >= 0 && b > a) now = `${now.slice(0, a + from.length)}\n${text.trimEnd()}\n${now.slice(b)}`;
  }
  if (now === was) continue;
  old++;
  console.log(`${check ? "OLD" : "BUILT"}: ${pack}/panel.html`);
  if (!check) fs.writeFileSync(file, now);
}
process.exitCode = check && old ? 1 : 0;
