//! Desktop view composition. WebView2 supplies the DOM, CSS, input and accessibility.
//! Only these compiled-in nodes are mounted; server strings are always text.
use serde::Serialize;
use serde_json::{json, Value};

#[derive(Serialize)]
struct Node {
    tag: &'static str,
    #[serde(skip_serializing_if = "str::is_empty")]
    key: &'static str,
    #[serde(skip_serializing_if = "str::is_empty")]
    text: &'static str,
    #[serde(skip_serializing_if = "Value::is_null")]
    props: Value,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    children: Vec<Node>,
}

fn node(tag: &'static str) -> Node {
    Node { tag, key:"", text:"", props:Value::Null, children:vec![] }
}

impl Node {
    fn key(mut self, key: &'static str) -> Self { self.key = key; self }
    fn label(mut self, text: &'static str) -> Self { self.text = text; self }
    fn props(mut self, props: Value) -> Self { self.props = props; self }
    fn with(mut self, children: impl IntoIterator<Item=Node>) -> Self {
        self.children.extend(children);
        self
    }
}

fn icon(name: &'static str) -> Node { node("icon").label(name) }
fn image(key: &'static str, tag: &'static str) -> Node { node(tag).key(key).props(json!({"alt":""})) }
fn round(key: &'static str, title: &'static str, glyph: &'static str) -> Node {
    node("button.round").key(key).props(json!({"title":title,"aria-label":title})).with([icon(glyph)])
}

/// What shows until the program behind the window is there.
fn starting() -> Node {
    node("div").key("door").props(json!({"id":"door"})).with([image("figure","img"), node("p").key("waking").props(json!({"role":"status"}))])
}

fn sidebar() -> Node {
    node("aside").props(json!({"id":"side"})).with([
        node("button.who").key("who").with([
            node("span.halo").with([image("face","img.face")]),
            node("span").with([node("b").label("{name}"), node("small").key("status")])
        ]),
        node("nav").key("links").props(json!({"aria-label":"Pages"})), node("span.grow"),
        node("div.perch").with([
            node("img.sitting").key("sitting").props(json!({"alt":"","title":"Poke"})),
            node("button.next").key("next")
        ]),
        node("div.playing").key("playing"),
        node("div.foot").with(["voice","lamp","palette","panel"].map(|key| node("button.round").key(key)))
    ])
}

fn home() -> Node {
    node("div.scroll.home").key("body").with([
        node("section.hero").key("hero").with([
            image("art","img"),
            node("button.glance").key("now").props(json!({"title":"Alarms and reminders"})),
            node("div.words").with([
                node("h2").key("hello"), node("p").key("line"),
                node("div.reach").with([
                    node("form.ask.glassy").key("askForm").with([
                        node("input").key("ask").props(json!({"placeholder":"Ask {name} anything…","aria-label":"Message for {name}"})),
                        node("button.round.main").props(json!({"aria-label":"Send"})).with([icon("send")])
                    ]),
                    node("button.btn.main").key("talk").props(json!({"hidden":true})).with([icon("wave"), node("span").label("Talk to {name}")])
                ])
            ])
        ]),
        node("div.shelf.card").key("shelf"), node("div.widgets").key("grid")
    ])
}

fn chat() -> Node {
    node("div.chat").key("body").with([
        node("div.middle").with([
            node("div.scroll.room").key("room").with([
                node("div.talk").key("list").props(json!({"role":"log","aria-label":"Conversation"})),
                node("div.blank").key("blank").with([
                    image("figure","img.figure"), node("h2").label("What's up?"),
                    node("p").label("Say something, or pick one of these."), node("div.starters").key("suggestions")
                ])
            ]),
            node("button.jump.float").key("jump").props(json!({"hidden":true})).with([icon("send"), node("span").label("Latest")]),
            node("div.composer.float").key("composer").with([
                node("div.attached").key("shelf"),
                node("div.bar").with([
                    round("more","More","plus"),
                    node("textarea").key("text").props(json!({"rows":1,"placeholder":"Message {name}…","aria-label":"Message for {name}"})),
                    round("mic","Voice typing","mic"),
                    node("button.round.main.press").key("press")
                ])
            ])
        ]),
        node("aside.card.beside").with([
            node("button.portrait").key("choose").props(json!({"title":"Characters"}))
                .with([node("img").key("portrait").props(json!({"alt":"{name}"}))]),
            node("div.who").with([node("b").label("{name}"), node("small").key("mood")]),
            node("button.btn.main").key("talk").props(json!({"hidden":true})).with([icon("wave"), node("span").label("Talk to {name}")])
        ])
    ])
}

fn notes() -> Node {
    fn part(glyph: &'static str, tone: &'static str, title: &'static str, count: &'static str) -> Node {
        node("section.card").props(json!({"aria-label":title})).with([node("header").with([
            node("i.badge").props(json!({"style":{"--tone":tone}})).with([icon(glyph)]),
            node("h2").label(title), node("small").key(count), node("span.grow")
        ])])
    }
    let input = |key, placeholder, label, max| node("input").key(key).props(json!({
        "placeholder":placeholder,"aria-label":label,"maxLength":max,"autocomplete":"off"
    }));
    node("div.scroll.notes").key("body").with([node("div").with([
        node("div").key("left").with([
            node("div.card.feature.star").with([
                image("peek","img.star-mate"), node("small").key("kicker"), node("div").key("time"), node("p").key("line"),
                node("p.her").key("her"), node("div.chips").key("quick"),
                node("button.btn.main").key("create").with([icon("plus"),node("span").label("New alarm")])
            ]),
            part("alarm","var(--accent)","Alarms","lit").key("clocks").with([node("div.rows.alarm-tiles").key("alarms")]),
            part("timer","var(--blue)","Timers","going").with([
                node("div.chips").key("lengths"), node("div.rows.timer-tiles").key("timers")
            ])
        ]),
        node("div").with([
            part("bell","var(--accent)","Reminders","coming").with([
                node("form").key("remind").with([
                    node("div.asking").with([
                        input("title","Call mom tomorrow at 6 pm…","What to remind you about, and when",200),
                        node("div").with([
                            node("button.chip").key("when").props(json!({"type":"button","title":"Pick a time"}))
                                .with([icon("clock"),node("span").key("meant"),icon("down")]),
                            node("button.round.main").props(json!({"title":"Remind me","aria-label":"Remind me"})).with([icon("plus")])
                        ])
                    ]),
                    node("p.note.bad").key("note").props(json!({"role":"alert"})), node("div.chips").key("times")
                ]),
                node("div.rows.coming").key("reminders")
            ]),
            part("heart","var(--violet)","{name} remembers","known").with([
                node("input").key("find").props(json!({"type":"search","placeholder":"Search","aria-label":"Search the memories"})),
                node("form.pair").key("remember").with([
                    input("memory","Something to remember","Something to remember",500), node("button.btn.soft").label("Add")
                ]),
                node("div.rows.facts").key("memories"), node("button.link").key("more")
            ])
        ])
    ])])
}

fn characters() -> Node {
    node("div.scroll").key("body").with([node("div.cast.rows").key("grid")])
}

fn settings() -> Node {
    node("div.settings").key("body").with([
        node("aside").with([
            node("input").key("find").props(json!({"type":"search","placeholder":"Search","aria-label":"Search settings"})),
            node("nav").key("links").props(json!({"aria-label":"Settings"})),
            node("div.hits").key("hits").props(json!({"hidden":true}))
        ]),node("div.scroll.pane").key("pane")
    ])
}

fn calendar() -> Node {
    node("div.calendar").key("body").with([
        node("aside.calendar-side").with([
            node("div.card").key("monthBox"),
            node("div.card").with([node("b").label("Show"), node("div.kinds-list").key("kinds")])
        ]),
        node("div.middle").key("middle").with([
            node("div.missing").key("missing").props(json!({"role":"status","hidden":true})),
            node("div.card.days-card").props(json!({"aria-label":"Your calendar","role":"region"})).with([node("div.area").key("area")])
        ])
    ])
}

fn pictures() -> Node {
    node("div.scroll").key("body").with([node("div.gallery.rows").key("grid")])
}

pub fn views() -> Value {
    let app = node("div").key("view").props(json!({"id":"app","hidden":true})).with([sidebar(), node("main").key("main")]);
    json!({"app":app, "starting":starting(), "home":home(), "chat":chat(), "calendar":calendar(), "notes":notes(),
        "characters":characters(), "pictures":pictures(), "settings":settings()})
}
