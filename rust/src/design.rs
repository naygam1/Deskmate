//! Shared navigation, theme catalogue and desktop presentation decisions.
use serde_json::{json, Value};

const PAGES: [(&str, &str, &str); 9] = [
    ("home", "Home", "home"),
    ("chat", "Chat", "chat"),
    ("calendar", "Calendar", "calendar"),
    ("alarm", "Alarm", "alarm"),
    ("notes", "Reminders", "bell"),
    ("characters", "Characters", "user"),
    ("pc", "PC", "monitor"),
    ("pictures", "Pictures", "image"),
    ("settings", "Settings", "sliders"),
];

pub fn design(phone: bool) -> Value {
    let pages: Vec<_> = PAGES.iter().filter(|(key,_,_)| phone || !matches!(*key, "alarm" | "pc")).collect();
    let themes: Vec<_> = [
        ("Sky", "light", "#0a7aff", "#a9d4ff", 50, "glow"),
        ("Rose", "light", "#b4446c", "#f0b9cc", 45, "glow"),
        ("Silver", "light", "#4d63a8", "#b9c6e6", 55, "glow"),
        ("Matcha", "light", "#3f7d4e", "#c3dfae", 50, "glow"),
        ("Latte", "light", "#96572a", "#e8cba9", 50, "glow"),
        ("Paper", "light", "#1c1c1e", "#d9d9de", 20, "plain"),
        ("Midnight", "dark", "#7ea6ff", "#2b4db3", 45, "glow"),
        ("Concert", "dark", "#ff6fa8", "#8a2be2", 50, "glow"),
        ("Lantern", "dark", "#ffb454", "#c2521c", 45, "glow"),
        ("Graphite", "dark", "#c9c9d1", "#6b6b76", 20, "plain"),
        ("Black", "dark", "#ff7a9c", "#000000", 100, "plain"),
    ].iter().map(|(name,mode,accent,tint,amount,back)| {
        (name, json!({"mode":mode,"accent":accent,"tint":tint,"tintAmount":amount,"back":back}))
    }).collect();
    json!({
        "pages": pages, "themes": themes,
        "accents": ["#0a7aff", "#b4446c", "#e0457b", "#d7263d", "#e8590c", "#d99100", "#3f7d4e",
                    "#0c8f8f", "#4d63a8", "#7c4dff", "#96572a", "#5b5b66"],
        "focusMinutes": [15,25,45,60],
        "timers": [60,180,300,600,900,1800,3600],
        "reminderTimes": [["10 min", {"minutes":10}], ["30 min", {"minutes":30}],
            ["1 hour", {"minutes":60}], ["Tonight 8 pm", {"hour":20}],
            ["Tomorrow 9 am", {"hour":9,"tomorrow":true}]]
    })
}

pub fn tabs(input: &Value) -> Value {
    let mut visible = Vec::new();
    for key in input["tabs"].as_str().unwrap_or_default().split_whitespace() {
        if PAGES.iter().any(|page| page.0 == key) && !visible.contains(&key) {
            visible.push(key);
            if visible.len() == 5 { break; }
        }
    }
    if visible.is_empty() { visible.push("home"); }
    json!(visible)
}

pub fn window(look: &Value) -> Value {
    let number = |key: &str, fallback: i64, min, max| {
        look[key].as_f64().map(|n| (n as i64).clamp(min,max)).unwrap_or(fallback)
    };
    json!({
        "opacity":number("opacity",100,40,100) as f64 / 100.0,
        "top":look["top"].as_bool().unwrap_or(false),
        "petSize":number("petSize",170,90,320),
        "petStayMs":number("petStay",25,5,120)*1000,
        "petOpacity":number("petOpacity",100,30,100) as f64 / 100.0
    })
}

pub fn greeting(hour: u64) -> Value {
    let (heading, line) = match hour {
        5..=11 => ("Good morning", "Did you sleep well?"),
        12..=16 => ("Good afternoon", "Had lunch yet?"),
        17..=21 => ("Good evening", "How was your day?"),
        _ => ("Good night", "It's late. Don't stay up too long."),
    };
    json!({"heading":heading,"line":line,"evening":!(5..=17).contains(&hour)})
}
