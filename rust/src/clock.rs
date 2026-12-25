//! Alarms, timers and reminder times in plain English, the same on the PC and the phone.
//! `clock` is strict: every word has to fit, so talk that only mentions an alarm stays talk.
use chrono::{Datelike, Days, Duration, NaiveDate, NaiveDateTime, NaiveTime, Timelike};
use serde_json::{json, Value};
use std::ops::Range;

const SMALL: [&str; 20] = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"];
const TENS: [&str; 8] = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"];
const DAYS: [&str; 7] = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
const MONTHS: [&str; 12] = ["january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december"];
const DAY: i64 = 86_400;

// -- words ---------------------------------------------------------------------------------------------

struct Word { text: String, from: usize, to: usize }

/// Lower-case words and numbers with their place in `text`: "7:30PM" is "7:30" and "pm", "what's" is "whats".
fn words(text: &str) -> Vec<Word> {
    let all: Vec<(usize, char)> = text.char_indices().collect();
    let digit = |n: usize| all.get(n).is_some_and(|(_, c)| c.is_ascii_digit());
    let mut found: Vec<Word> = vec![];
    let mut n = 0;
    while n < all.len() {
        if !all[n].1.is_alphanumeric() { n += 1; continue; }
        let (from, number) = (all[n].0, digit(n));
        let mut word = String::new();
        while let Some(&(_, c)) = all.get(n) {
            if number && digit(n) || !number && c.is_alphanumeric() && !digit(n) { word.extend(c.to_lowercase()); }
            else if number && matches!(c, ':' | '.' | 'h' | 'H') && digit(n + 1) { word.push(c.to_ascii_lowercase()); }
            else if number || !matches!(c, '\'' | '’') { break; }
            n += 1;
        }
        let end = |n: usize| all.get(n).map_or(text.len(), |(at, _)| *at);
        // "7 a.m." and "7 a m"
        if word == "m" && found.last().is_some_and(|last| matches!(last.text.as_str(), "a" | "p")) {
            if all.get(n).is_some_and(|(_, c)| *c == '.') { n += 1; }
            if let Some(last) = found.last_mut() { last.text.push('m'); last.to = end(n); }
            continue;
        }
        // "mon-fri" is "mon to fri"
        if let Some(before) = found.last().filter(|last| weekday(&last.text).is_some() && weekday(&word).is_some()) {
            let gap = before.to..from;
            if matches!(text[gap.clone()].trim(), "-" | "–" | "—") { found.push(Word { text: "to".to_owned(), from: gap.start, to: gap.end }); }
        }
        found.push(Word { text: word, from, to: end(n) });
    }
    found
}

fn said(w: &[Word], n: usize) -> &str { w.get(n).map_or("", |word| &word.text) }
fn tail(w: &[Word], n: usize) -> &[Word] { w.get(n..).unwrap_or_default() }
fn place(list: &[&str], text: &str) -> Option<u32> { list.iter().position(|name| *name == text).map(|n| n as u32) }

/// How many words "hey mate, could you please" takes.
fn manners(w: &[Word]) -> usize {
    let mut n = 0;
    loop {
        n += match said(w, n) {
            "hey" | "hi" | "ok" | "okay" | "mate" | "please" | "just" => 1,
            "can" | "could" | "would" | "will" if said(w, n + 1) == "you" => 2,
            _ => return n,
        };
    }
}

/// Does the whole sentence follow the pattern? `a|b` is a choice, a `?` at the end makes a word optional.
fn fits(w: &[Word], pattern: &str) -> bool {
    let (part, rest) = pattern.split_once(' ').unwrap_or((pattern, ""));
    if part.is_empty() { return w.is_empty(); }
    let names = part.trim_end_matches('?');
    !w.is_empty() && names.split('|').any(|name| name == said(w, 0)) && fits(tail(w, 1), rest)
        || names != part && fits(w, rest)
}

// -- numbers, lengths and clock times: each returns what it read and how many words that took -------------

fn number(w: &[Word]) -> Option<(u32, usize)> {
    let text = said(w, 0);
    if let Some(n) = text.parse().ok().filter(|_| text.len() < 5).or_else(|| place(&SMALL, text)) { return Some((n, 1)); }
    let tens = 20 + 10 * place(&TENS, text)?;
    Some(match place(&SMALL[..10], said(w, 1)) { Some(n) if n > 0 => (tens + n, 2), _ => (tens, 1) })
}

fn unit(text: &str) -> Option<i64> {
    Some(match text {
        "s" | "sec" | "secs" | "second" | "seconds" => 1,
        "m" | "min" | "mins" | "minute" | "minutes" => 60,
        "h" | "hr" | "hrs" | "hour" | "hours" => 3600,
        "day" | "days" => DAY,
        "week" | "weeks" => 7 * DAY,
        _ => return None,
    })
}

/// Seconds in "90 seconds", "half an hour", "an hour and a half", "1 hour 20 minutes", "1h30".
fn length(w: &[Word]) -> Option<(i64, usize)> {
    let half = |n: usize| said(w, n) == "and" && said(w, n + 1) == "a" && said(w, n + 2) == "half";
    let (mut total, mut n) = (0, 0);
    loop {
        let at = n + (n > 0 && said(w, n) == "and") as usize;
        let one = match said(w, at) {
            // "in 10 minutes a day" is not a day and ten minutes
            "a" | "an" | "half" if n > 0 && at == n => None,
            "half" => { let a = matches!(said(w, at + 1), "a" | "an") as usize; unit(said(w, at + 1 + a)).map(|s| (s / 2, 2 + a)) }
            "a" | "an" => unit(said(w, at + 1)).map(|s| (s, 2)),
            text if text.len() < 7 && text.contains('.') =>
                text.parse::<f64>().ok().zip(unit(said(w, at + 1))).map(|(x, s)| ((x * s as f64) as i64, 2)),
            text => match text.split_once('h').and_then(|(h, m)| Some((h.parse::<u16>().ok()?, m.parse::<u16>().ok()?))) {
                Some((h, m)) => Some((h as i64 * 3600 + m as i64 * 60, 1 + (unit(said(w, at + 1)) == Some(60)) as usize)),
                None => number(tail(w, at)).and_then(|(count, used)| {
                    let more = half(at + used);
                    let used = used + if more { 3 } else { 0 };
                    unit(said(w, at + used)).map(|s| (count as i64 * s + if more { s / 2 } else { 0 }, used + 1))
                }),
            },
        };
        let Some((seconds, used)) = one else { break };
        total += seconds;
        n = at + used;
        if let Some(last) = unit(said(w, n - 1)).filter(|_| half(n)) { total += last / 2; n += 3; }
    }
    (n > 0).then_some((total, n))
}

/// `sure`: am or pm is known, otherwise `minute` is before noon. `clear`: cannot be a plain number.
struct Clock { minute: u32, sure: bool, clear: bool, used: usize }

/// "half past seven", "a quarter to eight", "ten past six".
fn dial(w: &[Word]) -> Option<(u32, bool, usize)> {
    let a = (said(w, 0) == "a") as usize;
    let (minutes, named, used) = match said(w, a) {
        "half" => (30, true, 1),
        "quarter" => (15, true, 1),
        _ => number(tail(w, a)).map(|(n, used)| (n, false, used))?,
    };
    let to = match said(w, a + used) { "past" | "after" => false, "to" if minutes != 30 => true, _ => return None };
    let (hour, more) = number(tail(w, a + used + 1))?;
    if !(1..=12).contains(&hour) || minutes > 55 || minutes % 5 != 0 { return None; }
    let minute = if to { hour * 60 + 720 - minutes } else { hour * 60 + minutes } % 720;
    Some((minute, named, a + used + 1 + more))
}

fn time(w: &[Word]) -> Option<Clock> {
    let text = said(w, 0);
    match text {
        "noon" | "midday" => return Some(Clock { minute: 720, sure: true, clear: true, used: 1 }),
        "midnight" => return Some(Clock { minute: 0, sure: true, clear: false, used: 1 }),
        _ => {}
    }
    let spoken = dial(w);
    let digits = text.split_once([':', '.', 'h']).filter(|(h, m)| h.len() < 3 && m.len() == 2)
        .and_then(|(h, m)| Some((h.parse().ok()?, m.parse().ok()?)));
    let (hour, minute, mut used, mut clear) = if let Some((minute, named, used)) = spoken {
        (minute / 60, minute % 60, used, named)
    } else if let Some((hour, minute)) = digits {
        (hour, minute, 1, !text.contains('.'))
    } else if let Some(n) = text.parse::<u32>().ok().filter(|_| matches!(text.len(), 3 | 4)) {
        (n / 100, n % 100, 1, false)
    } else {
        let (hour, used) = number(w)?;
        // "7 30", "seven thirty", "seven oh five"
        let minute = match said(w, used) {
            "oh" | "o" | "zero" => number(tail(w, used + 1)).filter(|(n, _)| *n < 10).map(|(n, more)| (n, more + 1)),
            next => number(tail(w, used)).filter(|(n, _)| (10..60).contains(n) || next.len() == 2 && *n < 10),
        };
        let (minute, more) = minute.unwrap_or_default();
        (hour, minute, used + more, false)
    };
    if hour > 23 || minute > 59 { return None; }
    if minute == 0 {
        let oclock = match said(w, used) { "oclock" => 1, "o" if said(w, used + 1) == "clock" => 2, _ => 0 };
        used += oclock;
        clear |= oclock > 0;
    }
    let half = match said(w, used) { "am" if hour < 13 => Some(0), "pm" => Some(12), _ => None };
    if let Some(half) = half {
        let hour = if hour > 12 { hour } else { hour % 12 + half };
        return Some(Clock { minute: hour * 60 + minute, sure: true, clear: clear || spoken.is_none(), used: used + 1 });
    }
    let sure = spoken.is_none() && (hour == 0 || hour > 12 || text.starts_with('0'));
    Some(Clock { minute: if sure { hour } else { hour % 12 } * 60 + minute, sure, clear, used })
}

// -- days ----------------------------------------------------------------------------------------------

#[derive(Clone, Copy, PartialEq)]
enum Part { Morning, Afternoon, Evening, Night }

/// A weekday carries whether it is "next friday", which is never today.
#[derive(Clone, Copy, PartialEq)]
enum Day { Today, Tomorrow, Weekday(u32, bool), Date(u32, Option<u32>) }

impl Day {
    fn fits(self, day: NaiveDate, today: NaiveDate) -> bool {
        match self {
            Day::Today => true,
            Day::Tomorrow => today.succ_opt() == Some(day),
            Day::Weekday(n, next) => weekday_of(day) == n && !(next && day == today),
            Day::Date(n, month) => day.day() == n && month.is_none_or(|month| month == day.month()),
        }
    }
}

fn weekday_of(day: NaiveDate) -> u32 { day.weekday().num_days_from_monday() }

/// "friday", "fridays", "fri".
fn weekday(text: &str) -> Option<u32> {
    DAYS.iter().position(|day| text.len() > 2 && day.starts_with(text) || text.strip_suffix('s') == Some(day)).map(|n| n as u32)
}

fn month(text: &str) -> Option<u32> {
    MONTHS.iter().position(|month| text.len() > 2 && month.starts_with(text)).map(|n| n as u32 + 1)
}

fn part(text: &str) -> Option<Part> {
    Some(match text {
        "morning" => Part::Morning, "afternoon" => Part::Afternoon, "evening" => Part::Evening, "night" => Part::Night,
        _ => return None,
    })
}

/// The first time after `now` that a clock shows `minute` on a day that fits.
fn next_on(now: NaiveDateTime, minute: u32, fits: impl Fn(NaiveDate) -> bool) -> Option<NaiveDateTime> {
    let time = NaiveTime::from_hms_opt(minute / 60, minute % 60, 0)?;
    // Nine years: a 29th of February is always among them.
    (0..3290).filter_map(|n| Some(now.date().checked_add_days(Days::new(n))?.and_time(time)))
        .find(|at| *at > now && fits(at.date()))
}

/// What a sentence has said about time so far.
#[derive(Clone, Default)]
struct Found {
    time: Option<(u32, bool)>,
    part: Option<Part>,
    day: Option<Day>,
    days: Vec<u32>,
    every: i64,
    wait: Option<i64>,
}

impl Found {
    /// The minute of the day that is meant. Without am or pm: getting up (`wake`, also any repeating alarm) is in the
    /// morning, a named day has its usual hours, anything else is the next time a clock shows it.
    fn minute(&self, now: NaiveDateTime, wake: bool) -> Option<u32> {
        let (minute, sure) = self.time?;
        if sure { return Some(minute); }
        let hour = minute / 60;
        let named = !self.days.is_empty() || self.every > 0 || self.wait.is_some() || self.day.is_some_and(|day| day != Day::Today);
        let early = if wake { 4 } else { 5 };
        let late = match self.part {
            Some(Part::Morning) => false,
            Some(Part::Night) => hour > 4,
            Some(_) => true,
            None if hour >= early && (wake || named) => false,
            None if named => true,
            None => {
                let now = now.hour() * 60 + now.minute();
                let left = |minute: u32| (minute + 1439 - now) % 1440;
                left(minute + 720) < left(minute)
            }
        };
        Some(minute + if late { 720 } else { 0 })
    }

    /// When a reminder is due. No clock time means nine, or the usual hour of the evening that was named.
    fn moment(&self, now: NaiveDateTime) -> Option<NaiveDateTime> {
        let later = |seconds: i64| now.checked_add_signed(Duration::try_seconds(seconds.max(60))?);
        let minute = self.minute(now, false);
        if let Some(seconds) = self.wait {
            let at = later(seconds)?;
            return match minute.filter(|_| seconds % DAY == 0) {
                Some(minute) => next_on(now, minute, |day| day == at.date()),
                None => Some(at),
            };
        }
        if self.every > 0 && minute.is_none() && self.part.is_none() && self.day.is_none() { return later(self.every); }
        let usual = match self.part { Some(Part::Night) => 20, Some(Part::Evening) => 19, Some(Part::Afternoon) => 15, _ => 9 };
        let at = next_on(now, minute.unwrap_or(usual * 60), |day| self.day.is_none_or(|named| named.fits(day, now.date()))
            && (self.days.is_empty() || self.days.contains(&weekday_of(day))))?;
        // "today" or "tonight" when the usual hour has passed is still today.
        if self.day == Some(Day::Today) && minute.is_none() && at.date() != now.date() { return later(3600); }
        Some(at)
    }
}

/// The weekdays named at the start of `w`: "monday and friday", "mondays", "mon to fri", "weekends". A bare name is
/// a date, so it needs `every`; between other words (`free`) so does a range, "a fair from monday to friday" is one fair.
fn day_names(w: &[Word], every: bool, free: bool) -> (Vec<u32>, usize) {
    let (mut days, mut n): (Vec<u32>, usize) = (vec![], 0);
    loop {
        let at = n + (n > 0 && said(w, n) == "and") as usize;
        let text = said(w, at);
        let last = weekday(said(w, at + 2)).filter(|_| matches!(said(w, at + 1), "to" | "through") && (every || !free));
        let (first, count, used) = match (weekday(text), last) {
            (Some(day), Some(last)) => (day, (last + 7 - day) % 7 + 1, 3),
            (Some(day), None) if every || text.ends_with("days") => (day, 1, 1),
            _ if text == "weekdays" || every && text == "weekday" => (0, 5, 1),
            _ if text == "weekends" || every && text == "weekend" => (5, 2, 1),
            _ => break,
        };
        days.extend((first..first + count).map(|day| day % 7));
        n = at + used;
    }
    days.sort();
    days.dedup();
    (days, n)
}

/// "every day", "on weekdays", "every monday and friday", "every 2 hours": weekdays or seconds.
fn repeat(w: &[Word], free: bool) -> Option<(Vec<u32>, i64, Option<Part>, usize)> {
    let every = matches!(said(w, 0), "every" | "each");
    let first = (every || said(w, 0) == "on" || !free && matches!(said(w, 0), "for" | "from")) as usize;
    let text = said(w, first);
    let (days, n) = match text {
        "daily" | "everyday" if first == 0 => ((0..7).collect(), 1),
        "day" if every => ((0..7).collect(), 2),
        _ if every && part(text).is_some() => ((0..7).collect(), 1),
        "hourly" if first == 0 => return Some((vec![], 3600, None, 1)),
        "weekly" if first == 0 => return Some((vec![], 7 * DAY, None, 1)),
        _ => { let (days, used) = day_names(tail(w, first), every, free); (days, first + used) }
    };
    if !days.is_empty() {
        let part = part(said(w, n));
        return (!free || first > 0 || text == "daily" || text == "everyday").then_some((days, 0, part, n + part.is_some() as usize));
    }
    if !every { return None; }
    let (seconds, used) = unit(text).map(|seconds| (seconds, 1)).or_else(|| length(tail(w, 1)))?;
    (seconds >= 60).then_some((vec![], seconds, None, 1 + used))
}

/// "tomorrow night", "on friday", "next monday", "the 28th", "5 jan", "january 5th".
fn single(w: &[Word], free: bool) -> Option<(Day, Option<Part>, usize)> {
    let lead = matches!(said(w, 0), "on" | "for" | "by") as usize;
    let word = said(w, lead);
    let (next, this) = (word == "next", word == "this");
    let mut n = lead + (next || this || word == "the") as usize;
    let text = said(w, n);
    let long = text.len() > 5 || !free || next || this || said(w, 0) == "on";
    let day = if text == "tonight" { return Some((Day::Today, Some(Part::Night), n + 1)); }
        else if this && part(text).is_some() { Day::Today }
        else if let Some(day) = weekday(text).filter(|_| long && !text.ends_with("days")) { n += 1; Day::Weekday(day, next) }
        else if next || this { return None; }
        else if text == "today" { n += 1; Day::Today }
        else if text == "tomorrow" { n += 1; Day::Tomorrow }
        else if let Some(month) = month(text) {
            let (day, used) = number(tail(w, n + 1))?;
            n += 1 + used + ordinal(w, n + 1 + used);
            Day::Date(day, Some(month))
        } else {
            let (day, used) = number(tail(w, n))?;
            let th = ordinal(w, n + used);
            n += used + th;
            let of = (said(w, n) == "of") as usize;
            if let Some(month) = month(said(w, n + of)) { n += of + 1; Day::Date(day, Some(month)) }
            else if th > 0 && (!free || matches!(said(w, 0), "on" | "by")) { Day::Date(day, None) }
            else { return None; }
        };
    let part = part(said(w, n));
    Some((day, part, n + part.is_some() as usize))
}

fn ordinal(w: &[Word], n: usize) -> usize { matches!(said(w, n), "st" | "nd" | "rd" | "th") as usize }

/// Read one expression of time at the start of `w` and say how many words it took. Nothing is said twice.
/// Between other words (`free`) a plain number needs "at", a length needs "in" and a short day name "on".
fn piece(w: &[Word], got: &mut Found, free: bool) -> Option<usize> {
    let lead = said(w, 0);
    if got.days.is_empty() && got.every == 0 {
        if let Some((days, every, part, used)) = repeat(w, free) {
            (got.days, got.every, got.part) = (days, every, got.part.or(part));
            return Some(used);
        }
    }
    if lead == "except" {
        let on = 1 + (said(w, 1) == "on") as usize;
        let (not, used) = day_names(tail(w, on), true, free);
        let days: Vec<u32> = got.days.iter().copied().filter(|day| !not.contains(day)).collect();
        if used > 0 && !days.is_empty() { got.days = days; return Some(on + used); }
    }
    if got.part.is_none() {
        let read = match (lead, said(w, 1)) { ("in", "the") => part(said(w, 2)), ("at", "night") => Some(Part::Night), _ => None };
        if read.is_some() { got.part = read; return Some(if lead == "at" { 2 } else { 3 }); }
    }
    if got.day.is_none() {
        if let Some((day, part, used)) = single(w, free) {
            (got.day, got.part) = (Some(day), got.part.or(part));
            return Some(used);
        }
    }
    let skip = (matches!(lead, "at" | "for" | "by" | "around" | "to") || free && matches!(lead, "before" | "after")) as usize;
    let clock = time(tail(w, skip)).filter(|clock| got.time.is_none() && (!free || clock.clear || lead == "at"));
    if got.wait.is_none() && !clock.as_ref().is_some_and(|clock| clock.clear) {
        let skip = (lead == "in" || !free && matches!(lead, "for" | "of" | "to")) as usize;
        if let Some((seconds, used)) = length(tail(w, skip)) {
            let used = skip + used;
            let from_now = said(w, used) == "from" && said(w, used + 1) == "now";
            if !free || lead == "in" || from_now { got.wait = Some(seconds); return Some(used + if from_now { 2 } else { 0 }); }
        }
    }
    let clock = clock?;
    got.time = Some((clock.minute, clock.sure));
    Some(skip + clock.used)
}

// -- what is said ---------------------------------------------------------------------------------------

const ALARM: [&str; 4] = ["Fine. {}. Don't you dare snooze.", "{}. Got it. You'd better actually get up.",
    "Okay, {}. I'll be loud about it.", "{}, then. Not like I'm worried you'll oversleep."];
const TIMER: [&str; 4] = ["{}. I'm countin'.", "Fine. {}, startin' now.", "{}. Don't wander off.",
    "Clock's runnin'. {}, not a second more."];

fn line(lines: &[&str; 4], now: NaiveDateTime, what: &str) -> String { lines[now.minute() as usize % 4].replace("{}", what) }

fn capital(text: &str) -> String {
    let mut rest = text.chars();
    rest.next().map_or(String::new(), |first| first.to_uppercase().chain(rest).collect())
}

fn clock_text(minute: u32, clock24: bool) -> String {
    let (hour, minute) = (minute / 60, minute % 60);
    if clock24 { return format!("{hour}:{minute:02}"); }
    let minute = if minute == 0 { String::new() } else { format!(":{minute:02}") };
    format!("{}{minute} {}", (hour + 11) % 12 + 1, if hour < 12 { "am" } else { "pm" })
}

/// "one hour and thirty minutes"
fn spoken(seconds: i64) -> String {
    let count = |n: usize| if n < 20 { SMALL[n].to_owned() } else if n % 10 == 0 { TENS[n / 10 - 2].to_owned() }
        else { format!("{}-{}", TENS[n / 10 - 2], SMALL[n % 10]) };
    [(seconds / 3600, "hour"), (seconds / 60 % 60, "minute"), (seconds % 60, "second")].iter().filter(|(n, _)| *n > 0)
        .map(|(n, unit)| format!("{} {unit}{}", count(*n as usize), if *n == 1 { "" } else { "s" }))
        .collect::<Vec<_>>().join(" and ")
}

/// "today", "tomorrow", "Friday", "Fri 8 Jan"
fn day_text(day: NaiveDate, now: NaiveDateTime) -> String {
    match (day - now.date()).num_days() {
        0 => "today".to_owned(),
        1 => "tomorrow".to_owned(),
        2..=6 => capital(DAYS[weekday_of(day) as usize]),
        _ => day.format("%a %-d %b").to_string(),
    }
}

fn moment(input: &Value) -> Result<NaiveDateTime, String> {
    let text = input["now"].as_str().unwrap_or_default();
    NaiveDateTime::parse_from_str(text, "%Y-%m-%dT%H:%M")
        .or_else(|_| NaiveDateTime::parse_from_str(text, "%Y-%m-%dT%H:%M:%S%.f")).map_err(|_| "That time couldn't be read.".to_owned())
}

// -- one spoken sentence -----------------------------------------------------------------------------------

const STOP: [&str; 6] = ["stop it?", "im up|awake", "i am up|awake", "shut up", "be quiet", "quiet"];
const LIST: [&str; 6] = [
    "whens|whats my|the next? alarm set? for?",
    "when|what is my|the next? alarm set? for?",
    "what time is my|the next? alarm set? for?",
    "what|which alarms|timers do i have set|on|running?",
    "how long|much time? is? left on|for my|the timer|timers",
    "show|list me? all? my|the? alarms|timers",
];

pub fn clock(input: &Value) -> Result<Value, String> {
    let now = moment(input)?;
    let text = input["text"].as_str().unwrap_or_default();
    // Commands are short, and half of a long sentence could read as one nobody gave.
    if text.chars().nth(300).is_some() { return Ok(Value::Null); }
    let all = words(text);
    let mut w = tail(&all, manners(&all));
    while let [rest @ .., last] = w {
        w = match last.text.as_str() {
            "please" | "thanks" | "mate" => rest,
            "you" if rest.last().is_some_and(|word| word.text == "thank") => &rest[..rest.len() - 1],
            _ => break,
        };
    }
    let ringing = input["ringing"] == true;
    if ringing {
        if stops(w) { return Ok(json!({"do":"stop"})); }
        if let Some(answer) = snooze(w) { return Ok(answer); }
    }
    if LIST.iter().any(|pattern| fits(w, pattern)) {
        let timer = w.iter().any(|word| word.text.starts_with("timer"));
        return Ok(json!({"do":"list","what":if timer { "timer" } else { "alarm" }}));
    }
    Ok(cancel(w, now, ringing).or_else(|| set(w, text, now, input["clock24"] == true)).unwrap_or(Value::Null))
}

/// "stop", "ok I'm up", "stop, stop!"
fn stops(mut w: &[Word]) -> bool {
    let mut heard = false;
    while !w.is_empty() {
        let Some(used) = (1..=3).rev().find(|n| *n <= w.len() && STOP.iter().any(|pattern| fits(&w[..*n], pattern))) else { return false };
        heard = true;
        w = tail(w, used);
        w = tail(w, manners(w));
    }
    heard
}

/// "snooze", "snooze for 5 minutes", "five more minutes"
fn snooze(w: &[Word]) -> Option<Value> {
    let named = said(w, 0) == "snooze";
    if named && w.len() == 1 { return Some(json!({"do":"snooze","minutes":null})); }
    let start = if named { 1 + matches!(said(w, 1), "for") as usize } else { 0 };
    let more = |word: &Word| matches!(word.text.as_str(), "more" | "another");
    if !named && !w.iter().any(more) { return None; }
    let rest: Vec<Word> = tail(w, start).iter().filter(|word| !more(word))
        .map(|word| Word { text: word.text.clone(), ..*word }).collect();
    let (seconds, _) = length(&rest).filter(|(_, used)| *used == rest.len())?;
    Some(json!({"do":"snooze","minutes":((seconds + 59) / 60).clamp(1, 720)}))
}

/// Can these words be a name, as in "pasta timer"? Not in "add 5 minutes to the timer" or "my fire alarm".
fn name(w: &[Word]) -> bool {
    (1..4).contains(&w.len()) && w.iter().all(|word| !matches!(word.text.as_str(), "to" | "the" | "a" | "an" | "my" | "on" | "of" | "for"
        | "from" | "in" | "at" | "off" | "and" | "or" | "is" | "was" | "it" | "i" | "you" | "not" | "no" | "before" | "after" | "later" | "more"))
}

/// "cancel my alarm", "turn the 7 am alarm off", "delete all alarms", "cancel the 10 minute timer"
fn cancel(mut w: &[Word], now: NaiveDateTime, ringing: bool) -> Option<Value> {
    let verb = match (said(w, 0), said(w, 1)) {
        ("cancel" | "delete" | "remove" | "stop" | "clear", _) => 1,
        ("turn" | "switch", "off") => 2,
        ("turn" | "switch", _) if w.last().is_some_and(|word| word.text == "off") => { w = &w[..w.len() - 1]; 1 }
        _ => return None,
    };
    let (mut n, mut all) = (verb, false);
    while matches!(said(w, n), "all" | "every" | "of" | "my" | "the") {
        all |= matches!(said(w, n), "all" | "every");
        n += 1;
    }
    let its = n > verb;
    let mut got = Found::default();
    n += piece(tail(w, n), &mut got, false).unwrap_or_default();
    let noun = (n..w.len()).find(|n| matches!(said(w, *n), "alarm" | "alarms" | "timer" | "timers"))?;
    let what = if said(w, noun).starts_with("timer") { "timer" } else { "alarm" };
    all |= said(w, noun).ends_with('s');
    let named = noun > n;
    if named && !(name(&w[n..noun]) && what == "timer" && (its || got.wait.is_some())) { return None; }
    n = noun + 1;
    while n < w.len() { n += piece(tail(w, n), &mut got, false)?; }
    let timed = got.time.is_some();
    if got.day.is_some() || got.every > 0 || !got.days.is_empty() || got.part.is_some() && !timed { return None; }
    if what == "timer" && timed || what == "alarm" && got.wait.is_some() || all && (named || got.wait.is_some()) { return None; }
    // While it rings, "turn off the alarm" means the noise, not tomorrow's alarm.
    if ringing && !all && !timed { return Some(json!({"do":"stop"})); }
    // shortcut: the answer has no room for a timer's length or name, so either means the one timer that is running
    Some(json!({"do":"cancel","what":what,"minute":got.minute(now, true),"all":all && !timed}))
}

/// "set an alarm for 7:30", "wake me up in 20 minutes", "start a 5 minute pasta timer"
fn set(w: &[Word], text: &str, now: NaiveDateTime, clock24: bool) -> Option<Value> {
    let mut got = Found::default();
    let mut label: Option<Range<usize>> = None;
    let mut timer = false;
    let mut n = 2 + (said(w, 2) == "up") as usize;
    if !(said(w, 0) == "wake" && said(w, 1) == "me") {
        let verb = matches!(said(w, 0), "set" | "make" | "create" | "add" | "start" | "put" | "give");
        n = verb as usize;
        if verb && matches!(said(w, n), "up" | "me") { n += 1; }
        // "an hour timer" needs its "an", "a 10 minute timer" does not.
        let mut article = false;
        let mut before = piece(tail(w, n), &mut got, false);
        if before.is_none() {
            article = matches!(said(w, n), "a" | "an" | "another" | "new") || verb && matches!(said(w, n), "my" | "the");
            n += article as usize;
            n += (article && said(w, n) == "new") as usize;
            before = piece(tail(w, n), &mut got, false);
        }
        n += before.unwrap_or_default();
        let noun = (n..w.len()).find(|n| matches!(said(w, *n), "alarm" | "timer"))?;
        if noun > n {
            if !name(&w[n..noun]) || !(verb && article || got.wait.is_some()) { return None; }
            label = Some(n..noun);
        }
        timer = said(w, noun) == "timer";
        n = noun + 1;
    }
    details(w, n, &mut got, &mut label)?;
    let label = label.map_or("", |name| &text[w[name.start].from..w[name.end - 1].to]);
    if let Some(seconds) = got.wait {
        let only = got.time.is_none() && got.part.is_none() && got.day.is_none() && got.days.is_empty() && got.every == 0;
        return (only && (1..=DAY).contains(&seconds)).then(||
            json!({"do":"timer","seconds":seconds,"label":label,"say":line(&TIMER, now, &capital(&spoken(seconds)))}));
    }
    let repeats = !got.days.is_empty();
    if timer || got.every > 0 || repeats && got.day.is_some() { return None; }
    let minute = got.minute(now, repeats || w.iter().any(|word| word.text == "wake"))?;
    // "today" and "tonight" are simply the next time that clock comes round.
    let day = got.day.filter(|day| *day != Day::Today);
    let at = next_on(now, minute, |date| day.is_none_or(|day| day.fits(date, now.date())))?;
    let clock = clock_text(minute, clock24);
    let when = if repeats { format!("{clock} {}", often(&got.days)) } else {
        match (at.date() - now.date()).num_days() {
            0 => clock,
            1 => format!("{clock} tomorrow"),
            _ => format!("{clock} on {}", day_text(at.date(), now)),
        }
    };
    Some(json!({"do":"alarm","minute":minute,"days":got.days,"date":day.map(|_| at.date().to_string()),"label":label,
        "say":line(&ALARM, now, &when)}))
}

/// Behind "alarm" there may only be times, days and one name ("called gym", "to take the bread out").
fn details(w: &[Word], mut n: usize, got: &mut Found, label: &mut Option<Range<usize>>) -> Option<()> {
    while n < w.len() {
        if let Some(used) = piece(tail(w, n), got, false) { n += used; continue; }
        if said(w, n) == "to" && said(w, n + 1) == "go" && said(w, n + 2) == "off" { n += 3; continue; }
        let named = matches!(said(w, n), "called" | "named");
        // "set the 7 am alarm to 8" names no alarm "8".
        if label.is_some() || !named && (!matches!(said(w, n), "to" | "for") || time(tail(w, n + 1)).is_some()) { return None; }
        // The shortest name that leaves only times behind it.
        let (end, rest) = (n + 2..=w.len()).find_map(|end| {
            let (mut rest, mut at) = (got.clone(), end);
            while at < w.len() { at += piece(tail(w, at), &mut rest, false)?; }
            Some((end, rest))
        })?;
        *label = Some(n + 1..end);
        *got = rest;
        return Some(());
    }
    Some(())
}

/// "every day", "on weekdays", "every Monday and Friday"
fn often(days: &[u32]) -> String {
    match days {
        [0, 1, 2, 3, 4, 5, 6] => "every day".to_owned(),
        [0, 1, 2, 3, 4] => "on weekdays".to_owned(),
        [5, 6] => "on weekends".to_owned(),
        _ => {
            let names: Vec<_> = days.iter().map(|day| capital(DAYS[*day as usize])).collect();
            format!("every {}", names.join(" and "))
        }
    }
}

// -- a reminder typed into a box ----------------------------------------------------------------------------

pub fn when(input: &Value) -> Result<Value, String> {
    let now = moment(input)?;
    let text: String = input["text"].as_str().unwrap_or_default().trim().chars().take(500).collect();
    let w = words(&text);
    let polite = manners(&w);
    let first = if said(&w, polite) == "remind" && said(&w, polite + 1) == "me" { polite + 2 } else { 0 };
    let mut got = Found::default();
    let mut gone = vec![];
    let mut n = first;
    while n < w.len() {
        let Some(used) = piece(tail(&w, n), &mut got, true) else { n += 1; continue };
        gone.push(w[n].from..w[n + used - 1].to);
        n += used;
    }
    let at = if gone.is_empty() { None } else { got.moment(now) };
    if at.is_none() { gone.clear(); }
    let every = match got.days.len() { 0 => got.every, 7 => DAY, _ => 7 * DAY };
    let start = if first > 0 { w[first - 1].to } else { 0 };
    let write = |at: NaiveDateTime| at.format("%Y-%m-%dT%H:%M").to_string();
    let mut answer = json!({"title":title(&text, start, &gone), "at":at.map(write), "every":if at.is_some() { every } else { 0 }});
    // One reminder comes back after one length of time: "mondays and fridays" are two weekly ones.
    if at.is_some() && (2..7).contains(&got.days.len()) {
        let mut all: Vec<_> = got.days.iter().filter_map(|day| Found { days: vec![*day], ..got.clone() }.moment(now)).collect();
        all.sort();
        answer["also"] = all.into_iter().skip(1).map(write).collect();
    }
    Ok(answer)
}

/// The user's words without the ones that told the time.
fn title(text: &str, start: usize, gone: &[Range<usize>]) -> String {
    let mut kept = String::new();
    let mut from = start;
    for gap in gone.iter().cloned().chain([text.len()..text.len()]) {
        let part = text[from..gap.start].trim();
        if !kept.is_empty() && !part.is_empty() && !part.starts_with([',', '.', ';', ':', '!', '?', ')']) { kept.push(' '); }
        kept.push_str(part);
        from = gap.end;
    }
    let edge = |c: char| c.is_whitespace() || matches!(c, ',' | '.' | ';' | ':' | '-' | '–' | '—');
    let mut title = kept.trim_matches(edge);
    // "tomorrow at 9 to call mom", but not the user's own "to do list"
    if !text.starts_with(title) {
        title = ["to ", "that ", "about "].iter().find_map(|word| title.strip_prefix(word)).unwrap_or(title).trim_start();
    }
    if !title.is_empty() { return title.to_owned(); }
    let rest = text[start..].trim_matches(edge);
    if rest.is_empty() { text } else { rest }.to_owned()
}

// -- the list of alarms -----------------------------------------------------------------------------------------

pub fn alarms(input: &Value) -> Result<Value, String> {
    let now = moment(input)?;
    let clock24 = input["clock24"] == true;
    let mut items = vec![];
    for alarm in input["items"].as_array().ok_or("The list of alarms is incomplete.")? {
        let mut item = alarm.as_object().ok_or("The list of alarms is incomplete.")?.clone();
        let minute = alarm["minute"].as_u64().filter(|minute| *minute < 1440).map(|minute| minute as u32);
        let mut days: Vec<u32> = alarm["days"].as_array().into_iter().flatten()
            .filter_map(Value::as_u64).filter(|day| *day < 7).map(|day| day as u32).collect();
        days.sort();
        days.dedup();
        let date = alarm["date"].as_str().and_then(|date| date.parse::<NaiveDate>().ok()).filter(|_| days.is_empty());
        let next = minute.filter(|_| alarm["on"] == true).and_then(|minute| next_on(now, minute, |day|
            date.is_none_or(|date| date == day) && (days.is_empty() || days.contains(&weekday_of(day)))));
        let repeats = match (days.as_slice(), date) {
            ([], None) => "Once".to_owned(),
            ([], Some(date)) => date.format("%a %-d %b").to_string(),
            ([0, 1, 2, 3, 4, 5, 6], _) => "Every day".to_owned(),
            ([0, 1, 2, 3, 4], _) => "Weekdays".to_owned(),
            ([5, 6], _) => "Weekends".to_owned(),
            (days, _) => days.iter().map(|day| capital(&DAYS[*day as usize][..3])).collect::<Vec<_>>().join(", "),
        };
        item.insert("next".into(), json!(next.map(|at| at.format("%Y-%m-%dT%H:%M").to_string())));
        item.insert("in".into(), json!(next.map_or(String::new(), |at| left((at - now).num_minutes()))));
        item.insert("repeats".into(), json!(repeats));
        items.push((minute, next, Value::Object(item)));
    }
    items.sort_by_key(|(minute, ..)| *minute);
    let next = items.iter().filter_map(|(minute, at, item)| Some((at.as_ref()?, minute.as_ref()?, item))).min_by_key(|(at, ..)| *at);
    let summary = next.map_or("No alarm is on.".to_owned(), |(at, minute, item)| {
        let label = item["label"].as_str().map(str::trim).filter(|label| !label.is_empty()).map_or(String::new(), |label| format!(" ({label})"));
        format!("Next alarm: {} {}{label}.", day_text(at.date(), now), clock_text(*minute, clock24))
    });
    let next = next.map(|(.., item)| item.clone());
    Ok(json!({"next":next, "summary":summary, "items":items.into_iter().map(|(.., item)| item).collect::<Vec<_>>()}))
}

/// "7 h 26 min", from two days on "3 days"
fn left(minutes: i64) -> String {
    match (minutes / 60, minutes % 60) {
        (0, 0) => "less than a minute".to_owned(),
        (0, minutes) => format!("{minutes} min"),
        (hours, _) if hours >= 48 => format!("{} days", (hours + 12) / 24),
        (hours, 0) => format!("{hours} h"),
        (hours, minutes) => format!("{hours} h {minutes} min"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn hear(text: &str, now: &str, ringing: bool) -> String {
        let answer = clock(&json!({"text":text,"now":now,"clock24":true,"ringing":ringing})).unwrap();
        let Some(action) = answer["do"].as_str() else { return "-".to_owned() };
        let keys: &[&str] = match action {
            "alarm" => &["minute", "days", "date", "label"],
            "timer" => &["seconds", "label"],
            "cancel" => &["what", "minute", "all"],
            "list" => &["what"],
            "snooze" => &["minutes"],
            _ => &[],
        };
        keys.iter().fold(action.to_owned(), |line, key| format!("{line} {}", answer[key])).replace(['"'], "")
    }

    #[test]
    fn understands_alarms_and_timers() {
        for (text, wanted) in [
            ("set an alarm for 7:30", "alarm 450 [] null "),
            ("Set an alarm for 7.30.", "alarm 450 [] null "),
            ("set an alarm for 7 30 am", "alarm 450 [] null "),
            ("alarm at half past seven", "alarm 450 [] null "),
            ("alarm at quarter to eight", "alarm 465 [] null "),
            ("alarm at seven thirty p.m.", "alarm 1170 [] null "),
            ("alarm at noon", "alarm 720 [] null "),
            ("set an alarm for midnight", "alarm 0 [] null "),
            ("alarm at 19:00", "alarm 1140 [] null "),
            ("set an alarm for 10", "alarm 1320 [] null "),
            ("set my alarm to 7", "alarm 420 [] null "),
            ("alarm at six thirty tomorrow", "alarm 390 [] 2026-12-23 "),
            ("wake me up at 7", "alarm 420 [] null "),
            ("Hey mate, could you please wake me up at 7 a.m.?", "alarm 420 [] null "),
            ("wake me at 6:45 on weekdays", "alarm 405 [0,1,2,3,4] null "),
            ("wake me up at 9 on weekends please", "alarm 540 [5,6] null "),
            ("alarm every day at 8", "alarm 480 [0,1,2,3,4,5,6] null "),
            ("alarm at 9 on mondays", "alarm 540 [0] null "),
            ("alarm at 4 every day", "alarm 240 [0,1,2,3,4,5,6] null "),
            ("set an alarm for 7 every monday and friday called Gym", "alarm 420 [0,4] null Gym"),
            ("set an alarm called gym for 7 every monday", "alarm 420 [0] null gym"),
            ("set an alarm for 6:30 to take the bread out", "alarm 390 [] null take the bread out"),
            ("set an alarm on friday at 8", "alarm 480 [] 2026-12-25 "),
            ("set an alarm for 3 on friday", "alarm 900 [] 2026-12-25 "),
            ("set an alarm for 12 tomorrow", "alarm 720 [] 2026-12-23 "),
            ("set an alarm for 11 tonight", "alarm 1380 [] null "),
            ("set an alarm for 7 monday to friday", "alarm 420 [0,1,2,3,4] null "),
            ("alarm at 7 mon-fri", "alarm 420 [0,1,2,3,4] null "),
            ("set an alarm from friday to monday at 9 called shop", "alarm 540 [0,4,5,6] null shop"),
            ("wake me up every day except sunday at 8", "alarm 480 [0,1,2,3,4,5] null "),
            ("wake me up every day at 8 except on saturday and sunday", "alarm 480 [0,1,2,3,4] null "),
            ("set an alarm for 730", "alarm 450 [] null "),
            ("alarm 1930", "alarm 1170 [] null "),
            ("wake me up at 645 tomorrow", "alarm 405 [] 2026-12-23 "),
            ("set a timer for 300 seconds", "timer 300 "),
            ("set a timer for 10 minutes", "timer 600 "),
            ("10 minute timer", "timer 600 "),
            ("start a 5 minute pasta timer", "timer 300 pasta"),
            ("timer 90 seconds", "timer 90 "),
            ("set a timer for an hour and a half", "timer 5400 "),
            ("timer for twenty five minutes", "timer 1500 "),
            ("half an hour timer", "timer 1800 "),
            ("wake me up in 20 minutes", "timer 1200 "),
            ("set an alarm in 45 minutes", "timer 2700 "),
            ("cancel my alarm", "cancel alarm null false"),
            ("turn off the 7 am alarm", "cancel alarm 420 false"),
            ("cancel the alarm for 7:30", "cancel alarm 450 false"),
            ("turn my alarm off", "cancel alarm null false"),
            ("switch the 7 am alarm off", "cancel alarm 420 false"),
            ("turn all alarms off", "cancel alarm null true"),
            ("cancel the 10 minute timer", "cancel timer null false"),
            ("stop the pasta timer", "cancel timer null false"),
            ("delete all alarms", "cancel alarm null true"),
            ("stop the timer", "cancel timer null false"),
            ("when is my next alarm", "list alarm"),
            ("What alarms do I have?", "list alarm"),
            ("how long is left on my timer", "list timer"),
        ] {
            assert_eq!(hear(text, "2026-12-22T21:04", false), wanted, "{text}");
        }
        assert_eq!(hear("wake me tomorrow at 7", "2026-12-31T23:59", false), "alarm 420 [] 2027-01-01 ");
        assert_eq!(hear("alarm at 7 tomorrow", "2028-02-28T08:00", false), "alarm 420 [] 2028-02-29 ");
        assert_eq!(hear("alarm at 7:30", "2026-12-22T07:30", false), "alarm 1170 [] null ");
    }

    #[test]
    fn leaves_ordinary_talk_alone() {
        for text in ["my alarm didn't go off at 7", "the fire alarm was loud", "how do alarms work?", "remind me at 7 to set an alarm",
            "I woke up at 7", "set the table for 7", "what time is it", "set an alarm", "set a timer", "wake me up", "alarm", "",
            "set an alarm for 7 people", "add 5 minutes to the timer", "set off the alarm at 7", "set the 7 am alarm to 8",
            "wake me up when it's 7", "wake me up at 7 or 8", "don't set an alarm for 7", "I set an alarm for 7", "alarm at 25:00",
            "turn off the lights", "stop talking about alarms", "set a timer for 3 days", "set an alarm for 760", "set an alarm for 2400",
            "stop setting timers", "cancel the gym alarm", "cancel all pasta timers", "turn the lights off", "every day except sunday",
            "wake me up at 7 if it rains", "a timer went off 10 minutes ago", "stop", "I'm up", "snooze", "five more minutes", "🕖 7:30 ⏰"] {
            assert_eq!(hear(text, "2026-12-22T21:04", false), "-", "{text}");
        }
        assert_eq!(hear(&format!("set an alarm for 7 to {}", "ở ".repeat(200)), "2026-12-22T21:04", false), "-");
    }

    #[test]
    fn listens_for_stop_and_snooze_only_while_ringing() {
        for (text, wanted) in [("stop", "stop"), ("Stop it!", "stop"), ("I’m up", "stop"), ("i'm awake", "stop"), ("ok i'm up", "stop"),
            ("shut up", "stop"), ("be quiet", "stop"), ("stop, stop, please", "stop"), ("turn off the alarm", "stop"), ("turn the alarm off", "stop"), ("stop the pasta timer", "stop"),
            ("snooze", "snooze null"), ("snooze for 5 minutes", "snooze 5"), ("five more minutes", "snooze 5"),
            ("cancel all alarms", "cancel alarm null true"), ("I'm up to something", "-"), ("stop the music", "-"), ("ok", "-")] {
            assert_eq!(hear(text, "2026-12-22T07:30", true), wanted, "{text}");
        }
    }

    #[test]
    fn answers_in_her_voice() {
        let say = |text: &str, now: &str, clock24: bool| clock(&json!({"text":text,"now":now,"clock24":clock24})).unwrap()["say"].as_str().unwrap().to_owned();
        assert_eq!(say("set an alarm for 7:30", "2026-12-22T21:04", true), "Fine. 7:30 tomorrow. Don't you dare snooze.");
        assert_eq!(say("set an alarm for 7 on friday", "2026-12-22T21:06", false), "Okay, 7 am on Friday. I'll be loud about it.");
        assert_eq!(say("alarm every monday and friday at 19:05", "2026-12-22T21:05", false), "7:05 pm every Monday and Friday. Got it. You'd better actually get up.");
        assert_eq!(say("10 minute timer", "2026-12-22T21:04", true), "Ten minutes. I'm countin'.");
        assert_eq!(say("timer for 1 hour 25 minutes", "2026-12-22T21:05", true), "Fine. One hour and twenty-five minutes, startin' now.");
    }

    #[test]
    fn finds_the_time_in_a_reminder() {
        let day = "2026-12-22T10:00";
        for (text, now, title, at, every) in [
            ("call mom tomorrow at 6pm", day, "call mom", "2026-12-23T18:00", 0),
            ("in 20 minutes take the laundry out", day, "take the laundry out", "2026-12-22T10:20", 0),
            ("in 20 minutes take the laundry out", "2026-12-31T23:50:09.5", "take the laundry out", "2027-01-01T00:10", 0),
            ("stretch every hour", day, "stretch", "2026-12-22T11:00", 3600),
            ("take vitamins every day at 8", day, "take vitamins", "2026-12-23T08:00", 86400),
            ("trash every monday evening", day, "trash", "2026-12-28T19:00", 604800),
            ("call home every friday at 4", day, "call home", "2026-12-25T16:00", 604800),
            ("water the plants on friday", day, "water the plants", "2026-12-25T09:00", 0),
            ("dinner tonight", day, "dinner", "2026-12-22T20:00", 0),
            ("dinner tonight", "2026-12-22T21:04", "dinner", "2026-12-22T22:04", 0),
            ("this evening", day, "this evening", "2026-12-22T19:00", 0),
            ("tomorrow", "2027-02-28T10:00", "tomorrow", "2027-03-01T09:00", 0),
            ("tomorrow", "2028-02-28T10:00", "tomorrow", "2028-02-29T09:00", 0),
            ("next monday 10am", day, "next monday 10am", "2026-12-28T10:00", 0),
            ("pay rent on the 28th", day, "pay rent", "2026-12-28T09:00", 0),
            ("pay rent on the 31st", "2027-02-01T10:00", "pay rent", "2027-03-31T09:00", 0),
            ("dentist 5 jan 14:30", day, "dentist", "2027-01-05T14:30", 0),
            ("cake feb 29th", day, "cake", "2028-02-29T09:00", 0),
            ("Hey mate, remind me to Call Bob, tomorrow at 9.", day, "Call Bob", "2026-12-23T09:00", 0),
            ("remind me at 6 p.m. to feed the cat", day, "feed the cat", "2026-12-22T18:00", 0),
            ("call Bố at 9", day, "call Bố", "2026-12-22T21:00", 0),
            ("standup at 14:30", "2026-12-22T14:30", "standup", "2026-12-23T14:30", 0),
            ("họp 7h30", day, "họp", "2026-12-22T19:30", 0),
            ("walk for 20 minutes at noon", day, "walk for 20 minutes", "2026-12-22T12:00", 0),
        ] {
            let found = when(&json!({"text":text,"now":now})).unwrap();
            assert_eq!(found, json!({"title":title,"at":at,"every":every}), "{text}");
        }
        for text in ["buy 7 apples", "to do list", "sit in the sun", "lunch on 31 feb", "read 20 minutes", ""] {
            assert_eq!(when(&json!({"text":text,"now":day})).unwrap(), json!({"title":text,"at":null,"every":0}));
        }
        assert_eq!(when(&json!({"text":"Remind me to buy milk","now":day})).unwrap()["title"], "buy milk");
        for (text, title, at, also) in [
            ("gym every monday and friday at 8pm", "gym", "2026-12-25T20:00", json!(["2026-12-28T20:00"])),
            ("take vitamins every weekday at 8", "take vitamins", "2026-12-23T08:00", json!(["2026-12-24T08:00","2026-12-25T08:00","2026-12-28T08:00","2026-12-29T08:00"])),
            ("study every day except mon-fri", "study", "2026-12-26T09:00", json!(["2026-12-27T09:00"])),
        ] {
            assert_eq!(when(&json!({"text":text,"now":day})).unwrap(), json!({"title":title,"at":at,"every":604800,"also":also}), "{text}");
        }
        assert_eq!(when(&json!({"text":"fair monday to friday","now":day})).unwrap(), json!({"title":"fair to friday","at":"2026-12-28T09:00","every":0}));
    }

    #[test]
    fn works_out_the_next_ring() {
        let alarm = |minute: u32, days: Value, on: bool, date: Value| json!({"id":minute,"minute":minute,"days":days,"label":"Class","on":on,"date":date});
        let list = |now: &str, items: Vec<Value>| alarms(&json!({"items":items,"now":now,"clock24":true})).unwrap();
        let brief = |item: &Value| format!("{} | {} | {}", item["next"].as_str().unwrap_or("-"), item["in"].as_str().unwrap(), item["repeats"].as_str().unwrap());
        for (now, minute, days, on, date, wanted) in [
            ("2026-12-23T00:04", 450, json!([0,1,2,3,4]), true, json!(null), "2026-12-23T07:30 | 7 h 26 min | Weekdays"),
            ("2026-12-25T07:30", 450, json!([4,3,2,1,0]), true, json!(null), "2026-12-28T07:30 | 3 days | Weekdays"),
            ("2026-12-22T07:04", 450, json!([]), true, json!(null), "2026-12-22T07:30 | 26 min | Once"),
            ("2026-12-22T07:30:01", 450, json!([]), true, json!(null), "2026-12-23T07:30 | 23 h 59 min | Once"),
            ("2026-12-31T23:59:30", 0, json!([0,1,2,3,4,5,6]), true, json!(null), "2027-01-01T00:00 | less than a minute | Every day"),
            ("2026-12-22T07:30", 450, json!([]), true, json!("2026-12-25"), "2026-12-25T07:30 | 3 days | Fri 25 Dec"),
            ("2026-12-25T07:30", 450, json!([]), true, json!("2026-12-25"), "- |  | Fri 25 Dec"),
            ("2026-12-22T07:00", 450, json!([0,2]), false, json!(null), "- |  | Mon, Wed"),
            ("2026-12-26T05:30", 450, json!([5,6]), true, json!(null), "2026-12-26T07:30 | 2 h | Weekends"),
            ("2026-12-26T05:30", 9999, json!("odd"), true, json!("odd"), "- |  | Once"),
        ] {
            assert_eq!(brief(&list(now, vec![alarm(minute, days, on, date)])["items"][0]), wanted, "{now} {minute}");
        }
        let all = list("2026-12-22T21:00", vec![alarm(1200, json!([]), true, json!(null)), alarm(450, json!([]), true, json!(null)), alarm(60, json!([]), false, json!(null))]);
        assert_eq!(all["items"].as_array().unwrap().iter().map(|item| item["id"].as_u64().unwrap()).collect::<Vec<_>>(), [60, 450, 1200]);
        assert_eq!((all["next"]["id"].as_u64(), all["summary"].as_str()), (Some(450), Some("Next alarm: tomorrow 7:30 (Class).")));
        assert_eq!(list("2026-12-22T21:00", vec![]), json!({"items":[],"next":null,"summary":"No alarm is on."}));
        assert!(alarms(&json!({"items":null,"now":"2026-12-22T21:00"})).is_err() && clock(&json!({"text":"stop","now":"soon"})).is_err());
    }

    #[test]
    fn odd_sentences_never_panic_and_reminders_are_always_ahead() {
        let some: Vec<&str> = "set an alarm timer for at in on every next the a half past to quarter and 7 30 7:30 99999 0.5 1h30 am a m p. 28 th feb \
            monday sundays tomorrow tonight today hour minutes weeks 9999 wake me up remind called snooze more stop cancel all noon turn off pasta except mon-fri every 730 ’ é 🕖 İ ۷ - . , : '".split(' ').collect();
        let (now, mut seed) = ("2026-12-31T23:59:59.9", 7u64);
        for _ in 0..40_000 {
            let mut pick = || { seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); (seed >> 33) as usize };
            let text = (0..pick() % 9).map(|_| some[pick() % some.len()]).collect::<Vec<_>>().join(if pick() % 5 == 0 { "" } else { " " });
            for ringing in [true, false] { clock(&json!({"text":text,"now":now,"ringing":ringing})).unwrap(); }
            let found = when(&json!({"text":text,"now":now})).unwrap();
            assert!(found["at"].as_str().is_none_or(|at| at > "2026-12-31T23:59"), "{text}: {found}");
            assert!(found["every"] == 0 || found["every"].as_i64() >= Some(60), "{text}: {found}");
        }
    }
}
