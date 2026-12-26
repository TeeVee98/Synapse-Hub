# Lộ trình và Kết quả Kiểm định Synapse Studio Live Parity (M1–M38)

> **Tác giả dự án:** Thế Vị (@TeeVee98) — Giấy phép MIT
> **Nhánh triển khai cô lập:** `feat/studio-live-parity` (không chỉnh sửa `main`, FlashCUA, hay `/Applications/Live.app`)
> **Kết luận nghiệm thu parity thực tế:** **`HOLD`** (đã hoàn tất mã nguồn, kiểm thử đơn vị/hợp đồng/native Swift/Rust/JS và đóng gói thử nghiệm `live-helper`; chưa chạy đủ bộ holdout 2.800 cặp thực tế trên tài khoản macOS dùng thử có đủ quyền TCC và hạn mức model).

## 1. Phạm vi đã hoàn thành (M1–M38)

- **M1–M4 (Đo lường & tham chiếu):** Khóa hash bản tham chiếu FlashCUA `Live.app` (`reference_build.json`), DTO `SessionTelemetryDTO`/`TraceSample`, bộ chấm độc lập loopback (`live_fixture.html`, `mulberry32`), harness macOS `mac_fixture.swift` và trình kiểm định `validate-baseline`.
- **M5–M8 (Định danh & hiển thị trung thực):** `BoundTarget` chống hoán đổi ref (`@ax2` Home→Help), `VerifiedEffect` gắn chuỗi băm sự kiện thật, `TurnClocks` đơn điệu theo nano-giây và `RunView` trên Studio JS tách riêng `plan_ms`, `first_action_ms`, `verify_ms`, `ipc_ms`.
- **M9–M12 (Tìm ứng dụng, ràng buộc cửa sổ & trình duyệt):** Ưu tiên Unicode NFC gốc (`AppChoice`), ràng buộc cửa sổ frontmost (`WindowBinding`), lối tắt xác định 0-token (`RouteTrace`), và kiểm chứng DOM tươi (`DomSnapshot`).
- **M13–M18 (Kênh Mac riêng, helper Swift & chính sách):** `MacChannel` đóng khung NDJSON riêng tư (không mở cổng mạng), `LiveHelper.swift` + staging `HelperBuild`, `AXSession.swift` (ẩn mật khẩu & giữ ID khi sắp xếp lại, mutation Swift 100%), gắn 1 `NativeSession` duy nhất, `NativeHandsController` (thẻ sự kiện `0x53594E50`, `letGo()`, chặn lặp `action_id`, mutation Swift 100%), và `AllowedPlan` đồng bộ trần 1–3 bước.
- **M19–M23 (Quan sát ảnh cửa sổ & sẵn sàng hướng sự kiện):** `WindowCapture.swift` (ScreenCaptureKit theo cửa sổ, diff tile 32px, loại trừ Studio/overlay, mutation Swift 100%), `HitPoint` chuẩn hóa Retina + Live 0..999 (`3840×2160` → `3839×2159`), `SafeCrop` che vùng nhạy cảm trước khi xuất/ghi đĩa, `VisualDecision` và `FreshState` hướng sự kiện không dùng sleep cố định.
- **M24–M26 (Phiên AI ấm an toàn):** `CodexAppServerSession` (`codex app-server --stdio` read-only, cô lập cwd, lược biến môi trường, `turn/interrupt`), `BoundedLineStreamReader` + `ProviderReply` cho `agy stream-json` (cấm `--dangerously-skip-permissions`, cấm `--add-dir`), và `PlannerContext` delta chỉ sau base đã xác nhận.
- **M27–M33 (Dừng toàn cục, panel nổi & giọng nói):** `StopBarrier` + lọc thẻ `0x53594E50`, `RunBarrier` tính kết thúc tuyệt đối, bản địa hóa EN/VI (`PanelCopy`), `LivePanel.swift` nonactivating `NSPanel` ẩn khỏi capture (`sharingType = .none`, mutation Swift 100%), cầu nối `PanelIntent` Python/Rust (`cargo test --locked` 11/11 đạt), `PanelRoundTrip` thu gọn/mở rộng (`node desktop/ui-contract.mjs` đạt), và `VoiceIntent` push-to-talk có bước duyệt trước khi gửi.
- **M34–M38 (Đóng gói thử, bằng chứng QA & cổng nghiệm thu):** `BundleReceipt` kiểm tra khóa quyền Info.plist và smoke-test nhị phân `live-helper` biên dịch thực tế (không ghi đè `/Applications`), `EvidenceVerdict` cấm xuất tọa độ thô thành POM locator đã xác minh, `ParityVerdict` bootstrap khối theo cặp 10.000 mẫu từng tầng (chặn gộp tầng, chặn bấm sai/lỗi ẩn/đuôi chậm), `TuningDecision` khóa kín tập holdout, và `AcceptanceRecord`.

## 2. Thành phần chưa đạt parity thực tế (lý do `HOLD`)

1. Bộ đánh giá đối chứng **2.800 cặp (F1–F7)** riêng cho Codex và Antigravity (cold/warm, 50% VI / 50% EN) chưa được chạy live trên tài khoản macOS dùng thử cách ly có cấp quyền TCC (`Accessibility`, `Screen Recording`, `Input Monitoring`, `Microphone`).
2. Bản đóng gói `.app` đầy đủ qua PyInstaller/Tauri chưa tạo được trong môi trường hiện tại do `.venv` thiếu `cryptography` và `pyinstaller`; tuy nhiên nhị phân `live-helper` biên dịch trực tiếp bằng Swift 6.4.4 và UI đã stage được lưu tại `.synapse/runtime/live-parity/trial_bundle/` và đã qua `--smoke-check`.

## 3. Lệnh kiểm định cổng nghiệm thu

```bash
python3 benchmarks/computer_use/live_parity.py verify \
  --manifest .synapse/runtime/live-parity/acceptance.json \
  --require-parity --json
```

Lệnh trên trả về mã thoát khác `0` kèm trạng thái `HOLD` trung thực cho tới khi đủ biên nhận F1–F7/F8 thực tế.
