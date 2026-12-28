// Reminders: alarms, timers, reminders, and what is remembered.
import { $, bigTime, call, clock, day, design, empty, enter, failed, glide, h, icon, iso, me, menu, mount, on, onPage, pace, pop, rows, sheet, state, tick, toast, today, toggle, words } from "./kit.js";
import { look, pickPicture, pictureUrl } from "./look.js";
import { lengthPicker, minuteOf, naive, sayDay, sayWhen, timePicker, whenPicker } from "./pickers.js";
import { minuteNow } from "./plans.js";

const MONDAY = "2026-12-21";
const WEEK = [0, 1, 2, 3, 4, 5, 6], weekday = n => words(day(MONDAY, n), { weekday: "long" });
const inOrder = () => WEEK.map(n => (n + look.weekStart + 6) % 7);  // your week may begin on Sunday
const two = n => String(n).padStart(2, "0");
const write = (el, text) => { if (el.textContent !== text) el.textContent = text; };

/** "7 h 26 min" or "3 days" until a local time. */
function until(at) {
  const left = Math.max(1, Math.ceil((new Date(at) - Date.now()) / 60000)), hours = Math.floor(left / 60);
  return hours >= 48 ? `${Math.round(hours / 24)} days` : [hours && `${hours} h`, left % 60 && `${left % 60} min`].filter(Boolean).join(" ");
}

/** rows() for things that change while you look at them: an element stays as long as its item does, and paint(el, item) keeps it true. */
function live(box, items, draw, paint, none) {
  const find = new Map(items.map(item => [item.id, item]));
  for (const [id, item] of find) if (box.rows?.has(id)) paint(box.rows.get(id).el, item);
  rows(box, items.map(({ id }) => ({ id })), ({ id }) => { const el = draw(find.get(id)); paint(el, find.get(id)); return el; }, none);
}

// -- alarms -------------------------------------------------------------------------------------------

/** What an alarm is made of. A day that is here or gone by no longer counts: it rings when that time comes round next. */
const bare = ({ minute, days, label, on: lit, date }) => ({ minute, days, label, on: lit, date: date > today() ? date : null });
const setAlarm = alarm => call("saveAlarm", { alarm });

/** When it rings next. Python works it out too; this is for the sheet, before anything is saved. */
function nextRing({ minute, days, date }) {
  for (let ahead = 0; ahead < 8; ahead++) {
    const at = date ? day(date) : day(today(), ahead);
    at.setMinutes(minute);
    if (date || at > Date.now() && (!days.length || days.includes((at.getDay() + 6) % 7))) return naive(at);
  }
}

/** The sheet for a new alarm, or one you have. */
function editAlarm(old) {
  const now = minuteNow(), usual = now >= 1080 || now < 300 ? 420 : Math.ceil((now + 60) / 30) * 30 % 1440;  // the morning, or an hour from now
  const alarm = old ? bare(old) : { minute: usual, days: [], label: "", on: true, date: null };
  const rings = h("p.rings", { "aria-live": "polite" }), note = h("p.note.bad", { role: "alert" }), order = inOrder();
  const label = h("input", { value: alarm.label, placeholder: "What for?", "aria-label": "What for", maxLength: 80 });
  const letters = order.map(n => h("button", { type: "button", title: weekday(n), "aria-label": weekday(n),
    onclick: () => choose(alarm.days.includes(n) ? alarm.days.filter(other => other !== n) : [...alarm.days, n].sort()) }, weekday(n)[0]));
  const sets = [["Once", []], ["Weekdays", WEEK.slice(0, 5)], ["Every day", WEEK]].map(([name, days]) => h("button.chip", { type: "button", value: days.join(), onclick: () => choose(days) }, name));
  const time = timePicker(alarm.minute, minute => { alarm.minute = minute; show(); });
  const choose = days => { alarm.days = days; if (days.length) alarm.date = null; show(); };
  function show() {
    const at = nextRing(alarm);
    letters.forEach((letter, n) => { letter.ariaPressed = String(alarm.days.includes(order[n])); });
    for (const set of sets) set.ariaPressed = String(set.value === alarm.days.join());
    write(rings, new Date(at) > Date.now() ? `${sayDay(at)}, in ${until(at)}` : "That's gone by");
  }
  const box = sheet("sheet.editor.alarm-sheet.float", h("form", { noValidate: true, onsubmit: event => {
    event.preventDefault();
    setAlarm({ id: old?.id, ...alarm, label: label.value.trim(), on: true }).then(() => { box.close(); toast(`Set for ${clock(alarm.minute)}.`); }, error => { note.textContent = error.message; });
  } }, h("h2", old ? "Change this alarm" : "New alarm"), time, rings, h("div.day-letters", { role: "group", "aria-label": "Rings on" }, letters), h("div.chips", sets), label, note,
  h("div.actions", old && h("button.btn.quiet.bad", { type: "button", onclick: () => {
    box.close();
    call("removeAlarm", { id: old.id }).then(() => toast(`${clock(old.minute)} is gone.`, "", () => setAlarm(bare(old))), failed);
  } }, "Delete"), h("span.grow"), h("button.btn", { type: "button", onclick: () => box.close() }, "Cancel"), h("button.btn.main", "Save"))));
  show();
  time.wheels[0].focus();
}

function alarms({ left, kicker, time, line, her, quick, create, peek, clocks, lit, alarms: box }) {
  const draw = ({ id }) => {
    const mine = () => state.alarms.items.find(item => item.id === id);
    const flick = toggle(false, now => setAlarm({ id, ...bare(mine()), on: now }).catch(error => { flick.ariaChecked = String(!now); failed(error); }));
    return h("div.alarm-tile", h("button.open", { onclick: () => id < 0 ? toast("That one follows your calendar. How early is up to your phone.") : editAlarm(mine()) }, h("span"), h("small"), h("span.on-days")), flick);
  };
  const paint = (el, item) => {
    const [open, flick] = el.children, [big, detail, days] = open.children, number = bigTime(item.minute);
    el.classList.toggle("off", !item.on);
    flick.ariaChecked = String(item.on);
    flick.ariaLabel = `Alarm at ${clock(item.minute)}`;
    if (big.textContent !== number.textContent) big.replaceChildren(number);
    write(detail, [item.label, item.next ? `${item.snoozed ? "snoozed, " : ""}in ${until(item.next)}` : !item.label && "Off"].filter(Boolean).join(" · "));
    const shown = item.days.length ? inOrder().map(n => h("i", { className: item.days.includes(n) ? "lit" : "", title: weekday(n) }, weekday(n)[0])) : [h("small", item.next ? sayDay(item.next) : item.id < 0 ? sayDay(`${item.date}T12:00`) : "Once")];
    days.replaceChildren(...shown);
    open.ariaLabel = `${number.textContent}, ${[item.label, item.repeats].filter(Boolean).join(", ")}${item.id < 0 ? "" : ". Change it"}`;
  };
  const seven = days => () => setAlarm({ minute: 420, days, label: "", on: true, date: null });
  const [once, workdays] = [["alarm", seven([])], ["repeat", seven(WEEK.slice(0, 5))], ["timer", () => call("startTimer", { seconds: 1200, label: "Nap" })]].map(([name, act]) => {
    const text = h("span", "Nap, 20 min");
    quick.append(h("button.chip", { onclick: () => act().catch(failed) }, icon(name, "1.1em"), text));
    return text;
  });
  create.onclick = () => editAlarm();
  on("art", () => { peek.src = state.art.figure; });
  onPage("notes", "alarms minute look", () => {
    const { items = [], next = null, shared } = state.alarms ?? {}, hours = next && (new Date(next.next) - Date.now()) / 3600000, late = minuteNow() >= 1260 || minuteNow() < 300;
    const big = next ? bigTime(minuteOf(next.next)) : h("b.big-time", "No alarm");
    glide(left, () => {
      write(kicker, next ? next.snoozed ? "Snoozed" : "Next alarm" : "Nothing set");
      if (time.textContent !== big.textContent) time.replaceChildren(big);
      write(line, next ? [sayDay(next.next), `in ${until(next.next)}`, next.label].filter(Boolean).join(" · ") : "");
      write(her, !next ? items.length ? "They are all off." : "Shall I wake you tomorrow?" : late && hours < 6 ? "That's not much sleep. Off to bed." : "I'll wake you.");
      quick.hidden = !!next;
      write(once, `${clock(420)} ${sayDay(nextRing({ minute: 420, days: [] })).toLowerCase()}`);
      write(workdays, `Weekdays at ${clock(420)}`);
      if (clocks.hidden && items.length) enter(clocks);
      clocks.hidden = !items.length;
      write(lit, items.length ? `${items.filter(item => item.on).length} of ${items.length} on${shared ? " · same on your phone" : ""}` : "");
      live(box, items, draw, paint);
    });
  });
}

// -- timers -------------------------------------------------------------------------------------------------

const span = seconds => { const all = Math.ceil(seconds), hours = Math.floor(all / 3600), minutes = Math.floor(all / 60) % 60; return `${hours ? `${hours}:${two(minutes)}` : minutes}:${two(all % 60)}`; };
const length = seconds => [[Math.floor(seconds / 3600), "h"], [Math.floor(seconds / 60) % 60, "min"], [seconds % 60, "s"]].filter(([n]) => n).map(part => part.join(" ")).join(" ");
const leftOf = timer => Math.max(0, timer.ends ? timer.ends - Date.now() / 1000 : timer.left);

function circle(name) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", "circle");
  for (const [key, value] of Object.entries({ cx: 50, cy: 50, r: 45, pathLength: 1, class: name })) el.setAttribute(key, value);
  return el;
}

function timers({ left, going, lengths, timers: box }) {
  let own = 600, rest = 0, frame = 0;
  const begin = (seconds, label = "") => call("startTimer", { seconds, label }).catch(failed);
  const other = h("button.chip", { "aria-haspopup": "dialog", onclick: () => {
    const label = h("input", { placeholder: "What for?", "aria-label": "What for", maxLength: 80 }), start = h("button.btn.main", "Start");
    const picker = lengthPicker(own, seconds => { own = seconds; start.disabled = !seconds; }), card = pop(other, "under", "form.own-timer.float", picker, label, start);
    if (!card) return;
    card.onsubmit = event => { event.preventDefault(); if (!own) return; card.hidePopover(); begin(own, label.value.trim()); };
    picker.wheels[1].focus();
  } }, icon("plus", "1em"), "Your own");
  lengths.append(...(design.timers ?? []).map(seconds => h("button.chip", { onclick: () => begin(seconds) }, length(seconds))), other);

  const draw = ({ id }) => {
    const button = (title, act, ...kids) => h("button.round", { title, "aria-label": title, onclick: () => act().catch(failed) }, ...kids);
    const ring = document.createElementNS("http://www.w3.org/2000/svg", "svg"), arc = circle("left");
    ring.setAttribute("viewBox", "0 0 100 100");
    ring.setAttribute("aria-hidden", "true");
    ring.append(circle("track"), arc);
    const el = h("div.timer-tile", { role: "group" }, h("div", h("div.lap", ring, h("b", { role: "timer" })), h("span", h("b"), h("small")),
      h("div.keys", button("Pause", () => call("pauseTimer", { id })), button("One more minute", () => call("moreTimer", { id, seconds: 60 }), "+1"), button("Stop", () => call("removeTimer", { id }), icon("stop")))));
    return Object.assign(el, { arc, time: $(".lap b", el), name: $("span b", el), ends: $("span small", el), hold: $(".keys button", el) });
  };
  const paint = (el, timer) => {
    const at = new Date(timer.ends * 1000), name = timer.label || `${length(timer.seconds)} timer`;
    el.ariaLabel = name;
    write(el.name, name);
    write(el.ends, timer.ends ? `until ${clock(at.getHours() * 60 + at.getMinutes())}` : "On hold");
    el.classList.toggle("held", !timer.ends);
    el.hold.title = el.hold.ariaLabel = timer.ends ? "Pause" : "Go on";
    el.hold.replaceChildren(icon(timer.ends ? "pause" : "play"));
  };
  /** Moves every ring a little, as long as one runs and somebody can see it. */
  function run() {
    clearTimeout(rest);
    cancelAnimationFrame(frame);
    if (state.page !== "notes" || document.hidden) return;
    const still = document.documentElement.dataset.motion === "off";
    let next = Infinity;  // ms until there is something new to paint
    for (const timer of state.timers ?? []) {
      const el = box.rows?.get(timer.id)?.el, now = leftOf(timer), part = Math.min(1, now / timer.seconds);
      if (!el) continue;
      write(el.time, span(now));
      el.full ??= 0;
      el.full = still || Math.abs(part - el.full) < .003 ? part : el.full + (part - el.full) * .16;  // a minute more, and it swings there
      if (!(Math.abs(el.full - el.drawn) < .0007)) el.arc.style.strokeDashoffset = (el.drawn = el.full) - 1;  // not worth painting below a quarter of a pixel
      next = Math.min(next, el.full !== part ? 0 : timer.ends && now ? Math.min(now % 1 * 1000 + 1, still ? 1000 : Math.max(16, timer.seconds * .7)) : Infinity);  // the next second, or a quarter of a pixel
    }
    if (!next) frame = requestAnimationFrame(run); else if (next < Infinity) rest = setTimeout(run, next);
  }
  onPage("notes", "timers look", () => {
    const list = state.timers ?? [];
    write(going, list.length ? String(list.length) : "");
    glide(left, () => live(box, list, draw, paint));
    run();
  });
  on("page", run);
  document.addEventListener("visibilitychange", run);
}

// -- reminders -------------------------------------------------------------------------------------------------

/** 604800 is "every week", 5400 is "every 90 minutes". */
function often(seconds) {
  const [size, name] = [[604800, "week"], [86400, "day"], [3600, "hour"], [60, "minute"]].find(([size]) => seconds % size === 0) ?? [60, "minute"], n = Math.round(seconds / size);
  return n === 1 ? `every ${name}` : `every ${n} ${name}s`;
}

/** The quick times as he reads a clock, without what has gone by: [["10 min", {minutes: 10}], ["Tonight 8 pm", {at: "…T20:00"}]]. */
const quickTimes = () => design.reminderTimes.flatMap(([name, { minutes, hour, tomorrow }]) => {
  const at = new Date(day(today(), tomorrow ? 1 : 0).setHours(hour ?? 0));
  return minutes ? [[name, { minutes }]] : at > Date.now() + 600000 ? [[`${tomorrow ? "Tomorrow" : "Tonight"} ${clock(hour * 60)}`, { at: naive(at) }]] : [];
});
const inWords = ({ minutes, at }) => minutes ? `In ${length(minutes * 60)}` : sayWhen(at);
const inMinutes = minutes => naive(new Date(Date.now() + minutes * 60000));

function reminders({ coming, remind, title, when, meant, note, times, reminders: box }) {
  let said = null, chosen = null, turn = 0, wait = 0;  // what was understood, and what you picked yourself
  const time = (answer = said) => chosen ?? (answer?.at ? { at: answer.at } : { minutes: 30 });
  const show = () => {
    write(meant, [inWords(time()), !chosen && said?.also ? `${said.also.length + 1} days a week` : said?.every && often(said.every)].filter(Boolean).join(" · "));
    when.classList.toggle("sure", !!(chosen || said?.at));
  };
  /** Ask what the line means. The last answer wins. */
  async function listen(text = title.value.trim()) {
    const mine = ++turn, answer = text ? await call("when", { text }).catch(() => ({ title: text, at: null, every: 0 })) : null;
    if (mine === turn) { said = answer; show(); }
    return answer;
  }
  async function add(picked) {
    const text = title.value.trim();
    chosen = picked ?? chosen;
    show();
    title.focus();
    if (!text) return;
    clearTimeout(wait);
    title.value = "";  // at once, so a second Enter adds nothing
    const kept = chosen, answer = await listen(text), more = time(answer);  // asked again: "in 5 minutes" counts from now
    said = chosen = null;
    show();
    call("addReminder", { title: answer.title || text, ...more, ...answer.every && { every: answer.every }, ...!kept && { also: answer.also } }).then(() => toast(`Fine. ${inWords(more)}.`), error => {
      note.textContent = error.message;
      if (title.value) return;  // he is at the next one already
      title.value = text;
      chosen = kept;
      listen();
    });
  }
  title.oninput = () => { note.textContent = ""; clearTimeout(wait); wait = setTimeout(listen, 140); };
  remind.onsubmit = event => { event.preventDefault(); add(); };
  when.onclick = () => { const at = time(); whenPicker(when, at.at ?? inMinutes(at.minutes), now => { chosen = { at: now }; show(); title.focus(); }); };

  const again = item => () => call("addReminder", { title: item.title, minutes: Math.max(.2, (item.due - Date.now() / 1000) / 60), ...item.every && { every: item.every } });
  const move = (item, more) => call("moveReminder", { id: item.id, ...more }).then(() => toast(`Fine. ${inWords(more)}.`), failed);
  const later = (anchor, item) => menu(anchor, [...item.every ? ["The times after it move too."] : [], ...quickTimes().map(([text, more]) => ({ icon: more.minutes ? "clock" : text.startsWith("Tonight") ? "moon" : "sun", text, act: () => move(item, more) })), null,
    { icon: "calendar", text: "Pick a time…", act: () => whenPicker(anchor, item.due * 1000 > Date.now() ? naive(new Date(item.due * 1000)) : inMinutes(60), at => move(item, { at })) }], "under-end");

  const part = due => { const date = iso(new Date(due * 1000)); return due * 1000 < Date.now() ? "Overdue" : date === today() ? "Today" : date === today(1) ? "Tomorrow" : date < today(7) ? "This week" : "Later"; };
  const untick = el => { el.classList.remove("done"); el.tick.ariaChecked = el.tick.ariaBusy = "false"; };
  const draw = item => {
    if (item.head) return h("h3", { className: item.id === "Overdue" ? "late" : "" }, item.id);
    const mine = () => state.reminders.find(other => other.id === item.id);
    const button = (name, glyph, act) => h("button.round", { title: name, "aria-label": `${name}: ${item.title}`, onclick: act }, icon(glyph, "1.15em"));
    const el = h("div.due", { role: "listitem" }, tick(false, done => {
      el.classList.toggle("done", done);
      clearTimeout(el.wait);  // a second click in time takes it back
      if (done) el.wait = setTimeout(() => {
        const old = mine();  // it may have gone off meanwhile
        if (!old) return;
        el.tick.ariaBusy = "true";  // twice would skip its next time
        call("doneReminder", { id: old.id }).then(() => old.every ? toast("Done, for this time.") : toast("Done.", "", again(old)), error => { untick(el); failed(error); });
      }, 650 * pace());
    }, "Done"), h("span", h("b"), h("small")), h("time"), h("div.tools", button("Later", "snooze", event => later(event.currentTarget, mine())), button("Delete", "trash", () => {
      const old = mine();
      call("removeReminder", { id: old.id }).then(() => toast("Deleted.", "", again(old)), failed);
    })));
    return Object.assign(el, { tick: el.firstChild, name: $("b", el), often: $("span small", el), time: $("time", el) });
  };
  const paint = (el, item) => {
    if (item.head) return;
    const at = new Date(item.due * 1000), minutes = (at - Date.now()) / 60000, hour = clock(at.getHours() * 60 + at.getMinutes()), group = part(item.due);
    if (el.due !== item.due) { el.due = item.due; untick(el); }  // it repeats, and is back for the next time
    write(el.name, item.title);
    write(el.time, group === "Today" && minutes < 59.5 ? `in ${Math.max(1, Math.round(minutes))} min` : ["Today", "Tomorrow"].includes(group) || iso(at) === today() ? hour
      : `${words(at, group === "Later" ? { day: "numeric", month: "short" } : { weekday: "short" })} ${hour}`);
    if (!!item.every !== !!el.often.firstChild) el.often.replaceChildren(...item.every ? [icon("repeat", "1em"), often(item.every)] : []);
  };
  onPage("notes", "reminders minute look", () => {
    const quick = quickTimes().filter(([, { minutes }]) => minutes !== 30), names = quick.map(([name]) => name).join();  // 30 minutes is what Enter does
    if (times.names !== names) { times.names = names; times.replaceChildren(...quick.map(([name, more]) => h("button.chip", { type: "button", onclick: () => add(more) }, name))); }
    show();
    if (!state.reminders) return;  // not heard from the server yet
    write(coming, state.reminders.length ? String(state.reminders.length) : "");
    const list = [];
    for (const item of state.reminders) {
      const group = part(item.due);
      if (list.at(-1)?.group !== group) list.push({ id: group, head: true, group });
      list.push({ ...item, group });
    }
    live(box, list, draw, paint, () => empty("bell", "Nothing coming up."));
  });
}

// -- what is remembered ------------------------------------------------------------------------------------------

function memories({ known, find, remember, memory, memories: box, more }) {
  const FEW = 24;
  let all = false;
  remember.onsubmit = event => {
    event.preventDefault();
    const text = memory.value.trim();
    memory.value = "";
    if (text) call("addMemory", { text }).then(() => toast("Noted."), error => { memory.value ||= text; failed(error); });
    memory.focus();
  };
  const draw = item => h("div.fact", { role: "listitem" }, h("span", item.text), h("button.round", { title: "Forget it", "aria-label": `Forget: ${item.text}`,
    onclick: () => call("removeMemory", { id: item.id }).then(() => toast("Forgotten.", "", () => call("addMemory", { text: item.text })), failed) }, icon("close", "1em")));
  const show = () => {
    if (!state.memories) return;
    const wanted = find.value.trim().toLowerCase(), found = state.memories.filter(item => item.text.toLowerCase().includes(wanted));
    write(known, state.memories.length ? String(state.memories.length) : "");
    find.hidden = state.memories.length < 9 && !wanted;
    more.hidden = all || found.length <= FEW;
    more.textContent = `Show all ${found.length}`;
    rows(box, all ? found : found.slice(0, FEW), draw, () => empty("heart", state.memories.length ? "Nothing like that." : "Nothing yet. Say “remember that I like ramen” in the chat."));
  };
  more.onclick = () => { all = true; show(); };
  find.oninput = show;
  onPage("notes", "memories", show);
}

export function notes() {
  const parts = mount("notes");
  for (const part of [alarms, timers, reminders, memories]) part(parts);
  return { title: h("h1", "Reminders"), shown: () => parts.title.focus({ preventScroll: true }), body: parts.body };
}

// -- ringing -----------------------------------------------------------------------------------------------------------

/** An alarm or a timer is ringing: over every page, until it is stopped here or anywhere else. */
export function ringing() {
  let box = null;
  const answer = name => call(name).catch(failed);
  on("ringing minute look art pictures", () => {
    const ring = state.ringing;
    if (!ring) {
      box?.close();
      return box = null;
    }
    const minutes = ring.snooze, alarm = ring.kind === "alarm", name = ring.label || (alarm ? "Get up." : "Time's up.");
    if (!box) {
      box = h("dialog.ringing", { role: "alertdialog", closedby: "none", tabIndex: -1, onkeydown: event => {
        if (event.target !== box) return;  // on a button, Enter and Space press that button
        const act = event.key === "Enter" ? "stopRinging" : [" ", "s", "S"].includes(event.key) && state.ringing.snooze ? "snoozeRinging" : "";
        if (act) { event.preventDefault(); answer(act); }
      }, onclose: event => setTimeout(() => event.target.remove(), 400) });
      document.body.append(box);
    }
    const hour = minuteNow(), picture = pickPicture(look.heroPicture);
    const shown = JSON.stringify([ring, hour, picture]);
    if (box.shown === shown) return;
    box.shown = shown;
    const held = [...box.querySelectorAll("button")].indexOf(document.activeElement);  // the minute changes under your fingers
    box.ariaLabel = `${alarm ? "Alarm" : "Timer"}, ${clock(hour)}. ${name}`;
    box.replaceChildren(...[picture && h("img.behind", { src: pictureUrl(picture), alt: "" }), h("i.ring-glow"), h("img.figure", { src: state.art?.figure, alt: "" }),
      h("small", icon(alarm ? "alarm" : "timer"), alarm ? ring.minute !== hour && ring.minute !== null ? `Alarm for ${clock(ring.minute)}` : "Alarm" : "Timer"), bigTime(hour), h("h2", name),
      h("div.choices", minutes && h("button.btn", { onclick: () => answer("snoozeRinging") }, icon("snooze"), `Snooze ${minutes} min`, h("kbd", "Space")),
        h("button.btn.main", { onclick: () => answer("stopRinging") }, icon("check"), "Stop", h("kbd", "Enter")))].filter(Boolean));
    if (!box.open) box.showModal();
    (box.querySelectorAll("button")[held] ?? box).focus();
  });
}
