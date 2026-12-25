// The engine of a pack's screen (goes in a script inside <body>): tabs that stay where they are, updates in place, a small view beside a job. And MnM's own parts (their looks are in screen.css), so that a pack only brings its layout and its drawing.
const say = (message) => parent.postMessage(message, "*");
const add = (e, kids) => { for (const k of kids.flat(Infinity)) if (k !== null && k !== undefined && k !== false && k !== "") e.append(k instanceof Node ? k : String(k)); return e; };
/** el("p", { class: "dim", onclick }, "text", node). Text stays text. `key` names a thing in a list, so it keeps its node when the order changes. */
const put = (e, set) => { for (const [k, v] of Object.entries(set ?? {})) { if (v === null || v === undefined || v === false) continue; if (k.startsWith("on")) e[k] = v; else if (k === "style" && typeof v === "object") for (const [n, x] of Object.entries(v)) e.style.setProperty(n, x); else if (k === "key") e.dataset.key = v; else e.setAttribute(k, v === true ? "" : v); } return e; };
const el = (tag, set, ...kids) => add(put(document.createElement(tag), set), kids);
const svg = (tag, set, ...kids) => add(put(document.createElementNS("http://www.w3.org/2000/svg", tag), set), kids);

const EVENTS = ["onclick", "oninput", "onchange", "onkeydown", "onpointermove", "onpointerleave", "onpointerenter"];
/** Makes `old` look like `now` and keeps every node that can stay, with its focus and scroll. */
function morph(old, now) {
  if (old.nodeType !== now.nodeType || old.nodeName !== now.nodeName || old.dataset?.key !== now.dataset?.key) { old.replaceWith(now); return; }
  if (old.nodeType === 3) { if (old.data !== now.data) old.data = now.data; return; }
  for (const { name } of [...old.attributes]) if (!now.hasAttribute(name) && !(name === "open" && old.nodeName === "DETAILS")) old.removeAttribute(name);
  for (const { name, value } of now.attributes) if (old.getAttribute(name) !== value) old.setAttribute(name, value);
  for (const e of EVENTS) if (old[e] !== now[e]) old[e] = now[e];
  children(old, [...now.childNodes]);
}
function children(box, next) {
  const named = new Map([...box.children].filter((c) => c.dataset.key).map((c) => [c.dataset.key, c]));
  next.forEach((n, i) => {
    const at = box.childNodes[i], key = n.dataset?.key, mine = key && named.get(key);
    if (mine && mine.parentNode === box) { if (mine !== at) box.insertBefore(mine, at ?? null); morph(mine, n); }
    else if (!at) box.append(n);
    else if (key || at.dataset?.key) box.insertBefore(n, at);
    else morph(at, n);
  });
  while (box.childNodes.length > next.length) box.lastChild.remove();
}

// MnM's parts. A tone is "ok", "warn", "bad", "now" (going on, or picked), "off", "text" or nothing (grey).
let redrawn = () => {};
const chevron = () => svg("svg", { class: "chev", viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" }, svg("path", { d: "m9 18 6-6-6-6" }));
const dot = (tone) => el("i", { class: "m-dot", "data-tone": tone });
/** What this screen has to say, in one sentence, and one more in grey. */
const title = (text, ...sub) => el("header", { class: "m-top" }, el("h1", {}, text), sub.flat().filter(Boolean).map((s) => el("p", {}, s)));
/** A name above a list. `end`: something short on the right of the name; `foot`: a note below. Without a name only the list. */
const group = (name, { end, foot, key } = {}, ...rows) => el("section", { class: "m-part", key: key ?? name }, name ? el("header", {}, el("h2", {}, name), end ? el("span", {}, end) : null) : null, el("div", { class: "m-list" }, rows), foot ? el("footer", {}, foot) : null);
const opened = new Map();
/** A row in a list: { key, tone (a dot), lead (a drawing instead), title, sub, end, onclick, open }. With `open` (nodes, or a function that makes them) a tap unfolds it; `out: true` starts it open. */
function row({ key, tone, lead, title, sub, end, onclick, open, out = false }) {
  const is = opened.get(key) ?? out, tap = open ? () => { opened.set(key, !is); redrawn(); } : onclick;
  const line = el(tap ? "button" : "div", { class: "m-row", type: tap ? "button" : null, onclick: tap, "aria-expanded": open ? String(is) : null, key: open ? null : key }, lead ?? (tone ? dot(tone) : null), el("span", { class: "grow" }, title, sub ? el("small", {}, sub) : null), end !== null && end !== undefined && end !== "" ? el("span", { class: "end" }, end) : null, tap ? chevron() : null);
  return open ? el("div", { key }, line, el("div", { class: "m-fold", "data-open": is }, el("div", {}, el("div", { class: "in" }, is || opened.has(key) ? (typeof open === "function" ? open() : open) : null)))) : line;
}
const card = (...kids) => el("div", { class: "m-card" }, kids);
/** What the user can say to an agent about this. */
const ask = (text) => el("p", { class: "m-ask", title: "Say this to an agent" }, svg("svg", { viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round", role: "img", "aria-label": "Tell an agent:" }, svg("path", { d: "M7.9 20A9 9 0 1 0 4 16.1L2 22Z" })), el("span", {}, text));
const facts = (...pairs) => el("dl", { class: "m-facts" }, pairs.filter((p) => p && p[1] !== null && p[1] !== undefined && p[1] !== "").map(([k, ...v]) => [el("dt", {}, k), el("dd", {}, v)]));
/** An amount as a bar: `share` 0 to 1, `mark` 0 to 1 is where its limit is. */
const meter = (name, value, share, { of, tone = "now", mark } = {}) => el("div", { class: "m-meter", "data-tone": tone, key: `meter-${name}` }, el("p", {}, el("span", {}, name), el("b", {}, value, of ? el("span", {}, ` ${of}`) : null)), el("div", {}, el("i", { style: { width: `${Math.max(0, Math.min(1, share || 0)) * 100}%` } }), mark !== undefined ? el("u", { style: { left: `${mark * 100}%` } }) : null));
/**
 * Lines over a common ground. lines: [{ points: [[x, y | null], ...], tone, area }], marks: [{ y, tone }] are dashed. The ends of y come from the data, or from `low` and `high`. `axis`: texts below, left to right. `at(x)`: called while a pointer is over it, and with null after; `here`: the x to point out.
 */
function chart({ lines, marks = [], low, high, height = 140, axis, label, at, here, spark = false }) {
  const all = lines.flatMap((l) => l.points).filter((p) => Number.isFinite(p[1])), xs = all.map((p) => p[0]), ys = [...all.map((p) => p[1]), ...marks.map((m) => m.y)], x0 = Math.min(...xs), x1 = Math.max(...xs), lo = low ?? Math.min(...ys), hi = high ?? Math.max(...ys), pad = 3, H = 100;
  const px = (x) => (x1 === x0 ? 50 : ((x - x0) / (x1 - x0)) * 100).toFixed(2), py = (y) => (hi === lo ? H / 2 : H - pad - ((Math.min(hi, Math.max(lo, y)) - lo) / (hi - lo)) * (H - 2 * pad)).toFixed(2);
  const draw = ({ points, tone = "now", area }) => { let d = "", on = false, first = null, last = null; for (const [x, y] of points) { if (!Number.isFinite(y)) { on = false; continue; } d += `${on ? "L" : "M"}${px(x)} ${py(y)}`; on = true; first ??= x; last = x; } return svg("g", { "data-tone": tone }, area && d.lastIndexOf("M") === 0 ? svg("path", { class: "area", d: `${d}L${px(last)} ${H}L${px(first)} ${H}z` }) : null, svg("path", { d: d || "M0 0" })); };
  const seek = at ? (e) => { const r = e.currentTarget.getBoundingClientRect(); at(x0 + Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * (x1 - x0)); } : null;
  const pic = svg("svg", { class: spark ? "m-chart m-spark" : "m-chart", viewBox: `0 0 100 ${H}`, preserveAspectRatio: "none", style: spark ? null : { height: `${height}px` }, role: "img", "aria-label": label, onpointermove: seek, onpointerleave: at ? () => at(null) : null },
    spark ? null : svg("line", { class: "rule", x1: 0, x2: 100, y1: H, y2: H }), marks.map((m) => svg("line", { class: "mark", "data-tone": m.tone, x1: 0, x2: 100, y1: py(m.y), y2: py(m.y) })), all.length ? lines.map(draw) : null, here !== null && here !== undefined ? svg("line", { class: "rule", "data-tone": "text", x1: px(here), x2: px(here), y1: 0, y2: H }) : null);
  return axis ? el("div", {}, pic, el("p", { class: "m-axis" }, axis.map((a) => el("span", {}, a)))) : pic;
}
/** The small view: a drawing (or a tone for a dot), what stands out, and one more line. */
const small = (lead, text, sub) => el("div", { class: "m-glance" }, typeof lead === "string" ? dot(lead) : lead, el("div", { class: "grow" }, el("p", {}, el("b", {}, text)), sub ? el("p", { class: "dim" }, sub) : null));

/**
 * views: [{ id, name, draw(data, status), badge?(data), when?(data) }]: without `when` a tab is always there. `empty(data, status)`: what to show instead of all that, or null. `head(data, status)`: above the tabs, always in sight. `glance(data, status)`: the small view.
 * Returns { redraw, go(id), act(action, label, set) }.
 */
function start({ views, head, empty, glance }) {
  const top = el("header", { class: "k-head" }), nav = el("nav", { class: "k-tabs", role: "tablist" }), stage = el("main", { class: "k-stage" }), alone = el("main", { class: "k-alone" });
  const tabs = views.map((v) => el("button", { type: "button", role: "tab", onclick: () => go(v.id) })), boxes = views.map((v) => el("section", { class: `k-view v-${v.id}`, role: "tabpanel", "aria-label": v.name, tabindex: "-1" }));
  nav.append(...tabs); stage.append(...boxes); document.body.append(top, nav, stage, alone);
  let status = null, view = "tall", now = views[0].id, held = false, late = false;
  const busy = new Map();
  const list = (x) => add(document.createElement("div"), [x ?? []]).childNodes;
  const fill = (box, x) => children(box, [...list(x)]);
  const there = (v) => !v.when || !!v.when(status?.data ?? null);
  function draw() {
    if (!status) return;
    if (held) { late = true; return; } // nothing moves under a finger
    const d = status.data ?? null, none = view !== "small" && empty?.(d, status), single = view === "small" || none;
    document.body.dataset.view = view; document.body.toggleAttribute("data-alone", !!single);
    if (single) return fill(alone, none || glance(d, status));
    fill(top, head?.(d, status)); top.hidden = !top.childNodes.length; if (!there(views.find((v) => v.id === now))) now = views.find(there).id;
    nav.hidden = views.filter(there).length < 2;
    views.forEach((v, i) => {
      const on = v.id === now, b = v.badge?.(d);
      tabs[i].hidden = !there(v); tabs[i].setAttribute("aria-selected", String(on)); tabs[i].tabIndex = on ? 0 : -1; boxes[i].hidden = !on;
      children(tabs[i], [...list([v.name, b ? el("span", { class: "k-badge", "data-tone": b.tone }, b.text ?? "") : null])]);
      if (on) fill(boxes[i], v.draw(d, status));
    });
  }
  function go(id) {
    if (id === now || !views.some((v) => v.id === id && there(v))) return;
    // Where the page itself scrolls, it must not get shorter under the tabs.
    if (view === "tall") stage.style.minHeight = `${Math.max(stage.offsetHeight, parseFloat(stage.style.minHeight) || 0)}px`;
    now = id; draw();
  }
  nav.addEventListener("keydown", (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (!step) return;
    const all = views.filter(there), v = all[(all.findIndex((x) => x.id === now) + step + all.length) % all.length]; go(v.id); tabs[views.indexOf(v)].focus(); e.preventDefault();
  });
  /** A button that asks MnM to run one of the mod's actions. It says so until the next report. */
  const act = (action, label, set = {}) => el("button", { type: "button", class: "m-btn", ...set, disabled: busy.has(action), onclick: () => { say({ type: "mnm-act", action }); clearTimeout(busy.get(action)); busy.set(action, setTimeout(() => { busy.delete(action); draw(); }, 6000)); setTimeout(draw); } }, label);
  addEventListener("pointerdown", () => { held = true; }, true);
  for (const e of ["click", "pointercancel", "blur"]) addEventListener(e, () => { held = false; if (late) { late = false; draw(); } }, true);
  addEventListener("pointerup", () => setTimeout(() => { held = false; if (late) { late = false; draw(); } }, 60), true);
  addEventListener("message", ({ source, data }) => {
    if (source !== parent || data?.type !== "mnm-state") return;
    document.documentElement.dataset.theme = data.theme;
    // The colours of the panel around it, which follow the user's own theme.
    for (const [k, v] of Object.entries(data.look ?? {})) if (/^--m-[a-z-]+$/.test(k) && typeof v === "string" && CSS.supports("color", v)) document.documentElement.style.setProperty(k, v);
    view = data.view ?? "tall";
    if (data.status) { status = data.status; for (const t of busy.values()) clearTimeout(t); busy.clear(); }
    draw(); size();
  });
  let told = 0;
  const size = () => { if (view === "full") return; const px = Math.ceil([...document.body.children].reduce((n, c) => n + (c.hidden ? 0 : c.offsetHeight), 0)); if (px && px !== told) { told = px; say({ type: "mnm-height", px }); } };
  const watch = new ResizeObserver(size); for (const x of [top, nav, stage, alone]) watch.observe(x);
  redrawn = draw;
  say({ type: "mnm-ready" });
  return { redraw: draw, go, act };
}
