#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use reelink::Core;
use serde_json::Value;

use std::sync::Arc;
use tauri::Manager;

// Leave the title bar and the taskbar reachable on 1366x768 and scaled displays.
fn fit_work_area(window: &tauri::WebviewWindow) -> tauri::Result<()> {
    if let Some(monitor) = window.current_monitor()? {
        let area = monitor.work_area();
        let outer = window.outer_size()?;
        let inner = window.inner_size()?;
        let width = outer.width.min(area.size.width);
        let height = outer.height.min(area.size.height);
        if (width, height) != (outer.width, outer.height) {
            let fit = tauri::PhysicalSize::new(
                width.saturating_sub(outer.width.saturating_sub(inner.width)),
                height.saturating_sub(outer.height.saturating_sub(inner.height)),
            );
            window.set_size(fit)?;
            window.set_position(tauri::PhysicalPosition::new(
                area.position.x + ((area.size.width - width) / 2) as i32,
                area.position.y + ((area.size.height - height) / 2) as i32,
            ))?;
        }
    }
    Ok(())
}

fn main() {
    let mut context = tauri::generate_context!();
    // Independent portable directories own separate queues. Opening an updated
    // copy must not focus a different portable installation still running.
    if let Ok(exe) = std::env::current_exe() {
        if exe.with_file_name("portable.flag").is_file() {
            use std::hash::{DefaultHasher, Hash, Hasher};
            let mut hasher = DefaultHasher::new();
            let folder = exe.with_file_name("portable.flag");
            let path = folder.canonicalize().unwrap_or(folder);
            path.to_string_lossy().to_lowercase().hash(&mut hasher);
            context.config_mut().identifier =
                format!("app.videodw.desktop.portable.{:016x}", hasher.finish());
        }
    }
    let application = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(win) = app.get_webview_window("main") {
                let _ = win.unminimize();
                let _ = win.show();
                let _ = win.set_focus();
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_clipboard_manager::init())
        .setup(|app| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = fit_work_area(&window);
            }
            let paths = app.path();
            let resources = paths.resource_dir()?;
            let folder = dunce::simplified(&resources);
            let runtime = if cfg!(debug_assertions) {
                std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                    .parent()
                    .unwrap()
                    .to_owned()
            } else {
                folder.join("runtime")
            };
            let (storage, destination) = if folder.join("portable.flag").is_file() {
                (folder.join("data"), folder.join("downloads"))
            } else {
                (
                    paths.app_local_data_dir()?,
                    paths
                        .download_dir()
                        .unwrap_or(paths.home_dir()?.join("Downloads"))
                        .join("LiteSave"),
                )
            };
            app.manage(
                Core::new(
                    runtime,
                    dunce::simplified(&storage).to_path_buf(),
                    dunce::simplified(&destination).to_path_buf(),
                )
                .map_err(std::io::Error::other)?,
            );
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![service])
        .build(context)
        .expect("无法启动轻存 LiteSave");
    application.run(|app, event| {
        if matches!(event, tauri::RunEvent::Exit) {
            app.state::<Arc<Core>>().shutdown();
        }
    });
}

#[tauri::command]
async fn service(
    app: tauri::AppHandle,
    bridge: tauri::State<'_, Arc<Core>>,
    action: String,
    payload: Value,
) -> Result<Value, String> {
    let server = bridge.inner().clone();
    let allow_media = action == "ai.media";
    let reply = tauri::async_runtime::spawn_blocking(move || server.call(&action, payload))
        .await
        .map_err(|_| "本机服务意外中断。".to_string())??;
    if allow_media {
        // Only an existing note's verified source can be served, never a directory.
        let path = reply.as_str().ok_or("无效的媒体文件")?;
        app.asset_protocol_scope()
            .allow_file(path)
            .map_err(|_| "无法打开原视频。")?;
    }
    Ok(reply)
}
