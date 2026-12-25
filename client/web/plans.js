// What's on, shared by the sidebar, Home and the calendar: the next two days, a row per plan, and the little month.
import { call, clock, day, h, icon, iso, on, put, state, today, words } from "./kit.js";
import { look } from "./look.js";

export const minuteNow = () => { const now = new Date(); return now.getHours() * 60 + now.getMinutes(); };
export const colorOf = entry => entry.reminder ? "var(--accent)" : `var(--event-${entry.row.color in look.colors ? entry.row.color : "Personal"})`;
export const shown = entry => !look.hideKinds.includes(entry.reminder ? "Reminders" : entry.row.color ?? "Personal");
export const minutes = text => { const [hour, minute] = text.split(":").map(Number); return hour * 60 + minute; };
export const hours = entry => entry.allDay ? "All day" : entry.reminder ? clock(entry.start)
  : `${clock(minutes(entry.row.start))} – ${clock(minutes(entry.row.end))}`;

setInterval(() => { const minute = Math.floor(Date.now() / 60000); if (minute !== state.minute) put({ minute }); }, 1000);

let wanted = 0, date = today();
on("minute", () => { if (date !== today()) { date = today(); put({ schedule: state.schedule }); } });  // midnight: whatever shows days draws them again
on("schedule minute", async changed => {
  if (!changed.has("schedule") && state.plans?.[today()]) return put({ plans: state.plans });  // the same plans, a minute later
  const mine = ++wanted, plans = await call("range", { first: today(), days: 2 });
  if (mine === wanted) put({ plans });
});

/** Today's and tomorrow's entries that aren't over, soonest first. */
export function ahead() {
  const now = minuteNow(), [first, second] = [today(), today(1)].map(date => state.plans?.[date] ?? []);
  return [...first.filter(entry => entry.allDay || entry.end > now).map(entry => ({ ...entry, date: today() })),
    ...second.filter(entry => !entry.allDay && entry.day === today(1)).map(entry => ({ ...entry, date: today(1) }))];
}

/** One line of a day's list. */
export function planRow(entry, date, open) {
  const now = minuteNow(), isToday = date === today();
  const when = !isToday || entry.allDay ? "" : entry.end <= now ? "past" : entry.start <= now ? "now" : "";
  return h("button.plan", { className: `plan ${when}`, style: { "--c": colorOf(entry) }, onclick: event => open(event.currentTarget, entry) },
    h("time", entry.allDay ? "All day" : clock(entry.start)), h("i"),
    h("span", h("b", entry.row.title), h("small", when === "now" ? `Now, until ${clock(entry.end)}` : entry.reminder ? "Reminder"
      : entry.allDay ? entry.row.place !== "Activity" ? entry.row.place : "" : `until ${clock(entry.end % 1440)}`)),
    entry.reminder && icon("bell"));
}

/** The first day shown when a week containing `date` begins on the day you chose. */
export const weekOf = date => { const from = day(date); return iso(day(date, -((from.getDay() - look.weekStart + 7) % 7))); };

/** A small month with a dot under every busy day. `pick(date)` runs when a day is clicked. */
export function littleMonth(pick) {
  const name = h("b"), grid = h("div.days", { onkeydown: walk }), el = h("div.little-month", h("header", name, h("span.grow"),
    h("button.round", { "aria-label": "Earlier", onclick: () => move(-1) }, icon("left")),
    h("button.round", { "aria-label": "Later", onclick: () => move(1) }, icon("right"))), grid);
  let month = today().slice(0, 8) + "01", chosen = "", from = "", to = "", mine = 0, seen = today();

  const move = by => { const start = day(month); month = iso(new Date(start.getFullYear(), start.getMonth() + by, 1)); return draw(); };
  /** One Tab stop; the arrows go from day to day. */
  async function walk(event) {
    const by = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[event.key], date = event.target.value;
    if (!by || !date) return;
    event.preventDefault();
    const next = iso(day(date, by)), there = () => grid.querySelector(`button[value="${next}"]`);
    if (!there()) await move(Math.sign(by));
    there()?.focus();
  }
  async function draw() {
    const first = weekOf(month), turn = ++mine, plans = await call("range", { first, days: 42 });
    if (turn !== mine) return;
    const held = grid.contains(document.activeElement) && document.activeElement.value;
    const dates = Array.from({ length: 42 }, (_, n) => iso(day(first, n))), stop = [held, chosen, today(), month].find(date => date && dates.includes(date));
    name.textContent = words(day(month), { month: "long", year: "numeric" });
    grid.replaceChildren(...dates.slice(0, 7).map(date => h("span", words(day(date), { weekday: "narrow" }))), ...dates.map(date => {
      const busy = (plans[date] ?? []).filter(shown), colors = [...new Set(busy.map(colorOf))].slice(0, 3);
      return h("button", {
        className: [date === today() && "today", date.slice(0, 7) !== month.slice(0, 7) && "other", date === chosen && "chosen", date >= from && date <= to && "in"].filter(Boolean).join(" "),
        "aria-label": `${words(day(date), { weekday: "long", day: "numeric", month: "long" })}${busy.length ? `, ${busy.length} planned` : ""}`,
        value: date, tabIndex: date === stop ? 0 : -1, onclick: () => pick(date),
      }, String(day(date).getDate()), h("i", colors.map(color => h("i", { style: { background: color } }))));
    }));
    if (held) grid.querySelector(`button[value="${held}"]`)?.focus();
  }
  /** Mark `date`, and the days from `first` to `last` that are open beside it. */
  el.show = (date, first = "", last = "") => { [chosen, from, to] = [date, first, last]; month = date.slice(0, 8) + "01"; return draw(); };
  /** Draw it again; a new day brings its own month with it. */
  el.draw = () => { if (seen !== today()) { seen = today(); month = seen.slice(0, 8) + "01"; } return draw(); };
  return el;
}
