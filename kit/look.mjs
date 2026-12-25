// Looks at a pack's screen as MnM shows it. node kit/look.mjs <panel.html> <status.json> <out.png> [--width 420] [--height 800] [--light] [--small] [--click "Text"]...
// node kit/look.mjs <panel.html> <status.json> --steady [--width 420]: clicks through all tabs with new reports in between, and fails when something jumps or sticks out.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

const { values: o, positionals: [panel, file, out] } = parseArgs({ allowPositionals: true, options: { width: { type: "string", default: "420" }, height: { type: "string", default: "800" }, light: { type: "boolean" }, small: { type: "boolean" }, steady: { type: "boolean" }, click: { type: "string", multiple: true, default: [] } } });
const exe = [process.env.BROWSER, "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "C:/Program Files/Google/Chrome/Application/chrome.exe", "/usr/bin/google-chrome", "/usr/bin/chromium", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"].find((f) => f && fs.existsSync(f));
if (!exe) throw new Error("No Chrome or Edge here. Name one with BROWSER");
const status = { at: new Date().toISOString(), ...JSON.parse(fs.readFileSync(file, "utf8").trim().split(/\r?\n/).at(-1)) }, json = (x) => JSON.stringify(x).replace(/</g, "\\u003c");
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "mnm-look-")), state = { type: "mnm-state", status, theme: o.light ? "light" : "dark", view: o.small ? "small" : "full", runs: [] };
const steady = `(async () => {
  const bad = [], wait = () => new Promise((r) => setTimeout(r, 40)), tell = () => parent.tell(), nav = document.querySelector(".k-tabs"), all = nav ? [...nav.children] : [], alone = () => document.body.hasAttribute("data-alone"); let tabs = [];
  const where = () => JSON.stringify(tabs.map((t) => [t.offsetLeft, t.getBoundingClientRect().top]));
  if (!nav) bad.push("the engine didn't start: is there an error, or no <body> before the script?");
  tell(); await wait(); tabs = alone() ? [] : all.filter((t) => !t.hidden);
  if (alone()) { const box = document.querySelector(".k-alone"), text = box.innerHTML, kid = box.firstElementChild; if (!text) bad.push("nothing in it"); if (box.scrollWidth > box.clientWidth + 1) bad.push("wider than the screen"); tell(); await wait(); if (box.innerHTML !== text || box.firstElementChild !== kid) bad.push("a new report built it anew"); }
  if (nav && !document.querySelector(".k-stage, .k-alone")?.parentNode?.dataset.view) bad.push("it drew nothing: is there an error in its script?");
  const first = where(), wide = innerWidth;
  for (let round = 0; round < 2; round++) for (const t of tabs) {
    t.click(); await wait(); const name = t.textContent, view = [...document.querySelectorAll(".k-view")].find((v) => !v.hidden);
    if (JSON.parse(where()).some((p, i) => Math.abs(p[1] - JSON.parse(first)[i][1]) > 0.5)) bad.push(name + ": the tabs moved");
    if (!view?.childNodes.length) bad.push(name + ": nothing in it");
    if (document.documentElement.scrollWidth > wide || (view && view.scrollWidth > view.clientWidth + 1)) bad.push(name + ": wider than the screen, " + (view?.scrollWidth) + " of " + view?.clientWidth);
    if (view) { view.scrollTop = 60; const at = view.scrollTop, kid = view.firstElementChild, text = view.innerHTML; tell(); await wait();
      if (view.scrollTop !== at) bad.push(name + ": a new report scrolled it"); if (view.firstElementChild !== kid) bad.push(name + ": a new report built it anew"); if (view.innerHTML !== text) bad.push(name + ": the same report looked different"); view.scrollTop = 0; }
    if (tabs.some((x) => !x.isConnected)) bad.push(name + ": the tabs were made anew");
  }
  document.title = "SAID " + JSON.stringify({ tabs: tabs.map((t) => t.textContent), bad }); document.documentElement.dataset.said = document.title;
})()`;
const clicks = `(async () => { for (const t of ${json(o.click)}) { await new Promise((r) => setTimeout(r, 60)); const b = [...document.querySelectorAll("button, summary, [role=button]")].find((x) => x.checkVisibility() && x.textContent.includes(t)); if (b) b.click(); else document.documentElement.dataset.missing = t; } })()`;
// The frame around it plays MnM: a screen only listens to its parent.
const tell = `function tell(){document.querySelector("iframe").contentWindow.postMessage(${json(state)},"*")}`;
const ground = o.light ? "#f5f5f7" : "#141416";
fs.writeFileSync(path.join(dir, "p.html"), `${fs.readFileSync(panel, "utf8")}<style>html{background:${ground}}*,*::before,*::after{transition:none!important;animation:none!important}</style><script>addEventListener("load",()=>{parent.tell();setTimeout(()=>${o.steady ? steady : clicks},80)})</script>`);
fs.writeFileSync(path.join(dir, "o.html"), `<!doctype html><body style="margin:0;background:${ground}"><iframe src="p.html" style="display:block;border:0;width:${o.width}px;height:${o.height}px"></iframe><script>${tell}</script>`);
const base = ["--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars=false", `--user-data-dir=${path.join(dir, "u")}`, "--allow-file-access-from-files", "--virtual-time-budget=6000"], url = (f) => pathToFileURL(path.join(dir, f)).href;
try {
  if (o.steady) {
    // A window can't be narrower than about 500, so a frame holds the narrow page, and says what it found through it.
    fs.writeFileSync(path.join(dir, "o.html"), `<!doctype html><body><iframe src="p.html" style="border:0;width:${o.width}px;height:${o.height}px"></iframe><script>${tell};setInterval(()=>{const s=document.querySelector("iframe").contentDocument?.documentElement.dataset.said;if(s)document.body.dataset.said=s},50)</script>`);
    const dom = execFileSync(exe, [...base, "--dump-dom", url("o.html")], { timeout: 60000, stdio: ["ignore", "pipe", "ignore"], maxBuffer: 3e7 }).toString(), m = /<body data-said="SAID ([^"]*)"/.exec(dom);
    if (!m) throw new Error("The screen never got through its tabs: is there an error in its script?");
    const said = JSON.parse(m[1].replaceAll("&quot;", '"').replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&amp;", "&"));
    console.log(said.bad.length ? `NOT STEADY\n${said.bad.join("\n")}` : `STEADY: ${said.tabs.join(", ") || "one view"}`);
    process.exitCode = said.bad.length ? 1 : 0;
  } else {
    execFileSync(exe, [...base, `--window-size=${Math.max(500, Number(o.width))},${o.height}`, `--screenshot=${path.resolve(out)}`, url("o.html")], { timeout: 60000, stdio: "ignore" });
    console.log(path.resolve(out));
  }
} finally { try { fs.rmSync(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }); } catch {} }
