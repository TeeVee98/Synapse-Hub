<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Biên bản bàn giao Synapse Studio UX v2.0 — Giai đoạn A (`M1`–`M12`)

## 1. Thông tin chung & phạm vi

- **Kế hoạch gốc:** `.synapse/plans/synapse-studio-ux-v2-phase-a-safety-and-readable.md` (SHA-256: `90f03a06ab8ca79e66ecef603e11eb753a2d07d0132d93dfed464b2175a685e0`)
- **Nhánh triển khai:** `feat/studio-ux-v2-phase-a` (tách từ commit nền `8b4ff0fc`, **chưa merge** vào `main`, **chưa push**)
- **Commit cuối cùng:** `9a14fe62` (`9a14fe62ee952671f890d4dc21895e1c65212107`)
- **Trạng thái dừng:** Hoàn tất tuần tự `/solo` từ `M1` đến hết `M12` kèm bản vá hậu kiểm trực quan M10 (`null` text node). **Dừng đúng tại `M12`**, bàn giao quyền ghi độc quyền lại cho **Hub `v9.4.0` (`H15`)**. Chưa triển khai Phase B/C hay Hub `v9.4.0`.
- **Trạng thái nghiệm thu trước đó:** `R92` = **`HOLD`**, `R93` = **`HOLD`** (phần kiểm thử tự động/build/smoke đạt, còn bài thi R93 live 30 tác vụ × 2 nhà cung cấp và kiểm thử thực tế trên macOS/Linux chưa chạy).

## 2. Danh sách milestone đã hoàn tất (`M1`–`M12`)

| Milestone | Commit | Nội dung chính | Bằng chứng |
|---|---|---|---|
| M1 (`S1`) | `7d8eaa24` | Bổ sung cảm biến hình học `LAYOUT_SENSOR_JS` (`probeRectOverlap`, `probeCardClipping`, `probeLastRowReachable`) và thu baseline BEFORE | `S1_red.json`, `CERTIFIED_GREEN`, `CERTIFIED_PURPLE` |
| M2 (`S2`) | `de90ef08` | Cố định ma trận 9 trạng thái độ phủ & retest `B1` lỗi / `B2` đạt trong `tests/desktop/test_qc_design.py` | `4 passed`, `ruff` sạch, `CERTIFIED_PURPLE` |
| M3 (`S3`) | `1c295c2c` | Thêm 21 khóa từ vựng song ngữ EN/VI + kiểm thử đồng bộ placeholder/dấu/BOM trong `tests/desktop/test_qc_package.py` | `S3_red.json`, `9 passed`, `CERTIFIED_GREEN`, `CERTIFIED_PURPLE` |
| M4 (`S4`) | `c0408727` | Loại bỏ khẳng định giả “Bằng chứng đã xác minh” trên AC chưa liên kết, tách cột kết quả mong đợi và nguồn bằng chứng, gắn `buildLabel` | `S4` recertified RED, `CERTIFIED_GREEN`, `CERTIFIED_PURPLE` |
| M5 (`S5`) | `1f747326` | Ràng buộc phạm vi dự án/bản dựng và chặn phản hồi trễ trong modal tóm tắt & bảng báo cáo | `S5_red.json`, `CERTIFIED_GREEN`, `CERTIFIED_PURPLE` |
| M6 (`S6`) | `f1b815e1` | `refreshRelatedData` hẹp để bảo toàn bản nháp 7 bước & vị trí focus/caret khi lưu yêu cầu/bộ kiểm thử; đổi nút sang `addStep` | `S6` recertified RED, `CERTIFIED_GREEN`, `CERTIFIED_PURPLE` |
| M7 (`S7`) | `ae8a4adf` | Phân biệt dự án trùng tên (`#aaa1`/`#bbb2`), thay `confirm()` thô bằng hộp thoại modal, thêm `beforeunload` bảo vệ bản nháp thủ công | `S7_red.json`, `CERTIFIED_GREEN`, `CERTIFIED_PURPLE` |
| M8 (`S8`) | `345dd02d` | Chuẩn hóa biến `--border` (tương phản ≥ 3:1 sáng/tối), `--sp-1..6`, style `textarea` toàn cục, `:focus-visible` và `@media(prefers-contrast:more)` | `S8_red.json`, `CERTIFIED_GREEN`, `CERTIFIED_PURPLE` |
| M9 (`S9`) | `0faaa9fd` | Ràng buộc flex parent (`section>.info`, `.card.scroll`) và `th { z-index: 2 }` để cuộn tới dòng cuối trên bảng 0/1/18/100 hàng | `S9` recertified RED (`fp_bdf69372`), `CERTIFIED_GREEN`, `CERTIFIED_PURPLE` |
| M10 (`S10`) | `828891d6` | Cho thẻ kỹ năng tự giãn chiều cao theo nội dung (`0/1/52/60` thẻ), tách tiêu đề/mô tả/ID, thêm `#skillLimitHint` (giới hạn 4) và `#clearSkillSearch` | `S10_red.json` (`fp_5e61c29f`), `CERTIFIED_GREEN`, `CERTIFIED_PURPLE` |
| M10 (vá trực quan) | `9a14fe62` | Sửa lỗi render text node `"null"` do `b.append(..., null)` trên thẻ kỹ năng tiếng Anh, thêm kiểm tra `nodeType === 3 && nodeValue.trim() === "null"` | `UI_AFTER3_RC=0`, ảnh `skills-en-light-1150x776.png` sạch |
| M11 (`S11`) | `ad0cbd1b` | Đổi nhãn `#qcFinishAttemptBtn` sang `finishAttempt`, tách `.controlsSecondary`/`.controlsPrimary` trong `.controlsSplit`, dời `#notice` lên `top: 72px` (`62px` màn thấp) | `S11_red.json` (`fp_bed5bce5`), `CERTIFIED_GREEN`, `CERTIFIED_PURPLE` |
| M12 (`S12`) | `b9b82054` | Thanh kéo chia cột ARIA đầy đủ (`role="separator"`, kéo chuột, hủy `Escape`, phím `Arrow`/`Home`/`End`/`Enter`), thu gọn một cột ở `≤ 640px` kèm `#qcBackToList` & khôi phục focus | `S12_red.json` (`fp_5625d4d3`), `CERTIFIED_GREEN`, `CERTIFIED_PURPLE` |

## 3. So sánh BEFORE vs AFTER (`.synapse/runtime/studio-ux-v2/phase-a/8b4ff0fc/`)

| Chỉ số | BEFORE (`8b4ff0fc`) | AFTER (`9a14fe62`) |
|---|---|---|
| `skillsClipped` (VI tối, `840×610`) | `52 / 52` | **`0 / 52`** |
| `skillsClippedEnLight` (EN sáng, `1150×776`) | `52 / 52` | **`0 / 52`** (không còn text node `"null"`) |
| `reqsLastRow` (`840×610`, 18 dòng) | `reachable: false` (`rowBottom: 1048px`) | **`reachable: true`** (`rowBottom: 569px`) |
| `coverageLastRow` (`840×610`, 18 dòng) | `reachable: false` (`rowBottom: 1154px`) | **`reachable: true`** (`rowBottom: 569px`) |
| `ac01RowText` (AC-01 chưa liên kết) | `AC-01\tuntested\t—\tBằng chứng đã xác minh` | **`AC-01\tChưa liên kết / chưa kiểm thử\t—\tChưa có ca liên kết\tChưa có ca liên kết`** |
| `runsControlOverlaps` (`840×610`) | `0` | **`0`** |
| `splitLeftPx` mặc định | `320` (cứng, không kéo được) | `320` (kéo chuột/bàn phím/hủy/đặt lại/`≤ 640px` một cột) |

## 4. Kết quả kiểm thử hồi quy & build Windows Release

- `node desktop/ui-contract.mjs`: **PASS** (`p95=6.7ms`, `max=8.1ms`, `externalRequests=0`).
- `pytest -q tests/desktop tests/computer_use`: **`310 passed, 3 errors`** (3 lỗi setup có sẵn tại `tests/computer_use/test_browser_parity.py`, ngoài phạm vi).
- `python tools/lint/infer_linter.py`: **PASS** `49/49 (100.0%)`.
- `ruff check tests/desktop/test_qc_design.py tests/desktop/test_qc_package.py`: **PASS**.
- `python tools/core/verify_all.py --mode hub --tier impact`: `5 PASS`, `1 HEURISTIC (92.12%)`, `1 SKIPPED`, `4 FAIL` (đúng 4 lỗi có sẵn ngoài phạm vi: quét `.venv/` ở Gate 1/2/6 và `tools_schema.min.json` `tokens=370` ở Gate 11).
- `cargo test --release`: **`8 passed; 0 failed`**.
- **Đóng gói NSIS Windows Release (`desktop/package.py --bundles nsis`):** **PASS** (`PACKAGE_NSIS_RC=0`).
  - `--verify-engine`: **`0`** (`commit: 9a14fe62ee952671f890d4dc21895e1c65212107`, `source_delta: e3b0c442...`)
  - `--smoke-worker`: **`0`** (`checklist_ok: true`, `xlsx_cases: 1`, `retest: {B1: "0/1", B2: "1/1"}`, `valid_rows: 100`, `elapsed_ms: 5660`)
  - `studio-uia.exe` stdin `{}`: **`0`**
  - Authenticode: **`NotSigned`** (chưa ký phát hành thương mại)
  - SHA-256:
    - `Studio/synapse-qa.exe`: `29c7ec06453b6e6058c90449fce6ece2b656638099ca70eabf6e07b7a03bf937`
    - `Studio/engine/qa-engine.exe`: `21f1b3f4fad877227812e6ad72707d2a8886842942a7d63cad55c72b760d5c21`
    - `Studio/engine/_internal/studio-uia.exe`: `1b331bb0688ed3283d29978ea1c3f58447721f93e140a64fef38f7192d1233fb`
    - `Synapse Studio_0.1.0_x64-setup.exe`: `316c1808783428aca8f103cada80ac103d4291af46a1cd7ed05d7c8e4a928c82`
    - `Studio/engine/bundle-identity.json`: `3d256f3586153ac30cd8710e0e0de44ddd4365dc03d9e3eaab18a3573a81cf30`

## 5. Vấn đề tồn đọng & bàn giao cho Hub `v9.4.0` (`H15`) / Studio Phase B

1. Nhãn cũ trên biểu mẫu sửa ca kiểm thử (`desktop/ui/cases.js`): `Tên nguồn` và `P0 Cốt lõi` (đã có khóa `caseName` và `priorityLabel` từ M3, chuyển sang dọn trong Phase B để giữ chặt Write Set).
2. Khung rỗng `Latest test results` ở Dashboard giữ nguyên chiều cao như bản BEFORE (ngoài phạm vi Phase A, chuyển sang Phase B).
3. Lỗi có sẵn ngoài phạm vi: `tests/computer_use/test_browser_parity.py` (3 lỗi setup), `verify_all.py` quét `.venv/` (Gate 1/2/6) và `tools_schema.min.json` (Gate 11).
4. Kiểm thử live cross-OS (macOS/Linux) và bài thi R93 live 30 tác vụ × 2 nhà cung cấp chưa chạy (`R92`/`R93` giữ `HOLD`).
5. **Chủ sở hữu tiếp theo:** **Hub `v9.4.0` (`H15`)** — giữ nguyên nhánh `feat/studio-ux-v2-phase-a` và biên bản này chưa commit cho đến khi được yêu cầu review/merge.
6. **Ghi chú:** Bản build dùng thử chạy với hồ sơ cô lập `Trial-Studio-A`, không chạm vào dữ liệu người dùng thật.
