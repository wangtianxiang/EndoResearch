#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::Write;
use std::os::windows::process::CommandExt;
use std::process::{Command, Stdio};
use tauri::Manager;

#[tauri::command]
fn frontend_ready(window: tauri::WebviewWindow) -> Result<(), String> {
    window.set_title("EndoResearch").map_err(|e| e.to_string())
}

#[tauri::command]
async fn project(app: tauri::AppHandle, request: String) -> Result<String, ()> {
    if request.len() > 1572864 {
        return Err(());
    }
    let library = app.path().app_local_data_dir().map_err(|_| ())?.join("projects");
    let engine = app.path().resource_dir().map_err(|_| ())?.join("engine/endo/endo.exe");
    tauri::async_runtime::spawn_blocking(move || {
        let mut child = Command::new(engine)
            .arg(library)
            .creation_flags(0x08000000) // CREATE_NO_WINDOW
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| ())?;
        let sent = child.stdin.take().ok_or(())?.write_all(request.as_bytes());
        let output = child.wait_with_output().map_err(|_| ())?;
        if sent.is_err() || !output.status.success() {
            return Err(());
        }
        String::from_utf8(output.stdout).map_err(|_| ())
    })
    .await
    .map_err(|_| ())?
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![frontend_ready, project])
        .run(tauri::generate_context!())
        .expect("Could not launch EndoResearch");
}
