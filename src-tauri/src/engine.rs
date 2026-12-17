//! One idle extractor, one private Job Object per worker. No shell or listening port.
use crate::{Result, Runtime};
use serde_json::{json, Value};
use std::{
    collections::HashMap,
    io::{BufRead, BufReader, Write},
    os::windows::io::AsRawHandle,
    process::Child,
    sync::{
        atomic::{AtomicBool, AtomicU64, Ordering},
        mpsc::{self, Receiver, RecvTimeoutError},
        Arc, Mutex,
    },
    thread,
    time::{Duration, Instant},
};
use windows_sys::Win32::{Foundation::CloseHandle, System::JobObjects::*};

pub type Stop = Arc<AtomicBool>;
const TICK: Duration = Duration::from_millis(50);
const FAIL: &str = "解析或下载组件意外退出，请检查程序完整性。";
const CANCEL: &str = "已停止解析。";
struct Job(usize);
impl Job {
    fn attach(proc: &Child) -> Result<Self> {
        // SAFETY: handle is owned by proc, child is still waiting for stdin.
        // The anonymous job is owned by this object until the worker is reaped.
        unsafe {
            let handle = CreateJobObjectW(std::ptr::null(), std::ptr::null());
            if handle.is_null() {
                return Err(FAIL.into());
            }
            let job = Self(handle as usize);
            let mut config = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
            config.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            if SetInformationJobObject(
                handle,
                JobObjectExtendedLimitInformation,
                (&config as *const JOBOBJECT_EXTENDED_LIMIT_INFORMATION).cast(),
                std::mem::size_of_val(&config) as u32,
            ) == 0
                || AssignProcessToJobObject(handle, proc.as_raw_handle()) == 0
            {
                return Err("无法启动独立媒体进程。".into());
            }
            Ok(job)
        }
    }
}
impl Drop for Job {
    fn drop(&mut self) {
        unsafe {
            CloseHandle(self.0 as _);
        }
    }
}
struct Worker {
    child: Child,
    job: Option<Job>,
    rx: Receiver<Value>,
    ready: Stop,
    generation: u64,
}
impl Drop for Worker {
    fn drop(&mut self) {
        self.job.take();
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}
impl Worker {
    fn launch(runtime: &Runtime, mode: &str, generation: u64) -> Result<Self> {
        let mut child = runtime
            .command(mode)
            .spawn()
            .map_err(|_| FAIL.to_string())?;
        let job = Job::attach(&child).inspect_err(|_| {
            let _ = child.kill();
            let _ = child.wait();
        })?;
        let output = child.stdout.take().unwrap();
        let (tx, rx) = mpsc::sync_channel(16);
        let ready = Stop::default();
        let signal = ready.clone();
        thread::spawn(move || {
            for line in BufReader::new(output)
                .lines()
                .map_while(std::result::Result::ok)
            {
                if let Ok(record) = serde_json::from_str::<Value>(&line) {
                    if record["type"] == "ready" {
                        signal.store(true, Ordering::Release);
                    } else if tx.send(record).is_err() {
                        break;
                    }
                }
            }
            signal.store(false, Ordering::Release);
        });
        Ok(Self {
            child,
            job: Some(job),
            rx,
            ready,
            generation,
        })
    }
    fn send(&mut self, data: &Value) -> Result<()> {
        writeln!(self.child.stdin.as_mut().ok_or(FAIL)?, "{data}").map_err(|_| FAIL.to_string())
    }
    fn run(
        &mut self,
        runtime: &Runtime,
        request: &Value,
        stop: &Stop,
        probe: bool,
        mut progress: impl FnMut(Value),
    ) -> Result<Value> {
        if stop.load(Ordering::Acquire) {
            return Err(CANCEL.into());
        }
        self.send(request)?;
        let mut deadline = Instant::now() + Duration::from_secs(135);
        loop {
            if stop.load(Ordering::Acquire) {
                return Err(CANCEL.into());
            }
            if probe && Instant::now() > deadline {
                return Err("解析超时，请检查网络后重试。".into());
            }
            let msg = match self.rx.recv_timeout(TICK) {
                Ok(v) => v,
                Err(RecvTimeoutError::Timeout) => continue,
                Err(_) => return Err(FAIL.into()),
            };
            if msg["event"] == "component" {
                let id = msg["name"].as_str().ok_or(FAIL)?.to_owned();
                let started = Instant::now();
                let (tx, rx) = mpsc::channel();
                let manager = runtime.parts.clone();
                thread::spawn(move || {
                    let _ = tx.send(manager.ensure(&id));
                });
                loop {
                    if stop.load(Ordering::Acquire) {
                        return Err(CANCEL.into());
                    }
                    match rx.recv_timeout(TICK) {
                        Ok(result) => {
                            result?;
                            break;
                        }
                        Err(RecvTimeoutError::Timeout) => continue,
                        Err(_) => return Err(FAIL.into()),
                    }
                }
                self.send(&json!({"error":null}))?;
                deadline += started.elapsed();
            } else if let Some(err) = msg["error"].as_str().filter(|v| !v.is_empty()) {
                return Err(err.to_owned());
            } else if msg["type"] == "progress" {
                progress(msg)
            } else if probe && msg.get("results").is_some() {
                return Ok(msg["results"].clone());
            } else if !probe && msg["type"] == "done" {
                return Ok(msg);
            }
        }
    }
}
pub struct Engine {
    runtime: Arc<Runtime>,
    idle: Mutex<Option<Worker>>,
    probes: Mutex<HashMap<String, Stop>>,
    closed: AtomicBool,
    generation: AtomicU64,
}
impl Engine {
    pub fn new(runtime: Arc<Runtime>) -> Self {
        Self {
            runtime,
            idle: Mutex::default(),
            probes: Mutex::default(),
            closed: AtomicBool::default(),
            generation: AtomicU64::default(),
        }
    }
    fn spawn(&self, mode: &str) -> Result<Worker> {
        Worker::launch(&self.runtime, mode, self.generation.load(Ordering::Acquire))
    }
    pub fn warm(&self) {
        let mut idle = self.idle.lock().unwrap();
        if !self.closed.load(Ordering::Acquire) && idle.is_none() {
            *idle = self.spawn("warm").ok()
        }
    }
    pub fn reset(&self) {
        self.generation.fetch_add(1, Ordering::AcqRel);
        self.idle.lock().unwrap().take();
        self.warm();
    }
    pub fn ready(&self) -> bool {
        self.idle
            .lock()
            .unwrap()
            .as_ref()
            .is_some_and(|w| w.ready.load(Ordering::Acquire))
    }
    pub fn stop(&self, key: &str) {
        if let Some(v) = self.probes.lock().unwrap().get(key) {
            v.store(true, Ordering::Release)
        }
    }
    pub fn close(&self) {
        self.closed.store(true, Ordering::Release);
        for flag in self.probes.lock().unwrap().values() {
            flag.store(true, Ordering::Release)
        }
        self.idle.lock().unwrap().take();
    }
    fn take(&self) -> Result<Worker> {
        let available = self.idle.lock().unwrap().take();
        if let Some(mut w) = available {
            if matches!(w.child.try_wait(), Ok(None)) {
                return Ok(w);
            }
        }
        self.spawn("warm")
    }
    pub fn inspect(&self, payload: Value, bench: bool) -> Result<Value> {
        let key = payload["key"]
            .as_str()
            .filter(|k| {
                !k.is_empty()
                    && k.len() <= 80
                    && k.bytes()
                        .all(|c| c.is_ascii_alphanumeric() || c == b'_' || c == b'-')
            })
            .ok_or("无效的解析编号。")?
            .to_owned();
        let stop = Stop::default();
        {
            let mut table = self.probes.lock().unwrap();
            if table.contains_key(&key) || table.len() >= 6 || self.closed.load(Ordering::Acquire) {
                return Err("已有多个解析任务，请稍后重试。".into());
            }
            table.insert(key.clone(), stop.clone());
        }
        let result = (|| {
            if payload["file"].is_string() {
                return self.spawn("probe")?.run(
                    &self.runtime,
                    &json!({"file":payload["file"]}),
                    &stop,
                    true,
                    |_| {},
                );
            }
            let mut w = self.take()?;
            let op = if bench { "bench" } else { "probe" };
            let reply = w.run(
                &self.runtime,
                &json!({"op":op,"data":payload}),
                &stop,
                true,
                |_| {},
            );
            if reply.is_ok() && payload["cookies"].is_null() && !stop.load(Ordering::Acquire) {
                let mut slot = self.idle.lock().unwrap();
                if slot.is_none()
                    && !self.closed.load(Ordering::Acquire)
                    && w.generation == self.generation.load(Ordering::Acquire)
                {
                    *slot = Some(w)
                }
            }
            reply
        })();
        self.probes.lock().unwrap().remove(&key);
        self.warm();
        result
    }
    pub fn execute(&self, task: Value, stop: &Stop, progress: impl FnMut(Value)) -> Result<Value> {
        if task["platform"] == "local" {
            return self
                .spawn("worker")?
                .run(&self.runtime, &task, stop, false, progress);
        }
        let mut worker = self.take()?;
        self.warm();
        worker.run(
            &self.runtime,
            &json!({"op":"worker","data":task}),
            stop,
            false,
            progress,
        )
    }
}
