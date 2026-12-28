// Settings: every choice in one place. Looks change the window as you move them; the rest is kept by Python.
import { $, badge, call, clock, EASE, failed, go, h, icon, keepFocus, me, mount, on, pace, rows, segments, select, sheet, slider, state, sure, swatches, tell, toast, toggle } from "./kit.js";
import { timeField } from "./calendar.js";
import { googleCalendars, pairPhone } from "./connect.js";
import { ACCENTS, DEFAULTS, THEMES, look, pictureUrl, setLook } from "./look.js";

let values = {}, own = false, show = () => {}, fontNames;
const change = changes => { own = true; setLook(changes); own = false; };  // `own`: this page already shows it
const again = () => dispatchEvent(new Event("settings-again"));
const save = (key, value) => call("set", { key, value }).then(now => { values = now; show(); }, error => { failed(error); again(); });
const late = {};
const soon = (key, value) => { clearTimeout(late[key]); late[key] = setTimeout(() => save(key, value), 250); };  // while it is still being moved

// -- rows ---------------------------------------------------------------------------------------------
const built = [];  // every row there is, for the search
const findable = (el, name, when) => { built.push(Object.assign(el, { called: name, fits: when })); return el; };
const row = (name, hint, control, when) => findable(h("div.row", h("span", name, hint && h("small", hint)), control), name, when);
const tall = (...what) => { const el = row(...what); el.classList.add("tall"); return el; };
const group = (name, ...rows) => h("section.group", name && h("h3", name), h("div.card", rows));
const button = (text, act, spec = "button.btn") => h(spec, { onclick: act }, text);

const flip = (key, name, hint, when) => row(name, hint, toggle(look[key], value => change({ [key]: value }), name), when);
const slide = (key, name, range, hint, when) => row(name, hint, slider(range, look[key], value => change({ [key]: value }), name), when);
const choose = (key, name, options, hint, when) => row(name, hint, segments(options, look[key], value => change({ [key]: value }), name), when);
const color = (key, name, hint, when) => row(name, hint, swatches(ACCENTS, look[key], value => change({ [key]: value }), name), when);
const keep = (key, name, hint) => row(name, hint, toggle(values[key], value => save(key, value), name));
const shut = (key, name, usual, hint) => row(name, hint, h("span.pair", h("input", { type: "color", "aria-label": name, value: look[key] || usual, oninput: event => change({ [key]: event.target.value }) }),
  h("button.round", { title: "Back to the theme's colour", "aria-label": `${name}: back to the theme's colour`, onclick: () => setLook({ [key]: "" }) }, icon("undo", "1.05em"))));

/** One of your pictures. Tab stops here once, the arrow keys walk along. */
function strip(key, name, hint, first, when) {
  const el = h("div.strip", { role: "radiogroup", "aria-label": name }, [...first, ...(state.pictures ?? []).map(picture => [picture.name])].map(([value, text]) => h("button", {
    type: "button", role: "radio", value, "aria-label": text ?? "A picture", onclick: event => { change({ [key]: value }); mark(); event.currentTarget.focus(); },
  }, text ?? h("img", { src: pictureUrl(value), alt: "", loading: "lazy", decoding: "async" }))));
  const mark = () => {
    const all = [...el.children], picked = all.find(one => one.value === look[key]);
    for (const one of all) { one.ariaChecked = String(one === picked); one.tabIndex = one === (picked ?? all[0]) ? 0 : -1; }
  };
  el.onkeydown = event => {
    const next = { ArrowRight: "nextElementSibling", ArrowLeft: "previousElementSibling" }[event.key];
    if (next) { event.preventDefault(); event.target[next]?.click(); }
  };
  mark();
  return tall(name, hint, el, when);
}

// -- themes ------------------------------------------------------------------------------------------------
/** A small window that wears the theme. */
const mini = (name, theme, act, remove) => h("div.theme", h("button", {
  "aria-pressed": String(Object.entries(theme).every(([key, value]) => JSON.stringify(look[key]) === JSON.stringify(value))), onclick: act,
}, h("span.mini", { className: `mini ${theme.mode} ${theme.back}`, style: {
  "--pick": theme.accent, "--tint": theme.tint,
  "--p": state.pictures?.some(item => item.name === theme.picture) ? `url("${pictureUrl(theme.picture)}")` : "none"
} }, h("i", h("b"), h("b"), h("b"), h("b")), h("i"), h("i", h("b")), h("i", h("b"))), name),
remove && h("button.round", { "aria-label": `Delete ${name}`, onclick: remove }, icon("close", "0.9em")));

function keepLook() {
  const name = h("input.big", { placeholder: "Name it", maxLength: 24, "aria-label": "Name of this look" });
  const box = sheet("sheet.ask.float", h("form", { onsubmit: event => {
    event.preventDefault();
    const { saved, ...rest } = look, called = name.value.trim() || `Look ${saved.length + 1}`;
    setLook({ saved: [...saved.filter(other => other.name !== called), { name: called, look: structuredClone(rest) }].slice(-24) });
    box.close();
    toast("Saved. It's under Your looks.");
  } }, h("h2", "Save this look"), h("p", "Colours, shapes, sidebar, Home and everything else here."), name, h("div.actions", h("button.btn", { type: "button", onclick: () => box.close() }, "Cancel"), h("button.btn.main", "Save"))));
  name.focus();
}

// -- what shows a choice before you go and look ---------------------------------------------------------------
const sample = () => {
  const said = (who, words, at) => h(`div.message.${who}`, who === "mate" && h("img.face", { src: state.art?.face, alt: "" }), h("div.said", h("div.bubble", words), h("small.when", clock(at))));
  const el = h("div.preview.talk", said("mate", "Good morning. Did you sleep well?", 482), said("you", "Not really. What's on today?", 483), said("mate", "Class at nine, then the gym. Eat something first.", 483));
  el.show = () => { el.classList.toggle("faceless", !look.faces); el.classList.toggle("timeless", !look.times); };
  return el;
};
const sampleDay = () => {
  const el = h("div.preview.card.day", { "aria-hidden": "true" }), plan = (name, from, long, x, w) => h("span.event.block", { style: { "--c": `var(--event-${name})`, "--from": from, "--long": long, "--x": x, "--w": w, "--pile": "0px", "--lines": 1 } }, h("b", name), h("small", clock(540 + from)));
  el.show = () => el.replaceChildren(h("div.gutter", [1, 2].map(n => h("span", { style: { "--from": n * 60 } }, clock(540 + n * 60)))),
    h("div.column", plan("Class", 0, 90, 0, .34), plan("Work", 45, 90, .34, .33), plan("Gym", 15, 60, .67, .33), plan("Personal", 90, 55, 0, .34), plan("Other", 90, 55, .67, .33)));
  return el;
};
const samplePet = () => {
  const her = h("img", { src: state.art?.figure, alt: "" }), el = h("div.preview.desk", { "aria-hidden": "true" }, h("span", "Hey. Sit up straight."), her);
  el.show = () => { her.style.height = `${look.petSize * .6}px`; her.style.opacity = look.petOpacity / 100; };
  return el;
};

const order = () => {
  const list = h("div.order.rows"), title = name => name === "notes" ? "Reminders" : name[0].toUpperCase() + name.slice(1);
  const move = (id, by) => {
    const pages = look.pages.filter(name => name !== id);
    pages.splice(look.pages.indexOf(id) + by, 0, id);
    change({ pages });
    draw();
  };
  const draw = () => rows(list, look.pages.map((id, n) => ({ id, first: !n, last: n === look.pages.length - 1 })), ({ id, first, last }) => h("div.row",
    h("button.round", { "aria-label": `${title(id)} up`, disabled: first, onclick: () => move(id, -1) }, icon("left", "1.1em")), h("button.round", { "aria-label": `${title(id)} down`, disabled: last, onclick: () => move(id, 1) }, icon("right", "1.1em")),
    h("span", title(id)), toggle(!look.hidden.includes(id), shown => change({ hidden: shown ? look.hidden.filter(name => name !== id) : [...look.hidden, id] }), `Show ${title(id)}`)));
  draw();
  return findable(list, "Pages in the list at the side");
};

const fonts = () => {
  const box = select([[look.font, look.font]], look.font, value => change({ font: value }), "Font");
  (fontNames ??= call("fonts")).then(names => {
    const nice = ["Segoe UI Variable", "Segoe UI", "Inter", "SF Pro Display", "Bahnschrift", "Calibri", "Candara", "Georgia", "Comic Sans MS"].filter(name => names.includes(name));
    box.replaceChildren(...[...new Set([look.font, ...nice, ...names])].map(name => h("option", { value: name, selected: name === look.font }, name)));
  });
  return box;
};

const pageNames = () => [...look.pages, "settings"].map(name => [name, name === "notes" ? "Reminders" : name[0].toUpperCase() + name.slice(1)]);
const isPicture = () => look.back === "picture", hasSide = () => look.sideStyle === "full", hero = () => look.hero !== "none";
const keys = list => list.map(([what, press]) => row(what, "", h("kbd", press)));
const hear = name => call("trySound", { name }).catch(failed);

// -- what is in each part --------------------------------------------------------------------------------------
const PARTS = {
  look: ["Look", "palette", "", "Themes, colours, and what's behind it all.", () => [
    group("Themes", findable(h("div.themes", Object.entries(THEMES).map(([name, theme]) => mini(name, theme, () => setLook(theme, { gently: true })))), "Themes")),
    group("Your looks", look.saved.length > 0 && h("div.themes", look.saved.map(({ name, look: kept }) => mini(name, kept, () => setLook(structuredClone(kept), { gently: true }),
      () => setLook({ saved: look.saved.filter(other => other.name !== name) })))), row("Keep this look", "Save everything as it is now, and come back to it any time", button("Save look", keepLook))),
    group("Colours", choose("mode", "Light or dark", [["light", "Light", "sun"], ["dark", "Dark", "moon"], ["auto", "Like Windows"]]),
      color("accent", "Accent", "Buttons, your messages, and what's selected"), color("tint", "Tint", "The colour in the background"),
      slide("tintAmount", "Tint strength", { unit: "%" })),
    group("Background", choose("back", "Style", [["plain", "Plain"], ["glow", "Glow"], ["picture", "Picture"]]),
      strip("picture", "Picture", "", [], isPicture), slide("blur", "Blur", { max: 60, unit: " px" }, "", isPicture), slide("veil", "Fade", { max: 90, unit: "%" }, "More makes words easier to read", isPicture)),
    group("Cards", slide("glass", "See-through", { unit: "%" }), slide("shadow", "Shadow", { unit: "%" }), flip("lines", "Outlines")),
    group("", row("Start over", "Every look setting goes back to how it came. Your saved looks stay", button("Reset", async () => {
      if (await sure("Reset the look?", "Colours, shapes, sidebar, Home and the rest go back to how they came. Your saved looks stay.", "Reset")) setLook({ ...structuredClone(DEFAULTS), saved: look.saved }, { gently: true });
    })))]],
  shape: ["Text & shape", "edit", "violet", "Letters, corners, movement, and the window itself.", () => [
    group("Text", row("Font", "Any font on this PC", fonts()), slide("size", "Size", { min: 12, max: 20, unit: " px" }, "Ctrl + and Ctrl − work anywhere"),
      choose("weight", "Weight", [["light", "Light"], ["normal", "Normal"], ["strong", "Strong"]])),
    group("Shape", slide("round", "Round corners", { max: 34, unit: " px" }), choose("room", "Space", [["tight", "Compact"], ["normal", "Normal"], ["roomy", "Roomy"]])),
    group("Movement", choose("motion", "Animations", [["off", "Off"], ["quick", "Quick"], ["smooth", "Smooth"], ["bouncy", "Bouncy"]]),
      choose("change", "Changing pages", [["none", "Instant"], ["fade", "Fade"], ["slide", "Slide"]], "", () => look.motion !== "off")),
    group("Window", choose("buttons", "Window buttons", [["windows", "Windows"], ["mac", "Mac"]]), flip("top", "Always on top"),
      slide("opacity", "Whole window", { min: 40, unit: "%" }, "Lower lets you see what's behind it"))]],
  home: ["Home & pages", "home", "blue", "What Home shows, and the list at the side.", () => [
    group("Pages", row("Opens on", "", select(pageNames(), look.start, value => change({ start: value }), "Opens on")), order()),
    group("Sidebar", choose("side", "Side", [["left", "Left"], ["right", "Right"]]), choose("sideStyle", "Style", [["full", "Full"], ["slim", "Icons only"]]),
      slide("sideWidth", "Width", { min: 190, max: 330, unit: " px" }, "", hasSide), flip("sideFloat", "Floating", "Off makes it part of the window's edge"),
      flip("sideFace", "Face on top"), flip("sideNext", "What's next", "", hasSide), flip("sideChibi", `${me} sitting there`, "", hasSide), flip("counts", "Numbers", "New messages, and reminders for today")),
    group("Top of Home", choose("hero", "Picture", [["none", "Off"], ["small", "Small"], ["medium", "Medium"], ["large", "Large"]]), strip("heroPicture", "Which one", "Add yours under Pictures", [["", "None"]], hero),
      slide("heroSpot", "Show which part", { unit: "%" }, "Lower numbers show the top of the picture", hero), flip("heroAsk", "Box to ask something"),
      row("Greeting", "Empty follows the time of day", h("input", { value: look.hello, maxLength: 40, placeholder: "Good morning", "aria-label": "Greeting", oninput: event => change({ hello: event.target.value }) }))),
    group("Widgets", row("Choose and arrange", "Add, remove, resize and drag them right on Home", button("Edit Home", () => { go("home"); dispatchEvent(new Event("edit-home")); })),
      strip("framePicture", "Picture widget", "", [["", "One each day"]]))]],
  chat: ["Chat & calendar", "chat", "green", "How messages and your days look.", () => [
    sample(), group("Messages", choose("bubble", "Style", [["soft", "Round"], ["tail", "With tail"], ["plain", "No bubble"], ["line", "Outline"]]),
      shut("mine", "Your messages", look.accent), shut("hers", `Messages from ${me}`, "#ffffff"), slide("bubbleRound", "Roundness", { max: 26, unit: " px" }),
      slide("chatSize", "Text size", { min: 12, max: 24, unit: " px" }), slide("chatWidth", "Width", { min: 480, max: 1400, step: 20, unit: " px" }), flip("faces", "Face beside messages"), flip("times", "Times"),
      flip("enterSends", "Enter sends", "Off: Enter starts a new line, Ctrl+Enter sends")),
    group("Beside the chat", flip("chatSide", "Picture beside it"), strip("chatPicture", "Which picture", "", [["", me]], () => look.chatSide)),
    sampleDay(), group("Calendar", row("Google Calendar", "Your Google events, here and on your phone", button("Link…", googleCalendars)), choose("view", "Opens as", [["day", "Day"], ["week", "Week"], ["month", "Month"], ["list", "List"]]), choose("weekStart", "Week starts on", [[1, "Monday"], [0, "Sunday"], [6, "Saturday"]]),
      choose("clock24", "Clock", [[true, "14:30"], [false, "2:30 pm"]]), flip("weekends", "Weekends in the week"), flip("calendarSide", "Little month beside it"),
      slide("hourHeight", "Height of an hour", { min: 34, max: 100, unit: " px" }), slide("dayStart", "Scrolls to", { max: 14, unit: ":00" })),
    group("Events", choose("solidEvents", "Style", [[false, "Soft"], [true, "Strong"]]), tall("Colours", "", h("div.event-colors", Object.keys(look.colors).map(name => h("label", h("input", { type: "color", value: look.colors[name], "aria-label": `${name} colour`,
      oninput: event => change({ colors: { ...look.colors, [name]: event.target.value } }) }), name)))))]],
  talk: ["Voice & talking", "voice", "amber", `The voice, what wakes you, and when ${me} speaks up.`, () => [
    group("Language", row(`What ${me} speaks and understands`, "The buttons stay in English", segments([["en", "English"], ["vi", "Tiếng Việt"]], values.language, value => save("language", value), "Language"))),
    group("Voice", values.has_voice ? keep("speak", "Speak out loud", "A small muted sign shows on the figure while this is off") : row("Voice", "Not on this PC yet. Run Start again to download it"),
      values.has_voice && row("Volume", `How loud ${me} talks. Alarms stay loud`,
        Object.assign(slider({ unit: "%" }, values.volume, () => {}, "Volume"), { onchange: event => save("volume", Number(event.target.value)) })),
      keep("talk_over", "I wear headphones", "Then you can interrupt by talking. With speakers the microphone would hear the voice"),
      row("Pause", "How long you can be quiet before the answer comes", slider({ min: .4, max: 3, step: .1, unit: " s" }, values.talk_pause, value => soon("talk_pause", value), "Pause before the answer"))),
    group("Alarms", row("Sound", "", h("span.pair", h("button.round", { title: "Hear it", "aria-label": "Hear the alarm sound", onclick: () => hear(values.alarm_sound) }, icon("play", "1.05em")),
      select([["chime", "Chime"], ["bells", "Bells"], ["pulse", "Pulse"], ["voice", "Only the voice"]], values.alarm_sound, value => { save("alarm_sound", value); hear(value); }, "Alarm sound"))),
      keep("alarm_voice", "Voice with it", `${me} tells you it's time, and what's on today`), keep("alarm_wake", "Wake the PC", "Rings even while the PC sleeps. Not while it's switched off"),
      row("Snooze", "", select([3, 5, 9, 10, 15, 20, 30].map(n => [n, `${n} minutes`]), values.snooze_minutes, value => save("snooze_minutes", Number(value)), "Snooze"))),
    group("Speaking up", keep("morning", "Morning hello", `Once a day ${me} tells you what's on today`),
      row("Comments on what I'm doing", "Out of the blue, like a friend would. Never during games or calls", segments([["often", "Often"], ["normal", "Normal"], ["less", "Less"], ["off", "Off"]], values.checkins, value => save("checkins", value), "Comments on what I'm doing")),
      row("Quiet hours", `${me} leaves you alone between these`, h("span.pair", timeField(values.quiet?.[0] ?? "23:00", value => soon("quiet", [value, values.quiet[1]]), "Quiet from"), "to", timeField(values.quiet?.[1] ?? "08:00", value => soon("quiet", [values.quiet[0], value]), "Quiet until"))),
      row("Stretch after", "", select([30, 45, 60, 90, 120].map(n => [n, `${n} minutes`]), values.break_minutes, value => save("break_minutes", Number(value)), "Stretch after")),
      row("Bedtime check-in", "", timeField(values.bedtime ?? "23:00", value => soon("bedtime", value), "Bedtime")),
      keep("loud", "Tell me when I'm too loud", "Reads only your mic's volume. Nothing is recorded or sent"),
      tall("Too loud is over", "Talk normally, then put the line above what you see", h("div", h("div.meter", h("i"), h("b", { style: { left: `${values.loud_limit}%` } })), slider({ min: 1, max: 100, unit: "%" }, values.loud_limit, value => { $(".meter b").style.left = `${value}%`; soon("loud_limit", value); }, "Too loud is over")), () => values.loud))]],
  pet: ["On the desktop", "user", "partner", "The little one beside your work.", () => [
    samplePet(), group("Look", slide("petSize", "Size", { min: 90, max: 320, unit: " px" }), slide("petOpacity", "See-through", { min: 30, unit: "%" }, "100% is solid"),
      slide("petStay", "Words stay for", { min: 5, max: 120, step: 5, unit: " s" }), row("Character", "Pick another one, or make your own", button("Choose", () => go("characters")))),
    group("What it does", keep("roam", "Wander and climb"), keep("dance", "Dance to music"), keep("through", "Click through it", "Ctrl+Alt+T turns this off again"),
      keep("dim", "Dim my screens when I'm away", "Back to normal when you return. Needs screens that allow it"))]],
  system: ["Privacy & system", "shield", "ink-soft", `What ${me} may see, your phone, and shortcuts.`, () => [
    group("This screen", keep("watch", "Comment on my screen", "The comments come from a look at your screen. The picture never leaves this PC"), keep("context", "Know what I'm doing", "App name, window title and music, for comments and for messages about your screen"),
      row("Ignored apps", values.exclude?.length ? values.exclude.join(", ") : "None. Right-click the figure to ignore the app you were in", values.exclude?.length > 0 && button("Clear", () => call("clearIgnored").then(again, failed)))),
    state.can?.control && group("This PC", keep("control", "Short orders in chat", "“Open Spotify”, “find my file”, “pause”. Asks before anything that can't be undone"),
      state.can?.hands && row("Control mode (Ctrl+Alt+C)", "Say something quick, like “play some lofi”, or something long, like “play chess against a bot”. It goes on until it's done, and asks only before it pays, or before something that can't be undone and that you didn't ask for. Passwords you type yourself. It looks at a picture of the window it works in. That is only used on this PC and isn't kept"),
      keep("drive", "Use my real mouse", "In control mode you watch it move, click and type. Move it yourself and it waits until you let go; say “stop” or press Esc twice to end it. Off: buttons are pressed without it, but no games and no clicks in pictures")),
    values.phone && group("Your phone", row("Pair a phone", "Shows the steps and a code to scan", button("Pair…", pairPhone, "button.btn.main")),
        row("Phone app", "Lets your phone in from the same Wi-Fi. Windows may ask once whether to allow it", toggle(values.phone.on, on => save("phone", on).then(again), "Phone app")),
      ...values.phone.on ? [["Address", values.phone.address], ["Name", values.phone.user], ["Password", values.phone.password]].map(([what, text]) => row(what, "", h("span.pair", h("code", text), h("button.round", { title: "Copy", "aria-label": `Copy the ${what.toLowerCase()}`, onclick: () => navigator.clipboard.writeText(text).then(() => toast("Copied.")) }, icon("copy", "1.05em"))))) : [],
      values.phone.on && keep("phone_screen", "Phone can see this screen", `View only, while you have it open in the app. ${me} tells you when it starts`),
      values.phone.on && keep("phone_control", "Phone can click and type here", `Tap, drag, scroll and type from the phone's screen viewer. ${me} tells you when it starts`),
      values.phone.on && state.can?.control && keep("remote", "Phone can control this PC", "Same actions as here; changes ask first")),
    group("Starting", keep("autostart", "Start with Windows", "Opens by itself when you sign in to your PC"), keep("open_window", "Open this window too", "Off: only the figure on the desktop. Double-click it to open this window")),
    group("Shortcuts anywhere in Windows", keys(values.shortcuts ?? [])),
    group("Shortcuts in this window", keys([["Go to a page", "Ctrl+1 … 7"], ["New event", "Ctrl+N"], ["Settings", "Ctrl+,"], ["Bigger or smaller text", "Ctrl + / −"], ["Your last message again", "↑ in an empty box"], ["Ask about a picture", "Paste or drop it"],
      ["Walk through the calendar", "← → ↑ ↓ Enter"], ["Today, or a new event there", "T, N"]])),
    group("You", row("Recent chat", "Memories and reminders stay", button("Forget", async () => { if (await sure("Forget this chat?", `${me} forgets what you both said here. Memories and reminders are kept.`, "Forget")) tell("forgetChat"); })),
      row("Close Deskmate", "The figure leaves the desktop too, until you start it again", button("Close", async () => { if (!state.alarms?.next && !state.timers?.length || await sure("Close Deskmate?", "An alarm or a timer is set. It stays silent while this is closed.", "Close")) tell("quit"); })))]],
};

export function settings() {
  const { body, find, links, hits, pane } = mount("settings");
  let open = "look", stale = true, ears = 0;

  function draw() {
    stale = false;
    built.length = 0;
    keepFocus(pane, () => pane.replaceChildren(...Object.entries(PARTS).map(([key, [name, sign, tone, says, build]]) => {
      const part = h("section.part", h("header", badge(sign, tone), h("div", h("h2", name), h("p", says))), build());
      part.dataset.part = key;
      return part;
    })));
    for (const el of built) el.where = [PARTS[el.closest(".part").dataset.part][0], $("h3", el.closest(".group"))?.textContent].filter(Boolean).join(" · ");
    show();
    search();
  }
  show = () => {
    for (const part of pane.children) part.hidden = part.dataset.part !== open;
    for (const el of built) el.hidden = !!el.fits && !el.fits();
    for (const el of pane.querySelectorAll(".preview")) el.show();
    for (const link of links.children) link.ariaCurrent = link.value === open ? "page" : "false";
  };
  function turn(key) {
    open = key;
    show();
    listen();
    pane.scrollTop = 0;
    for (const el of pane.querySelectorAll(".part:not([hidden]) .strip")) el.scrollLeft = ($("[aria-checked=true]", el)?.offsetLeft ?? 0) - el.clientWidth / 2;
    if (pace()) pane.animate([{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }], { duration: 200 * pace(), easing: EASE });
  }

  /** Every row that has these words: first where its name does, then what is said about it, then the part it is in. */
  function search() {
    const asked = find.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    links.hidden = asked.length > 0;
    hits.hidden = !asked.length;
    if (!asked.length) return;
    const near = el => { const texts = [el.called, el.textContent, el.where].map(text => text.toLowerCase()), at = asked.map(word => texts.findIndex(text => text.includes(word))); return at.includes(-1) ? -1 : Math.max(...at); };
    const found = built.filter(el => !el.fits || el.fits()).map(el => [near(el), el]).filter(([far]) => far >= 0).sort(([a], [b]) => a - b).slice(0, 12);
    hits.replaceChildren(...found.length ? found.map(([, el]) => h("button", { onclick: () => jump(el) }, h("b", el.called), h("small", el.where))) : [h("p", "No setting like that.")]);
  }
  /** Go to a row and light it up, ready to change. */
  function jump(el) {
    const { part } = el.closest(".part").dataset;
    if (part !== open) turn(part);
    el.scrollIntoView({ block: "center", behavior: pace() ? "smooth" : "instant" });
    $("button:not(:disabled), input, select", el)?.focus({ preventScroll: true });
    el.classList.remove("found");
    requestAnimationFrame(() => el.classList.add("found"));
    setTimeout(() => el.classList.remove("found"), 1900);
  }
  find.oninput = search;
  find.onkeydown = event => { if (event.key === "Enter") { event.preventDefault(); $("button", hits)?.click(); } else if (event.key === "ArrowDown" && !hits.hidden) { event.preventDefault(); $("button", hits)?.focus(); } };
  hits.onkeydown = event => {
    const next = { ArrowDown: event.target.nextElementSibling, ArrowUp: event.target.previousElementSibling ?? find, Escape: find }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    if (event.key === "Escape") { find.value = ""; search(); }
    next?.focus();
  };
  links.append(...Object.entries(PARTS).map(([key, [name, sign, tone]]) => h("button", { value: key, onclick: () => turn(key) }, badge(sign, tone), h("span", name))), h("i.glow"));

  /** The microphone's level, only while you look at it. */
  function listen() {
    clearInterval(ears);
    if (state.page === "settings" && open === "talk" && !document.hidden) ears = setInterval(async () => {
      const meter = $(".meter", pane), level = values.loud ? await call("mic") : 0;
      meter.firstChild.style.scale = `${(level ?? 0) / 100} 1`;
      meter.classList.toggle("over", level > values.loud_limit);
    }, 250);
  }
  on("page", listen);
  document.addEventListener("visibilitychange", listen);

  const after = () => setTimeout(draw);
  const redraw = () => state.page !== "settings" ? stale = true : pane.matches(":active") ? addEventListener("pointerup", after, { once: true }) : draw();  // not under your hand
  on("look", () => own ? show() : redraw());
  on("pictures can art", redraw);
  addEventListener("settings-again", () => call("settings").then(now => { values = now; redraw(); }));
  addEventListener("open-settings", event => { find.value = ""; search(); turn(event.detail); });
  call("settings").then(now => { values = now; draw(); });
  return { title: h("h1", "Settings"), body, shown: () => call("settings").then(now => {
    const same = JSON.stringify(now) === JSON.stringify(values);
    values = now;
    if (!same || stale) draw();
  }) };
}
