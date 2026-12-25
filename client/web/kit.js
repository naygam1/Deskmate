// The small pieces every page is built from, and the line to the Python side.
import { ICONS } from "./icons.js";

export const $ = (selector, from = document) => from.querySelector(selector);

/** h("button.main", {onclick}, icon("send"), "Send") makes an element. Text stays text, never HTML. */
export function h(spec, props, ...kids) {
  const [tag, ...classes] = spec.split("."), el = document.createElement(tag || "div");
  el.className = classes.join(" ");
  if (tag === "img") el.decoding = "sync";  // a picture is there from the first frame, or not at all
  if (props instanceof Node || Array.isArray(props) || typeof props !== "object") { kids.unshift(props); props = null; }
  for (const [key, value] of Object.entries(props ?? {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "style") for (const [name, v] of Object.entries(value)) el.style.setProperty(name, v);
    else if (key in el && key !== "list" && key !== "popover") el[key] = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...kids.flat(9).filter(kid => kid !== undefined && kid !== null && kid !== false && kid !== ""));
  return el;
}

export function icon(name, size = "1.3em") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), path = document.createElementNS(svg.namespaceURI, "path");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.classList.add("icon");
  svg.style.width = svg.style.height = size;
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

/** An icon on a soft square of its own colour: "amber", "green", "blue", "violet", "bad", or the accent. */
export const badge = (name, tone = "") => h("i.badge", { style: tone ? { "--tone": `var(--${tone})` } : {} }, icon(name, "1.2rem"));

// -- what the program knows, and who wants to hear about it ------------------------------------------------

export const state = {}, watchers = [];

/** Run act(changed names) now, and whenever one of `names` changes. */
export function on(names, act) {
  const watcher = { names: names.split(" "), act };
  watchers.push(watcher);
  if (watcher.names.some(name => name in state)) act(new Set(watcher.names));
}

export function put(news) {
  Object.assign(state, news);
  for (const { names, act } of watchers) {
    const changed = new Set(names.filter(name => name in news));
    if (changed.size) try { act(changed); } catch (error) { trouble(error); }
  }
}

/** As on(), for what only `page` shows: news that comes while another page is open waits until you are back. */
export function onPage(page, names, act) {
  let late = null;  // null: never drawn, and that is done right away
  on(names, changed => {
    if (late && state.page !== page) return changed.forEach(name => late.add(name));
    late = new Set();
    act(changed);
  });
  on("page", () => {
    if (state.page !== page || !late?.size) return;
    const news = late;
    late = new Set();
    act(news);
  });
}

const port = window.chrome.webview, waiting = new Map(), hears = {};
let asked = 0;

/** Tell Python something, or `await call(...)` its answer. A refusal is thrown as an Error in plain words. */
export const tell = (name, more = {}) => port.postMessage({ ...more, do: name });
export const call = (name, more = {}) => new Promise((resolve, reject) => {
  waiting.set(++asked, { resolve, reject });
  port.postMessage({ ...more, do: name, ask: asked });
});
export const hear = (name, act) => { hears[name] = act; };

port.addEventListener("message", ({ data }) => {
  if (data.set) put(data.set.look ? { ...data.set, look: hears.look(data.set.look) } : data.set);  // dressed before anything is drawn
  if (data.say) hears.say?.(data.say);
  if (data.event) hears[data.event]?.();
  if (data.answer) {
    const { resolve, reject } = waiting.get(data.answer) ?? {};
    waiting.delete(data.answer);
    if (data.error) reject?.(new Error(data.error)); else resolve?.(data.value);
  }
});

function trouble(error) { console.error(error); tell("trouble", { text: `${error?.message} ${error?.stack ?? ""}` }); }
addEventListener("error", event => trouble(event.error ?? event));
addEventListener("unhandledrejection", event => { event.preventDefault(); toast(event.reason?.message ?? "That didn't work.", "bad"); });

// -- words and times -----------------------------------------------------------------------------------

export const iso = day => `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
export const day = (text, add = 0) => { const [y, m, d] = text.split("-").map(Number); return new Date(y, m - 1, d + add); };
export const today = (add = 0) => { const now = new Date(); return iso(new Date(now.getFullYear(), now.getMonth(), now.getDate() + add)); };
export const words = (date, options) => new Intl.DateTimeFormat("en-GB", options).format(date);

/** 570 minutes is 09:30, or 9:30 am. */
export function clock(minutes) {
  const hour = Math.floor(minutes / 60) % 24, minute = String(minutes % 60).padStart(2, "0");
  if (state.look.clock24) return `${String(hour).padStart(2, "0")}:${minute}`;
  return `${hour % 12 || 12}${minute === "00" ? "" : ":" + minute} ${hour < 12 ? "am" : "pm"}`;
}

/** The same time in big light numbers, always with its minutes: a lone 7 is no clock. */
export function bigTime(minutes) {
  const [time, half] = clock(minutes).split(" ");
  return h("b.big-time", time.includes(":") ? time : `${time}:00`, half && h("small", half));
}

/** "in 25 min", "today 18:30", "tomorrow 09:00", "Fri 12 Dec 09:00" for a time in seconds. */
export function due(seconds) {
  const at = new Date(seconds * 1000), minutes = (at - Date.now()) / 60000, time = clock(at.getHours() * 60 + at.getMinutes());
  if (minutes < 0) return "now";
  if (minutes < 59.5) return `in ${Math.max(1, Math.round(minutes))} min`;
  const name = iso(at) === today() ? "today" : iso(at) === today(1) ? "tomorrow" : words(at, { weekday: "short", day: "numeric", month: "short" });
  return `${name} ${time}`;
}

// -- things that float above the page --------------------------------------------------------------------

/** Put `el` under (or over, or beside) `anchor`, always inside the window. */
export function beside(el, anchor, where = "under") {
  const a = anchor.getBoundingClientRect(), b = { width: el.offsetWidth, height: el.offsetHeight }, gap = 8, edge = 10;
  const spot = { under: [a.left, a.bottom + gap], over: [a.left, a.top - b.height - gap], "under-end": [a.right - b.width, a.bottom + gap],
                 right: [a.right + gap, a.top], above: [a.right - gap, a.top + a.height * .45 - b.height] }[where];
  if (where.startsWith("under") && spot[1] + b.height > innerHeight - edge) spot[1] = a.top - b.height - gap;
  if (["right", "above"].includes(where) && spot[0] + b.width > innerWidth - edge) spot[0] = a.left - b.width - gap;
  const left = Math.max(edge, Math.min(spot[0], innerWidth - b.width - edge)), top = Math.max(edge, Math.min(spot[1], innerHeight - b.height - edge));
  Object.assign(el.style, { left: `${left}px`, top: `${top}px`, transformOrigin: `${a.left + a.width / 2 - left}px ${a.top + a.height / 2 - top}px` });  // it grows out of what opened it
}

/** A card that closes when you click elsewhere or press Escape. null when this click was the one that closed it. */
export function pop(anchor, where, spec, ...kids) {
  if (performance.now() - (anchor.closedAt ?? -1000) < 400) return null;
  const card = h(spec, { popover: "auto" }, ...kids);
  (anchor.closest("dialog") ?? document.body).append(card);
  card.addEventListener("toggle", event => { if (event.newState === "closed") { anchor.closedAt = performance.now(); setTimeout(() => card.remove(), 250); } });
  card.showPopover();
  beside(card, anchor, where);
  return card;
}

/** items: {icon, text, act, on, bad}, words to read, or null for a line. */
export function menu(anchor, items, where) {
  const list = pop(anchor, where, "div.menu.float", items.map(item => typeof item === "string" ? h("small", item) : item ? h("button", {
    role: "menuitem", className: item.bad ? "bad" : "", onclick: () => { list.hidePopover(); item.act(); },
  }, icon(item.icon), h("span", item.text), item.on && icon("check")) : h("hr")));
  if (!list) return;
  list.role = "menu";
  const rows = [...list.querySelectorAll("button")];
  list.onkeydown = event => {
    if (event.key === "Tab") list.hidePopover();
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    rows.at((rows.indexOf(document.activeElement) + step) % rows.length).focus();
  };
  rows[0].focus();
}

/** A card in the middle of the window, over everything. */
export function sheet(spec, ...kids) {
  const box = h(`dialog.${spec}`, { closedby: spec.includes("editor") ? "closerequest" : "any" }, ...kids);  // a slip of the mouse must not lose what you typed
  box.addEventListener("close", () => setTimeout(() => box.remove(), 250));
  document.body.append(box);
  box.showModal();
  return box;
}

/** Ask first. True only when the named button is pressed. */
export const sure = (question, detail, yes = "Delete") => new Promise(done => {
  const box = sheet("sheet.ask.float", h("h2", question), h("p", detail),
    h("div.actions", h("button.btn", { onclick: () => box.close("") }, "Cancel"),
      h("button.btn.bad", { onclick: () => box.close("yes"), autofocus: true }, yes)));
  box.addEventListener("close", () => done(box.returnValue === "yes"));
});

let back = null;  // takes back the last thing that can be
addEventListener("keydown", event => { if (event.ctrlKey && event.key === "z" && back && !event.target.closest("input, textarea")) { event.preventDefault(); back(); } });
/** With `undo` there is a way back for a few seconds: the button, or Ctrl+Z. */
export function toast(text, kind = "", undo) {
  const note = h(`div.toast.float.${kind}`, badge(kind === "bad" ? "bell" : "check", kind || "green"), h("span", text)), stack = $("#toasts");
  const gone = () => { if (back === revert) back = null; note.classList.add("gone"); setTimeout(() => note.remove(), 300); };
  const revert = () => { if (!note.matches(".gone")) { gone(); undo().catch(failed); } };
  if (undo) { note.append(h("button.link", { title: "Ctrl+Z", onclick: revert }, "Undo")); back = revert; }
  if (stack.matches(":popover-open") && $("dialog[open]")) stack.hidePopover();  // again, to lie over the dialog too
  stack.showPopover();
  stack.append(note);
  setTimeout(gone, undo ? 7000 : 2500 + 45 * text.length);
}
export const failed = error => toast(error.message, "bad");

// -- controls --------------------------------------------------------------------------------------------------

export function toggle(value, change, label) {
  const el = h("button.switch", { type: "button", role: "switch", "aria-checked": String(!!value), "aria-label": label });
  el.onclick = () => {
    const now = el.ariaChecked !== "true";
    el.ariaChecked = String(now);
    change(now);
  };
  return el;
}

/** A round check-off. */
export function tick(done, change, label) {
  const el = h("button.tick", { type: "button", role: "checkbox", "aria-checked": String(!!done), "aria-label": label, title: label }, icon("check", ".95rem"));
  el.onclick = event => {
    event.stopPropagation();
    if (el.ariaBusy === "true") return;  // told already, and not answered yet
    const now = el.ariaChecked !== "true";
    el.ariaChecked = String(now);
    change(now);
  };
  return el;
}

/** Mark one of the choices in `el`. Tab stops there once; the arrow keys walk along the others. */
function choose(el, value) {
  const all = [...el.querySelectorAll("[role=radio]")], picked = all.find(one => one.value === String(value));
  for (const one of all) {
    one.ariaChecked = String(one === picked);
    one.tabIndex = one === (picked ?? all[0]) ? 0 : -1;
  }
  el.onkeydown = event => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key], at = all.indexOf(event.target);
    if (!step || at < 0) return;
    event.preventDefault();
    all.at((at + step) % all.length).click();
  };
}

/** options: [[value, text, icon name]]. The lit part glides to the one you pick. */
export function segments(options, value, change, label) {
  const el = h("div.segments", { role: "radiogroup", "aria-label": label }, h("i"), options.map(([key, text, name]) => h("button", {
    type: "button", role: "radio", value: String(key), title: text ? "" : name, onclick: event => { el.pick(key); change(key); event.currentTarget.focus(); },
  }, name && icon(name), h("span", text))));
  el.pick = key => choose(el, key);
  el.pick(value);
  return el;
}

export function slider({ min = 0, max = 100, step = 1, unit = "" }, value, change, label) {
  const shown = h("output"), bar = h("input", { type: "range", min, max, step, value, "aria-label": label });
  const paint = () => {
    bar.style.setProperty("--at", `${(bar.value - min) / (max - min) * 100}%`);
    shown.textContent = bar.value + unit;
  };
  bar.oninput = () => { paint(); change(Number(bar.value)); };
  paint();
  return h("div.slider", bar, shown);
}

/** options: [[value, text]] */
export function select(options, value, change, label) {
  const el = h("select", { "aria-label": label, onchange: () => change(el.value) },
    options.map(([key, text]) => h("option", { value: key, selected: String(key) === String(value) }, text)));
  return el;
}

/** Colour dots, and one that opens every other colour. */
export function swatches(colors, value, change, label) {
  const any = h("input", { type: "color", value: value || colors[0], "aria-label": `${label}: any colour` });
  const el = h("div.swatches", { role: "radiogroup", "aria-label": label }, colors.map(color => h("button", {
    type: "button", role: "radio", "aria-label": color, value: color, style: { "--c": color },
    onclick: event => { pick(color); change(color); event.currentTarget.focus(); } })), h("label", { title: "Any other colour" }, any));
  const pick = color => {
    choose(el, color);
    any.parentElement.classList.toggle("on", !!color && !colors.includes(color));
  };
  any.oninput = () => { pick(any.value); change(any.value); };
  pick(value);
  return el;
}

// -- movement ---------------------------------------------------------------------------------------------------

export const EASE = "cubic-bezier(.2, .8, .2, 1)", SPRING = "linear(0, .35 11%, .79 23%, 1.02 34%, 1.07 44%, 1.04 58%, 1 76%, 1)";

/** How long things take, from the motion setting: 0 is no movement at all. */
export const pace = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--pace")) || 0;

/** Something new rises into place. */
export const enter = (el, wait = 0) => pace() && el.animate([{ opacity: 0, transform: "translateY(10px) scale(.97)" }, { opacity: 1, transform: "none" }],
  { duration: 420 * pace(), delay: wait * pace(), easing: SPRING, fill: "backwards" });

/** Remembers where `el` is; the answer fades it out there once it has left the box. */
function ghost(el) {
  const box = el.parentElement, from = el.getBoundingClientRect(), frame = box.getBoundingClientRect(), length = 160 * pace();
  return () => {
    if (!length) return;
    Object.assign(el.style, { position: "absolute", left: `${from.left - frame.left}px`, top: `${from.top - frame.top + box.scrollTop}px`, width: `${from.width}px`, height: `${from.height}px`, margin: 0, pointerEvents: "none" });
    el.inert = true;
    box.append(el);
    el.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "scale(.94)" }], { duration: length, easing: "ease-in" }).finished.finally(() => el.remove());
  };
}

/** Something leaves from where it is; what is around it closes the gap. */
export function leave(el) {
  const fade = ghost(el);
  glide(el.parentElement, () => el.remove());
  fade();
}

/** Make `els` what is in `box`. What is already there is not taken out, so it keeps its focus and its movement. */
export function place(box, els) {
  const keep = new Set(els);
  for (const el of [...box.children]) if (!keep.has(el)) el.remove();
  els.forEach((el, n) => { if (box.children[n] !== el) box[el.parentNode === box ? "moveBefore" : "insertBefore"](el, box.children[n] ?? null); });
}

/** Do `change`. When it drew the thing that had the keyboard again, the new one has it now. */
export function keepFocus(box, change) {
  const had = document.activeElement, path = [];
  if (box.contains(had)) for (let el = had; el !== box; el = el.parentElement) path.unshift([...el.parentElement.children].indexOf(el));
  change();
  if (path.length && !had.isConnected) path.reduce((el, n) => el?.children[n], box)?.focus({ preventScroll: true });
}

/** Show `items` ({id, …}) in `box` (class "rows"), one element each. What stayed the same stays the same element and glides,
 *  what is new rises, what is gone leaves. draw(item, old) is asked again only when the item changed: it makes a new element,
 *  or changes the old one and hands it back. none() fills an empty box. */
export function rows(box, items, draw, none) {
  const had = box.rows, now = new Map(), fresh = [];
  for (const item of items) {
    const as = JSON.stringify(item), old = had?.get(item.id);
    now.set(item.id, old?.as === as ? old : { as, el: draw(item, old?.el) });
    if (!old) fresh.push(now.get(item.id).el);
  }
  box.rows = now;
  const fill = () => keepFocus(box, () => place(box, now.size ? [...now.values()].map(row => row.el) : none ? [none()] : []));
  if (!had || !box.checkVisibility({ opacityProperty: true })) return fill();
  const gone = [...had].filter(([id, { el }]) => !now.has(id) && el.parentElement === box).map(([, { el }]) => ghost(el));
  glide(box, fill);
  for (const fade of gone) fade();
  fresh.forEach((el, n) => enter(el, Math.min(n, 5) * 30));
}

/** Move things around in `box`, and let them glide to their new places. */
export function glide(box, change) {
  const before = new Map([...box.children].map(el => [el, el.getBoundingClientRect()])), length = 340 * pace();
  change();
  const els = length ? [...box.children].filter(el => before.has(el)) : [];
  for (const el of els) el.gliding?.cancel();  // still on its way: go on from where it is seen, to where it really belongs
  const after = els.map(el => el.getBoundingClientRect());
  els.forEach((el, n) => {
    const x = before.get(el).left - after[n].left, y = before.get(el).top - after[n].top;
    if (x || y) el.gliding = el.animate([{ transform: `translate(${x}px, ${y}px)` }, { transform: "none" }], { duration: length, easing: EASE });
  });
}

/** A centred line for a list with nothing in it. */
export const empty = (name, text, ...more) => h("div.empty", icon(name, "1.8rem"), h("p", text), ...more);

/** Open a page, and let Python know which lists it needs. */
export const go = page => { if (state.page !== page) { tell("page", { page }); put({ page }); } };

// A single startup request supplies Rust's layouts and design choices.
export const design = await call("design");
export const me = design.name;  // the character's
const named = value => typeof value === "string" ? value.replaceAll("{name}", () => me) : value;

/** Build a view once, returning its named controls for platform input and live updates. */
export function mount(name) {
  const controls = Object.create(null);
  function render({ tag, props, key, text, children = [] }) {
    if (tag === "icon") return icon(text);
    const element = h(tag, Object.fromEntries(Object.entries(props ?? {}).map(([name, value]) => [name, named(value)])), named(text), children.map(render));
    if (key) controls[key] = element;
    return element;
  }
  render(design.views[name]);
  return controls;
}
