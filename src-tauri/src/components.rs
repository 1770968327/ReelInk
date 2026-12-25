//! Component IDs, source URLs and output filenames are compiled into the app.
//! WebView input can select a component, never an executable, URL or output path.
use crate::Result;
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File},
    io::{self, Read, Write},
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Condvar, Mutex,
    },
    thread,
    time::Duration,
};
use ureq::tls::{RootCerts, TlsConfig, TlsProvider};

#[derive(Deserialize)]
struct FileSpec {
    name: String,
    size: u64,
    sha256: String,
    entry: Option<String>,
}
#[derive(Deserialize)]
struct Asset {
    name: String,
    url: String,
    size: u64,
    sha256: String,
    files: Vec<FileSpec>,
}
#[derive(Deserialize)]
struct Spec {
    id: String,
    version: String,
    assets: Vec<Asset>,
}
#[derive(Default)]
struct State {
    busy: bool,
    checked: bool,
    done: u64,
    stage: &'static str,
    error: Option<String>,
}
struct Component {
    spec: Spec,
    folder: PathBuf,
    offline: Vec<PathBuf>,
    state: Mutex<State>,
    changed: Condvar,
    cancel: AtomicBool,
}
pub struct Manager {
    parts: Vec<Arc<Component>>,
    closed: AtomicBool,
}

const CANCEL: &str = "已取消组件下载。";
const IO: &str = "组件无法写入，请检查磁盘空间、目录权限或文件占用。";
const HASH: &str = "组件校验失败，未启用。请重新下载或使用匹配的离线组件包。";
const WEB: &str = "无法获取组件。请检查网络，或从设置中的组件页导入离线文件。";
const UNSAFE: &str = "组件目录含有其他文件或链接，已停止操作。";
fn linked(path: &Path) -> bool {
    use std::os::windows::fs::MetadataExt;
    path.symlink_metadata()
        .is_ok_and(|m| m.file_attributes() & 0x400 != 0)
}
fn io<T>(r: io::Result<T>) -> Result<T> {
    r.map_err(|_| IO.to_string())
}

impl Manager {
    pub fn new(data: &Path, runtime: &Path) -> Self {
        let specs: Vec<Spec> = serde_json::from_str(include_str!("../resources/components.json"))
            .expect("invalid component list");
        let parts = specs
            .into_iter()
            .map(|spec| {
                let folder = data
                    .join("components")
                    .join(format!("{}-{}", spec.id, spec.version));
                let offline = vec![
                    data.join("offline"),
                    runtime.parent().unwrap_or(runtime).join("offline"),
                ];
                Arc::new(Component {
                    spec,
                    folder,
                    offline,
                    state: Mutex::default(),
                    changed: Condvar::new(),
                    cancel: AtomicBool::new(false),
                })
            })
            .collect();
        Self {
            parts,
            closed: AtomicBool::new(false),
        }
    }
    fn get(&self, id: &str) -> Result<&Arc<Component>> {
        if self.closed.load(Ordering::Acquire) {
            return Err(CANCEL.into());
        }
        self.parts
            .iter()
            .find(|p| p.spec.id == id)
            .ok_or_else(|| "未知组件。".into())
    }
    pub fn path(&self, id: &str) -> &Path {
        &self.parts.iter().find(|v| v.spec.id == id).unwrap().folder
    }
    pub fn snapshot(&self) -> Value {
        Value::Array(self.parts.iter().map(|part| part.status()).collect())
    }
    pub fn ensure(&self, id: &str) -> Result<()> {
        self.get(id)?.start(None, false)
    }
    pub fn install(&self, id: &str, folder: Option<&str>) -> Result<()> {
        let source = folder.map(PathBuf::from);
        if source.as_ref().is_some_and(|p| {
            !p.is_absolute() || p.to_string_lossy().starts_with(['\\', '/']) || !p.is_dir()
        }) {
            return Err("请选择本机的离线组件目录。".into());
        }
        self.get(id)?.start(source, true)
    }
    pub fn cancel(&self, id: &str) -> Result<()> {
        self.get(id)?.cancel.store(true, Ordering::Release);
        Ok(())
    }
    pub fn remove(&self, id: &str) -> Result<()> {
        let part = self.get(id)?;
        let mut s = part.state.lock().unwrap();
        if s.busy {
            return Err("组件正在安装，请先取消。".into());
        }
        part.clear()?;
        *s = State::default();
        Ok(())
    }
    pub fn close(&self) {
        self.closed.store(true, Ordering::Release);
        for p in &self.parts {
            p.cancel.store(true, Ordering::Release);
        }
    }
}
impl Component {
    fn files(&self) -> impl Iterator<Item = &FileSpec> {
        self.spec.assets.iter().flat_map(|a| &a.files)
    }
    fn valid_dir(&self) -> bool {
        !linked(&self.folder)
            && !linked(self.folder.parent().unwrap())
            && self.files().all(|f| {
                let p = self.folder.join(&f.name);
                !linked(&p) && p.metadata().is_ok_and(|m| m.is_file() && m.len() == f.size)
            })
    }
    fn status(&self) -> Value {
        let s = self.state.lock().unwrap();
        json!({"id":self.spec.id,"version":self.spec.version,"size":self.files().map(|f|f.size).sum::<u64>(),
        "download":self.spec.assets.iter().map(|a|a.size).sum::<u64>(),"installed":self.valid_dir(),
        "busy":s.busy,"stage":s.stage,"error":s.error,"done":s.done})
    }
    // One transfer per component, even with several queue workers. UI calls return immediately.
    fn start(self: &Arc<Self>, source: Option<PathBuf>, manual: bool) -> Result<()> {
        let mut state = self.state.lock().unwrap();
        if state.busy {
            if manual {
                return Ok(());
            }
            state = self.changed.wait_while(state, |s| s.busy).unwrap();
            if let Some(err) = &state.error {
                return Err(err.clone());
            }
            return if state.checked {
                Ok(())
            } else {
                Err(CANCEL.into())
            };
        }
        if state.checked && self.valid_dir() && !manual {
            return Ok(());
        }
        *state = State {
            busy: true,
            stage: "检查组件",
            ..Default::default()
        };
        self.cancel.store(false, Ordering::Release);
        drop(state);
        let part = self.clone();
        let job = move || {
            let result = part.prepare(source);
            let mut s = part.state.lock().unwrap();
            s.checked = result.is_ok();
            s.busy = false;
            s.stage = "";
            s.error = result.as_ref().err().cloned();
            part.changed.notify_all();
            result
        };
        if manual {
            thread::spawn(job);
            Ok(())
        } else {
            job()
        }
    }
    fn check(&self) -> Result<()> {
        if self.cancel.load(Ordering::Acquire) {
            Err(CANCEL.into())
        } else {
            Ok(())
        }
    }
    fn clear(&self) -> Result<()> {
        if linked(self.folder.parent().unwrap()) || linked(&self.folder) {
            return Err(UNSAFE.into());
        }
        if !self.folder.exists() {
            return Ok(());
        }
        let mut files = Vec::new();
        for child in io(fs::read_dir(&self.folder))? {
            let f = io(child)?;
            if !io(f.file_type())?.is_file()
                || linked(&f.path())
                || !self.files().any(|v| f.file_name() == v.name.as_str())
            {
                return Err(UNSAFE.into());
            }
            files.push(f.path())
        }
        for f in files {
            io(fs::remove_file(f))?;
        }
        io(fs::remove_dir(&self.folder))
    }
    fn verify(&self, dir: &Path) -> Result<()> {
        self.state.lock().unwrap().stage = "校验文件";
        for f in self.files() {
            self.check()?;
            let p = dir.join(&f.name);
            let mut hash = Sha256::new();
            if linked(&p) || io(p.metadata())?.len() != f.size {
                return Err(HASH.into());
            }
            let mut file = io(File::open(p))?;
            let mut buf = [0u8; 65536];
            loop {
                self.check()?;
                let n = io(file.read(&mut buf))?;
                if n == 0 {
                    break;
                }
                hash.update(&buf[..n]);
            }
            if hex(hash) != f.sha256 {
                return Err(HASH.into());
            }
        }
        Ok(())
    }
    fn prepare(&self, source: Option<PathBuf>) -> Result<()> {
        if self.valid_dir() && self.verify(&self.folder).is_ok() {
            return Ok(());
        }
        self.check()?;
        let root = self.folder.parent().unwrap();
        if linked(root) || linked(&self.folder) {
            return Err(UNSAFE.into());
        }
        io(fs::create_dir_all(root))?;
        let temp = root.join(format!(".stage-{}-{}", self.spec.id, uuid::Uuid::new_v4()));
        io(fs::create_dir(&temp))?;
        let result = (|| {
            for asset in &self.spec.assets {
                self.unpack(asset, &temp, source.as_deref())?;
            }
            self.verify(&temp)?;
            self.check()?;
            self.clear()?;
            io(fs::rename(&temp, &self.folder))
        })();
        // Only our newly-created flat staging folder, never the user's import directory.
        if result.is_err() && !linked(&temp) && !linked(root) {
            for f in self.files() {
                let _ = fs::remove_file(temp.join(&f.name));
            }
            let _ = fs::remove_file(temp.join("download.part"));
            let _ = fs::remove_dir(temp);
        }
        result
    }
    fn unpack(&self, asset: &Asset, temp: &Path, source: Option<&Path>) -> Result<()> {
        let mut reader: Box<dyn Read> = if let Some(file) = source
            .into_iter()
            .chain(self.offline.iter().map(PathBuf::as_path))
            .map(|p| p.join(&asset.name))
            .find(|f| f.is_file())
        {
            self.state.lock().unwrap().stage = "导入离线包";
            Box::new(io(File::open(file))?)
        } else if let Some(dir) = source {
            // Import raw, matching 1.2 binaries without touching its user data.
            let bin = dir.join("runtime/tools/bin");
            let group = if self.spec.id == "speech" {
                "speech"
            } else {
                ""
            };
            let location = [
                dir.to_owned(),
                dir.join(group),
                bin.join(group),
                dir.join(&self.spec.id),
            ]
            .into_iter()
            .find(|p| asset.files.iter().all(|v| p.join(&v.name).is_file()))
            .ok_or("离线目录中没有对应的组件。请选择解压后的离线包或原版程序目录。")?;
            self.state.lock().unwrap().stage = "导入文件";
            for f in &asset.files {
                self.check()?;
                let path = location.join(&f.name);
                if linked(&path) || io(path.metadata())?.len() != f.size {
                    return Err(HASH.into());
                }
                io(fs::copy(path, temp.join(&f.name)))?;
            }
            self.state.lock().unwrap().done += asset.size;
            return Ok(());
        } else {
            self.state.lock().unwrap().stage = "正在下载";
            let config = ureq::Agent::config_builder()
                .https_only(true)
                .user_agent("LiteSave/2.0")
                .tls_config(
                    TlsConfig::builder()
                        .provider(TlsProvider::NativeTls)
                        .root_certs(RootCerts::PlatformVerifier)
                        .build(),
                )
                .timeout_connect(Some(Duration::from_secs(20)))
                .timeout_per_read(Some(Duration::from_secs(45)))
                .timeout_global(Some(Duration::from_secs(1200)))
                .build();
            let reply = ureq::Agent::new_with_config(config)
                .get(&asset.url)
                .call()
                .map_err(|_| WEB.to_owned())?;
            Box::new(reply.into_body().into_reader())
        };
        let path = temp.join("download.part");
        let mut out = io(File::create_new(&path))?;
        let mut hash = Sha256::new();
        let mut bytes = 0;
        let mut buf = [0u8; 65536];
        loop {
            self.check()?;
            let n = reader.read(&mut buf).map_err(|_| WEB.to_string())?;
            if n == 0 {
                break;
            }
            bytes += n as u64;
            if bytes > asset.size {
                return Err(HASH.into());
            }
            io(out.write_all(&buf[..n]))?;
            hash.update(&buf[..n]);
            self.state.lock().unwrap().done += n as u64;
        }
        drop(out);
        if bytes != asset.size || hex(hash) != asset.sha256 {
            return Err(HASH.into());
        }
        if asset.name.ends_with(".zip") {
            self.state.lock().unwrap().stage = "解压文件";
            let mut zip =
                zip::ZipArchive::new(io(File::open(&path))?).map_err(|_| HASH.to_owned())?;
            for f in &asset.files {
                self.check()?;
                let mut member = zip
                    .by_name(f.entry.as_ref().unwrap())
                    .map_err(|_| HASH.to_owned())?;
                if member.size() != f.size {
                    return Err(HASH.into());
                }
                let mut out = io(File::create_new(temp.join(&f.name)))?;
                io(io::copy(&mut member, &mut out))?;
            }
            drop(zip);
            io(fs::remove_file(path))
        } else {
            io(fs::rename(path, temp.join(&asset.files[0].name)))
        }
    }
}

fn hex(hash: Sha256) -> String {
    hash.finalize().iter().map(|x| format!("{x:02x}")).collect()
}
