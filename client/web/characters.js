// Characters: who lives on the desktop. Pick one, change one, or make your own.
import { call, empty, failed, h, icon, mount, on, rows, select, sheet, slider, state, sure, tell, toast, toggle } from "./kit.js";

/** Recordings as the one sound a voice is learned from: one channel, 24000 steps a second, 16 bits, a minute at most, in base64. */
async function heard(files) {
  const parts = [];
  for (const file of files) {
    if (file.size > 60e6) throw Error(`${file.name} is very long. Cut out the half minute you need, and use that.`);
    const sound = await new OfflineAudioContext(1, 1, 24000).decodeAudioData(await file.arrayBuffer()).catch(() => { throw Error(`I couldn't read ${file.name}. Try an MP3, M4A or WAV file.`); });
    const channels = Array.from({ length: sound.numberOfChannels }, (_, n) => sound.getChannelData(n));
    parts.push(Int16Array.from({ length: Math.min(sound.length, 60 * 24000 / files.length) }, (_, i) => Math.max(-1, Math.min(1, channels.reduce((sum, one) => sum + one[i], 0) / channels.length)) * 32767));
  }
  return new Promise(resolve => { const reader = new FileReader(); reader.onload = () => resolve(reader.result.split(",")[1]); reader.readAsDataURL(new Blob(parts)); });
}

/** The form for a new character, or to change one. One that came with the program is copied: that is `like`, for its pictures. */
function edit(old) {
  const own = !!old?.own, one = { name: "", about: "", talks: "", lines: [], voice: state.voices?.[0]?.[0] ?? "", pitch: 1, pace: 1, ...old };
  const note = h("p.note", { role: "status" }), save = h("button.btn.main", { type: "submit" }, own ? "Save" : "Save and choose");
  const say = (text, bad = false) => { note.textContent = text; note.classList.toggle("bad", bad); };
  let file = "", cut = true, learned = false;
  const shown = h("img", { alt: "", src: old?.face || false, hidden: !old?.face });
  const picture = h("button.photo", { type: "button", title: "Choose a picture", onclick: async () => {
    const found = await call("pickFace").catch(error => say(error.message, true));
    if (!found) return;
    file = found.file;
    shown.src = found.shown;
    shown.hidden = cutting.hidden = false;
  } }, shown, h("span", icon("image"), "Choose a picture"));
  const cutting = h("div.row", { hidden: true }, h("span", "Cut out the background", h("small", "So it stands free on the desktop")), toggle(cut, now => { cut = now; }, "Cut out the background"));
  const words = (key, name, hint, tall, placeholder) => h("label.field", h("span", name), h("textarea", { rows: tall, maxLength: 2000, placeholder, value: [one[key]].flat().join("\n"),
    oninput: event => { one[key] = key === "lines" ? event.target.value.split("\n") : event.target.value; } }), h("small", hint));
  const name = h("input.big", { value: one.name, maxLength: 24, placeholder: "Name", "aria-label": "Name", oninput: event => { one.name = event.target.value; } });
  const pace = { min: .7, max: 1.5, step: .05, unit: "×" }, listen = () => call("tryVoice", { key: old?.key, name: one.name, voice: one.voice, pitch: one.pitch, pace: one.pace, learned }).catch(error => say(error.message, true));
  const OWN = ["own", "The voice from your recording"], tune = h("div.when", h("div.field", h("span", "Pitch"), slider(pace, one.pitch, value => { one.pitch = value; }, "Pitch")), h("div.field", h("span", "Speed"), slider(pace, one.pace, value => { one.pace = value; }, "Speed")));
  const use = value => { one.voice = value; tune.hidden = value === "own"; listen(); };  // a learned voice is as high and as fast as it was in the recording
  const pick = state.voices?.length > 0 && select([...(old?.learned ? [OWN] : []), ...state.voices], one.voice, use, "Voice");
  tune.hidden = one.voice === "own";
  const recording = h("input", { type: "file", accept: "audio/*,video/*", multiple: true, hidden: true, onchange: async () => {
    learn.disabled = save.disabled = true;
    say("Learning the voice. That takes a few seconds.");
    try {
      await call("learnVoice", { sound: await heard([...recording.files]) });
      learned = true;
      if (pick.options[0].value !== "own") pick.prepend(h("option", { value: "own" }, OWN[1]));
      pick.value = "own";
      use("own");
      say("");
    } catch (error) { say(error.message, true); }
    recording.value = "";
    learn.disabled = save.disabled = false;
  } }), learn = h("button.btn", { type: "button", onclick: () => recording.click() }, icon("mic", "1.1em"), "Learn a voice from a recording");
  const box = sheet("sheet.editor.character.float", h("form", { noValidate: true, onsubmit: async event => {
    event.preventDefault();
    save.disabled = true;
    say(file && cut ? "Cutting it out. That takes a few seconds." : "");
    try {
      const key = await call("saveCharacter", { key: own ? old.key : "", like: old?.key ?? "", character: one, file, cut, learned: learned && one.voice === "own" });
      if (!own) tell("pickCharacter", { key });
      box.close();
      toast("Saved.");
    } catch (error) { say(error.message, true); }
    save.disabled = false;
  } }, h("h2", own ? `Change ${old.name}` : old ? `Your own ${old.name}` : "New character"), h("div.who", picture, h("div", name, old && !own && h("small", "This one came with the program, so your changes become a copy."), cutting)),
  words("about", "Who is it?", "Where it comes from, what it loves, how it sees you.", 4, "A tired old wizard who moved into this computer and is curious about everything modern."),
  words("talks", "How does it talk?", "A few words are enough.", 2, "Slowly and warmly, with dry jokes."),
  words("lines", "Things it would say", "One on each line. These shape it more than anything else.", 4, "Ah, another tab. My, you do collect them.\nSit, sit. Tell me about your day."),
  pick && h("div.field", h("span", "Voice"), h("div.pair", pick, h("button.btn", { type: "button", onclick: listen }, icon("play", "1.1em"), "Listen")), recording, learn,
    h("small", "10 to 30 seconds of one person talking, clearly and without music. Use your own voice, or ask the person first.")),
  pick && tune,
  h("div.actions", own && h("button.btn.quiet.bad", { type: "button", onclick: async () => {
    if (await sure(`Delete ${old.name}?`, "The picture and everything you wrote about it will be gone for good.")) { box.close(); call("removeCharacter", { key: old.key }).catch(failed); }
  } }, "Delete"), note, h("button.btn", { type: "button", onclick: () => box.close() }, "Cancel"), save)));
  if (!old) name.focus();
}

export function characters() {
  const { body, grid } = mount("characters");
  on("characters", () => rows(grid, state.characters.map(one => ({ id: one.key, ...one })), one => {
    const el = h("article.card", { "aria-label": one.name }, h("button.face", { title: one.chosen ? "Change it" : `Choose ${one.name}`, onclick: () => one.chosen ? edit(one) : call("pickCharacter", { key: one.key }).catch(failed) },
      one.face ? h("img", { src: one.face, alt: "" }) : icon("user", "4rem")), h("h2", one.name), h("p", one.about),
    h("div.actions", h("button.btn", { onclick: () => edit(one) }, "Change"), h("button.btn.main", { disabled: one.chosen, onclick: () => call("pickCharacter", { key: one.key }).catch(failed) }, one.chosen ? "On your desktop" : "Choose")));
    el.classList.toggle("chosen", one.chosen);
    return el;
  }, () => empty("user", "Nobody here yet.")));
  return { title: h("h1", "Characters"), tools: [h("button.btn.main", { onclick: () => edit() }, icon("plus"), h("span", "New character"))], body, shown: () => tell("characters") };
}
