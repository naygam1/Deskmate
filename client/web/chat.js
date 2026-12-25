// Chat: the conversation in the middle, the character beside it.
import { $, badge, call, clock, day, EASE, go, h, hear, icon, me, menu, mount, on, onPage, pace, put, state, sure, tell, toast, today, words } from "./kit.js";
import { look, pickPicture, pictureUrl, setLook } from "./look.js";
import { quick } from "./home.js";

const STARTERS = [
  ["calendar", "What's on today?", "I'll read you your day", () => tell("brief")],
  ["sparkle", "What can you do?", "Quite a lot", () => tell("help"), "violet"],
  ["bell", "Remind me to stretch", "In 30 minutes", () => tell("send", { text: "Remind me to stretch in 30 minutes" }), "amber"],
  ["heart", "How was your day?", "Just talk", () => tell("send", { text: "How was your day?" }), "bad"],
];
const minutes = text => { const [hour, minute] = text.slice(-5).split(":").map(Number); return hour * 60 + minute; };
const time = text => /\d\d:\d\d$/.test(text) ? clock(minutes(text)) : text;  // in your clock
const date = item => item.old ? "" : item.day ?? "";  // what the server kept has no date
const dayName = text => !text ? "Earlier" : text === today() ? "Today" : text === today(-1) ? "Yesterday" : words(day(text), { weekday: "long", day: "numeric", month: "long" });

let live = null;  // shows one message, once the page is drawn
hear("say", item => {
  const known = state.chat.findLastIndex(old => old.id === item.id);
  if (known < 0) state.chat.push(item); else state.chat[known] = item;
  if (state.chat.length > 200) state.chat.shift();
  live?.(item);
  if (item.who === "mate" && !item.old) put({ heard: { ...item, news: known < 0 } });
});

export function chat() {
  const { body, list, room, blank, suggestions, composer, text, press, mic, shelf, more, jump, portrait, choose, mood, talk } = mount("chat");
  const sub = h("p.sub"), rows = new Map(), shown = () => state.page === "chat" && !document.hidden;
  let stuck = true, arriving = false, tall = 0, below = 0, glide = null;  // see "staying at the end"
  const face = () => h("img.face", { src: state.art?.face || "", alt: "" });

  suggestions.append(...STARTERS.map(([name, title, line, act, tone]) => h("button.tile", { onclick: act }, badge(name, tone), h("span", h("b", title), h("small", line)))));

  // -- one message ------------------------------------------------------------------------------------
  let at = null, back = 0;  // the message with the small tools: under the pointer, or reached with the keys
  const copy = h("button.round", { title: "Copy", onclick: () => navigator.clipboard.writeText(at.item.text).then(() => {
    copy.replaceChildren(icon("check", "1.05em"));
    clearTimeout(back);
    back = setTimeout(() => copy.replaceChildren(icon("copy", "1.05em")), 1400);
  }) }, icon("copy", "1.05em"));
  const tools = h("div.tools", copy, h("button.round", { title: "Say it again", onclick: () => call("sayAgain", { text: at.item.text }) }, icon("voice", "1.05em")));
  function reach(el) {
    if (!el || el === at) return;
    if (at) at.tabIndex = -1;
    at = el;
    el.tabIndex = 0;
    $(".said", el).append(tools);
  }
  list.onpointerover = list.onfocus = event => reach(event.target.closest?.(".message"));
  list.addEventListener("focusin", event => reach(event.target.closest(".message")));
  list.onkeydown = event => {
    const all = [...list.querySelectorAll(".message")], now = all.indexOf(event.target);
    const next = now < 0 ? null : { ArrowUp: all[now - 1], ArrowDown: all[now + 1], Home: all[0], End: all.at(-1) }[event.key];
    if (next) { event.preventDefault(); next.focus(); }
  };

  const row = item => item.who === "note" ? h("p.note", { className: `note${item.error ? " bad" : ""}` }, item.text)
    : h(`div.message.${item.who}`, { tabIndex: -1 }, item.who === "mate" && face(),
      h("div.said", item.label && h("small.label", item.label.replace(/^[^·]+ · /, "")),
        item.picture && h("img.photo", { src: item.picture, alt: "The photo you sent", onload: () => { arriving = true; } }),
        h("div.bubble"), item.when && h("small.when", { title: item.when }, time(item.when))));

  /** The words fade in where they belong, and the bubble opens to its new size. */
  function fill(el, item) {
    const old = el.item;
    el.item = item;
    if (item.who === "note" || old && old.text === item.text && old.typing === item.typing && old.error === item.error) return;
    const bubble = $(".bubble", el), said = item.text.trim(), had = old?.text.trim() ?? "", writing = !!old && item.who === "mate" && !item.error && shown();
    const wide = writing && bubble.offsetWidth, tall = writing && bubble.offsetHeight;
    el.classList.toggle("bad", item.error);
    el.classList.toggle("thinking", item.typing);
    el.classList.toggle("writing", !!state.busy && item.who === "mate");
    if (item.typing) bubble.replaceChildren(h("span.dots", { role: "img", "aria-label": `${me} is thinking` }, h("i"), h("i"), h("i")));
    else if (writing && had && said.startsWith(had)) said !== had && bubble.append(h("span.new", said.slice(had.length)));
    else bubble.replaceChildren(writing && said ? h("span.new", said) : said || "…");
    if (!writing) return;
    const grown = size => [`${Math.max(0, size)}px`, "0px"];
    bubble.animate({ "--cut-x": grown(bubble.offsetWidth - wide), "--cut-y": grown(bubble.offsetHeight - tall) }, { duration: 260 * pace(), easing: EASE, composite: "add" });
  }
  list.onanimationend = ({ target }) => {  // a word that has faded in is plain text again
    if (!target.classList.contains("new")) return;
    const bubble = target.parentElement;
    target.replaceWith(...target.childNodes);
    bubble.normalize();
  };

  function show(item, fresh) {
    let el = rows.get(item.id);
    if (!el) {
      const before = list.lastElementChild?.item, sameDay = before && date(before) === date(item);
      el = row(item);
      if (!sameDay) list.append(h("p.daymark", { "data-day": date(item) }, dayName(date(item))));
      el.classList.toggle("more", !!sameDay && before.who === item.who && !item.label && !(minutes(item.when ?? "") - minutes(before.when ?? "") > 9));  // the same person goes on
      el.classList.toggle("fresh", fresh);
      rows.set(item.id, el);
      list.append(el);
      if (item.who === "you" && fresh) stuck = true;
      jump.classList.toggle("news", fresh && !stuck);
      jump.lastElementChild.textContent = fresh && !stuck ? "New message" : "Latest";
    }
    fill(el, item);
    arriving ||= fresh;
  }
  function tidy() {  // what is no longer said is taken away
    const left = new Set(state.chat.map(item => item.id));
    for (const [id, el] of rows) if (!left.has(id)) { if (el === at) at = null; el.remove(); rows.delete(id); }
    if (!rows.size) list.replaceChildren();
    blank.hidden = rows.size > 0;
    if (!at?.matches(":hover, :focus, :focus-within")) reach([...rows.values()].findLast(el => el.item.who !== "note"));
  }
  const news = new Map();
  live = item => {  // words can come faster than pictures: drawn once a frame
    if (!news.size) requestAnimationFrame(() => {
      const all = [...news.values()];
      news.clear();
      for (const one of all) if (state.chat.some(({ id }) => id === one.id)) show(one, true);
      tidy();
    });
    news.set(item.id, item);
  };
  on("chat", () => {
    for (const item of state.chat) show(item, false);
    tidy();
  });
  on("day", () => { for (const el of list.querySelectorAll(".daymark")) el.textContent = dayName(el.dataset.day); });

  // -- staying at the end: what is there glides up by as much as what came --------------------------------
  const end = () => Math.max(0, list.offsetTop + tall + parseFloat(getComputedStyle(room).paddingBottom) - room.clientHeight);  // scrollHeight would count the glide
  const watch = new ResizeObserver(() => {
    const grown = list.offsetHeight - tall, raised = below ? composer.offsetHeight - below : 0, up = Math.max(0, arriving ? grown : 0) + Math.max(0, raised);
    tall += grown;
    below = composer.offsetHeight;
    composer.parentElement.style.setProperty("--below", `${below}px`);
    arriving = false;
    if (!stuck) return;
    room.scrollTop = end();
    if (!up || !shown()) return;
    const from = up + new DOMMatrix(getComputedStyle(list).transform).m42;  // it may still be on its way
    glide?.cancel();
    glide = list.animate([{ transform: `translateY(${from}px)` }, { transform: "none" }], { duration: 280 * pace(), easing: EASE });
  });
  for (const el of [list, composer, room]) watch.observe(el, { box: "border-box" });
  room.onscroll = () => {
    if (list.offsetHeight === tall) stuck = end() - room.scrollTop < 48;  // else words have just come, and the watch sees to them
    jump.hidden = stuck || !rows.size;
  };
  jump.onclick = () => { stuck = true; room.scrollTo({ top: end(), behavior: pace() ? "smooth" : "instant" }); text.focus({ preventScroll: true }); };

  // -- the message box ---------------------------------------------------------------------------------
  let photo = "", before = "";
  press.append(icon("send"), icon("stop"), icon("wave"), icon("mic"));
  const speak = () => tell(state.can?.talk ? "talk" : "dictate");
  press.onclick = () => ({ send, stop: () => tell("stopReply"), talk: speak, type: speak })[press.dataset.is]();
  mic.onclick = () => tell("dictate");
  more.onclick = () => menu(more, [
    ...quick().map(([name, title, , act]) => ({ icon: name, text: title, act })), null,
    { icon: "trash", text: "Forget this chat", act: forget, bad: true }
  ], "over");

  function ready() {
    const writing = !!(text.value.trim() || photo), is = state.busy ? "stop" : writing ? "send" : state.can?.talk ? "talk" : "type";
    press.dataset.is = is;
    press.title = press.ariaLabel = { stop: "Stop", send: "Send", talk: `Talk to ${me}`, type: "Voice typing" }[is];
    press.disabled = is === "talk" && !!state.talk;
  }
  async function send() {
    const message = text.value.trim(), picture = photo;
    if (state.busy || !message && !picture) return;
    text.value = "";
    attach("");
    const sent = await (picture ? call("askPhoto", { text: message, picture }) : call("send", { text: message })).catch(error => { toast(error.message, "bad"); });
    if (sent) before = message;
    else { text.value = message; attach(picture); }
  }
  function attach(picture) {
    photo = picture;
    shelf.replaceChildren(...picture ? [h("div.photo", h("img", { src: picture, alt: "Photo to ask about" }), h("button.round", { "aria-label": "Remove photo", onclick: () => attach("") }, icon("close", "1em")))] : []);
    text.placeholder = picture ? "What would you like to know about it?" : `Message ${me}…`;
    ready();
  }
  async function takeFile(file) {  // pasted or dropped: made smaller here, so it travels quickly
    if (!state.can?.look) return toast("Photo questions need the AI model on this PC. Run Start again to download it.", "bad");
    const bitmap = await createImageBitmap(file).catch(() => null);
    if (!bitmap) return toast("I can't open that picture.", "bad");
    const scale = Math.min(1, 1280 / Math.max(bitmap.width, bitmap.height));
    const canvas = h("canvas", { width: Math.round(bitmap.width * scale), height: Math.round(bitmap.height * scale) });
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    attach(canvas.toDataURL("image/jpeg", 0.88));
    go("chat");
    text.focus();
  }
  const picked = async () => { const picture = await call("pickPhoto"); if (picture) { attach(picture); text.focus(); } };
  const picture = items => [...items ?? []].find(item => item.type.startsWith("image/"));

  text.oninput = ready;
  text.onkeydown = event => {
    if (event.key === "Enter" && !event.isComposing && (look.enterSends ? !event.shiftKey : event.ctrlKey)) { event.preventDefault(); send(); }
    if (event.key === "ArrowUp" && !text.value && before) { event.preventDefault(); text.value = before; ready(); }
  };
  addEventListener("paste", event => { const file = picture(event.clipboardData?.files); if (file) { event.preventDefault(); takeFile(file); } });
  addEventListener("dragover", event => event.preventDefault());
  addEventListener("drop", event => { event.preventDefault(); const file = picture(event.dataTransfer?.files); if (file) takeFile(file); });
  addEventListener("pick-photo", picked);
  hear("photo", picked);
  hear("write", () => text.focus());
  on("busy can talk", () => {
    ready();
    sub.textContent = state.busy ? "Thinking…" : "";
    list.ariaBusy = String(!!state.busy);  // a screen reader waits for the whole reply
    if (!state.busy) $(".writing", list)?.classList.remove("writing");
    talk.hidden = mic.hidden = !state.can?.talk;  // without the hearing files the big button is the voice typing
    talk.disabled = !!state.talk;
  });

  // -- the side with the picture ---------------------------------------------------------------------------
  choose.onclick = () => go("characters");
  talk.onclick = () => tell("talk");
  async function forget() {
    if (await sure("Forget this chat?", `${me} forgets what you both said here. Memories and reminders are kept.`, "Forget")) tell("forgetChat");
  }
  const peek = h("button.round.peek", { title: `Show or hide ${me}`, onclick: () => setLook({ chatSide: !look.chatSide }, { gently: true }) }, icon("panel"));

  onPage("chat", "look pictures art mood", () => {
    const name = pickPicture(look.chatPicture);
    portrait.src = name ? pictureUrl(name) : state.art?.figure ?? "";
    portrait.classList.toggle("cutout", !name);
    $(".figure", blank).src = state.art?.figure ?? "";
    for (const img of list.querySelectorAll("img.face")) img.src = state.art?.face ?? "";
    mood.textContent = state.mood || "Right here";
    body.classList.toggle("wide", !look.chatSide);
    peek.ariaPressed = String(look.chatSide);
    list.classList.toggle("faceless", !look.faces);
    list.classList.toggle("timeless", !look.times);
  });

  return { title: h("h1", "Chat"), sub, tools: [peek], body, shown: () => { if (stuck) room.scrollTop = end(); text.focus({ preventScroll: true }); } };
}
