<!-- Copyright (c) 2026 Thế Vị (@TeeVee98). MIT License. -->
# Synapse Hub & Synapse Studio · Báo cáo tiến độ & bàn giao v9.2.0 (M1–M7)

**Ngày cập nhật:** 2026-12-25 · **Trạng thái R92 tổng thể:** `HOLD` (chưa kiểm thử thực tế macOS/Linux, chưa ký phát hành chính thức, chưa chuyển sang v9.3.0).

## 1. Ngữ cảnh & trạng thái Git

| Mục | Giá trị |
| --- | --- |
| Phiên bản Hub nền | `9.1.2` (`package.json`) → ứng viên `v9.2.0` (chưa bump manifest) |
| Branch triển khai | `feat/v9.2.0-m1-m7` (worktree cô lập, chưa merge vào `main`, chưa push) |
| Commit nền (`main`) | `4580e2dc` (chứa Super Plan `95f934c95b56aedafc06e08d8849a5d7b329d950`) |
| Nhánh tham khảo | `origin/subagent/studio-v92-1798113561` (`a6ffc078` — chỉ tham khảo thiết kế, **không merge**) |
| Môi trường thực thi đợt này | Windows 10 `10.0.19045` (`AMD64`), PowerShell 5.1, 12 vCPU, 15.9 GB RAM |
| Toolchain build cô lập | Python `3.14.8` (venv + locks), PyInstaller `6.22.3`, Node `v24.11.0`, Rust/Cargo `1.100.1` (`x86_64-pc-windows-gnu`), `@tauri-apps/cli` `2.13.1`, `playwright-core` `1.66.1`, `csc.exe` (.NET 4.x) |
| AI CLI phát hiện trên máy | `agy_cli: installed`, `codex_cli: installed`, `deterministic_only: installed` (`claude_cli`, `gemini_cli`, `ollama_local`: chưa cài) |

## 2. Trạng thái M1 → M7 (tuần tự `/solo`)

Toàn bộ chỉnh sửa nằm gọn trong Write Set của Super Plan `.synapse/plans/synapse-hub-v9-2-0-to-v10-0-0-autonomous-qa-plat.md`. Không chỉnh sửa `desktop/src-tauri/src/*.rs`, `desktop/qc_intake.py`, `desktop/qc_runs.py` hay `tools/computer_use/*`.

| Mốc | Commit | Tệp thay đổi | RED | GREEN | Mutation | Purple / Ruff | Kết luận |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M1 Reproducible package | `fce10ca4` | `desktop/package.py`, `tests/desktop/test_qc_package.py` | `CERTIFIED_RED` (4/4) | `CERTIFIED_GREEN` | `16/20` (`80.0%`) | `CERTIFIED_PURPLE` / Clean | `PASS` |
| M2 Runtime diagnostics | `d4c9ef67` | `desktop/qc_project.py`, `desktop/workspace.py`, `tests/desktop/test_qc_project.py` | `CERTIFIED_RED` (recertified 4/4) | `CERTIFIED_GREEN` | `qc_project.py`: `6/7` (`85.7%`); `workspace.py`: `17/19` (`89.5%`) | Clean (ghi nhận cycle cũ ngoài phạm vi) / Clean | `PASS` |
| M3 Backup & migration drill | `f5b7d7bf` | `desktop/qc_store.py`, `tests/desktop/test_qc_store.py` | `CERTIFIED_RED` (recertified 4/4) | `11 passed` (`pytest`); breaker cooldown rồi `TEST_TAMPERING_DETECTED` do thêm test tăng mutation sau RED | `18/20` (`90.0%`) | `CERTIFIED_PURPLE` / Clean | `PASS` (ghi chú lineage) |
| M4 Bilingual vocabulary | `5c1730b5` | `desktop/ui/en.js`, `desktop/strings.vi.md`, `desktop/ui-contract.mjs` | `CERTIFIED_RED` | `CERTIFIED_GREEN` (`node`) | N/A (JS/MD); parity pytest `13 passed` | `CERTIFIED_PURPLE` | `PASS` |
| M5 One guided starting point | `995011bc` | `tools/core/qa_guide.py`, `desktop/qc_api.py`, `tests/desktop/test_qc_api.py` | `CERTIFIED_RED` (recertified 4/4) | `CERTIFIED_GREEN` | `qa_guide.py`: `7/8` (`87.5%`); `qc_api.py`: `NO_DIFF_MUTANTS` | `CERTIFIED_PURPLE` (0 findings) / Clean | `PASS` |
| M6 First useful outcome | `1f220061` | `desktop/ui/studio.js`, `desktop/ui-contract.mjs` | `CERTIFIED_RED` | `CERTIFIED_GREEN` (`p95=11.1ms`) | N/A (JS) | `CERTIFIED_PURPLE` | `PASS` |
| M7 Release rehearsal | `29a849a3` | `desktop/package.py`, `desktop/qc_reports.py`, `tests/desktop/package_contract.py` | `CERTIFIED_RED` (recertified 4/4) | `CERTIFIED_GREEN` | `qc_reports.py`: `5/6` (`83.3%`); `package.py`: `19/20` (`95.0%`) | `CERTIFIED_PURPLE` / Clean | `PASS` |

## 3. Thành phần tái sử dụng & cải tiến chính

- **Tái sử dụng:** bộ đóng gói Tauri 2 + PyInstaller + `studio-uia.exe`, `desktop/storage.py` (`locked`, `encrypt`, `decrypt`), `desktop/qc_intake.py`, `desktop/qc_runs.py`, `desktop/qc_findings.py`, `desktop/qc_reports.py` (`stdlib_openxml`), `tools/core/qa_guide.py` (`ROLE_IDS`, `build_workflow_cards`, `_build_missing_questions`).
- **Bổ sung/cải tiến (không thêm database hay dependency mới):**
  - **M1:** `sha_file`, `inventory`, `write_identity`, `verify_identity`, `trial_launcher`, `write_distribution`, cờ `--verify-engine` và kiểm tra trước khi spawn trong `smoke_test_frozen_worker`.
  - **M2:** Cứng hóa `probe_trusted_runtime` (khớp `sys.executable` theo `os.path.normcase`, chạy `-I` với `cwd` cố định, ẩn đường dẫn thật trong thông báo lỗi) và thêm `workspace.runtime_capabilities(env=None)` (tương thích Windows/macOS/Linux, không tự tin cậy file thiếu SHA-256 pin, tích hợp vào `catalog`).
  - **M3:** Thêm `QCStore.read_evidence`, `_promotion_lock` (lock ngoài `target_root` để Windows `rename()` không bị khóa file), `_preserve_backups`, `_verify_staged_backup` (`PRAGMA integrity_check`, kiểm tra độ dài khóa 32 byte, giải mã toàn bộ yêu cầu/ca/minh chứng `.sealed` trước khi promote, rollback khi lỗi `BaseException`).
  - **M4:** Bổ sung 14 khóa từ vựng song ngữ EN/VI (`reviewBindings`, `startRunHint`, `showOutcome`, `setupManual`, `optionalAccess`, `providerRecover`, `evidenceLink`, `riskSelection`, `cycleApproval`, `sendPreview`, `networkOptIn`, `releaseReady`, `releaseHold`, `releaseDenied`) và tự chuyển `Ctrl/⌘` thành `⌘` trên macOS / `Ctrl` trên Windows & Linux.
  - **M5:** Thêm `qa_guide.studio_welcome(role, enabled, has_project)` và gắn trường `welcome` vào `qc_capabilities` và `qc_project_list` (zero runner, zero grant).
  - **M6:** Nâng cấp bảng điều khiển `#qcGuide` / `#qcNext` / `#qcSetup`, bảo vệ phản hồi bất đồng bộ bằng `epoch` khi đổi dự án, bản địa hóa lỗi trong `studio()` / `reportError()` và giữ nguyên các bảng nâng cao.
  - **M7:** Thêm `qc_reports.verify_export_receipt` và `package.rehearse_release` (bộ 100 ca `.xlsx` Unicode + trùng mã + từ chối dòng trống/sai định dạng + fail `B1` + minh chứng niêm phong + nháp lỗi + retest `B2` + xuất & kiểm chứng ô XML `.xlsx`/`.md`).

## 4. Kết quả kiểm thử tự động & quality gates

- `tests/desktop` + `tests/computer_use`: **283 passed**, 1 failed + 3 errors ngoài phạm vi (`test_live_operator_positive_batch_loop_and_md_xlsx_loader` thiếu `openpyxl` tùy chọn trong `.venv`; 3 lỗi setup `test_browser_parity.py` do Playwright CLI).
- `node desktop/ui-contract.mjs`: **PASS** (`tabSwitchStyleAndLayoutMs p95 = 20.9 ms`, `layout 840x610`, `externalRequests = 0`, đạt cả `MacIntel` / `Win32` / `Linux x86_64`, `deviceScaleFactor: 2`, sáng/tối, `en`/`vi`).
- `cargo test --release --locked --manifest-path desktop/src-tauri/Cargo.toml`: **8 passed, 0 failed** (chạy trong bước `desktop/package.py` sau khi stage `engine/`).
- `tools/lint/infer_linter.py`: **49/49 (100.0%)**, 0 lỗi nghiêm trọng, 0 cảnh báo.
- `tools/core/verify_all.py --mode hub --tier impact`:
  - `PASS`: Gates 3, 4, 5, 7, 9 (`52/52 skills`, AST & Ruff sạch).
  - `HEURISTIC PASS`: Gate 8 (`92.11%`).
  - `SKIPPED`: Gate 10 (Hub mode không có báo cáo tải HTTP thật).
  - `FAIL` ngoài phạm vi (không sửa theo Invariant 6): Gates 1, 2, 6 chỉ quét nhầm thư mục `.venv/` (0 lỗi trong mã nguồn repo); Gate 11 báo lỗi cũ `Tier 2: Meta-Tool behavioral check failed (source=tools_schema.min.json, tokens=370)`.
- `review --plan ... --strict-solo`: `caller_compatibility: true` (0 caller hỏng), `diff_static_reviewer` & `caller_architecture_reviewer` đều `Accept (9/10)`. Các phát hiện `CHANGES_REQUESTED` đến từ: hợp đồng tương lai M8–M60 chưa triển khai trong v9.2.0, `M3_red.json` lệch hash do bổ sung test tăng mutation sau RED, `M4_red.json`/`M6_red.json` (JS) chưa sinh `test_tree_hash`, và chưa có `decisions.tsv`.

## 5. Build & kiểm thử thực tế Windows Release (không chạm bản cũ)

- **Gói phát hành:** Đã build `synapse-qa.exe` (`x64`), `qa-engine.exe` (`x64`), `studio-uia.exe` (`x64`, 83,456 byte), `Synapse Studio_0.1.0_x64-setup.exe` (NSIS, `301.59 MiB`), `distribution.json`, `Start-Studio-Release.cmd` (đường dẫn tương đối `%~dp0`, không chứa ổ đĩa hay `SYNAPSE_HUB_*` cũ).
- **Chữ ký số:** `NotSigned` (ứng viên nội bộ; không ký phát hành chính thức).
- **SHA-256 ghi nhận (bản build Windows `2026-12-25`):**
  - `Studio/synapse-qa.exe`: `bff30e6060ec199a5f7be5557fb99bfae54b3e1dcaac22dcd20eff236e703bfc`
  - `Studio/engine/qa-engine.exe`: `8ba859bb688d7e8368c91743a1ac640cb0b5b669d2c850f3fb4262817754e3c0`
  - `Studio/engine/_internal/studio-uia.exe`: `a2037ece2173cf7d1db6ea970220956a4f1200559ad263a22a291d0e5d13db99`
  - `Synapse Studio_0.1.0_x64-setup.exe`: `a0fe292fa38d9fb89821cba93b5d5b1defbd9ccbdce30e96d12b52db7b278ce4`
  - `Studio/engine/bundle-identity.json`: `4799c9d9aa16a986b08bae88799dfa5ef312b3df02a5a04938a1da05ff0f5830`
  - `distribution.json`: `a9ec2c7edb1dc4d7b1329cb35e412f3734404ada6e2d15de4e117eb53f2c47c2`
- **Kiểm thử bản đóng gói sau khi di chuyển 2 lần qua đường dẫn tiếng Việt có dấu + khoảng trắng:**
  - `--verify-engine`: `PASS` (`hub=9.1.2`, `studio=0.1.0`, `rust=0.1.0`, `frontend=0.1.0`, `python=3.14.8`, `pyinstaller=6.22.3`, `arch=AMD64`).
  - `python -m desktop.package --smoke-worker` khi **gỡ bỏ** `SYNAPSE_HUB_*` / `SYNAPSE_PLAYWRIGHT_PATH`: `PASS` (`valid_rows=100`, `rejected_preview_errors=1`, `B1=0/1`, `B2=1/1`, `elapsed_ms=5697`).
  - `python -m desktop.package --smoke-worker` khi 3 biến trên trỏ **đường dẫn cũ không tồn tại**: `PASS` (`valid_rows=100`, `rejected_preview_errors=1`, `B1=0/1`, `B2=1/1`, `elapsed_ms=5471`).
  - Diễn tập `qc_backup` → biến đổi → `qc_restore` trên `qa-engine.exe` đóng gói (hồ sơ tiếng Việt cô lập): `PASS` (`files=2`, `elapsed_ms=2516`).
  - Thăm dò `studio-uia.exe` (stdin JSON `{}`): `PASS` (`rc=0`, phản hồi JSON lỗi chuẩn).
  - Khởi chạy **Synapse Studio** Release trong hồ sơ cô lập: `PASS` (`HasExited=False`, `WindowTitle=Synapse Studio`).
- **Lưu ý nhỏ phát hiện khi thử thực tế:** chạy trực tiếp `python desktop/package.py --smoke-worker ...` gặp `ModuleNotFoundError: No module named 'desktop'` do `sys.path`; cần gọi `python -m desktop.package --smoke-worker ...` từ gốc repository.

## 6. Đánh giá R92 theo nền tảng

| Phạm vi | Trạng thái | Ghi chú |
| --- | --- | --- |
| **R92 Windows (x64)** | `PASS` (phạm vi tự động + đóng gói Release cục bộ) | Đã build NSIS + exe, di chuyển Unicode 2 lần, smoke 100 ca (unset + stale bindings), backup/restore đóng gói, mở app cô lập. Chưa chạy kiểm thử thủ công có người dùng thật độc lập, chưa ký Authenticode. |
| **R92 macOS (arm64/x64)** | `NOT_RUN` | Chưa có máy macOS trong phiên này; mới kiểm tra tương thích nguồn và giả lập `MacIntel` / `⌘` / Retina `2x` trong `ui-contract.mjs`. |
| **R92 Linux (x64, X11/Wayland)** | `NOT_RUN` | Chưa có máy Linux; mới kiểm tra giả lập `Linux x86_64` / `Ctrl` trong `ui-contract.mjs` và hợp đồng `build_desktop.yml`. |
| **R92 tổng thể** | `HOLD` | Chưa đủ bằng chứng macOS/Linux thực tế và chưa hoàn tất vòng ký/notarization + kiểm thử người dùng độc lập; **chưa sẵn sàng chuyển v9.3.0**. |

## 7. Hạn chế còn lại & việc cần làm khi chuyển sang macOS

- **Trên macOS cần thực hiện:**
  1. Kiểm tra Xcode CLT, Homebrew, Python `3.14`, Rust/Cargo, Node, `playwright-core`, Chrome, `codesign`, `hdiutil`, `agy`/`codex`.
  2. Build `.app` (và `.dmg` nếu cấu hình) trên macOS đúng kiến trúc (`arm64` hoặc `x86_64`).
  3. Di chuyển `.app` 2 lần (có khoảng trắng & dấu tiếng Việt), mở trực tiếp từ Finder khi đóng Terminal.
  4. Kiểm thử quyền TCC (Accessibility, Screen Recording, Automation): từ chối → cấp → thu hồi.
  5. Kiểm thử màn hình Retina thật, phím tắt `⌘`, chế độ sáng/tối, nhập 100 ca, đính kèm minh chứng, bug draft, đóng/mở lại, retest `B2`, xuất Excel/MD, backup/restore.
  6. Kiểm tra regression Computer Use trên ứng dụng thật (Finder, TextEdit, Calculator, Preview, Safari, Chrome, Numbers, Pages, LibreOffice nếu có).
- **Lỗi cũ ngoài phạm vi cần theo dõi riêng (không sửa trong v9.2.0):**
  - Vòng import `tools/orchestration/qa_routes -> qa_brief -> qa_platform -> qa_routes`.
  - Gate 11 (`tools_schema.min.json`, tokens=370).
  - Bộ lọc loại trừ `.venv/` trong `verify_all.py` Gates 1, 2, 6.
  - Bổ sung `desktop` root path khi gọi `python desktop/package.py --smoke-worker` trực tiếp.
  - Bổ sung `openpyxl` (tùy chọn) cho test `test_live_operator_positive_batch_loop_and_md_xlsx_loader`.

## 8. Lệnh kiểm thử tái hiện

Chạy từ gốc repository (ưu tiên dùng `.venv` riêng):

```sh
# 1) Python desktop contracts
python -m pytest -q tests/desktop/test_qc_package.py tests/desktop/test_qc_project.py tests/desktop/test_qc_store.py tests/desktop/test_qc_api.py tests/desktop/package_contract.py

# 2) UI contract (EN/VI, Retina 2x, Mac/Win/Linux shortcuts, #qcGuide/#qcNext)
node desktop/ui-contract.mjs

# 3) Build & verify package
# macOS: python desktop/package.py --bundles app
# Windows: python desktop/package.py --bundles nsis
# Linux: python desktop/package.py --bundles deb,rpm
cargo test --release --locked --manifest-path desktop/src-tauri/Cargo.toml

# 4) Verify moved frozen worker (dùng -m desktop.package từ gốc repo)
python -m desktop.package --verify-engine "<duong-dan-engine>"
python -m desktop.package --smoke-worker "<duong-dan-qa-engine>"
```
