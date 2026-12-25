<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Biên bản tiến độ & bàn giao Synapse Hub v9.9.0 (M50–M55)

- **Phiên bản:** `v9.9.0` (Adoption and Platform Qualification)
- **Nhánh triển khai:** `feat/v9.9.0-m50-m55` (tách từ `main` / `0be5f3f0`)
- **Commit HEAD:** `5b1c3a4f`
- **Kế hoạch gốc:** `.synapse/plans/synapse-hub-v9-2-0-to-v10-0-0-autonomous-qa-plat.md`
- **Trạng thái dừng:** Đã hoàn tất triển khai, kiểm thử và đóng gói **M50 → M55**. **DỪNG đúng tại M55** (chưa commit biên bản, chưa merge `main`, chưa push, chưa mở Studio Phase B và chưa bắt đầu `v10.0.0` M56).
- **Chế độ thực thi:** `/solo` tuần tự một agent duy nhất.

## 1. Trạng thái Milestone M50–M55

| Milestone | Commit | Tệp chính | Mutation Score | Purple Audit | Trạng thái |
|---|---|---|---|---|---|
| **M50** — Field study ledger | `b1ee8664` | `tools/orchestration/qa_brief.py`, `desktop/qc_reports.py`, `tests/orchestration/test_qa_brief.py` | `qa_brief.py`: **85.0%** (17/20); `qc_reports.py`: **100.0%** (9/9) | `submit_review.approved=true` (chu trình cũ `qa_platform->qa_routes->qa_brief`) | DONE |
| **M51** — Accessibility and first use | `292f0d55` | `desktop/ui/studio.js`, `desktop/ui/runs.js`, `desktop/ui-contract.mjs` | UI contract E2E (`m51Page`) | `CERTIFIED_PURPLE` | DONE |
| **M52** — Platform qualification | `9a1841b7` | `desktop/package.py`, `tools/computer_use/drivers/native_desktop_driver.py`, `tests/computer_use/test_platform_desktop.py` | `package.py`: **85.0%** (17/20); `native_desktop_driver.py`: **90.0%** (18/20) | `submit_review.approved=true` (chu trình cũ bắc cầu) | DONE |
| **M53** — Resilience and privacy | `2338489a` | `tools/orchestration/qa_service.py`, `tools/orchestration/qa_sync.py`, `tests/orchestration/test_qa_sync.py` | `qa_service.py`: **90.0%** (9/10); `qa_sync.py`: **95.0%** (19/20) | `CERTIFIED_PURPLE` (0 findings) | DONE |
| **M54** — Distribution rehearsal | `c01869fe` | `desktop/package.py`, `tests/desktop/test_qc_package.py` | `package.py`: **100.0%** (20/20) | `submit_review.approved=true` (chu trình cũ bắc cầu) | DONE |
| **M55** — Adoption decision | `5b1c3a4f` | `tools/report/qa_readiness.py`, `tools/report/qa_readiness_finalize.py`, `tests/report/test_qa_readiness.py` | `qa_readiness.py`: **80.0%** (16/20); `qa_readiness_finalize.py`: **100.0%** (3/3) | `CERTIFIED_PURPLE` (0 findings) | DONE |

## 2. Phân loại Reuse / Extend

- **REUSE:** `neutralize_cell`, `verify_identity`, `create_http_server`, `SharedEvidenceService`, `evaluate_readiness`, `confirmLeaveManualDraft`, `renderNetworkDecisionCard`.
- **EXTEND:**
  - `qa_brief.py`: bổ sung `PilotLedger`, `_sum_effort`, `_has_raw_artifact`, `build_pilot_ledger`.
  - `qc_reports.py`: bổ sung `export_pilot_ledger_markdown` trung hòa công thức và ẩn `study_id` cá nhân.
  - `desktop/ui/studio.js` & `runs.js` & `ui-contract.mjs`: bổ sung `#qcStatusAnnouncer` (`role="status"`, `aria-live="polite"`), `#qcOfflineHelpBtn`/`#qcOfflineHelpPanel` song ngữ EN/VI, khôi phục tiêu điểm `#modal` khi nhấn `Escape`, `window.qcUsabilityTrialView()` và `m51Page`.
  - `native_desktop_driver.py`: bổ sung `classify_platform_capability` tách bạch `denied_permission`, `unsupported_input`, `wsl_not_native`, `blocked_runtime`, `qualified`.
  - `desktop/package.py`: bổ sung `OsCoverage`, `evaluate_os_coverage`, `InstallProof`, `rehearse_distribution_install`.
  - `qa_service.py`: bổ sung `enforce_backlog_cap`, `SharedEvidenceService.backlog_status`.
  - `qa_sync.py`: bổ sung `RecoveryTrial`, `_http_post_event`, `_http_probe_cross_project`, `_dispatch_trial_event`, `run_http_recovery_trial` chạy HTTP loopback `127.0.0.1:0` thật.
  - `qa_readiness.py` & `qa_readiness_finalize.py`: bổ sung `AdoptionDecision`, `evaluate_adoption_decision`, `attach_adoption_supplement` (bổ sung `"adoption_supplement"` phiên bản 1, giữ nguyên các khóa `TC-17`..`TC-35`).

## 3. Kết quả kiểm thử & Quality Gates

- **6 Python Pass Gates:** `64 passed in 22.67s` (`RC=0`).
  - `tests/orchestration/test_qa_brief.py`
  - `tests/computer_use/test_platform_desktop.py`
  - `tests/orchestration/test_qa_sync.py`
  - `tests/desktop/test_qc_package.py`
  - `tests/report/test_qa_readiness.py`
  - `tests/desktop/test_qc_reports.py`
- **Regression Sweep (kèm `SYNAPSE_PLAYWRIGHT_PATH`):** `428 passed in 55.13s` (`RC=0`). Tổng cộng: **492 passed, 0 failed**.
- **Rust (`cargo test --release --locked`):** `11 passed; 0 failed` (`CARGO_RC=0`).
- **UI Contract (`desktop/ui-contract.mjs`):** `PASS` (`p95=9.7ms`, `max=24ms`, `externalRequests=0`, ảnh lưu tại `.synapse/runtime/hub-v99/screenshots`).
- **`ruff check`:** `All checks passed!` (`RC=0`).
- **`tools/lint/infer_linter.py`:** `49/49 (100.0%)` sạch (`RC=0`).
- **`tools/lint/cli_schema_sentinel.py --check --json`:** `PASS` (`127 tools`, `0 drift`).
- **`tools/core/verify_all.py --mode hub --tier impact`:** `9 PASS, 1 HEURISTIC (92.12%), 1 SKIPPED, 0 FAIL` (`RC=0`).

## 4. Nghiệm thu R99 & tương thích đa nền tảng

Chi tiết lưu tại `.synapse/runtime/hub-v99/r99_eval.json`:

| Hạng mục | Trạng thái | Ghi chú |
|---|---|---|
| Mã nguồn & unit tests (`M50–M55`) | **PASS** | 492 Python + 11 Rust + UI Contract đều đạt |
| Thử nghiệm phục hồi HTTP loopback (`127.0.0.1:0`) | **PASS** | `accepted_events=2`, `duplicates_absorbed=1`, `lost_events=0`, `cross_project_leaks=0`, `secret_leaks=0`, `throughput_eps=3.2` |
| Nghiên cứu thực địa 2–4 tuần | **BLOCKED** | Chưa triển khai pilot thực địa |
| 3 dự án đồng thuận & 5 người dùng | **BLOCKED** | Chưa tuyển chọn người dùng thực tế |
| 30 tác vụ ghép cặp & đánh giá mù | **BLOCKED** | Chưa có dữ liệu ghép cặp độc lập |
| Kiểm thử native macOS & Ubuntu Desktop (X11/Wayland) | **BLOCKED** | Chỉ có môi trường Windows 10/11 |
| Ký số phát hành / notarization | **BLOCKED** | Binary ứng dụng đang ở trạng thái `NotSigned` |
| **R99 tổng thể** | **HOLD** | Studio Phase B chưa mở cho đến khi R99 đạt |
| Các cổng cũ `R92`–`R98` | **HOLD** | Giữ nguyên trạng, không tự chuyển `PASS` |

## 5. Bản dựng Windows Release (`delivery-v99`)

- **Thư mục bàn giao ngoài repo:** `D:\Projects\Synapse\build\delivery-v99\` (đã đóng gói sẵn `WebView2Loader.dll` bên cạnh `synapse-qa.exe`).
- **Trạng thái ký số:** `NotSigned` (các binary ứng dụng); `Valid` (`WebView2Loader.dll`).
- **SHA-256 (`SHA256SUMS.txt`):**
  - `Synapse Studio_0.1.0_x64-setup.exe` (`316,527,267` B): `ed6349583ead466b3c6f62f03faf6cb53925a51bf07ec26d4f3c1882dcc317c0`
  - `Studio\synapse-qa.exe` (`8,854,016` B): `a67484560f964113339cd41c15363e79946534ba6c31afa46f553d1fe444bc6a`
  - `Studio\WebView2Loader.dll` (`160,880` B): `86545b66cdb0603bc26b626fb9ad610cb6e71f28d468f5ea66df23b03dda96d5`
  - `Studio\engine\qa-engine.exe` (`5,855,988` B): `7144eb53873004f16fba255cf925a750c07955f6fc3f7c11adc467de36c1cff9`
  - `Studio\engine\_internal\studio-uia.exe` (`84,480` B): `e963f8b7356a096a1fc5467e31df4b0c9637af29296f55d92216046b64ad5db9`
- **Kiểm tra thực thi Release:**
  - `--verify-engine`: `RC=0` (`hub: 9.1.2`, `python: 3.14.8`, `arch: AMD64`)
  - `--smoke-worker`: `RC=0` (`checklist_ok: true`, `valid_rows: 100`, `elapsed_ms: 5704`, `retest: B1=0/1, B2=1/1`)
  - `studio-uia.exe` (line-JSON ping): `RC=0` (`{"verified":true,"ok":true,"pong":true}`)
  - `Start-Trial-v99.cmd`: chạy hồ sơ cô lập `Trial-v99`.

## 6. Ghi nhận chuyển giao & bước tiếp theo

- **Lịch sử merge đã thực hiện:** Đã commit biên bản `v9.7.0` & `v9.8.0`, fast-forward merge `feat/v9.8.0-m43-m49` về `main` (`0be5f3f0`, chưa push), và xóa `hub-v97`, `hub-v98`, `feat/v9.7.0-m35-m42`, `feat/v9.8.0-m43-m49`.
- **Bước tiếp theo (cần phê duyệt):** Commit `docs/roadmaps/synapse-v9.9.0-progress.vi.md`, merge `feat/v9.9.0-m50-m55` về `main`, dọn worktree thừa nếu muốn. Lưu ý: **Studio Phase B (`S13–S32`)** chỉ mở sau khi `R99` được chấp thuận (hiện đang **`HOLD`**), và **Hub `v10.0.0` (`M56`)** chỉ bắt đầu khi bạn phê duyệt.
