//! PaperAgent Windows Client - Tauri Application
//!
//! Features:
//! - Backend lifecycle management (FastAPI)
//! - System tray with menu
//! - New paper notifications
//! - Secure API key storage

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::{Deserialize, Serialize};
use std::process::{Child, Command};
use std::sync::Mutex;
use std::time::Duration;
use tauri::{
    menu::{Menu, MenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    AppHandle, Emitter, Manager, State,
};
use tauri_plugin_notification::NotificationExt;
use tauri_plugin_store::StoreExt;

// Backend process state
struct BackendState {
    process: Mutex<Option<Child>>,
    port: u16,
}

// Detailed health response
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HealthInfo {
    pub status: String,
    pub backend_running: bool,
    pub api_reachable: bool,
    pub uptime_seconds: Option<f64>,
    pub components: Option<serde_json::Value>,
    pub error: Option<String>,
}

impl Default for HealthInfo {
    fn default() -> Self {
        Self {
            status: "unknown".to_string(),
            backend_running: false,
            api_reachable: false,
            uptime_seconds: None,
            components: None,
            error: None,
        }
    }
}

// Settings structure
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AppSettings {
    pub provider: String,
    pub model: String,
    pub api_key_stored: bool,
    pub web_tools_enabled: bool,
    pub notifications_enabled: bool,
    pub top_n: u32,
    pub recommend_threshold: f32,
}

impl Default for AppSettings {
    fn default() -> Self {
        Self {
            provider: "anthropic".to_string(),
            model: "claude-3-sonnet-20240229".to_string(),
            api_key_stored: false,
            web_tools_enabled: true,
            notifications_enabled: true,
            top_n: 10,
            recommend_threshold: 70.0,
        }
    }
}

// Backend management commands
#[tauri::command]
async fn start_backend(state: State<'_, BackendState>) -> Result<String, String> {
    let mut process_guard = state.process.lock().map_err(|e| e.to_string())?;

    if process_guard.is_some() {
        return Ok("Backend already running".to_string());
    }

    // Start FastAPI backend
    let child = Command::new("python")
        .args(["-m", "uvicorn", "src.web.app:app", "--port", &state.port.to_string()])
        .spawn()
        .map_err(|e| format!("Failed to start backend: {}", e))?;

    *process_guard = Some(child);
    Ok(format!("Backend started on port {}", state.port))
}

#[tauri::command]
async fn stop_backend(state: State<'_, BackendState>) -> Result<String, String> {
    let mut process_guard = state.process.lock().map_err(|e| e.to_string())?;

    if let Some(mut child) = process_guard.take() {
        child.kill().map_err(|e| format!("Failed to stop backend: {}", e))?;
        Ok("Backend stopped".to_string())
    } else {
        Ok("Backend not running".to_string())
    }
}

#[tauri::command]
async fn check_backend_health(state: State<'_, BackendState>) -> Result<HealthInfo, String> {
    let mut health = HealthInfo::default();

    // Check if process is running
    {
        let process_guard = state.process.lock().map_err(|e| e.to_string())?;
        health.backend_running = process_guard.is_some();
    }

    // Check API endpoint
    let url = format!("http://localhost:{}/api/health", state.port);
    match reqwest::Client::new()
        .get(&url)
        .timeout(Duration::from_secs(5))
        .send()
        .await
    {
        Ok(resp) => {
            if resp.status().is_success() {
                health.api_reachable = true;
                // Try to parse detailed health info
                if let Ok(json) = resp.json::<serde_json::Value>().await {
                    health.status = json.get("status")
                        .and_then(|s| s.as_str())
                        .unwrap_or("alive")
                        .to_string();
                    health.uptime_seconds = json.get("uptime_seconds")
                        .and_then(|u| u.as_f64());
                    health.components = json.get("components").cloned();
                } else {
                    health.status = "alive".to_string();
                }
            } else {
                health.status = "unhealthy".to_string();
                health.error = Some(format!("HTTP {}", resp.status()));
            }
        }
        Err(e) => {
            health.api_reachable = false;
            health.status = "unreachable".to_string();
            health.error = Some(e.to_string());
        }
    }

    Ok(health)
}

#[tauri::command]
async fn check_backend_health_simple(state: State<'_, BackendState>) -> Result<bool, String> {
    let url = format!("http://localhost:{}/health", state.port);
    match reqwest::Client::new()
        .get(&url)
        .timeout(Duration::from_secs(3))
        .send()
        .await
    {
        Ok(resp) => Ok(resp.status().is_success()),
        Err(_) => Ok(false),
    }
}

#[tauri::command]
async fn wait_for_backend_ready(
    app: AppHandle,
    state: State<'_, BackendState>,
    max_retries: Option<u32>,
    initial_delay_ms: Option<u64>,
) -> Result<HealthInfo, String> {
    let max_retries = max_retries.unwrap_or(30);
    let initial_delay = initial_delay_ms.unwrap_or(500);
    let url = format!("http://localhost:{}/health/ready", state.port);

    for attempt in 0..max_retries {
        // Exponential backoff: 500ms, 750ms, 1125ms, ... capped at 5s
        let delay = std::cmp::min(
            initial_delay * (3_u64.pow(attempt) / 2_u64.pow(attempt)),
            5000,
        );

        // Emit progress event
        let _ = app.emit("backend-startup-progress", serde_json::json!({
            "attempt": attempt + 1,
            "max_retries": max_retries,
            "delay_ms": delay,
        }));

        match reqwest::Client::new()
            .get(&url)
            .timeout(Duration::from_secs(5))
            .send()
            .await
        {
            Ok(resp) if resp.status().is_success() => {
                // Backend is ready
                let _ = app.emit("backend-ready", serde_json::json!({
                    "status": "ready",
                    "attempts": attempt + 1,
                }));

                // Get full health info
                let health_url = format!("http://localhost:{}/api/health", state.port);
                if let Ok(health_resp) = reqwest::get(&health_url).await {
                    if let Ok(json) = health_resp.json::<serde_json::Value>().await {
                        return Ok(HealthInfo {
                            status: json.get("status")
                                .and_then(|s| s.as_str())
                                .unwrap_or("healthy")
                                .to_string(),
                            backend_running: true,
                            api_reachable: true,
                            uptime_seconds: json.get("uptime_seconds").and_then(|u| u.as_f64()),
                            components: json.get("components").cloned(),
                            error: None,
                        });
                    }
                }

                return Ok(HealthInfo {
                    status: "healthy".to_string(),
                    backend_running: true,
                    api_reachable: true,
                    uptime_seconds: None,
                    components: None,
                    error: None,
                });
            }
            _ => {
                // Wait before next attempt
                tokio::time::sleep(Duration::from_millis(delay)).await;
            }
        }
    }

    // Timeout - emit failure event
    let _ = app.emit("backend-startup-failed", serde_json::json!({
        "status": "timeout",
        "attempts": max_retries,
    }));

    Err(format!("Backend not ready after {} attempts", max_retries))
}

// API Key management using Windows Credential Manager
#[tauri::command]
async fn store_api_key(provider: String, api_key: String) -> Result<(), String> {
    let entry = keyring::Entry::new("paperagent", &provider)
        .map_err(|e| format!("Failed to create keyring entry: {}", e))?;
    entry
        .set_password(&api_key)
        .map_err(|e| format!("Failed to store API key: {}", e))?;
    Ok(())
}

#[tauri::command]
async fn get_api_key(provider: String) -> Result<Option<String>, String> {
    let entry = keyring::Entry::new("paperagent", &provider)
        .map_err(|e| format!("Failed to create keyring entry: {}", e))?;
    match entry.get_password() {
        Ok(key) => Ok(Some(key)),
        Err(keyring::Error::NoEntry) => Ok(None),
        Err(e) => Err(format!("Failed to get API key: {}", e)),
    }
}

#[tauri::command]
async fn delete_api_key(provider: String) -> Result<(), String> {
    let entry = keyring::Entry::new("paperagent", &provider)
        .map_err(|e| format!("Failed to create keyring entry: {}", e))?;
    entry
        .delete_password()
        .map_err(|e| format!("Failed to delete API key: {}", e))?;
    Ok(())
}

// Notification command
#[tauri::command]
async fn send_notification(app: AppHandle, title: String, body: String) -> Result<(), String> {
    app.notification()
        .builder()
        .title(&title)
        .body(&body)
        .show()
        .map_err(|e| format!("Failed to send notification: {}", e))?;
    Ok(())
}

// Settings commands
#[tauri::command]
async fn get_settings(app: AppHandle) -> Result<AppSettings, String> {
    let store = app
        .store("settings.json")
        .map_err(|e| format!("Failed to open store: {}", e))?;

    match store.get("settings") {
        Some(value) => {
            serde_json::from_value(value.clone()).map_err(|e| format!("Failed to parse settings: {}", e))
        }
        None => Ok(AppSettings::default()),
    }
}

#[tauri::command]
async fn save_settings(app: AppHandle, settings: AppSettings) -> Result<(), String> {
    let store = app
        .store("settings.json")
        .map_err(|e| format!("Failed to open store: {}", e))?;

    let value = serde_json::to_value(&settings).map_err(|e| format!("Failed to serialize settings: {}", e))?;
    store.set("settings", value);
    store.save().map_err(|e| format!("Failed to save store: {}", e))?;
    Ok(())
}

// Export diagnostic package
#[tauri::command]
async fn export_diagnostic(state: State<'_, BackendState>) -> Result<String, String> {
    let url = format!("http://localhost:{}/api/diagnostic/export", state.port);
    let resp = reqwest::get(&url)
        .await
        .map_err(|e| format!("Failed to export diagnostic: {}", e))?;

    if resp.status().is_success() {
        let result: serde_json::Value = resp
            .json()
            .await
            .map_err(|e| format!("Failed to parse response: {}", e))?;
        Ok(result["path"].as_str().unwrap_or("").to_string())
    } else {
        Err("Failed to export diagnostic package".to_string())
    }
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_store::Builder::default().build())
        .manage(BackendState {
            process: Mutex::new(None),
            port: 8000,
        })
        .setup(|app| {
            // Create system tray menu
            let quit = MenuItem::with_id(app, "quit", "Quit PaperAgent", true, None::<&str>)?;
            let show = MenuItem::with_id(app, "show", "Show Window", true, None::<&str>)?;
            let hide = MenuItem::with_id(app, "hide", "Hide to Tray", true, None::<&str>)?;

            let menu = Menu::with_items(app, &[&show, &hide, &quit])?;

            // Build tray icon
            let _tray = TrayIconBuilder::new()
                .menu(&menu)
                .tooltip("PaperAgent - AI Paper Tracking")
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "quit" => {
                        // Stop backend before quitting
                        if let Some(state) = app.try_state::<BackendState>() {
                            if let Ok(mut guard) = state.process.lock() {
                                if let Some(mut child) = guard.take() {
                                    let _ = child.kill();
                                }
                            }
                        }
                        app.exit(0);
                    }
                    "show" => {
                        if let Some(window) = app.get_webview_window("main") {
                            let _ = window.show();
                            let _ = window.set_focus();
                        }
                    }
                    "hide" => {
                        if let Some(window) = app.get_webview_window("main") {
                            let _ = window.hide();
                        }
                    }
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        let app = tray.app_handle();
                        if let Some(window) = app.get_webview_window("main") {
                            let _ = window.show();
                            let _ = window.set_focus();
                        }
                    }
                })
                .build(app)?;

            // Auto-start backend and wait for readiness
            let app_handle = app.handle().clone();
            tauri::async_runtime::spawn(async move {
                let _ = app_handle.emit("backend-startup-progress", serde_json::json!({
                    "attempt": 0,
                    "max_retries": 30,
                    "status": "starting",
                }));

                if let Some(state) = app_handle.try_state::<BackendState>() {
                    match start_backend_internal(&state).await {
                        Ok(_) => {
                            // Wait for backend to be ready with exponential backoff
                            let port = state.port;
                            let url = format!("http://localhost:{}/health", port);

                            for attempt in 0..30u32 {
                                let delay = std::cmp::min(500 * (3u64.pow(attempt) / 2u64.pow(attempt)), 5000);

                                let _ = app_handle.emit("backend-startup-progress", serde_json::json!({
                                    "attempt": attempt + 1,
                                    "max_retries": 30,
                                    "status": "waiting",
                                }));

                                if let Ok(resp) = reqwest::Client::new()
                                    .get(&url)
                                    .timeout(Duration::from_secs(3))
                                    .send()
                                    .await
                                {
                                    if resp.status().is_success() {
                                        let _ = app_handle.emit("backend-ready", serde_json::json!({
                                            "status": "ready",
                                            "attempts": attempt + 1,
                                        }));
                                        return;
                                    }
                                }

                                tokio::time::sleep(Duration::from_millis(delay)).await;
                            }

                            let _ = app_handle.emit("backend-startup-failed", serde_json::json!({
                                "status": "timeout",
                                "error": "Backend did not become ready",
                            }));
                        }
                        Err(e) => {
                            let _ = app_handle.emit("backend-startup-failed", serde_json::json!({
                                "status": "start_failed",
                                "error": e,
                            }));
                        }
                    }
                }
            });

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            start_backend,
            stop_backend,
            check_backend_health,
            check_backend_health_simple,
            wait_for_backend_ready,
            store_api_key,
            get_api_key,
            delete_api_key,
            send_notification,
            get_settings,
            save_settings,
            export_diagnostic,
        ])
        .on_window_event(|window, event| {
            // Hide to tray on close instead of quitting
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                let _ = window.hide();
                api.prevent_close();
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

async fn start_backend_internal(state: &BackendState) -> Result<(), String> {
    let mut process_guard = state.process.lock().map_err(|e| e.to_string())?;

    if process_guard.is_some() {
        return Ok(());
    }

    let child = Command::new("python")
        .args(["-m", "uvicorn", "src.web.app:app", "--port", &state.port.to_string()])
        .spawn()
        .map_err(|e| format!("Failed to start backend: {}", e))?;

    *process_guard = Some(child);
    Ok(())
}
