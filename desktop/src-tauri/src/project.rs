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
pub struct ProjectRunner(pub Mutex<Option<Child>>, Mutex<Option<Value>>);

fn stop_owned(child: &mut Child) -> Result<bool, String> {
    if child.try_wait().map_err(|_| "unavailable")?.is_some() {
        return Ok(false);
    }
    #[cfg(windows)]
    let status = {
        let system = PathBuf::from(std::env::var_os("SystemRoot").ok_or("unavailable")?);
        Command::new(system.join("System32").join("taskkill.exe"))
            .args(["/PID", &child.id().to_string(), "/T", "/F"]).output()
    };
    #[cfg(unix)]
    let status = Command::new("/bin/kill")
        .args(["-KILL", "--", &format!("-{}", child.id())]).output();
    if !status.map_err(|_| "unavailable")?.status.success() {
        return Err("unavailable".into());
    }
    child.wait().map_err(|_| "unavailable")?;
    Ok(true)
}

fn worker_command(root: &Path, project: &Path) -> Result<Command, String> {
    // The renderer never chooses an executable or a module search path.
    if let (Some(py), Some(hub)) = (std::env::var_os("SYNAPSE_HUB_PYTHON"), std::env::var_os("SYNAPSE_HUB_ROOT")) {
        let py = PathBuf::from(py);
        let hub = PathBuf::from(hub);
        if !py.is_absolute() || !hub.is_absolute() { return Err("denied".into()); }
        let project = project.canonicalize().map_err(|_| "denied")?;
        let hub = hub.canonicalize().map_err(|_| "denied")?;
        if py.canonicalize().map_err(|_| "denied")?.starts_with(&project)
            || hub.starts_with(&project) || !hub.join("desktop/service.py").is_file() {
            return Err("denied".into());
        }
        let mut cmd = Command::new(py);
        cmd.current_dir(&hub).arg("-I").arg("-c")
            .arg("import os,sys,runpy;sys.path.insert(0,os.getcwd());runpy.run_module('desktop.service',run_name='__main__')");
        return Ok(cmd);
    }
    let mut command = Command::new(root.join("engine").join(if cfg!(windows) { "qa-engine.exe" } else { "qa-engine" }));
    command.current_dir(root);
    Ok(command)
}

fn bind_execution(input: &mut Value, plan: &Value) -> Result<(), String> {
    if !plan["runtime_ready"].as_bool().unwrap_or(false)
        || plan["project_root"] != input["project_root"]
        || plan["selection_digest"] != input["selection_digest"] {
        return Err("stale".into());
    }
    for key in ["paths", "expires_at", "runtime_id"] {
        input[key] = plan[key].clone();
    }
    Ok(())
}

impl Drop for ProjectRunner {
    fn drop(&mut self) {
        if let Ok(mut guard) = self.0.lock() {
            if let Some(mut child) = guard.take() {
                if stop_owned(&mut child).is_err() { eprintln!("Project cleanup failed"); }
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
    *app.state::<ProjectRunner>().1.lock().map_err(|_| "busy")? = None;
    *app.state::<ProjectGrants>().0.lock().map_err(|_| "busy")? = Some(path);
    Ok(Some(label))
}

#[tauri::command]
pub async fn project_run(app: tauri::AppHandle, input: Value) -> Result<Value, String> {
    let mut input = input;
    let op = input["op"].as_str().ok_or("denied")?.to_owned();
    if op == "project-stop" {
        let state = app.state::<ProjectRunner>();
        let mut guard = state.0.lock().map_err(|_| "busy")?;
        let stopped = match guard.as_mut() {
            Some(child) => stop_owned(child)?,
            None => false,
        };
        // Leave the reservation in place until the original reader reaps its own job.
        return Ok(serde_json::json!({"ok": true, "stopped": stopped}));
    }
    let root = app.path().resource_dir().map_err(|_| "unavailable")?;
    tauri::async_runtime::spawn_blocking(move || {
        let runner = app.state::<ProjectRunner>();
        let mut slot = runner.0.lock().map_err(|_| "busy")?;
        if slot.is_some() { return Err("busy".to_string()); }
        let granted = app.state::<ProjectGrants>().0.lock().map_err(|_| "busy")?.clone();
        if !authorize_project(&input, granted.as_deref()) { return Err("denied".into()); }
        let project = granted.ok_or("denied")?;
        if op == "project-execute" {
            let plan = runner.1.lock().map_err(|_| "busy")?.take().ok_or("stale")?;
            bind_execution(&mut input, &plan)?;
        } else if op == "project-plan" {
            *runner.1.lock().map_err(|_| "busy")? = None;
        }
        let payload = serde_json::to_vec(&input).map_err(|_| "invalid")?;
        if payload.len() > 65536 { return Err("invalid".into()); }
        let mut command = worker_command(&root, &project)?;
        #[cfg(unix)]
        {
            use std::os::unix::process::CommandExt;
            command.process_group(0);
        }
        let mut child = command.arg("--project-worker").stdin(Stdio::piped())
            .stdout(Stdio::piped()).stderr(Stdio::null()).spawn().map_err(|_| "unavailable")?;
        let stdout = child.stdout.take();
        if stdout.is_none() || !child.stdin.take().is_some_and(|mut fp| fp.write_all(&payload).is_ok()) {
            stop_owned(&mut child)?;
            return Err("unavailable".into());
        }
        *slot = Some(child);
        drop(slot);
        let mut buf = Vec::new();
        let read = stdout.ok_or("unavailable")?.take(MAX_PROJECT_OUTPUT_BYTES + 1).read_to_end(&mut buf);
        let mut slot = runner.0.lock().map_err(|_| "busy")?;
        let mut child = slot.take().ok_or("unavailable")?;
        if read.is_err() || buf.len() > MAX_PROJECT_OUTPUT_BYTES as usize {
            stop_owned(&mut child)?;
            return Err("unavailable".into());
        }
        if !child.wait().map_err(|_| "unavailable")?.success() { return Err("unavailable".into()); }
        let reply: Value = serde_json::from_slice(&buf).map_err(|_| "invalid")?;
        if op == "project-plan" && reply["runtime_ready"] == true {
            *runner.1.lock().map_err(|_| "busy")? = Some(reply.clone());
        }
        Ok(reply)
    }).await.map_err(|_| "unavailable")?
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn only_native_plan_can_select_paths() {
        let mut cmd = json!({"project_root":"root","selection_digest":"a","paths":["other.py"]});
        let plan = json!({"project_root":"root","selection_digest":"a","paths":["chosen.py"],"runtime_ready":true});
        bind_execution(&mut cmd, &plan).unwrap();
        assert_eq!(cmd["paths"], plan["paths"]);
        cmd["project_root"] = json!("changed");
        assert!(bind_execution(&mut cmd, &plan).is_err());
    }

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
