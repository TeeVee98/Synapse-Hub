// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
//! Native file-picker grants and fixed offline allowlist for desktop-owned QC ops.
use serde_json::{json, Value};
use std::{
    collections::{hash_map::RandomState, HashMap},
    fs,
    hash::{BuildHasher, Hasher},
    io::{Read, Write},
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicU64, Ordering},
        Mutex,
    },
    time::{SystemTime, UNIX_EPOCH},
};
use tauri::Manager;

pub const MAX_STAGED_BYTES: u64 = 5 * 1024 * 1024;
pub const GRANT_TTL_MS: u64 = 5 * 60 * 1000;
static NONCE_SEQ: AtomicU64 = AtomicU64::new(1);

#[derive(Clone, Debug)]
pub struct StagedGrant {
    pub purpose: String,
    pub project_id: String,
    pub staged_name: String,
    pub digest: String,
    pub size: u64,
    pub expires_at_ms: u64,
    pub consumed: bool,
}

#[derive(Default)]
pub struct QcGrants(pub Mutex<HashMap<String, StagedGrant>>);

pub fn is_allowed_qc_op(op: &str) -> bool {
    matches!(
        op,
        "qc_capabilities"
            | "qc_project_list"
            | "qc_project_save"
            | "qc_requirement_list"
            | "qc_requirement_save"
            | "qc_case_list"
            | "qc_case_save"
            | "qc_case_approve"
            | "qc_case_archive"
            | "qc_suite_list"
            | "qc_suite_save"
            | "qc_link_save"
            | "qc_coverage_view"
            | "qc_case_lint"
            | "qc_checklist_query"
            | "qc_import_preview"
            | "qc_import_commit"
            | "qc_backup"
            | "qc_restore"
            | "qc_run_start"
            | "qc_run_list"
            | "qc_run_get"
            | "qc_run_step"
            | "qc_run_pause"
            | "qc_run_resume"
            | "qc_run_finish"
            | "qc_run_retest"
            | "qc_run_attach"
            | "qc_run_summary"
            | "qc_finding_list"
            | "qc_finding_save"
            | "qc_finding_preview"
            | "qc_report_summary"
            | "qc_report_export"
    )
}

pub fn requires_grant(op: &str) -> bool {
    matches!(
        op,
        "qc_import_preview" | "qc_import_commit" | "qc_backup" | "qc_restore" | "qc_run_attach"
    )
}

fn now_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

fn next_nonce() -> String {
    let seq = NONCE_SEQ.fetch_add(1, Ordering::Relaxed);
    let mut hasher = RandomState::new().build_hasher();
    hasher.write_u64(seq);
    hasher.write_u64(now_ms());
    let a = hasher.finish();
    let mut hasher2 = RandomState::new().build_hasher();
    hasher2.write_u64(a.rotate_left(17));
    hasher2.write_u64(std::process::id() as u64);
    format!("g_{a:016x}{:016x}", hasher2.finish())
}

// Pure-Rust SHA-256 (FIPS 180-4) to avoid adding external Cargo dependencies offline.
pub fn sha256_hex(data: &[u8]) -> String {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4,
        0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe,
        0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f,
        0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
        0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc,
        0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
        0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116,
        0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
        0xc67178f2,
    ];
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab,
        0x5be0cd19,
    ];
    let bit_len = (data.len() as u64) * 8;
    let mut msg = data.to_vec();
    msg.push(0x80);
    while (msg.len() % 64) != 56 {
        msg.push(0);
    }
    msg.extend_from_slice(&bit_len.to_be_bytes());
    for chunk in msg.chunks_exact(64) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([
                chunk[i * 4],
                chunk[i * 4 + 1],
                chunk[i * 4 + 2],
                chunk[i * 4 + 3],
            ]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16]
                .wrapping_add(s0)
                .wrapping_add(w[i - 7])
                .wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh] = h;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let temp1 = hh
                .wrapping_add(s1)
                .wrapping_add(ch)
                .wrapping_add(K[i])
                .wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let temp2 = s0.wrapping_add(maj);
            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(temp1);
            d = c;
            c = b;
            b = a;
            a = temp1.wrapping_add(temp2);
        }
        h[0] = h[0].wrapping_add(a);
        h[1] = h[1].wrapping_add(b);
        h[2] = h[2].wrapping_add(c);
        h[3] = h[3].wrapping_add(d);
        h[4] = h[4].wrapping_add(e);
        h[5] = h[5].wrapping_add(f);
        h[6] = h[6].wrapping_add(g);
        h[7] = h[7].wrapping_add(hh);
    }
    h.iter().map(|v| format!("{v:08x}")).collect()
}

#[derive(Eq, PartialEq, Debug)]
struct FileStamp {
    len: u64,
    modified: Option<SystemTime>,
    #[cfg(unix)]
    dev: u64,
    #[cfg(unix)]
    ino: u64,
}

fn file_stamp(path: &Path) -> Result<FileStamp, String> {
    let meta = fs::symlink_metadata(path).map_err(|_| "denied")?;
    if meta.file_type().is_symlink() || !meta.is_file() {
        return Err("denied".into());
    }
    Ok(FileStamp {
        len: meta.len(),
        modified: meta.modified().ok(),
        #[cfg(unix)]
        dev: {
            use std::os::unix::fs::MetadataExt;
            meta.dev()
        },
        #[cfg(unix)]
        ino: {
            use std::os::unix::fs::MetadataExt;
            meta.ino()
        },
    })
}

fn ensure_private_dir(path: &Path) -> Result<(), String> {
    if let Ok(meta) = fs::symlink_metadata(path) {
        if meta.file_type().is_symlink() || !meta.is_dir() {
            return Err("denied".into());
        }
    } else {
        fs::create_dir_all(path).map_err(|_| "unavailable")?;
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(path, fs::Permissions::from_mode(0o700)).map_err(|_| "unavailable")?;
    }
    Ok(())
}

pub fn qc_staging_dir() -> Result<PathBuf, String> {
    #[cfg(windows)]
    let base = PathBuf::from(std::env::var_os("LOCALAPPDATA").ok_or("unavailable")?)
        .join("SynapseQA-qc")
        .join("staging");
    #[cfg(not(windows))]
    let base = PathBuf::from(std::env::var_os("HOME").ok_or("unavailable")?)
        .join(".local/share/m23s-collector-qc/staging");
    ensure_private_dir(&base)?;
    Ok(base)
}

pub fn stage_picked_file(
    source: &Path,
    staging_dir: &Path,
    purpose: &str,
    project_id: &str,
) -> Result<(String, StagedGrant), String> {
    let attachment = purpose.strip_prefix("attachment:att_").is_some_and(|s| {
        s.len() == 12 && s.chars().all(|c| c.is_ascii_hexdigit())
    });
    if project_id.trim().is_empty() || !(attachment || matches!(purpose, "import" | "export")) {
        return Err("invalid".into());
    }
    let ext = source
        .extension()
        .and_then(|s| s.to_str())
        .map(|s| s.to_ascii_lowercase())
        .ok_or("invalid")?;
    if !matches!(ext.as_str(), "xlsx" | "md" | "docx" | "txt" | "png" | "jpg") {
        return Err("invalid".into());
    }
    let before = file_stamp(source)?;
    if before.len == 0 || before.len > MAX_STAGED_BYTES {
        return Err("invalid".into());
    }
    let mut reader = fs::File::open(source).map_err(|_| "denied")?;
    let mut buf = Vec::with_capacity(before.len.min(MAX_STAGED_BYTES) as usize);
    std::io::Read::by_ref(&mut reader)
        .take(MAX_STAGED_BYTES + 1)
        .read_to_end(&mut buf)
        .map_err(|_| "unavailable")?;
    if buf.is_empty() || buf.len() as u64 > MAX_STAGED_BYTES {
        return Err("invalid".into());
    }
    let after = file_stamp(source)?;
    if before != after {
        return Err("stale".into());
    }
    ensure_private_dir(staging_dir)?;
    let nonce = next_nonce();
    let staged_name = format!("{nonce}.{ext}");
    let dst = staging_dir.join(&staged_name);
    let mut opts = fs::OpenOptions::new();
    opts.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        opts.mode(0o600);
    }
    let mut out = opts.open(&dst).map_err(|_| "unavailable")?;
    out.write_all(&buf).map_err(|_| "unavailable")?;
    let digest = sha256_hex(&buf);
    let grant = StagedGrant {
        purpose: purpose.to_string(),
        project_id: project_id.to_string(),
        staged_name,
        digest,
        size: buf.len() as u64,
        expires_at_ms: now_ms() + GRANT_TTL_MS,
        consumed: false,
    };
    Ok((nonce, grant))
}

pub fn check_grant_at(grants: &QcGrants, input: &Value, current_ms: u64) -> Result<(), String> {
    let op = input["op"].as_str().ok_or("denied")?;
    if !requires_grant(op) {
        return Ok(());
    }
    let grant_obj = input.get("grant").and_then(|v| v.as_object()).ok_or("denied")?;
    let nonce = grant_obj
        .get("nonce")
        .and_then(|v| v.as_str())
        .filter(|s| !s.trim().is_empty())
        .ok_or("denied")?;
    let attachment;
    let expected_purpose = match op {
        "qc_run_attach" => {
            attachment = format!("attachment:{}", input["attempt_id"].as_str().ok_or("denied")?);
            attachment.as_str()
        }
        "qc_backup" => "export",
        _ => "import",
    };
    let consume = matches!(op, "qc_run_attach" | "qc_import_commit" | "qc_backup" | "qc_restore");
    let mut map = grants.0.lock().map_err(|_| "busy")?;
    let entry = map.get_mut(nonce).ok_or("denied")?;
    if entry.consumed || entry.expires_at_ms <= current_ms {
        return Err("denied".into());
    }
    if entry.purpose != expected_purpose {
        return Err("denied".into());
    }
    if grant_obj.get("purpose").and_then(|v| v.as_str()) != Some(&entry.purpose)
        || grant_obj.get("digest").and_then(|v| v.as_str()) != Some(&entry.digest)
    {
        return Err("denied".into());
    }
    if matches!(op, "qc_import_preview" | "qc_import_commit" | "qc_run_attach") {
        let req_project = input["project_id"].as_str().ok_or("denied")?;
        let req_handle = input["source_handle"].as_str().ok_or("denied")?;
        if req_project != entry.project_id || req_handle != entry.staged_name {
            return Err("denied".into());
        }
    }
    if op == "qc_run_attach" && input["expected_digest"].as_str() != Some(entry.digest.as_str()) {
        return Err("denied".into());
    }
    if consume {
        entry.consumed = true;
    }
    Ok(())
}

pub fn check_grant(grants: &QcGrants, input: &Value) -> Result<(), String> {
    check_grant_at(grants, input, now_ms())
}

#[tauri::command]
pub async fn pick_qc_file(
    app: tauri::AppHandle,
    project_id: String,
    purpose: String,
) -> Result<Option<Value>, String> {
    let choice = rfd::AsyncFileDialog::new()
        .add_filter("QA Inputs", &["xlsx", "md", "docx", "txt", "png", "jpg"])
        .pick_file()
        .await;
    let Some(handle) = choice else {
        return Ok(None);
    };
    let path = handle.path().to_path_buf();
    let staging = qc_staging_dir()?;
    let (nonce, staged) = stage_picked_file(&path, &staging, &purpose, &project_id)?;
    let response = json!({
        "source_handle": staged.staged_name,
        "size": staged.size,
        "grant": {
            "purpose": staged.purpose,
            "project_id": staged.project_id,
            "digest": staged.digest,
            "expires_at_ms": staged.expires_at_ms,
            "nonce": nonce,
        }
    });
    let state = app.state::<QcGrants>();
    state
        .0
        .lock()
        .map_err(|_| "busy")?
        .insert(nonce, staged);
    Ok(Some(response))
}

#[tauri::command]
pub async fn pick_qc_export(default_name: String) -> Result<Option<String>, String> {
    let clean = Path::new(&default_name)
        .file_name()
        .and_then(|s| s.to_str())
        .filter(|s| !s.is_empty() && !s.contains(".."))
        .ok_or("invalid")?;
    let choice = rfd::AsyncFileDialog::new()
        .set_file_name(clean)
        .save_file()
        .await;
    let Some(handle) = choice else {
        return Ok(None);
    };
    let path = handle.path();
    // Never authorize overwriting an existing file or symlink target.
    if fs::symlink_metadata(path).is_ok() {
        return Err("denied".into());
    }
    Ok(Some(path.to_string_lossy().into_owned()))
}

fn write_report(path: &Path, bytes: &[u8], digest: &str) -> Result<Value, String> {
    if bytes.is_empty() || bytes.len() > 524_288 || sha256_hex(bytes) != digest {
        return Err("invalid".into());
    }
    match path.extension().and_then(|v| v.to_str()) {
        Some("xlsx") if bytes.starts_with(b"PK") => (),
        Some("md") if std::str::from_utf8(bytes).is_ok() => (),
        _ => return Err("invalid".into()),
    }
    let mut options = fs::OpenOptions::new();
    options.create_new(true).write(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    let mut file = options.open(path).map_err(|_| "denied")?;
    if file.write_all(bytes).and_then(|_| file.sync_all()).is_err() {
        drop(file);
        fs::remove_file(path).map_err(|_| "incomplete")?;
        return Err("unavailable".into());
    }
    Ok(json!({"saved": true, "size": bytes.len(), "digest": digest}))
}

#[tauri::command]
pub async fn save_qc_report(input: Value) -> Result<Option<Value>, String> {
    let name = input["name"].as_str().ok_or("invalid")?;
    if !name.starts_with("synapse-qa-") || name.len() > 128 ||
        !name.bytes().all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.')) {
        return Err("invalid".into());
    }
    let values = input["bytes"].as_array().ok_or("invalid")?;
    if values.is_empty() || values.len() > 524_288 {
        return Err("invalid".into());
    }
    let bytes: Vec<u8> = values.iter().map(|v| {
        v.as_u64().and_then(|i| u8::try_from(i).ok()).ok_or("invalid")
    }).collect::<Result<_, _>>()?;
    let digest = input["digest"].as_str().ok_or("invalid")?.to_owned();
    let Some(handle) = rfd::AsyncFileDialog::new().set_file_name(name).save_file().await else {
        return Ok(None);
    };
    let path = handle.path().to_owned();
    if path.extension() != Path::new(name).extension() {
        return Err("invalid".into());
    }
    tauri::async_runtime::spawn_blocking(move || write_report(&path, &bytes, &digest))
        .await.map_err(|_| "unavailable")?.map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;
    use std::thread;

    #[test]
    fn save_receipt_requires_new_file_and_matching_digest() {
        let path = std::env::temp_dir().join(format!("{}.md", next_nonce()));
        let bytes = b"# QA report";
        let digest = sha256_hex(bytes);
        assert!(write_report(&path, bytes, "wrong").is_err());
        assert!(!path.exists());
        assert!(write_report(&path, &[], &sha256_hex(&[])).is_err());
        let receipt = write_report(&path, bytes, &digest).unwrap();
        assert_eq!(receipt["digest"], digest);
        assert_eq!(receipt["size"], bytes.len());
        assert!(write_report(&path, bytes, &digest).is_err());
        assert_eq!(fs::read(&path).unwrap(), bytes);
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn sha256_matches_nist_vector() {
        assert_eq!(
            sha256_hex(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }

    #[test]
    fn grant_boundary_rejects_unknown_empty_wrong_project_and_double_submit() {
        let base = std::env::temp_dir().join(format!("synapse-qc-rs-test-{}", next_nonce()));
        let stage = base.join("staging");
        let src = base.join("cases.md");
        ensure_private_dir(&base).unwrap();
        fs::write(&src, b"| ID | Step | Action | Data | Expected |\n").unwrap();

        let (nonce, staged) = stage_picked_file(&src, &stage, "import", "prj_1").unwrap();
        assert!(!is_allowed_qc_op("qc_shell_exec"));
        assert!(is_allowed_qc_op("qc_import_preview"));
        assert!(stage_picked_file(&src, &stage, "import", "").is_err());

        // Oversized input rejected
        let big = base.join("big.md");
        fs::write(&big, vec![b'a'; (MAX_STAGED_BYTES + 1) as usize]).unwrap();
        assert!(stage_picked_file(&big, &stage, "import", "prj_1").is_err());

        // Symlink rejected
        #[cfg(unix)]
        {
            let link = base.join("link.md");
            std::os::unix::fs::symlink(&src, &link).unwrap();
            assert!(stage_picked_file(&link, &stage, "import", "prj_1").is_err());
        }

        // Changed file stamp rejected
        let s1 = file_stamp(&src).unwrap();
        fs::write(&src, b"changed content longer").unwrap();
        let s2 = file_stamp(&src).unwrap();
        assert_ne!(s1, s2);

        let grants = Arc::new(QcGrants::default());
        grants.0.lock().unwrap().insert(nonce.clone(), staged.clone());

        let preview_req = json!({
            "op": "qc_import_preview",
            "project_id": "prj_1",
            "source_handle": staged.staged_name,
            "grant": {"purpose": "import", "project_id": "prj_1", "digest": staged.digest, "nonce": nonce}
        });
        assert!(check_grant_at(&grants, &preview_req, staged.expires_at_ms - 10).is_ok());
        // Expired rejected
        assert!(check_grant_at(&grants, &preview_req, staged.expires_at_ms).is_err());
        // Wrong project rejected
        let wrong_proj = json!({
            "op": "qc_import_preview",
            "project_id": "prj_other",
            "source_handle": staged.staged_name,
            "grant": {"purpose": "import", "project_id": "prj_1", "digest": staged.digest, "nonce": nonce}
        });
        assert!(check_grant_at(&grants, &wrong_proj, staged.expires_at_ms - 10).is_err());

        // Concurrent double submission: strictly one commit succeeds
        let commit_req = json!({
            "op": "qc_import_commit",
            "project_id": "prj_1",
            "source_handle": staged.staged_name,
            "grant": {"purpose": "import", "project_id": "prj_1", "digest": staged.digest, "nonce": nonce}
        });
        let g1 = Arc::clone(&grants);
        let g2 = Arc::clone(&grants);
        let r1 = commit_req.clone();
        let r2 = commit_req.clone();
        let exp = staged.expires_at_ms - 10;
        let t1 = thread::spawn(move || check_grant_at(&g1, &r1, exp).is_ok());
        let t2 = thread::spawn(move || check_grant_at(&g2, &r2, exp).is_ok());
        let wins = usize::from(t1.join().unwrap()) + usize::from(t2.join().unwrap());
        assert_eq!(wins, 1);

        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn vault_never_accepts_cycle_or_process_execution_ops() {
        for forbidden in [
            "project-cycle-start",
            "project-cycle-status",
            "project-cycle-pause",
            "project-cycle-resume",
            "project-execute",
            "project-plan",
            "project-read",
            "project-stop",
            "shell_exec",
            "run_command",
            "spawn_process",
        ] {
            assert!(!is_allowed_qc_op(forbidden), "vault must reject {forbidden}");
        }
    }
}
