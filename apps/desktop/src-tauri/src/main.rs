#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[tauri::command]
fn frontend_ready(window: tauri::WebviewWindow) -> Result<(), String> {
    window.set_title("EndoResearch").map_err(|e| e.to_string())
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![frontend_ready])
        .run(tauri::generate_context!())
        .expect("Could not launch EndoResearch");
}
