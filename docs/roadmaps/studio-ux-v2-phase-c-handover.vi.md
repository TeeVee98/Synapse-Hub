<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved. -->
<!-- SPDX-License-Identifier: MIT -->

# Bàn giao Studio UX Overhaul v2.0 — Phase C & Dọn dẹp Hub Gate 10

> **Nhánh thực hiện:** `feat/studio-ux-v2-phase-c` (khởi nguồn từ `main` tại `ec4ef65c`)  
> **Trạng thái nghiệm thu:** Đang hoàn tất merge `--no-ff` vào `main` (chưa push lên `origin/main` và chưa xoá branch/worktree).

---

## 1. Phạm vi đã hoàn thành

### Ưu tiên 1 — 12 bản vá UX / UI / i18n trên Synapse Studio
1. **Regression & Retest (`runs.js`, `app.css`):** Bọc `#qcRegressionPaths` trong `.blockField` (hết chèn chữ `"Ca kiểm thử"`), bỏ các nút `.primary` cạnh tranh trên bộ chọn phạm vi (dùng `.scopeChoiceBtn[aria-checked="true"]`), bản địa hoá lý do (`Smoke, Impacted`, `Selected`, `Full`) và nhãn `Digest:`.
2. **Tiêu đề bảng Requirements & Coverage (`cases.js`, `en.js`, `strings.vi.md`):** Chuẩn hoá cột `Requirement ID`, `Version`, `Source` thay cho mã nội bộ viết thường (`code`, `attempt`, `version`).
3. **Import Preview Modal (`cases.js`, `app.css`):** Đưa banner Conflict/Error lên đầu modal, xếp 8 trường ánh xạ cột thành lưới 2 cột `.mapGrid`, hiển thị đúng nhãn `Preconditions`.
4. **Checklist Modal (`cases.js`):** Đổi tiêu đề thành `25-Field Validation Checklist`, hiển thị dạng thẻ `.checklistCard` theo từng loại trường (giữ chip `Deterministic Hub tool` để bảo toàn hợp đồng `qcPage`).
5. **Loại bỏ token nội bộ rò rỉ (`studio.js`, `runs.js`, `app.js`):** Bản địa hoá `missing_case`, `requirement_conflict`, `source=manual/vault/performance`, `origin=manual`, và thay `p_shop` bằng tên dự án (chỉ thêm hậu tố `#<5 ký tự cuối>` khi trùng tên để bảo toàn `m20Page`).
6. **Business Review (`studio.js`, `app.css`):** Mở rộng độ rộng input, chuẩn hoá cỡ chữ `.decisionText`, và truyền dự phòng `project?.name` vào `renderBusinessReviewPanel` / `refreshBusinessReview` để tránh hiển thị mã thô `p_9911` trước khi danh sách project đồng bộ.
7. **Giới hạn phạm vi `#qcContextStrip` (`app.js`):** Chỉ hiển thị thanh ngữ cảnh ở các tab QA thủ công (`cases`, `runs`, `reports`), ẩn hoàn toàn trên `#results`.
8. **Computer Use Recorded Steps (`studio.js`, `app.css`):** Đóng khung các bước ghi hình trong `.card.recordCard` với nút hành động độ rộng tự nhiên.
9. **Manual Runs & Bug Draft Modal (`runs.js`):** Tách rõ nhãn `Saved bug drafts` và `Create bug draft`, thay `origin=manual` bằng nhãn thân thiện và căn phải Copy/Close.
10. **Tinh gọn Dashboard (`studio.js`, `app.css`, `index.html`):** Giữ duy nhất **1** nút `.primary` (`dashPrimaries: 1`), bỏ thẻ `queueResumeRun` trùng lặp, thu gọn `Latest test results` khi trống, gom các thẻ quản trị nâng cao (`#qcGuidedCycleCard`, `#qcSyncControlCard`, `#qcNetworkDecisionCard`, `#qcBusinessReview`) vào `<details id="qcAdvancedGovernance" open>`, và chuyển nút hướng dẫn ngoại tuyến (`#qcOfflineHelpBtn`) lên `<header>` với popover nổi `.offlineHelpStrip`.
11. **Bộ lọc trực tiếp (`cases.js`, `app.js`, `studio.js`):** Thêm `#qcCaseSearch` + `#qcCaseStatusFilter` ở Cases, `#resultsSearch` (`min-width: 220px`) + `#resultsFailOnly` ở Results, và thanh lọc `Core | All | Manual | Web E2E | API | Perf & Security` ở Skills (giữ mặc định `All` để `s10Page` đếm đủ 52 kỹ năng; bỏ nút `All` trùng lặp, click lại category để bỏ lọc).
12. **Settings (`app.js`):** Đổi nhãn nút lưu thành `saveStorageLimit` và hiển thị trạng thái trực tiếp cạnh Pause/Resume.

### Ưu tiên 2 — Gộp sidebar 12 → 10 tab & chống cắt khung ở `1280×800`
- Gộp `sources` vào `projects` (`#qcProjectsSubLocal` / `#qcProjectsSubSources`).
- Gộp `performance` vào `reports` (`#qcReportsSubSummary` / `#qcReportsSubPerf`), đặt `#qcReportsBar` **bên dưới** `.subnav`.
- Xoá 5 nút nhảy tab thừa trong `#qcReportsBar`.
- Giữ alias tương thích ngược `switchTab("sources")` và `switchTab("performance")`.
- Tinh chỉnh khoảng cách dọc sidebar trong `desktop/ui/suite.css` (`nav` gap `2px`, `nav button` `height: 35px; min-height: 34px`, `nav .group` padding `9px 10px 2px`), kết quả kiểm chứng Chrome thực tế tại `1280×800`: `navScrollHeight: 583 / navClientHeight: 583` (`navClipped: false`).

### Ưu tiên 3 — Dọn dẹp Gate 10 & Khuyến nghị deprecate Hub
- Xác nhận `git ls-files reports/perf` rỗng và dọn 3 tệp untracked cũ (`k6_summary.json`, `perf_metadata.json`, `perf_results.jtl` từ commit `3aac2090`) trên `main` để Gate 10 chuyển từ `FAIL` sang `SKIPPED` sạch sẽ.
- **Khuyến nghị deprecate (KHÔNG xoá theo Rule 9):** `tools/dashboard/serve_dashboard.py` (1,882 dòng) và `tools/contrib/dashboard_html_renderer.py` (1,989 dòng) vẫn còn 10 caller trực tiếp (gồm `ui_server.py`, `qa_routes.py`, `check_version_sync.py`, và 5 pytest suite đang chạy). Cần kế hoạch di dời/deprecation riêng kèm xác nhận của người dùng trước khi gỡ bỏ.

---

## 2. Bằng chứng xác minh (trước → sau)

- **Kiểm tra cú pháp & locale parity:**
  - `node --check desktop/ui/app.js desktop/ui/studio.js desktop/ui/cases.js desktop/ui/runs.js desktop/ui/en.js desktop/ui-contract.mjs`: PASS.
  - `python3 -m pytest -q tests/desktop/test_qc_package.py -k "locale or parity or vi_js or placeholder or phase_b"`: **3 passed in 0.04s** (đồng bộ EN/VI đầy đủ, bao gồm `version`).
- **Hợp đồng UI (`node desktop/ui-contract.mjs`):** EXIT 0 — `tabSwitchStyleAndLayoutMs: p95=4ms, max=8.1ms`, `layout: 840x610`, `externalRequests: 0`, xác minh 10 tab, không cắt sidebar ở `1280×800`, `.mapGrid`, `.checklistCard`, `#qcCaseSearch`, không trùng nút `All` ở Skills.
- **Ảnh chụp Chrome AFTER (`1280×800`):** Lưu tại `scratch/live-audit-after-phase-c/` (`01-dashboard`, `d1-dashboard-bottom`, `m9-offline-help`, `02-cases`, `m2-import-preview`, `m3-checklist`, `d2-requirements`, `03-coverage`, `05-runs-manual`, `m6-bug-draft`, `06-runs-regression`, `07-results`, `10-reports`, `14-reports-perf`, `12-projects`, `13-projects-sources`, `11-skills`, `d3-computer-recorded`).
  - `metrics.json`: `tabCount: 10`, `navClipped: false`, `dashPrimaries: 1`, `overflowX: false`, `hasRawTokensOnDash: false`, `ctxHiddenOnResults: true`, `errors: []`.
- **Các lỗi thực tế phát hiện & vá ngay trong vòng rà soát ảnh Chrome:**
  1. `offlineHelpStrip` rơi xuống dòng lưới phụ dưới sidebar → chuyển thành popover cố định `position: fixed; top: 64px; right: 24px`.
  2. `#qcReportsBar` hiển thị phía trên `.subnav` → chèn sau `.subnav`.
  3. Nhãn `preconditions` và `version` viết thường → ánh xạ `preconditions` và bổ sung khóa `version` / `Phiên bản`.
  4. Trùng hai nút `All` ở thanh lọc Skills → chỉ giữ `All` ở nhóm phạm vi và chuyển các nút thể loại thành toggle kèm vạch ngăn `.skillFilterSep`.
  5. Mã thô `p_9911 · B1` xuất hiện trên thẻ `Business review` → truyền dự phòng `project?.name`.
  6. Placeholder `#resultsSearch` bị cắt ngắn → đặt `min-width: 220px`.

---

## 3. Khai báo trung thực `HOLD` & `NOT_RUN`

- **`R99 = HOLD`** và **`R100 = HOLD`**: Giữ nguyên trạng thái cho đến khi có dữ liệu thực địa/quyết định phát hành riêng.
- **`NOT_RUN` trên macOS:**
  - `cargo test` (môi trường thiếu `cargo`/`rustc`).
  - Windows Release NSIS `.exe` installer build.
  - Các Python desktop test phụ thuộc thư viện `cryptography` (chưa cài trên interpreter hệ thống).
