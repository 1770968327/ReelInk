//! The wire allowlist is intentionally distinct from Core::call. Never let
//! phone input supply a desktop file path, provider configuration or method.
use super::*;
use serde_json::Map;

pub(super) fn message(e: &str) -> String {
    if e.contains('\\')
        || e.contains("://")
        || e.contains("Bearer ")
        || e.contains("sk-")
        || e.contains("api_key")
    {
        "电脑未能完成请求，请在轻存桌面端查看详细原因。".to_owned()
    } else {
        e.chars().take(320).collect()
    }
}
fn pick(data: &Value, fields: &str) -> Value {
    let mut result = Map::new();
    for key in fields.split_whitespace() {
        if let Some(v) = data.get(key) {
            let value = if let Some(s) = v.as_str() {
                if matches!(
                    key,
                    "title"
                        | "sourceTitle"
                        | "warning"
                        | "error"
                        | "stage"
                        | "name"
                        | "model"
                        | "author"
                ) {
                    json!(message(s))
                } else {
                    v.clone()
                }
            } else {
                v.clone()
            };
            result.insert(key.into(), value);
        }
    }
    Value::Object(result)
}
fn rows(array: &Value, fields: &str, n: usize) -> Vec<Value> {
    array
        .as_array()
        .into_iter()
        .flatten()
        .take(n)
        .map(|i| pick(i, fields))
        .collect()
}
const CLIP:&str="platform title author duration index videoId watermark qualities truncated filesize availableFormats resolution";
const TASK:&str="id title author platform format quality status progress speed eta downloaded total duration actualQuality stage error warning createdAt updatedAt";
const JOB:&str="id taskId title sourceTitle platform style mode language status progress stage error warning tags snippet favorite duration createdAt updatedAt model source timing provider profile vision";
const CONTENT: &str = "summary points chapters actions segments mindmap tags memo chat frames";
const OPTIONS: &str = "mode style language profile vision";
fn tasks(v: &Value) -> Vec<Value> {
    v.as_array()
        .into_iter()
        .flatten()
        .take(1000)
        .map(|row| {
            let mut t = pick(row, TASK);
            if t["status"] == "completed" {
                let files: Vec<Value> = row["extras"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .take(50)
                    .enumerate()
                    .filter_map(|(index, value)| {
                        let ext = std::path::Path::new(value.as_str()?)
                            .extension()?
                            .to_str()?
                            .to_ascii_lowercase();
                        let format = match ext.as_str() {
                            "srt" => "srt",
                            "webp" | "jpg" | "jpeg" | "png" | "avif" | "gif" => "cover",
                            _ => return None,
                        };
                        Some(json!({"index":index+1,"format":format}))
                    })
                    .collect();
                t["attachments"] = json!(files);
            }
            t
        })
        .collect()
}
fn state(host: &Arc<Core>, device: &str, p: &Value) -> Result<Value> {
    let v = host.call("state", json!({}))?;
    let allowed = p["ai"] == true && host.phone.ai_allowed(device)?;
    let mut result = json!({
        "items":tasks(&v["items"]),
        "inbox":files::list(host,device)?,
        "version":env!("CARGO_PKG_VERSION"),
        "engine":v["engine"],"allowed":allowed,
    });
    if allowed {
        let ai = &v["ai"];
        let prefs = &ai["settings"];
        result["jobs"] = json!(rows(&ai["jobs"], JOB, 1000));
        result["profiles"] = json!(rows(&ai["profiles"], "id name model kind", 80));
        result["settings"] = pick(prefs, OPTIONS);
        result["speech"] = json!(match prefs["speechProfile"].as_str().unwrap_or("") {
            "" => "off",
            "local-whisper" => "local",
            _ => "api",
        });
        result["vision"] = json!(prefs["visionProfile"]
            .as_str()
            .is_some_and(|id| !id.is_empty()));
    }
    Ok(result)
}
fn inspect(core: &Arc<Core>, device: &str, p: &Value) -> Result<Value> {
    let mut req = json!({"key":nonce()});
    let file = p["receipt"].is_string();
    if file {
        req["file"] = json!(files::lookup(core, device, p)?);
    } else {
        let url = p["url"]
            .as_str()
            .filter(|s| s.len() < 8193 && (s.starts_with("https://") || s.starts_with("http://")))
            .ok_or(INVALID)?;
        req["url"] = json!(url);
        req["playlist"] = json!(p["playlist"] == true);
    }
    let result = core.call("inspect", req)?;
    let mut clips = Vec::new();
    for item in result.as_array().ok_or(INVALID)?.iter().take(200) {
        let mut v = pick(item, CLIP);
        if file {
            v["receipt"] = p["receipt"].clone();
        } else {
            // This is the public link the caller just submitted, not a
            // historical URL, an extractor's media stream or an API address.
            v["url"] = item["url"].clone();
        }
        clips.push(v);
    }
    Ok(json!(clips))
}
fn add(core: &Arc<Core>, device: &str, p: &Value) -> Result<Value> {
    let mut items = Vec::new();
    for item in p["items"]
        .as_array()
        .filter(|a| !a.is_empty() && a.len() <= 100)
        .ok_or(INVALID)?
    {
        let mut row = pick(item, "format quality cover subtitles");
        if item["receipt"].is_string() {
            row["platform"] = json!("local");
            row["url"] = json!(files::lookup(core, device, item)?);
        } else {
            if item["platform"] == "local" {
                return Err(INVALID.into());
            }
            let url = item["url"]
                .as_str()
                .filter(|s| {
                    s.len() < 8193 && (s.starts_with("https://") || s.starts_with("http://"))
                })
                .ok_or(INVALID)?;
            row["url"] = json!(url);
            for key in [
                "title",
                "author",
                "duration",
                "index",
                "videoId",
                "watermark",
            ] {
                if let Some(v) = item.get(key) {
                    row[key] = v.clone();
                }
            }
        }
        items.push(row);
    }
    let summary = if p["summary"].is_object() {
        pick(&p["summary"], OPTIONS)
    } else {
        json!(false)
    };
    let result = core.call("add", json!({"items":items,"summary":summary}))?;
    let count = result["duplicates"].as_array().map_or(0, Vec::len);
    Ok(
        json!({"added":result["added"],"duplicates":count,"analysisError":result["analysisError"].as_str().map(message)}),
    )
}
fn note(host: &Arc<Core>, p: &Value) -> Result<Value> {
    let n = host.call("ai.note", pick(p, "id"))?;
    let mut content = pick(&n, CONTENT);
    for (k, v) in pick(&n, JOB).as_object().unwrap() {
        content[k] = v.clone();
    }
    Ok(content)
}
pub(super) fn dispatch(core: &Arc<Core>, device: &str, action: &str, p: &Value) -> Result<Value> {
    if (action.starts_with("ai.") || action == "add" && p["summary"].is_object())
        && !core.phone.ai_allowed(device)?
    {
        return Err("电脑未授权此手机使用 AI 和知识库，请在桌面端「设置 → 手机」开启。".into());
    }
    match action{
        "state"=>state(core,device,p),
        "links"=>core.call("links",pick(p,"text")),
        "inspect"=>inspect(core,device,p),
        "add"=>add(core,device,p),
        "action" if matches!(p["op"].as_str(),Some("cancel"|"pause"|"resume"|"retry"))=>
            core.call("action",pick(p,"id op")),
        "ai.start"=>{
            let source=if p["receipt"].is_string(){
                json!({"path":files::lookup(core,device,p)?})
            }else{
                json!({"taskId":p["taskId"].as_str().ok_or(INVALID)?})
            };
            core.call("ai.start",json!({"sources":[source],"options":pick(&p["options"],OPTIONS),"force":p["force"]==true}))
        }
        "ai.action" if matches!(p["op"].as_str(),Some("cancel"|"retry"))=>core.call("ai.action",pick(p,"id op")),
        "ai.note"=>note(core,p),
        "ai.search"=>core.call("ai.search",pick(p,"query")),
        "ai.image"=>core.adapter.call("_phone.image",pick(p,"id file")),
        "ai.ask"=>core.call("ai.ask",pick(p,"ids question profile")),
        "ai.edit"=>{
            core.adapter.call("_phone.edit",pick(p,"id memo title favorite updatedAt"))?;
            note(core,p)
        }
        "ai.import"=>core.adapter.call("_phone.import",pick(p,"title summary points actions tags chapters memo language style duration segments mindmap favorite chat frames timing source")),
        _=>Err("手机端没有此操作权限。".into())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn completed_task_only_describes_downloadable_attachments() {
        let input = json!([{"id":"a","status":"completed","title":"样片","path":"local-path","directory":"local-dir",
            "cookies":true,"url":"https://example.invalid/video?signature=fixture","extras":["a.log","s.srt","f.webp"]}]);
        let view = tasks(&input);
        assert_eq!(
            view[0],
            json!({"id":"a","status":"completed","title":"样片",
            "attachments":[{"index":2,"format":"srt"},{"index":3,"format":"cover"}]})
        );
    }

    #[test]
    fn provider_data_excludes_connection_details() {
        let raw = json!({"id":"b","kind":"chat","name":"中转","baseUrl":"private","cliPath":"local",
            "apiKey":"private","hasKey":true,"model":"test"});
        let view = pick(&raw, "id name model kind");
        assert_eq!(
            view,
            json!({"id":"b","kind":"chat","name":"中转","model":"test"})
        );
        for sample in [
            r"输出到 C:\private\abc",
            "https://example.invalid",
            "Bearer secret",
        ] {
            assert!(!message(sample).contains(sample));
        }
    }
}
