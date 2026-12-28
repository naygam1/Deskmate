// How the window looks: every choice, the ready-made themes, and putting them on the page.
import { design, h, on, put, state, tell } from "./kit.js";

const reduced = matchMedia("(prefers-reduced-motion: reduce)");
export const DEFAULTS = {
  mode: "light", accent: "#106553", tint: "#b9dfcf", tintAmount: 50,
  back: "plain", picture: "", blur: 24, veil: 45, glass: 10, shadow: 20, lines: true,
  font: "Segoe UI Variable", size: 15, weight: "normal", round: 14, room: "normal", change: "fade", motion: reduced.matches ? "off" : "smooth",
  side: "left", sideStyle: "full", sideWidth: 232, sideFloat: true, sideFace: true, sideNext: true, sideChibi: true, counts: true,
  pages: ["home", "chat", "calendar", "notes", "characters", "pictures"], hidden: [],
  buttons: "windows", top: false, opacity: 100, start: "home",
  hero: "medium", heroPicture: "", heroSpot: 28, heroAsk: true, hello: "", framePicture: "",
  widgets: [["today", 1], ["alarm", 1], ["reminders", 1], ["month", 1], ["quick", 2], ["focus", 1], ["memories", 1]],
  bubble: "soft", mine: "", hers: "", bubbleRound: 14, chatSize: 15, chatWidth: 760, faces: true, times: true, chatSide: true, chatPicture: "", enterSends: true,
  weekStart: 1, clock24: !Intl.DateTimeFormat(undefined, { hour: "numeric" }).resolvedOptions().hour12, view: "week", hourHeight: 52, weekends: true, dayStart: 8, solidEvents: false, calendarSide: true, hideKinds: [],
  gallery: "medium",
  colors: { Personal: "#d9668b", Class: "#3b82f0", Work: "#9a6bdc", Gym: "#34b36a", Other: "#e6982e" },
  petSize: 170, petOpacity: 100, petStay: 25, saved: [],
};

// Each theme sets the colours and the background; everything else stays as you had it.
export const THEMES = Object.fromEntries(design.themes);
export const ACCENTS = design.accents;

export let look = { ...DEFAULTS };
const night = matchMedia("(prefers-color-scheme: dark)"), narrow = matchMedia("(width < 980px)"), root = document.documentElement;
const has = name => state.pictures?.some(picture => picture.name === name);
export const pictureUrl = name => `https://pictures.example/${encodeURIComponent(name)}`;
export const isDark = () => look.mode === "dark" || look.mode === "auto" && night.matches;

/** A chosen picture, or another when it is gone, or "". */
export const pickPicture = (chosen, ...usual) => [chosen, ...usual].find(name => name && has(name)) ?? "";

let saving = 0, fade = null;
export function setLook(changes, { gently = false } = {}) {
  const change = () => { Object.assign(look, changes); wear(); put({ look }); };
  fade?.skipTransition();
  if (gently && !reduced.matches && look.motion !== "off" && document.visibilityState === "visible") {
    root.classList.add("changing");  // the whole window fades from the old look to the new one
    const mine = fade = document.startViewTransition(change);
    mine.ready.catch(() => {});  // the next one came first: nothing to complain about
    mine.finished.finally(() => fade === mine && root.classList.remove("changing"));
  } else change();
  clearTimeout(saving);
  saving = setTimeout(() => tell("look", { look }), 350);
}

/** The look saved on this PC, on top of what is usual. */
export function startLook(saved) {
  look = { ...structuredClone(DEFAULTS), ...saved, colors: { ...DEFAULTS.colors, ...saved.colors } };
  wear();
  return look;
}

function wear() {
  const motion = reduced.matches ? "off" : look.motion;
  const pace = { off: 0, quick: 0.6, smooth: 1, bouncy: 1.15 }[motion], picture = look.back === "picture" && pickPicture(look.picture);
  Object.assign(root.dataset, {
    mode: isDark() ? "dark" : "light", back: look.back === "picture" && !picture ? "glow" : look.back, side: look.side, rail: narrow.matches ? "slim" : look.sideStyle,
    float: look.sideFloat, buttons: look.buttons, bubble: look.bubble, motion, pages: look.change, lines: look.lines, events: look.solidEvents ? "solid" : "soft",
    sideFace: look.sideFace, sideNext: look.sideNext, sideChibi: look.sideChibi,
  });
  for (const [name, value] of Object.entries({
    pick: look.accent, tint: look.tint, "tint-share": `${look.tintAmount}%`, glass: 1 - look.glass / 100 * (picture ? 0.75 * Math.min(1, look.blur / 14) : 0.75), shade: look.shadow / 50,
    blur: `${look.blur}px`, veil: `${look.veil}%`, font: `"${look.font}"`, size: `${look.size}px`, pace,
    weight: { light: 350, normal: 400, strong: 500 }[look.weight], round: `${look.round}px`, room: { tight: 0.76, normal: 1, roomy: 1.24 }[look.room],
    side: `${look.sideWidth}px`, "bubble-round": `${look.bubbleRound}px`, "chat-size": `${look.chatSize}px`, "chat-width": `${look.chatWidth}px`,
    mine: look.mine || "var(--accent)", hers: look.hers || "var(--card-plain)", hour: `${look.hourHeight}px`,
    "back-picture": picture ? `url("${pictureUrl(picture)}")` : "none",
    ...Object.fromEntries(Object.entries(look.colors).map(([name, color]) => [`event-${name}`, color])),
  })) root.style.setProperty(`--${name}`, value);
  requestAnimationFrame(tellColors);
}

/** What is drawn outside the page (menus, the words on the desktop) wears the same colours. */
let told = "";
const ink = h("i", { hidden: true }), brush = new OffscreenCanvas(1, 1).getContext("2d", { willReadFrequently: true });
function tellColors() {
  if (!ink.isConnected) document.body.append(ink);
  const real = (...layers) => {  // the colour you see when these are laid over each other
    for (const layer of layers) {
      ink.style.color = `var(--${layer})`;
      brush.fillStyle = getComputedStyle(ink).color;
      brush.fillRect(0, 0, 1, 1);
    }
    return "#" + [...brush.getImageData(0, 0, 1, 1).data.slice(0, 3)].map(part => part.toString(16).padStart(2, "0")).join("");
  };
  const colors = { page: real("page"), card: real("card-plain"), ink: real("ink"), soft: real("ink-soft"), line: real("card-plain", "line"),
                   accent: real("accent"), onAccent: real("on-accent"), dark: isDark() };
  if (JSON.stringify(colors) !== told) tell("colors", colors);
  told = JSON.stringify(colors);
}

reduced.addEventListener("change", wear);
narrow.addEventListener("change", wear);
night.addEventListener("change", () => look.mode === "auto" && setLook({}, { gently: true }));
on("pictures", () => state.look && wear());
