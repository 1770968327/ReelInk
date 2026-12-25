//! Index existing media chosen by the desktop user. Never execute an old
//! installation, trust a foreign queue, traverse subfolders or move files.
use crate::Result;
use serde_json::{json, Value};
use std::{
    fs,
    os::windows::fs::MetadataExt,
    path::{Component, Path, Prefix},
    time::UNIX_EPOCH,
};
use windows::Win32::Storage::FileSystem::FILE_ATTRIBUTE_REPARSE_POINT;

const INVALID: &str = "请选择本机的旧版轻存目录或下载文件夹。";

pub fn scan(folder: &str) -> Result<Vec<Value>> {
    let folder = dunce::simplified(Path::new(folder));
    if !folder.is_absolute()
        || !matches!(folder.components().next(), Some(Component::Prefix(p)) if matches!(p.kind(), Prefix::Disk(_)))
    {
        return Err(INVALID.into());
    }
    let dir = if folder.join("portable.flag").is_file() {
        folder.join("downloads")
    } else {
        folder.to_owned()
    };
    let base = dir.canonicalize().map_err(|_| INVALID)?;
    let base = dunce::simplified(&base);
    let mut files = Vec::new();
    for entry in fs::read_dir(base).map_err(|_| INVALID)? {
        let entry = entry.map_err(|_| "无法读取所选目录。")?;
        let path = entry.path();
        let extension = path
            .extension()
            .and_then(|s| s.to_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        if !matches!(extension.as_str(), "mp4" | "mp3") {
            continue;
        }
        let meta = entry.metadata().map_err(|_| "无法读取媒体文件信息。")?;
        if !meta.is_file()
            || meta.len() == 0
            || meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT.0 != 0
        {
            continue;
        }
        let Some(title) = path.file_stem().and_then(|s| s.to_str()) else {
            continue;
        };
        let stamp = meta
            .modified()
            .ok()
            .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
            .map(|d| d.as_secs_f64())
            .unwrap_or_default();
        files.push((
            stamp,
            json!({
                "id":uuid::Uuid::new_v4().simple().to_string(), "platform":"saved",
                "title":title, "author":"", "url":"", "thumbnail":"", "duration":0,
                "format":extension, "quality":"best", "subtitles":false, "cover":false,
                "directory":base, "path":path, "extras":[], "createdAt":stamp, "updatedAt":stamp,
                "status":"completed", "progress":100, "downloaded":meta.len(), "total":meta.len(),
                "speed":0, "eta":null, "stage":"", "error":""
            }),
        ));
    }
    files.sort_by(|a, b| a.0.total_cmp(&b.0));
    Ok(files.into_iter().map(|(_, item)| item).collect())
}
