<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Biên bản bàn giao Synapse Hub v9.6.0 (M27–M34 · Guided Cycle)

> Trạng thái: **Hoàn thành triển khai & kiểm thử Windows nội bộ M27–M34**, **chưa merge về `main`**, **chưa push GitHub**.  
> Dừng sạch tại **`M34`**. Cổng phát hành **`R92`–`R96`: `HOLD`**.

---

## 1. Thông tin Git & Điểm dừng

- **Branch triển khai:** `feat/v9.6.0-m27-m34` (tạo từ `main` `90ad29c6` sau khi đã merge và dọn `hub-v95`).
- **HEAD hiện tại:** `02ffdda9` (`02ffdda91c81088a300e4182e5c175a590d77e40`).
- **Phiên bản tiếp theo:** `v9.7.0` (`M35` — chưa bắt đầu).
- **Nhánh / worktree giữ nguyên không chạm:** `main` (`90ad29c6`), `develop`, worktree baseline đỏ.

---

## 2. Kết quả từng milestone (M27–M34)

| Milestone | Commit | Tệp thay đổi (<= 3) | Mutation / Xác minh | Purple / Lint |
| --- | --- | --- | --- | --- |
| M27 · Guide to approved cycle | `fab3baad` | `tools/core/qa_guide.py`, `tools/orchestration/qa_cycle.py`, `tests/orchestration/test_qa_guide_cli.py` | `qa_guide.py` **95.0%**, `qa_cycle.py` **100.0%** | 0 findings, `ruff` sạch |
| M28 · Durable continuation | `236e92ef` | `tools/orchestration/qa_cycle.py`, `tools/orchestration/qa_workflow_bridge.py`, `tests/orchestration/test_qa_cycle.py` | `qa_cycle.py` **95.0%** (19/20), `qa_workflow_bridge.py` **100.0%** | Syntax/BOM sạch; chỉ cảnh báo vòng phụ thuộc có sẵn (`qa_platform→qa_routes→qa_brief`) |
| M29 · Case and runner parity | `0680b8d6` | `tools/orchestration/qa_evidence.py`, `tools/orchestration/qa_execution.py`, `tests/orchestration/test_qa_evidence.py` | `qa_evidence.py` **100.0%** (20/20), `qa_execution.py` **95.0%** (19/20) | `CERTIFIED_PURPLE`, `infer_linter` 100%, `ruff` sạch |
| M30 · From failure to retest | `9542cca7` | `desktop/qc_runs.py`, `desktop/qc_findings.py`, `tests/desktop/test_qc_findings.py` | `qc_runs.py` **100.0%** (20/20), `qc_findings.py` **90.0%** (18/20) | `CERTIFIED_PURPLE` (0 findings), `ruff` sạch |
| M31 · Native cycle authorization | `703c03c8` | `desktop/src-tauri/src/project.rs`, `desktop/src-tauri/src/qc.rs` | `cargo test --release --locked` **10 passed; 0 failed** (0 warnings) | Xác minh Red assert thực tế; vault từ chối mọi op thực thi |
| M32 · Shared cycle commands | `e4987450` | `desktop/qc_project.py`, `tools/orchestration/qa_cycle.py`, `tests/desktop/test_qc_project.py` | `qc_project.py` **90.0%** (18/20), `qa_cycle.py` **80.0%** (16/20) | Syntax/BOM sạch; `ruff` sạch; chỉ vòng phụ thuộc có sẵn |
| M33 · Studio guided review | `a0f30781` | `desktop/ui/studio.js`, `desktop/ui/runs.js`, `desktop/ui-contract.mjs` | `node desktop/ui-contract.mjs` `CERTIFIED_GREEN` (`p95=6.9ms`, `externalRequests=0`) | `CERTIFIED_PURPLE`, `node --check` 0 |
| M34 · Release evidence package | `02ffdda9` | `desktop/qc_reports.py`, `tools/orchestration/qa_brief.py`, `tests/desktop/test_qc_reports.py` | `qc_reports.py` **95.0%** (19/20), `qa_brief.py` **85.0%** (17/20) | Syntax/BOM sạch; `ruff` sạch; chỉ vòng phụ thuộc có sẵn |

---

## 3. Tái sử dụng & Cải tiến an toàn

- **Tái sử dụng (REUSE):** `qa_workflow_bridge.check_right`/`compute_worktree_digest`, `qa_evidence.extract_attempts` (giữ nguyên `<= 100` dòng), `qc_findings.link_retest_resolution`/`group_compatible_failures`, `qc.rs::sha256_hex`, `qc_reports.report_snapshot`/`neutralize_cell`/`export_report_markdown`/`export_report_xlsx`, `studio.js::populateManualQueue`, `runs.js::renderRunsView` (giữ nguyên sửa lỗi cuộn Phase A).
- **Lỗi bảo mật/cách ly phát hiện & khóa chặt trong khi làm:**
  - M28: tách `intent_worktree_digest`/`intent_grant_digest` khỏi giá trị kiểm tra drift trực tiếp.
  - M30: che `original_result`/`retest_result`/`build_id` trong `validate_retest_lineage` khi bản ghi thuộc dự án khác (chống rò rỉ siêu dữ liệu liên dự án).
  - M31: chặn cả symlink lẫn NTFS reparse point/junction (`file_attributes() & 0x0400 != 0`) trên Windows không cần quyền admin.
  - M32: không echo bất kỳ trường đặc quyền (`grant_digest`, `scope_digest`, `secret`) nào ra kết quả worker.
  - M34: `trusted_formulas` chỉ chấp nhận danh sách công thức số học/tổng hợp an toàn, từ chối `CMD`/`HYPERLINK`/`WEBSERVICE`/`EXEC`/`!`/`;`/`|`.

---

## 4. Tổng hợp kiểm chứng Phase 4

- **6 Python Pass Gates** (`test_qa_guide_cli`, `test_qa_cycle`, `test_qa_evidence`, `test_qc_findings`, `test_qc_project`, `test_qc_reports`): **`86 passed` (21.50s)** — `PASS`.
- **Hồi quy mở rộng** (`tests/desktop`, `tests/computer_use`, `qa_history`, `qa_knowledge`, `qa_dataset`, `qa_platform`, `qa_rank`, `qa_regression`, `qa_brief`): **`433 passed` (72.00s)** — `PASS`.
- **Cargo Release Locked** (`desktop/src-tauri/Cargo.toml`): **`10 passed; 0 failed` (0.39s)** — `PASS`.
- **UI Contract (`desktop/ui-contract.mjs`):** **`PASS`**, `p95=6.9ms`, `max=7.2ms`, `externalRequests=0`, layout `840x610`, đã chụp ảnh kiểm tra tại `.synapse/runtime/hub-v96/screenshots/`.
- **`ruff check` (16 tệp Python M27–M34):** **`All checks passed!`** — `PASS`.
- **`infer_linter.py`:** **`49/49 (100.0%)`**, 0 lỗi nghiêm trọng — `PASS`.
- **`cli_schema_sentinel.py --check --json`:** **`PASS`**, `tools_checked=127`, `drift_count=0`.
- **`verify_all.py --mode hub --tier impact`:** **`9 PASS, 1 HEURISTIC (92.12%), 1 SKIPPED, 0 FAIL`**.

---

## 5. Đánh giá R96 & Cổng phát hành đa nền tảng

| Cổng | Windows (tự động nội bộ) | macOS | Linux | Dự án thật / Đánh giá độc lập | Tổng thể |
| --- | --- | --- | --- | --- | --- |
| R92 | Diễn tập nội bộ đạt | NOT RUN | NOT RUN | Chưa có | **HOLD** |
| R93 | Diễn tập nội bộ đạt | NOT RUN | NOT RUN | Chưa có | **HOLD** |
| R94 | Diễn tập nội bộ đạt | NOT RUN | NOT RUN | Chưa có | **HOLD** |
| R95 | Diễn tập nội bộ đạt | NOT RUN | NOT RUN | Chưa có | **HOLD** |
| **R96** | **Diễn tập tổng hợp đạt** (`.synapse/runtime/hub-v96/r96_eval.json`) | **NOT RUN** | **NOT RUN** | **Chưa có** | **HOLD** |

Kết quả diễn tập R96 hai build (`B1`→`B2`): `goal_binding_status="bound"`, `en_vi_scope_status=["approved_scope","approved_scope"]`, `zero_duplicate_effects=true` ở cả 3 ranh giới crash (`before_dispatch`, `after_dispatch`, `after_receipt`), `worker_idempotent_no_grant_leak=true`, `missing_evidence_never_green=true`, `retest_resolved_once=true`, `b1_reconciled=true`, `b2_reconciled=true`, `b2_discrepancies=[]`, `b2_unexecuted_approved_disclosed=["TC-02","TC-03"]`, `b2_release_recommendation="HOLD"`.

---

## 6. Bản build Windows Release (`delivery-v96`)

- **Tệp cài đặt NSIS:** `Synapse Studio_0.1.0_x64-setup.exe` (`316,415,627` bytes / `301.76 MiB`).
- **Trạng thái chữ ký Authenticode:** `NotSigned` (bản build nội bộ chưa ký số phát hành).
- **SHA-256:**
  - Installer: `be37765d6e54df37e659b2d175f4d4de23d5426ba6ffa86d8205931b1aec5074`
  - App (`Studio/synapse-qa.exe`): `d3c44aed51727f5e530387682ed103848268cad55e436fd4e0c21606eb67ec01`
  - Engine (`Studio/engine/qa-engine.exe`): `5f35b0fff9617fdfd001027f1971718628ca35c6329e9e95ffa8d4b4b05098ae`
- **`bundle-identity.json`:** `commit = 02ffdda91c81088a300e4182e5c175a590d77e40`, `source_delta = e3b0c442...b855` (sạch tuyệt đối), `platform = win32`, `arch = AMD64`.
- **`--verify-engine`:** `RC=0`.
- **`--smoke-worker`:** `RC=0` (`checklist_ok=true`, `xlsx_cases=1`, `retest={"B1":"0/1","B2":"1/1"}`, `valid_rows=100`, `elapsed_ms=5577`).
- **Profile dùng thử cô lập:** `Start-Trial-v96.cmd` (`Trial-v96`, tách biệt dữ liệu cá nhân).

---

## 7. Hạn chế còn lại & Đề xuất cho bước tiếp theo

1. **Đa nền tảng:** Cần xác minh native macOS (Apple Silicon/Intel) và Linux (X11/Wayland) cho `M27`–`M34` khi có máy tương ứng.
2. **Nghiệm thu thực tế:** `R92`–`R96` giữ `HOLD` cho tới khi có đánh giá độc lập trên dự án thật; chưa đủ điều kiện ký phát hành.
3. **Kỹ thuật phụ (ngoài phạm vi v9.6.0):**
   - `solo_runner.py` chưa phân loại output lỗi assertion của `cargo test` (`UNKNOWN_FAILURE_RED_REJECTED`).
   - Vòng phụ thuộc import cũ giữa `qa_platform → qa_routes → qa_brief` vẫn tồn tại trong codebase.
4. **Lệnh kiểm thử tái hiện (chạy tại gốc worktree):**
   - `python -m pytest -q tests/orchestration/test_qa_guide_cli.py tests/orchestration/test_qa_cycle.py tests/orchestration/test_qa_evidence.py tests/desktop/test_qc_findings.py tests/desktop/test_qc_project.py tests/desktop/test_qc_reports.py`
   - `cargo test --release --locked --manifest-path desktop/src-tauri/Cargo.toml`
   - `node desktop/ui-contract.mjs`
   - `python tools/core/verify_all.py --mode hub --tier impact`
5. **Bước kế tiếp (chờ chỉ đạo người dùng):** Xem xét commit biên bản bàn giao này, merge `feat/v9.6.0-m27-m34` về `main`, dọn worktree thừa, rồi mới chuyển sang **`v9.7.0` (`M35`–`M42`)**.
