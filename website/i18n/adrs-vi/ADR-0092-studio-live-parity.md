<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0092: Kiến trúc Đồng bộ Trực tiếp Synapse Studio trên macOS (Nhánh C)

- **Trạng thái:** Đã được chấp nhận để triển khai cục bộ theo từng giai đoạn (nhánh `feat/studio-live-parity`)
- **Ngày:** 2026-12-25
- **Người quyết định:** Các nhà duy trì Synapse Hub (`Thế Vị (@TeeVee98)`)
- **Mở rộng từ:** [ADR-0089](ADR-0089-hybrid-synapse-computer-use-engine.md), [ADR-0090](ADR-0090-qa-desktop-workflows.md)
- **Liên quan:** [ADR-0071](ADR-0071-runtime-artifact-containment.md)

## Bối cảnh

[ADR-0089](ADR-0089-hybrid-synapse-computer-use-engine.md) đã giới thiệu công cụ Computer Use lai của Synapse Hub (`dependencies = []`, chuỗi quyết định theo thứ tự xác định, CLI đăng ký không cần khóa API, cơ chế an toàn thất bại đóng - fail-closed), và [ADR-0090](ADR-0090-qa-desktop-workflows.md) thiết lập kiến trúc bộ điều hợp quy trình làm việc trên desktop mỏng bên trong lớp vỏ Tauri hiện có (`desktop/service.py` - kho lưu trữ ngoại tuyến, `desktop/workspace.py` - worker AI/trình duyệt, `desktop/qc_project.py` - trình chạy dự án có sự đồng ý).

Để đạt được độ chính xác tương tác, độ trung thực điều khiển và tốc độ đầu cuối trên macOS ngang bằng hoặc vượt trội hơn bản dựng FlashCUA Live cục bộ (`/Applications/Live.app`, `dev.openlive.mac`, cộng với bản sửa đổi cầu nối `FlashCUA` cục bộ `963db43d376a270ca5e14d1bdd87da684d288d15`), Synapse Studio cần:

1. Khả năng Trợ năng (Accessibility) gốc macOS liên tục, phân phối đầu vào, chụp ảnh cửa sổ, phím nóng dừng toàn cục và bảng nổi không kích hoạt cửa sổ mà không cần tạo tiến trình con JXA lặp đi lặp lại (thời gian trung vị của một lệnh gọi JXA trống cơ sở được ghi nhận là 27.57 ms).
2. Liên kết định danh nghiêm ngặt (`TargetIdentity`, `WindowBinding`, `FrameStamp`, `DispatchTicket`) để các tham chiếu cũ, thay đổi UI hoặc việc tái sử dụng PID không bao giờ có thể chuyển hướng lại một hành động hoặc đưa ra phán quyết thành công giả mạo.
3. Các phiên nhà cung cấp liên tục có giới hạn phạm vi (`codex app-server --stdio` và `agy stream-json` được gia cố) mà không có quyền bỏ qua hoặc tự động chuyển đổi nhà cung cấp ngầm định.
4. Một bộ công cụ kiểm tra chuẩn được ghép nối độc lập, có thể tái tạo (`benchmarks/computer_use/live_parity.py`) tách biệt các lần gọi nhà cung cấp thực tế khỏi các thử nghiệm giả lập/bị chặn.

## Quyết định

Áp dụng **Nhánh C: Tái sử dụng Synapse Hub với Trợ lý Gốc macOS Liên tục (`LiveHelper`)**:

1. **Quyền sở hữu ưu tiên tái sử dụng:** Mở rộng các điểm truy cập Hub hiện có thay vì tạo ra bộ lập kế hoạch, cơ sở đăng ký công cụ, kho lưu trữ, máy chủ WebSocket hoặc ứng dụng độc lập thứ hai:
   - `desktop/src-tauri/src/workspace.rs` và `desktop/workspace.py`: worker không gian làm việc liên tục đơn lẻ.
   - `tools/computer_use/chat_ui.py` và `tools/computer_use/_chat_ui_exec.py`: phiên đơn lẻ, tạm dừng/tiếp tục/chuyển hướng/dừng, xác nhận và truyền bá bằng chứng.
   - `tools/computer_use/instant_launcher.py`, `tools/computer_use/fast_compiler.py`, `tools/computer_use/grounding/ax_matcher.py`: khám phá và định tuyến tiếng Anh/tiếng Việt xác định.
   - `tools/computer_use/drivers/native_desktop_driver.py` (+ `_native_desktop_helpers.py`), `live_browser_driver.py`, `playwright_bridge.mjs`: quyền hạn ActionDriver và Web DOM.
   - `tools/computer_use/live_operator.py`, `planner_cli.py`, `policy_guard.py`, `killswitch.py`, `evidence_collector.py`, `coordinate_mapping.py`, `grounding/visual_healer_bridge.py`: các bất biến về an toàn, lập kế hoạch và xác minh.
   - `tools/computer_use/voice/vad.py` và `voice/stt_providers.py`: đường ống xử lý giọng nói song ngữ Việt/Anh với bước xác nhận có thể xem lại trước khi thực hiện.
2. **Trợ lý con được đóng khung riêng tư (không có trình lắng nghe mạng mới):** Biên dịch `desktop/mac/{LiveHelper,AXSession,WindowCapture,LivePanel}.swift` bằng `swiftc` và các framework của Apple chỉ trong quá trình dàn dựng trên macOS. Giao tiếp qua các phong bì stdin/stdout riêng tư có giới hạn (`64 KiB` điều khiển, `4 MiB` ảnh cắt được che mặt nạ, 1 đầu vào đang chờ xử lý, 2 bộ đệm hình ảnh, 128 thông báo trạng thái được gộp, dừng ưu tiên không thể bỏ qua). Giữ nguyên lõi không có phụ thuộc (`pyproject.toml` `dependencies = []`) và bảo toàn các đường dẫn dự phòng rút gọn cho Windows, Linux, CLI, MCP và JXA.
3. **Tham chiếu được ghim & Tính toàn vẹn cơ sở:** Ghim SHA cơ sở của Hub (`69185328` kết hợp đợt tái cấu trúc `native_desktop_driver.py` / `_native_desktop_helpers.py` mạch lạc), commit FlashCUA `963db43d376a270ca5e14d1bdd87da684d288d15`, 5 giá trị băm SHA-256 của tệp lớp phủ FlashCUA cục bộ (`live/providers.py`, `live/local_bridge.py`, `live/start_local.sh`, `live/mac/Sources/Live/App.swift`, `live/mac/Sources/Live/Hands.swift`), giá trị băm của `/Applications/Live.app/Contents/MacOS/Live` (`60f7e929...`), `Info.plist` (`dev.openlive.mac`, tệp thực thi `Live`), giá trị băm của `liblivenet.dylib` (`63f833ca...`) và trạng thái cấp phép TCC của hệ điều hành. Từ chối các bản sao nguồn thượng nguồn sạch, chữ ký bị lệch, đường dẫn từ xa và các lần chuyển đổi nhà cung cấp/mô hình không được ghi lại.
4. **Bài học từ FlashCUA & Các điểm từ chối rõ ràng:**
   - Áp dụng có chọn lọc (các triển khai Hub độc lập): trợ lý liên tục trong vòng lặp sự kiện, gắn thẻ sự kiện `mark` để loại trừ đầu vào của tác nhân khỏi Phím Dừng toàn cục (`StopKey`), việc nhả bộ bổ trợ `flagsChanged` rõ ràng (`letGo`), `NSPanel` nổi không kích hoạt với tính năng loại trừ chụp ảnh và khôi phục tiêu焦點, tính toán chênh lệch ô 32px của khung mới nhất, và phát trực tuyến `codex app-server --stdio` / `agy stream-json` có phạm vi liên tục.
   - Từ chối rõ ràng: trình lắng nghe mạng tham chiếu, `--dangerously-skip-permissions`, quyền `--add-dir` rộng, dự phòng nhà cung cấp ngầm định, trả về khung thời gian chờ cũ, văn bản thông thường được bọc dưới dạng `done!`, và việc tự động nhắc nhở hoặc thay đổi TCC.
5. **Bảo vệ Quyển tác giả & Giấy phép:** Duy trì các thông báo bản quyền MIT ghi nhận tác giả **Thế Vị (@TeeVee98)** trên tất cả các tệp Hub. Giữ FlashCUA hoàn toàn ở chế độ chỉ đọc như một mục tiêu chuẩn tham chiếu bên ngoài; không bao giờ sửa đổi `/Applications/Live.app` hoặc mã nguồn FlashCUA. Thêm các ghi chú về nguồn gốc có giới hạn trước khi điều chỉnh bất kỳ mã nguồn của bên thứ ba nào theo nguyên văn.
6. **Cổng chấp nhận không thể thương lượng:** Độ chính xác (100% hoàn thành ở mục tiêu đầu tiên và được xác minh độc lập đối với các trường hợp rõ ràng, không có đầu vào ngoài ý muốn, không có hiệu ứng trùng lặp, không có kết quả QA giả mạo, không có hành động cũ) và tốc độ (`p50` và `p95` ứng viên trừ Live `<= 0 ms` với cận trên độ tin cậy 95% một phía `<= 0 ms` cho mỗi tầng thông qua 10.000 mẫu bootstrap khối được ghép nối) là các yêu cầu đồng thời. Các điều kiện tiên quyết bị thiếu hoặc các nhóm chưa hoàn chỉnh phải được báo cáo trung thực là `HOLD` (tạm giữ), không bao giờ được bịa đặt là `PASS` (đạt).

## Hệ quả

- **Tích cực:** Thẩm quyền Studio đơn lẻ và chuỗi bằng chứng QA; khả năng phản hồi gốc trên macOS mà không có chi phí khởi tạo JXA; lõi không có phụ thuộc nghiêm ngặt; duy trì tính tương đương đa nền tảng Windows/Linux.
- **Tiêu cực / Đánh đổi:** Yêu cầu `swiftc` trên macOS để biên dịch trợ lý và các bài kiểm tra thay đổi gốc đặc thù của macOS (M15, M17, M19, M30) bên cạnh Rust (`cargo test` tại M31) và các kiểm tra khói đóng gói (M34).
- **Hoàn tác:** Áp dụng các bản vá đảo ngược theo từng mốc (`git apply --reverse .synapse/runtime/live-parity/rollback/M<k>.patch`), rút lại các tính năng trợ lý bị ảnh hưởng về các đường dẫn giảm nhẹ cũ, giữ nguyên các gói người dùng đã cài đặt và không bao giờ khôi phục các quyền đã hết hạn hoặc các hành động đang chờ xử lý.

## Tiếp tục M39-M61: Thời gian chạy Computer Use của Hub được chia sẻ

- **Chủ sở hữu & Cô lập:** Nhánh `feat/studio-live-parity` chỉ trong cây công việc chuyên dụng hiện có; quy trình tuần tự đơn tác nhân `/solo`; không có trình ghi, hợp nhất, đẩy, phát hành hoặc chỉnh sửa song song đối với `main`, `FlashCUA` hoặc `/Applications/Live.app`.
- **Giá trị băm được ghim:**
  - SHA-256 kế hoạch Studio v1 gốc: `86efd2115c57cf6ea5586a85eeb75fc5ffb23340d37ea1f3deb33346168d8251` (M1-M38 được bảo toàn; M38 được ghi nhận là `HOLD` trong `.synapse/runtime/live-parity/acceptance.json`).
  - SHA-256 kế hoạch tiếp theo: `c7666fc44ea23b225228800d96355e67fb8bd9731e5c2e444312158341d766ba` (M39-M61 được theo dõi riêng biệt dưới `.synapse/runtime/hub-cu-live/`).
  - Commit cơ sở mở rộng: `222b984777074d131eb8bf8a27415ede7b2715ea`.
- **Ủy quyền & Giá trị mặc định:** Mặc định `computer_use.enabled = false`, các công cụ trực tiếp MCP chỉ bật khi chọn tham gia, `/solo` không bao giờ suy luận quyền hạn desktop từ các kế hoạch hoặc tiêu đề, và việc đóng gói npm được giữ chặt chẽ bên trong các giới hạn P2 hiện có (`3.500.000` nén, `12.000.000` giải nén, `800` tệp) với không có phụ thuộc mới nào.
- **Các khoảng trống kế thừa được xác minh tại M39:** `cli_desktop_uses_freefall`, `mcp_observe_uses_freefall`, `solo_surface_unwired`, `npm_missing_cu_runtime`, và `m38_verdict_hold`. Thành công định tuyến đơn thuần không thể xóa bỏ các khoảng trống mà không có xác minh hiệu ứng độc lập.
- **Trạng thái đóng (M39-M61):** Tất cả 23 mốc mở rộng được triển khai dưới `.synapse/runtime/hub-cu-live/` với:
  - Hợp đồng thời gian chạy được chia sẻ (`tools/computer_use/runtime.py`), cơ chế đăng ký lease có phạm vi, sự hội tụ giữa Studio/CLI/MCP/`/solo` tường minh, và kỹ năng `cu-live` v2.0.0.
  - Việc nối dây trợ lý Swift gốc trên macOS (`observe_ax`, `latest_frame`, `action`, `panel`, `stop`) được xác minh với biên nhận thay đổi `swiftc` 100% (`M42`–`M45`).
  - Gói ngoại tuyến xác định `tools/core/cu_runtime.tar.xz` + nén khoảng trắng JSON không mất dữ liệu trong `prepack`/`postpack` vượt qua ngân sách P2 (`800/800` tệp, `11.84 MB` giải nén, `3.22 MB` nén), bộ hiện thực hóa bộ nhớ đệm SHA-256 `0o700` lười biếng (`tools/__init__.py`), và cài đặt ngoại tuyến client trống đã được xác minh (`--ignore-scripts`, bin, `npx`, stdio MCP, không có dự phòng checkout, từ chối khi bị hỏng).
  - Phán quyết chấp nhận chung vẫn giữ nguyên trạng thái trung thực **`HOLD`** trong `.synapse/runtime/hub-cu-live/acceptance.json` cho đến khi bộ giữ chỗ trực tiếp Mac dùng một lần gồm 11.200 cặp, quyền TCC và hạn mức trực tiếp của Codex/Antigravity được cung cấp.
