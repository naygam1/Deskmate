// The frame around every page: sidebar, window buttons, and moving between pages.
import { $, badge, beside, day, design, due, go, h, hear, icon, me, mount, on, state, tell, toast } from "./kit.js";
import { isDark, look, setLook, startLook } from "./look.js";
import { calendar, openEvent } from "./calendar.js";
import { characters } from "./characters.js";
import { chat } from "./chat.js";
import { home } from "./home.js";
import { pictures } from "./pictures.js";
import { ahead, colorOf, shown } from "./plans.js";
import { notes, ringing } from "./reminders.js";
import { settings } from "./settings.js";
import { pill, reins } from "./talk.js";

const screens = { home, chat, calendar, notes, characters, pictures, settings };
const PAGES = Object.fromEntries(design.pages.map(([key, title, glyph]) => [key, [title, glyph, screens[key]]]));

// -- the window's own buttons ------------------------------------------------------------------------
const glyph = d => { const svg = icon("minus", "10px"); svg.setAttribute("viewBox", "0 0 10 10"); svg.firstChild.setAttribute("d", d); return svg; };
const grow = h("button.max", { title: "Maximize", onclick: () => tell("maximize") });
const caption = h("div", { id: "caption" }, h("button.low", { title: "Minimize", onclick: () => tell("minimize") }, glyph("M.5 5h9")), grow,
  h("button.shut", { title: "Close", onclick: () => tell("close") }, glyph("M.7.7l8.6 8.6M9.3.7L.7 9.3")));

// -- the sidebar ----------------------------------------------------------------------------------------
const { view, main, face, status, who, links, sitting, next, playing, voice, lamp, palette, panel } = mount("app");
/** A small button of the frame, and the name that shows when you point at it. */
const label = (button, name, text) => button.replaceChildren(icon(name), h("span", text));
who.onclick = () => go("chat");
who.after(pill(), reins());
ringing();
sitting.onclick = () => {
  sitting.classList.remove("hop");
  void sitting.offsetWidth;
  sitting.classList.add("hop");
};
voice.onclick = () => state.voice.available && tell("voice");
lamp.onclick = () => setLook({ mode: isDark() ? "light" : "dark" }, { gently: true });
label(palette, "palette", "Make it yours");
palette.onclick = () => {
  go("settings");
  dispatchEvent(new CustomEvent("open-settings", { detail: "look" }));
};
panel.onclick = () => setLook({ sideStyle: look.sideStyle === "full" ? "slim" : "full" }, { gently: true });

on("art", () => { face.src = state.art.face; sitting.src = state.art.sitting; });
on("status busy mood", () => {
  const said = state.status?.text ?? "", calm = !state.status?.alert && /^(online|connected|)$/i.test(said);
  status.textContent = state.busy && calm ? "thinking…" : calm ? state.mood || "Online" : said;
  status.title = status.textContent.length > 24 ? said : "";
  who.classList.toggle("bad", !!state.status?.alert);
  who.classList.toggle("busy", !!state.busy);
});
let listed = "";
on("look", () => {
  const pages = [...look.pages.filter(name => PAGES[name] && !look.hidden.includes(name)), "settings"];
  if (String(pages) !== listed) {
    listed = String(pages);
    links.replaceChildren(...pages.map(name => h("button", { value: name, onclick: () => go(name) }, icon(PAGES[name][1], "1.35rem"), h("span", PAGES[name][0]), h("em"))), h("i.glow"));
    light();
  }
  label(lamp, isDark() ? "sun" : "moon", isDark() ? "Light look" : "Dark look");
  label(panel, "panel", look.sideStyle === "full" ? "Icons only" : "Names too");
  counts();
});
on("voice", () => {
  const { available, on } = state.voice;
  label(voice, on ? "voice" : "mute", !available ? "No voice yet" : on ? "The voice is on" : "The voice is off");
  voice.ariaDisabled = String(!available);
});
on("music", () => {
  playing.hidden = !state.music;
  playing.replaceChildren(h("div.bars", h("i"), h("i"), h("i"), h("i")), h("span", state.music));
  playing.title = state.music;
});
on("plans look alarms", () => {  // a plan, a reminder or an alarm: whichever comes first
  const things = ahead().filter(entry => !entry.allDay && shown(entry)).map(entry => ({ at: day(entry.date).setMinutes(entry.start) / 1000, title: entry.row.title,
    sign: entry.reminder ? "bell" : "calendar", color: colorOf(entry), open: event => openEvent(event.currentTarget, entry) }));
  const alarm = state.alarms?.next;
  if (alarm) things.push({ at: Date.parse(alarm.next) / 1000, title: alarm.label || "Alarm", sign: "alarm", color: "var(--accent)", open: () => go("notes") });
  const first = things.filter(thing => thing.at * 1000 > Date.now()).sort((a, b) => a.at - b.at)[0] ?? things[0];
  next.style.setProperty("--c", first?.color ?? "var(--accent)");
  next.replaceChildren(badge(first?.sign ?? "check"), first ? h("span", h("small", `Next, ${due(first.at).replace("today ", "at ")}`.replace("Next, now", "Now")), h("b", first.title))
    : h("span", h("b", "Nothing planned"), h("small", "Enjoy it.")));
  next.onclick = first?.open ?? (() => go("calendar"));
});

let seen = 0;  // the last message you had before your eyes
const unread = () => (state.chat ?? []).filter(item => item.who === "mate" && !item.old && item.id > seen).length;
function counts() {
  const soon = state.reminders?.filter(item => item.due * 1000 < new Date().setHours(24, 0, 0, 0)).length;
  const numbers = look.counts === false ? {} : { chat: unread(), notes: soon };
  for (const button of links.querySelectorAll("button")) $("em", button).textContent = numbers[button.value] || "";
}
on("reminders minute", () => state.look && counts());

// -- pages ------------------------------------------------------------------------------------------------
const built = {};
let open = "";

function light() { for (const button of links.querySelectorAll("button")) button.ariaCurrent = button.value === open ? "page" : "false"; }

function page(name) {
  if (!built[name]) {
    const { title, sub, before = [], tools = [], body, shown: shown_ } = PAGES[name][2]();  // sub: one soft line beside the title
    const el = h("section.page", { "aria-label": PAGES[name][0], inert: true }, h("header.top", before, h("div.title", title, sub), h("span.grow"), tools), body);
    built[name] = { el, shown: shown_ };
    main.append(el);
  }
  return built[name];
}

on("page", () => {
  const name = PAGES[state.page] ? state.page : "home", places = [...look.pages, "settings"];
  if (name === open || state.starting) return;
  main.classList.toggle("first", !open);  // nothing to fade from: it is simply there
  const fresh = page(name);
  for (const { el } of Object.values(built)) for (const moving of el.getAnimations()) moving.finish();  // clicked on before that page was there: it is now, or the window goes dark between three half ones
  open = name;
  for (const [other, { el }] of Object.entries(built)) {  // all in one frame: one page out, the other in
    el.classList.toggle("on", other === name);
    el.classList.toggle("later", places.indexOf(other) > places.indexOf(name));
    el.inert = other !== name;
  }
  if (name === "chat") { read(); says.hidePopover(); }
  light();
  fresh.shown?.();
});

// -- what is said while you are on another page ----------------------------------------------------------------
const placeSays = () => sitting.offsetParent ? beside(says, sitting, "above") : beside(says, who.offsetParent ? who : links, "right");  // the little one says it, when it is there
addEventListener("resize", () => says.matches(":popover-open") && placeSays());
const says = h("button.says.float", { popover: "manual", onclick: () => { says.hidePopover(); go("chat"); } });
let quiet = 0;
const read = () => { if (open === "chat" || state.talk) seen = state.chat?.at(-1)?.id ?? 0; counts(); };
on("chat heard", read);
on("heard", () => {
  const { text } = state.heard;
  if (open === "chat" || state.talk || !text.trim() || state.starting) return;  // out loud, you have heard it
  says.replaceChildren(h("b", me), h("span", text.length > 260 ? `${text.slice(0, 257).trimEnd()}…` : text));
  if (!says.matches(":popover-open")) says.showPopover();
  placeSays();
  clearTimeout(quiet);
  quiet = setTimeout(() => says.hidePopover(), 6000 + 45 * Math.min(text.length, 260));
});

// -- while the program behind this window starts -----------------------------------------------------------------------
const { door, figure, waking } = mount("starting");
on("art", () => { figure.src = state.art.figure; });
on("starting", () => {
  waking.textContent = state.starting;
  door.hidden = !state.starting;
  view.hidden = !!state.starting;
  if (state.starting || open) return;
  delete state.page;  // it was told before anything could be shown, and go() would take it for open
  go(state.first ? "characters" : PAGES[look.start] ? look.start : "home");
  if (state.first) toast("Who should live on your desktop? Choose one, or make your own.");
  const rest = Object.keys(PAGES), next = () => { const name = rest.shift(); if (name) { page(name); requestIdleCallback(next); } };
  requestIdleCallback(next);  // the other pages are drawn before you open them
});
on("maximized", () => {
  document.documentElement.dataset.full = state.maximized;
  grow.replaceChildren(glyph(state.maximized ? "M3 2.5V.7h6.3V7H7.5M.7 2.7h6.6v6.6H.7z" : "M.8.8h8.4v8.4H.8z"));
  grow.title = state.maximized ? "Back to size" : "Maximize";
});

// -- keys that work everywhere ------------------------------------------------------------------------------------------
addEventListener("keydown", event => {
  if (!event.ctrlKey || event.altKey || state.starting || view.inert || $("dialog[open]")) return;  // inert: the talking view is over it
  const pages = [...links.querySelectorAll("button")].map(button => button.value), n = Number(event.key);
  if (n >= 1 && pages[n - 1]) go(pages[n - 1]);
  else if (event.key === ",") go("settings");
  else if (event.key.toLowerCase() === "n") { go("calendar"); dispatchEvent(new Event("new-event")); }
  else if (event.key === "=" || event.key === "+") setLook({ size: Math.min(20, look.size + 1) });
  else if (event.key === "-") setLook({ size: Math.max(12, look.size - 1) });
  else if (event.key === "0") setLook({ size: 15 });
  else return;
  event.preventDefault();
});
let warmed = 0;
addEventListener("input", event => {  // a question is coming, and the model takes some seconds to load
  if (!event.target.closest(".ask, .composer") || Date.now() - warmed < 60000) return;
  warmed = Date.now();
  tell("warm");
});
// the engine's own right-click menu helps in text boxes; anywhere else it is a browser's
addEventListener("contextmenu", event => { if (!event.target.closest("input, textarea") && !String(getSelection())) event.preventDefault(); });

document.body.append(h("div", { id: "backdrop" }, h("i"), h("i"), h("i")), h("div", { id: "handle" }), view, door, caption, h("div", { id: "stretch", onpointerdown: () => tell("stretch") }), says, h("div", { id: "toasts", popover: "manual", role: "status" }));
hear("look", startLook);
// The window stays unseen until the page is on it: the engine says when this new dot has reached the screen.
let dot = h("i");
new PerformanceObserver(() => tell("drawn")).observe({ type: "element" });
hear("shown", () => { dot.remove(); document.body.append(dot = h("i", { id: "dot", elementtiming: "shown" }, ".")); });
tell("ready");
