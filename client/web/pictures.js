// Pictures of yours, for the background and the pages. One opens from its place in the gallery, and goes back into it.
import { $, call, EASE, empty, failed, h, icon, keepFocus, mount, on, pace, rows, segments, sheet, state, sure, tell, toast } from "./kit.js";
import { look, pictureUrl, setLook } from "./look.js";

const called = ({ name }) => name.replace(/\.\w+$/, "").replaceAll("_", " ");

export function pictures() {
  const { body, grid } = mount("pictures"), count = h("small"), bar = h("div.actions"), stage = h("div.easel", { onpointerdown: swipe });
  const sizes = segments([["small", "Small"], ["medium", "Medium"], ["large", "Large"]], look.gallery, value => setLook({ gallery: value }, { gently: true }), "Picture size");
  let box = null, open = "";  // the big view, and the name of the picture in it
  const tile = () => grid.querySelector(`[data-name="${CSS.escape(open)}"]`), at = () => state.pictures.findIndex(({ name }) => name === open);

  /** Between its place in the gallery and the middle of the window. */
  function fly(image, back) {
    const now = getComputedStyle(image).transform;  // closed before it was here: it turns round where it is
    for (const flight of image.getAnimations()) flight.finish();
    const small = tile()?.getBoundingClientRect(), big = image.getBoundingClientRect();
    if (!small || !pace()) return;
    const there = { transform: `translate(${small.x + small.width / 2 - big.x - big.width / 2}px, ${small.y + small.height / 2 - big.y - big.height / 2}px) scale(${small.width / big.width})` }, here = { transform: back ? now : "none" };
    return image.animate(back ? [here, there] : [there, here], { duration: (back ? 280 : 380) * pace(), easing: EASE, fill: back ? "forwards" : "none" }).finished;
  }
  function show(n, by = 0) {
    const all = state.pictures, picture = all[(n + all.length) % all.length], old = $("img:last-child", stage), time = 260 * pace();
    tile()?.classList.remove("away");
    open = picture.name;
    tile().classList.add("away");  // it is up here now
    tile().scrollIntoView({ block: "nearest" });
    const image = h("img", { src: pictureUrl(open), alt: called(picture), draggable: false, style: { "--ratio": picture.wide / picture.high, "--wide": `${picture.wide}px` } });
    stage.append(image);
    if (old) {
      old.animate([{ transform: `translateX(${by * -9}rem)`, opacity: 0 }], { duration: time, easing: EASE, fill: "forwards" }).finished.then(() => old.remove());
      image.animate([{ transform: `translateX(${by * 9}rem)`, opacity: 0 }, { transform: "none" }], { duration: time, easing: EASE });
    } else fly(image);
    count.textContent = `${at() + 1} of ${all.length}`;
    actions();
    for (const next of [1, -1]) new Image().src = pictureUrl(all.at((at() + next) % all.length).name);
  }
  /** What a picture can be used for. What it is used for already is lit, and a click takes it back. */
  function actions() {
    const name = open, chip = (sign, text, used, act, done) => h("button.chip", { "aria-pressed": String(used), onclick: () => { act(!used); if (!used) toast(done); } }, icon(sign, "1.1em"), text);
    keepFocus(bar, () => bar.replaceChildren(
      chip("home", "Top of Home", look.hero !== "none" && look.heroPicture === name, on => setLook(on ? { heroPicture: name, hero: look.hero === "none" ? "medium" : look.hero } : { heroPicture: "" }), "Home has a new picture."),
      chip("chat", "Beside the chat", look.chatSide && look.chatPicture === name, on => setLook(on ? { chatPicture: name, chatSide: true } : { chatPicture: "" }), "It's beside the chat now."),
      chip("palette", "Background", look.back === "picture" && look.picture === name, on => setLook(on ? { back: "picture", picture: name } : { back: "glow" }, { gently: true }), "That's the background now."),
      h("button.chip.bad", { onclick: async () => {
        if (await sure("Remove this picture?", "It goes from this gallery. The file you added it from stays.", "Remove")) { await close(); call("removePicture", { name }).catch(failed); }
      } }, icon("trash", "1.1em"), "Remove")));
  }
  function view(name) {
    const step = by => h("button.round", { className: `round ${by < 0 ? "back" : "forth"}`, "aria-label": by < 0 ? "Earlier" : "Later", onclick: () => show(at() + by, by) }, icon(by < 0 ? "left" : "right"));
    stage.replaceChildren();
    const mine = box = sheet("sheet.viewer", stage, step(-1), step(1), h("div.under", bar, count), h("button.round.close", { "aria-label": "Close", onclick: close }, icon("close")));
    box.ariaLabel = "Picture";
    box.addEventListener("cancel", event => { event.preventDefault(); close(); });
    box.addEventListener("close", () => { if (box === mine) box = null; tile()?.classList.remove("away"); });
    box.onkeydown = event => { const by = { ArrowLeft: -1, ArrowRight: 1 }[event.key]; if (by) { event.preventDefault(); show(at() + by, by); } };
    open = name;
    show(at());
  }
  async function close() {
    const mine = box;
    if (!mine || mine.matches(".going")) return;
    mine.classList.add("going");
    await fly($("img:last-child", stage), true);
    mine.close();
    tile()?.classList.remove("away");  // now, not when the closing is told: what is hidden can't have the focus
    tile()?.focus({ preventScroll: true });
  }
  /** Drag it aside for the next one. A click beside it closes. */
  function swipe(event) {
    const image = $("img:last-child", stage), x = event.clientX;
    let by = 0;
    if (event.button) return;
    stage.setPointerCapture(event.pointerId);
    stage.onpointermove = e => { by = e.clientX - x; image.style.transform = `translateX(${by}px)`; };
    stage.onpointerup = stage.onpointercancel = () => {
      stage.onpointermove = stage.onpointerup = stage.onpointercancel = null;
      if (Math.abs(by) > 70 && state.pictures.length > 1) return show(at() - Math.sign(by), -Math.sign(by));
      image.animate([{ transform: image.style.transform || "none" }, { transform: "none" }], { duration: 260 * pace(), easing: EASE });
      image.style.transform = "";
      if (Math.abs(by) < 5 && event.target === stage) close();
    };
  }

  const add = () => call("addPictures").then(count => count && toast(count === 1 ? "Added it." : `Added ${count}.`), failed), adder = spec => h(spec, { onclick: add }, icon("plus"), h("span", "Add pictures"));
  on("pictures", () => {
    rows(grid, state.pictures.map(({ name, wide, high }) => ({ id: name, name, ratio: wide / high })), item => {
      const el = h("button", { "aria-label": `Open ${called(item)}`, style: { "--ratio": item.ratio }, onclick: () => view(item.name) }, h("img", { src: pictureUrl(item.name), alt: "", loading: "lazy", decoding: "async" }));
      el.dataset.name = item.name;
      return el;
    }, () => empty("image", "Add pictures for the background, for the top of Home, or beside the chat.", adder("button.btn.main")));
    if (box && at() < 0) { box.close(); return; }  // it is gone
    if (box) { tile().classList.add("away"); count.textContent = `${at() + 1} of ${state.pictures.length}`; actions(); }
  });
  on("look", () => { grid.dataset.size = look.gallery; if (box) actions(); });
  return { title: h("h1", "Pictures"), tools: [sizes, adder("button.btn.main")], body, shown: () => tell("pictures") };
}
