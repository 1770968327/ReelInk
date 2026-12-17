//! A process-local, multiplexed JSON-lines channel. No localhost port or shell.
use crate::Runtime;
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    collections::HashMap,
    io::{BufRead, BufReader, Write},
    process::{Child, ChildStdin},
    sync::{
        atomic::{AtomicU64, Ordering},
        mpsc, Arc, Mutex,
    },
    thread,
    time::{Duration, Instant},
};

const CLOSED: &str = "下载服务已断开。请重试，或确认程序文件完整。";
type Reply = Result<Value, String>;
type Pending = Arc<Mutex<HashMap<u64, mpsc::SyncSender<Reply>>>>;

#[derive(Deserialize)]
struct Response {
    id: u64,
    #[serde(default)]
    result: Value,
    error: Option<String>,
}

struct ChildSession {
    child: Child,
    input: Arc<Mutex<ChildStdin>>,
    pending: Pending,
}

impl ChildSession {
    fn open(bridge: &Bridge) -> Result<Self, String> {
        let mut child =
            bridge.runtime.command("native").spawn().map_err(|_| {
                "下载引擎未能启动，请完整解压程序并保留 runtime 文件夹。".to_string()
            })?;
        let input = Arc::new(Mutex::new(child.stdin.take().ok_or(CLOSED)?));
        let writer = Arc::downgrade(&input);
        let parts = bridge.runtime.parts.clone();
        let output = child.stdout.take().ok_or(CLOSED)?;
        let pending: Pending = Arc::default();
        let inbox = pending.clone();
        thread::spawn(move || {
            for line in BufReader::new(output).lines().map_while(Result::ok) {
                if let Ok(msg) = serde_json::from_str::<Response>(&line) {
                    if let Some(tx) = inbox.lock().unwrap().remove(&msg.id) {
                        let _ = tx.send(msg.error.map_or(Ok(msg.result), Err));
                    }
                } else if let Ok(req) = serde_json::from_str::<Value>(&line) {
                    if let (Some(token), Some(name)) = (req.get("token"), req["component"].as_str())
                    {
                        let (token, name, writer, parts) = (
                            token.clone(),
                            name.to_owned(),
                            writer.clone(),
                            parts.clone(),
                        );
                        thread::spawn(move || {
                            let reply =
                                json!({"componentReply":token,"error":parts.ensure(&name).err()});
                            if let Some(input) = writer.upgrade() {
                                let _ = writeln!(input.lock().unwrap(), "{reply}");
                            }
                        });
                    }
                }
            }
            for (_, tx) in inbox.lock().unwrap().drain() {
                let _ = tx.send(Err(CLOSED.into()));
            }
        });
        Ok(Self {
            child,
            input,
            pending,
        })
    }

    fn stop(mut self) {
        // EOF lets Python close the note database and AI workers.
        drop(self.input);
        let until = Instant::now() + Duration::from_secs(3);
        while Instant::now() < until {
            if let Ok(Some(_)) = self.child.try_wait() {
                return;
            }
            thread::sleep(Duration::from_millis(25));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

pub struct Bridge {
    runtime: Arc<Runtime>,
    session: Mutex<Option<ChildSession>>,
    seq: AtomicU64,
}

impl Bridge {
    pub fn new(runtime: Arc<Runtime>) -> Self {
        Self {
            runtime,
            session: Mutex::new(None),
            seq: AtomicU64::new(1),
        }
    }

    pub fn shutdown(&self) {
        if let Some(child) = self.session.lock().unwrap().take() {
            child.stop();
        }
    }

    pub fn call(&self, action: &str, payload: Value) -> Reply {
        let id = self.seq.fetch_add(1, Ordering::Relaxed);
        let (tx, rx) = mpsc::sync_channel(1);
        let pending = {
            let mut guard = self.session.lock().unwrap();
            if guard
                .as_mut()
                .is_some_and(|s| s.child.try_wait().ok().flatten().is_some())
            {
                guard.take();
            }
            if guard.is_none() {
                *guard = Some(ChildSession::open(self)?);
            }
            let session = guard.as_mut().unwrap();
            session.pending.lock().unwrap().insert(id, tx);
            let request = json!({"id":id, "action":action, "payload":payload});
            if writeln!(session.input.lock().unwrap(), "{request}").is_err() {
                session.pending.lock().unwrap().remove(&id);
                if let Some(child) = guard.take() {
                    child.stop();
                }
                return Err(CLOSED.into());
            }
            session.pending.clone()
        };
        // No write lock while waiting, including during an interruptible probe.
        match rx.recv_timeout(Duration::from_secs(if action == "frames" {
            1800
        } else {
            180
        })) {
            Ok(value) => value,
            Err(_) => {
                pending.lock().unwrap().remove(&id);
                Err("本机服务响应超时，请重试。".into())
            }
        }
    }
}
