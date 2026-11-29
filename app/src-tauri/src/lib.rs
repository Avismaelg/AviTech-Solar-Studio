mod engine;

use engine::{Engine, EngineConfig};
use serde_json::Value;
use std::sync::Arc;
use tauri::Manager;

/// Relay one request to the engine. Returns the engine's response envelope (status ok or error);
/// `Err` only when the engine itself cannot be reached.
#[tauri::command]
async fn engine_request(
    state: tauri::State<'_, Arc<Engine>>,
    command: String,
    params: Value,
) -> Result<Value, String> {
    let engine = Arc::clone(&state);
    tauri::async_runtime::spawn_blocking(move || engine.request(&command, params))
        .await
        .map_err(|e| format!("Tarea del motor interrumpida: {e}"))?
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let resource_dir = app.path().resource_dir().ok();
            let config = app
                .path()
                .app_data_dir()
                .map_err(|e| format!("Sin carpeta de datos de la aplicación: {e}"))
                .and_then(|dir| EngineConfig::resolve(dir.join("workspace"), resource_dir));
            app.manage(Arc::new(Engine::new(config)));
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![engine_request])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
