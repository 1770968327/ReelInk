//! Only IDs cross the WebView boundary. Output paths and fingerprints come from
//! the queue's persisted completion event, never from a deletion request.
use crate::Result;
use serde_json::{json, Value};
use std::{
    collections::{HashMap, HashSet},
    fs::{self, Metadata},
    io::ErrorKind,
    os::windows::fs::MetadataExt,
    path::{Path, PathBuf},
    thread,
};
use windows::{
    core::HSTRING,
    Win32::{
        Storage::FileSystem::GetDriveTypeW,
        System::Com::{
            CoCreateInstance, CoInitializeEx, CoUninitialize, CLSCTX_INPROC_SERVER,
            COINIT_APARTMENTTHREADED,
        },
        System::WindowsProgramming::DRIVE_FIXED,
        UI::Shell::{
            FileOperation, IFileOperation, IShellItem, SHCreateItemFromParsingName,
            SHQueryRecycleBinW, FOFX_RECYCLEONDELETE, FOF_ALLOWUNDO, FOF_NOCONFIRMATION,
            FOF_NOERRORUI, FOF_SILENT, FOF_WANTNUKEWARNING, SHQUERYRBINFO,
        },
    },
};

const INVALID: &str = "请选择要删除的记录。";
const UNSAFE: &str = "文件位置或内容已改变，请先核对文件。";
const BUSY: &str = "文件正被使用或无法移入回收站。";
const SHARED: &str = "其他任务也在使用这些文件。";
const NO_BIN: &str = "仅支持移入本机固定磁盘的回收站。";

pub struct Outcome {
    pub removed: HashSet<String>,
    pub reply: Value,
}

fn outputs(row: &Value) -> impl Iterator<Item = &str> {
    std::iter::once(&row["path"])
        .chain(row["extras"].as_array().into_iter().flatten())
        .filter_map(Value::as_str)
        .filter(|s| !s.is_empty())
}

fn key(path: &Path) -> String {
    dunce::simplified(path).to_string_lossy().to_lowercase()
}

fn stamp(meta: &Metadata) -> Value {
    json!([
        meta.file_size(),
        meta.creation_time(),
        meta.last_write_time()
    ])
}

pub fn remember(row: &Value) -> Value {
    let mut marks = serde_json::Map::new();
    for p in outputs(row) {
        if let Ok(meta) = fs::symlink_metadata(p) {
            marks.insert(p.to_owned(), stamp(&meta));
        }
    }
    Value::Object(marks)
}

// In particular, a mapped network drive may have a drive letter but no recycle bin.
fn check_volume(path: &Path, checked: &mut HashSet<PathBuf>) -> Result<()> {
    let root = path.ancestors().last().ok_or(NO_BIN)?;
    if checked.contains(root) {
        return Ok(());
    }
    let drive = HSTRING::from(root.as_os_str());
    let mut info = SHQUERYRBINFO {
        cbSize: std::mem::size_of::<SHQUERYRBINFO>() as u32,
        ..Default::default()
    };
    // SAFETY: drive is NUL-terminated and info is a writable buffer of cbSize bytes.
    unsafe {
        if GetDriveTypeW(&drive) != DRIVE_FIXED || SHQueryRecycleBinW(&drive, &mut info).is_err() {
            return Err(NO_BIN.into());
        }
    }
    checked.insert(root.to_path_buf());
    Ok(())
}

fn verified(
    row: &Value,
    name: &str,
    protected: &HashSet<String>,
    volumes: &mut HashSet<PathBuf>,
) -> Result<Option<PathBuf>> {
    let path = Path::new(name);
    let base = Path::new(row["directory"].as_str().ok_or(UNSAFE)?);
    let extension = path
        .extension()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    if !path.is_absolute()
        || !base.is_absolute()
        || !matches!(
            extension.as_str(),
            "mp4" | "mp3" | "srt" | "vtt" | "jpg" | "jpeg" | "png" | "webp" | "avif" | "gif"
        )
        || path
            .file_name()
            .is_none_or(|s| s.to_string_lossy().contains(':'))
    {
        return Err(UNSAFE.into());
    }
    let meta = match fs::symlink_metadata(path) {
        Ok(m) => m,
        Err(e) if e.kind() == ErrorKind::NotFound => return Ok(None),
        Err(_) => return Err(BUSY.into()),
    };
    if !meta.is_file() || meta.file_attributes() & 0x400 != 0 {
        return Err(UNSAFE.into());
    }
    let resolved = path.canonicalize().map_err(|_| UNSAFE)?;
    let directory = base.canonicalize().map_err(|_| UNSAFE)?;
    if key(path) != key(&resolved) || resolved.parent() != Some(directory.as_path()) {
        return Err(UNSAFE.into());
    }
    if protected.contains(&key(&resolved)) {
        return Err(SHARED.into());
    }
    if let Some(marks) = row.get("outputMarks") {
        if marks[name] != stamp(&meta) {
            return Err(UNSAFE.into());
        }
    } else {
        // 2.0.0 stored output size and completion time, but no file stamps.
        // A migration may give an unchanged file a new creation time.
        let modified = meta
            .modified()
            .ok()
            .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
            .ok_or(UNSAFE)?;
        if (row["path"] == name && row["total"].as_u64() != Some(meta.len()))
            || modified.as_secs_f64() > row["updatedAt"].as_f64().ok_or(UNSAFE)? + 2.0
        {
            return Err(UNSAFE.into());
        }
    }
    let output = dunce::simplified(&resolved);
    check_volume(output, volumes)?;
    Ok(Some(output.to_path_buf()))
}

// Use a fresh STA for the shell, independent of Tauri's blocking worker pool.
// There is deliberately no remove_file fallback when the shell refuses.
fn recycle(paths: Vec<PathBuf>) -> Result<()> {
    if paths.is_empty() {
        return Ok(());
    }
    thread::Builder::new()
        .name("reelink-recycle".into())
        .spawn(move || {
            // SAFETY: all shell interfaces are created, used and dropped on this
            // thread before the matching CoUninitialize, including error paths.
            unsafe {
                if CoInitializeEx(None, COINIT_APARTMENTTHREADED).is_err() {
                    return false;
                }
                let result = (|| -> windows::core::Result<bool> {
                    let op: IFileOperation =
                        CoCreateInstance(&FileOperation, None, CLSCTX_INPROC_SERVER)?;
                    op.SetOperationFlags(
                        FOFX_RECYCLEONDELETE
                            | FOF_ALLOWUNDO
                            | FOF_NOCONFIRMATION
                            | FOF_WANTNUKEWARNING
                            | FOF_NOERRORUI
                            | FOF_SILENT,
                    )?;
                    for path in paths {
                        let entry: IShellItem =
                            SHCreateItemFromParsingName(&HSTRING::from(path.as_os_str()), None)?;
                        op.DeleteItem(&entry, None)?;
                    }
                    op.PerformOperations()?;
                    Ok(!op.GetAnyOperationsAborted()?.as_bool())
                })();
                CoUninitialize();
                result.unwrap_or(false)
            }
        })
        .map_err(|_| BUSY)?
        .join()
        .ok()
        .filter(|ok| *ok)
        .map(|_| ())
        .ok_or_else(|| BUSY.to_owned())
}

pub fn batch(rows: &[Value], request: &Value) -> Result<Outcome> {
    let files = request["deleteFiles"].as_bool().ok_or(INVALID)?;
    let input = request["ids"]
        .as_array()
        .filter(|ids| !ids.is_empty())
        .ok_or(INVALID)?;
    let ids: HashSet<_> = input
        .iter()
        .filter_map(Value::as_str)
        .filter(|s| !s.is_empty())
        .collect();
    if ids.len() != input.len() {
        return Err(INVALID.into());
    }
    let chosen: Vec<_> = rows
        .iter()
        .filter(|r| ids.contains(r["id"].as_str().unwrap_or("")))
        .collect();
    if chosen.len() != ids.len()
        || chosen.iter().any(|r| {
            !matches!(
                r["status"].as_str(),
                Some("completed" | "failed" | "cancelled")
            )
        })
    {
        return Err("任务状态已变化，请重新选择已结束的任务。".into());
    }

    let mut protected = HashSet::new();
    if files {
        for row in rows {
            if !ids.contains(row["id"].as_str().unwrap_or("")) {
                protected.extend(outputs(row).map(|p| key(Path::new(p))));
            }
            if row["platform"] == "local" {
                if let Some(source) = row["url"].as_str() {
                    let path = Path::new(source);
                    protected.insert(key(path));
                    if let Ok(resolved) = path.canonicalize() {
                        protected.insert(key(&resolved));
                    }
                }
            }
        }
    }

    let mut removed = HashSet::new();
    let mut pending = Vec::new();
    let mut paths = HashMap::new();
    let mut volumes = HashSet::new();
    let mut reason = String::new();
    let mut missing = 0;
    for row in chosen {
        let id = row["id"].as_str().unwrap_or("").to_owned();
        // Recovered files belong to another folder. Only remove their index entries.
        if !files || row["status"] != "completed" || row["platform"] == "saved" {
            removed.insert(id);
            continue;
        }
        let verified: Result<Vec<_>> = outputs(row)
            .map(|s| verified(row, s, &protected, &mut volumes))
            .collect();
        match verified {
            Ok(entries) => {
                missing += entries.iter().filter(|p| p.is_none()).count();
                let outputs: Vec<_> = entries.into_iter().flatten().collect();
                for p in &outputs {
                    paths.insert(key(p), p.clone());
                }
                pending.push((id, outputs));
            }
            Err(e) => reason = e,
        }
    }
    // The shell can succeed for only part of a batch. Never lose the history
    // of an output which could not be removed. Missing outputs are idempotent.
    if let Err(e) = recycle(paths.values().cloned().collect()) {
        reason = e;
    }
    let gone: HashSet<_> = paths
        .iter()
        .filter(|(_, p)| fs::symlink_metadata(p).is_err_and(|e| e.kind() == ErrorKind::NotFound))
        .map(|(key, _)| key.clone())
        .collect();
    for (id, outputs) in pending {
        if outputs.iter().all(|p| gone.contains(&key(p))) {
            removed.insert(id);
        } else if reason.is_empty() {
            reason = BUSY.to_string();
        }
    }
    let reply = json!({"removed":removed.len(),"failed":ids.len()-removed.len(),"files":gone.len(),"missing":missing,"reason":reason});
    Ok(Outcome { removed, reply })
}
