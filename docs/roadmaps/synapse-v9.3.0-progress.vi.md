# Báo cáo tiến độ & bàn giao Synapse Hub v9.3.0 (M8–M14)

> **Lưu ý:** Tài liệu bàn giao đa máy (chỉ dùng đường dẫn tương đối trong kho mã nguồn, không chứa đường dẫn cá nhân, token hay dữ liệu thật). Trạng thái mặc định: chưa commit — chờ chủ dự án phê duyệt.
> **Tác giả gốc & Giấy phép:** Thế Vị (@TeeVee98) · MIT License.

## 1. Trạng thái tổng quan

- **Phiên bản đang hoàn thiện:** `v9.3.0` (`M8`–`M14` · Reliable Desktop Computer Use) trên nền `v9.2.0` (`M1`–`M7`).
- **Nhánh làm việc:** `feat/v9.3.0-m8-m14` (tách từ `29a849a3`).
- **Commit HEAD:** `4e85aa42` (`4e85aa4266dbd7fdbd017e367938ae5153d2dd828`).
- **Cổng nghiệm thu R93 tổng thể:** **`HOLD`** (đã hoàn tất toàn bộ mã nguồn, kiểm thử tự động, đột biến, mô phỏng, build Windows Release và smoke-test; **chưa chạy** bài thi GUI thật 30 tác vụ × 2 nhà cung cấp Antigravity & Codex + 6 prompt độc lập, và **chưa chạy** trên macOS / Linux).
- **Trạng thái kho mã nguồn:** Sạch artifact build (`git status` chỉ có `docs/roadmaps/` chưa theo dõi).

## 2. Môi trường thực thi & khác biệt nền tảng

- **Máy thực thi:** Windows 10 (`10.0.19045`, `AMD64`, x64), PowerShell 5.1.
- **Chuỗi công cụ:** Python `3.14.8` (`.venv`), PyInstaller `6.22.3`, Rust/Cargo (`x86_64-pc-windows-gnu`), Tauri CLI `2.13.1`, `csc.exe` (.NET Framework 4.x x64).
- **Hub version trong manifest:** `9.1.2` | **Studio frontend/Rust:** `0.1.0`.
- **Chữ ký số:** `NotSigned` (bản build nội bộ cục bộ, chưa ký phát hành).
- **Khác biệt đã ghi nhận:** Khi build trên Windows MinGW, cần đặt thư mục `ucrt64/bin` trước thư mục `self-contained` của Rust trên `PATH` để `windres` preprocess `resource.rc` thành công.

## 3. Kết quả chi tiết từng Milestone (M8–M14)

| Milestone | Nội dung chính | Commit | Tệp trong Write Set | Kiểm thử đột biến (Mutation) | Purple / Lint |
|---|---|---|---|---|---|
| `M8` | Monotonic timing traces (`record_timing_trace`), `summarize_task_cohort`, `execution_mode`, `formatLiveMetrics()` | `c8a555ee` | `benchmarks/computer_use/bench_cu.py`, `desktop/ui/studio.js`, `tests/computer_use/test_benchmark_and_mapping.py` | `18/20` (`90.0%`) | `CERTIFIED_PURPLE` (0 findings) · E402 cũ ở dòng 27–31 giữ nguyên |
| `M9` | Ghép split delta chunks, regex action an toàn, từ chối target/text rỗng, tối đa 1 lượt sửa lỗi có chặn hủy/hết hạn mức | `3bbc60bb` | `tools/computer_use/planner_cli.py`, `tests/computer_use/test_planner_cli.py` | `16/20` (`80.0%`) | `CERTIFIED_PURPLE` · `ruff` sạch |
| `M10` | `ProviderLease` bất biến, `classify_provider_failure`, `sanitize_resume_pointer`, quản lý lease/quota trong `WarmBrowserSessionState` | `d77fcabc` | `tools/computer_use/planner_cli.py`, `tools/computer_use/session_daemon.py`, `tests/computer_use/test_provider_session.py` | `planner_cli.py`: `17/20` (`85.0%`) · `session_daemon.py`: `17/20` (`85.0%`) | `CERTIFIED_PURPLE` (0 findings) · `ruff` sạch |
| `M11` | `verify_native_effect`, tab đã chọn (`noop=true`, `selected=true`), kiểm tra `hwnd`/`pid`/`observed_value`, chặn trùng tên `ambiguous=true`, re-observe 1 lần khi stale/ambiguous, bảo vệ C# 5 trong `WindowsControls.cs` | `b32d826c` | `desktop/WindowsControls.cs`, `tools/computer_use/drivers/native_desktop_driver.py`, `tests/computer_use/test_windows_commands.py` | `17/20` (`85.0%`) | `CERTIFIED_PURPLE` (0 findings) · `ruff` sạch · compile `studio-uia.exe` thật |
| `M12` | Chuỗi hành động rủi ro thấp tối đa 3 bước (`MAX_BOUNDED_SEQUENCE_STEPS=3`), cắt bỏ ghi suy đoán, `_DESTRUCTIVE_SEQ_RE`, `_check_sequence_postcondition` (popup, đổi focus/hwnd, killswitch, stale_delta) | `fe8ae1b0` | `tools/computer_use/live_operator.py`, `tools/computer_use/policy_guard.py`, `tests/computer_use/test_live_operator_and_tc.py` | `policy_guard.py`: `12/13` (`92.3%`) · `live_operator.py`: `16/20` (`80.0%`) | `CERTIFIED_PURPLE` (1 góp ý `Should fix`: lồng nhau 5 cấp trong `_run_session_sync_step`) · `ruff` sạch |
| `M13` | `map_window_canvas_point` (DPI 100%/150%, đa màn hình, clamp), `satisfies_drawing_mode`, `capture_visual_roi` (bắt buộc `external_vision_consent`), xóa overlay ngay khi người dùng can thiệp, cờ `stale` trong `compute_observation_delta` | `cba8e3da` | `tools/computer_use/drivers/native_desktop_driver.py`, `tools/computer_use/live_operator.py`, `tests/computer_use/test_windows_vision.py` | `native_desktop_driver.py`: `20/20` (`100.0%`) · `live_operator.py`: `7/7` (`100.0%`) | `CERTIFIED_PURPLE` (0 findings) · `ruff` sạch |
| `M14` | `activeRunSeq` lọc sự kiện cũ, `stopActiveRun()` idempotent khi double-stop/Esc x2, `formatElapsedSec` không âm, hiển thị `provider_used` / `action_mode` / `waiting_reason` / `resume_available`, chặn `quota_exhausted` / `CU_E010_QUOTA_EXHAUSTED` hiện pass/verified/complete | `4e85aa42` | `desktop/ui/studio.js`, `desktop/ui-contract.mjs` | JS contract test (không áp dụng Python mutator) | `CERTIFIED_PURPLE` (1 góp ý `Should fix` giả do `ui-contract.mjs` không khớp pattern tên `*test*`) |

Tất cả biên lai ký HMAC được lưu cục bộ tại `reports/solo_receipts/` (không commit nếu gitignored).

## 4. Kết quả kiểm thử tự động & benchmark mô phỏng

- `pytest -q tests/desktop tests/computer_use`: **`308 passed, 3 errors` (`38.82s`)**. 3 lỗi đều là lỗi setup có sẵn tại `tests/computer_use/test_browser_parity.py` khi `synapse_cu_browser_open` trả `ok=False` (không chỉnh sửa ngoài phạm vi theo Invariant 6).
- `node desktop/ui-contract.mjs`: **`PASS`** (`p95=8.5 ms`, `max=9.4 ms`, viewport `840x610`, `externalRequests=0`, 0 `pageerror`).
- `python tools/lint/infer_linter.py`: **`49/49` (`100.0%`)**, 0 lỗi nghiêm trọng, 0 cảnh báo.
- `ruff check` trên 11 tệp Python M8–M14: **`All checks passed!`**.
- `cargo test --release --locked` (chạy bên trong `desktop/package.py --bundles nsis`): **`8 passed; 0 failed` (`0.07s`)**.
- `python benchmarks/computer_use/bench_cu.py --simulator --runs 20 --json` (gắn nhãn rõ **`execution_mode: "simulator"`**, không thay thế R93 thật):
  - `passed_count`: `20/20` (`attempted_success_rate: 1.0`, `wrong_action_rate: 0.0`, `false_pass_rate: 0.0`).
  - `ttfa_ms`: `p50=0.155`, `p95=0.1995`, `p99=0.6649`.
  - `total_ms`: `p50=60.8951`, `p95=66.5051`, `p99=67.0845`.

## 5. Xác minh bản đóng gói Windows Release (v9.3.0)

Tất cả tệp được đặt trong thư mục phát hành cô lập mới (không ghi đè các bản thử cũ):

| Tệp (tương đối trong gói phát hành) | Kích thước | Kiến trúc PE | Chữ ký | SHA-256 |
|---|---:|---|---|---|
| `Studio/synapse-qa.exe` | `8,841,216` B | `0x8664` (x64) | `NotSigned` | `00e5ed59ac34bbb6a29400e8af847a83938afd1a12b196dd5bf32b2d74ad3779` |
| `Studio/engine/qa-engine.exe` | `6,110,839` B | `0x8664` (x64) | `NotSigned` | `489aac2785c7c2e1c96cecd8c08e3b05425c84ae51b9e0ff64342da8b45593e1` |
| `Studio/engine/_internal/studio-uia.exe` | `84,480` B | `0x8664` (x64) | `NotSigned` | `6b7f146da77c2f6b3c13f65dd3689b2ab6728d9d46ca88592505b1b3d771608b` |
| `Synapse Studio_0.1.0_x64-setup.exe` | `316,767,868` B | `0x014C` (NSIS stub) | `NotSigned` | `97274c7a242f2943af1094a10b3de7346680211f1f64853cbc4a5c3423279ed2` |
| `Studio/engine/bundle-identity.json` | `21,005` B | JSON | N/A | `bded8d2a26e49ef7b9a2e35e1051bc977f6c9362bb18e67b6900443eadbf03b8` |

- Probe stdin JSON `studio-uia.exe` (`{}`): `exit=0`, phản hồi lỗi thiếu khóa hợp lệ (`KeyNotFoundException 0x80131577`).
- `python -m desktop.package --verify-engine`: `exit=0`, `commit=4e85aa4266dbd7fdbd017e367938ae5153d2dd828`, `source_delta=e3b0c442...` (diff rỗng).
- `python -m desktop.package --smoke-worker`: `exit=0`, `checklist_ok=true`, `xlsx_cases=1`, `retest={"B1": "0/1", "B2": "1/1"}`, `rehearsal` 100 dòng Unicode (`rejected_preview_errors=1`, `elapsed_ms=5504`, 4 tệp export `.xlsx`/`.md` đối chiếu digest).

## 6. Đánh giá nghiệm thu R93 (Trung thực)

| Hạng mục R93 | Trạng thái | Ghi chú |
|---|---|---|
| Cổng unit / contract / mutation / linter (M8–M14) | `PASS` | 308 passed, UI contract pass, 100% `infer_linter`, `ruff` sạch |
| Benchmark mô phỏng (`--simulator --runs 20`) | `PASS` (mô phỏng) | Không thay thế kết quả live R93 |
| Đóng gói Windows Release + `--verify-engine` + `--smoke-worker` | `PASS` | `delivery-v93`, `NotSigned` |
| Bài thi GUI thật 30 tác vụ × 2 nhà cung cấp (Antigravity + Codex) + 6 prompt độc lập (Notepad, WordPad, Paint, Calc, Explorer, Calc/Writer/Impress, Browser) | `NOT_RUN` | Cần chạy trực tiếp trên bản Release với tài khoản/hạn mức được duyệt và người đánh giá độc lập |
| Kiểm thử thật trên macOS (Apple Silicon / Intel) | `NOT_RUN` | Bàn giao sang máy macOS để build `.app`/`.dmg` và kiểm thử AX/JXA |
| Kiểm thử thật trên Linux (AT-SPI / X11 / Wayland) | `NOT_RUN` | Chưa có máy Linux chạy GUI thật |
| **R93 tổng thể** | **`HOLD`** | Không đủ điều kiện quảng bá rộng rãi hay tự động chuyển sang `v9.4.0` trước khi hoàn tất ma trận 30 tác vụ × 2 nhà cung cấp |

## 7. Vấn đề tồn đọng ngoài phạm vi (chưa sửa theo Invariant 6)

- Vòng lặp import có sẵn: `tools/orchestration/qa_routes -> qa_brief -> qa_platform -> qa_routes`.
- `tests/computer_use/test_browser_parity.py`: 3 setup error do `open` trả `ok=False`.
- `benchmarks/computer_use/bench_cu.py` dòng 27–31: cảnh báo `ruff` E402 có sẵn sau `sys.path.insert`.
- Góp ý không chặn (`Should fix`) từ Purple M12: hàm `_run_session_sync_step` lồng nhau 5 cấp.

## 8. Lộ trình còn lại (sau v9.3.0)

- `v9.4.0` (`M15`–`M20`): Business understanding (`R94`)
- `v9.5.0` (`M21`–`M26`): Risk-based regression (`R95`)
- `v9.6.0` (`M27`–`M34`): Guided cycle (`R96`)
- `v9.7.0` (`M35`–`M42`): Connector qualification (`R97`)
- `v9.8.0` (`M43`–`M49`): Qualified learning & revocation (`R98`)
- `v9.9.0` (`M50`–`M55`): Real pilot & Studio investment decision (`R99`)
- `v10.0.0` (`M56`–`M60`): Frozen scope & independent release recommendation (`R100`)

## 9. Lệnh kiểm thử tái hiện

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/desktop tests/computer_use
node desktop/ui-contract.mjs
.\.venv\Scripts\python.exe tools/lint/infer_linter.py
.\.venv\Scripts\python.exe benchmarks/computer_use/bench_cu.py --simulator --runs 20 --json
.\.venv\Scripts\python.exe -m desktop.package --verify-engine <duong-dan-Studio-engine>
.\.venv\Scripts\python.exe -m desktop.package --smoke-worker <duong-dan-qa-engine.exe>
```

## 10. Bước tiếp theo đề xuất

1. Khởi chạy bản thử cô lập bằng `Start-Trial-v93.cmd` để nghiệm thu trực tiếp **ma trận R93 30 tác vụ × 2 nhà cung cấp (Antigravity và Codex)** + 6 prompt độc lập.
2. Kiểm tra chéo trên máy **macOS** (build `.app`/`.dmg`, AX/JXA, phím tắt `⌘`, Retina).
3. Chỉ sau khi phê duyệt, mới commit các tệp `docs/roadmaps/*.vi.md`, merge về `main` hoặc khởi động `v9.4.0`.
