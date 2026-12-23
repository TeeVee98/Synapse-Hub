// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod project;
mod qc;
mod workspace;
use serde_json::Value;
use std::{
    io::Write,
    path::PathBuf,
    process::{Command, Stdio},
    sync::Mutex,
};
use tauri::Manager;

#[derive(Default)]
struct Selected(Mutex<Option<PathBuf>>);

#[tauri::command]
async fn choose(app: tauri::AppHandle) -> Result<Option<String>, String> {
    let choice = rfd::AsyncFileDialog::new().pick_folder().await;
    let path = choice.map(|file| file.path().to_path_buf());
    let name = path.as_ref().map(|p| p.to_string_lossy().into_owned());
    *app.state::<Selected>().0.lock().map_err(|_| "busy")? = path;
    Ok(name)
}

fn authorize(input: &Value, selected: Option<&std::path::Path>) -> bool {
    match input["op"].as_str() {
        Some("preview" | "project" | "add") => matches!((selected, input["folder"].as_str()),
            (Some(path), Some(name)) if path == std::path::Path::new(name)),
        Some("view" | "list" | "set" | "limit" | "pause" | "resume" | "remove" | "github") => true,
        Some(op) if op.starts_with("qc_") => qc::is_allowed_qc_op(op),
        _ => false,
    }
}

fn invoke_worker(root: PathBuf, input: Value) -> Result<Value, String> {
    let payload = serde_json::to_vec(&input).map_err(|_| "invalid")?;
    if payload.len() > 65536 {
        return Err("invalid".into());
    }
    let engine = root.join("engine").join(if cfg!(windows) {
        "qa-engine.exe"
    } else {
        "qa-engine"
    });
    #[cfg(target_os = "macos")]
    let mut command = {
        let mut c = Command::new("/usr/bin/sandbox-exec");
        c.args(["-p", "(version 1)(allow default)(deny network*)"])
            .arg(engine);
        c
    };
    #[cfg(not(target_os = "macos"))]
    let mut command = Command::new(engine);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut proc = command
        .current_dir(root)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "unavailable")?;
    let sent = proc.stdin.take().ok_or("unavailable")?.write_all(&payload);
    let result = proc.wait_with_output().map_err(|_| "unavailable")?;
    sent.map_err(|_| "unavailable")?;
    match result.status.code() {
        Some(0) => serde_json::from_slice(&result.stdout).map_err(|_| "unavailable".into()),
        Some(3) => Err("busy".into()),
        Some(4) => Err("stale".into()),
        Some(5) => Err("full".into()),
        _ => Err("invalid".into()),
    }
}

#[tauri::command]
async fn request(app: tauri::AppHandle, input: Value) -> Result<Value, String> {
    {
        let state = app.state::<Selected>();
        let mut path = state.0.lock().map_err(|_| "busy")?;
        if !authorize(&input, path.as_deref()) {
            return Err("denied".into());
        }
        if matches!(input["op"].as_str(), Some("project" | "add")) {
            path.take();
        }
    }
    if input["op"].as_str().is_some_and(qc::requires_grant) {
        qc::check_grant(&app.state::<qc::QcGrants>(), &input)?;
    }
    let root = app.path().resource_dir().map_err(|_| "unavailable")?;
    tauri::async_runtime::spawn_blocking(move || invoke_worker(root, input))
        .await
        .map_err(|_| "unavailable")?
}

fn main() {
    tauri::Builder::default()
        .manage(Selected::default())
        .manage(qc::QcGrants::default())
        .manage(project::ProjectGrants::default())
        .manage(project::ProjectRunner::default())
        .manage(workspace::Workspace::default())
        .setup(|app| {
            workspace::prewarm(app.handle().clone());
            Ok(())
        })
        .plugin(
            tauri::plugin::Builder::<tauri::Wry>::new("offline")
                .on_navigation(|_, url| {
                    matches!(
                        (url.scheme(), url.host_str()),
                        ("tauri", Some("localhost")) | ("http" | "https", Some("tauri.localhost"))
                    )
                })
                .build(),
        )
        .invoke_handler(tauri::generate_handler![
            choose,
            request,
            qc::pick_qc_file,
            qc::pick_qc_export,
            project::pick_project_root,
            project::project_run,
            workspace::studio
        ])
        .run(tauri::generate_context!())
        .expect("Desktop startup failed");
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    #[test]
    fn deny_unselected_paths_and_commands() {
        let grant = std::path::Path::new("approved");
        let req = json!({"op":"project","folder":"approved"});
        assert!(authorize(&req, Some(grant)));
        assert!(!authorize(&req, None));
        assert!(!authorize(
            &json!({"op":"add","folder":"elsewhere"}),
            Some(grant)
        ));
        assert!(!authorize(&json!({"op":"run"}), Some(grant)));
        assert!(!authorize(&Value::Null, None));
        assert!(authorize(&json!({"op":"list"}), None));
    }
}
