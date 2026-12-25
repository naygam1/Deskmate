//! One calendar for the PC, the Android home widgets and the full planner.
//! The adapters convert notification timestamps using their OS time zone.
use chrono::{Datelike, Days, NaiveDate, NaiveTime, Timelike};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::cmp::Reverse;
use std::collections::BTreeMap;

#[derive(Deserialize)]
struct Range {
    first: String,
    days: usize,
    routines: Vec<Value>,
    reminders: Vec<Reminder>,
    #[serde(default)]
    hidden: Vec<String>,
    reminder_minutes: u32,
}

#[derive(Deserialize)]
struct Reminder {
    row: Value,
    day: String,
    minute: u32,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Entry<'a> {
    row: &'a Value,
    day: String,
    start: u32,
    end: u32,
    all_day: bool,
    reminder: bool,
    lane: usize,
    lanes: usize,
    span: usize,
}

impl<'a> Entry<'a> {
    fn new(row: &'a Value, day: NaiveDate, start: u32, end: u32) -> Self {
        Self { row, day: day.to_string(), start, end, all_day: false, reminder: false, lane: 0, lanes: 1, span: 1 }
    }
}

fn minute(value: &Value) -> Option<u32> {
    let text = value.as_str()?;
    let time = NaiveTime::parse_from_str(text, "%H:%M")
        .or_else(|_| NaiveTime::parse_from_str(text, "%H:%M:%S%.f")).ok()?;
    Some(time.hour() * 60 + time.minute())
}

fn occurs(row: &Value, first: NaiveDate, day: NaiveDate) -> bool {
    if day < first { return false; }
    match row["repeat"].as_str().unwrap_or("Once") {
        "Once" => first == day,
        "Daily" => true,
        "Weekly" => match row["weekdays"].as_array() {
            Some(days) if !days.is_empty() => {
                let weekday = day.weekday().num_days_from_monday();
                days.iter().any(|n| *n == weekday)
            }
            _ => first.weekday() == day.weekday(),
        },
        "Monthly" => first.day() == day.day(),
        _ => false,
    }
}

/// Entries that touch get lanes side by side; each one reaches over the lanes that stay free next to it.
/// `least` is how long the shortest entry is drawn, in minutes: it takes that room here too.
fn layout(entries: &mut [Entry], least: u32) {
    entries.sort_by(|a, b| {
        (!a.all_day, a.start, Reverse(a.end), a.row["title"].as_str())
            .cmp(&(!b.all_day, b.start, Reverse(b.end), b.row["title"].as_str()))
    });
    let last = |item: &Entry| item.end.max(item.start + least);
    let settle = |crowd: &mut [Entry], lanes: usize| for index in 0..crowd.len() {
        let (item, end) = (&crowd[index], last(&crowd[index]));
        let next = crowd.iter().filter(|other| other.lane > item.lane && other.start < end && last(other) > item.start)
            .map(|other| other.lane).min().unwrap_or(lanes);
        crowd[index].span = next - item.lane;
        crowd[index].lanes = lanes;
    };
    let mut ends: Vec<u32> = vec![];
    let mut group = entries.partition_point(|item| item.all_day);
    for index in group..entries.len() {
        let start = entries[index].start;
        if ends.iter().all(|end| *end <= start) {
            settle(&mut entries[group..index], ends.len());
            group = index;
            ends.clear();
        }
        let lane = ends.iter().position(|end| *end <= start).unwrap_or(ends.len());
        if lane == ends.len() { ends.push(0); }
        entries[index].lane = lane;
        ends[lane] = last(&entries[index]);
    }
    settle(&mut entries[group..], ends.len());
}

pub fn calendar(input: Value) -> Result<Value, String> {
    let range: Range = serde_json::from_value(input).map_err(|e| e.to_string())?;
    let from: NaiveDate = range.first.parse().map_err(|_| "Choose a valid date.")?;
    let mut entries = BTreeMap::new();
    for n in 0..range.days.clamp(1, 62) {
        let date = from.checked_add_days(Days::new(n as u64)).ok_or("Date outside calendar")?;
        entries.insert(date, Vec::new());
    }
    let hidden = |name: &str| range.hidden.iter().any(|s| s == name);
    for row in &range.routines {
        if hidden(row["color"].as_str().unwrap_or("Personal")) { continue; }
        let Some(first) = row["first"].as_str().and_then(|s| s.parse().ok()) else { continue };
        let all_day = row["all_day"].as_bool().unwrap_or(false);
        let (start, end) = if all_day { (0, 1440) } else {
            let (Some(start), Some(end)) = (minute(&row["start"]), minute(&row["end"])) else { continue };
            (start, end)
        };
        for (&date, list) in &mut entries {
            if end < start && end > 0 {
                if let Some(previous) = date.pred_opt().filter(|d| occurs(row, first, *d)) {
                    list.push(Entry::new(row, previous, 0, end));
                }
            }
            if occurs(row, first, date) {
                let mut entry = Entry::new(row, date, start, if end < start {1440} else {end});
                entry.all_day = all_day;
                list.push(entry);
            }
        }
    }
    if !hidden("Reminders") {
        for reminder in &range.reminders {
            let Ok(date) = reminder.day.parse::<NaiveDate>() else { continue };
            let Some(list) = entries.get_mut(&date) else { continue };
            let start = reminder.minute;
            if start >= 1440 || reminder.row["status"].as_str().unwrap_or("pending") != "pending" { continue; }
            let mut entry = Entry::new(&reminder.row, date, start, (start + range.reminder_minutes.clamp(1, 1440)).min(1440));
            entry.reminder = true;
            list.push(entry);
        }
    }
    let mut result = serde_json::Map::new();
    for (date, mut items) in entries {
        layout(&mut items, range.reminder_minutes.clamp(1, 1440));
        result.insert(date.to_string(), serde_json::to_value(items).map_err(|e| e.to_string())?);
    }
    Ok(Value::Object(result))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    #[test]
    fn carries_overnight_and_resets_width_when_group_ends() {
        let days = calendar(json!({
            "first":"2024-03-01", "days":1, "reminder_minutes":20,
            "routines":[
                {"first":"2024-02-29","start":"23:00","end":"02:00"},
                {"first":"2024-03-01","start":"02:00","end":"03:00"},
                {"first":"2024-03-01","all_day":true},
                {"first":"2024-01-31","all_day":true,"repeat":"Monthly"},
                {"first":"2024-01-01","all_day":true,"color":"Work","repeat":"Daily"}
            ], "hidden":["Work"],
            "reminders":[{"day":"2024-03-01","minute":90,"row":{"title":"test"}}]
        })).unwrap();
        let items = days["2024-03-01"].as_array().unwrap();
        assert_eq!(items.len(), 4);
        assert_eq!(items[0]["allDay"], true);
        assert_eq!(items[1]["day"], "2024-02-29");
        assert_eq!(items[1]["lanes"], 2);
        assert_eq!(items[2]["lane"], 1);
        assert_eq!(items[3]["lanes"], 1);
    }

    #[test]
    fn an_entry_uses_the_room_beside_it() {
        let day = |start, end| json!({"first":"2024-03-01", "start":start, "end":end});
        let days = calendar(json!({"first":"2024-03-01", "days":1, "reminder_minutes":20, "reminders":[], "routines":[
            day("09:00","12:00"), day("09:30","10:00"), day("09:40","10:10"), day("11:00","11:05"), day("11:10","11:40")
        ]})).unwrap();
        let place: Vec<_> = days["2024-03-01"].as_array().unwrap().iter()
            .map(|item| [&item["lane"], &item["span"], &item["lanes"]].map(|n| n.as_u64().unwrap())).collect();
        // the last two share: five minutes are drawn as twenty
        assert_eq!(place, [[0,1,3], [1,1,3], [2,1,3], [1,1,3], [2,1,3]]);
        let alone = calendar(json!({"first":"2024-03-01", "days":1, "reminder_minutes":20, "reminders":[], "routines":[
            day("09:00","12:00"), day("09:30","10:00"), day("09:40","10:10"), day("11:00","11:30")
        ]})).unwrap();
        assert_eq!(alone["2024-03-01"][3]["span"], 2);
    }
}
