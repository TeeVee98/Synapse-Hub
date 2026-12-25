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

#[allow(dead_code)]
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CycleGrantEnvelope {
    pub grant_id: String,
    pub project_root: PathBuf,
    pub candidate_sha: String,
    pub evidence_digest: String,
    pub goal_digest: String,
    pub manifest_digest: String,
    pub max_attempts: u32,
    pub allow_remediation: bool,
    pub allow_defect_writes: bool,
    pub scope_digest: String,
    pub expires_at_ms: u64,
    pub consumed: bool,
    pub revoked: bool,
}

#[derive(Default)]
pub struct CycleGrants(pub Mutex<std::collections::HashMap<String, CycleGrantEnvelope>>);

static CYCLE_GRANT_SEQ: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(1);

#[allow(dead_code)]
fn is_hex_digest(s: &str) -> bool {
    s.len() == 64 && s.chars().all(|c| c.is_ascii_hexdigit())
}

#[allow(dead_code)]
fn has_symlink_or_reparse(meta: &std::fs::Metadata) -> bool {
    if meta.file_type().is_symlink() {
        return true;
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        return meta.file_attributes() & 0x0400 != 0;
    }
    #[cfg(not(windows))]
    false
}

#[allow(dead_code)]
fn validate_project_path(project_root: &Path) -> Result<PathBuf, String> {
    if project_root.as_os_str().is_empty() || !project_root.is_absolute() {
        return Err("denied".into());
    }
    if project_root
        .components()
        .any(|c| matches!(c, std::path::Component::ParentDir))
    {
        return Err("denied".into());
    }
    let meta = std::fs::symlink_metadata(project_root).map_err(|_| "denied")?;
    if has_symlink_or_reparse(&meta) || !meta.is_dir() {
        return Err("denied".into());
    }
    project_root.canonicalize().map_err(|_| "denied".into())
}

#[allow(dead_code)]
pub fn compute_cycle_scope_digest(
    project_root: &Path,
    candidate_sha: &str,
    goal_digest: &str,
    manifest_digest: &str,
    max_attempts: u32,
    allow_remediation: bool,
    allow_defect_writes: bool,
) -> String {
    let raw = format!(
        "{}|{}|{}|{}|{}|{}|{}",
        project_root.to_string_lossy(),
        candidate_sha,
        goal_digest,
        manifest_digest,
        max_attempts,
        allow_remediation,
        allow_defect_writes
    );
    crate::qc::sha256_hex(raw.as_bytes())
}

#[allow(dead_code)]
fn next_cycle_grant_id(now_ms: u64) -> String {
    use std::collections::hash_map::RandomState;
    use std::hash::{BuildHasher, Hasher};
    let seq = CYCLE_GRANT_SEQ.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
    let mut h = RandomState::new().build_hasher();
    h.write_u64(seq);
    h.write_u64(now_ms);
    let a = h.finish();
    let mut h2 = RandomState::new().build_hasher();
    h2.write_u64(a.rotate_left(13));
    h2.write_u64(std::process::id() as u64);
    format!("cg_{a:016x}{:016x}", h2.finish())
}

#[allow(dead_code, clippy::too_many_arguments)]
pub fn issue_cycle_grant(
    grants: &CycleGrants,
    project_root: &Path,
    candidate_sha: &str,
    evidence_digest: &str,
    goal_digest: &str,
    manifest_digest: &str,
    max_attempts: u32,
    allow_remediation: bool,
    allow_defect_writes: bool,
    ttl_ms: u64,
    now_ms: u64,
) -> Result<Value, String> {
    let canonical = validate_project_path(project_root)?;
    if candidate_sha.trim().is_empty()
        || !is_hex_digest(evidence_digest)
        || !is_hex_digest(goal_digest)
        || !is_hex_digest(manifest_digest)
        || max_attempts == 0
        || max_attempts > 10
        || ttl_ms == 0
        || ttl_ms > 3_600_000
    {
        return Err("invalid".into());
    }
    let scope_digest = compute_cycle_scope_digest(
        &canonical,
        candidate_sha,
        goal_digest,
        manifest_digest,
        max_attempts,
        allow_remediation,
        allow_defect_writes,
    );
    let grant_id = next_cycle_grant_id(now_ms);
    let expires_at_ms = now_ms.checked_add(ttl_ms).ok_or("invalid")?;
    let env = CycleGrantEnvelope {
        grant_id: grant_id.clone(),
        project_root: canonical,
        candidate_sha: candidate_sha.to_owned(),
        evidence_digest: evidence_digest.to_owned(),
        goal_digest: goal_digest.to_owned(),
        manifest_digest: manifest_digest.to_owned(),
        max_attempts,
        allow_remediation,
        allow_defect_writes,
        scope_digest: scope_digest.clone(),
        expires_at_ms,
        consumed: false,
        revoked: false,
    };
    grants.0.lock().map_err(|_| "busy")?.insert(grant_id.clone(), env);
    Ok(serde_json::json!({
        "grant_id": grant_id,
        "candidate_sha": candidate_sha,
        "evidence_digest": evidence_digest,
        "status": "granted",
        "scope_digest": scope_digest,
    }))
}

#[allow(dead_code)]
pub fn verify_cycle_grant_at(
    grants: &CycleGrants,
    req: &Value,
    now_ms: u64,
    consume: bool,
) -> Result<Value, String> {
    let grant_id = req["grant_id"].as_str().ok_or("denied")?;
    let root_str = req["project_root"].as_str().ok_or("denied")?;
    let candidate_sha = req["candidate_sha"].as_str().ok_or("denied")?;
    let goal_digest = req["goal_digest"].as_str().ok_or("denied")?;
    let manifest_digest = req["manifest_digest"].as_str().ok_or("denied")?;
    let max_attempts = u32::try_from(req["max_attempts"].as_u64().ok_or("denied")?).map_err(|_| "denied")?;
    let allow_remediation = req["allow_remediation"].as_bool().ok_or("denied")?;
    let allow_defect_writes = req["allow_defect_writes"].as_bool().ok_or("denied")?;
    let claimed_scope = req["scope_digest"].as_str().ok_or("denied")?;
    let canonical = validate_project_path(Path::new(root_str))?;
    let computed_scope = compute_cycle_scope_digest(
        &canonical,
        candidate_sha,
        goal_digest,
        manifest_digest,
        max_attempts,
        allow_remediation,
        allow_defect_writes,
    );
    let mut guard = grants.0.lock().map_err(|_| "busy")?;
    let env = guard.get_mut(grant_id).ok_or("denied")?;
    if env.revoked || env.consumed || now_ms >= env.expires_at_ms {
        return Err("denied".into());
    }
    if env.project_root != canonical
        || env.candidate_sha != candidate_sha
        || env.goal_digest != goal_digest
        || env.manifest_digest != manifest_digest
        || env.max_attempts != max_attempts
        || env.allow_remediation != allow_remediation
        || env.allow_defect_writes != allow_defect_writes
        || env.scope_digest != claimed_scope
        || env.scope_digest != computed_scope
    {
        return Err("denied".into());
    }
    if consume {
        env.consumed = true;
    }
    Ok(serde_json::json!({
        "grant_id": env.grant_id,
        "candidate_sha": env.candidate_sha,
        "evidence_digest": env.evidence_digest,
        "status": "authorized",
        "scope_digest": env.scope_digest,
    }))
}

#[allow(dead_code)]
pub fn revoke_cycle_grant(grants: &CycleGrants, grant_id: &str) -> Result<Value, String> {
    let mut guard = grants.0.lock().map_err(|_| "busy")?;
    let env = guard.get_mut(grant_id).ok_or("denied")?;
    env.revoked = true;
    Ok(serde_json::json!({
        "grant_id": env.grant_id,
        "candidate_sha": env.candidate_sha,
        "evidence_digest": env.evidence_digest,
        "status": "revoked",
        "scope_digest": env.scope_digest,
    }))
}

#[allow(dead_code)]
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ConnectorGrantEnvelope {
    pub grant_id: String,
    pub project_root: PathBuf,
    pub adapter: String,
    pub operation: String,
    pub destination: String,
    pub account: String,
    pub payload_digest: String,
    pub scope_digest: String,
    pub expires_at_ms: u64,
    pub consumed: bool,
    pub revoked: bool,
}

#[derive(Default)]
pub struct ConnectorGrants(pub Mutex<std::collections::HashMap<String, ConnectorGrantEnvelope>>);

#[allow(dead_code)]
fn is_allowed_connector_adapter(adapter: &str) -> bool {
    matches!(adapter, "jira" | "github" | "gitlab")
}

#[allow(dead_code)]
pub fn compute_connector_scope_digest(
    project_root: &Path,
    adapter: &str,
    operation: &str,
    destination: &str,
    account: &str,
    payload_digest: &str,
) -> String {
    let raw = format!(
        "{}|{}|{}|{}|{}|{}",
        project_root.to_string_lossy(),
        adapter,
        operation,
        destination,
        account,
        payload_digest
    );
    crate::qc::sha256_hex(raw.as_bytes())
}

#[allow(dead_code, clippy::too_many_arguments)]
pub fn issue_connector_grant(
    grants: &ConnectorGrants,
    project_root: &Path,
    adapter: &str,
    operation: &str,
    destination: &str,
    account: &str,
    payload_digest: &str,
    ttl_ms: u64,
    now_ms: u64,
) -> Result<Value, String> {
    let canonical = validate_project_path(project_root)?;
    if !is_allowed_connector_adapter(adapter)
        || operation.trim().is_empty()
        || destination.trim().is_empty()
        || account.trim().is_empty()
        || !is_hex_digest(payload_digest)
        || ttl_ms == 0
        || ttl_ms > 3_600_000
    {
        return Err("invalid".into());
    }
    let scope_digest = compute_connector_scope_digest(
        &canonical,
        adapter,
        operation,
        destination,
        account,
        payload_digest,
    );
    let grant_id = format!("cn_{}", &next_cycle_grant_id(now_ms)[3..]);
    let expires_at_ms = now_ms.checked_add(ttl_ms).ok_or("invalid")?;
    let env = ConnectorGrantEnvelope {
        grant_id: grant_id.clone(),
        project_root: canonical,
        adapter: adapter.to_owned(),
        operation: operation.to_owned(),
        destination: destination.to_owned(),
        account: account.to_owned(),
        payload_digest: payload_digest.to_owned(),
        scope_digest: scope_digest.clone(),
        expires_at_ms,
        consumed: false,
        revoked: false,
    };
    grants.0.lock().map_err(|_| "busy")?.insert(grant_id.clone(), env);
    Ok(serde_json::json!({
        "grant_id": grant_id,
        "adapter": adapter,
        "operation": operation,
        "payload_digest": payload_digest,
        "status": "granted",
        "scope_digest": scope_digest,
    }))
}

#[allow(dead_code)]
pub fn verify_connector_grant_at(
    grants: &ConnectorGrants,
    req: &Value,
    now_ms: u64,
    consume: bool,
) -> Result<Value, String> {
    let grant_id = req["grant_id"].as_str().ok_or("denied")?;
    let root_str = req["project_root"].as_str().ok_or("denied")?;
    let adapter = req["adapter"].as_str().ok_or("denied")?;
    let operation = req["operation"].as_str().ok_or("denied")?;
    let destination = req["destination"].as_str().ok_or("denied")?;
    let account = req["account"].as_str().ok_or("denied")?;
    let payload_digest = req["payload_digest"].as_str().ok_or("denied")?;
    let claimed_scope = req["scope_digest"].as_str().ok_or("denied")?;
    let canonical = validate_project_path(Path::new(root_str))?;
    let computed_scope = compute_connector_scope_digest(
        &canonical,
        adapter,
        operation,
        destination,
        account,
        payload_digest,
    );
    let mut guard = grants.0.lock().map_err(|_| "busy")?;
    let env = guard.get_mut(grant_id).ok_or("denied")?;
    if env.revoked || env.consumed || now_ms >= env.expires_at_ms {
        return Err("denied".into());
    }
    if env.project_root != canonical
        || env.adapter != adapter
        || env.operation != operation
        || env.destination != destination
        || env.account != account
        || env.payload_digest != payload_digest
        || env.scope_digest != claimed_scope
        || env.scope_digest != computed_scope
    {
        return Err("denied".into());
    }
    if consume {
        env.consumed = true;
    }
    Ok(serde_json::json!({
        "grant_id": env.grant_id,
        "adapter": env.adapter,
        "operation": env.operation,
        "payload_digest": env.payload_digest,
        "status": "authorized",
        "scope_digest": env.scope_digest,
    }))
}

#[allow(dead_code)]
pub fn revoke_connector_grant(grants: &ConnectorGrants, grant_id: &str) -> Result<Value, String> {
    let mut guard = grants.0.lock().map_err(|_| "busy")?;
    let env = guard.get_mut(grant_id).ok_or("denied")?;
    env.revoked = true;
    Ok(serde_json::json!({
        "grant_id": env.grant_id,
        "status": "revoked",
        "scope_digest": env.scope_digest,
    }))
}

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
        "project-plan"
            | "project-read"
            | "project-execute"
            | "project-stop"
            | "project-cycle-start"
            | "project-cycle-status"
            | "project-cycle-pause"
            | "project-cycle-resume"
            | "project-connector-preview"
            | "project-connector-dispatch"
            | "project-connector-status"
            | "project-connector-withdraw"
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
            .is_some_and(is_hex_digest);
        return confirmed && digest_ok;
    }
    if matches!(op, "project-cycle-start" | "project-cycle-resume") {
        let confirmed = input["confirmed"].as_bool() == Some(true);
        let scope_ok = input["scope_digest"]
            .as_str()
            .is_some_and(is_hex_digest);
        return confirmed && scope_ok;
    }
    if op == "project-connector-dispatch" {
        let confirmed = input["confirmed"].as_bool() == Some(true);
        let digest_ok = input["payload_digest"]
            .as_str()
            .is_some_and(is_hex_digest);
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

    #[test]
    fn m31_cycle_grant_binds_scope_budget_ttl_replay_revocation_and_paths() {
        let base = std::env::temp_dir().join(format!(
            "synapse-m31-test-{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let proj = base.join("proj");
        std::fs::create_dir_all(&proj).unwrap();
        let grants = CycleGrants::default();
        let goal = "a".repeat(64);
        let manifest = "b".repeat(64);
        let evidence = "c".repeat(64);
        let now = 1_000_000u64;

        // Allowed ops and authorize_project consent checks
        assert!(is_allowed_project_op("project-cycle-start"));
        assert!(is_allowed_project_op("project-cycle-status"));
        assert!(is_allowed_project_op("project-cycle-pause"));
        assert!(is_allowed_project_op("project-cycle-resume"));
        assert!(!authorize_project(
            &json!({"op": "project-cycle-start", "project_root": proj.to_string_lossy(), "confirmed": false, "scope_digest": goal}),
            Some(&proj)
        ));
        assert!(authorize_project(
            &json!({"op": "project-cycle-start", "project_root": proj.to_string_lossy(), "confirmed": true, "scope_digest": goal}),
            Some(&proj)
        ));
        assert!(authorize_project(
            &json!({"op": "project-cycle-status", "project_root": proj.to_string_lossy()}),
            Some(&proj)
        ));

        // Empty path, relative path, and traversal rejected
        assert!(issue_cycle_grant(&grants, Path::new(""), "cand", &evidence, &goal, &manifest, 2, false, false, 60_000, now).is_err());
        assert!(issue_cycle_grant(&grants, Path::new("rel/path"), "cand", &evidence, &goal, &manifest, 2, false, false, 60_000, now).is_err());
        assert!(issue_cycle_grant(&grants, &proj.join(".."), "cand", &evidence, &goal, &manifest, 2, false, false, 60_000, now).is_err());

        // Symlink / junction escape rejected (Windows junction needs no admin privilege)
        #[cfg(windows)]
        {
            let junc = base.join("junc-escape");
            let status = Command::new("cmd")
                .args(["/C", "mklink", "/J", &junc.to_string_lossy(), &proj.to_string_lossy()])
                .output();
            if status.is_ok_and(|o| o.status.success()) {
                assert!(issue_cycle_grant(&grants, &junc, "cand", &evidence, &goal, &manifest, 2, false, false, 60_000, now).is_err());
                let _ = std::fs::remove_dir(&junc);
            }
        }
        #[cfg(unix)]
        {
            let link = base.join("sym-escape");
            std::os::unix::fs::symlink(&proj, &link).unwrap();
            assert!(issue_cycle_grant(&grants, &link, "cand", &evidence, &goal, &manifest, 2, false, false, 60_000, now).is_err());
        }

        // Valid grant issued and verified
        let issued = issue_cycle_grant(
            &grants, &proj, "cand-31", &evidence, &goal, &manifest, 2, false, false, 60_000, now
        ).unwrap();
        assert_eq!(issued["status"], "granted");
        let gid = issued["grant_id"].as_str().unwrap().to_owned();
        let scope_dig = issued["scope_digest"].as_str().unwrap().to_owned();
        assert_eq!(scope_dig.len(), 64);

        let base_req = json!({
            "grant_id": gid,
            "project_root": proj.to_string_lossy(),
            "candidate_sha": "cand-31",
            "goal_digest": goal,
            "manifest_digest": manifest,
            "max_attempts": 2,
            "allow_remediation": false,
            "allow_defect_writes": false,
            "scope_digest": scope_dig
        });

        // Forged scope rejected
        let mut forged = base_req.clone();
        forged["goal_digest"] = json!("d".repeat(64));
        assert!(verify_cycle_grant_at(&grants, &forged, now + 1, false).is_err());

        // Altered budget rejected
        let mut altered_budget = base_req.clone();
        altered_budget["max_attempts"] = json!(3);
        assert!(verify_cycle_grant_at(&grants, &altered_budget, now + 1, false).is_err());
        let mut altered_rem = base_req.clone();
        altered_rem["allow_remediation"] = json!(true);
        assert!(verify_cycle_grant_at(&grants, &altered_rem, now + 1, false).is_err());

        // Expired grant rejected
        assert!(verify_cycle_grant_at(&grants, &base_req, now + 60_000, false).is_err());

        // Single-use consume succeeds once; replay rejected
        let ok = verify_cycle_grant_at(&grants, &base_req, now + 10, true).unwrap();
        assert_eq!(ok["status"], "authorized");
        assert!(verify_cycle_grant_at(&grants, &base_req, now + 11, true).is_err());

        // Revocation rejects valid unconsumed grant
        let issued2 = issue_cycle_grant(
            &grants, &proj, "cand-31", &evidence, &goal, &manifest, 2, false, false, 60_000, now
        ).unwrap();
        let gid2 = issued2["grant_id"].as_str().unwrap().to_owned();
        let sdig2 = issued2["scope_digest"].as_str().unwrap().to_owned();
        let rev = revoke_cycle_grant(&grants, &gid2).unwrap();
        assert_eq!(rev["status"], "revoked");
        let req2 = json!({
            "grant_id": gid2,
            "project_root": proj.to_string_lossy(),
            "candidate_sha": "cand-31",
            "goal_digest": goal,
            "manifest_digest": manifest,
            "max_attempts": 2,
            "allow_remediation": false,
            "allow_defect_writes": false,
            "scope_digest": sdig2
        });
        assert!(verify_cycle_grant_at(&grants, &req2, now + 1, false).is_err());

        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn m41_connector_grant_binds_adapter_operation_payload_and_revocation() {
        let base = std::env::temp_dir().join(format!(
            "synapse-m41-test-{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let proj = base.join("proj");
        std::fs::create_dir_all(&proj).unwrap();
        let grants = ConnectorGrants::default();
        let p_dig = "1".repeat(64);
        let now = 2_000_000u64;

        // Allowed ops and authorize_project consent checks
        assert!(is_allowed_project_op("project-connector-preview"));
        assert!(is_allowed_project_op("project-connector-dispatch"));
        assert!(is_allowed_project_op("project-connector-status"));
        assert!(is_allowed_project_op("project-connector-withdraw"));
        assert!(!authorize_project(
            &json!({"op": "project-connector-dispatch", "project_root": proj.to_string_lossy(), "confirmed": false, "payload_digest": p_dig}),
            Some(&proj)
        ));
        assert!(!authorize_project(
            &json!({"op": "project-connector-dispatch", "project_root": proj.to_string_lossy(), "confirmed": true, "payload_digest": "short"}),
            Some(&proj)
        ));
        assert!(authorize_project(
            &json!({"op": "project-connector-dispatch", "project_root": proj.to_string_lossy(), "confirmed": true, "payload_digest": p_dig}),
            Some(&proj)
        ));
        assert!(authorize_project(
            &json!({"op": "project-connector-preview", "project_root": proj.to_string_lossy()}),
            Some(&proj)
        ));

        // Disallowed adapter, relative path, and junction escape rejected
        assert!(issue_connector_grant(&grants, &proj, "unknown", "create", "jira:DEMO", "qa", &p_dig, 60_000, now).is_err());
        assert!(issue_connector_grant(&grants, Path::new("rel/p"), "jira", "create", "jira:DEMO", "qa", &p_dig, 60_000, now).is_err());
        #[cfg(windows)]
        {
            let junc = base.join("junc-m41");
            let status = Command::new("cmd")
                .args(["/C", "mklink", "/J", &junc.to_string_lossy(), &proj.to_string_lossy()])
                .output();
            if status.is_ok_and(|o| o.status.success()) {
                assert!(issue_connector_grant(&grants, &junc, "jira", "create", "jira:DEMO", "qa", &p_dig, 60_000, now).is_err());
                let _ = std::fs::remove_dir(&junc);
            }
        }

        // Valid grant issued and verified
        let issued = issue_connector_grant(
            &grants, &proj, "github", "create", "github:acme/qa", "qa-bot", &p_dig, 60_000, now
        ).unwrap();
        let gid = issued["grant_id"].as_str().unwrap().to_owned();
        let sdig = issued["scope_digest"].as_str().unwrap().to_owned();
        let base_req = json!({
            "grant_id": gid,
            "project_root": proj.to_string_lossy(),
            "adapter": "github",
            "operation": "create",
            "destination": "github:acme/qa",
            "account": "qa-bot",
            "payload_digest": p_dig,
            "scope_digest": sdig
        });

        // Adapter mismatch, operation mismatch, payload substitution, expiry rejected
        let mut bad_ad = base_req.clone();
        bad_ad["adapter"] = json!("gitlab");
        assert!(verify_connector_grant_at(&grants, &bad_ad, now + 1, false).is_err());
        let mut bad_op = base_req.clone();
        bad_op["operation"] = json!("close");
        assert!(verify_connector_grant_at(&grants, &bad_op, now + 1, false).is_err());
        let mut bad_pay = base_req.clone();
        bad_pay["payload_digest"] = json!("2".repeat(64));
        assert!(verify_connector_grant_at(&grants, &bad_pay, now + 1, false).is_err());
        assert!(verify_connector_grant_at(&grants, &base_req, now + 60_000, false).is_err());

        // Single-use consume succeeds once; replay rejected
        assert_eq!(verify_connector_grant_at(&grants, &base_req, now + 10, true).unwrap()["status"], "authorized");
        assert!(verify_connector_grant_at(&grants, &base_req, now + 11, true).is_err());

        // Revocation rejects unconsumed grant
        let issued2 = issue_connector_grant(
            &grants, &proj, "gitlab", "create", "gitlab:gl.local/a/b", "qa-bot", &p_dig, 60_000, now
        ).unwrap();
        let gid2 = issued2["grant_id"].as_str().unwrap().to_owned();
        let sdig2 = issued2["scope_digest"].as_str().unwrap().to_owned();
        assert_eq!(revoke_connector_grant(&grants, &gid2).unwrap()["status"], "revoked");
        let req2 = json!({
            "grant_id": gid2,
            "project_root": proj.to_string_lossy(),
            "adapter": "gitlab",
            "operation": "create",
            "destination": "gitlab:gl.local/a/b",
            "account": "qa-bot",
            "payload_digest": p_dig,
            "scope_digest": sdig2
        });
        assert!(verify_connector_grant_at(&grants, &req2, now + 1, false).is_err());

        let _ = std::fs::remove_dir_all(&base);
    }
}
