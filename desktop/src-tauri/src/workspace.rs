// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
//! A single, app-owned worker. Closing stdin initiates browser and planner teardown.
use serde_json::Value;
use std::{
    io::{BufRead, BufReader, Read, Write},
    path::Path,
    process::{Child, ChildStdout, Command, Stdio},
    sync::Mutex,
};
use tauri::Manager;

#[derive(Default)]
pub struct Workspace(Mutex<Option<Worker>>);

struct Worker {
    child: Child,
    output: BufReader<ChildStdout>,
}

impl Worker {
    fn start(root: &Path) -> Result<Self, String> {
        let engine = if cfg!(windows) {
            "qa-engine.exe"
        } else {
            "qa-engine"
        };
        let mut command = Command::new(root.join("engine").join(engine));
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        let mut child = command
            .arg("--workspace")
            .current_dir(root)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "unavailable")?;
        let output = BufReader::new(child.stdout.take().ok_or("unavailable")?);
        Ok(Self { child, output })
    }

    fn send(&mut self, payload: &[u8]) -> Result<Value, String> {
        self.child
            .stdin
            .as_mut()
            .ok_or("unavailable")?
            .write_all(payload)
            .map_err(|_| "unavailable")?;
        let mut reply = Vec::new();
        self.output
            .by_ref()
            .take(32 * 1024 * 1024)
            .read_until(b'\n', &mut reply)
            .map_err(|_| "unavailable")?;
        if reply.last() != Some(&b'\n') {
            return Err("unavailable".into());
        }
        serde_json::from_slice(&reply).map_err(|_| "unavailable".into())
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        self.child.stdin.take();
        let _ = self.child.wait();
    }
}

fn encode(input: &Value) -> Result<Vec<u8>, String> {
    match input["op"].as_str() {
        Some(
            "catalog" | "events" | "models" | "chat" | "run" | "upload" | "screenshot" | "confirm"
            | "stop" | "pause" | "resume" | "retry" | "redirect"
            | "new-chat" | "export" | "close-browser" | "record-start" | "record-stop"
            | "record-discard" | "panel-state" | "panel-visibility" | "panel-intent",
        ) => (),
        _ => return Err("denied".into()),
    }
    if input["op"].as_str() == Some("panel-intent") {
        let body = input["body"].as_object().ok_or("invalid")?;
        for k in body.keys() {
            if !matches!(k.as_str(), "run_seq" | "epoch" | "intent" | "approved_nonce") {
                return Err("denied".into());
            }
        }
        let intent = body.get("intent").and_then(|v| v.as_str()).ok_or("invalid")?;
        if !matches!(
            intent,
            "stop" | "pause" | "resume" | "show_target" | "expand" | "collapse"
        ) {
            return Err("denied".into());
        }
        if !body.get("run_seq").map(|v| v.is_u64()).unwrap_or(false)
            || !body.get("epoch").map(|v| v.is_u64()).unwrap_or(false)
        {
            return Err("invalid".into());
        }
    }
    let mut bytes = serde_json::to_vec(input).map_err(|_| "invalid")?;
    bytes.push(b'\n');
    if bytes.len() > 8 * 1024 * 1024 {
        return Err("invalid".into());
    }
    Ok(bytes)
}

pub fn prewarm(app: tauri::AppHandle) {
    let Ok(root) = app.path().resource_dir() else {
        return;
    };
    tauri::async_runtime::spawn_blocking(move || {
        let state = app.state::<Workspace>();
        let Ok(mut slot) = state.0.lock() else {
            return;
        };
        if slot.is_none() {
            if let Ok(worker) = Worker::start(&root) {
                *slot = Some(worker);
            }
        }
    });
}

#[tauri::command]
pub async fn studio(app: tauri::AppHandle, input: Value) -> Result<Value, String> {
    let payload = encode(&input)?;
    let root = app.path().resource_dir().map_err(|_| "unavailable")?;
    tauri::async_runtime::spawn_blocking(move || {
        let state = app.state::<Workspace>();
        let mut slot = state.0.lock().map_err(|_| "busy")?;
        if slot.is_none() {
            *slot = Some(Worker::start(&root)?);
        }
        let result = slot.as_mut().ok_or("unavailable")?.send(&payload);
        if result.is_err() {
            slot.take();
        }
        result
    })
    .await
    .map_err(|_| "unavailable")?
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn isolation_and_framing() {
        assert!(encode(&Value::Null).is_err());
        for op in ["view", "set", "project", "shell", "add", "record-eval"] {
            assert!(encode(&json!({"op":op})).is_err());
        }
        for op in ["record-start", "record-stop", "record-discard", "pause", "resume", "retry", "redirect", "panel-state", "panel-visibility"] {
            assert!(encode(&json!({"op": op})).is_ok());
        }
        assert!(encode(&json!({"op":"panel-intent","body":{"run_seq":1,"epoch":0,"intent":"pause","approved_nonce":null}})).is_ok());
        assert!(encode(&json!({"op":"panel-intent","body":{"run_seq":1,"epoch":0,"intent":"exec_script"}})).is_err());
        assert!(encode(&json!({"op":"panel-intent","body":{"run_seq":1,"epoch":0,"intent":"pause","extra":1}})).is_err());
        let line = encode(&json!({"op":"chat","body":{"goal":"one\ntwo"}})).unwrap();
        assert_eq!(line.iter().filter(|b| **b == b'\n').count(), 1);
        assert!(encode(&json!({"op":"upload","data":"x".repeat(8*1024*1024)})).is_err());
    }
}
