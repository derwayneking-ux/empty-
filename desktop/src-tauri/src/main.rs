// Desktop shell: opens the command-centre window and starts the Python core service
// (unless one is already listening on 127.0.0.1:8765). The core is stopped on exit.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command};
use std::sync::Mutex;
use std::time::Duration;

struct Core(Mutex<Option<Child>>);

fn core_running() -> bool {
    let addr: SocketAddr = "127.0.0.1:8765".parse().unwrap();
    TcpStream::connect_timeout(&addr, Duration::from_millis(300)).is_ok()
}

fn core_dir() -> PathBuf {
    if let Ok(dir) = std::env::var("ATLAS_CORE_DIR") {
        return PathBuf::from(dir);
    }
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../core")
}

fn python() -> String {
    if let Ok(p) = std::env::var("ATLAS_PYTHON") {
        return p;
    }
    let venv = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(if cfg!(windows) {
        "../../.venv/Scripts/python.exe"
    } else {
        "../../.venv/bin/python"
    });
    if venv.exists() {
        return venv.to_string_lossy().into_owned();
    }
    if cfg!(windows) { "python".into() } else { "python3".into() }
}

fn start_core() -> Option<Child> {
    if core_running() {
        return None;
    }
    match Command::new(python())
        .args(["-m", "atlas_core", "--port", "8765"])
        .current_dir(core_dir())
        .spawn()
    {
        Ok(child) => Some(child),
        Err(err) => {
            eprintln!("could not start the core service: {err}");
            None
        }
    }
}

fn main() {
    tauri::Builder::default()
        .manage(Core(Mutex::new(start_core())))
        .build(tauri::generate_context!())
        .expect("error while building the app")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                use tauri::Manager;
                if let Some(mut child) = app.state::<Core>().0.lock().unwrap().take() {
                    let _ = child.kill();
                }
            }
        });
}
