//! Transfers never accept a desktop path from the peer. Files are addressed
//! by a committed task or a per-device receipt, never by a remote filename.
use super::*;
use std::{
    fs::{File, OpenOptions},
    io::{Read, Write},
    os::windows::fs::{MetadataExt, OpenOptionsExt},
    path::Path,
};
const CHANGED: &str = "文件已移动或位置已改变，请在电脑上检查。";
const SAVE: &str = "无法接收文件，请检查电脑的保存目录和剩余空间。";
const MAX: u64 = 16 * 1024 * 1024 * 1024;
const ACCEPT:&str="mp4 m4v mov mkv webm avi flv ts mts m2ts mpg mpeg wmv 3gp gif mp3 m4a aac wav flac ogg oga opus wma srt vtt ass ssa txt";
const OUTPUT: &str = "mp4 mp3 srt jpg jpeg png webp avif gif";
fn permitted(file: &Path, extensions: &str) -> Result<String> {
    let ext = file
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    if !extensions.split_whitespace().any(|e| e == ext) {
        return Err("只支持音视频、字幕或文本文件。".into());
    }
    Ok(ext)
}
fn plain(path: &Path) -> bool {
    path.symlink_metadata()
        .is_ok_and(|m| m.file_attributes() & 0x400 == 0)
}
fn inbox(core: &Arc<Core>) -> Result<PathBuf> {
    let view = core.queue.lock().unwrap().view(json!({}));
    let root = PathBuf::from(view["settings"]["directory"].as_str().ok_or(SAVE)?);
    if !root.is_absolute() {
        return Err(SAVE.into());
    }
    fs::create_dir_all(&root).map_err(|_| SAVE)?;
    let dir = dunce::canonicalize(&root)
        .map_err(|_| SAVE)?
        .join("手机接收");
    if dir.to_string_lossy().starts_with(r"\\") {
        return Err(SAVE.into());
    }
    if !dir.exists() {
        fs::create_dir(&dir).map_err(|_| SAVE)?;
    }
    if !plain(&dir) || !dir.is_dir() {
        return Err(SAVE.into());
    }
    Ok(dir)
}
fn safe_title(raw: &str) -> Result<String> {
    if raw.len() > 500 || raw.contains(['\\', '/', ':', '\0']) {
        return Err(INVALID.into());
    }
    let p = Path::new(raw);
    let ext = permitted(p, ACCEPT)?;
    let stem: String = p
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or_default()
        .chars()
        .filter(|c| c.is_alphanumeric() || " _-·()（）".contains(*c))
        .take(55)
        .collect();
    let title = if stem.trim().is_empty() {
        "手机文件"
    } else {
        stem.trim()
    };
    Ok(format!("{title}.{ext}"))
}
pub(super) fn receive(
    core: &Arc<Core>,
    device: &str,
    tls: &mut wire::Tls,
    p: &Value,
) -> Result<Value> {
    let title = safe_title(p["name"].as_str().ok_or(INVALID)?)?;
    let size = p["size"]
        .as_u64()
        .filter(|n| (1..=MAX).contains(n))
        .ok_or("文件大小需在 1 字节至 16 GB 之间。")?;
    let id = nonce();
    let dir = inbox(core)?;
    let path = dir.join(format!("{}-{title}", &id[..12]));
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .share_mode(0)
        .open(&path)
        .map_err(|_| SAVE)?;
    let result = (|| {
        wire::reply(tls, json!({"ok":true,"data":{"ready":true}}))?;
        let count = std::io::copy(&mut tls.take(size), &mut file).map_err(|_| SAVE)?;
        file.flush().map_err(|_| SAVE)?;
        if count != size {
            return Err("未收到完整文件，请重试。".into());
        }
        let db = core.phone.db()?;
        db.execute(
            "INSERT INTO inbox VALUES(?,?,?,?,?,?)",
            params![
                id,
                device,
                path.to_str().ok_or(SAVE)?,
                title,
                size as i64,
                now() as i64
            ],
        )
        .map_err(|_| SAVE)?;
        Ok(json!({"id":id,"name":title,"size":size}))
    })();
    drop(file);
    if result.is_err() {
        let _ = fs::remove_file(path);
    }
    result
}
pub(super) fn lookup(core: &Arc<Core>, device: &str, p: &Value) -> Result<String> {
    let id = p["receipt"].as_str().ok_or(INVALID)?;
    let db = core.phone.db()?;
    let (path, size): (String, i64) = db
        .query_row(
            "SELECT path,size FROM inbox WHERE id=? AND device=?",
            params![id, device],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )
        .map_err(|_| CHANGED)?;
    let f = Path::new(&path);
    permitted(f, ACCEPT)?;
    if !plain(f)
        || !f.is_file()
        || f.metadata().map_err(|_| CHANGED)?.len() != size as u64
        || f.parent() != Some(inbox(core)?.as_path())
    {
        return Err(CHANGED.into());
    }
    Ok(path)
}
pub(super) fn list(core: &Arc<Core>, device: &str) -> Result<Value> {
    let db = core.phone.db()?;
    let mut stmt=db.prepare("SELECT id,title,size,created FROM inbox WHERE device=? ORDER BY created DESC LIMIT 100").map_err(|_|STORAGE)?;
    let rows=stmt.query_map([device], |r|Ok(json!({"id":r.get::<_,String>(0)?,"name":r.get::<_,String>(1)?,"size":r.get::<_,i64>(2)?,"createdAt":r.get::<_,i64>(3)?}))).map_err(|_|STORAGE)?;
    Ok(Value::Array(
        rows.collect::<std::result::Result<Vec<_>, _>>()
            .map_err(|_| STORAGE)?,
    ))
}
pub(super) fn open_output(core: &Arc<Core>, p: &Value) -> Result<(File, Value)> {
    let view = core.queue.lock().unwrap().view(json!({}));
    let task = view["items"]
        .as_array()
        .ok_or(INVALID)?
        .iter()
        .find(|i| i["id"] == p["id"] && i["status"] == "completed")
        .ok_or("请先完成电脑上的下载。")?;
    let index = p
        .get("index")
        .map(|i| i.as_u64().filter(|n| *n <= 50).ok_or(INVALID))
        .transpose()?
        .unwrap_or(0);
    let selected = if index == 0 {
        &task["path"]
    } else {
        &task["extras"][(index - 1) as usize]
    };
    let path = Path::new(selected.as_str().ok_or(CHANGED)?);
    let dir = Path::new(task["directory"].as_str().ok_or(CHANGED)?);
    let ext = permitted(path, OUTPUT)?;
    if !dir.is_absolute()
        || !path.is_absolute()
        || dir.to_string_lossy().starts_with(r"\\")
        || path.to_string_lossy().starts_with(r"\\")
        || !plain(path)
        || !plain(dir)
        || dunce::canonicalize(path).map_err(|_| CHANGED)?.parent()
            != Some(dunce::canonicalize(dir).map_err(|_| CHANGED)?.as_path())
    {
        return Err(CHANGED.into());
    }
    // FILE_FLAG_OPEN_REPARSE_POINT and FILE_SHARE_READ. The handle must
    // continue to reference the same regular file through the whole transfer.
    let file = OpenOptions::new()
        .read(true)
        .share_mode(1)
        .custom_flags(0x00200000)
        .open(path)
        .map_err(|_| CHANGED)?;
    let meta = file.metadata().map_err(|_| CHANGED)?;
    if !meta.is_file() || meta.file_attributes() & 0x400 != 0 || meta.len() == 0 {
        return Err(CHANGED.into());
    }
    Ok((
        file,
        json!({"name":path.file_name().ok_or(CHANGED)?.to_string_lossy(),"ext":ext,"size":meta.len()}),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn inbox_preserves_only_permitted_media_names() {
        assert_eq!(safe_title("我的视频.MP4").unwrap(), "我的视频.mp4");
        assert_eq!(safe_title("字幕 · 02.srt").unwrap(), "字幕 · 02.srt");
        for name in [
            "",
            "path/movie.mp4",
            r"X:\movie.mkv",
            "not-media.exe",
            "credentials.key",
        ] {
            assert!(safe_title(name).is_err());
        }
    }
}
