use std::net::TcpStream;
use std::time::Duration;

use tauri::Manager;
use tauri_plugin_shell::process::CommandEvent;
use tauri_plugin_shell::ShellExt;

// Must match backend_entry.py's DAW_MCP_DESKTOP_PORT default. Note this is
// NOT "binaries/daw-mcp-backend" — tauri-build's copy_binaries() (see
// tauri-build's build.rs) copies the externalBin entry to
// <target_dir>/<name-with-target-triple-suffix-stripped>, directly beside
// the compiled exe with no "binaries/" subdirectory, and
// Command::new_sidecar() resolves relative to current_exe()'s own
// directory — the string passed here must match that stripped name
// exactly (confirmed by reading tauri-plugin-shell's relative_command_path
// and tauri-build's copy_binaries source directly, not assumed from docs).
const BACKEND_PORT: u16 = 8743;
const SIDECAR_NAME: &str = "daw-mcp-backend";

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
  tauri::Builder::default()
    .plugin(tauri_plugin_shell::init())
    .plugin(tauri_plugin_process::init())
    .plugin(tauri_plugin_updater::Builder::new().build())
    .setup(|app| {
      if cfg!(debug_assertions) {
        app.handle().plugin(
          tauri_plugin_log::Builder::default()
            .level(log::LevelFilter::Info)
            .build(),
        )?;
      }

      // Spawn the frozen chat_app FastAPI server as a sidecar — this is
      // the SAME backend the browser-based dev setup runs, just frozen by
      // PyInstaller (see desktop/backend.spec). The window starts on a
      // static loading page (frontend-placeholder/) and gets navigated to
      // the sidecar's real URL once it's actually accepting connections.
      let (mut rx, _child) = app
        .shell()
        .sidecar(SIDECAR_NAME)
        .expect("failed to create sidecar command — check tauri.conf.json's externalBin")
        .spawn()
        .expect("failed to spawn daw-mcp backend sidecar");

      // Drain the sidecar's stdout/stderr into the app's own log rather
      // than letting it vanish — the only way to see backend errors
      // during dev otherwise. The child handle is intentionally dropped
      // here (not stored): Tauri kills sidecar processes on app exit on
      // its own, and this scaffold doesn't need to signal it beyond that.
      tauri::async_runtime::spawn(async move {
        while let Some(event) = rx.recv().await {
          match event {
            CommandEvent::Stdout(line) => {
              log::info!("[backend] {}", String::from_utf8_lossy(&line));
            }
            CommandEvent::Stderr(line) => {
              log::warn!("[backend] {}", String::from_utf8_lossy(&line));
            }
            _ => {}
          }
        }
      });

      // Poll the sidecar's port on a plain OS thread (no async runtime
      // needed for a blocking TcpStream::connect loop) and navigate the
      // main window once it's up — same health-check-before-load pattern
      // the plan calls for.
      let app_handle = app.handle().clone();
      std::thread::spawn(move || {
        let addr = format!("127.0.0.1:{BACKEND_PORT}");
        for _ in 0..150 {
          if TcpStream::connect(&addr).is_ok() {
            if let Some(window) = app_handle.get_webview_window("main") {
              let url = format!("http://127.0.0.1:{BACKEND_PORT}")
                .parse()
                .expect("backend URL must be valid");
              if let Err(err) = window.navigate(url) {
                log::error!("failed to navigate to backend URL: {err}");
              }
            }
            return;
          }
          std::thread::sleep(Duration::from_millis(200));
        }
        log::error!("daw-mcp backend never became reachable on {addr} after 30s");
      });

      Ok(())
    })
    .run(tauri::generate_context!())
    .expect("error while running tauri application");
}
