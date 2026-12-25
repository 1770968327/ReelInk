//! Shared desktop core, also exercised headlessly by examples/reelink_rpc.
mod bridge;
mod components;
mod engine;
mod phone;
mod queue;
mod recovery;
mod removal;
use bridge::Bridge;
use components::Manager;
use engine::Engine;
use queue::Queue;
use serde_json::{json, Value};
use std::{
    fs,
    os::windows::process::CommandExt,
    path::PathBuf,
    process::{Command, Stdio},
    sync::{Arc, Mutex, RwLock},
    thread,
    time::{Duration, Instant},
};

type Result<T> = std::result::Result<T, String>;
struct Runtime {
    root: PathBuf,
    data: PathBuf,
    parts: Arc<Manager>,
}
impl Runtime {
    fn command(&self, mode: &str) -> Command {
        let exe = if self.root.join("python.exe").is_file() {
            "python.exe"
        } else {
            ".venv/Scripts/python.exe"
        };
        let mut cmd = Command::new(self.root.join(exe));
        cmd.current_dir(&self.root)
            .args(["-B", "-u", "-m", "backend.entry", mode])
            .env("VIDEODW_DATA", &self.data)
            .env("VIDEODW_BIN", self.parts.path("ffmpeg"))
            .env("REELINK_DENO", self.parts.path("deno"))
            .env("REELINK_SPEECH", self.parts.path("speech"))
            .env("REELINK_V2", "1")
            .env("PYTHONIOENCODING", "utf-8")
            .env_remove("PYTHONPATH")
            .env_remove("PYTHONHOME")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(if cfg!(debug_assertions) {
                Stdio::inherit()
            } else {
                Stdio::null()
            })
            .creation_flags(0x08000000);
        cmd
    }
}
pub struct Core {
    queue: Mutex<Queue>,
    phone: phone::Phone,
    engine: Engine,
    adapter: Bridge,
    parts: Arc<Manager>,
    usage: RwLock<()>,
    config: Mutex<()>,
}
impl Core {
    pub fn new(root: PathBuf, data: PathBuf, downloads: PathBuf) -> Result<Arc<Self>> {
        fs::create_dir_all(&data).map_err(|_| "无法创建轻存数据目录。")?;
        let queue = Queue::new(&data, &downloads)?;
        let parts = Arc::new(Manager::new(&data, &root));
        let phone = phone::Phone::new(&data);
        let runtime = Arc::new(Runtime {
            root,
            data,
            parts: parts.clone(),
        });
        let host = Arc::new(Self {
            queue: Mutex::new(queue),
            phone,
            engine: Engine::new(runtime.clone()),
            adapter: Bridge::new(runtime),
            parts,
            usage: RwLock::default(),
            config: Mutex::default(),
        });
        host.queue.lock().unwrap().pump(&host)?;
        let core = host.clone();
        thread::spawn(move || {
            core.engine.warm();
        });
        Ok(host)
    }
    fn forget(&self, items: Vec<Value>) {
        if !items.is_empty() {
            let _ = self.adapter.call("_forget", json!({"items":items}));
        }
    }
    fn components(&self) -> Value {
        json!({"items":self.parts.snapshot(),"warm":self.engine.ready()})
    }
    pub fn call(self: &Arc<Self>, action: &str, payload: Value) -> Result<Value> {
        let payload = if payload.is_null() {
            json!({})
        } else {
            payload
        };
        if !payload.is_object() {
            return Err("输入无效。".into());
        }
        if self.queue.lock().unwrap().closed {
            return Err("轻存已关闭。".into());
        }
        let part = || payload["id"].as_str().ok_or("请选择组件。");
        match action {
            name if name.starts_with("phone.") => self.phone.control(self, action, &payload),
            "bootstrap" => Ok(self.queue.lock().unwrap().view(json!({"engine":""}))),
            "recoverDownloads" => {
                // Directory IO must not hold the queue lock or stall running downloads.
                let files = recovery::scan(payload["folder"].as_str().unwrap_or_default())?;
                self.queue.lock().unwrap().recover(files)
            }
            "state" => {
                let v = self.adapter.call("state", json!({}))?;
                Ok(self.queue.lock().unwrap().view(v))
            }
            "component.list" => Ok(self.components()),
            "component.install" => {
                self.parts.install(part()?, payload["folder"].as_str())?;
                Ok(self.components())
            }
            "component.cancel" => {
                self.parts.cancel(part()?)?;
                Ok(self.components())
            }
            "component.remove" => {
                let busy = "请等解析、下载、转换和总结结束后再移除组件。";
                let _exclusive = self.usage.try_write().map_err(|_| busy)?;
                if self.queue.lock().unwrap().busy() {
                    return Err(busy.into());
                }
                let ai = self.adapter.call("state", json!({}))?;
                if ai["ai"]["jobs"].as_array().is_some_and(|jobs| {
                    jobs.iter().any(|j| {
                        matches!(j["status"].as_str(), Some("queued" | "waiting" | "running"))
                    })
                }) {
                    return Err(busy.into());
                }
                self.parts.remove(part()?)?;
                Ok(self.components())
            }
            "inspect" => {
                let _lease = self.usage.read().unwrap();
                self.engine.inspect(payload, false)
            }
            "stop" => {
                self.engine
                    .stop(payload["key"].as_str().unwrap_or_default());
                Ok(Value::Null)
            }
            "configure" => {
                let _write = self.config.lock().unwrap();
                let validated = self.adapter.call("_validate", payload)?;
                let mut q = self.queue.lock().unwrap();
                let data = q.configure(validated)?;
                q.pump(self)?;
                Ok(data)
            }
            "add" => {
                let _lease = self.usage.read().unwrap();
                let plan = self.adapter.call("_prepare", payload)?;
                let result = {
                    let mut q = self.queue.lock().unwrap();
                    let result = q.add(&plan)?;
                    q.pump(self)?;
                    result
                };
                if !plan["plan"].is_null() {
                    return self
                        .adapter
                        .call("_finish", json!({"plan":plan["plan"],"result":result}));
                }
                let ids: Vec<_> = result["added"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .map(|v| &v["id"])
                    .collect();
                Ok(json!({"added":ids,"duplicates":result["duplicates"]}))
            }
            "action" | "group" | "clear" | "removeTasks" => {
                if action == "removeTasks" && payload["deleteFiles"] == true {
                    let ids = payload["ids"].as_array().ok_or("请选择记录。")?;
                    let snapshot = self.adapter.call("state", json!({}))?;
                    if snapshot["ai"]["jobs"].as_array().is_some_and(|jobs| {
                        jobs.iter().any(|job| {
                            matches!(
                                job["status"].as_str(),
                                Some("queued" | "waiting" | "running")
                            ) && ids.contains(&job["taskId"])
                        })
                    }) {
                        return Err("所选文件正在用于 AI 总结，请等总结结束后再删除。".into());
                    }
                }
                let mut q = self.queue.lock().unwrap();
                let (reply, cleanup) = q.control(action, &payload)?;
                q.pump(self)?;
                drop(q);
                self.forget(cleanup);
                Ok(reply)
            }
            "install" | "reset" => {
                let result = self.adapter.call(action, payload)?;
                self.engine.reset();
                Ok(result)
            }
            "links" | "open" | "exists" | "models" | "check" => self.adapter.call(action, payload),
            a if a.starts_with("ai.") || a == "frames" => {
                let _lease = self.usage.read().unwrap();
                self.adapter.call(action, payload)
            }
            _ => Err("无法识别此操作。".into()),
        }
    }
    // Accessible only to the headless benchmark binary, never via WebView IPC.
    pub fn benchmark_client(&self) -> Result<Value> {
        self.engine.inspect(json!({"key":"bench"}), true)
    }
    pub fn shutdown(&self) {
        self.phone.close();
        self.queue.lock().unwrap().close();
        self.parts.close();
        self.engine.close();
        let until = Instant::now() + Duration::from_secs(3);
        while self.queue.lock().unwrap().busy() && Instant::now() < until {
            thread::sleep(Duration::from_millis(20))
        }
        self.adapter.shutdown();
    }
}
