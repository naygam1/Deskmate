// Talking out loud: the button in the sidebar, and the view while you talk.
import { $, EASE, enter, h, icon, me, on, pace, state, tell, toast } from "./kit.js";
import { look, pickPicture, pictureUrl } from "./look.js";

const STATES = { starting: "One second…", listening: "Listening", hearing: "I hear you", thinking: "Thinking…", speaking: "Talking", muted: "Muted" };

/** Long words leave at the front: while you speak, the newest ones count. */
const tail = text => text.length > 120 ? `…${text.slice(-115).replace(/^\S*/, "")}` : text;

/** "Control my PC", under it. The bar at its feet takes over from there, and the window goes away. */
export function reins() {
  const says = h("span"), button = h("button.reins", { title: "Ctrl+Alt+C", onclick: () => tell("control") }, icon("pointer", "1.15rem"), says);
  on("control can", () => {
    button.hidden = !state.can?.hands;
    button.ariaPressed = String(!!state.control);
    says.textContent = state.control ? "Leave control mode" : "Control my PC";
  });
  return button;
}

/** The button in the sidebar. While you talk it shows how it is going, and brings the view back. */
export function pill() {
  let wanted = false, was = null, back = null;

  // -- the view over the window ----------------------------------------------------------------------------
  const photo = h("img", { alt: "" }), air = h("canvas.air", { width: 96, height: 72 }), rings = [1, 2, 3].map(n => h("i.tide", { style: { "--n": n } }));
  const ground = h("div.ground", air), stage = h("div.stage", rings, h("i.spin"), photo);
  const mood = h("p.state", { role: "status" }), you = h("p.you"), her = h("p.her"), note = h("p.note.bad", { role: "status" });
  const press = (glyph, text, act, more = "") => h(`button.call${more}`, { onclick: act }, h("i", icon(glyph, "1.5rem")), h("span", text));
  const mute = press("mic", "Mute", () => tell("talkMute", { on: !state.talk.muted }), ".mute"), middle = press("stop", "Interrupt", null, ".middle");
  const end = press("end", "End", () => tell("talkStop"), ".end");
  const corner = h("button.btn.quiet.corner", { title: "Esc", onclick: () => hide() }, icon("panel"), "Keep talking in the corner");
  const others = [mood, h("div.words", you, her, note), h("div.dock", { onpointerdown: event => event.preventDefault() }, mute, middle, end), corner];  // the view keeps the space bar
  const view = h("section", { id: "talk", role: "dialog", "aria-label": `Talking with ${me}`, tabindex: -1, hidden: true }, ground, stage, others);
  document.body.append(view);

  /** The picture flies between the button and the middle of the window. */
  const small = () => {
    const a = face.getBoundingClientRect(), b = stage.getBoundingClientRect();
    return { transform: `translate(${a.x + a.width / 2 - b.x - b.width / 2}px, ${a.y + a.height / 2 - b.y - b.height / 2}px) scale(${a.width / b.width})` };
  };
  function show() {
    if (!view.hidden) return;
    $("[popover=auto]:popover-open")?.hidePopover();  // a menu would stay on top
    back = document.activeElement;
    view.hidden = false;
    $("#app").inert = true;
    view.focus();
    if (!pace()) return;
    ground.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 260 * pace(), easing: "ease-out" });
    stage.animate([small(), { transform: "none" }], { duration: 560 * pace(), easing: "linear(0, .3 10%, .72 23%, .97 36%, 1.03 47%, 1.02 60%, 1)" });
    others.forEach((el, n) => enter(el, 120 + 50 * n));
  }
  async function hide() {
    if (view.hidden || view.inert) return;
    view.inert = true;
    $("#app").inert = false;
    if (pace()) {
      const to = { duration: 280 * pace(), easing: EASE, fill: "forwards" }, gone = { opacity: 0 };
      const all = [stage.animate([{ transform: "none" }, { opacity: 1, offset: .7 }, { ...small(), opacity: 0 }], to), ...[ground, ...others].map(el => el.animate([gone], { ...to, easing: "ease-in", duration: 200 * pace() }))];
      await all[0].finished;
      view.hidden = true;
      for (const one of all) one.cancel();
    }
    view.hidden = true;
    view.inert = false;
    back?.focus({ focusVisible: false });
  }
  addEventListener("keydown", event => {
    if (view.hidden || event.ctrlKey || event.altKey || event.target.closest?.("dialog")) return;
    if (event.key === "Escape") hide();
    else if (event.key === " " && !event.target.closest("button")) (middle.disabled ? mute : middle).click();
    else return;
    event.preventDefault();
  });

  // -- the button in the sidebar -----------------------------------------------------------------------------
  const face = h("i.disc", icon("wave", "1.25rem"), h("span.level", [.5, .85, 1, .7, .45].map(share => h("b", { style: { "--share": share } }))));
  const says = h("span"), open = h("button.open", { onclick: () => {
    if (state.talk) return show();
    wanted = true;
    tell(state.can?.talk ? "talk" : "dictate");  // no speech model here: Windows' own voice typing
  } }, face, says);
  const box = h("div.pill", open, h("button.round", { title: "End", "aria-label": "End the conversation", onclick: () => tell("talkStop") }, icon("end")));

  // -- how it is going -----------------------------------------------------------------------------------------
  photo.onload = () => {  // its colours fill the room: blurred once and small, so that it costs nothing while you talk
    const brush = air.getContext("2d"), wide = photo.naturalWidth;
    brush.clearRect(0, 0, 96, 72);
    brush.filter = "blur(9px) saturate(1.8)";
    brush.drawImage(photo, 0, photo.naturalHeight * .05, wide, wide * .75, 0, 0, 96, 72);
  };
  on("look pictures art", () => {
    const name = pickPicture(look.chatPicture);
    photo.src = name ? pictureUrl(name) : state.art?.figure ?? "";
    photo.classList.toggle("cutout", !name);
  });
  on("talk", () => {
    const now = state.talk, word = now ? STATES[now.state] : `Talk to ${me}`;
    box.classList.toggle("live", !!now);
    box.dataset.state = view.dataset.state = now?.state ?? "";
    says.textContent = word;
    open.title = now ? "Back to the conversation" : "Ctrl+Alt+V";
    if (!now) {
      if (was?.note) toast(was.note, "bad");
      hide();
    } else {
      mood.textContent = word;
      note.textContent = now.note;
      you.textContent = now.state === "hearing" ? tail(now.heard) : now.heard;
      hers(now);
      const talking = now.state === "hearing", [glyph, text, act] = talking ? ["send", "Send now", "talkSend"] : ["stop", "Interrupt", "talkInterrupt"];
      if (middle.value !== act) {
        middle.value = act;
        middle.replaceChildren(h("i", icon(glyph, "1.5rem")), h("span", text));
      }
      middle.onclick = () => tell(act);
      middle.disabled = !talking && !["thinking", "speaking"].includes(now.state);
      mute.ariaPressed = String(now.muted);
      mute.lastChild.textContent = now.muted ? "Unmute" : "Mute";
      if (!was && (wanted || document.hasFocus())) show();
      wanted = false;
    }
    was = now;
  });

  /** The words light up one after the other, about as fast as they are said. */
  function hers({ says, time, heard, state: mode }) {
    const text = says || (heard || mode !== "listening" ? "" : "I'm listening. Say “bye” to hang up.");
    if (her.dataset.text === text) return;
    const more = her.dataset.text && text.startsWith(her.dataset.text), words = text.split(/(?<=\s)/);
    her.dataset.text = text;
    her.classList.toggle("long", text.length > 110);
    her.classList.toggle("idle", !says);
    her.replaceChildren(...words.map((word, n) => h("span", { style: { "animation-delay": `${(n / words.length * time).toFixed(2)}s` } }, word)));
    if (text && !more && !view.hidden) enter(her);
  }

  on("talkLevel", () => {
    const level = document.documentElement.dataset.motion === "off" ? 0 : state.talkLevel;
    face.style.setProperty("--level", level);
    if (!view.hidden) rings.forEach((ring, n) => setTimeout(() => { ring.style.scale = 1 + level * [.09, .17, .27][n]; }, n * 70));  // it spreads like a wave
  });
  return box;
}
