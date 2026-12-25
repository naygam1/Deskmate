use serde_json::{json, Value};

fn rows(input: &Value) -> Result<&[Value], String> {
    input.as_array().map(Vec::as_slice).ok_or_else(|| "That list is incomplete.".to_owned())
}

pub fn reminders(data: &Value) -> Result<Value, String> {
    let mut reminders = vec![];
    for row in rows(data)? {
        if row["status"].as_str().unwrap_or("pending") != "pending" { continue; }
        let id = row["id"].as_i64().ok_or("Reminder has no id.")?;
        let due = row["next_due"].as_f64().or_else(|| row["next_due"].as_str()?.parse().ok()).unwrap_or_default();
        reminders.push(json!({"id":id,"title":row["title"].as_str().unwrap_or_default(),"due":due,
            "every":row["interval_seconds"].as_f64().unwrap_or_default() as i64}));
    }
    reminders.sort_by(|a,b| a["due"].as_f64().unwrap_or_default().total_cmp(&b["due"].as_f64().unwrap_or_default()));
    Ok(Value::Array(reminders))
}

pub fn memories(data: &Value) -> Result<Value, String> {
    let mut memories = vec![];
    for row in rows(data)? {
        let id = row["id"].as_i64().ok_or("Memory has no id.")?;
        memories.push(json!({"id":id,"text":row["content"].as_str().unwrap_or_default()}));
    }
    Ok(Value::Array(memories))
}

/// Server history is a moving suffix. Ignore whitespace changes introduced by speech/streaming.
pub fn reconcile(data: &Value) -> Result<Value, String> {
    fn turns(rows: &[Value]) -> Vec<(bool, String)> {
        rows.iter().map(|turn| {
            let text = turn["content"].as_str().unwrap_or_default();
            (turn["role"] == "user", text.split_whitespace().collect())
        }).collect()
    }
    let here = turns(rows(&data["here"])?);
    let there = turns(rows(&data["there"])?);
    let shared = (1..=here.len().min(there.len())).rev()
        .find(|&n| here[here.len()-n..] == there[..n]).unwrap_or_default();
    Ok(json!({"shared":shared, "reset":shared == 0 && !here.is_empty()}))
}

pub fn stream(data: &Value) -> Result<Value, String> {
    match data["event"].as_str() {
        Some("error") => Ok(json!({"error":data["data"]["detail"].as_str().unwrap_or("No answer came.")})),
        Some("chunk") => Ok(json!({"text":data["data"]["text"].as_str().unwrap_or_default()})),
        _ => Ok(Value::Null)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn reminders_say_how_often_they_come_back() {
        let rows = reminders(&json!([{"id":2,"title":"b","next_due":20.5,"interval_seconds":3600.0},
            {"id":1,"title":"a","next_due":10,"interval_seconds":null}, {"id":3,"status":"done"}])).unwrap();
        assert_eq!(rows, json!([{"id":1,"title":"a","due":10.0,"every":0},{"id":2,"title":"b","due":20.5,"every":3600}]));
    }

    #[test]
    fn history_merges_only_the_shared_tail() {
        let result = reconcile(&json!({
            "here":[{"role":"user","content":"first"},{"role":"assistant","content":"ดี มาก"}],
            "there":[{"role":"assistant","content":"ดีมาก"},{"role":"user","content":"ok"}]
        })).unwrap();
        assert_eq!(result, json!({"shared":1,"reset":false}));
    }
}
