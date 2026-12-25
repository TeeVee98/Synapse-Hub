<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Biên bản tiến độ & bàn giao Synapse Hub v9.8.0 (M43–M49)

- **Phiên bản:** `v9.8.0` (Learning and Network Governance)
- **Nhánh triển khai:** `feat/v9.8.0-m43-m49` (tách từ `feat/v9.7.0-m35-m42` / `ebd1e0b3`)
- **Commit HEAD:** `e706074f` (`e706074fb114cd8ebade20c31ea50f68f10b07d2`)
- **Kế hoạch gốc:** `.synapse/plans/synapse-hub-v9-2-0-to-v10-0-0-autonomous-qa-plat.md`
- **Trạng thái dừng:** Đã hoàn tất triển khai, kiểm thử và đóng gói **M43 → M49**. **DỪNG đúng tại M49** (chưa commit biên bản, chưa merge `main`, chưa push, chưa bắt đầu `v9.9.0` M50).
- **Chế độ thực thi:** `/solo` tuần tự một agent duy nhất.

## 1. Trạng thái Milestone M43–M49

| Milestone | Commit | Tệp chính | Mutation Score | Purple Audit | Trạng thái |
|---|---|---|---|---|---|
| **M43** — Prepare private lessons | `4630eb77` | `tools/orchestration/qa_knowledge.py`, `tools/orchestration/network_bundle.py`, `tests/orchestration/test_network_bundle.py` | `qa_knowledge.py`: **100.0%** (20/20); `network_bundle.py`: **100.0%** (20/20) | `CERTIFIED_PURPLE` (`has_cycle: false`) | DONE |
| **M44** — Per-contribution approval | `2f6f2b79` | `tools/orchestration/network_consent.py`, `tools/orchestration/network_client.py`, `tests/orchestration/test_network_consent.py` | `network_consent.py`: **90.0%** (18/20); `network_client.py`: **100.0%** (2/2) | `submit_review.approved=true` (chu trình cũ ngoài phạm vi `network_client <-> network_github`) | DONE |
| **M45** — Moderation and staged release | `78018473` | `tools/hub/network_moderation.py`, `tools/hub/network_release.py`, `tests/core/test_network_release.py` | `network_moderation.py`: **90.0%** (18/20); `network_release.py`: **90.0%** (18/20) | `CERTIFIED_PURPLE` (0 findings) | DONE |
| **M46** — Local admission and withdrawal | `ea5d77ca` | `tools/orchestration/network_inbox.py`, `tools/orchestration/network_admission.py`, `tests/orchestration/test_network_admission.py` | `network_inbox.py`: **90.0%** (9/10); `network_admission.py`: **83.33%** (10/12) | `CERTIFIED_PURPLE` (0 findings) | DONE |
| **M47** — Counterfactual learning trial | `3c522539` | `tools/report/harness_pilot.py`, `tools/report/network_pilot.py`, `tests/report/test_network_pilot.py` | `harness_pilot.py`: **95.0%** (19/20); `network_pilot.py`: **100.0%** (6/6) | `CERTIFIED_PURPLE` (0 findings) | DONE |
| **M48** — Network projection boundary | `8bd22d87` | `desktop/qc_project.py`, `tools/orchestration/network_client.py`, `tests/desktop/test_qc_project.py` | `desktop/qc_project.py`: **85.0%** (17/20); `network_client.py`: **100.0%** (18/18) | `submit_review.approved=true` (2 chu trình cũ ngoài phạm vi `qa_routes<->qa_brief<->qa_platform`, `network_client<->network_github`) | DONE |
| **M49** — Network decision in Studio | `e706074f` | `desktop/ui/studio.js`, `desktop/ui-contract.mjs` | UI contract E2E (`m49Page`) | `CERTIFIED_PURPLE` (`has_cycle: false`) | DONE |

## 2. Phân loại Reuse / Extend / Fix / New

- **REUSE:** `project_lesson`, `validate_no_protected_markers`, `authorize_card`, `submit_approved_contribution`, `validate_card_pr`, `verify_staged_release`, `is_network_lesson_usable`, `evaluate_pilot_manifest`, `evaluate_network_pilot`, `project_worker`, `renderSyncControlCard`, `clearBusinessReview`, `invokeProjectCycle`.
- **EXTEND:**
  - `qa_knowledge.py`: bổ sung `_positive_int`, `extract_repeatable_lesson_candidates`.
  - `network_bundle.py`: bổ sung `LessonPreview`, `_candidate_rejection_reason`, `prepare_lesson_preview`.
  - `network_consent.py`: bổ sung `GrantCheck`, `verify_contribution_grant`.
  - `network_client.py`: bổ sung `guarded_submit_contribution`, `NetworkScope`, `_scrub_network_metadata`, `project_network_status`.
  - `network_moderation.py`: bổ sung `ModeratedBatch`, `review_moderation_batch`.
  - `network_release.py`: bổ sung `rehearse_staged_release`.
  - `network_inbox.py`: bổ sung `_receipts_file` (`historical_receipts.json` giữ lại qua `clear_all()`), `record_historical_receipt`, `list_historical_receipts`, `is_stale_replay`.
  - `network_admission.py`: bổ sung `AdmissionReport`, `reevaluate_admitted_lessons`.
  - `harness_pilot.py`: bổ sung `validate_disjoint_split`, `check_matched_budgets`.
  - `network_pilot.py`: bổ sung `LearningTrial`, `evaluate_counterfactual_trial`.
  - `desktop/qc_project.py`: bổ sung `_dispatch_network_worker` và định tuyến `project-network-{status,review,pull,contribute,withdraw,disable}`.
  - `desktop/ui/studio.js` & `desktop/ui-contract.mjs`: bổ sung thẻ song ngữ `#qcNetworkDecisionCard`, `window.qcNetworkDecisionView()`, và kiểm thử E2E `m49Page`.
- **FIX:** Khắc phục lỗi staging thiếu `WebView2Loader.dll` bên cạnh `synapse-qa.exe` (nguyên nhân gây mã thoát `0xC0000135` `STATUS_DLL_NOT_FOUND` ở bản dựng thử trước đó `Trial-v97` và lần chạy đầu `Trial-v98`).

## 3. Kết quả kiểm thử & Quality Gates

- **6 Python Pass Gates:** `62 passed in 16.28s` (`RC=0`).
  - `tests/orchestration/test_network_bundle.py`
  - `tests/orchestration/test_network_consent.py`
  - `tests/core/test_network_release.py`
  - `tests/orchestration/test_network_admission.py`
  - `tests/report/test_network_pilot.py`
  - `tests/desktop/test_qc_project.py`
- **Regression Sweep (kèm `SYNAPSE_PLAYWRIGHT_PATH`):** `396 passed in 57.39s` (`RC=0`). Tổng cộng: **458 passed, 0 failed**.
- **Rust (`cargo test --release --locked`):** `11 passed; 0 failed` (`CARGO_RC=0`).
- **UI Contract (`desktop/ui-contract.mjs`):** `PASS` (`p95=6.1ms`, `max=7.1ms`, `externalRequests=0`, ảnh lưu tại `.synapse/runtime/hub-v98/screenshots`).
- **`ruff check`:** `All checks passed!` (`RC=0`).
- **`tools/lint/infer_linter.py`:** `49/49 (100.0%)` sạch (`RC=0`).
- **`tools/lint/cli_schema_sentinel.py --check --json`:** `PASS` (`127 tools`, `0 drift`).
- **`tools/core/verify_all.py --mode hub --tier impact`:** `9 PASS, 1 HEURISTIC (92.12%), 1 SKIPPED, 0 FAIL` (`RC=0`).

## 4. Nghiệm thu R98 & tương thích đa nền tảng

Chi tiết lưu tại `.synapse/runtime/hub-v98/r98_eval.json`:

| Hạng mục | Trạng thái | Ghi chú |
|---|---|---|
| Mã nguồn & unit tests (`M43–M49`) | **PASS** | 458 Python + 11 Rust + UI Contract đều đạt |
| Diễn tập vòng đời tổng hợp (synthetic lifecycle) | **PASS** | `preview_cards=1`, `trial_verdict=HOLD`, `net_gain=2.5`, `network_scope_opt_in=false`, `withdrawal_revoked_used=0`, `historical_receipts_preserved=1` |
| Pilot GitHub staging thực tế | **BLOCKED** | Chưa cấp kho staging GitHub và dữ liệu thực |
| 3 chữ ký độc lập (QA, Privacy, Maintainer) | **BLOCKED** | Chưa có đánh giá độc lập |
| Xác minh native macOS & Linux | **BLOCKED** | Chỉ có môi trường Windows 10/11 ở phiên này |
| **R98 tổng thể** | **HOLD** | Giữ chia sẻ mạng trực tiếp ở trạng thái tắt |
| Các cổng cũ `R92`–`R97` | **HOLD** | Bảo toàn nguyên trạng, không tự chuyển `PASS` |

## 5. Bản dựng Windows Release (`delivery-v98`)

- **Thư mục bàn giao ngoài repo:** `D:\Projects\Synapse\build\delivery-v98\`
- **Trạng thái ký số:** `NotSigned` (các binary ứng dụng); `Valid` (`WebView2Loader.dll`).
- **SHA-256 (`SHA256SUMS.txt`):**
  - `Synapse Studio_0.1.0_x64-setup.exe` (`316,510,333` B): `1461b2978a66947563f46b2b85508d751dff4730f3cf1e96ee9475121f5ebc4c`
  - `Studio\synapse-qa.exe` (`8,852,992` B): `247e714bd2d223960c7e4a8281e7c9f09b79932ae88c86ecb4f9ad1a96513356`
  - `Studio\engine\qa-engine.exe` (`5,845,355` B): `dac77058ff5082ede4ebc7602ea7ba7f08b77b5d8500759cbbdd447a0aadf94d`
  - `Studio\engine\_internal\studio-uia.exe` (`84,480` B): `159698480588a1050a40cd3eba5954ee352a6dece6699b87e424052d0bc9e8ff`
  - `Studio\WebView2Loader.dll` (`160,880` B): `86545b66cdb0603bc26b626fb9ad610cb6e71f28d468f5ea66df23b03dda96d5`
- **Kiểm tra thực thi Release:**
  - `--verify-engine`: `RC=0` (`commit: e706074fb114cd8ebade20c31ea50f68f10b07d2`, `hub: 9.1.2`, `python: 3.14.8`, `arch: AMD64`)
  - `--smoke-worker`: `RC=0` (`checklist_ok: true`, `valid_rows: 100`, `elapsed_ms: 5687`, `retest: B1=0/1, B2=1/1`)
  - `studio-uia.exe` (line-JSON ping): `RC=0` (`{"verified":true,"ok":true,"pong":true}`)
  - `Start-Trial-v98.cmd`: chạy hồ sơ cô lập `Trial-v98` (`LOCALAPPDATA` / `APPDATA` riêng).

## 6. Ghi nhận chuyển giao & bước tiếp theo

- **Chu trình import cũ ngoài phạm vi (chưa sửa trong v9.8.0):**
  - `tools/orchestration/network_client.py <-> tools/orchestration/network_github.py`
  - `tools/orchestration/qa_routes.py -> tools/orchestration/qa_brief.py -> tools/orchestration/qa_platform.py`
- **Ghi chú `Trial-v97`:** `delivery-v97\Studio\` cũng thiếu `WebView2Loader.dll` (chỉ bổ sung cho `delivery-v98\Studio\`, không chạm vào `delivery-v97`).
- **Hồ sơ chờ kiểm thử trên macOS/Linux:** chạy 6 Python Pass Gates, `ui-contract.mjs`, build native release và kiểm định tương thích theo R98.
- **Lệnh kiểm thử tái hiện trên máy khác:**
  ```powershell
  python -m pytest -q tests/orchestration/test_network_bundle.py tests/orchestration/test_network_consent.py tests/core/test_network_release.py tests/orchestration/test_network_admission.py tests/report/test_network_pilot.py tests/desktop/test_qc_project.py
  node desktop/ui-contract.mjs
  ```
- **Bước tiếp theo (cần phê duyệt):** Commit `docs/roadmaps/synapse-v9.8.0-progress.vi.md`, merge `feat/v9.8.0-m43-m49` về `main`, dọn worktree thừa nếu muốn, rồi mới bắt đầu **Synapse Hub `v9.9.0` (`M50` — Field study ledger)**.
