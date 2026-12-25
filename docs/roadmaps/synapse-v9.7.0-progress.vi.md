<!--
SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
SPDX-License-Identifier: MIT
Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Báo cáo Tiến độ & Bàn giao — Synapse Hub v9.7.0 (M35–M42 · Connector Qualification)

- **Ngày cập nhật:** 2026-12-25
- **Nhánh triển khai:** `feat/v9.7.0-m35-m42` (worktree `hub-v97`)
- **Commit gốc (`main` sau merge v9.6.0):** `de396a22` (đã fast-forward merge cục bộ, chưa push)
- **HEAD v9.7.0 (M42):** `ebd1e0b3` (`ebd1e0b369d4a4825ea46d92e5053318a6f71afa`)
- **Trạng thái nghiệm thu R97:** **`HOLD`** (đạt toàn bộ kiểm thử contract/fixture cục bộ; các sandbox Jira/GitHub/GitLab thực tế chưa được cấp nên đánh dấu `BLOCKED`, giữ nguyên xuất tệp portable).
- **Trạng thái các cổng trước (`R92`–`R96`):** Giữ nguyên **`HOLD`** (chưa có kiểm chứng macOS/Linux thực địa và đánh giá độc lập trên dự án thật).

---

## 1. Bảng hoàn thành Milestone M35–M42

| Milestone | Commit | Phạm vi (Write Set) | Kết quả kiểm thử / Mutation | Purple Audit |
|---|---|---|---|---|
| **M35** · Reuse the Jira outbox | `60201498` | `tools/orchestration/qa_issues.py`, `tools/contrib/jira_sync.py`, `tests/orchestration/test_qa_issues.py` | `17 passed` · `jira_sync.py` **`100.0%` (3/3)** · `qa_issues.py` **`100.0%` (20/20)** | `CERTIFIED_PURPLE` (sau khi tách `_deliver_intent`) |
| **M36** · GitHub Issues adapter | `9a2f4d30` | `tools/orchestration/qa_issues.py`, `tools/orchestration/network_github.py`, `tests/orchestration/test_qa_issues.py` | `14 passed` · `network_github.py` **`95.0%` (19/20)** · `qa_issues.py` **`100.0%` (16/16)** | Ghi nhận cycle có sẵn `network_github<->network_client` (ngoài phạm vi) |
| **M37** · GitLab Issues adapter | `66131a4f` | `tools/orchestration/qa_issues.py`, `tools/orchestration/qa_lifecycle.py`, `tests/orchestration/test_qa_lifecycle.py` | `26 passed` · `qa_issues.py` **`100.0%` (20/20)** · `qa_lifecycle.py` **`95.0%` (19/20)** | `CERTIFIED_PURPLE` (`0 findings`) |
| **M38** · Test management exchange | `8ae0f61a` | `tools/contrib/jira_sync.py`, `desktop/qc_intake.py`, `tests/contrib/test_jira_sync.py` | `22 passed` · `jira_sync.py` **`100.0%` (20/20)** · `qc_intake.py` **`90.0%` (18/20)** | `CERTIFIED_PURPLE` (`0 findings`) |
| **M39** · Lifecycle reconciliation | `04d2d3b5` | `tools/orchestration/qa_lifecycle.py`, `tools/orchestration/qa_sync.py`, `tests/orchestration/test_qa_lifecycle.py` | `16 passed` · `qa_sync.py` **`100.0%` (2/2)** · `qa_lifecycle.py` **`85.0%` (17/20)** | `CERTIFIED_PURPLE` (`0 findings`) |
| **M40** · Consent at desktop boundary | `20395db4` | `desktop/qc_api.py`, `desktop/qc_findings.py`, `tests/desktop/test_qc_api.py` | `21 passed` · `qc_api.py` **`100.0%` (3/3)** · `qc_findings.py` **`100.0%` (20/20)** | Ghi nhận cycle có sẵn `qa_routes->qa_brief->qa_platform` (ngoài phạm vi) |
| **M41** · Authorized connector dispatch | `eeb3e8cf` | `desktop/src-tauri/src/project.rs`, `desktop/qc_project.py`, `tests/desktop/test_qc_project.py` | Rust **`11 passed; 0 failed`** · Python **`22 passed`** · `qc_project.py` **`85.0%` (17/20)** | Ghi nhận cycle có sẵn `qa_platform->qa_routes->qa_brief` (ngoài phạm vi) |
| **M42** · Human-controlled sync | `ebd1e0b3` | `desktop/ui/studio.js`, `desktop/ui-contract.mjs` | `node desktop/ui-contract.mjs` **PASS** (`p95=14.5ms`, `max=20.3ms`, `externalRequests=0`) | `CERTIFIED_PURPLE` (cảnh báo heuristic vì test nằm ở `.mjs`) |

---

## 2. Phân loại Reuse / Extend / Fix / New

- **REUSE:** `DefectIssueStore`, `redact_text`, `occurrence_fingerprint`, legacy `correlation_token`, `JiraClient`, `safe_parse_xml`, `can_attest_release`, `sanitize_text`, `store.check_idempotency`/`record_idempotency`, `crate::qc::sha256_hex`, `has_symlink_or_reparse`, pattern `#qcGuidedCycleCard` (`studio.js`) và `m33Page` (`ui-contract.mjs`).
- **EXTEND:** `JiraClient.{preview_request, lookup_by_label}`, `JiraDefectAdapter.{destination_id, preview, lookup, submit}`, `parse_junit_xml` (`<skipped>`), `is_allowed_project_op` & `authorize_project` (`project-connector-*`), `project_worker`, `QC_ENABLED_OPS` (`qc_finding_send_preview`, `qc_finding_send_queue`), `clearBusinessReview`.
- **FIX:** Bổ sung `"[REDACTED]"` vào `redacted_fields` của `build_send_preview` khi draft đã được `create_finding_draft` làm sạch trước đó; tách `_deliver_intent` làm phẳng nesting 5 cấp trong `submit_intent`.
- **NEW:** `TrackerIntent`, `TrackerAdapter`, `scoped_correlation_token`, `build_tracker_intent`, `submit_intent`, `GitHubIssuesClient` (cô lập token khỏi lesson repo), `GitHubIssueLink`, `GitHubDefectAdapter`, `submit_github_intent`, `GitLabLink`, `encode_gitlab_project_path`, `GitLabDefectAdapter`, `submit_gitlab_intent`, `parse_gitlab_hook_event`, `ExecutionMapping`, `probe_jira_tm_capability`, `map_execution_exchange`, `export_portable_junit_xml`, `import_portable_execution`, `check_replica_for_tracker_mutation`, `TrackerState`, `reconcile_tracker_lifecycle`, `SendPreview`, `build_send_preview`, `queue_approved_send`, `ConnectorGrantEnvelope`, `ConnectorGrants`, `DispatchReceipt`, `_dispatch_connector_worker`, `#qcSyncControlCard`, `window.qcSyncReceiptView()`, `m42Page`.

---

## 3. Kết quả Verification Gates & Regression

- **5 Python Pass Gates:** `84 passed in 26.19s` (`RC=0`)
- **Full Regression Sweep:** `493 passed` + `3 passed` (`test_browser_parity.py` với `SYNAPSE_PLAYWRIGHT_PATH`) = **`496 passed, 0 failed`**
- **Rust Release Locked (`cargo test --release --locked`):** **`11 passed; 0 failed`** (`0.17s` trong pipeline build)
- **UI Contract (`STUDIO_AUDIT_DIR=.synapse/runtime/hub-v97/screenshots node desktop/ui-contract.mjs`):** **PASS** (`p95=14.5ms`, `max=20.3ms`, `layout=840x610`, `externalRequests=0`)
- **`ruff check` (14 Python files):** `All checks passed!`
- **`infer_linter.py`:** `49/49 (100.0%)`, `Critical Defects: 0`, `Warnings: 0`
- **`cli_schema_sentinel.py --check --json`:** `PASS` (`tools_checked: 127`, `drift_count: 0`)
- **`verify_all.py --mode hub --tier impact`:** `9 PASS, 1 HEURISTIC (92.12%), 1 SKIPPED, 0 FAIL` (`RC=0`)

---

## 4. Nghiệm thu R97 & Ma trận Đa nền tảng

- **Tệp diễn tập:** `.synapse/runtime/hub-v97/r97_eval.json`
- **Quyết định R97:** **`HOLD`** (fixture cục bộ xác minh parsing/contract/redaction/idempotency/authorization; chưa có quyền truy cập sandbox thật của Jira, GitHub Issues, GitLab Issues và test-management plugin).
- **Jira fixture:** `PASS` (`denial_zero_writes=true`, `dedup_single_link=true`, `secret_redacted=true`) | Live sandbox: **`BLOCKED`**
- **GitHub Issues fixture:** `PASS` (`withheld_blocked=true`, `authorized_single_issue=true`) | Live sandbox: **`BLOCKED`**
- **GitLab Issues fixture:** `PASS` (`distinct_project_keys=true`, `unknown_state_kept_open=true`) | Live sandbox: **`BLOCKED`**
- **Test management exchange fixture:** `PASS` (`missing_plugin_fallback=true`, `portable_round_trip_matched=2`, `portable_skipped=1`) | Live sandbox: **`BLOCKED`**
- **Reconciliation:** `remote_reopen_wins=true`, `drafts_retained=true`
- **Nền tảng:**
  - Windows x64: `PASS` (build Release NSIS + unit/UI/smoke verified)
  - macOS (Apple Silicon / Intel): **`BLOCKED`** (không có máy macOS trong phiên này)
  - Linux (X11 / Wayland): **`BLOCKED`** (không có host Linux trong phiên này)

---

## 5. Bản dựng Windows Release (`delivery-v97`)

- **Bộ cài NSIS:** `Synapse Studio_0.1.0_x64-setup.exe` (`316,447,531` bytes / `301.79 MiB`, `NotSigned`)
  - SHA-256: `00a297e8f89ec6f8371505dae59c8e8d51c92172870df6b1110a49322e1b5701`
- **Binary ứng dụng:** `Studio/synapse-qa.exe` (`8,851,968` bytes, `NotSigned`)
  - SHA-256: `8af32c27a45d15ac27a77ed0aa39c040954cfc3bc18a92aa1c55f2c24f5a7540`
- **Python engine đóng gói:** `Studio/engine/qa-engine.exe` (`5,778,881` bytes, `NotSigned`)
  - SHA-256: `479db687286ac4faf54f11bf7cf0308e9892161d54cc447751ff52c6a1d11db9`
- **Bundle Identity:** `commit: ebd1e0b369d4a4825ea46d92e5053318a6f71afa`, `source_delta: e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (clean tree), `hub: 9.1.2`, `python: 3.14.8`, `pyinstaller: 6.22.3`
- **Post-build verification:** `--verify-engine` `RC=0` | `--smoke-worker` `RC=0` (`valid_rows: 100`, `elapsed_ms: 5529`, `B1=0/1`, `B2=1/1`) | `studio-uia.exe` framed stdin JSON `RC=0` (fail-closed)
- **Trial profile cô lập:** `Start-Trial-v97.cmd` (đã mở daemon `Trial-v97`, `PID 25228`).

---

## 6. Điểm bàn giao tiếp theo

- **Dừng đúng tại:** **M42** (không tự ý commit biên bản bàn giao, merge `feat/v9.7.0-m35-m42`, push GitHub, hay bắt đầu `v9.8.0` `M43`).
- **Tồn đọng kỹ thuật (ngoài phạm vi v9.7.0):**
  - Import cycle có sẵn `network_github <-> network_client` và `qa_platform -> qa_routes -> qa_brief -> qa_platform`.
  - Assertion `assert called is False` trong `test_m36_negative_...` nên đổi sang `assert len(calls) == 0` để tránh cảnh báo AST false-positive.
  - Phiên bản `hub` trong `bundle-identity.json` vẫn đọc từ package metadata `9.1.2`.
- **Bước kế tiếp khi người dùng phê duyệt:** Commit `docs/roadmaps/synapse-v9.7.0-progress.vi.md`, merge `feat/v9.7.0-m35-m42` vào `main`, dọn `hub-v97`, sau đó chuyển sang **Hub v9.8.0 (M43–M49)** hoặc **Studio UX v2.0 Phase B** theo chỉ đạo.
