//! Single writer, compatible with the 1.x task and settings schema. The in-memory
//! view avoids parsing every JSON row on each progress poll.
use crate::{engine::Stop, Core, Result};
use rusqlite::{params, Connection, OptionalExtension};
use serde_json::{json, Value};
use std::{
    collections::{HashMap, HashSet},
    path::Path,
    sync::{atomic::Ordering, Arc},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const DB: &str = "队列数据库读写失败，请检查数据目录的权限与可用空间。";
const INVALID: &str = "当前任务状态不支持此操作。";
fn db<T>(value: rusqlite::Result<T>) -> Result<T> {
    value.map_err(|_| DB.to_owned())
}
fn parse(raw: &str) -> Result<Value> {
    serde_json::from_str(raw).map_err(|_| "队列数据损坏，请先备份数据目录。".to_string())
}
fn now() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs_f64()
}
fn id(row: &Value) -> &str {
    row["id"].as_str().unwrap_or("")
}
fn state(row: &Value) -> &str {
    row["status"].as_str().unwrap_or("")
}
fn exists(row: &Value) -> bool {
    row["path"].as_str().is_some_and(|p| Path::new(p).is_file())
}
fn change(row: &mut Value, status: &str) {
    row["status"] = json!(status);
    row["speed"] = json!(0);
    row["eta"] = Value::Null;
    row["stage"] = json!("");
    row["error"] = json!("");
    row["updatedAt"] = json!(now());
}
fn persist(conn: &Connection, row: &Value) -> Result<()> {
    db(conn.execute(
        "UPDATE tasks SET status=?, data=? WHERE id=?",
        params![state(row), row.to_string(), id(row)],
    ))?;
    Ok(())
}
fn duplicate(conn: &Connection, signature: &str, exclude: &str) -> Result<Option<Value>> {
    let mut stmt=db(conn.prepare("SELECT data FROM tasks WHERE signature=? AND id<>? AND status NOT IN ('failed','cancelled') ORDER BY rowid DESC"))?;
    for raw in db(stmt.query_map([signature, exclude], |r| r.get::<_, String>(0)))? {
        let item = parse(&db(raw)?)?;
        if state(&item) != "completed" || exists(&item) {
            return Ok(Some(item));
        }
    }
    Ok(None)
}
struct Active {
    stop: Stop,
    forget: bool,
}
pub struct Queue {
    conn: Connection,
    rows: Vec<Value>,
    settings: Value,
    cookies: Value,
    active: HashMap<String, Active>,
    pub closed: bool,
}
impl Queue {
    pub fn new(folder: &Path, output: &Path) -> Result<Self> {
        let mut conn = db(Connection::open(folder.join("videodw.sqlite3")))?;
        db(conn.execute_batch("PRAGMA journal_mode=WAL;
          CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1),data TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,status TEXT NOT NULL,signature TEXT NOT NULL,data TEXT NOT NULL);
          CREATE INDEX IF NOT EXISTS queue_status ON tasks(status);
          CREATE INDEX IF NOT EXISTS queue_signature ON tasks(signature);"))?;
        let mut settings = json!({"directory":output,"concurrency":2,"format":"mp4","quality":"best","subtitles":false,"cover":false,"clipboard":false});
        if let Some(raw) = db(conn
            .query_row("SELECT data FROM settings WHERE id=1", [], |r| {
                r.get::<_, String>(0)
            })
            .optional())?
        {
            let saved = parse(&raw)?;
            for (k, v) in settings.as_object_mut().unwrap() {
                if let Some(existing) = saved.get(k) {
                    *v = existing.clone()
                }
            }
        }
        let tx = db(conn.transaction())?;
        db(tx.execute(
            "INSERT OR REPLACE INTO settings VALUES(1,?)",
            [settings.to_string()],
        ))?;
        let mut rows = vec![];
        {
            let mut stmt = db(tx.prepare("SELECT data FROM tasks ORDER BY rowid"))?;
            for raw in db(stmt.query_map([], |r| r.get::<_, String>(0)))? {
                let mut item = parse(&db(raw)?)?;
                if id(&item).is_empty() {
                    return Err(DB.into());
                }
                item.as_object_mut().unwrap().remove("cookies");
                if state(&item) == "running" {
                    change(&mut item, "queued");
                    persist(&tx, &item)?
                }
                rows.push(item)
            }
        }
        db(tx.commit())?;
        Ok(Self {
            conn,
            rows,
            settings,
            cookies: Value::Null,
            active: HashMap::new(),
            closed: false,
        })
    }
    pub fn view(&self, mut data: Value) -> Value {
        data["settings"] = self.settings.clone();
        data["items"] = Value::Array(self.rows.iter().rev().cloned().collect());
        data
    }
    pub fn configure(&mut self, validated: Value) -> Result<Value> {
        let settings = &validated["settings"];
        db(self.conn.execute(
            "INSERT OR REPLACE INTO settings VALUES(1,?)",
            [settings.to_string()],
        ))?;
        if let Some(cookie) = validated.get("cookies") {
            self.cookies = cookie.clone()
        }
        self.settings = settings.clone();
        Ok(self.settings.clone())
    }
    pub fn recover(&mut self, files: Vec<Value>) -> Result<Value> {
        // A download may already be known under its original site and signature.
        let mut known: HashSet<_> = self
            .rows
            .iter()
            .filter_map(|row| row["path"].as_str())
            .map(str::to_lowercase)
            .collect();
        let count = files.len();
        let jobs: Vec<_> = files
            .into_iter()
            .filter_map(|item| {
                let path = item["path"].as_str()?.to_lowercase();
                known
                    .insert(path.clone())
                    .then(|| json!({"signature":format!("saved:{path}"),"item":item}))
            })
            .collect();
        let result = self.add(&json!({"jobs":jobs}))?;
        let added = result["added"].as_array().ok_or(DB)?.len();
        Ok(json!({"added":added, "skipped":count-added}))
    }
    pub fn add(&mut self, plan: &Value) -> Result<Value> {
        let tx = db(self.conn.transaction())?;
        let (mut added, mut duplicates, mut matched) = (vec![], vec![], vec![]);
        for job in plan["jobs"].as_array().ok_or(DB)? {
            let row = &job["item"];
            let sig = job["signature"].as_str().ok_or(DB)?;
            if let Some(prev) = duplicate(&tx, sig, id(row))? {
                duplicates.push(row["title"].clone());
                matched.push(prev);
            } else {
                db(tx.execute(
                    "INSERT INTO tasks VALUES (?,?,?,?)",
                    params![id(row), state(row), sig, row.to_string()],
                ))?;
                added.push(row.clone());
            }
        }
        db(tx.commit())?;
        self.rows.extend(added.iter().cloned());
        Ok(json!({"added":added,"duplicates":duplicates,"matched":matched}))
    }
    pub fn control(&mut self, action: &str, p: &Value) -> Result<(Value, Vec<Value>)> {
        let op = p["op"].as_str().unwrap_or("");
        let group = action == "group";
        if group && (!matches!(op, "pause" | "resume") || !p["local"].is_boolean()) {
            return Err(INVALID.into());
        }
        let tx = db(self.conn.transaction())?;
        let batch = if action == "removeTasks" {
            Some(crate::removal::batch(&self.rows, p)?)
        } else {
            None
        };
        let mut changes = vec![];
        let mut remove = vec![];
        for (index, old) in self.rows.iter().enumerate() {
            let status = state(old);
            if let Some(selected) = &batch {
                if selected.removed.contains(id(old)) {
                    remove.push(index);
                }
                continue;
            }
            if action == "clear" {
                if matches!(status, "completed" | "failed" | "cancelled") {
                    remove.push(index)
                }
                continue;
            }
            if group {
                if (old["platform"] == "local") != (p["local"] == true) {
                    continue;
                }
            } else if p["id"] != id(old) {
                continue;
            }
            let target = match (op, status) {
                ("remove", "running" | "queued") => return Err("请先暂停或取消任务。".into()),
                ("remove", _) => {
                    remove.push(index);
                    continue;
                }
                ("pause", "running" | "queued") => "paused",
                ("resume", "paused") => "queued",
                ("cancel", "running" | "queued" | "paused") => "cancelled",
                ("retry", "failed" | "cancelled" | "completed")
                    if old["platform"] != "saved" && (status != "completed" || !exists(old)) =>
                {
                    let sig = db(tx.query_row(
                        "SELECT signature FROM tasks WHERE id=?",
                        [id(old)],
                        |r| r.get::<_, String>(0),
                    ))?;
                    if duplicate(&tx, &sig, id(old))?.is_some() {
                        return Err("相同任务已存在。".into());
                    }
                    "queued"
                }
                _ if group => continue,
                _ => return Err(INVALID.into()),
            };
            let mut row = old.clone();
            change(&mut row, target);
            if !group {
                row["path"] = json!("");
                row["extras"] = json!([]);
                row["warning"] = json!("")
            }
            persist(&tx, &row)?;
            changes.push((index, row))
        }
        if action == "action" && changes.is_empty() && remove.is_empty() {
            return Err("找不到此任务，可能已移除。".into());
        }
        for &index in &remove {
            db(tx.execute("DELETE FROM tasks WHERE id=?", [id(&self.rows[index])]))?;
        }
        db(tx.commit())?;
        let reply = if let Some(selected) = batch {
            selected.reply
        } else if group {
            json!(changes.len())
        } else {
            Value::Null
        };
        for (index, row) in changes {
            if state(&row) != "queued" {
                if let Some(run) = self.active.get(id(&row)) {
                    run.stop.store(true, Ordering::Release)
                }
            }
            self.rows[index] = row;
        }
        let mut cleanup = vec![];
        for index in remove.into_iter().rev() {
            let row = self.rows.remove(index);
            if let Some(run) = self.active.get_mut(id(&row)) {
                run.forget = true
            } else if row["platform"] != "saved" {
                cleanup.push(row)
            }
        }
        Ok((reply, cleanup))
    }
    pub fn close(&mut self) {
        self.closed = true;
        for run in self.active.values() {
            run.stop.store(true, Ordering::Release)
        }
        for row in &mut self.rows {
            if state(row) == "running" {
                change(row, "queued");
                let _ = persist(&self.conn, row);
            }
        }
    }
    pub fn busy(&self) -> bool {
        !self.active.is_empty()
    }
    fn update(&mut self, row: &Value) -> Result<()> {
        if let Some(record) = self.rows.iter_mut().find(|r| id(r) == id(row)) {
            persist(&self.conn, row)?;
            *record = row.clone();
        }
        Ok(())
    }
    pub fn pump(&mut self, core: &Arc<Core>) -> Result<()> {
        let max = self.settings["concurrency"]
            .as_u64()
            .unwrap_or(2)
            .clamp(1, 4) as usize;
        if self.closed || self.active.len() >= max {
            return Ok(());
        }
        for row in &mut self.rows {
            if state(row) != "queued" || self.active.contains_key(id(row)) {
                continue;
            }
            let mut next = row.clone();
            change(&mut next, "running");
            persist(&self.conn, &next)?;
            *row = next.clone();
            let stop = Stop::default();
            self.active.insert(
                id(&next).to_owned(),
                Active {
                    stop: stop.clone(),
                    forget: false,
                },
            );
            let host = core.clone();
            let cookies = self.cookies.clone();
            thread::spawn(move || host.execute(next, cookies, stop));
            if self.active.len() >= max {
                break;
            }
        }
        Ok(())
    }
}

fn details(row: &mut Value, msg: &Value) {
    for key in [
        "title",
        "author",
        "thumbnail",
        "stage",
        "warning",
        "resolution",
    ] {
        if msg[key].as_str().is_some_and(|s| !s.is_empty()) {
            row[key] = msg[key].clone()
        }
    }
    if let Some(q) = msg["quality"].as_f64().filter(|n| *n > 0.) {
        row["actualQuality"] = json!(q as u64)
    }
    if matches!(msg["watermark"].as_str(), Some("unknown" | "unmarked")) {
        row["watermark"] = msg["watermark"].clone()
    }
    for key in [
        "progress",
        "speed",
        "eta",
        "downloaded",
        "total",
        "duration",
        "height",
    ] {
        if let Some(n) = msg[key].as_f64() {
            row[key] = if n < 0. {
                json!(0)
            } else if key == "progress" && n > 100. {
                json!(100)
            } else {
                msg[key].clone()
            }
        } else if msg.get(key) == Some(&Value::Null) && matches!(key, "speed" | "eta") {
            row[key] = if key == "eta" { Value::Null } else { json!(0) }
        }
    }
    row["updatedAt"] = json!(now());
}
fn finish(row: &mut Value, msg: Value) -> Result<()> {
    let absent = "未找到导出的文件，请检查保存目录。";
    let base = Path::new(row["directory"].as_str().ok_or(absent)?)
        .canonicalize()
        .map_err(|_| absent)?;
    let check = |p: &Value| {
        let path = base.join(p.as_str()?).canonicalize().ok()?;
        let info = path.metadata().ok()?;
        (path.starts_with(&base) && info.is_file() && info.len() > 0)
            .then(|| (json!(dunce::simplified(&path)), info.len()))
    };
    let (path, size) = check(&msg["path"]).ok_or(absent)?;
    let extras: Vec<_> = msg["extras"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(check)
        .map(|p| p.0)
        .collect();
    details(row, &msg);
    change(row, "completed");
    row["path"] = path;
    row["extras"] = json!(extras);
    row["outputMarks"] = crate::removal::remember(row);
    row["progress"] = json!(100);
    row["downloaded"] = json!(size);
    row["total"] = json!(size);
    Ok(())
}
impl Core {
    fn execute(self: Arc<Self>, mut row: Value, cookies: Value, stop: Stop) {
        let _lease = self.usage.read().unwrap();
        let mut input = row.clone();
        if !cookies.is_null() && !matches!(row["platform"].as_str(), Some("local" | "web")) {
            input["cookies"] = cookies
        }
        let mut last = Instant::now() - Duration::from_secs(1);
        let result = self
            .engine
            .execute(input, &stop, |msg| {
                let changed = msg["stage"].is_string() && msg["stage"] != row["stage"];
                details(&mut row, &msg);
                if changed || last.elapsed() >= Duration::from_millis(250) {
                    let mut queue = self.queue.lock().unwrap();
                    if !stop.load(Ordering::Acquire) {
                        let _ = queue.update(&row);
                    }
                    last = Instant::now();
                }
            })
            .and_then(|msg| finish(&mut row, msg));
        if let Err(err) = result {
            change(&mut row, "failed");
            row["error"] = json!(err)
        }
        let mut q = self.queue.lock().unwrap();
        let run = q.active.remove(id(&row)).unwrap();
        if !stop.load(Ordering::Acquire) {
            if let Err(err) = q.update(&row) {
                if let Some(old) = q.rows.iter_mut().find(|v| id(v) == id(&row)) {
                    change(old, "failed");
                    old["error"] = json!(err)
                }
            }
        }
        let _ = q.pump(&self);
        drop(q);
        if run.forget {
            self.forget(vec![row])
        }
    }
}
