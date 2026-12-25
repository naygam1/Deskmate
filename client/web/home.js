// Home: a hello over a picture, and the widgets you chose, in your order.
import { $, badge, bigTime, call, clock, design, due, EASE, empty, failed, glide, go, h, icon, keepFocus, me, mount, on, onPage, pace, place, put, rows, segments, state, tell, tick, toast, today, toggle, words } from "./kit.js";
import { look, pickPicture, pictureUrl, setLook } from "./look.js";
import { openEvent } from "./calendar.js";
import { ahead, littleMonth, minuteNow, planRow, shown } from "./plans.js";

const FOCUS = "Focus time's up";  // how the focus reminder starts

/** The quick buttons: icon, name, what it does, the deed, what it needs, colour. Also in the chat's + menu. */
export const QUICK = [
  ["focus", "Focus", "25 minutes, then a break", () => tell("focus", { minutes: 25 }), "", "blue"],
  ["paste", "Explain copied text", `Copy something, ${me} explains it`, () => tell("copied"), "", "blue"],
  ["camera", "Ask about a photo", "Pick a picture, or paste one", () => { go("chat"); dispatchEvent(new Event("pick-photo")); }, "", "violet"],
  ["calendar", "What's on today?", `${me} reads you your day`, () => { go("chat"); tell("brief"); }],
  ["eye", "Look at my screen", `${me} says what is there`, () => { go("chat"); tell("lookNow"); }, "look", "violet"],
  ["sparkle", "What can you do?", `Everything ${me} can help with`, () => tell("help")],
];
export const quick = () => QUICK.filter(([, , , , needs]) => !needs || state.can?.[needs]);

/** "in 7 h 26 min" */
function away(time) {
  const left = Math.max(1, Math.round((Date.parse(time) - Date.now()) / 60000)), hours = Math.floor(left / 60);
  return hours >= 24 ? due(Date.parse(time) / 1000) : `in ${hours ? `${hours} h ` : ""}${left % 60 || !hours ? `${left % 60} min` : ""}`.trim();
}

/** Time running out: "12:04" in a ring that empties. show(seconds left, of how many) */
function countdown(more) {
  const text = h("b"), line = icon("ring", "100%"), el = h("div.ring", icon("ring", "100%"), line, h("span", text, more));
  line.firstChild.setAttribute("pathLength", 1);
  el.show = (left, whole) => {
    left = Math.max(0, Math.round(left));
    text.textContent = `${left >= 3600 ? `${Math.floor(left / 3600)}:${String(Math.floor(left / 60) % 60).padStart(2, "0")}` : Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
    el.style.setProperty("--gone", 1 - Math.min(1, left / whole));
  };
  return el;
}

/** "Call mom at 6": the time is found in your words. */
function quickAdd() {
  const box = h("input", { placeholder: "Call mom at 6…", "aria-label": "New reminder: what, and when", maxLength: 200 });
  return h("form.ask", { onsubmit: async event => {
    event.preventDefault();
    const text = box.value.trim();
    if (!text) return box.focus();
    box.value = "";  // at once, so a second Enter adds nothing
    try {
      const { title, at, every, also } = await call("when", { text });
      await call("addReminder", { title, ...at ? { at, every, also } : { minutes: 30 } });
      toast(`${me} will remind you ${at ? due(Date.parse(at) / 1000) : "in 30 minutes"}${also ? ", and every week on all of those days" : ""}.`);
    } catch (error) { box.value ||= text; failed(error); }
  } }, box, h("button.round.main", { "aria-label": "Add" }, icon("plus")));
}

/** With the minute only its words change, so a tick you just set stays. */
function reminder(item, el) {
  const of = `${item.due} ${item.title}`;
  if (el?.of !== of) {
    let soon = 0;
    const box = tick(false, now => {  // a moment to take it back
      clearTimeout(soon);
      if (now) soon = setTimeout(() => {
        box.ariaBusy = "true";
        call("doneReminder", { id: item.id }).catch(error => { box.ariaChecked = box.ariaBusy = "false"; failed(error); });
      }, 500);
    }, `Done: ${item.title}`);
    el = Object.assign(h("div.line", box, h("button", { onclick: () => go("notes") }, h("b", item.title), h("small"))), { of });
  }
  $("small", el).textContent = item.when;
  return el;
}

/** The next one is big; every one has its switch. */
function alarmRow(item) {
  const flip = toggle(item.on, on => call("saveAlarm", { alarm: { ...item, on } }).catch(error => { flip.ariaChecked = String(!on); failed(error); }), `Alarm ${clock(item.minute)}`);
  return h("div.alarm", { className: item.big ? "alarm big" : "alarm" }, h("button", { onclick: () => go("notes") }, item.big ? bigTime(item.minute) : h("b", clock(item.minute)),
    h("small", [item.label, item.big ? item.away : item.repeats].filter(Boolean).join(", "))), flip);
}

/** draw(card) answers what is inside. What a card keeps (a form, a list) stays the same element, so typing and movement go on. */
const WIDGETS = {
  today: { name: "Today", icon: "calendar", needs: "plans look", link: ["Calendar", "calendar"], draw() {
    const all = (state.plans?.[today()] ?? []).filter(shown), left = all.filter(entry => entry.allDay || entry.end > minuteNow()), some = left.length > 5 ? 4 : 5;
    if (!left.length) return empty("calendar", all.length ? "That was everything for today." : "Nothing planned today. Lucky you.");
    return [left.slice(0, some).map(entry => planRow(entry, today(), openEvent)), left.length > some && h("small.more", `and ${left.length - some} more`)];
  } },
  alarm: { name: "Alarms", icon: "alarm", needs: "alarms timers minute look", link: ["All", "notes"], draw(card) {
    const { items = [], next } = state.alarms ?? {}, timers = (state.timers ?? []).slice(0, 3);
    const others = items.filter(item => item.id !== next?.id).sort((a, b) => b.on - a.on || (a.on ? Date.parse(a.next) - Date.parse(b.next) : a.minute - b.minute));
    if (!items.length && !timers.length) return empty("alarm", "No alarms. Bold of you.", h("button.btn.soft", { onclick: () => go("notes") }, "Set one"));
    card.alarms ??= h("div.rows.alarms");
    rows(card.alarms, [...next ? [{ ...next, big: true, away: away(next.next) }] : [], ...others.slice(0, timers.length ? 1 : next ? 2 : 4)], alarmRow);
    card.timers ??= h("div.rows.timers");
    rows(card.timers, timers, item => {
      const ring = countdown();
      return h("button.timer", { title: item.label || "Timer", onclick: () => go("notes") }, ring, h("small", item.label || "Timer"));
    });
    card.beat = () => timers.forEach((item, n) => $(".ring", card.timers.children[n]).show(item.left ?? item.ends - Date.now() / 1000, item.seconds));
    card.beat();
    return [card.alarms, timers.length > 0 && card.timers];
  } },
  reminders: { name: "Reminders", icon: "bell", tone: "violet", needs: "reminders minute look", link: ["All", "notes"], draw(card) {
    card.add ??= quickAdd();
    card.list ??= h("div.rows.lines");
    rows(card.list, state.reminders.slice(0, 4).map(item => ({ ...item, when: due(item.due).replace("today ", "") })), reminder, () => h("small.more", "Nothing coming up. Shall I remind you of something?"));
    return [card.add, card.list];
  } },
  month: { name: "Month", icon: "calendar", needs: "schedule look day", bare: true, draw(card) {
    card.month ??= littleMonth(date => { go("calendar"); dispatchEvent(new CustomEvent("open-day", { detail: date })); });
    card.month.draw();
    return card.month;
  } },
  quick: { name: "Quick", icon: "sparkle", needs: "can look", draw: () => h("div.tiles", quick().filter(([name]) => name !== "focus" || !look.widgets.some(([key]) => key === "focus"))
    .map(([name, title, line, act, , tone]) => h("button.tile", { onclick: act }, badge(name, tone), h("span", h("b", title), h("small", line))))) },
  focus: { name: "Focus", icon: "focus", tone: "blue", needs: "reminders", draw(card) {
    const running = state.reminders.find(item => item.title.startsWith(FOCUS)), left = () => running.due - Date.now() / 1000;
    card.beat = null;
    if (!running) return h("div.focus", h("p", "How long? I'll tell you when it's up."), h("div.lengths", design.focusMinutes.map(minutes =>
      h("button", { onclick: () => tell("focus", { minutes }) }, h("b", String(minutes)), h("small", "min")))));
    if (card.running !== running.id) { card.running = running.id; card.whole = 60 * (design.focusMinutes.find(minutes => minutes * 60 >= left() - 2) ?? 60); }
    const ring = countdown(h("small", "to go"));
    card.beat = () => ring.show(left(), card.whole);
    card.beat();
    return h("div.focus", ring, h("button.btn.quiet", { onclick: () => call("removeReminder", { id: running.id }).catch(failed) }, "Stop early"));
  } },
  memories: { name: `${me} remembers`, icon: "heart", needs: "memories starting", link: ["All", "notes"], draw(card) {
    card.box ??= h("div.thoughts");
    if (!state.starting) call("memories").then(list => {  // three of them, and the same three while they last
      const kept = (card.kept ?? []).filter(text => list.includes(text)), rest = list.filter(text => !kept.includes(text)).map(text => [Math.random(), text]).sort(([a], [b]) => a - b);
      card.kept = [...kept, ...rest.map(([, text]) => text)].slice(0, 3);
      card.box.replaceChildren(...card.kept.length ? card.kept.map(text => h("p", text)) : [empty("heart", "Nothing yet. I learn as we talk.")]);
    }, () => {});
    return card.box;
  } },
  music: { name: "Playing", icon: "music", tone: "violet", needs: "music", draw() {
    if (!state.music) return empty("music", "Nothing playing.");
    const [song, ...by] = state.music.split(" by ");
    return h("div.music", h("div.bars", h("i"), h("i"), h("i"), h("i"), h("i")), h("b", song), h("small", by.join(" by ")));
  } },
  clock: { name: "Clock", icon: "clock", needs: "minute look", bare: true, draw: () => h("div.clock", bigTime(minuteNow()), h("small", words(new Date(), { weekday: "long", day: "numeric", month: "long" }))) },
  picture: { name: "Picture", icon: "image", needs: "pictures look day", bare: true, draw(card) {
    const all = state.pictures, today = all[Math.floor(Date.now() / 86400000) % all.length]?.name, name = pickPicture(look.framePicture, today);
    card.classList.toggle("framed", !!name);
    return name ? h("button.frame", { "aria-label": "Your pictures", onclick: () => go("pictures") }, h("img", { src: pictureUrl(name), alt: "" })) : empty("image", "Add some under Pictures.");
  } },
  next: { name: "Up next", icon: "clock", needs: "plans look", draw() {
    const some = ahead().filter(entry => !entry.allDay && shown(entry)).slice(0, 4);
    return some.length ? some.map(entry => planRow(entry, entry.date, openEvent)) : empty("check", "Nothing else today or tomorrow.");
  } },
};

export function home() {
  const { hello, line, art, now, ask, askForm, talk, hero, grid, shelf, body } = mount("home");
  const sub = h("p.sub"), edit = h("button.btn.quiet", { onclick: () => editing(!isEditing()) }), isEditing = () => body.classList.contains("editing");
  askForm.onsubmit = event => {
    event.preventDefault();
    const text = ask.value.trim();
    if (!text) return go("chat");
    ask.value = "";
    go("chat");
    call("send", { text }).then(sent => { if (!sent) ask.value = text; });
  };
  talk.onclick = () => tell("talk");
  now.onclick = () => go("notes");
  hero.onpointermove = event => {  // the picture leans a little after the pointer
    if (look.motion === "off") return;
    art.style.translate = `${(.5 - event.clientX / innerWidth) * 14}px ${(.5 - event.clientY / innerHeight) * 12}px`;
  };
  hero.onpointerleave = () => { art.style.translate = ""; };

  // -- widgets ------------------------------------------------------------------------------------------------
  const build = key => {
    const kind = WIDGETS[key], card = h("article.card.widget", { "aria-label": kind.name });
    card.dataset.key = key;
    card.append(...[!kind.bare && h("header", badge(kind.icon, kind.tone), h("b", kind.name), h("span.grow"),
      kind.link && h("button.link", { onclick: () => go(kind.link[1]) }, kind.link[0], icon("right", "1em"))), h("div.body"),
    h("div.handles", h("button.round", { title: "Wider or narrower", onclick: () => save(() => card.classList.toggle("wide")) }, icon("wide")),
      h("button.round", { title: "Take away", onclick: () => save(() => card.remove()) }, icon("close")))].filter(Boolean));
    card.onpointerdown = event => isEditing() && !event.button && !event.target.closest(".handles") && carry(event, card);
    card.onkeydown = event => {
      const step = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[event.key], other = grid.children[[...grid.children].indexOf(card) + step];
      if (event.target !== card || !other) return;
      event.preventDefault();
      save(() => grid.moveBefore(card, step < 0 ? other : other.nextSibling));
      card.scrollIntoView({ block: "nearest" });
    };
    return card;
  };
  const draw = card => { const box = $(".body", card), inside = [WIDGETS[card.dataset.key].draw(card)].flat(9).filter(Boolean); keepFocus(box, () => place(box, inside)); };
  const save = change => { glide(grid, change); setLook({ widgets: [...grid.children].map(card => [card.dataset.key, card.classList.contains("wide") ? 2 : 1]) }); };

  function arrange() {  // the cards that stay are not touched, so nothing flickers
    const old = new Map([...grid.children].map(card => [card.dataset.key, card])), chosen = look.widgets.filter(([key]) => WIDGETS[key]);
    place(grid, chosen.map(([key, wide]) => {
      const card = old.get(key) ?? build(key);
      card.classList.toggle("wide", wide === 2);
      card.tabIndex = isEditing() ? 0 : -1;
      if (!old.has(key)) draw(card);
      return card;
    }));
    if (!isEditing()) return;
    const rest = Object.keys(WIDGETS).filter(key => !chosen.some(([used]) => used === key));
    shelf.replaceChildren(h("div", h("b", "Drag a card to move it"), h("small", rest.length ? "Or add one:" : "Every widget is on Home already.")),
      h("div.chips", rest.map(key => h("button.chip", { onclick: () => {
        setLook({ widgets: [...look.widgets, [key, 1]] });
        grid.lastElementChild.scrollIntoView({ block: "nearest", behavior: pace() ? "smooth" : "instant" });
      } }, icon("plus", "1em"), WIDGETS[key].name))),
      h("div.row", h("span", "Picture"), segments([["none", "Off"], ["small", "Small"], ["medium", "Medium"], ["large", "Large"]], look.hero, value => setLook({ hero: value }, { gently: true }), "Picture on top")));
  }

  /** Pick a card up and carry it; the others make room, and it lands where it was let go. */
  function carry(event, card) {
    event.preventDefault();
    card.focus({ preventScroll: true });
    const frame = body.getBoundingClientRect(), at = { x: event.clientX, y: event.clientY }, box = () => grid.getBoundingClientRect();
    const hold = { x: at.x - box().left - card.offsetLeft, y: at.y - box().top - card.offsetTop };
    const end = body.scrollHeight - body.clientHeight;  // the carried card must not make the page longer
    let over = null, moving = 0;
    card.setPointerCapture(event.pointerId);
    card.classList.add("carried");
    const step = () => {
      moving = requestAnimationFrame(step);
      const edge = 70, pull = at.y < frame.top + edge ? at.y - frame.top - edge : at.y > frame.bottom - edge ? at.y - frame.bottom + edge : 0;
      if (pull) body.scrollTop = Math.min(end, body.scrollTop + pull / 5);
      const { left, top } = box(), x = at.x - left, y = at.y - top;
      const under = [...grid.children].find(el => x > el.offsetLeft && x < el.offsetLeft + el.offsetWidth && y > el.offsetTop && y < el.offsetTop + el.offsetHeight);
      if (under !== over) {  // once per card you come over, by where cards belong and not where they are on their way to
        over = under;
        if (under && under !== card) {
          const cards = [...grid.children], after = cards.indexOf(under) > cards.indexOf(card);
          glide(grid, () => grid.moveBefore(card, after ? under.nextSibling : under));
          card.gliding?.cancel();
        }
      }
      card.style.translate = `${x - hold.x - card.offsetLeft}px ${y - hold.y - card.offsetTop}px`;
    };
    step();
    card.onpointermove = move => { at.x = move.clientX; at.y = move.clientY; };
    card.onpointerup = card.onpointercancel = () => {
      cancelAnimationFrame(moving);
      card.onpointermove = card.onpointerup = card.onpointercancel = null;
      const from = card.style.translate;
      card.style.translate = "";
      card.animate([{ translate: from }, { translate: "0 0" }], { duration: 300 * pace(), easing: EASE }).finished.finally(() => card.classList.remove("carried"));
      save(() => {});
    };
  }
  function editing(on) {
    body.classList.toggle("editing", on);
    edit.className = on ? "btn main" : "btn quiet";
    edit.replaceChildren(icon(on ? "check" : "edit"), h("b", on ? "Done" : "Edit"));
    if (state.look) arrange();
  }
  editing(false);
  addEventListener("edit-home", () => editing(true));
  body.onkeydown = event => { if (event.key === "Escape" && isEditing()) { editing(false); edit.focus(); } };

  // -- the hello ------------------------------------------------------------------------------------------------
  onPage("home", "look pictures minute greeting alarms can talk", () => {
    const { heading, line: phrase } = state.greeting ?? {}, date = new Date(), alarm = state.alarms?.next;
    hello.textContent = look.hello || heading || "";
    line.textContent = phrase || "";
    now.replaceChildren(bigTime(minuteNow()), h("span", h("b", words(date, { weekday: "long", day: "numeric", month: "long" })),
      h("small", icon("alarm", "1.15em"), alarm ? `${clock(alarm.minute)}, ${away(alarm.next)}` : "No alarm set")));
    const picture = pickPicture(look.heroPicture);
    hero.className = `hero ${look.hero}${picture ? "" : " empty"}`;
    if (picture && art.getAttribute("src") !== pictureUrl(picture)) art.src = pictureUrl(picture);
    art.style.objectPosition = `50% ${look.heroSpot}%`;
    askForm.hidden = !look.heroAsk;
    talk.hidden = !state.can?.talk;
    talk.disabled = !!state.talk;
  });
  onPage("home", "plans look", () => {
    const left = (state.plans?.[today()] ?? []).filter(entry => shown(entry) && (entry.allDay || entry.end > minuteNow())), notes = left.filter(entry => entry.reminder).length, plans = left.length - notes;
    sub.textContent = left.length ? `${[plans && `${plans} ${plans === 1 ? "plan" : "plans"}`, notes && `${notes} ${notes === 1 ? "reminder" : "reminders"}`].filter(Boolean).join(", ")} left today` : "Nothing left today";
  });
  onPage("home", "look", arrange);
  onPage("home", [...new Set(Object.values(WIDGETS).flatMap(kind => kind.needs.split(" ")))].join(" "), changed => {
    for (const card of grid.children) if (WIDGETS[card.dataset.key].needs.split(" ").some(name => changed.has(name))) draw(card);
  });
  on("minute", () => { if (state.day !== today()) put({ day: today() }); });
  const beat = () => { if (state.page === "home" && !document.hidden) for (const card of grid.children) card.beat?.(); };
  setInterval(beat, 1000);
  return { title: h("h1", "Home"), sub, tools: [edit], body, shown: beat };
}
