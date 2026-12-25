// Our own pickers: a time or a length you turn, drag or type, and a day with a time. Any page may use them.
import { $, clock, day, EASE, h, icon, iso, pace, pop, segments, state, today, words } from "./kit.js";
import { weekOf } from "./plans.js";

const two = n => String(n).padStart(2, "0");

/** "2026-12-23T18:00" for a Date, as Python and the server want it. */
export const naive = at => `${iso(at)}T${two(at.getHours())}:${two(at.getMinutes())}`;
export const minuteOf = at => { const [hour, minute] = at.split("T")[1].split(":").map(Number); return hour * 60 + minute; };

/** "Today", "Tomorrow" or "Sat 26 Dec" for "2026-12-26T09:00". */
export function sayDay(at) {
  const date = at.split("T")[0];
  return date === today() ? "Today" : date === today(1) ? "Tomorrow" : words(day(date), { weekday: "short", day: "numeric", month: "short" });
}
export const sayWhen = at => `${sayDay(at)}, ${clock(minuteOf(at))}`;

/** One number. Turn it with the mouse wheel, drag it, click the one above or below, press an arrow, or type it.
 *  `step` is one turn; the arrows go by one. next() runs when both digits are in. */
function dial({ name, size, value, step = 1, text = two, say = text, read = n => n }, change, next) {
  const lines = [2, 1, 0, -1, -2].map(() => h("span")), strip = h("div", lines);
  const el = h("div.dial", { role: "spinbutton", tabIndex: 0, "aria-label": name, "aria-valuemin": 0, "aria-valuemax": size - 1 }, h("div", strip));
  const near = turns => turns ? (((turns > 0 ? Math.floor : Math.ceil)(el.value / step) + turns) * step % size + size) % size : el.value;
  const show = now => {
    el.value = now;
    lines.forEach((line, n) => { line.textContent = text(near(2 - n)); });
    el.ariaValueNow = now;
    el.ariaValueText = say(now);
  };
  /** A new value, rolling in from `rows` lines away. */
  const turn = (now, rows = 0) => {
    const from = new DOMMatrix(getComputedStyle(strip).transform).m42 - rows * lines[0].offsetHeight;
    show(now);
    strip.style.transform = "";
    if (from && pace()) strip.animate([{ transform: `translateY(${from}px)` }, { transform: "none" }], { duration: 260 * pace(), easing: EASE });
    change();
  };
  el.turn = turn;
  show(value);

  let rolled = 0;
  el.addEventListener("wheel", event => {
    event.preventDefault();
    rolled -= event.deltaY;  // a touchpad sends many small ones
    if (Math.abs(rolled) < 50) return;
    turn(near(Math.sign(rolled)), Math.sign(rolled));
    rolled = 0;
  }, { passive: false });

  el.onpointerdown = event => {
    if (event.button) return;
    el.setPointerCapture(event.pointerId);
    strip.getAnimations().forEach(animation => animation.cancel());
    const row = lines[0].offsetHeight, box = el.getBoundingClientRect(), began = event.clientY;
    let from = began, moved = false;
    el.onpointermove = ({ clientY }) => {
      moved ||= Math.abs(clientY - began) > 3;
      const turns = Math.round((clientY - from) / row);
      if (turns) { from += turns * row; show(near(turns)); change(); }
      if (moved) strip.style.transform = `translateY(${clientY - from}px)`;
    };
    el.onpointerup = el.onpointercancel = ({ clientY }) => {
      el.onpointermove = el.onpointerup = el.onpointercancel = null;
      const rows = moved ? 0 : Math.round((box.top + box.height / 2 - clientY) / row);
      turn(near(rows), rows);
    };
  };

  let typed = "", at = 0;
  el.onkeydown = event => {
    const { key } = event, one = { ArrowUp: 1, ArrowDown: -1 }[key], far = { PageUp: 1, PageDown: -1 }[key];
    if (event.ctrlKey || event.altKey) return;
    if (/^\d$/.test(key)) {
      typed = event.timeStamp - at < 1500 && Number(typed + key) < size ? typed + key : key;
      at = event.timeStamp;
      turn(read(Number(typed), el.value));
      if (typed.length === 2 || Number(typed) * 10 >= size) { typed = ""; next(); }
    } else if (one) turn((el.value + one + size) % size, one / step);
    else if (far) turn(near(far), far);
    else if (key === "Enter") el.closest("form")?.requestSubmit();
    else return;
    event.preventDefault();
  };
  return el;
}

/** Dials side by side; ← and → go from one to the next, and so does ":". */
function dials(parts, change) {
  const wheels = parts.map((part, n) => dial(part, () => change(wheels.map(wheel => wheel.value)), () => wheels[n + 1]?.focus()));
  const el = h("div.dials", { role: "group" }, wheels.map((wheel, n) => [wheel, h("b", parts[n].unit)]));
  el.addEventListener("keydown", event => {
    const by = { ArrowRight: 1, ArrowLeft: -1, ":": 1 }[event.key], n = wheels.indexOf(event.target);
    if (by && n >= 0) wheels[n + by]?.focus();
  });
  el.wheels = wheels;
  return el;
}

/** A time of day, in 12 or 24 hours. change(minutes since midnight) on every turn. */
export function timePicker(minutes, change) {
  const twelve = !state.look.clock24;
  const el = dials([
    { name: "Hour", unit: ":", size: 24, value: Math.floor(minutes / 60), ...twelve && {
      text: n => String(n % 12 || 12), say: n => clock(n * 60), read: (n, now) => n > 12 || !n ? n : n % 12 + (now < 12 ? 0 : 12) } },
    { name: "Minute", size: 60, step: 5, value: minutes % 60 },
  ], ([hour, minute]) => { half?.pick(hour < 12 ? "am" : "pm"); change(hour * 60 + minute); });
  const [hours] = el.wheels, choose = to => hours.turn(hours.value % 12 + (to === "pm" ? 12 : 0));
  const half = twelve && segments([["am", "am"], ["pm", "pm"]], minutes < 720 ? "am" : "pm", choose, "Morning or afternoon");
  if (half) {
    el.append(half);
    el.addEventListener("keydown", event => { const to = { a: "am", p: "pm" }[event.key.toLowerCase()]; if (to) choose(to); });
  }
  return el;
}

/** Hours, minutes and seconds. change(seconds) on every turn. */
export const lengthPicker = (seconds, change) => dials([
  { name: "Hours", unit: "h", size: 24, value: Math.floor(seconds / 3600) }, { name: "Minutes", unit: "min", size: 60, step: 5, value: Math.floor(seconds / 60) % 60 },
  { name: "Seconds", unit: "s", size: 60, step: 5, value: seconds % 60 },
], ([hour, minute, second]) => change(hour * 3600 + minute * 60 + second));

/** The days of a month; days gone by are off. Arrows walk from day to day, Page Up and Page Down from month to month. */
function monthPicker(chosen, pick) {
  const name = h("b", { "aria-live": "polite" }), grid = h("div.days");
  const turn = (text, by, glyph) => h("button.round", { type: "button", "aria-label": text, onclick: () => { month = step(month, by); draw(); } }, icon(glyph));
  const back = turn("Earlier", -1, "left"), el = h("div.little-month", h("header", name, h("span.grow"), back, turn("Later", 1, "right")), grid);
  let month = chosen;
  const step = (date, by) => { const from = day(date), last = new Date(from.getFullYear(), from.getMonth() + by + 1, 0).getDate(); return iso(new Date(from.getFullYear(), from.getMonth() + by, Math.min(from.getDate(), last))); };
  const choose = date => { chosen = month = date < today() ? today() : date; draw(); pick(chosen); };
  function draw() {
    const held = grid.contains(document.activeElement), first = weekOf(month.slice(0, 8) + "01"), dates = Array.from({ length: 42 }, (_, n) => iso(day(first, n)));
    const stop = dates.includes(chosen) ? chosen : dates.find(date => date >= today() && date.slice(0, 7) === month.slice(0, 7));
    name.textContent = words(day(month), { month: "long", year: "numeric" });
    back.disabled = month.slice(0, 7) <= today().slice(0, 7);
    grid.replaceChildren(...dates.slice(0, 7).map(date => h("span", { "aria-hidden": "true" }, words(day(date), { weekday: "narrow" }))), ...dates.map(date => h("button", {
      type: "button", value: date, disabled: date < today(), tabIndex: date === stop ? 0 : -1, "aria-pressed": String(date === chosen), "aria-label": words(day(date), { weekday: "long", day: "numeric", month: "long" }),
      className: [date === today() && "today", date === chosen && "chosen", date.slice(0, 7) !== month.slice(0, 7) && "other"].filter(Boolean).join(" "), onclick: () => choose(date) }, String(day(date).getDate()))));
    if (held) $("[tabindex='0']", grid)?.focus();
  }
  grid.onkeydown = event => {
    const from = event.target.value, by = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[event.key], months = { PageUp: -1, PageDown: 1 }[event.key];
    if (by) choose(iso(day(from, by)));
    else if (months) choose(step(from, months));
    else if (event.key === "Enter" && from === chosen) el.closest("form")?.requestSubmit();
    else return;
    event.preventDefault();
  };
  draw();
  return el;
}

/** A day and a time, in a card beside `anchor`. `at` is "2026-12-23T18:00"; change(at) once, when he says so. */
export function whenPicker(anchor, at, change) {
  let [date] = at.split("T"), minutes = minuteOf(at);
  const chosen = () => `${date}T${two(Math.floor(minutes / 60))}:${two(minutes % 60)}`, set = h("button.btn.main", { type: "submit" });
  const show = () => { set.disabled = new Date(chosen()) <= Date.now(); set.textContent = set.disabled ? "That's gone by" : sayWhen(chosen()); };
  const time = timePicker(minutes, now => { minutes = now; show(); });
  const card = pop(anchor, "under", "form.when-picker.float", monthPicker(date, now => { date = now; show(); }), h("div", time, set));
  if (!card) return;
  card.onsubmit = event => { event.preventDefault(); if (set.disabled) return; card.hidePopover(); change(chosen()); };
  card.addEventListener("keydown", event => {  // digits are for the time, wherever you are
    if (/^\d$/.test(event.key) && !time.contains(event.target)) { time.wheels[0].focus(); time.wheels[0].onkeydown(event); }
  });
  show();
  $(".days [tabindex='0']", card).focus();
}
