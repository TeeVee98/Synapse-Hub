// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
//! Independent native project-root grant and serialized runner supervision.
//!
//! Strictly isolated from M23S report source grants: authorizing a report folder
//! never implies permission to plan or execute project code.
use serde_json::Value;
use std::{
    io::{Read, Write},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::Mutex,
};
use tauri::Manager;

pub const MAX_PROJECT_OUTPUT_BYTES: u64 = 4 * 1024 * 1024;

#[derive(Default)]
pub struct ProjectGrants(pub Mutex<Option<PathBuf>>);

#[derive(Default)]
pub struct ProjectRunner(pub Mutex<Option<Child>>);

impl Drop for ProjectRunner {
    fn drop(&mut self) {
        if let Ok(mut guard) = self.0.lock() {
            if let Some(mut child) = guard.take() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}

pub fn is_allowed_project_op(op: &str) -> bool {
    matches!(
        op,
        "project-plan" | "project-read" | "project-execute" | "project-stop"
    )
}

pub fn authorize_project(input: &Value, granted: Option<&Path>) -> bool {
    let Some(op) = input["op"].as_str() else {
        return false;
    };
    if !is_allowed_project_op(op) {
        return false;
    }
    if op == "project-stop" {
        return true;
    }
    let Some(root_str) = input["project_root"].as_str() else {
        return false;
    };
    let Some(grant_path) = granted else {
        return false;
    };
    if Path::new(root_str) != grant_path {
        return false;
    }
    if op == "project-execute" {
        let confirmed = input["confirmed"].as_bool() == Some(true);
        let digest_ok = input["selection_digest"]
            .as_str()
            .is_some_and(|s| s.len() == 64 && s.chars().all(|c| c.is_ascii_hexdigit()));
        return confirmed && digest_ok;
    }
    true
}

#[tauri::command]
pub async fn pick_project_root(app: tauri::AppHandle) -> Result<Option<String>, String> {
    let choice = rfd::AsyncFileDialog::new().pick_folder().await;
    let Some(handle) = choice else {
        return Ok(None);
    };
    let path = handle.path().to_path_buf();
    if std::fs::symlink_metadata(&path).is_ok_and(|m| m.file_type().is_symlink()) {
        return Err("denied".into());
    }
    let label = path.to_string_lossy().into_owned();
    *app.state::<ProjectGrants>().0.lock().map_err(|_| "busy")? = Some(path);
    Ok(Some(label))
}

#[tauri::command]
pub async fn project_run(app: tauri::AppHandle, input: Value) -> Result<Value, String> {
    let op = input["op"].as_str().ok_or("denied")?;
    if op == "project-stop" {
        let state = app.state::<ProjectRunner>();
        let mut guard = state.0.lock().map_err(|_| "busy")?;
        if let Some(mut child) = guard.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
        return Ok(serde_json::json!({"ok": true, "stopped": true}));
    }
    {
        let grant_state = app.state::<ProjectGrants>();
        let guard = grant_state.0.lock().map_err(|_| "busy")?;
        if !authorize_project(&input, guard.as_deref()) {
            return Err("denied".into());
        }
    }
    let payload = serde_json::to_vec(&input).map_err(|_| "invalid")?;
    if payload.len() > 65536 {
        return Err("invalid".into());
    }
    let root = app.path().resource_dir().map_err(|_| "unavailable")?;
    tauri::async_runtime::spawn_blocking(move || {
        let engine = root.join("engine").join(if cfg!(windows) {
            "qa-engine.exe"
        } else {
            "qa-engine"
        });
        let runner_state = app.state::<ProjectRunner>();
        {
            let guard = runner_state.0.lock().map_err(|_| "busy")?;
            if guard.is_some() {
                return Err("busy".into());
            }
        }
        let mut child = Command::new(engine)
            .arg("--project-worker")
            .current_dir(&root)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "unavailable")?;
        if let Some(mut stdin) = child.stdin.take() {
            stdin.write_all(&payload).map_err(|_| "unavailable")?;
        }
        let stdout = child.stdout.take().ok_or("unavailable")?;
        *runner_state.0.lock().map_err(|_| "busy")? = Some(child);
        let mut buf = Vec::new();
        let read_res = stdout.take(MAX_PROJECT_OUTPUT_BYTES).read_to_end(&mut buf);
        let status = runner_state
            .0
            .lock()
            .map_err(|_| "busy")?
            .take()
            .ok_or("unavailable")?
            .wait()
            .map_err(|_| "unavailable")?;
        read_res.map_err(|_| "unavailable")?;
        if !status.success() {
            return Err("invalid".into());
        }
        serde_json::from_slice(&buf).map_err(|_| "unavailable".into())
    })
    .await
    .map_err(|_| "unavailable")?
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn independent_grant_enforces_consent_digest_and_root() {
        let root = Path::new("trusted-proj");
        let digest = "a".repeat(64);
        assert!(!authorize_project(&json!({"op": "project-plan", "project_root": "trusted-proj"}), None));
        assert!(!authorize_project(&json!({"op": "project-plan", "project_root": "other"}), Some(root)));
        assert!(!authorize_project(&json!({"op": "project-shell", "project_root": "trusted-proj"}), Some(root)));
        assert!(authorize_project(&json!({"op": "project-plan", "project_root": "trusted-proj"}), Some(root)));
        assert!(authorize_project(&json!({"op": "project-read", "project_root": "trusted-proj"}), Some(root)));
        assert!(!authorize_project(
            &json!({"op": "project-execute", "project_root": "trusted-proj", "confirmed": false, "selection_digest": digest}),
            Some(root)
        ));
        assert!(!authorize_project(
            &json!({"op": "project-execute", "project_root": "trusted-proj", "confirmed": true, "selection_digest": "short"}),
            Some(root)
        ));
        assert!(authorize_project(
            &json!({"op": "project-execute", "project_root": "trusted-proj", "confirmed": true, "selection_digest": digest}),
            Some(root)
        ));
        assert!(authorize_project(&json!({"op": "project-stop"}), None));
    }
}
