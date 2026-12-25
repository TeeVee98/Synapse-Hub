<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Báo cáo tiến độ & bàn giao Synapse Hub v9.4.0 (`M15`–`M20`)

> **Lưu ý:** Tài liệu bàn giao đa máy (chỉ dùng đường dẫn tương đối trong kho mã nguồn, không chứa đường dẫn cá nhân, token hay dữ liệu thật). Trạng thái mặc định: chưa commit — chờ chủ dự án phê duyệt.
> **Tác giả gốc & Giấy phép:** Thế Vị (@TeeVee98) · MIT License.

## 1. Trạng thái tổng quan

- **Phiên bản đã triển khai:** `v9.4.0` (`M15`–`M20` · Business understanding) kế thừa đầy đủ `v9.2.0`, `v9.3.0` và **Studio UX v2.0 Phase A (`M1`–`M12`)** đã fast-forward merge về `main` tại `dc8df436`.
- **Nhánh làm việc:** `feat/v9.4.0-m15-m20` (tách từ `dc8df436`, **chưa merge** vào `main`, **chưa push**).
- **Commit HEAD:** `6df84ad3`.
- **Trạng thái dừng:** Hoàn tất tuần tự `/solo` từ `M15` đến hết `M20` và build Windows Release. **Dừng đúng tại `M20`**, chưa triển khai `M21` (`v9.5.0`) hay Studio Phase B/C.
- **Trạng thái các cổng nghiệm thu:**
  - `R92`: **`HOLD`** (chưa chạy kiểm thử GUI thật trên macOS / Linux).
  - `R93`: **`HOLD`** (chưa chạy bài thi live 30 tác vụ × 2 provider và macOS / Linux).
  - `R94`: **`HOLD`** (bộ 30 câu hỏi tự động & ma trận thu hồi quyền đã PASS, nhưng **chưa có đánh giá độc lập của người dùng** và chưa kiểm thử thực tế trên macOS / Linux).

## 2. Phân loại Reuse-First theo từng Milestone (`M15`–`M20`)

| Milestone | Commit | Phân loại | Nội dung tái sử dụng & mở rộng | Live Mutation | Purple / Lint |
|---|---|---|---|---|---|
| `M15` | `580842dc` | `EXTEND` | Mở rộng cộng thêm `requirement_versions` (`module`, `role`, `req_key`) và `case_revisions` (`metadata_json`, giữ `SCHEMA_VERSION=1`); thêm `canonical_digest` chống nhập trùng khi đảo dòng, phát hiện xung đột phiên bản, giữ nguyên test case đã duyệt | `qc_intake.py`: **`95.0%`** (`19/20`) · `qc_store.py`: **`90.0%`** (`18/20`) | `CERTIFIED_PURPLE` (0 findings) · `ruff` sạch |
| `M16` | `f1da857a` | `EXTEND` | Mở rộng `qa_case.py` (`BusinessTraceEdge`, `build_business_edge_id`) và `qa_history.py` (`business_trace_edges`, `store`/`query` cách ly theo `project` + lọc theo `active_grants`, `rebuild_business_trace_projection`), giữ rõ `"unknown"` | `qa_case.py`: **`80.0%`** (`4/5`) · `qa_history.py`: **`80.0%`** (`16/20`) | `CERTIFIED_PURPLE` (0 must-fix) · `ruff` sạch |
| `M17` | `ee4b72c5` | `EXTEND` | Mở rộng `qa_knowledge.py` (`business_rule`, `feedback_withdrawn`, `valid_until_utc`, giữ cả 2 trích dẫn khi mâu thuẫn) và `qa_dataset.py` (`prioritize_reviewed_feedback` ưu tiên phản hồi do con người duyệt, loại bỏ bản thu hồi/hết hạn) | `qa_knowledge.py`: **`80.0%`** (`16/20`) · `qa_dataset.py`: **`80.0%`** (`16/20`) | `CERTIFIED_PURPLE` (0 findings) · `ruff` sạch |
| `M18` | `c0dd84ef` | `EXTEND` | Mở rộng `desktop/qc_design.py` (`analyze_coverage_gaps`, `role_matrix` tách biệt `ui_visible`/`allowed_op`/`persisted_effect`, chống đếm trùng, phát hiện `unknown_requirement`/`evidence_outcome_conflict`) và `qc_coverage_view` trong `desktop/qc_api.py` | `qc_design.py`: **`95.0%`** (`19/20`) | `CERTIFIED_PURPLE` (0 findings) · `ruff` sạch |
| `M19` | `6cfd4d75` | `EXTEND` | Mở rộng `qa_knowledge.py` (`CitedExplanation`, `explain_with_citations` lọc prompt injection & thu hồi tệp đính kèm) và `qc_api.py` (`qc_business_explain`, `qc_business_review` lưu quyết định giải quyết mâu thuẫn bất biến trong `idempotency_keys`) | `qa_knowledge.py`: **`90.0%`** (`18/20`) · `qc_api.py`: **`95.0%`** (`19/20`) | `CERTIFIED_PURPLE` (0 findings) · `ruff` sạch |
| `M20` | `6df84ad3` | `EXTEND` | Tích hợp `renderBusinessReviewPanel`, `refreshBusinessReview`, `clearBusinessReview` vào `desktop/ui/studio.js` (tái sử dụng CSS Phase A, chặn phản hồi trễ bằng `seq`/`projectId`, bảo vệ bản nháp) + kiểm thử `m20Page` trong `desktop/ui-contract.mjs` | JS contract test (không áp dụng Python mutator) | `CERTIFIED_PURPLE` (0 must-fix) · `p95=6.9ms` |

Không tạo thêm database mới, không tạo engine/module trùng lặp; toàn bộ lược đồ giữ nguyên phiên bản tương thích ngược (`SCHEMA_VERSION=1`, `SCHEMA_USER_VERSION=1`).

## 3. Kiểm thử Pass Gate & hồi quy

- `python -m pytest -q tests/desktop/test_qc_intake.py`: **PASS**
- `python -m pytest -q tests/orchestration/test_qa_history.py`: **PASS**
- `python -m pytest -q tests/orchestration/test_qa_knowledge.py`: **PASS**
- `python -m pytest -q tests/desktop/test_qc_design.py`: **PASS**
- `python -m pytest -q tests/desktop/test_qc_api.py`: **PASS**
- `python -m pytest -q tests/desktop tests/computer_use tests/orchestration/test_qa_history.py tests/orchestration/test_qa_knowledge.py tests/orchestration/test_qa_dataset.py`: **`352 passed, 3 errors`** (3 lỗi setup có sẵn tại `tests/computer_use/test_browser_parity.py`, ngoài phạm vi).
- `node desktop/ui-contract.mjs`: **PASS** (`p95=6.9ms`, `max=7.1ms`, `externalRequests=0`). Toàn bộ chỉ số Studio Phase A được bảo toàn:
  - `skillsClipped = 0/52`, `skillsClippedEnLight = 0/52` (không có text node `"null"`).
  - `reqsLastRow.reachable = true` (`569px`), `coverageLastRow.reachable = true` (`569px`).
  - `ac01RowText`: `"AC-01\tChưa liên kết / chưa kiểm thử\t—\tChưa có ca liên kết\tChưa có ca liên kết"`.
  - `runsControlOverlaps = 0`.
- `python tools/lint/infer_linter.py`: **PASS** `49/49 (100.0%)`.
- `ruff check` trên toàn bộ 13 tệp Python M15–M20: **PASS**.
- `python tools/core/verify_all.py --mode hub --tier impact`: `5 PASS`, `1 HEURISTIC (92.12%)`, `1 SKIPPED`, `4 FAIL` (đúng 4 lỗi có sẵn ngoài phạm vi: quét `.venv/` ở Gate 1/2/6 và `tools_schema.min.json` `tokens=370` ở Gate 11).
- `cargo test --release`: **`8 passed; 0 failed`**.

## 4. Kết quả R94 tự động (giữ trạng thái **`HOLD`**)

Kiểm chứng qua `tests/desktop/test_qc_api.py::test_m19_resilience_r94_30_question_benchmark_same_name_projects` trên hai dự án cách ly trùng tên `"Billing Portal"`:

- **18 câu hỏi có đủ bằng chứng:** **`18/18`** trả lời đúng kèm nguồn trích dẫn hợp lệ (ngưỡng `>= 17/18`).
- **6 câu hỏi mâu thuẫn + 6 câu hỏi thiếu thông tin:** **`12/12`** từ chối kết luận / yêu cầu làm rõ (`needs_clarification` hoặc `insufficient_evidence`, ngưỡng `12/12`).
- **Nguồn trích dẫn bịa đặt:** **`0`**.
- **Rò rỉ dữ liệu giữa 2 dự án trùng tên:** **`0`**.
- **Chặn prompt injection trong tài liệu & thu hồi tệp đính kèm:** **PASS**.
- **Ma trận vai trò & thu hồi quyền (`owner`/`shared_editor`/`viewer` qua `before_revoke`, `after_revoke_pre_refresh`, `after_refresh`, `after_relogin`):** tách riêng `ui_visible`, `allowed_op`, `persisted_effect` — **PASS tự động**.
- **Lý do giữ `HOLD`:** Cần đánh giá độc lập bởi con người đối với 30 câu hỏi nghiệp vụ và kiểm thử thực tế trên macOS / Linux (`NOT_RUN`).

## 5. Xác minh bản build Windows Release (`delivery-v94`)

- Đóng gói NSIS thành công (`PACKAGE_NSIS_RC=0`, giữ nguyên các bản build cũ).
- Authenticode: **`NotSigned`** (build nội bộ cục bộ).
- `--verify-engine`: **`0`** | `--smoke-worker`: **`0`** (`checklist_ok: true`, `xlsx_cases: 1`, `retest: {B1: "0/1", B2: "1/1"}`, `valid_rows: 100`, `elapsed_ms: 5652`) | `studio-uia.exe` probe: **`0`** (`84,480` B).
- Checksum SHA-256:
  - `Studio/synapse-qa.exe`: `c680f5c5e92a46a5391cb8e8a501e527e9ce27dbb3a435251da5c3b61bf591e1`
  - `Studio/engine/qa-engine.exe`: `114bbce420d8e57b25300ccf483e688f67406e0e4de555eaf3d1fa97fad6491b`
  - `Studio/engine/_internal/studio-uia.exe`: `70c0010eb5c03bf88e3a13aa5d5d993cc33003b2408f5ab7701bd145f797cf42`
  - `Synapse Studio_0.1.0_x64-setup.exe`: `053b1089a1f845e7af35d0386cc096d6ca84bc2d9154f0cc0dd86eaba4bb37a1` (`316,793,862` B)
  - `Studio/engine/bundle-identity.json`: `cc92ac289c9b37a4100afb9528750be31fae700d351a498b5a54fa00d34424c9`

## 6. Checkpoint chuyển giao cho Hub `v9.5.0` (`M21`)

- **Trạng thái hiện tại:** Đã dừng đúng tại `M20` trên nhánh `feat/v9.4.0-m15-m20` (`6df84ad3`).
- **Tồn đọng ngoài phạm vi:** `tests/computer_use/test_browser_parity.py` (3 setup errors), `verify_all.py` quét `.venv/` (Gate 1/2/6) & `tools_schema.min.json` (Gate 11), nhãn cũ `Tên nguồn`/`P0 Cốt lõi` trên `cases.js` (dành Studio Phase B), chiều cao ô trống Dashboard `Latest test results` (dành Studio Phase B).
- **Lệnh kiểm thử tái hiện:**
  ```powershell
  .\.venv\Scripts\python.exe -m pytest -q tests/desktop/test_qc_intake.py tests/orchestration/test_qa_history.py tests/orchestration/test_qa_knowledge.py tests/desktop/test_qc_design.py tests/desktop/test_qc_api.py
  node desktop/ui-contract.mjs
  .\.venv\Scripts\python.exe tools/lint/infer_linter.py
  ```
- **Bước tiếp theo khi được phê duyệt:** Nghiệm thu độc lập R94 trên bản thử `Start-Trial-v94.cmd` (`Trial-v94`), kiểm thử chéo macOS/Linux, quyết định commit/merge `feat/v9.4.0-m15-m20`, rồi mới mở Hub `v9.5.0` (`M21` — Change inventory).
