"""Her hands, on a pretend PC: no real window, mouse, keyboard or model."""

import threading
import time
from io import BytesIO
from types import SimpleNamespace as Fake

import pytest
from PIL import Image

from client.app import ELSEWHERE
from client.hands import AGAIN, BACK, DID, DONE, DOUBT, PARTS, STILL, TURNED, WORKED, ROAMS, STOPPED, STRAY, Hands, Job, Reach, Stopped, Thing, View, _Missed, alike, double_escape, finished, named, next_step, pick, read, shaped
from client.meant import MEND, Meant, heard_of, judge
from client.mouse import Mouse


ALT, ENTER = ("key", (0x12,)), ("key", (0x0D,))
LOFI, CHESS = "https://www.youtube.com/results?search_query=lofi", "https://www.chess.com/play/computer"


class Pc:
    """One window that changes as it is used."""

    def __init__(self, title="YouTube - Chrome", program="chrome.exe", things=(("edit", "Search"), ("button", "Go"), ("button", "Delete account"))):
        self.rows, self.program, self.log = [(7, title)], program, []
        self.items = [Thing(i, *t) for i, t in enumerate(things, 1)]
        self.front = True

    # client.windows.Windows
    def windows(self): return self.rows
    def app_of(self, handle): return self.program
    def focus(self, handle): return self.front
    def folder(self, name): return {"downloads": "C:\\Users\\me\\Downloads"}.get(name)
    def show(self, handle, how): self.log.append((how, handle))
    def close_window(self, handle): self.log.append(("close", handle))
    def browse(self, url): self.log.append(("browse", url)); self.rows = [(7, url.split("//")[1].removeprefix("www.").split(".")[0] + " - Chrome")]
    def launch(self, target): self.log.append(("launch", target))
    def type_text(self, handle, text, go_on=lambda: True): self.log.append(("keys", text)); return True

    # Reach
    def things(self, window): return list(self.items)
    def press(self, thing, only_pick=False): self.log.append(("pick" if only_pick else "press", thing.name))
    def type(self, thing, text, keys=False):
        if keys:
            return False
        self.log.append(("type", thing.name, text)); thing.value = text; return True
    def spot(self, thing): return (100 * thing.n, 50)
    def owns(self, window, x, y): return True
    def scroll(self, window, down): self.log.append(("scroll", down)); return True
    def close(self): pass


class Desk:
    """A pretend mouse. He moves it himself in her `yours`-th little rest."""

    def __init__(self, log, yours=None): self.at, self.log, self.rests, self.yours = (0, 0), log, 0, yours
    def where(self): return self.at
    def move(self, x, y): self.at = (x, y)
    def sleep(self, seconds):
        self.rests += 1
        if self.rests == self.yours:
            self.at = (self.at[0] + 40, self.at[1])
    def button(self, which, down): self.log.append(("click", *self.at)) if down else None


def hands(pc, *answers, idle=lambda: 99.0, app=None, patience=2.0, desk=None, front=lambda: None, see=None, parts="", still="YES"):
    """`answers` are the model's, one a step, and after them the task is done. `see` gives the pictures of a window. `parts`: how it splits an order for several programs, `still`: whether the next part makes sense after the last."""
    answers, said = list(answers), {"say": [], "ask": [], "note": [], "model": []}

    def model(rules, text, shape="", think=0, picture=None):
        if rules == DONE:  # the short question before each new look
            return "NO"
        if rules == PARTS:
            said["parts"] = text
            return parts
        if rules == STILL:
            said["still"] = text
            return still
        said["model"].append((text, bool(think), picture))
        return answers.pop(0) if answers else 'done "ok"'

    h = Hands(model, pc, pc, lambda codes, ext: pc.log.append(("key", codes)), lambda name: app, note=said["note"].append, say=said["say"].append,
              question=said["ask"].append, current=lambda: 7, idle=idle, pause=lambda s: None, patience=patience,
              mouse=desk and Mouse(desk, sleep=desk.sleep), drive=lambda: True, front=front, see=see)
    h.said = said
    return h


class Clock:
    """Time that passes only while she rests. `touched`: when he last used mouse or keyboard."""

    def __init__(self, monkeypatch):
        self.now, self.touched = 1000.0, 0.0
        monkeypatch.setattr("client.hands.time", Fake(monotonic=lambda: self.now, sleep=self.rest))
    def rest(self, seconds): self.now += seconds
    def idle(self): return self.now - self.touched


def click(x, y, what="the cat"):
    """How the model says it: y first, both in thousandths."""
    return f'click {{"point": [{y}, {x}], "label": "{what}"}}'


def shot(*corner):
    """A window that always looks the same, with its top left corner there."""
    return lambda window: (Image.new("RGB", (800, 600)), corner)


def until(check):
    end = time.monotonic() + 3
    while not check() and time.monotonic() < end:
        time.sleep(0.005)
    assert check()


def ran(h, message):
    assert h.handle(message).startswith("On it")
    until(lambda: h.said["say"])
    return h.said["say"][0]


@pytest.mark.parametrize("answer,want", [
    ("press #3", ("press", 3, "")), ('type #2 "a "b" c"', ("type", 2, 'a "b" c')), ("`key enter`", ("key", 0, "enter")), ("scroll down", ("scroll", 0, "down")),
    ('done "All set."', ("done", 0, "All set.")), ("press #1\npress #2", ("press", 1, "")), ('type #7 "lofi" key enter', ("type", 7, "lofi")), ("Done searching, now the mix.\npress #4", ("press", 4, "")),
    ("wait", ("wait", 0, "")), ('[{"point": [250, 500], "label": "the cat"}]', ("click", 0, "the cat")), ("click [250, 500]", None), ("chess", ("chess", 0, "")),
    ("press Go", None), ("type #2", None), ("key win", None), ("key alt_tab", None), ("key copy", ("key", 0, "copy")), ('open "Discord" press #1', ("open", 0, "Discord")), ("open Discord", None), ("", None)])
def test_only_her_commands_are_understood(answer, want):
    step = read(answer)
    assert (step and (step.kind, step.n, step.text)) == want


def test_she_waits_goes_on_and_takes_a_change():
    pc = Pc(); h = hands(pc); go, said, log = threading.Event(), h.said["say"], []
    h.pause = lambda seconds: None
    h._ask = lambda rules, text, **how: (go.wait(5), log.append(text), 'done "ok"' if h._job.done else "press #2")[2]
    assert not h.left and h.told("on") == "There's nothing to go on with." and not h.change("play jazz")
    h.begin("check go"); until(lambda: h.working)
    assert "continue" in h.told("wait")
    go.set(); until(lambda: not h.working)
    assert not pc.log and not said and h.left.task == "check go"  # she said it when he told her
    assert h.told("on").startswith("On it"); until(lambda: said)
    assert pc.log == [("press", "Go")] and said == ["ok"] and not h.left

    go.clear(); h.begin("press go"); until(lambda: h.working)
    assert h.change("press go twice", same=True) and h.change("press go three times", same=True)
    go.set(); until(lambda: not h.working)
    assert "Task: press go three times" in log[-1] and h._job.task == "press go three times"


def test_a_new_order_right_after_stop_only_waits_for_the_end_of_her_thought():
    pc = Pc(); h = hands(pc); go = threading.Event()
    h._ask = lambda rules, text, **how: (go.wait(5), 'done "ok"' if h._job.done else "press #2")[1]
    h.begin("press search", "", True); until(lambda: h.working); h.told("stop")
    assert h.begin("press go") == "On it."; go.set(); until(lambda: not h.working)
    assert pc.log == [("press", "Go")] and len(h.said["say"]) == 1
    go.clear(); h.begin("press go"); until(lambda: h.working); h.stop(); h.begin("press go"); h.stop()  # the second stop is for both
    go.set(); until(lambda: not h.working); assert len(pc.log) == 1


def test_a_short_order_in_the_middle_of_a_long_job_leaves_that_to_go_on_with():
    pc = Pc(); h = hands(pc); go = threading.Event()
    h._ask = lambda rules, text, **how: (go.wait(5), 'done "ok"' if h._job.done else "press #2")[1]
    h.begin("do the quiz", "", True); until(lambda: h.working)
    assert h.change("press go"); go.set(); until(lambda: not h.working)
    assert "Say continue" in h.said["say"][0] and h.left.task == "do the quiz" and h.left.long


def test_a_short_order_may_press_the_same_button_again_on_the_next_page():
    pc = Pc("Setup", "setup.exe", things=[("button", "Next"), ("button", "Cancel")])  # only its text is another one
    h = hands(pc, *["press #1"] * 3, desk=Desk(pc.log), see=lambda window: (Image.new("RGB", (80, 60), (len(pc.log) * 80,) * 3), (0, 0)))
    h.begin("go through the setup"); until(lambda: h.said["say"]); assert len(pc.log) == 3 and h.said["say"] == ["ok"]


def test_she_keeps_still_while_he_speaks():
    pc = Pc(); h = hands(pc, "press #2", "press #2"); h.hold(30)
    h.begin("press go"); time.sleep(.15)
    assert h.working and not pc.log
    h.hold(); until(lambda: not h.working)
    assert pc.log == [("press", "Go")]


def test_a_change_takes_back_her_question():
    pc = Pc(); h = hands(pc, "press #3", "press #2")
    h.begin("press the third one"); until(lambda: h.waiting)
    assert h.change("press go"); until(lambda: not h.working)
    assert pc.log == [("press", "Go")]


@pytest.mark.parametrize("heard,thought,app", [("Open Discord and tell Kevin hi.", "https://www.youtube.com/results?search_query=hi", "discord"), ("Open YouTube and play lofi.", LOFI, LOFI), ("Open Discord and tell Kevin hi.", "https://discord.com", "discord"), ("Open the first one and like it.", "", "")])
def test_the_program_he_names_comes_first(monkeypatch, heard, thought, app):
    monkeypatch.setattr("client.hands.meant.judge", lambda *a, **more: Meant("do", heard, thought))
    assert hands(Pc("Kevin - Discord", "Discord.exe")).meaning(heard).app == app


@pytest.mark.parametrize("task,role,name,asks", [
    ("click the third one", "button", "Delete account", True), ("delete the third one", "button", "Delete", False), ("clean up my mail", "link", "Delete all of these mails now", False),
    ("open the chat", "button", "Send", True), ("tell Kevin hi", "button", "Send", False), ("write to Kevin but don't send it yet", "button", "Send", True), ("write a new email to Anna", "button", "Send", True), ("email Anna that I'm late", "button", "Send", False),
    ("write an email to Anna and send it", "button", "Send", False), ("write Kevin that I'm late", "button", "Send", False), ("do this quiz", "button", "Submit answer", False),
    ("close it", "button", "Don't save", True), ("close it without saving", "button", "Don't save", False), ("tidy up", "button", "Empty Recycle Bin", True), ("open the bin", "listitem", "Recycle Bin", False),
    ("buy this skin", "button", "Buy now", True), ("go on", "button", "Confirm and pay", True), ("show me the app", "button", "Uninstall", True), ("get rid of the app", "button", "Uninstall", False),
    ("open it", "link", "View post", False), ("open the game", "button", "Call of Duty", False), ("play someone like you", "link", "Send Me an Angel (Official Video)", False),
    ("open the video", "button", "Like this video along with 12K others", False), ("open the video", "button", "Share", False), ("open the server", "button", "Join", False), ("go on", "button", "Allow", False)])
def test_she_asks_only_before_what_cannot_be_undone_and_he_did_not_say(task, role, name, asks):
    pc = Pc(things=[(role, name)]); h = hands(pc, "press #1"); h.begin(task, "chrome"); until(lambda: h.waiting or h.said["say"])
    assert bool(h.waiting) == asks and bool(pc.log) != asks; h.stop()


@pytest.mark.parametrize("title,task,name", [
    ("The Bank Job (2008) - YouTube - Chrome", "play the bank job", "The Bank Job - official trailer"), ("bank holidays - Google Search - Chrome", "find the bank holidays", "Bank holidays in 2027 at a glance"), ("My Bank - Chrome", "play the bank job", "The Bank Job - official trailer"),
    ("Sign in - YouTube - Chrome", "play something", "Some video or other"), ("YouTube - Chrome", "play something", "PayPal")])
def test_what_he_watches_may_be_called_anything(title, task, name):
    pc = Pc(title, things=[("link", name)]); h = hands(pc, "press #1"); ran(h, f"in chrome, {task}"); assert pc.log == [("press", name)] and not h.said["ask"]


def test_what_he_said_is_judged_by_what_is_open_and_what_she_did(monkeypatch):
    pc = Pc(); h = hands(pc); seen = []
    monkeypatch.setattr("client.hands.meant.judge", lambda ask, heard, **more: (seen.append(more), Meant("chat"))[1])
    h.meaning("Skip this.", "Okay.")
    assert (seen[-1]["front"], seen[-1]["said"], seen[-1]["job"], seen[-1]["busy"]) == (pc.windows()[0][1], "Okay.", "", False)
    h._job, h._ended = Job("play lofi", "youtube", window=7), time.monotonic()
    h.meaning("The second one.")
    assert (seen[-1]["job"], seen[-1]["place"]) == ("play lofi", "youtube")
    h.current = lambda: 8  # he looks at something else by now
    h.meaning("The second one.")
    assert seen[-1]["job"] == ""


def test_a_number_that_is_not_there_is_never_used():
    things, answers, how = [Thing(1, "button", "Go"), Thing(2, "edit", "Name")], ["press #9", "press #1"], []
    assert next_step(lambda r, t, **more: (how.append(more), answers.pop(0))[1], "x", "w", things, [], think=True).n == 1
    # her thoughts led nowhere, so she is asked again without them, and then only for what is there
    assert "think" in how[0] and {'thing ::= "1" | "2"', 'field ::= "2"'} <= set(how[1]["shape"].splitlines()) and "type" not in shaped(things[:1])
    with pytest.raises(Stopped):
        next_step(lambda r, t, **more: "press #9", "x", "w", things, [])


@pytest.mark.parametrize("answer", ["press #0", 'type #1 "x"', click(500, 250), "chess"])
def test_what_she_cannot_do_here_is_never_done(answer):  # no such thing, no field, no mouse, no board
    with pytest.raises(Stopped):
        next_step(lambda *a, **how: answer, "x", "w", [Thing(1, "button", "Go"), Thing(2, "edit", "Name")], [])


def test_a_crowded_window_keeps_fields_and_what_the_task_names():
    things = [Thing(i, "link", f"row {i}") for i in range(1, 200)] + [Thing(200, "button", "Night light"), Thing(201, "edit", "Find")]
    seen = [t.n for t in pick(things, "turn on night light")]
    assert len(seen) == 70 and {200, 201} <= set(seen) and seen == sorted(seen)


@pytest.mark.parametrize("task,step,title,done", [
    ("Open the mail from the dentist.", "press Dentist Your appointment is on Monday", "Outlook", True), ("open the mail from the dentist and answer it", "press Dentist Your appointment is on Monday", "Outlook", False),
    ("Open Outlook and open the mail from the dentist, please.", "press Dentist Your appointment is on Monday", "Outlook", True), ("open the mail from the dentist", "press Anna Photos", "Outlook", False),
    ("open the games on the desktop", "press Desktop", "Desktop", False), ("click the first video", "press Cat compilation", "YouTube", True), ("click next three times", "press Next", "x", False),
    ("find lofi, then open the first result", "press Someone's mix", "lofi - YouTube", True), ("open the menu and click settings", "press Menu", "x", False), ("open MrBeast and click the first video", "press MrBeast", "MrBeast - YouTube", False), ("find lofi, then open the first result", "press Filters", "YouTube", False), ("show me the sound options", "press Sound", "Settings", True), ("delete the mail from the dentist", "press Dentist Your appointment is on Monday", "Outlook", False)])
def test_what_he_only_wants_to_see_is_done_once_she_pressed_it(task, step, title, done):
    asked = []; assert finished(lambda *a, **k: asked.append(1) or "NO", task, title, [Thing(1, "button", "Reply")], [step]) == done and not (done and asked)


def test_searching_for_a_place_is_not_being_there():
    steps = ['type "sound" into Find a setting', "key enter", "press System"]; yes = lambda *a, **k: "YES"
    assert not finished(yes, "show me the sound options", "Settings", [], steps) and finished(yes, "show me the sound options", "Settings", [], [*steps, "press Sound"])


@pytest.mark.parametrize("second,opened", [("press #2", []), ("press #1", ["essay.docx"])])
def test_a_file_that_is_called_something_else_gets_a_second_thought(second, opened):
    pc = Pc("Documents - File Explorer", "explorer.exe", [("listitem", "essay.docx"), ("treeitem", "Downloads")]); h = hands(pc, "press #1", second)
    ran(h, "in file explorer, open my homework"); assert [x[1] for x in pc.log if x[1] == "essay.docx"] == opened and "Nothing here is called homework" in h.said["model"][1][0] and h.said["model"][1][1]
    pc = Pc("Documents - File Explorer", "explorer.exe", [("listitem", "essay.docx")]); h = hands(pc, "press #1"); ran(h, "in file explorer, open the essay"); assert not any("Nothing here" in m[0] for m in h.said["model"])


def test_done_is_not_believed_when_it_does_not_look_like_it():
    pc = Pc(); h = hands(pc, "press #2", 'done "click go"', "press #1"); assert ran(h, "in chrome, check go") == "ok" and pc.log == [("press", "Go"), ("press", "Search")]
    assert [DOUBT in text for text, *_ in h.said["model"]] == [False, False, True, False]  # once, and then she knows best


def test_searching_needs_no_question():
    pc = Pc(); h = hands(pc, 'type #1 "lofi"')
    assert ran(h, "Nova, search lofi on youtube please") == "ok"
    assert pc.log == [("type", "Search", "lofi"), ("key", (0x0D,))] and not h.said["ask"] and not h.working
    assert [(text.rsplit("\n", 1)[1][:4], DOUBT in text, thought) for text, thought, _ in h.said["model"]] == [("Next", False, False), ("If t", False, False), ("If t", True, True)]


@pytest.mark.parametrize("message,app,task", [
    ("search lofi on youtube", "youtube", "search lofi"), ("search lofi on youtube and play the mix", "youtube", "search lofi and play the mix"),
    ("play the mix on youtube then turn on subtitles", "youtube", "play the mix then turn on subtitles"), ("open youtube, look up jazz", "youtube", "look up jazz"),
    ("open youtube and look up salt and pepper", "youtube", "look up salt and pepper"), ("on youtube search for lofi", "youtube", "search for lofi"),
    ("on chrome ask Kevin if he wants to play tonight", "chrome", "ask Kevin if he wants to play tonight"),
    ("use my mouse to search cats in chrome", "chrome", "search cats"), ("take my mouse and click go", None, "click go"),
    ("can you search cats in chrome please", "chrome", "search cats"), ("click on Subscriptions", None, "click on Subscriptions")])
def test_what_he_asked_for_and_where(message, app, task):
    h = hands(Pc(), app=None); met = []; h._work = lambda job: met.append((job.app, job.task))
    assert h.handle(message).startswith("On it"); until(lambda: met); assert met == [(app, task)]


def test_a_page_that_shows_up_only_when_asked_again():
    pc = Pc(); page, looks = pc.items, []
    def things(window):
        looks.append(1)
        return page[1:2] if len(looks) < 3 else list(page)  # at first only the browser's own button
    pc.things = things
    ran(hands(pc, "press #2", 'type #1 "lofi"'), "search lofi on youtube")  # her first thought was about half a page, so it isn't done
    assert pc.log == [("type", "Search", "lofi"), ENTER]


def test_nothing_much_changed():
    page = [Thing(i, "link", f"video {i}") for i in range(30)]; clock = [Thing(1, "button", "0:01"), Thing(2, "button", "Pause")]
    assert alike(page, [*page[2:], Thing(31, "link", "new")][:29]) is False and alike(page, page[2:]) and alike(clock, [Thing(1, "button", "0:02"), clock[1]])
    assert not alike(clock, [*clock, Thing(3, "button", "Play")]) and not alike(page, page[:12])


@pytest.mark.parametrize("title,program,message", [
    ("Homework - Microsoft\u200b Edge", "msedge.exe", "search lofi in edge"), ("Homework - Google Chrome", "chrome.exe", "search lofi on google")])
def test_the_right_browser_window(title, program, message):
    pc = Pc(title, program); ran(hands(pc, 'type #1 "lofi"'), message)
    assert (pc.log[0] == ("browse", "https://google.com")) == ("google" in message)  # never over another page just because it is in Chrome


def test_a_site_that_is_not_open_gets_opened():
    pc = Pc(title="Inbox"); ran(hands(pc, "press #2"), "open youtube and play lofi")
    assert pc.log == [("browse", "https://youtube.com"), ("press", "Go")]


def test_a_web_address_is_opened_and_she_goes_on_there():
    pc = Pc("Inbox - Chrome"); h = hands(pc, "press #2"); h.begin("play lofi", LOFI); until(lambda: h.said["say"])
    assert pc.log == [("browse", LOFI), ("press", "Go")] and f"1. open {LOFI}\n" in h.said["model"][0][0]


@pytest.mark.parametrize("title,program,address,again", [
    ("lofi mix - YouTube - Chrome", "chrome.exe", LOFI, True), ("Inbox - Chrome", "chrome.exe", LOFI, False),
    ("youtube ideas - Notepad", "notepad.exe", LOFI, False), ("Inbox - Chrome", "chrome.exe", "https://x.com/home", False)])
def test_only_a_tab_of_the_same_site_is_used_again(title, program, address, again):
    pc = Pc(title, program); h = hands(pc, desk=Desk(pc.log), front=lambda: 7); h.begin("play jazz", address); until(lambda: h.said["say"])
    assert pc.log == ([("key", (0x11, 0x4C)), ("keys", address), ("key", (0x2E,)), ENTER] if again else [("browse", address)])


@pytest.mark.parametrize("typed", [False, True])
def test_no_key_lands_in_a_window_he_went_to_meanwhile(typed):
    pc = Pc("lofi mix - YouTube - Chrome"); there = [7]; pc.type_text = lambda window, text, go_on: (there.append(9), typed)[1]
    h = hands(pc, desk=Desk(pc.log), front=lambda: there[-1]); h.begin("play jazz", LOFI); until(lambda: h.said["say"])
    assert pc.log == [("key", (0x11, 0x4C)), ("browse", LOFI)]  # in a tab of its own then, and no Enter


def test_what_is_not_on_this_pc_is_looked_up_on_google():
    pc = Pc("Inbox - Chrome"); h = hands(pc); h.begin("play a round", "Chess Titans"); until(lambda: h.said["say"])
    assert pc.log == [("browse", "https://www.google.com/search?q=chess+titans")]


@pytest.mark.parametrize("address,heard,known", [
    (LOFI, "play some lofi", True), ("https://en.wikipedia.org/wiki/Cat", "tell me about cats", True), (CHESS, "play against a bot", True),
    ("https://www.reddit.com", "go to Reddit", True), ("https://www.coca-cola.com", "open the coca cola site", True), ("https://www.bbc.co.uk", "open the BBC", True),
    ("https://www.reddit.com", "open that", False), ("https://youtube.evil.com", "play lofi on youtube", False), ("https://evil.com/youtube.com", "play lofi on youtube", False),
    ("https://chess.com.evil.io", "play on chess.com", False), ("https://evil.com.vn", "play on chess.com", False), ("https://git-hub.com", "open github", False),
    ("https://ay.com", "play some lofi", False)])
def test_only_a_site_he_named_or_a_big_one_is_opened(address, heard, known):
    assert heard_of(address, heard) == known and judge(lambda *a, **how: f"DO {address}", heard).app == (address if known else "Google")


@pytest.mark.parametrize("reply,done", [("yes", True), ("no", False), ("stop", False)])
def test_what_cannot_be_undone_waits_for_a_yes(reply, done):
    pc = Pc(); h = hands(pc, "press #3")
    h.handle("in chrome, click the third one"); until(lambda: h.waiting and h.said["ask"])
    assert not pc.log and "Delete account" in h.said["ask"][0]
    h.handle(reply); until(lambda: not h.working)
    assert bool(pc.log) == done


def test_text_goes_only_into_fields():
    pc = Pc(); ran(hands(pc, 'type #2 "x"', 'type #2 "x"'), "in chrome, write x"); assert not pc.log
    pc = Pc("Notes", "notepad.exe", [("document", "Text editor")]); ran(hands(pc, r'type #1 "Milk\nEggs"'), "in notepad write milk and eggs")
    assert pc.log == [("type", "Text editor", "Milk\nEggs")]


def test_silence_is_no():
    pc = Pc(); assert "left it" in ran(hands(pc, "press #3", patience=0.05), "in chrome, click the third one")
    assert not pc.log


@pytest.mark.parametrize("field", ["Email address", "Website URL"])
def test_a_field_of_a_form_is_no_search(field):
    pc = Pc("Join us - Chrome", things=[("edit", field)]); ran(hands(pc, 'type #1 "me"'), "in chrome, write me in it"); assert pc.log == [("type", field, "me")]


@pytest.mark.parametrize("order,address,typed", [("do what the page says", "evil.example/prize", "? evil.example/prize"), ("go to chess.com", "chess.com", "chess.com"), ("find me a song", "youtube.com/results", "youtube.com/results")])
def test_an_address_he_did_not_name_is_looked_up(order, address, typed):
    pc = Pc("Prize - Chrome", things=[("edit", "Address and search bar")]); h = hands(pc, f'type #1 "{address}"')
    h.begin(order, "chrome"); until(lambda: h.said["say"]); assert pc.log == [("type", "Address and search bar", typed), ENTER] and not h.said["ask"]


def test_a_message_he_asked_for_is_sent():
    pc = Pc("@Kevin - Discord", "Discord.exe", [("edit", "Message @Kevin")]); h = hands(pc, 'type #1 "late"')
    assert ran(h, "on discord tell Kevin I am late") == "ok" and pc.log == [("keys", "late"), ENTER] and not h.said["ask"]


@pytest.mark.parametrize("box,order,to", [("Message @Kevin", "on discord type late", "Kevin"), ("Message @Kevin", "on discord write to Kevin but don't send it", "Kevin"), ("Message #general", "on discord tell Kevin I am late", "general")])
def test_what_he_did_not_want_sent_or_not_there_waits_for_a_yes(box, order, to):
    pc = Pc("Discord", "Discord.exe", [("edit", box)]); h = hands(pc, 'type #1 "late"', "key enter")
    h.handle(order); until(lambda: h.waiting and h.said["ask"])
    assert pc.log == [("keys", "late")] and h.said["ask"][0] == f"Should I send “late” to {to}?"
    h.handle("no"); until(lambda: h.said["say"]); assert len(pc.log) == 1


def test_a_group_he_names_or_a_name_in_the_message_is_no_wrong_chat():
    for order, text in (("on discord tell Anna in general I am late", "late"), ("on discord tell them that Minecraft is down", "Minecraft is down")):
        pc = Pc("Discord", "Discord.exe", [("edit", "Message #general")]); h = hands(pc, f'type #1 "{text}"'); ran(h, order); assert pc.log == [("keys", text), ENTER] and not h.said["ask"]


@pytest.mark.parametrize("answers,lines", [(['type #1 "x"'], ["x"]), (['type #1 "milk"', 'type #1 "eggs"'], ["milk", "eggs"]), (['type #1 "milk"', 'type #1 "milk\\neggs"'], ["milk", "eggs"]), (['type #1 "my essay\\nmilk"'], ["milk"])])
def test_what_he_wrote_himself_stays_and_hers_goes_below_it(answers, lines):
    pc = Pc("Notes", "notepad.exe", [("document", "Text editor", "my essay")]); h = hands(pc, *answers); ran(h, "in notepad write a list")
    assert pc.log == [entry for line in lines for entry in (("key", (0x11, 0x23)), ENTER, ("keys", line))] and not h.said["ask"]


@pytest.mark.parametrize("field,order,asks", [("Text editor", "rewrite it", True), ("Text editor", "write a list", False), ("Search", "search x", False)])
def test_a_text_longer_than_she_can_see_is_not_replaced_unasked(field, order, asks):
    pc = Pc("Notes", "notepad.exe", [("edit" if field == "Search" else "document", field, "essay " * 14)]); h = hands(pc, 'type #1 "x"'); h.begin(order, "notepad"); until(lambda: h.waiting or h.said["say"])
    assert bool(h.waiting) == asks and bool(pc.log) != asks; h.stop()


@pytest.mark.parametrize("title,program", [("My Bank - Chrome", "chrome.exe"), ("Sign in - Google", "chrome.exe"), ("x", "KeePass.exe"), ("x", "powershell.exe"), ("x", "WindowsTerminal.exe"),
    ("VCB Digibank - Chrome", "chrome.exe"), ("Vietcombank", "chrome.exe"), ("Thanh toán | Shopee", "chrome.exe"), ("Ngân hàng số - Brave", "brave.exe"), ("Ví điện tử - Brave", "brave.exe"), ("Thẻ tín dụng - Brave", "brave.exe"), ("Xác minh 2 bước - Brave", "brave.exe"), ("x", "notepad++.exe"), ("x", "powershell_ise.exe"), ("x", "RobloxStudioBeta.exe")])
def test_no_window_or_program_is_off_limits(title, program):
    pc = Pc(title, program); looks = []; h = hands(pc, "press #2", see=looks.append); ran(h, "click go"); assert pc.log == [("press", "Go")] and looks and not h.said["ask"]


@pytest.mark.parametrize("title,program,task,button,asks", [  # a page about money often calls its last button only "Continue"; an AI or a program acts on "Allow" and "Run"
    ("Checkout - Chrome", "chrome.exe", "next step", "Continue", True), ("Vietcombank - Brave", "brave.exe", "tiếp tục đi", "Xác nhận", True), ("Thanh toán | Shopee", "chrome.exe", "đi tiếp", "Đồng ý", True),
    ("Bank robbers - YouTube - Chrome", "chrome.exe", "go on", "Continue", False), ("Checkout - Chrome", "chrome.exe", "go back to the shop", "Continue shopping", False), ("My Bank - Chrome", "chrome.exe", "show my balance", "Accounts", False), ("Shop - Chrome", "chrome.exe", "go on", "Continue", False),
    ("Shopee - Chrome", "chrome.exe", "mua cái này", "Mua ngay", True), ("Tất cả - Google - Chrome", "chrome.exe", "tìm tai nghe", "Mua sắm", False), ("Sign in - Chrome", "chrome.exe", "đăng nhập", "Đăng nhập", False), ("Log in - Chrome", "chrome.exe", "log me in", "Continue with Google", False),
    ("Claude", "claude.exe", "see what Claude is doing", "Allow once", True), ("Claude", "claude.exe", "press allow in Claude", "Allow once", False), ("app.py - Visual Studio Code", "Code.exe", "run my program", "Run Python File", False), ("app.py - Visual Studio Code", "Code.exe", "save it", "Save", False),
    ("Task Manager", "Taskmgr.exe", "look what is running", "End task", True), ("Task Manager", "Taskmgr.exe", "close the game that hangs", "End task", False), ("Cài đặt", "SystemSettings.exe", "xem ứng dụng này", "Gỡ cài đặt", True), ("Cài đặt", "SystemSettings.exe", "gỡ ứng dụng này", "Gỡ cài đặt", False),
    ("Chat - Chrome", "chrome.exe", "đừng gửi, chỉ xem thôi", "Gửi", True), ("PayPal - Chrome", "chrome.exe", "next step", "Send", True), ("Garena - Chrome", "chrome.exe", "xem trang này", "Nạp ngay", True),
    ("Claude", "claude.exe", "let me see what Claude is doing", "Allow once", True), ("Claude", "claude.exe", "let Claude do it", "Allow once", False), ("ChatGPT", "ChatGPT.exe", "xem nó làm tới đâu", "Luôn cho phép", True),
    ("Spotify", "Spotify.exe", "turn off the music", "Shut down", True), ("Zalo", "Zalo.exe", "mở chat với Lan", "Bắt đầu gọi thoại", True), ("Zalo", "Zalo.exe", "gọi cho Lan", "Bắt đầu gọi thoại", False),
    # and these only sound like it
    ("Momo - Zing MP3 - Chrome", "chrome.exe", "chuyển bài", "Tiếp theo", False), ("Ngân hàng câu hỏi Toán 8 - Chrome", "chrome.exe", "làm bài này", "Tiếp theo", False), ("Power bank - Amazon - Chrome", "chrome.exe", "next picture", "Next", False),
    ("Shopee - Chrome", "chrome.exe", "xem lịch sử", "Lịch sử mua hàng", False), ("Spotify", "Spotify.exe", "play the first song", "Call Me Maybe", False)])
def test_she_asks_where_money_moves_or_something_runs_that_he_did_not_ask_for(title, program, task, button, asks):
    pc = Pc(title, program, [("button", button)]); h = hands(pc, "press #1"); h.begin(task); until(lambda: h.waiting or h.said["say"])
    assert bool(h.waiting) == asks and pc.log == [("press", button)] * (not asks); h.stop()


@pytest.mark.parametrize("task,command,asks", [("in PowerShell type npm start", "npm start", False), ("clean up my downloads", "del *.tmp", True), ("go to the games folder and show me what is in it", "cd games", True)])
@pytest.mark.parametrize("program,field", [("powershell.exe", "Text Area"), ("Code.exe", "Terminal 1, powershell")])
def test_a_command_that_is_not_word_for_word_his_waits_for_a_yes(task, command, asks, program, field):
    pc = Pc("x", program, [("document", field, "PS C: rm -rf old")]); h = hands(pc, f'type #1 "{command}\\ndir"', "key enter"); h.begin(task); until(lambda: h.waiting or h.said["say"])
    assert bool(h.waiting) == asks and pc.log == [("type", field, command), ENTER][:2 - asks]  # one line at a time, and what stood there already isn't run first
    h.answer(True); until(lambda: h.said["say"]); assert pc.log == [("type", field, command), ENTER] and len(h.said["ask"]) == asks


@pytest.mark.parametrize("task,command,asks", [
    ("clean up", r"rm -r C:\games\new", True), ("delete temp.txt", "del *", True), ("push it", "git push --force", True),
    (r"run cd C:\games\new", r"cd C:\games\new", False), ("run git status", "git status", False)])
def test_a_folder_in_a_command_is_no_new_line_and_other_signs_are_another_command(task, command, asks):
    pc = Pc("Windows PowerShell", "powershell.exe", [("document", "Text Area")]); h = hands(pc, f'type #1 "{command}"', "key enter"); h.begin(task); until(lambda: h.waiting or h.said["say"])
    assert pc.log == [("type", "Text Area", command), ENTER][:2 - asks] and (command in h.said["ask"][0] if asks else not h.said["ask"]); h.stop()


@pytest.mark.parametrize("title,program,field,task,text,asks", [
    ("Zalo", "Zalo.exe", "Nhập tin nhắn", "bảo Minh đừng gửi ảnh nữa", "đừng gửi ảnh nữa", False), ("@Kevin - Discord", "Discord.exe", "Message @Kevin", "tell Kevin I did not say that", "I did not say that", False),
    ("@Kevin - Discord", "Discord.exe", "Message @Kevin", "write good night but don't send it yet", "good night", True), ("ChatGPT - Chrome", "chrome.exe", "Message ChatGPT", "in ChatGPT explain fractions", "explain fractions", False),
    ("ChatGPT - Chrome", "chrome.exe", "Message ChatGPT", "write a poem in ChatGPT but don't send it yet", "a poem", True), ("Inbox - Gmail - Chrome", "chrome.exe", "To recipients", "write an email to Anna about the trip", "Anna", False)])
def test_a_not_in_his_message_is_not_for_her_and_an_ai_just_gets_it(title, program, field, task, text, asks):
    pc = Pc(title, program, [("edit", field)]); h = hands(pc, f'type #1 "{text}"', "key enter"); h.begin(task); until(lambda: h.waiting or h.said["say"])
    assert bool(h.waiting) == asks and (ENTER in pc.log) != asks; h.stop()


def comes_up(pc, title, program, things):
    """With her first step that window comes up in front."""
    here, there, old = pc.items, [Thing(i, *t) for i, t in enumerate(things, 1)], pc.program
    pc.windows = lambda: [*pc.rows, (8, title)][:1 + bool(pc.log)]
    pc.app_of, pc.things = lambda handle: program if handle == 8 else old, lambda handle: list(there if handle == 8 else here)
    pc.spot = lambda thing: (100 * thing.n, 50 if thing in here else 500)
    return dict(desk=Desk(pc.log), front=lambda: 8 if pc.log else 7)


@pytest.mark.parametrize("title,program,name,new,its", [("new 1 - Notepad++", "notepad++.exe", "Save", "Save As", "notepad++.exe"), ("main.py - Visual Studio Code", "Code.exe", "Save", "Save As", "Code.exe"),
    ("Creations - Roblox - Chrome", "chrome.exe", "Edit in Studio", "Place1 - Roblox Studio", "RobloxStudioBeta.exe")])
def test_a_box_or_a_program_that_her_step_opened_is_where_she_goes_on(title, program, name, new, its):
    pc = Pc(title, program, [("button", name)]); h = hands(pc, "press #1", "press #1", **comes_up(pc, new, its, [("button", "Go on here")]))
    h.begin("save it and go on in Studio"); until(lambda: h.said["say"]); assert pc.log == [("click", 100, 50), ("click", 100, 500)]


def test_a_button_with_the_name_of_the_one_before_is_offered_in_the_box_that_comes_up():  # "Delete" on the photo, then "Delete" in the question about it
    pc = Pc("Photos - Chrome", "chrome.exe", [("button", "Delete", "", (100, 50, 60, 30))]); h = hands(pc, "press #1", "press #2", **comes_up(pc, "Delete?", "chrome.exe", [("button", "Cancel"), ("button", "Delete", "", (200, 500, 60, 30))]))
    h.begin("delete this photo"); until(lambda: h.said["say"]); assert pc.log == [("click", 100, 50), ("click", 200, 500)] and not h.said["ask"]


@pytest.mark.parametrize("name,title,program", [("Notepad++", "new 1 - Notepad++", "notepad++.exe"), ("Command Prompt", "Command Prompt", "cmd.exe"), ("PowerShell", "Administrator: Windows PowerShell", "powershell.exe")])
def test_a_program_that_is_open_is_found_by_the_name_he_gives_it(name, title, program):
    pc = Pc(title, program, [("button", "Go")]); h = hands(pc, "press #1"); h.handle(f"in {name}, press go"); until(lambda: h.said["say"]); assert pc.log == [("press", "Go")]


def test_a_folder_goes_into_the_address_of_explorer_as_it_is():
    pc = Pc("Documents - File Explorer", "explorer.exe", [("edit", "Address bar")]); h = hands(pc, r'type #1 "C:\games\new"'); h.begin("go to my games folder"); until(lambda: h.said["say"])
    assert pc.log[0][-1] == r"C:\games\new" and not h.said["ask"]


def test_a_password_he_types_himself_and_then_she_goes_on():
    pc, reach = Pc("Discord", "Discord.exe"), Reach(); pc.type = reach.type
    reach._process = Fake(poll=lambda: None, kill=lambda: None, stdin=Fake(write=lambda line: None, flush=lambda: None), stdout=Fake(readline=lambda: '{"error": "password"}'))
    h = hands(pc, 'type #1 "hunter2"', "press #2"); h.begin("log me in"); until(lambda: h.said["say"])
    assert "type it in yourself and say continue" in h.said["say"][0] and not pc.log and h.left
    h.told("on"); until(lambda: len(h.said["say"]) > 1); assert pc.log == [("press", "Go")]


def test_a_script_is_odd_only_in_the_address_bar():
    pc = Pc(things=[("edit", "Address and search bar")]); assert "odd" in ran(hands(pc, 'type #1 "javascript:alert(1)"'), "in chrome, search something") and not pc.log
    pc = Pc("Notes", "notepad.exe", [("document", "Text editor")]); assert ran(hands(pc, 'type #1 "Data: 5 apples"'), "in notepad write data 5 apples") == "ok" and pc.log == [("type", "Text editor", "Data: 5 apples")]


@pytest.mark.parametrize("early,came", [(True, []), (False, [("key", (0x11, 0x41)), ("more", False)])])
def test_after_a_stop_no_key_comes_any_more(early, came):
    pc = Pc("Notes", "notepad.exe", [("edit", "Title", "old")]); h = hands(pc, 'type #1 "new title"')
    def type_text(window, text, go_on):
        h.stop(); pc.log.append(("more", go_on())); return False
    pc.type_text, pc.type = type_text, lambda thing, text, keys=False: h.stop() if early else None
    h.handle("in notepad write a new title")
    until(lambda: h.said["say"]); assert h.said["say"] == [STOPPED] and pc.log == came


def test_an_order_right_after_a_stop_is_a_new_job():
    pc = Pc(); h = hands(pc, "press #2"); go = threading.Event(); ask = h._ask
    h._ask = lambda *a, **how: (go.wait(3), ask(*a, **how))[1]
    h.handle("click go"); h.stop(); assert not h.change("click search") and h.stops == 1
    go.set(); until(lambda: h.said["say"]); assert h.said["say"] == [STOPPED] and not pc.log


def test_she_stops_when_told_and_never_types_over_him():
    pc = Pc(); h = hands(pc, "press #3"); h.handle("click it now"); until(lambda: h.waiting); h.stop(); until(lambda: h.said["say"]); assert not pc.log
    pc = Pc(); pc.front = False; assert "front" in ran(hands(pc, 'type #1 "x"'), "in chrome, search x") and pc.log == [ALT]


def test_she_does_not_press_while_he_works_elsewhere(monkeypatch):
    pc, clock = Pc(), Clock(monkeypatch); clock.touched = clock.now; h = hands(pc, "press #2", front=lambda: 9, idle=clock.idle)
    pc.press = lambda thing, only_pick=False: pc.log.append(clock.idle()); assert ran(h, "in chrome, check go") == "ok" and len(pc.log) == 1 and pc.log[0] >= 5
    pc = Pc(); pc.front = False; ran(hands(pc, "press #2"), "in chrome, check go"); assert pc.log == [ALT, ("press", "Go")]


def test_the_windows_own_buttons_are_left_alone_unless_named():
    things = (("button", "Maximize"), ("button", "Go"))
    pc = Pc(things=things); ran(hands(pc, "press #1", "press #1"), "in chrome, click something"); assert not pc.log
    pc = Pc(things=things); ran(hands(pc, "press #1"), "in chrome, click maximize"); assert pc.log == [("press", "Maximize")]


def test_she_does_not_go_round_in_circles():
    pc = Pc(); h = hands(pc, *["key tab"] * 4); assert "same thing" in ran(h, "click go") and len(pc.log) == 1
    assert [(AGAIN in text, thought) for text, thought, _ in h.said["model"]] == [(False, False), (False, False), (True, False), (True, True)]  # three tries, only the last with thinking
    pc = Pc(); ran(hands(pc, "press #2", "press #2", "press #2"), "click go"); assert pc.log == [("press", "Go")]


def test_a_search_that_finds_nothing_is_not_tried_again_there():
    pc = Pc("Settings", "SystemSettings.exe", [("edit", "Find a setting"), ("listitem", "System")]); h = hands(pc, 'type #1 "night light"', "press #2"); press = pc.press
    pc.press = lambda thing, only_pick=False: (press(thing), pc.items.append(Thing(3, "button", "Display")))
    h.begin("turn on night light"); until(lambda: h.said["say"])
    assert pc.log == [("type", "Find a setting", "night light"), ENTER, ("press", "System")]
    assert ['#1 edit "Find a setting"' in text for text, *_ in h.said["model"]][:3] == [True, False, True]  # there again once something changed


@pytest.mark.parametrize("heard,answer,want", [
    ("Right a sopping lease.", '"Write a shopping list." DO Notepad', Meant("do", "Write a shopping list.", "Notepad", heard="Write a shopping list.")), ("Go to red it.", '"Go to Reddit." DO https://www.reddit.com', Meant("do", "Go to Reddit.", "https://www.reddit.com", heard="Go to Reddit.")),
    # not with a word that does harm, nor with another sentence, say her last order: then she takes him at his word
    ("Delay the file.", '"Delete the file." DO here', Meant("not")), ("Police are asking witnesses to come forward.", '"Play some lofi." DO YouTube', Meant("not")), ("How do you too?", '"How are you today?" CHAT', Meant("chat", heard="How are you today?")), ("Hm.", "", Meant("not"))])
def test_what_was_heard_badly_is_put_right_first(heard, answer, want):
    asked = []; assert judge(lambda rules, text, shape: asked.append((text, shape)) or (answer if MEND in text else "NOT"), heard, unsure=True) == want
    assert MEND in asked[0][0] and "what ::= " in asked[0][1]


def test_without_a_picture_going_round_in_circles_ends_too():
    pc = Pc(); h = hands(pc, *["press #2"] * 60, desk=Desk(pc.log)); h.begin("press go for ever", "chrome", True); until(lambda: h.said["say"])
    assert len(pc.log) == ROAMS and "any further" in h.said["say"][0]


@pytest.mark.parametrize("long,presses", [(False, 1), (True, 20)])
def test_only_a_long_job_may_repeat_a_step(long, presses):
    pc = Pc(); h = hands(pc, *["press #2"] * 20, desk=Desk(pc.log)); h.begin("keep pressing go", "chrome", long); until(lambda: h.said["say"])
    assert pc.log == [("click", 200, 50)] * presses and {thought for _, thought, _ in h.said["model"]} == {long}  # and thinks before each; a short order is just done


@pytest.mark.parametrize("long", [False, True])
def test_no_number_of_steps_ends_her_work(long):
    pc = Pc(things=[("button", f"Room {i}") for i in range(1, 31)]); h = hands(pc, *(f"press #{i}" for i in range(1, 31))); h.begin("look into every room", "chrome", long)
    until(lambda: h.said["say"]); assert h.said["say"] == ["ok"] and len(pc.log) == 30
    assert [STRAY in text for text, *_ in h.said["model"]][10:14] == [False, False, not long, not long]  # she only thinks about whether it leads anywhere


@pytest.mark.parametrize("answers,look,steps", [(["scroll down"] * 60, None, 40), (["press #1", "press #2"] * 30, lambda pc: 200 * (len(pc.log) % 2), 10)])
def test_what_leads_nowhere_ends(answers, look, steps):  # scrolling for ever, or on and off and on again
    pc = Pc(things=[("button", "On"), ("button", "Off")]); h = hands(pc, *answers, see=look and (lambda window: (Image.new("RGB", (80, 60), (look(pc),) * 3), (0, 0))))
    h.begin("get it going", "chrome", True); until(lambda: h.said["say"]); assert "any further" in h.said["say"][0] and h.left and len(pc.log) == steps


@pytest.mark.parametrize("task,now,presses,looks", [
    ("mute me", "Unmute", ["Mute"], 1),  # a switch: it is done, and pressing it again would undo it
    ("mute me and open the settings", "Unmute", ["Mute", "Settings"], 2),  # not even offered while she does the rest
    ("mute me for a minute, then unmute me", "Unmute", ["Mute", "Unmute"], 5),  # he wants both: a second thought, no more
    ("finish this", "Finish", ["Mute", "Finish"], 5)])  # the next page of something
def test_the_same_button_under_another_name(task, now, presses, looks):
    pc = Pc("Discord"); pc.items = [Thing(1, "button", "Mute", box=(10, 10, 60, 20)), Thing(2, "button", "Settings", box=(10, 50, 60, 20))]; press = pc.press
    pc.press = lambda thing, only_pick=False: (press(thing), setattr(pc, "items", [Thing(1, "button", now if thing.name == "Mute" else "Thanks", box=(14, 10, 56, 20)), pc.items[1]]))
    h = hands(pc, "press #1", "press #2" if "settings" in task else "press #1", *["press #1"] * (looks == 5), 'done "Yes."'); h.begin(task, "discord"); until(lambda: h.said["say"])
    assert [name for _, name in pc.log] == presses and len(h.said["model"]) == looks and any(TURNED in text for text, *_ in h.said["model"]) == (looks == 5)
    assert looks == 1 or (WORKED.format("Unmute") in h.said["model"][1][0]) == ("settings" in task)
    assert "settings" not in task or 'button "Unmute"' not in h.said["model"][1][0]


def test_she_does_not_turn_it_off_again():
    pc = Pc("Discord", things=[("button", "Mute")]); press = pc.press
    pc.press = lambda thing, only_pick=False: (press(thing), setattr(pc, "items", [Thing(1, "button", "Mute" if thing.name == "Unmute" else "Unmute")]))
    h = hands(pc, "press #1", "press #1", "press #1", 'done "You are muted."', see=lambda window: (Image.new("RGB", (80, 60), (len(pc.log) % 2 * 200,) * 3), (0, 0)))
    h.begin("mute me", "discord", True); until(lambda: h.said["say"])
    assert [name for _, name in pc.log] == ["Mute", "Unmute"] and AGAIN in h.said["model"][3][0] and h.said["model"][3][1]


def test_a_long_job_stops_at_once():
    pc = Pc(); h = hands(pc, *["press #2"] * 40); press = pc.press
    pc.press = lambda thing, only_pick=False: (press(thing), len(pc.log) == 20 and h.stop())
    h.begin("press go forty times", "chrome", True); until(lambda: h.said["say"]); assert h.said["say"] == [STOPPED] and len(pc.log) == 20


@pytest.mark.parametrize("same", [True, False])
def test_what_he_adds_can_make_it_a_long_job(same):
    pc = Pc(); h = hands(pc); go, more = threading.Event(), "open the game and play it to the end"; h._ask = lambda *a, **how: (go.wait(5), 'done "ok"')[1]
    h.begin("open the game"); assert h.change(more, same=same, long=True); go.set(); until(lambda: not h.working); assert h._job.long and h._job.task == more


def test_plain_requests_need_no_model():
    pc = Pc(); h = hands(pc); assert h.handle("scroll down a bit") == "There." and h.handle("next tab") == "There."
    assert pc.log == [("scroll", True), ("key", (0x11, 0x09))]


@pytest.mark.parametrize("message,does", [
    ("Okay Nova, show my desktop, please.", ("key", (0x5B, 0x4D))), ("Go back.", ("key", (0x12, 0x25))), ("Copy that.", ("key", (0x11, 0x43))), ("Reopen the closed tab.", ("key", (0x11, 0x10, 0x54))),
    ("Snap it to the left.", ("key", (0x5B, 0x25))), ("Put this window on the right side.", ("key", (0x5B, 0x27))), ("Move it to the other screen.", ("key", (0x5B, 0x10, 0x27))),
    ("Take a screenshot.", ("key", (0x5B, 0x2C))), ("Minimize this.", ("minimize", 7)), ("Maximise the window.", ("maximize", 7)), ("Close this window.", ("close", 7))])
def test_what_everybody_does_in_windows_needs_no_model(message, does):
    pc = Pc(); h = hands(pc); assert h.knows(message) and h.handle(message) == "There." and pc.log == [does] and not h.said["model"]


@pytest.mark.parametrize("message", ["restore it", "move it to the left", "open my notifications", "close it", "copy the link", "go back to the last page", "undo the last message", "show me my desktop folder"])
def test_what_may_mean_something_in_his_window_is_thought_about(message):
    assert not hands(Pc()).knows(message)


def test_she_goes_on_in_another_program_a_folder_the_settings_and_on_a_page():
    """`open` in the middle of a job. A site he didn't name is only looked for, and what isn't on this PC is nothing to open."""
    pc = Pc("Prices - Chrome"); names = {}; launch = pc.launch
    pc.rows.append((8, "Untitled - Notepad")); pc.app_of = lambda handle: names.get(handle, "notepad.exe" if handle == 8 else "chrome.exe")
    def launched(target):
        launch(target); settings = target.startswith("ms-settings"); new = 20 + len(pc.rows)
        pc.rows = [(new, "Settings" if settings else "Downloads - File Explorer"), *pc.rows]; names[new] = "ApplicationFrameHost.exe" if settings else "explorer.exe"
    pc.launch = launched
    h = hands(pc, "key copy", 'open "Notepad"', "key paste", 'open "Downloads"', 'open "bluetooth settings"', 'open "evil.example/prize"', 'done "ok"')
    h.begin("copy the price into notepad, then see my downloads and turn on bluetooth", "chrome"); until(lambda: h.said["say"])
    assert pc.log[:2] == [("key", (0x11, 0x43)), ("key", (0x11, 0x56))]
    assert pc.log[2:] == [("launch", "C:\\Users\\me\\Downloads"), ("launch", "ms-settings:bluetooth"), ("browse", "https://www.google.com/search?q=evil.example%2Fprize")] and h.said["say"] == ["ok"]
    seen = [text.split("\nSteps done")[0] for text, *_ in h.said["model"]]
    assert "Window: Prices - Chrome\n" in seen[0] and "\nAlso open: Notepad\nThe task goes on in Notepad. When its turn comes: open \"Notepad\"" in seen[0]
    assert "Window: Untitled - Notepad\n" in seen[2] and seen[2].endswith("\nAlso open: Chrome")
    assert "Window: Downloads - File Explorer\n" in seen[4] and "Window: Settings\n" in seen[5] and seen[5].endswith("\nAlso open: File Explorer, Chrome, Notepad")

    pc = Pc(); h = hands(pc, 'open "Photoshop"', "press #2"); h.begin("press go in photoshop"); until(lambda: h.said["say"])
    assert not [entry for entry in pc.log if entry[0] in ("launch", "browse")]


class Programs(Pc):
    """Several programs, each with its own things."""

    def __init__(self, **programs):
        super().__init__(); self.names = {7 + i: name for i, name in enumerate(programs)}
        self.rows = [(handle, f"Main - {name}") for handle, name in self.names.items()]; self.inside = {handle: things for handle, things in zip(self.names, programs.values())}

    def app_of(self, handle):
        return f"{self.names[handle]}.exe"

    def things(self, handle):
        return [Thing(i, *thing) for i, thing in enumerate(self.inside[handle], 1)]


def test_a_job_for_several_programs_goes_part_by_part():
    """Each part in its own program, with what she saw and did before; he hears at the end what she found on the way."""
    pc = Programs(Shop=[("text", "Dune 9.99")], Notepad=[("document", "Text editor")], Discord=[("button", "Mute")])
    h = hands(pc, 'done "Dune is 9.99."', "press #1", 'done "Muted."', parts="here: find the price\nNotepad: write the price down\nDiscord: mute me")
    h.begin("find the price, write it into notepad and mute me in discord"); until(lambda: h.said["say"])
    texts = [text for text, *_ in h.said["model"]]
    assert h.said["parts"] == "Order: find the price, write it into notepad and mute me in discord"
    assert texts[0].startswith("Task: find the price\nWindow: Main - Shop\n") and "Seen before" not in texts[0] and "Done just now" not in texts[0]
    assert texts[1].startswith("Task: write the price down\nWindow: Main - Notepad\n") and "go back for it: Main - Shop: Dune 9.99\nDone just now: find the price (Dune is 9.99.)\n" in texts[1]
    last = texts[-1]
    assert last.startswith("Task: mute me\nWindow: Main - Discord\n") and "Main - Shop: Dune 9.99\nMain - Notepad: Text editor\n" in last
    assert h.said["say"] == [f"Dune is 9.99. {h.said['say'][0].removeprefix('Dune is 9.99. ')}"]


@pytest.mark.parametrize("task,long,parts,first", [
    ("press go and then see my mails in discord", True, "here: press go\nDiscord: see my mails", "press go and then see my mails in discord"),  # a long one may go to and fro
    ("press go and then see my mails in discord", False, "Discord: press go and see my mails", "press go and then see my mails in discord"),  # one place only
    ("press go on the board", False, "Board: press go\nDiscord: see my mails", "press go on the board"),  # no other program in it: not even asked
    ("press go and then start discord", False, "Gomoku: press go\nDiscord: start it", "Gomoku: press go")])  # a place she doesn't know stays in the order
def test_what_is_not_split(task, long, parts, first):
    pc = Programs(Shop=[("button", "Go")], Discord=[("button", "Mute")]); h = hands(pc, 'done "ok"', parts=parts)
    h.begin(task, long=long); until(lambda: h.said["say"])
    assert h.said["model"][0][0].startswith(f"Task: {first}\nWindow: Main - Shop\n")


def test_she_does_not_tell_kevin_he_plays_what_is_not_there():
    pc = Programs(Steam=[("button", "Library")], Discord=[("button", "Mute")]); parts = "here: start half life 3\nDiscord: tell kevin that i play half life 3"
    h = hands(pc, *['done "It isn\'t in the library."'] * 2, parts=parts, still="NO"); h.begin("start half life 3 and tell kevin in discord that i play it"); until(lambda: h.said["say"])
    assert h.said["say"] == ["It isn't in the library. So I left the rest."] and all("Window: Main - Steam" in text for text, *_ in h.said["model"])
    assert h.said["still"] == "Part: start half life 3\nWhat came of it: It isn't in the library.\nNext part: tell kevin that i play half life 3"


@pytest.mark.parametrize("task,told", [("open the cheapest book", True), ("open emma", False)])
def test_she_remembers_what_she_chose_from(task, told):
    """In the page of "the cheapest one" nothing says any more that it was the cheapest."""
    pc = Pc("Shop - Chrome", things=[("button", "Basket"), ("link", "Dune 9.99"), ("link", "Emma 7.49")]); press, asked = pc.press, []
    pc.press = lambda thing, only_pick=False: (press(thing), pc.rows.__setitem__(0, (7, "Emma 7.49 - Shop - Chrome")), setattr(pc, "items", [Thing(1, "button", "Add to basket")]))
    h = hands(pc, "press #3"); model = h._ask
    h._ask = lambda rules, text, **more: (asked.append(text), "YES")[1] if rules == DONE else model(rules, text, **more)
    h.begin(task, "chrome"); until(lambda: h.said["say"])
    assert pc.log == [("press", "Emma 7.49")] and h.said["say"] == [DID] and len(h.said["model"]) == 1
    assert [("1. press Emma 7.49 (out of: Dune 9.99 | Emma 7.49)\n" in text) for text in asked] == [True] * told


def test_his_own_order_is_no_answer():
    h = hands(Pc(), *['done "press go"'] * 2); h.begin("press go twice"); until(lambda: h.said["say"])
    assert h.said["say"] == [DID]
    h = hands(Pc(), *['done "Dune."'] * 2); h.begin("tell me which is cheaper, Emma or Dune."); until(lambda: h.said["say"])
    assert h.said["say"] == ["Dune."]


def test_what_stopped_in_the_first_program_goes_on_in_the_second():
    pc = Programs(Shop=[("button", "Go")], Discord=[("button", "Mute")])
    h = hands(pc, *['open "Photoshop"'] * 4, 'done "ok"', parts="here: press go\nDiscord: mute me"); h.begin("press go and mute me in discord"); until(lambda: h.said["say"] and not h.working)
    assert h.left and h.left.rest == [("Discord", "mute me")]
    h.go_on(); until(lambda: len(h.said["say"]) > 1)
    assert h.said["model"][-1][0].startswith("Task: mute me\nWindow: Main - Discord\n")


def test_she_uses_what_she_saw_instead_of_going_back():
    pc = Programs(Shop=[("text", "Dune 9.99")], Notepad=[("document", "Text editor")])
    h = hands(pc, 'open "Notepad"', 'open "Shop"', 'done "ok"'); h.begin("write the price into notepad"); until(lambda: h.said["say"])
    assert BACK in h.said["model"][2][0] and h.said["model"][2][0].startswith("Task: write the price into notepad (You just") and "Window: Main - Notepad" in h.said["model"][2][0]


@pytest.mark.parametrize("task,asks", [("tidy this up", True), ("paste the command there", False)])
def test_what_she_copied_runs_nowhere_unasked(task, asks):
    pc = Pc("Windows PowerShell", "powershell.exe", [("document", "Text Area")]); h = hands(pc, "key paste"); h.begin(task, "powershell"); until(lambda: h.waiting or h.said["say"])
    assert bool(h.waiting) == asks and bool(pc.log) != asks; h.stop()


def test_what_she_copied_is_not_sent_unasked():
    pc = Pc("@Kevin - Discord", "Discord.exe", [("edit", "Message @Kevin")]); h = hands(pc, "key paste", "key enter"); h.begin("put the link there", "discord"); until(lambda: h.waiting or h.said["say"])
    assert h.waiting and "what I copied" in h.said["ask"][0] and pc.log == [("key", (0x11, 0x56))]; h.stop()


@pytest.mark.parametrize("message", [
    "tell me about the war in ukraine", "write a function in python", "what's on youtube", "I play games on discord", "find homework in downloads", "yes", "stop",
    "remind me to call mom", "type hello in notepad", "turn on the lights in my room", "play some music", "show me a poem", "open youtube", "find a gift for mom on sunday and tell me", "play a game with me and then sleep", "I need to scroll down more"])
def test_talk_stays_talk(message):
    assert hands(Pc("ukraine - Chrome")).handle(message) is None


def test_escape_twice():
    twice = double_escape()
    assert [twice(d, t) for d, t in ((True, 0), (True, .1), (False, .2), (True, .5))] == [False, False, False, True]
    twice = double_escape(); assert not twice(True, 0) and not twice(False, .1) and not twice(True, 2)


# -- with the real mouse --------------------------------------------------------------------------------

def test_the_mouse_glides_there_and_clicks():
    desk = Desk([]); desk.at = (900, 700); seen = []; real = desk.move
    desk.move = lambda x, y: (seen.append((x, y)), real(x, y)); mouse = Mouse(desk, sleep=lambda s: None)
    assert mouse.glide(100, 50) and desk.at == (100, 50) and mouse.click(100, 50) and desk.log == [("click", 100, 50)]
    assert len(seen) > 25 and max(abs(a[0] - b[0]) for a, b in zip(seen, seen[1:])) < 60 and not mouse.taken()
    desk.at = (104, 50); assert not mouse.taken() and not mouse.click(100, 50)  # too little to take it back, but no click beside it either
    desk.at = (130, 50); assert mouse.taken() and not mouse.glide(5, 5) and desk.at == (130, 50); mouse.let_go(); assert not mouse.taken()


def test_with_the_mouse_she_clicks_and_types_like_a_person():
    pc = Pc(); h = hands(pc, 'type #1 "lofi"', desk=Desk(pc.log)); assert "with your mouse" in h.handle("search lofi on youtube")
    until(lambda: h.said["say"]); assert pc.log == [("click", 100, 50), ("keys", "lofi"), ENTER] and not h.doing
    pc = Pc(); ran(hands(pc, "press #2"), "in chrome, check go"); assert pc.log == [("press", "Go")]


@pytest.mark.parametrize("yours", [3, 20])
def test_while_he_moves_the_mouse_she_waits(yours):
    pc = Pc(); desk = Desk(pc.log, yours); assert ran(hands(pc, "press #2", desk=desk), "in chrome, check go") == "ok" and pc.log == [("click", 200, 50)] and desk.rests > yours + 40


def test_a_field_she_clicked_into_can_still_be_typed_in():
    pc = Pc(); h = hands(pc, "press #1", 'type #1 "lofi"', desk=Desk(pc.log)); ran(h, "search lofi on youtube")
    assert pc.log[:3] == [("click", 100, 50), ("click", 100, 50), ("keys", "lofi")]


@pytest.mark.parametrize("then", ["press #1", click(500, 250), "key tab", "scroll down"])
def test_moving_it_while_she_thinks_makes_her_wait_too(then):
    pc = Pc(); desk = Desk(pc.log); h = hands(pc, "press #2", then, desk=desk, see=shot(100, 40)); h.note = lambda said: None
    ask = h._ask
    def slow(rules, text, **how):
        if pc.log:
            desk.at = (500, 500)
        return ask(rules, text, **how)
    h._ask = slow
    assert ran(h, "in chrome, check go") == "ok" and len(pc.log) == 2 and pc.log[0] == ("click", 200, 50) and desk.rests > 70  # after each of his moves


def test_he_can_use_the_mouse_to_say_yes():
    pc = Pc(); desk = Desk(pc.log); h = hands(pc, "press #2", "press #3", desk=desk); h.handle("in chrome, click both")
    until(lambda: h.waiting and h.said["ask"]); assert not h.doing
    desk.at = (800, 20); assert not h.mouse.taken(); h.answer(True); until(lambda: h.said["say"])
    assert pc.log == [("click", 200, 50), ("click", 300, 50)]


def test_what_no_click_can_reach_is_pressed_directly_and_what_moves_is_followed():
    pc = Pc(); pc.spot = lambda thing: None; ran(hands(pc, "press #2", desk=Desk(pc.log)), "in chrome, check go"); assert pc.log == [("press", "Go")]
    pc = Pc(); spots = [(200, 50), (200, 90), (200, 90)]; pc.spot = lambda thing: spots.pop(0)
    ran(hands(pc, "press #2", desk=Desk(pc.log)), "in chrome, check go"); assert pc.log == [("click", 200, 90)]


def test_a_pointer_that_cannot_get_there_does_not_click_elsewhere():
    pc = Pc(); desk = Desk(pc.log); desk.move = lambda x, y: setattr(desk, "at", (min(x, 90), y))  # a game holds it inside its window
    ran(hands(pc, "press #2", desk=desk), "in chrome, check go"); assert pc.log == [("press", "Go")]


@pytest.mark.parametrize("task,opens", [("open setup.exe", True), ("delete setup.exe", False), ("rename setup.exe to old", False)])
def test_a_file_is_only_started_when_he_wants_it_open(task, opens):
    files = ("Downloads - File Explorer", "explorer.exe", [("listitem", "setup.exe")])
    pc = Pc(*files); ran(hands(pc, "press #1", desk=Desk(pc.log)), f"use my pc to {task}"); assert pc.log == [("click", 100, 50)] * (2 if opens else 1)
    pc = Pc(*files); ran(hands(pc, "press #1"), f"use my pc to {task}"); assert pc.log == [("press" if opens else "pick", "setup.exe")]


def test_she_puts_the_cursor_in_the_field_herself_before_typing():
    pc = Pc(); real = pc.type; asked = []  # letters are shortcuts on some pages, so a click alone is not trusted
    pc.type = lambda thing, text, keys=False: (asked.append(keys), real(thing, text, keys))[1]
    ran(hands(pc, 'type #1 "lofi"', desk=Desk(pc.log)), "search lofi on youtube"); assert asked == [True]


def test_files_open_with_two_clicks():
    pc = Pc("Downloads - File Explorer", "explorer.exe", [("listitem", "homework.docx"), ("treeitem", "Documents")])
    ran(hands(pc, "press #2", "press #1", desk=Desk(pc.log)), "click homework"); assert pc.log == [("click", 200, 50)] + [("click", 100, 50)] * 2


@pytest.mark.parametrize("comes", [False, True])
def test_after_opening_a_file_she_waits_for_its_window_and_opens_nothing_else(comes):
    pc, there = Pc("Games - File Explorer", "explorer.exe", [("listitem", "Roblox"), ("listitem", "Minecraft")]), [7]; rests = []
    def pause(seconds):
        rests.append(seconds)
        if comes and pc.log and len(rests) == 20:  # four seconds later
            pc.rows.append((8, "Roblox")); there[0] = 8; pc.items = [Thing(1, "button", "Go")]
    h = hands(pc, "press #1", "press #1", desk=Desk(pc.log), front=lambda: there[0]); h.pause = pause; h.begin("start roblox"); until(lambda: h.said["say"])
    assert pc.log == [("click", 100, 50)] * (3 if comes else 2) and ("I opened Roblox" in h.said["say"][0]) != comes and len(h.said["model"]) == (4 if comes else 1)


def test_a_window_he_had_before_hers_came_up_does_not_stop_her():
    pc = Pc(); pc.rows = [(7, "YouTube - Chrome"), (9, "Game")]; pc.front = False  # Windows won't let hers come forward
    ran(hands(pc, "press #2", desk=Desk(pc.log), front=lambda: 9), "in chrome, check go"); assert ("click", 200, 50) in pc.log


def test_she_goes_back_when_the_window_she_opened_closes():
    pc = Pc(); pc.app_of = lambda handle: "chrome.exe"; clicks = lambda: sum(e[0] == "click" for e in pc.log)
    def front():
        pc.rows = [(7, "YouTube - Chrome")] + [(9, "Really?")] * (clicks() == 1)
        return 9 if clicks() == 1 else 7
    seen = []; h = hands(pc, "press #2", "press #1", "press #2", desk=Desk(pc.log), front=front); look = pc.things
    pc.things = lambda window: (seen.append(window), look(window))[1]
    assert "another window" not in ran(h, "in chrome, check go") and clicks() == 2 and seen[0] == seen[-1] == 7 and 9 in seen


def test_a_crowded_list_stays_short_enough_for_the_model():
    crowd = [Thing(i, "link", "Tin tức thế giới hôm nay " * 3) for i in range(1, 71)] + [Thing(71, "edit", "Search")]
    shown = pick(crowd, "x"); assert sum(len(str(t).encode()) for t in shown) <= 5000 and shown[-1].n == 71 and shown[0].n == 1


@pytest.mark.parametrize("first", [7, 9])
def test_he_can_go_to_another_window_and_she_goes_on_when_he_is_done(monkeypatch, first):
    pc, clock = Pc(), Clock(monkeypatch); pc.rows = [(7, "YouTube - Chrome"), (9, "Game")]; there, back = [first], []
    h = hands(pc, "press #2", "press #1", desk=Desk(pc.log), front=lambda: there[0], idle=clock.idle); h.pause = clock.rest
    h.system.focus = lambda handle: (there.__setitem__(0, handle), back.append(clock.idle()))[0] or True
    ask = h._ask
    def switched(rules, text, **how):
        if len(pc.log) == 1 and rules != DONE:
            clock.now += 1; clock.touched = clock.now; there[0] = 9
        return ask(rules, text, **how)
    h._ask = switched
    assert ran(h, "in chrome, check go") == "ok" and pc.log == [("click", 200, 50), ("click", 100, 50)] and there == [7] and min(back[1:]) >= 5


def test_a_window_that_was_there_already_and_comes_up_with_her_step_is_where_she_goes_on():
    pc, seen = Pc("Kevin - Discord", "Discord.exe"), []; pc.rows = [(7, "Kevin - Discord"), (9, "Cats - Chrome")]; look = pc.things
    pc.things = lambda window: (seen.append(window), look(window))[1]
    assert ran(hands(pc, "press #2", "press #1", desk=Desk(pc.log), front=lambda: 9 if pc.log else 7), "on discord check the link") == "ok" and len(pc.log) == 2 and (seen[0], seen[-1]) == (7, 9)


def test_what_is_gone_when_she_gets_there_is_worth_another_look():
    pc = Pc(); tries, press = [], pc.press
    def late(thing, only_pick=False):
        tries.append(thing.name)
        if len(tries) < 3:
            raise _Missed("gone")
        press(thing)
    pc.press = late; assert ran(hands(pc, *["press #2"] * 3), "in chrome, check go") == "ok" and pc.log == [("press", "Go")]
    pc = Pc(); pc.press = lambda thing, only_pick=False: late.__call__(tries.clear() or thing); assert ran(hands(pc, *["press #2"] * 9), "in chrome, check go") == "gone"


# -- what only the picture shows --------------------------------------------------------------------------

def covered(name):
    """At 500, 190 on the screen there is a button of that name, on a banner, on a page."""
    pc = Pc(); pc.items = [Thing(1, "document", "My page", box=(100, 40, 800, 600)), Thing(2, "link", "Big news", box=(300, 100, 500, 300)), Thing(3, "button", name, box=(480, 170, 60, 40))]
    return pc


@pytest.mark.parametrize("at,there", [((500, 250), (500, 190)), ((0, 0), (100, 40)), ((1000, 1000), (899, 639))])
def test_she_clicks_what_only_the_picture_shows(at, there):
    pc = Pc(things=()); h = hands(pc, click(*at), desk=Desk(pc.log), see=shot(100, 40))  # thousandths of 800 x 600, from 100, 40 on
    assert ran(h, "in chrome, click the cat") == "ok" and pc.log == [("click", *there)] and all(picture.startswith(b"\xff\xd8") for *_, picture in h.said["model"])


def test_without_your_mouse_she_does_not_click_by_sight():
    pc = Pc(); assert "couldn't work out" in ran(hands(pc, click(500, 250), see=shot(100, 40)), "in chrome, click the cat") and not pc.log


@pytest.mark.parametrize("yes", [False, True])
@pytest.mark.parametrize("what,button", [("Delete", "Go"), ("the paper plane icon", "Go"), ("bin icon", "Go"), ("Đặt hàng", "Go"), ("Chuyển tiền", "Go"), ("Thanh toán", "Go"), ("the big one", "Delete account")])
def test_a_click_by_sight_that_cannot_be_undone_waits_for_a_yes(what, button, yes):
    pc = covered(button); h = hands(pc, click(500, 250, what), desk=Desk(pc.log), see=shot(100, 40)); h.handle("in chrome, click it")
    until(lambda: h.waiting and h.said["ask"]); assert not pc.log and what in h.said["ask"][0] and button in h.said["ask"][0]
    h.answer(yes); until(lambda: h.said["say"]); assert pc.log == [("click", 500, 190)] * yes


def test_she_does_not_click_on_what_lies_over_her_window():
    pc = Pc(); asked = []; pc.owns = lambda *spot: asked.append(spot)  # it belongs to another window
    assert "lies over" in ran(hands(pc, *[click(500, 250)] * 4, desk=Desk(pc.log), see=shot(100, 40)), "in chrome, click the cat") and asked == [(7, 500, 190)] * 4 and not pc.log


def test_a_click_by_sight_on_what_has_a_number_is_the_same_step():
    pc = covered("the cat"); h = hands(pc, "press #3", click(500, 250), click(500, 250), 'done "Looked."', desk=Desk(pc.log), see=shot(100, 40)); h.begin("look at the cat", "chrome", True)
    until(lambda: h.said["say"]); assert len(pc.log) == 1 and h.said["say"] == ["I'd only be doing the same thing again, so I stopped. Have a look if it's right."]


@pytest.mark.parametrize("more,presses", [(["press #3"], ["56", "Next"]), (["press #1", "press #3"], ["56", "56", "Next"])])
def test_when_a_step_brought_something_up_it_is_not_just_done_again(more, presses):
    pc = Pc("Quiz", things=[("button", "56"), ("button", "64")]); press = pc.press
    pc.press = lambda thing, only_pick=False: (press(thing), len(pc.items) < 3 and pc.items.append(Thing(3, "button", "Next")))
    h = hands(pc, "press #1", "press #1", *more, 'done "Yes."'); h.begin("do this quiz", "chrome", True); until(lambda: h.said["say"])
    assert [name for _, name in pc.log] == presses and 'now there is #3 button "Next"' in h.said["model"][2][0]


def test_a_switch_that_is_on_is_not_switched_off_again():
    pc = Pc("Settings", things=[("button", "Night light", "off")]); press = pc.press
    pc.press = lambda thing, only_pick=False: (press(thing), setattr(pc, "items", [Thing(1, "button", "Night light", "on")]))
    h = hands(pc, "press #1", "press #1", 'done "It is on."'); h.begin("turn on night light", "chrome", True); until(lambda: h.said["say"])
    assert len(pc.log) == 1 and h.said["say"] == ["It is on."] and 'now there is #1 button "Night light" = "on"' in h.said["model"][2][0]


@pytest.mark.parametrize("task,name,told", [("play the next song", "Next", "1. press Next\n"), ("get rid of that pop-up", "I want to win", "1. press I want to win (nothing changed)\n")])
def test_a_step_that_did_nothing_does_not_finish_it_unless_he_named_it(task, name, told):
    asked = []; finished(lambda rules, text, **_: asked.append(text) or "YES", task, "x", [Thing(1, "button", name)], [f"press {name} (nothing changed)"])
    assert told in asked[0]


def test_a_click_into_a_field_is_not_taken_for_nothing():
    pc = Pc(); h = hands(pc, "press #1", 'type #1 "cats"', 'done "There."', desk=Desk(pc.log), see=shot(100, 40)); h.begin("look for cats", "chrome", True); until(lambda: h.said["say"])
    assert "1. press Search\n" in h.said["model"][1][0]


def test_she_does_not_get_the_wrong_file_by_way_of_another_step():
    pc = Pc("Documents - File Explorer", "explorer.exe", [("listitem", "essay.docx"), ("edit", "Search Documents")]); h = hands(pc, "press #1", "press #2", "press #1", *['done "There is none."'] * 2)
    assert ran(h, "in file explorer, open my homework") == "There is none." and pc.log == [("press", "Search Documents")]


def test_a_slow_page_gets_another_moment():
    pc = Pc(); looks = []
    def see(window): looks.append(1); return shot(100, 40)(window) if len(looks) < 3 else (Image.new("RGB", (800, 600), "red"), (100, 40))
    h = hands(pc, "press #2", 'done "There."', desk=Desk(pc.log), see=see); h.begin("take me further", "chrome", True); until(lambda: h.said["say"])
    assert "nothing changed" not in h.said["model"][1][0] and len(looks) == 3


def test_at_the_end_of_the_page_she_does_not_scroll_on():
    pc = Pc(); h = hands(pc, *["scroll down"] * 2, "press #2", desk=Desk(pc.log), see=shot(100, 40)); h.begin("open the first result", "chrome"); until(lambda: h.said["say"])
    assert [step for step, *_ in pc.log][:2] == ["scroll", "click"]


def test_scrolling_on_needs_no_second_thought():
    pc = Pc("List", things=[("button", "a")]); scroll = pc.scroll
    pc.scroll = lambda window, way: (scroll(window, way), pc.items.append(Thing(len(pc.items) + 1, "button", f"more {len(pc.items)}")))
    h = hands(pc, *["scroll down"] * 3, 'done "Seen."'); h.begin("read it all", "chrome", True); until(lambda: h.said["say"])
    assert len(h.said["model"]) == 4 and h.said["say"] == ["Seen."]


def test_a_window_that_comes_up_under_the_pointer_gets_no_click():
    pc = Pc(); there = [7]; desk = Desk(pc.log); rest = desk.sleep
    def meanwhile(seconds):
        rest(seconds)
        if there == [7]:
            there[0] = 8; pc.rows.append((8, "Buy now"))
    desk.sleep, pc.owns = meanwhile, lambda window, x, y: window == there[0]
    assert ran(hands(pc, click(500, 250), desk=desk, front=lambda: there[0], see=shot(100, 40)), "in chrome, click the cat") == "ok" and not pc.log


def test_she_goes_on_when_a_sign_in_comes_up():
    pc = Pc(); looks = []; pc.press = lambda thing, only_pick=False: (pc.log.append(thing.name), pc.rows.__setitem__(0, (7, "Sign in - Chrome")))
    ran(hands(pc, "press #2", 'type #1 "Mina"', see=looks.append), "in chrome, press go and put in the name Mina"); assert pc.log[:2] == ["Go", ("type", "Search", "Mina")] and len(looks) > 1


@pytest.mark.parametrize("task,box,offered", [("get rid of that pop-up", (870, 40, 30, 30), False), ("close this", (870, 40, 30, 30), True), ("get rid of that pop-up", (500, 300, 30, 30), True)])
def test_the_button_that_shuts_his_whole_browser_is_left_alone(task, box, offered):
    pc = Pc(); pc.items = [Thing(1, "edit", "Address and search bar"), Thing(2, "button", "Close", box=box)]; h = hands(pc, see=shot(100, 40))  # her window: 100, 40 to 900, 640
    h.begin(task, "chrome"); until(lambda: h.said["say"]); assert ('#2 button "Close"' in h.said["model"][0][0]) == offered


@pytest.mark.parametrize("wide,share", [(1000, 1), (2560, .5)])
def test_the_numbers_are_drawn_where_the_things_are(wide, share):
    drawn = View(Image.new("RGB", (wide, 600)), (100, 40)).numbered([Thing(7, "button", "Go", box=(500, 240, 60, 40))])
    red, green, blue = Image.open(BytesIO(drawn)).getpixel((400 * share + 1, 200 * share + 7)); assert red > 200 > green > 60 > blue  # orange, in a black window


@pytest.mark.parametrize("moves", [False, True])
def test_she_begins_to_think_when_her_steps_do_nothing(moves):
    pc = Pc(things=[("button", name) for name in "ABCDE"]); look = lambda window: (Image.new("RGB", (80, 60), (40 * moves * len(pc.log),) * 3), (0, 0))
    h = hands(pc, *(f"press #{n}" for n in range(1, 6)), see=look); ran(h, "in chrome, start the game"); asked = h.said["model"]
    assert ("1. press A (nothing changed)\n2. press B (nothing changed)\n" in asked[2][0]) == (not moves) and not asked[0][1] and asked[5][1] == (not moves)


def test_she_can_wait_until_something_is_there():
    pc = Pc(); h = hands(pc, *["wait"] * 3, "press #2", see=shot(0, 0)); rests = []; h.pause = rests.append
    assert ran(h, "in chrome, check go") == "ok" and pc.log == [("press", "Go")] and sum(rests) > 4.5
    assert [(text.count("wait"), thought) for text, thought, _ in h.said["model"][1:4]] == [(1, False)] * 3  # however often it is one step, and nothing to brood over
    pc = Pc(); h = hands(pc, "wait", "press #2"); h.pause = lambda seconds: h.said["note"] and h.stop()
    assert ran(h, "in chrome, check go") == STOPPED and not pc.log


def test_on_a_site_she_searches_there_and_not_in_the_address_bar():
    bar = (("edit", "Address and search bar"), ("edit", "Search"))
    pc = Pc(things=bar); h = hands(pc, 'type #1 "lofi"'); ran(h, "search lofi on youtube"); assert not pc.log and "couldn't work out" in h.said["say"][0]
    pc = Pc(things=bar); ran(hands(pc, 'type #1 "lofi"'), "in chrome, search lofi"); assert pc.log[0] == ("type", "Address and search bar", "lofi")


def test_lines_written_one_by_one_all_stay():
    pc = Pc("Untitled - Notepad", "notepad.exe", [("document", "Text editor")])
    ran(hands(pc, 'type #1 "milk"', 'type #1 "eggs"', 'type #1 "milk\\neggs\\nbread"', app="notepad"), "in notepad, write a list")
    assert [entry[-1] for entry in pc.log if entry[0] == "type"] == ["milk", "milk\neggs", "milk\neggs\nbread"]
    pc = Pc("Untitled - Notepad", "notepad.exe", [("document", "Text editor")])
    assert "Done" in ran(hands(pc, 'type #1 "a cat\\nsat down"', 'type #1 "sat down"', app="notepad"), "in notepad, write a poem") and len(pc.log) == 1


def test_she_is_told_where_she_is_and_whether_a_switch_is_on():
    pc = Pc("Clock", "Time.exe", [("listitem", "Stopwatch", "selected"), ("button", "Start"), ("button", "Dark mode", "off")])
    h = hands(pc, "press #1", "press #2"); seen = []; ask = h._ask
    h._ask = lambda rules, text, **how: (seen.append(text), ask(rules, text, **how))[1]
    ran(h, "click start on the stopwatch")
    second = seen[1]
    assert "(selected: Stopwatch)" in second and '#3 button "Dark mode" = "off"' in second and "#1 listitem" not in second


def test_pressing_a_field_with_a_text_means_typing():
    things = [Thing(1, "edit", "To"), Thing(2, "button", "Send")]
    say = lambda answer: next_step(lambda rules, text, **how: answer, "x", "Mail", things, [])
    assert (say('press #1 "anna"').kind, say('press #1 "anna"').text) == ("type", "anna")
    assert (say('press #1 "To"').kind, say('press #2 "Send"').kind, say('press #2 "Send"').text) == ("press", "press", "")


def test_what_the_task_names_is_pointed_out():
    results = [Thing(1, "edit", "Search mix"), Thing(2, "link", "lofi hip hop radio"), Thing(3, "link", "lofi mix 2026")]
    done = ['type "lofi" into Search', "key enter"]
    assert [t.n for t in named(results, "search lofi and play the mix", "lofi - YouTube", done)] == [3]
    assert not finished(lambda *a, **k: "YES", "search lofi and play the mix", "lofi - YouTube", results, done)
    assert finished(lambda *a, **k: "YES", "search lofi and play the mix", "x", results, [*done, "press lofi mix 2026"])
    game = [Thing(1, "treeitem", "Portal 2"), Thing(2, "button", "Play")]
    assert not finished(lambda *a, **k: "YES", "launch portal 2", "Steam", game, ["press Portal 2"])
    assert finished(lambda *a, **k: "YES", "launch portal 2", "Steam", game, ["press Portal 2", "press Play"])
    pause = Thing(1, "button", "Pause (k)")
    assert finished(lambda *a, **k: "NO", "play the mix", "x", [pause, Thing(2, "button", "Play all")], ["press lofi mix"])  # or she pauses it
    assert not finished(lambda *a, **k: "YES", "play daft punk", "x", [pause, Thing(2, "button", "Play Daft Punk")], ["press Daft Punk"])  # that's the song before
    assert not named([Thing(i, "link", f"cat {i}") for i in range(9)], "show a cat", "x", [])  # everywhere is nowhere
    colors, looked = [Thing(1, "listitem", "Light"), Thing(2, "listitem", "Dark")], ['type "dark mode" into Find a setting', "key enter", "press Choose your mode"]
    assert not finished(lambda *a, **k: "YES", "switch to dark mode", "Settings", colors, looked) and finished(lambda *a, **k: "YES", "switch to dark mode", "Settings", colors, [*looked, "press Dark"])


@pytest.mark.parametrize("program,goes", [("notepad.exe", True), ("powershell.exe", False)])
def test_she_goes_on_in_the_window_her_click_opened(program, goes):
    pc, seen = Pc(), set(); pc.app_of = lambda handle: program if handle == 9 else "chrome.exe"; look = pc.things
    pc.things = lambda window: (seen.add(window), look(window))[1]
    def front():
        if pc.log:
            pc.rows = [(7, "YouTube - Chrome"), (9, "New")]
        return 9 if pc.log else 7
    ran(hands(pc, "press #2", "press #1", desk=Desk(pc.log), front=front), "in chrome, check go"); assert seen == ({7, 9} if goes else {7})  # never in a terminal


def whole_app(pc, chat):
    from client.app import App

    app = App.__new__(App)
    app.client, app.control, app.pet, app.talk, app.busy = object(), Fake(system=pc, _match_app=lambda n: None, handle=lambda m: None, programs=lambda: []), None, Fake(hands=True), False
    app.ears, app.alarms, app._ordering = object(), None, []
    app.eyes = Fake(complete=lambda rules, messages, **o: 'done "ok"' if app.hands._job and app.hands._job.done else "press #3")
    app.send_button, app.speak = Fake(set_enabled=lambda on: None), lambda said: None
    app.chat = Fake(add=lambda who, said: chat.append((who, said)), note=lambda said: chat.append(("note", said)))
    app.root = Fake(after=lambda ms, call, *a: None)
    app._results = Fake(put=lambda job: job[0](job[1]))
    app.run = lambda work, done: done(work())
    app._converse = lambda message, screen, **more: chat.append(("talk", message))
    app.hands = app._hands()
    app.hands.idle, app.hands.drive = lambda: 99.0, lambda: False
    app.hands.reach, app.hands.keys, app.hands.current, app.hands.pause, app.hands.see = pc, None, lambda: 7, lambda s: None, None
    return app


def test_the_app_hands_requests_over_and_shows_what_she_does():
    chat, pc = [], Pc(); app = whole_app(pc, chat)
    app._do("how are you")
    assert chat == [("talk", "how are you")]
    app._do("click delete account")  # in the chat that is only talk: she tells you where to say it
    assert chat[1:] == [("you", "click delete account"), ("mate", ELSEWHERE)] and not app.hands.working
    app.command("click the third one")
    until(lambda: app.hands.waiting)
    app.command("yes")
    until(lambda: len(chat) > 3)
    who, line = chat[3]  # one small line for all of it, but for her "Okay." when that comes later
    assert pc.log == [("press", "Delete account")] and who == "note" and line.startswith("On your PC: ") and not app._pc
    assert {"\u201cclick the third one\u201d", "Should I press \u201cDelete account\u201d?", "\u201cyes\u201d", "press Delete account"} <= set(line[12:].split(" \u00b7 "))


def test_nothing_starts_once_he_has_left_control_mode():
    chat, pc, go = [], Pc(), threading.Event(); app = whole_app(pc, chat)
    app.eyes.complete = lambda rules, messages, **o: (go.wait(5), "press #2")[1]
    meaning = app.meaning
    app.meaning = lambda *a: (setattr(app, "talk", None), Meant("do", "press go"))[1]  # he leaves while she thinks about it
    app.command("the green one")
    go.set()
    until(lambda: any("Okay, hands off." in line for _, line in chat))  # here "On it" may come after it; in the app they wait in one queue
    assert not pc.log and {who for who, _ in chat} == {"note"} and not app.hands.working


def test_a_stop_while_she_still_makes_out_what_he_wrote_counts():
    chat, pc, go, works = [], Pc(), threading.Event(), []; app = whole_app(pc, chat)
    app.run = lambda work, done: (works.append(threading.Thread(target=lambda: done(work()))), works[-1].start())
    app.meaning = lambda *a: (go.wait(5), Meant("do", "press go"))[1]
    app.command("the green one"); app.command("stop"); go.set(); works[0].join(5)
    assert len(works) == 1 and app.hands._job is None and not pc.log and not app._ordering


def test_what_he_writes_in_control_mode_is_an_order_and_stop_works_everywhere():
    chat, pc, go, thinks = [], Pc(), threading.Event(), []; app = whole_app(pc, chat)
    app.eyes.complete = lambda rules, messages, **o: "CHAT" if "o" in o.get("grammar", "") and "CHAT" in rules else (thinks.append(1), go.wait(5), "press #2")[2]
    app.command("the green one")  # the model takes it for talk, but he wrote it there
    until(lambda: thinks)
    assert app.hands._job.task == "the green one" and app.hands._job.app is None
    app.command("no, the red one")
    until(lambda: "no, the red one" in (app.hands._job.task, getattr(app.hands._news, "task", "")))  # and she changes over, without a stop
    app.ask("Stop!")  # in the chat
    go.set()
    until(lambda: not app.hands.working)
    assert not pc.log and [who for who, _line in chat] == ["note"] and chat[0][1].endswith("Okay, hands off.")


def test_the_app_shows_the_sign_and_gives_the_mouse_back():
    chat, pc = [], Pc(); app = whole_app(pc, chat); desk, signs, go = Desk(pc.log), [], threading.Event()
    app._tag.follow, app.hands.front = signs.append, lambda: None
    app.hands.mouse, app.hands.drive = Mouse(desk, sleep=desk.sleep), lambda: True
    app.command("click the third one"); until(lambda: app.hands.waiting)
    app._watch_hands(double_escape()); assert signs[-1] == ""  # no sign, and no stopping, while he has it to say yes
    desk.at = (700, 700); app._watch_hands(double_escape())
    app.eyes.complete = lambda *a, **o: (go.wait(5), "press #2")[1]
    app.command("yes"); until(lambda: pc.log); until(lambda: app.hands.doing); app._watch_hands(double_escape())
    assert pc.log == [("click", 300, 50)] and signs[-1].startswith("Nova")
    desk.at = (700, 700); app._watch_hands(double_escape()); assert app.hands.working  # his for a while, and no reason to stop
    app.command("stop"); go.set(); until(lambda: not app.hands.working)
    app._watch_hands(double_escape()); assert signs[-1] == "" and pc.log == [("click", 300, 50)]


def test_a_small_order_in_control_mode_is_not_asked_back_but_a_restart_is():
    from client.control import Control
    chat, did, pc = [], [], Pc("Kevin - Discord", "Discord.exe"); app = whole_app(pc, chat)
    pc.close_window, pc.power = lambda handle: did.append("closed"), did.append; app.control = Control(pc)
    app.command("close discord"); assert did == ["closed"] and not app.control.asking
    app.command("restart the pc"); assert did == ["closed"] and app.control.asking
    app.command("yes"); assert did == ["closed", "restart"]


@pytest.mark.parametrize("said", [True, False])
@pytest.mark.parametrize("order,address", [("play a whole game of chess against a bot", CHESS), ("open youtube and play every video of the list to its end", LOFI)])
def test_a_long_order_reaches_her_hands_as_a_long_job(order, address, said):
    chat, pc = [], Pc("Inbox - Chrome"); app = whole_app(pc, chat)
    app.eyes.complete = lambda rules, messages, **o: f"LONG {address}" if "LONG" in rules else 'done "ok"'
    app.command(order, app.meaning(order) if said else None); until(lambda: not app.hands.working)  # said out loud it was judged already
    assert pc.log == [("browse", address)] and app.hands._job.long and app.hands._job.task == order


def test_what_he_adds_afterwards_can_make_it_a_long_job_too():
    chat, pc = [], Pc(); app = whole_app(pc, chat); app.eyes.complete = lambda *a, **o: 'done "ok"'; more = "open the game and play it to the end"
    app.hands.begin("open the game"); until(lambda: not app.hands.working)
    app.command(more, Meant("do", more, same=True, long=True)); until(lambda: not app.hands.working); assert app.hands._job.long and app.hands._job.task == more
