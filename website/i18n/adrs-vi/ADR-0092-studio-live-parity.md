<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0092: Kiến trúc Ngang bằng Trực tiếp cho Synapse Studio trên macOS (Nhánh C)

- **Trạng thái:** Đã chấp nhận để triển khai theo giai đoạn cục bộ (nhánh `feat/studio-live-parity`)
- **Ngày:** 2026-12-25
- **Người quyết định:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Mở rộng:** [ADR-0089](ADR-0089-hybrid-synapse-computer-use-engine.md), [ADR-0090](ADR-0090-qa-desktop-workflows.md)
- **Liên quan:** [ADR-0071](ADR-0071-runtime-artifact-containment.md)

## Bối cảnh

[ADR-0089](ADR-0089-hybrid-synapse-computer-use-engine.md) giới thiệu động cơ Computer Use lai của Synapse Hub (`dependencies = []`, thang định tuyến tất định trước tiên, CLI gói đăng ký không dùng API key, an toàn fail-closed), còn [ADR-0090](ADR-0090-qa-desktop-workflows.md) thiết lập kiến trúc bộ chuyển đổi quy trình desktop gọn nhẹ trong shell Tauri sẵn có (`desktop/service.py`, `desktop/workspace.py`, `desktop/qc_project.py`).

Để đạt độ chính xác tương tác, độ tin cậy điều khiển và tốc độ đầu-cuối trên macOS ngang bằng hoặc vượt bản dựng FlashCUA Live cục bộ (`/Applications/Live.app`, `dev.openlive.mac`, bản sửa đổi `963db43d376a270ca5e14d1bdd87da684d288d15`), Synapse Studio cần:

1. Trợ lý macOS bản địa bền vững cho Accessibility, điều phối nhập liệu, chụp cửa sổ, phím dừng toàn cục và bảng nổi không cướp tiêu điểm mà không phải tạo tiến trình con JXA lặp lại (trung vị lời gọi JXA rỗng ban đầu đo được là 27,57 ms).
2. Ràng buộc định danh nghiêm ngặt (`TargetIdentity`, `WindowBinding`, `FrameStamp`, `DispatchTicket`) để tránh tái sử dụng ref cũ, sai lệch sau khi giao diện đổi hoặc tái sử dụng PID dẫn tới kết quả thành công giả.
3. Phiên nhà cung cấp bền vững theo phạm vi (`codex app-server --stdio` và `agy stream-json` đã gia cố) không bỏ qua quyền và không tự ý đổi nhà cung cấp âm thầm.
4. Bộ kiểm chuẩn ghép cặp độc lập, tái lập được (`benchmarks/computer_use/live_parity.py`) tách bạch lời gọi nhà cung cấp thật với mô phỏng hoặc lượt bị chặn.

## Quyết định

Áp dụng **Nhánh C: Tái sử dụng Synapse Hub cùng Trợ lý macOS Bản địa Bền vững (`LiveHelper`)**:

1. **Ưu tiên tái sử dụng:** Mở rộng các điểm vào sẵn có của Hub thay vì tạo thêm bộ lập kế hoạch, kho công cụ, vault, máy chủ WebSocket hay ứng dụng độc lập thứ hai:
   - `desktop/src-tauri/src/workspace.rs` và `desktop/workspace.py`: một worker không gian làm việc bền vững duy nhất.
   - `tools/computer_use/chat_ui.py` và `tools/computer_use/_chat_ui_exec.py`: một phiên duy nhất hỗ trợ tạm dừng/tiếp tục/chuyển hướng/dừng, xác nhận và truyền bằng chứng.
   - `tools/computer_use/instant_launcher.py`, `tools/computer_use/fast_compiler.py`, `tools/computer_use/grounding/ax_matcher.py`: phát hiện và định tuyến EN/VI tất định.
   - `tools/computer_use/drivers/native_desktop_driver.py` (+ `_native_desktop_helpers.py`), `live_browser_driver.py`, `playwright_bridge.mjs`: tầng điều khiển ActionDriver và quyền DOM Web.
   - `tools/computer_use/live_operator.py`, `planner_cli.py`, `policy_guard.py`, `killswitch.py`, `evidence_collector.py`, `coordinate_mapping.py`, `grounding/visual_healer_bridge.py`: các bất biến an toàn, lập kế hoạch và xác minh.
   - `tools/computer_use/voice/vad.py` và `voice/stt_providers.py`: đường ống giọng nói Việt/Anh kèm bước xác nhận trước khi gửi.
2. **Tiến trình con riêng đóng khung (không mở cổng mạng mới):** Biên dịch `desktop/mac/{LiveHelper,AXSession,WindowCapture,LivePanel}.swift` bằng `swiftc` và chỉ dùng framework Apple khi đóng gói trên macOS. Giao tiếp qua stdin/stdout có giới hạn (`64 KiB` điều khiển, `4 MiB` ảnh cắt đã che, 1 nhập liệu chờ, 2 bộ đệm ảnh, 128 thông điệp trạng thái gộp, lệnh dừng ưu tiên không thể rơi). Giữ lõi không phụ thuộc (`pyproject.toml` `dependencies = []`) và bảo toàn đường lùi Windows, Linux, CLI, MCP và JXA.
3. **Toàn vẹn tham chiếu và baseline:** Ghim SHA nền của Hub (`69185328`), commit FlashCUA `963db43d376a270ca5e14d1bdd87da684d288d15`, 5 mã băm SHA-256 của tệp overlay cục bộ, mã băm `/Applications/Live.app/Contents/MacOS/Live`, `Info.plist`, `liblivenet.dylib` và trạng thái quyền TCC của hệ điều hành.
4. **Bài học từ FlashCUA & những điều từ chối rõ ràng:**
   - Tiếp nhận có chọn lọc: trợ lý bền vững theo vòng lặp sự kiện, gắn thẻ `mark` cho sự kiện để loại nhập liệu tác tử khỏi phím dừng toàn cục, nhả phím bổ trợ tường minh (`letGo`), `NSPanel` nổi không cướp tiêu điểm, so khác ô 32px của khung hình mới nhất và phiên `codex app-server --stdio` / `agy stream-json` bền vững theo phạm vi.
   - Từ chối tường minh: trình lắng nghe mạng tham chiếu, `--dangerously-skip-permissions`, cấp rộng `--add-dir`, tự ý chuyển nhà cung cấp âm thầm, trả khung hình cũ khi hết giờ, gói văn bản thô thành `done!`, và tự động hỏi/thay đổi quyền TCC.
5. **Ghi nhận tác giả & giấy phép:** Bảo toàn thông báo bản quyền MIT ghi công **Thế Vị (@TeeVee98)** trên toàn bộ tệp của Hub. Giữ FlashCUA chỉ đọc làm mục tiêu kiểm chuẩn tham chiếu bên ngoài.
6. **Cổng nghiệm thu bắt buộc:** Độ chính xác và tốc độ (`p50` và `p95` ứng viên trừ Live `<= 0 ms`) là điều kiện đồng thời. Thiếu điều kiện tiên quyết hoặc dữ liệu chưa đủ phải báo trung thực là `HOLD`, tuyệt đối không giả mạo `PASS`.

## Hệ quả

- **Tích cực:** Một nguồn sự thật duy nhất giữa Studio và chuỗi bằng chứng QA; phản hồi macOS bản địa không tốn chi phí tạo JXA; lõi giữ nguyên không phụ thuộc; duy trì tương thích đa nền tảng Windows/Linux.
- **Đánh đổi:** Cần `swiftc` trên macOS để biên dịch trợ lý và chạy kiểm thử đột biến bản địa macOS (M15, M17, M19, M30), song song với Rust (`cargo test` tại M31) và kiểm thử đóng gói (M34).
- **Hoàn tác:** Áp dụng bản vá đảo ngược theo từng mốc, thu hồi khả năng trợ lý về đường dự phòng cũ, giữ nguyên gói ứng dụng đã cài của người dùng và không khôi phục quyền hết hạn hoặc hành động đang chờ.

## Phần tiếp nối M39-M61: Runtime Computer Use dùng chung của Hub

- **Phạm vi:** Thực hiện tuần tự theo `/solo` trên nhánh `feat/studio-live-parity` trong worktree riêng trước khi tích hợp về `main`.
- **Mặc định & giới hạn:** Mặc định `computer_use.enabled = false`, công cụ MCP trực tiếp chỉ bật khi chọn tham gia, `/solo` không tự suy diễn quyền desktop từ kế hoạch hoặc tiêu đề, và gói npm tuân thủ giới hạn P2 theo ADR-0057 (5 MB khi nén, 20 MB sau giải nén, 1.200 tệp) mà không thêm phụ thuộc mới.
- **Trạng thái hoàn tất (M39-M61):** Đã triển khai đủ 23 mốc mở rộng với runtime dùng chung (`tools/computer_use/runtime.py`), sổ phiên thuê theo phạm vi, hội tụ Studio/CLI/MCP/`/solo`, kỹ năng `cu-live` v2.0.0, kết nối trợ lý macOS Swift (`observe_ax`, `latest_frame`, `action`, `panel`, `stop`), gói ngoại tuyến `tools/core/cu_runtime.tar.xz` kèm nén khoảng trắng JSON không mất mát trong `prepack`/`postpack`.
- **Biên bản nghiệm thu chung:** Giữ trung thực ở mức **`HOLD`** cho tới khi đủ bộ holdout 11.200 cặp trên máy Mac dùng một lần, quyền TCC và hạn mức thật cho Codex/Antigravity.
