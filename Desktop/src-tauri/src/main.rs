"""
desktop/src-tauri/src/main.rs — Punto de entrada de la aplicación de escritorio Eris.

Modelo: OpenJarvis desktop/src-tauri/src/main.rs. Inicia la aplicación Tauri
que envía a Eris como backend web.

Uso típico:
    cargo run        # Desarrollo
    cargo build --release  # Construir para distribución
"""

// main.rs - Punto de entrada de la aplicación de escritorio Eris (Tauri)

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use tauri::Manager;

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            let window = app.get_window("main").unwrap();
            window.set_title("Eris - Asistente Agéntico").unwrap();
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            greet,
            get_status,
            execute_tool,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

#[tauri::command]
fn greet(name: &str) -> String {
    format!("Hola, {}! Soy Eris, tu asistente agéntico.", name)
}

#[tauri::command]
fn get_status() -> String {
    "{\"status\": \"operativo\", \"agentes\": 14, \"herramientas\": 525}".to_string()
}

#[tauri::command]
fn execute_tool(tool_name: &str, args: &str) -> String {
    format!(
        "Ejecutando herramienta {} con argumentos: {}",
        tool_name, args
    )
}
