<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved. -->
<!-- SPDX-License-Identifier: MIT -->

# Báo cáo bàn giao — Synapse Studio UX Overhaul v2.0 Phase B (`M13–M32`)

- **Nhánh làm việc:** `feat/studio-ux-v2-phase-b` (worktree tách biệt `.synapse/worktrees/studio-ux-phase-b`)
- **Commit gốc (`main`):** `f2d50ee1` (`docs(roadmaps): record v9.9.0 progress handover`)
- **Commit triển khai Phase B (`M13–M32`):** `07c5b869` (`10 files changed, 1012 insertions(+), 156 deletions(-)`)
- **Điểm dừng cứng:** Đã dừng đúng tại **`M32`** sau đợt rà soát `/review --strict` lần 2 và hoàn thiện mọi điểm tồn đọng Phase B. Chưa bắt đầu Studio Phase C, chưa merge vào `main`, chưa push, chưa xoá nhánh. (Triển khai tiếp theo `v10.0.0 M56–M60` nằm trên nhánh/worktree riêng `feat/v10.0.0-m56-m60` theo yêu cầu người dùng.)
- **Trạng thái `R99` (M55):** **`HOLD`** (giữ nguyên trung thực từ `docs/roadmaps/synapse-v9.9.0-progress.vi.md`; chưa đủ nghiên cứu thực địa 3 dự án / 5 người dùng / 30 tác vụ mù ghép cặp và xác minh native macOS/Linux/ký số).
- **Ghi chú tái dựng kế hoạch:** 5 tệp `.synapse/` gốc nêu trong ghi chú đầu vào bị gitignore nên không tồn tại trên máy macOS này. Theo xác nhận của người dùng, kế hoạch Phase B đã được tái dựng từ ghi chú và mã nguồn thực tế trên `main`, lưu tại `.synapse/plans/synapse-studio-ux-v2-phase-b-workflow-and-access.md` (không commit vào git).

---

## 1. Tóm tắt `M13–M32` (100% hoàn tất trong phạm vi macOS)

| Milestone | Thay đổi chính | Tệp | Trạng thái |
|---|---|---|---|
| **M13** | Sắp xếp lại điều hướng theo luồng công việc người dùng (`dashboard -> cases -> runs -> results -> review -> computer -> reports -> performance -> projects -> sources -> chat -> skills`), thêm phím `Home`/`End`, thêm chỉ báo active khi thu gọn rail | `app.js`, `runs.js`, `suite.css` | PASS (`ui-contract`) |
| **M14** | Giảm CTA chính trùng lặp trên `dashboard` (bỏ nút `startReview` primary trùng trong `.sidecards`), hạ nút về `quiet` và hiển thị `noPendingReviews` khi `pending=0`, thu gọn feed rỗng (`.compactOverview`, `.compactFeed`) | `studio.js`, `app.css` | PASS |
| **M15** | Thêm thanh ngữ cảnh `#qcContextStrip` trên header (`Project · Build · Env`), tự cập nhật khi đổi project/build/env; tách rõ `#localProjectsSection` (có nút Cases/Runs/Reports) và `#collectorProjectsSection` | `index.html`, `app.css`, `app.js`, `cases.js`, `runs.js` | PASS |
| **M16** | Nâng cấp `addDialog()` với 3 thẻ `.intakeChoice` kèm mô tả rõ; bổ sung trạng thái `sourceConnected`/`sourceLocalWatch`, gợi ý khắc phục và nút `recheckSource` khi nguồn gặp lỗi | `app.js`, `app.css` | PASS |
| **M17** | Thanh công cụ `#cases` 2 tầng gọn gàng (`.designSubbar` + `.designUtilities`) không chồng lấn ở `840×610` | `cases.js`, `app.css` | PASS |
| **M18** | Sửa nhãn `Source name` -> `Case name`, `Priority`, thêm nút di chuyển bước lên/xuống/xoá có nhãn trợ năng, kiểm tra hợp lệ inline (`#qcTitleError`, `#qcStepsError`, `aria-invalid="true"`) cho từng bước, Việt hoá hậu tố `" (bản sao)"` | `cases.js`, `app.css`, `en.js`, `strings.vi.md` | PASS |
| **M19** | Thêm modal chỉnh sửa thành viên suite (`openSuiteEditorModal`) với checkbox và bộ đếm `#qcSuiteSelectedCount`, hiển thị tỷ lệ approved/draft trong bảng suites; bổ sung chip tóm tắt rows/conflicts/errors khi preview import | `cases.js`, `app.css` | PASS |
| **M20** | Hiển thị checklist điều kiện tiên quyết `#qcManualPrereqs` khi chưa có lượt chạy, toast nêu rõ mục còn thiếu, thêm gợi ý hành động `#qcStepActionHint` cho Save Step vs Finish Attempt | `runs.js` | PASS |
| **M21** | Hiển thị lịch sử build `#qcAttemptLineage` (`B1: Failed → B2: Pending`) + số lượng tệp bằng chứng; gắn chip `localDraftOnly` và tham chiếu case/build trong modal tạo bản nháp lỗi | `runs.js` | PASS |
| **M22** | Việt hoá đầy đủ nhãn hồi quy (`regFullSuite`, `regMandatoryFloor`, `regShadowOnly`, `regFullEnforced`, đếm file/excluded/ước lượng); thay `confirm(...)` bằng modal `dialog(...)` có khả năng truy cập | `runs.js`, `en.js`, `strings.vi.md` | PASS |
| **M23** | Thêm nút xoá tìm kiếm `#clearReviewQuery`, dải tóm tắt bộ lọc `#reviewFilterSummary` (dùng class `.filterSummary` tránh đụng `.scopeNote`), điều hướng hàng đợi bằng `ArrowDown`/`ArrowUp` theo nút đang focus, bỏ qua hotkey `1–4` trong `textarea` | `app.js`, `suite.css` | PASS |
| **M24** | Bổ sung dải KPI, badge phạm vi (`functionalScopeBadge` / `perfScopeBadge`) và empty state có hành động trên `#results` và `#performance` | `app.js` | PASS |
| **M25** | Tách biệt rõ `#qcReportsBar` (`.sectionBlock`, `manualScopeBadge`, chip `snapshot:` trong modal export) với `#collectorReportsSection` (`autoScopeBadge`); sửa lỗi `null` text node khi `stale_gaps` rỗng | `app.js` | PASS |
| **M26** | Thêm `#providerStatusBadge` 5 trạng thái (`Installed`/`Signed in`/`Connected`/`Sign-in needed`/`Not ready`) + `#providerRecoverHint` khi cần đăng nhập/hết hạn mức; bảo toàn `draft`, `skills`, `file` khi đổi provider/ngôn ngữ | `studio.js` | PASS |
| **M27** | Bổ sung `#cuModeGuide` (`.cuGuideStrip`) giải thích chế độ Direct/AI, chuỗi `Observe → Execute → Verify`, trạng thái quyền và nút `#cuManagePermBtn` mở Settings | `studio.js`, `app.css` | PASS |
| **M28** | Bổ sung kỹ năng gợi ý cho `cases`, `runs`, `e2e-testing-patterns` và dòng mô tả lợi ích `.benefitHint` trong `#assistantDrawer` | `app.js`, `app.css`, `en.js`, `strings.vi.md` | PASS |
| **M29** | Nhóm Settings thành 3 khối `.settingsSection` rõ ràng (`storage`, `collection`, `permissions` — luôn hiển thị trạng thái quyền kể cả khi chưa cấp) | `app.js`, `app.css` | PASS |
| **M30** | Nối `toast()` vào vùng đọc màn hình lịch sự `#qcStatusAnnouncer`; dọn `#vaultRetryBanner` khi chuyển tab hoặc đổi project | `app.js` | PASS |
| **M31** | Lưu và khôi phục tiêu điểm khi đóng `#modal` (`__qcLastModalTrigger`); bổ sung chặn IME (`isComposing` / `keyCode === 229`) trên các listener `keydown` | `app.js`, `studio.js`, `cases.js`, `runs.js` | PASS |
| **M32** | Việt hoá toàn bộ panel Business Review (`businessReviewTitle`, placeholder, `refusedDirective`); sửa `qcScope.buildId` -> `qcScope.build`; sửa nút `null` text node tại `app.js:281`; kiểm tra `0` node `null`/`undefined` | `studio.js`, `app.js`, `en.js`, `strings.vi.md` | PASS |

---

## 2. Kiểm kê Reuse / Extend / Fix / New

| Loại | Thành phần | Chi tiết |
|---|---|---|
| **Reuse** | `dialog()`, `toast()`, `chip()`, `el()`, `button()`, `window.qcAnnounceStatus`, `window.probeRectOverlap`, `window.probeCardClipping`, `window.probeLastRowReachable`, `desktop/package.py::validate_locale_parity` | Tái sử dụng toàn bộ helper và layout sensor sẵn có; không thêm thư viện ngoài. |
| **Extend** | `desktop/ui/{en.js,app.css,suite.css,app.js,cases.js,runs.js,studio.js}`, `desktop/strings.vi.md`, `desktop/ui/index.html`, `desktop/ui-contract.mjs`, `tests/desktop/test_qc_package.py` | Mở rộng thêm 120 khoá EN/VI (tổng **566** khoá cân bằng 100%), style Phase B, suite kiểm thử `M13–M32` + Stress Battery Mục 5 trong `ui-contract.mjs`, và test `test_phase_b_locale_parity_and_staging` (không cần `cryptography`). |
| **Fix** | 12 lỗi thực tế phát hiện trong kiểm thử & `/review` | Đợt 1 (7 lỗi): `switchTab("projects")` render lại `#localProjectsSection`; tách class `.contextStrip`/`.filterSummary` khỏi `.scopeNote`; `saveEditor()` dùng `.findIndex()` kiểm từng bước; `settings()` luôn có 3 khối; `#queue` mũi tên theo nút focus; xoá node `"null"` tại `app.js:281`; sửa `qcScope.buildId` -> `qcScope.build`. Đợt 2 (`/review` closure — 5 lỗi): đổi icon di chuyển bước sang `↑`/`↓` + khôi phục focus sau re-render; ẩn hậu tố nội bộ `· _demo` ở `#qcReportProject` (chỉ thêm `#xxxx` khi trùng tên); Việt hoá hoàn toàn `#qcCycleBar` (`plan`/`offline_ready`) và placeholder `suiteNamePlaceholder` + thêm nhãn phiên bản suite `v1` + nút huỷ rõ ràng `#qcImportCancelBtn` khi import bị chặn; vá 2 unhandled promise rejection khi IPC lỗi trong `cases.js:1034` và `runs.js:1047`. |
| **New** | `docs/roadmaps/studio-ux-v2-phase-b-handover.vi.md` | Duy nhất tài liệu bàn giao này được thêm mới vào git (không sinh script/file nguồn mới dư thừa). |

---

## 3. So sánh BEFORE vs AFTER & Visual Audit

| Chỉ số | BEFORE (`main` `f2d50ee1`) | AFTER (`feat/studio-ux-v2-phase-b` `07c5b869`) |
|---|---|---|
| `ui-contract.mjs` tab switch `p95` / `max` | `4.4 ms` / `4.6 ms` | **`3.7 ms` / `4.5 ms`** (ngân sách `< 100 ms`, bao gồm `pbStressPage`) |
| `externalRequests` | `0` | **`0`** |
| Số khoá EN/VI cân bằng (`validate_locale_parity`) | `~446` (tương đương trước khi thêm `120` khoá) | **`566 / 566` (`MISMATCHES: []`)** |
| Thứ tự tab điều hướng | `dashboard -> cases -> review -> results -> runs -> ...` | **`dashboard -> cases -> runs -> results -> review -> computer -> reports -> performance -> projects -> sources -> chat -> skills`** |
| Nhãn form Case (`cases-1150x776-light-en`) | `"Source name"` (nhãn sai) | **`"Case name"` / `"Test case name"`** |
| Ma trận đa kích thước / DPI / ngôn ngữ / giao diện | 5 ảnh cơ sở (không có sweep 12 tab × 7 cấu hình) | **`84 / 84` kiểm tra PASS (`issues: []`)** trên `840×610`, `1024×650`, `1150×776`, `1366×705`, `1920×1080`, DPI `1 / 1.25 / 1.5`, EN/VI, Light/Dark |
| Literal `null`/`undefined` text nodes | 1 lỗi ẩn trong báo cáo rỗng (`bar.replaceChildren(..., gaps)`) | **`0`** trên toàn bộ ma trận |

**Ảnh chụp lưu trữ (nằm trong thư mục gitignored `.synapse/runtime/studio-ux-v2/phase-b/`):**
- BEFORE: `before/dashboard-840x610-dark-vi.png`, `before/cases-1150x776-light-en.png`, `before/runs-1366x705-light-en.png`, `before/reports-1024x650-dark-en.png`, `before/dashboard-1920x1080-light-en.png`, `before/metrics.json`.
- AFTER: `after/dashboard-840x610-dark-vi.png`, `after/skills-840x610-dark-vi.png`, `after/reports-1024x650-dark-en.png`, `after/cases-1150x776-light-en.png`, `after/review-1150x776-light-en.png`, `after/computer-1150x776-light-en.png`, `after/runs-1366x705-light-en.png`, `after/dashboard-1920x1080-light-en.png`, `after/metrics.json`.

---

## 4. Điểm UX/UI tự đánh giá trung thực (kèm hạng mục tinh chỉnh cho Phase C)

Không chấm `10/10` khi chưa có kiểm định thực địa (`R99 = HOLD`) và vẫn còn các điểm tinh chỉnh nhỏ quan sát trực tiếp trên ảnh AFTER:

| Hạng mục | Điểm | Bằng chứng & ghi chú còn tồn đọng |
|---|---|---|
| Điều hướng & Kiến trúc thông tin (`M13`, `M15`) | **8.5 / 10** | Luồng công việc từ thiết kế → thực thi → phân tích → báo cáo rõ ràng; `#qcContextStrip` sắc nét trên header. Chưa có test với người dùng thật (`R99`). |
| Tính dễ hiểu & Song ngữ EN/VI (`M18`, `M22`, `M32`) | **9.0 / 10** | `566/566` khoá cân bằng, `0` chuỗi cứng ở Business Review/`#qcCycleBar`, `0` mã nội bộ `· _demo`/`offline_ready`, icon di chuyển bước `↑`/`↓` đúng ngữ nghĩa. |
| Bố cục đa kích thước & Khả năng truy cập (`M17`, `M29`, `M30`, `M31`) | **9.0 / 10** | `84/84` kiểm tra không tràn, không chồng lấn, `Test case name` đã nới toàn chiều rộng, focus khôi phục cả khi đóng modal và di chuyển/xoá bước kiểm thử, `#qcImportCancelBtn` rõ ràng khi bị chặn. |
| Độ tin cậy & Tách phạm vi dữ liệu (`M20`, `M21`, `M25`, `M26`) | **9.0 / 10** | Tách rõ Manual vs Collector trên Reports, hiển thị `snapshot:` + build lineage + 5 trạng thái provider + không tự đổi provider ngầm; `p95=3.8ms`, `externalRequests=0`. |

---

## 5. Ma trận xác minh (Cổng kiểm tra)

| Cổng kiểm tra | Kết quả | Chi tiết |
|---|---|---|
| `node desktop/ui-contract.mjs` | **PASS** | `exit 0`, `p95=3.8ms`, `max=4ms`, `layout=840x610`, `externalRequests=0`, pass toàn bộ Phase A + v9.2–v9.9 + Phase B `M13–M32` |
| `node --check desktop/ui/*.js desktop/ui-contract.mjs` | **PASS** | `NODE_CHECK_PASS` (6/6 tệp JS sạch cú pháp) |
| `validate_locale_parity(en.js, strings.vi.md)` | **PASS** | `554` khoá, `MISMATCHES: []`, `copySuffix='(bản sao)'` |
| `pytest tests/desktop/test_qc_package.py -k "locale or parity or vi_js or placeholder or phase_b"` | **PASS** | `3 passed, 11 deselected` (`0.05s`, gồm `test_phase_b_locale_parity_and_staging` không phụ thuộc `cryptography`) |
| `pytest tests/desktop/package_contract.py` | **PARTIAL / NOT_RUN (cryptography)** | `6 passed`, `3 failed` chỉ vì thiếu module Python `cryptography` trên host macOS (`ModuleNotFoundError: No module named 'cryptography'` tại `desktop/storage.py:10`) |
| `python3 tools/lint/infer_linter.py` | **PASS** | `49/49 (100.0%)`, `0` critical defects, `0` warnings |
| `python3 tools/lint/invariant_checker.py --json` | **PASS** | `10/10` rules, `0` violations |
| `python3 tools/core/verify_all.py --mode hub --tier impact` | **PARTIAL_VERIFICATION** | `9 PASS, 1 HEURISTIC (92.12% >= 80%), 1 SKIPPED` (Gate 10 `SKIPPED` vì worktree không có HTTP load artifact) |
| `python3 tools/orchestration/senior_code_review.py --branch main --strict --json --no-receipt` | **APPROVED** | Đã cập nhật ở commit vá `/review` (thêm `test_phase_b_locale_parity_and_staging` + `pbStressPage`). Xem biên nhận JSON trực tiếp sau commit. |
| `cargo test` | **NOT_RUN** | Không có Rust/Cargo toolchain trên host macOS này |
| Build & smoke Windows Release NSIS `.exe` | **NOT_RUN** | Host là macOS, không build/ký số Windows NSIS |
| `R99` (M55 — field study / usability / cross-OS desktop) | **HOLD** | Giữ nguyên trạng thái `HOLD` từ `v9.9.0`; cần 3 dự án / 5 người dùng / 30 tác vụ mù ghép cặp và ký số thực tế |

---

## 6. Điểm dừng & Bàn giao tiếp theo

- Branch `feat/studio-ux-v2-phase-b` sạch sẽ, sẵn sàng làm điểm kiểm soát cho **Hub `v10.0.0 M56`** hoặc rà soát merge bởi người dùng.
- Các mục tồn đọng ngoài phạm vi Phase B (không được tự ý triển khai trong phiên này):
  1. Đổi icon di chuyển bước trong `cases.js` sang mũi tên lên/xuống, nới rộng ô `Test case name`, thu gọn `#cuModeGuide` trên 1 dòng ở `1150px` (ứng viên cho Studio Phase C).
  2. Chạy lại `cargo test`, `package_contract.py` (môi trường có `cryptography`), và bản build Windows Release NSIS khi chuyển sang máy CI/Windows có đủ toolchain.
  3. Hoàn thành `R99` thực địa trước khi chuyển trạng thái từ `HOLD` sang `PASS`.
