// Calendar: day, week, month or a list, and the cards that show and change one event.
import { $, badge, call, clock, day, EASE, empty, go, h, icon, iso, mount, on, onPage, pace, pop, segments, sheet, state, sure, toast, today, toggle, words } from "./kit.js";
import { googleCalendars } from "./connect.js";
import { look, setLook } from "./look.js";
import { timePicker } from "./pickers.js";
import { colorOf, hours, littleMonth, minuteNow, minutes, shown, weekOf } from "./plans.js";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], VIEWS = [["day", "Day"], ["week", "Week"], ["month", "Month"], ["list", "List"]];
const text = minutes => `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
const longDay = { weekday: "long", day: "numeric", month: "long" };

function rhythm(row) {
  if (row.repeat !== "Weekly") return { Daily: "Every day", Monthly: "Every month", Once: "One time" }[row.repeat] ?? "";
  const days = row.weekdays?.length ? row.weekdays : [(day(row.first).getDay() + 6) % 7];
  return `Every ${[...days].sort().map(n => DAYS[n]).join(", ")}`;
}
const place = row => row.place && row.place !== "Activity" ? row.place : "";
const details = ({ row, reminder }) => reminder ? "Reminder" : [place(row), row.repeat && row.repeat !== "Once" && rhythm(row), row.source === "google" && "Google Calendar"].filter(Boolean).join(" · ");
/** Everything there is to know about an entry, for its tooltip. */
const about = entry => [entry.row.title, `${words(day(entry.day), longDay)}, ${hours(entry)}`, details(entry)].filter(Boolean).join("\n");

/** The card beside an event you clicked. */
export function openEvent(anchor, entry) {
  const { row, reminder } = entry, google = row.source === "google", series = !reminder && row.repeat !== "Once";
  const line = (name, words_) => words_ && h("p", icon(name), h("span", words_));
  const card = pop(anchor, "right", "div.event-card.float", h("header", badge(reminder ? "bell" : "calendar"), h("h3", row.title)),
    line("calendar", words(day(entry.day), { ...longDay, year: "numeric" })), line("clock", hours(entry) + (!entry.allDay && row.end < row.start ? " (ends the next day)" : "")),
    !reminder && [line("repeat", google ? "" : rhythm(row)), line("home", place(row)), line("link", google && "From Google Calendar. Change it there.")],
    series && h("small", "Changes apply to the whole series."),
    reminder ? h("div.actions", h("button.btn.soft", { onclick: () => { card.hidePopover(); go("notes"); } }, "Open reminders")) : !google && h("div.actions", h("button.btn.quiet.bad", { onclick: async () => {
      card.hidePopover();
      if (await sure("Delete this event?", `“${row.title}”${series ? " and every time it repeats" : ""} will be gone for good.`)) call("removeEvent", { id: row.id }).then(() => toast("Deleted."), error => toast(error.message, "bad"));
    } }, "Delete"), h("button.btn.main", { onclick: () => { card.hidePopover(); editEvent(row); } }, "Edit")));
  if (!card) return;
  card.style.setProperty("--c", colorOf(entry));
  anchor.classList.add("open");
  card.addEventListener("beforetoggle", event => event.newState === "closed" && anchor.classList.remove("open"));
}

/** A field that says a time or a day, and opens a card to pick another. */
function pickField(label, glyph, say, value, open) {
  const el = h("button.pick", { type: "button", onclick: () => {
    const card = pop(el, "under", "div.pick-card.float", open(el, () => card.hidePopover()));
    card?.querySelector(".dial")?.focus();
    card?.addEventListener("keydown", event => event.key === "Enter" && event.target.matches(".dial") && card.hidePopover());
  } });
  el.set = now => { el.value = now; el.ariaLabel = `${label}: ${say(now)}`; el.replaceChildren(icon(glyph, "1.1em"), h("span", say(now))); };
  el.set(value);
  return el;
}
export const timeField = (value, change, label) => pickField(label, "clock", time => clock(minutes(time)), value,
  el => timePicker(minutes(el.value), now => { el.set(text(now)); change(el.value); }));
const dayField = (value, change, label) => pickField(label, "calendar", date => words(day(date), { weekday: "short", day: "numeric", month: "short", year: date.slice(0, 4) === today().slice(0, 4) ? undefined : "numeric" }), value,
  (el, close) => { const month = littleMonth(date => { el.set(date); change(date); close(); }); month.show(el.value); return month; });

let reveal = () => {};  // the calendar goes to the day you saved something on

/** The form for a new event, or one you have. */
export function editEvent(old) {
  const event = { title: "", first: today(), start: "09:00", end: "10:00", all_day: false, repeat: "Once", weekdays: [], color: "Personal", place: "Activity", ...old };
  const field = (name, ...kids) => h("label.field", h("span", name), kids), note = h("p.note.bad", { role: "alert" });
  const title = h("input", { value: event.title, placeholder: "What is it?", maxLength: 120, "aria-label": "Event name", className: "big", oninput: e => { event.title = e.target.value; } });
  const until = timeField(event.end, now => { event.end = now; arrange(); }, "Until"), from = timeField(event.start, now => {  // the event keeps its length
    until.set(event.end = text((minutes(event.end) + minutes(now) - minutes(event.start) + 1440) % 1440));
    event.start = now;
    arrange();
  }, "From");
  const overnight = h("small", "Ends the next day."), firstDay = h("span"), times = [h("div.field", h("span", "From"), from), h("div.field", h("span", "Until"), until)];
  const weekdays = h("div.weekdays", DAYS.map((_, n) => (n + look.weekStart + 6) % 7).map(n => h("button.chip", { type: "button", "aria-pressed": String(event.weekdays.includes(n)), onclick: e => {
    event.weekdays = event.weekdays.includes(n) ? event.weekdays.filter(d => d !== n) : [...event.weekdays, n];
    e.currentTarget.ariaPressed = String(event.weekdays.includes(n));
  } }, DAYS[n])));
  const save = h("button.btn.main", { type: "submit" }, "Save");
  const box = sheet("sheet.editor.float", h("form", { noValidate: true, onsubmit: async submit => {
    submit.preventDefault();
    save.disabled = true;
    note.textContent = "";
    try { await call("saveEvent", { event }); box.close(); toast("Saved."); reveal(event.first); } catch (error) { note.textContent = error.message; }
    save.disabled = false;
  } }, h("h2", old?.id ? "Edit event" : "New event"), title,
  h("div.kinds", { role: "radiogroup", "aria-label": "Colour" }, Object.keys(look.colors).map(name => h("button", { type: "button", role: "radio", "aria-checked": String(name === event.color),
    style: { "--c": `var(--event-${name})` }, onclick: e => { event.color = name; for (const other of e.currentTarget.parentElement.children) other.ariaChecked = String(other === e.currentTarget); } }, h("i"), name))),
  h("div.when", h("div.field", firstDay, dayField(event.first, date => { event.first = date; }, "Day")), times),
  h("div.row", h("span", "All day", overnight), toggle(event.all_day, value => { event.all_day = value; arrange(); }, "All day")),
  h("div.field", h("span", "Repeat"), segments(["Once", "Daily", "Weekly", "Monthly"].map(name => [name, name]), event.repeat, value => { event.repeat = value; arrange(); }, "Repeat")), weekdays,
  h("div.field", h("span", "Place"), segments([["Activity", "Anywhere"], ["Home", "Home"], ["School", "School"], ["Away", "Away"]], event.place, value => { event.place = value; }, "Place")),
  old?.id && old.repeat !== "Once" && h("small", "Changes apply to every time it repeats."), note,
  h("div.actions", h("button.btn", { type: "button", onclick: () => box.close() }, "Cancel"), save)));
  function arrange() {
    for (const part of times) part.hidden = event.all_day;
    overnight.hidden = event.all_day || event.end >= event.start;
    firstDay.textContent = event.repeat === "Once" ? "Day" : "First day";
    weekdays.hidden = event.repeat !== "Weekly";
  }
  arrange();
  title.focus();
  return box;
}

const GUTTER = 3.9, LANE = 3.3, PILE = 1.7;  // in rem: the hours at the left, the least an event needs for words, and a "+2"

export function calendar() {
  let at = today(), last = at, usual = look.view, view = usual, back = "", days = {}, turn = 0, known = "", drawnAt = 0, size = "", dragging = false, waiting = false;
  const title = h("h1"), month = littleMonth(date => open(date)), { body, kinds, monthBox, area, missing } = mount("calendar");
  const picker = segments(VIEWS, view, name => { view = name; load(); }, "View");
  const span = () => {
    if (view === "day") return [at, 1];
    if (view === "list") return [at, 21];
    if (view === "week") return [weekOf(at), 7];
    const first = weekOf(at.slice(0, 8) + "01"), last = day(at.slice(0, 8) + "01");
    last.setMonth(last.getMonth() + 1, 0);
    return [first, Math.ceil((Math.round((last - day(first)) / 86400000) + 1) / 7) * 7];
  };
  const range = () => { const [first, count] = span(); return Array.from({ length: count }, (_, n) => iso(day(first, n))); };
  const move = by => {
    const from = day(at);
    at = view === "month" ? iso(new Date(from.getFullYear(), from.getMonth() + by, 1)) : iso(day(at, by * { day: 1, week: 7, list: 21 }[view]));
    load(by);
  };
  const open = (date, name) => {
    const by = Math.sign(day(date) - day(at));
    if (name && name !== view) { back = view; view = name; picker.pick(name); }
    at = date;
    load(by);
  };
  const onScreen = () => state.page === "calendar" && !document.hidden;

  /** Ask for the days first and draw when they are here, so the old ones never blink away. onlyNews: leave it when nothing changed. */
  async function load(by = 0, onlyNews = false) {
    const mine = ++turn, [first, count] = span(), found = await call("range", { first, days: count }), now = JSON.stringify([today(), view, found]);
    if (mine !== turn || onlyNews && now === known) return;
    if (dragging) { waiting = true; return; }  // not under your hand
    known = now;
    days = Object.fromEntries(Object.entries(found).map(([date, entries]) => [date, entries.filter(shown)]));
    month.show(at, ...count < 28 ? [first, iso(day(first, count - 1))] : []);
    draw(by);
  }
  /** The days on screen in words, short ones when there is no room. */
  function nameDays() {
    for (const size of ["long", "short"]) {
      title.textContent = view === "day" ? words(day(at), { weekday: size, day: "numeric", month: size }) : words(view === "week" ? day(weekOf(at), 3) : day(at), { month: size, year: "numeric" });
      if (title.scrollWidth <= title.clientWidth) break;
    }
  }
  const scroller = el => $(".hours-scroll", el) ?? el;
  /** Where the hours open: at the one you chose, or lower when that would leave now out of sight. */
  const morning = (box, dates) => Math.max(look.dayStart * look.hourHeight - 14, dates.includes(today()) ? (minuteNow() / 60 + 1.2) * look.hourHeight - box.clientHeight : 0);

  /** The new days blend over the old ones, so what is the same in both stands still. A step in time also slides a little. */
  function draw(by = 0, gently = true) {
    const dates = range(), old = area.lastElementChild, held = area.contains(document.activeElement) && document.activeElement.dataset.key;
    while (area.firstElementChild !== old) area.firstElementChild.remove();  // stepped on before the last days were there: they are now, or three half views flash
    for (const el of old ? [old, ...old.querySelectorAll(".moving")] : []) for (const moving of el.getAnimations()) moving.finish();
    const fresh = { day: hoursView, week: hoursView, month: monthView, list: listView }[view](dates), length = gently && old && onScreen() ? 160 * pace() : 0;
    fresh.classList.add("view");
    fresh.dataset.days = `${view} ${view === "list" ? dates[0] : ""}`;
    size = `${area.clientWidth} ${area.clientHeight}`;
    drawnAt = minuteNow();
    nameDays();
    area.append(fresh);
    const hourly = $(".hours", fresh);
    fresh.laid = area.clientHeight > 0;
    scroller(fresh).scrollTop = old?.laid && (hourly && $(".hours", old) || old.dataset.days === fresh.dataset.days) ? scroller(old).scrollTop : hourly ? morning(scroller(fresh), dates) : 0;
    if (held) $(`[data-key="${CSS.escape(held)}"]`, fresh)?.focus({ preventScroll: true });
    if (!length) { while (area.firstChild !== fresh) area.firstChild.remove(); return; }  // not put in again: that would scroll it to the top
    old.inert = true;
    old.animate([{ opacity: 1 }, { opacity: 0 }], { duration: length, fill: "forwards" }).finished.finally(() => old.remove());
    fresh.animate([{ opacity: 0 }, { opacity: 1 }], { duration: length });
    if (!by) return;
    for (const el of old.querySelectorAll(".moving")) el.animate([{ transform: "none" }, { transform: `translateX(${by * -20}px)` }], { duration: length, easing: "ease-in", fill: "forwards" });
    for (const el of fresh.querySelectorAll(".moving")) el.animate([{ transform: `translateX(${by * 28}px)` }, { transform: "none" }], { duration: 320 * pace(), easing: EASE });
  }

  const onDay = (el, date, key) => { el.dataset.day = date; if (key) el.dataset.key = `${key}|${date}`; return el; };
  const eventButton = (entry, date, spec, ...kids) => {
    const el = h(`button.event.${spec}`, { style: { "--c": colorOf(entry) }, title: about(entry), onclick: e => { e.stopPropagation(); openEvent(el, entry); } }, ...kids);
    el.classList.toggle("over", date < today() || date === today() && !entry.allDay && entry.end <= minuteNow());
    el.classList.toggle("reminder", entry.reminder);
    return onDay(el, date, `${entry.reminder ? "r" : "e"}${entry.row.id ?? entry.row.title}`);
  };
  const toDay = (date, spec, props, ...kids) => h(`button.${spec}`, { ...props, onclick: e => { e.stopPropagation(); open(date, "day"); } }, ...kids);
  const moreButton = (items, date, spec, ...kids) => toDay(date, spec, { title: items.map(about).join("\n\n"), "aria-label": `${items.length} more. Open the day` }, ...kids);
  const dayButton = (date, spec, ...kids) => onDay(toDay(date, spec, { title: "Open this day", "aria-label": `${words(day(date), longDay)}${days[date].length ? `, ${days[date].length} planned` : ""}` }, ...kids), date, "d");
  const marks = date => `${date === today() ? " today" : ""}${date === at ? " chosen" : ""}`;

  function hoursView(dates) {
    if (view === "week" && !look.weekends) dates = dates.filter(date => day(date).getDay() % 6);
    const rem = look.size, timed = dates.map(date => days[date].filter(entry => !entry.allDay)), allDay = dates.map(date => days[date].filter(entry => entry.allDay));
    const share = timed.map(entries => view === "week" ? [1, 1.9, 2.3][Math.min(3, Math.max(1, ...entries.map(entry => entry.lanes))) - 1] : 1);  // a crowded day gets more room
    const unit = ((area.clientWidth || 700) - GUTTER * rem - 12) / share.reduce((all, one) => all + one);
    const columns = kids => h("div.columns.moving", { style: { "grid-template-columns": share.map(one => `minmax(0, ${one}fr)`).join(" ") } }, kids);

    const block = (entry, date, wide, pile) => {
      const length = Math.max(20, entry.end - entry.start), room = (wide - pile * rem) * entry.span / entry.lanes - 4;
      const lines = Math.floor((length / 60 * look.hourHeight - 2 - .3 * rem) / (rem * .99)), timely = room > (lines > 1 ? 4.6 : 9) * rem;
      const time = entry.day !== date ? `until ${clock(entry.end)}` : room > 15 * rem && lines > 1 ? [hours(entry), !entry.reminder && place(entry.row)].filter(Boolean).join(" · ") : clock(entry.start);
      const el = eventButton(entry, date, lines > 1 ? "block" : "block.short", h("b", entry.row.title), timely && h("small", time));
      for (const [name, value] of [["--from", entry.start], ["--long", length], ["--x", entry.lane / entry.lanes], ["--w", entry.span / entry.lanes], ["--pile", `${pile}rem`], ["--lines", Math.max(1, lines - timely)]]) el.style.setProperty(name, value);
      return el;
    };
    /** As many side by side as leave room for words; the rest becomes one "+2" that opens the day. */
    const column = (date, n) => {
      const wide = unit * share[n], most = Math.max(1, Math.floor(wide / (LANE * rem))), few = Math.max(1, Math.floor((wide - PILE * rem) / (LANE * rem))), piles = [];
      const blocks = timed[n].map(entry => {
        if (entry.lanes <= most) return block(entry, date, wide, 0);
        if (entry.lane < few) return block({ ...entry, lanes: few, span: Math.min(entry.span, few - entry.lane) }, date, wide, PILE);
        const pile = piles.at(-1);
        if (pile && entry.start < pile.end) { pile.items.push(entry); pile.end = Math.max(pile.end, entry.end); } else piles.push({ start: entry.start, end: entry.end, items: [entry] });
      });
      const el = h("div", { className: `column${marks(date)}`, onpointerdown: e => e.target === el && !e.button && stretch(e, el, date), onpointermove: e => point(e, el), onpointerleave: () => spot.remove() },
        blocks, piles.map(({ start, end, items }) => {
          const el = moreButton(items, date, "event.pile", `+${items.length}`, items.slice(0, 3).map(entry => h("i", { style: { background: colorOf(entry) } })));
          el.style.setProperty("--from", start);
          el.style.setProperty("--long", Math.max(20, end - start));
          return el;
        }), date === today() && h("i.now"));
      return onDay(el, date);
    };
    const most = view === "day" ? 8 : 3, now = dates.includes(today()), el = h("div.hours-view", h("div.day-names", { hidden: view === "day" && !allDay[0].length }, h("span", view === "day" && "All day"), columns(dates.map((date, n) => onDay(h("div", { className: marks(date) },
      view === "week" && dayButton(date, "head", words(day(date), { weekday: "short" }), h("b", String(day(date).getDate()))),
      allDay[n].slice(0, allDay[n].length > most ? most - 1 : most).map(entry => eventButton(entry, date, "chip-event", h("b", entry.row.title))),
      allDay[n].length > most && moreButton(allDay[n].slice(most - 1), date, "more", `+${allDay[n].length - most + 1} more`)), date)))),
    h("div.hours-scroll", { tabIndex: -1 }, h("div.hours", h("div.gutter", Array.from({ length: 23 }, (_, n) => h("span", { style: { "--from": (n + 1) * 60 } }, clock((n + 1) * 60))), now && h("b")), now && h("i.now-line"), columns(dates.map(column)))));
    tellTime(el);
    return el;
  }
  /** The line at the time it is now, with that time beside it. */
  function tellTime(el) {
    const pill = $(".gutter b", el), now = minuteNow();
    if (!pill) return;
    $(".hours", el).style.setProperty("--now", now);
    pill.textContent = clock(now);
    for (const label of el.querySelectorAll(".gutter span")) label.classList.toggle("under", Math.abs(label.style.getPropertyValue("--from") - now) < 900 / look.hourHeight);
  }

  // -- the line under the mouse, and dragging over empty hours to make an event there
  const spot = h("div.spot", h("b")), quarter = (column, y) => Math.max(0, Math.min(1440, Math.round((y - column.getBoundingClientRect().top) / look.hourHeight * 4) * 15));
  function point(event, column) {
    if (dragging) return;
    if (event.target !== column || event.pointerType === "touch") return spot.remove();
    const minute = Math.min(1425, quarter(column, event.clientY));
    if (spot.minute !== minute) { spot.minute = minute; spot.style.setProperty("--from", minute); spot.firstChild.textContent = clock(minute); }
    if (spot.parentElement !== column) column.append(spot);
  }
  function stretch(event, column, date) {
    const start = Math.min(quarter(column, event.clientY), 1425), scroll = column.closest(".hours-scroll"), label = h("b"), long = h("small"), ghost = h("div.ghost", label, long), stop = new AbortController(), { signal } = stop;
    let end = start, y = event.clientY, frame = 0;
    const from = () => Math.min(start, end), to = () => end === start ? Math.min(1440, start + 60) : Math.max(start, end);
    const paint = () => {
      const length = to() - from();
      ghost.style.setProperty("--from", from());
      ghost.style.setProperty("--long", length);
      ghost.classList.toggle("short", length < 1900 / look.hourHeight);
      label.textContent = `${clock(from())} – ${clock(to() % 1440)}`.replace(/ (?=[ap–])/g, "\u00a0");  // in a narrow day it breaks between the two times
      long.textContent = [length >= 60 && `${Math.floor(length / 60)} h`, length % 60 && `${length % 60} min`].filter(Boolean).join(" ");
    };
    const follow = () => { const now = quarter(column, y); if (now !== end) { end = now; paint(); } };
    const roll = () => {  // near the edge the hours come along
      const box = scroll.getBoundingClientRect(), by = y < box.top + 26 ? -7 : y > box.bottom - 26 ? 7 : 0;
      if (by) { scroll.scrollTop += by; follow(); }
      frame = requestAnimationFrame(roll);
    };
    const finish = keep => {
      stop.abort();
      cancelAnimationFrame(frame);
      dragging = false;
      if (keep) editEvent({ first: date, start: text(from()), end: to() === 1440 ? "23:59" : text(to()) }).addEventListener("close", () => ghost.remove());  // it holds the place while you type
      else ghost.remove();
      if (waiting) { waiting = false; load(); }
    };
    dragging = true;
    spot.remove();
    column.setPointerCapture(event.pointerId);
    paint();
    column.append(ghost);
    roll();
    column.addEventListener("pointermove", e => { y = e.clientY; follow(); }, { signal });
    column.addEventListener("pointerup", () => finish(true), { signal });
    column.addEventListener("pointercancel", () => finish(false), { signal });
    addEventListener("keydown", e => { if (e.key === "Escape") { e.preventDefault(); finish(false); } }, { signal });
  }

  function monthView(dates) {
    const rem = look.size, height = ((area.clientHeight || 560) - 2.2 * rem) / (dates.length / 7), room = Math.max(1, Math.floor((height - 2.25 * rem) / (1.5 * rem)));
    return h("div.month-view", { style: { "--weeks": dates.length / 7 } }, h("div.names", dates.slice(0, 7).map(date => h("span", words(day(date), { weekday: "short" })))), h("div.cells.moving", dates.map(date => {
      const entries = days[date], most = entries.length > room ? room - 1 : room;
      return onDay(h("div", { className: `cell${marks(date)}${date.slice(0, 7) === at.slice(0, 7) ? "" : " other"}`, onclick: () => add(date) }, dayButton(date, "number", String(day(date).getDate())),
        entries.slice(0, most).map(entry => eventButton(entry, date, entry.allDay ? "chip-event" : "chip-event.timed", h("b", entry.row.title), !entry.allDay && h("small", clock(entry.start)))),
        entries.length > most && moreButton(entries.slice(most), date, "more", `+${entries.length - most} more`)), date);
    })));
  }

  function listView(dates) {
    const now = minuteNow(), row = (entry, date) => {
      const going = date === today() && !entry.allDay && entry.start <= now && entry.end > now;
      return eventButton(entry, date, going ? "agenda.going" : "agenda", h("time", entry.day !== date ? `until ${clock(entry.end)}` : hours(entry)), h("i"),
        h("span", h("b", entry.row.title), h("small", [going && "Now", details(entry)].filter(Boolean).join(" · "))), entry.reminder && icon("bell"));
    };
    if (!dates.some(date => days[date].length)) return h("div.list-view", empty("calendar", "Nothing in the next three weeks.", h("button.btn.soft", { onclick: () => add(at) }, icon("plus"), "New event")));
    return h("div.list-view", { tabIndex: -1 }, h("div.moving", dates.filter(date => days[date].length || date === today()).map(date => h("section", { className: marks(date) },
      h("header", h("b", String(day(date).getDate())), h("span", date === today() ? "Today" : date === today(1) ? "Tomorrow" : words(day(date), { weekday: "long" }), h("small", words(day(date), { month: "long" })))),
      h("div", days[date].length ? days[date].map(entry => row(entry, date)) : h("p", "Nothing today."))))));
  }

  /** A new event starts at the next full hour today, at nine on another day. */
  function add(date) {
    const hour = date === today() ? Math.min(22, new Date().getHours() + 1) : 9;
    editEvent({ first: date, start: text(hour * 60), end: text(hour * 60 + 60) });
  }

  // -- keys: ← → go from day to day, ↑ ↓ through what is planned, Enter opens, N new, T today, Escape back
  function step(by) {
    do at = iso(day(at, by)); while (view === "week" && !look.weekends && !(day(at).getDay() % 6));
    if (view === "day" || view === "list" || !range().includes(at)) return load(Math.sign(by));
    for (const el of area.querySelectorAll(":is(.columns > div, .cell)")) el.classList.toggle("chosen", el.dataset.day === at);
    month.show(at, ...view === "week" ? [weekOf(at), iso(day(weekOf(at), 6))] : []);
    $(`[data-key="d|${at}"]`, area)?.focus();
  }
  function through(by) {
    const all = [...area.lastElementChild.querySelectorAll(view === "week" ? `.event[data-day="${at}"]` : ".event")];
    all[Math.max(0, Math.min(all.length - 1, all.indexOf(document.activeElement) + by))]?.focus();
  }
  addEventListener("keydown", event => {
    if (body.closest("[inert]") || event.defaultPrevented || event.ctrlKey || event.altKey || event.metaKey || dragging || $("dialog[open], [popover=auto]:popover-open") || event.target.closest("input, textarea, select")) return;
    const months = view === "month", act = { ArrowLeft: () => step(-1), ArrowRight: () => step(1), ArrowUp: () => months ? step(-7) : through(-1), ArrowDown: () => months ? step(7) : through(1), PageUp: () => move(-1), PageDown: () => move(1),
      n: () => add(at), t: () => open(today()), Enter: !event.target.closest("button") && (() => months || view === "week" ? open(at, "day") : through(1)), Escape: back && (() => { open(at, back); back = ""; }) }[event.key.length > 1 ? event.key : event.key.toLowerCase()];
    if (!act) return;
    event.preventDefault();
    act();
  });

  monthBox.append(month);
  kinds.append(...[...Object.keys(look.colors), "Reminders"].map(name => h("button", { value: name, style: { "--c": name === "Reminders" ? "var(--accent)" : `var(--event-${name})` },
    onclick: () => setLook({ hideKinds: look.hideKinds.includes(name) ? look.hideKinds.filter(other => other !== name) : [...look.hideKinds, name] }) }, h("i", icon("check", "0.8rem")), name)));
  let drawn = "";
  onPage("calendar", "look", () => {
    for (const kind of kinds.children) kind.ariaPressed = String(!look.hideKinds.includes(kind.value));
    body.classList.toggle("wide", !look.calendarSide);
    if (look.view !== usual) { view = usual = look.view; picker.pick(view); }
    const now = JSON.stringify([look.hideKinds, look.weekends, look.weekStart, look.clock24, look.hourHeight, look.dayStart, look.size, look.font, view]);
    if (now !== drawn) load();  // the rest is colour and shape, and follows by itself
    drawn = now;
  });
  onPage("calendar", "schedule", () => {
    if (last !== today()) { if (at === last) at = today(); last = today(); }  // it stays on today past midnight
    load(0, true);
  });
  on("minute", () => {
    if (!area.lastElementChild) return;
    const passed = at => at > drawnAt && at <= minuteNow();  // something began or ended: it looks different now
    if (!dragging && days[today()]?.some(entry => !entry.allDay && (passed(entry.start) || passed(entry.end)))) draw(0, false); else tellTime(area.lastElementChild);
  });
  on("missing", () => {
    missing.hidden = !state.missing.length;
    missing.replaceChildren(h("span", `I couldn't refresh your ${state.missing.join(" and ")}.`), h("button.btn.soft", { onclick: () => call("refresh") }, icon("refresh"), "Try again"));
  });
  const fit = () => { if (onScreen() && area.lastElementChild && size !== `${area.clientWidth} ${area.clientHeight}` && !dragging) draw(0, false); };
  new ResizeObserver(fit).observe(area);
  addEventListener("open-day", event => open(event.detail, "day"));
  addEventListener("new-event", () => add(at));
  reveal = date => { if (!range().includes(date)) open(date); };
  return { title, before: [h("button.btn", { title: "Today (T)", onclick: () => open(today()) }, "Today"), h("button.round", { title: "Earlier", "aria-label": "Earlier", onclick: () => move(-1) }, icon("left")), h("button.round", { title: "Later", "aria-label": "Later", onclick: () => move(1) }, icon("right"))],
    tools: [picker, h("button.btn", { title: "Show your Google Calendar here", onclick: googleCalendars }, icon("link"), h("span", "Google")), h("button.btn.main", { title: "New event (N)", onclick: () => add(at) }, icon("plus"), h("span", "New event"))], body, shown: fit };
}
