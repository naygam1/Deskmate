// Two cards that lead you through it step by step: your Google calendars, and your phone.
import { badge, call, failed, h, icon, me, sheet, tell, toast } from "./kit.js";

const steps = (...all) => h("ol.steps", all.map(kids => h("li", h("div", kids))));
const closing = box => h("div.actions", h("button.btn", { onclick: () => box().close() }, "Close"));

/** Your Google calendars: how to link one, and those you have. */
export async function googleCalendars() {
  const list = h("div.linked"), note = h("p.note.bad", { role: "alert" });
  const show = all => list.replaceChildren(...all.map(one => h("p", icon("check"), h("span", one.name, one.trouble && h("small", one.trouble)),
    h("button.btn", { "aria-label": `Remove ${one.name}`, onclick: () => call("unlinkGoogle", { id: one.id }).then(show, failed) }, "Remove"))));
  const address = h("input", { placeholder: "https://calendar.google.com/calendar/ical/…/basic.ics", "aria-label": "Secret address", spellcheck: false, autocomplete: "off" });
  const add = h("button.btn.main", "Link it"), form = h("form", { onsubmit: async event => {
    event.preventDefault();
    add.disabled = true;
    note.textContent = "";
    try {
      show(await call("linkGoogle", { url: address.value }));
      address.value = "";
      toast("Linked. Your Google events are in the calendar.");
    } catch (error) { note.textContent = error.message; }
    add.disabled = false;
  } }, address, add);
  const box = sheet("sheet.guide.float", h("h2", "Link Google Calendar"), h("p", `Your Google events show up here and in the phone app, and ${me} knows about them.`), list, steps(
    [h("button.btn.soft", { onclick: () => tell("openGoogle") }, "Open Google Calendar’s settings"), h("small", "In your browser. Sign in there if it asks.")],
    ["On the left, under ", h("b", "Settings for my calendars"), ", click your calendar’s name, then ", h("b", "Integrate calendar"), "."],
    ["Find ", h("b", "Secret address in iCal format"), ", the last one there, and press the copy button beside it.", h("small", "Work and school accounts often don’t have it.")],
    ["Paste it here:", form, note]),
    h("small", "Whoever has this link can read your calendar, so don’t pass it on. It stays on this PC. Events are changed in Google Calendar, and news from there takes some minutes."), closing(() => box));
  call("google").then(show, failed);
}

/** Your phone: a code to scan with it, and when it got through. */
export function pairPhone() {
  let code = "";
  const scan = h("div.scan", { role: "status" });
  const box = sheet("sheet.guide.float", h("h2", "Pair a phone"), h("div.scanning", steps(
    ["Put your phone on the same Wi-Fi as this PC."],
    ["Open its camera, point it at the code, and tap the link that shows up."],
    ["The page that opens gets you the app. After that, tap ", h("b", "Connect"), " there."]), scan),
    h("small", "For Android. If Windows asks about the firewall, allow it. The code works once."), closing(() => box));
  const fresh = async () => {
    code = "";
    scan.replaceChildren(h("p", "Making a code…"));
    try {
      const made = await call("pair");
      scan.replaceChildren(h("img", { src: made.picture, alt: "A code to scan with your phone" }), h("small", "Or type this in the phone’s browser:"), h("code", made.link.slice("http://".length, -made.code.length), h("wbr"), made.code));
      code = made.code;
      dispatchEvent(new Event("settings-again"));  // the phone app is on now
    } catch (error) { scan.replaceChildren(h("p.note.bad", error.message)); }
  };
  const watch = setInterval(async () => {
    const state = code && await call("paired", { code }).catch(() => "");
    if (state === "over") fresh();
    if (state !== "done" || !box.open) return;
    clearInterval(watch);
    box.replaceChildren(h("h2", badge("check", "green"), "Your phone is connected"), h("p", `${me} is on your phone now, as long as this PC is on.`), closing(() => box));
  }, 1500);
  box.addEventListener("close", () => clearInterval(watch));
  fresh();
}
