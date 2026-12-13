<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0050: Nâng cấp độ trễ, ngân sách UTF-8 nội tuyến, ảnh chụp SessionStart, gia cố MCP, chỉnh sửa lô nguyên tử và toàn vẹn chuỗi cung ứng

- **Trạng thái:** Đã phê duyệt (Accepted)
- **Ngày:** 2026-12-05
- **Tác giả:** Thế Vị (@TeeVee98)
- **Động lực:** Nâng cấp kiến trúc phòng sạch (clean-room) cho Synapse Hub v5.2.1 dựa trên các phát hiện thực nghiệm về độ trễ, căn chỉnh tiền tố KV-cache và đường ống an toàn từ `agy-fast` v0.3.4.

## Bối cảnh

Phân tích thực nghiệm các phiên lập trình nhiều lượt trên Antigravity cho thấy thời gian chờ thực tế và hạn mức token tính phí bị chi phối bởi 4 nút thắt cấu trúc thay vì tốc độ sinh token thuần túy:
1. **Tràn tệp đĩa MCP (`>10 KB` UTF-8):** Các phản hồi văn bản không giới hạn từ MCP kích hoạt cơ chế đổ ra đĩa (`output.txt`) của Antigravity, ép phát sinh thêm lượt gọi LLM (`~6-8 s` TTFT cộng thêm chi phí ngữ cảnh/cache).
2. **Khám phá khởi động nguội và cắt xén quy tắc âm thầm:** Phiên mới thường mất từ lượt 1 đến lượt 3 chỉ để đọc `git status`, cấu trúc thư mục và các script; trong khi các tệp quy tắc workspace vượt ngưỡng `24,000 B` của Antigravity bị cắt cụt âm thầm ở phần cuối.
3. **Gọi công cụ nối tiếp và chỉnh sửa manh mún:** Tách nhỏ các thay đổi nhiều đoạn/nhiều tệp hoặc nhiều lệnh shell làm nhân bội số lần kiểm duyệt an toàn đám mây tầng 2 nối tiếp (`~1.1-1.5 s` mỗi lần) và dễ vượt ngưỡng `60 s` TTL của Prompt Cache.
4. **Khoảng trống về đo lường và chuỗi cung ứng phát hành:** Synapse Hub chưa có công cụ benchmark căn chỉnh tiền tố KV-cache offline trên `transcript.jsonl` nối với `synapse.config.json::telemetry.min_kv_cache_hit_rate_pct`, còn `update_sentinel.py` thiếu cơ chế ghim commit-SHA chống chiếm đoạt tag và kiểm tra mã băm `SHA256SUMS.txt` theo thời gian hằng số.

## Quyết định

Triển khai đợt nâng cấp phòng sạch gồm 6 trụ cột, thuần thư viện chuẩn Python 3.10+, bảo toàn 100% tương thích ngược với caller hiện hữu và không thêm phụ thuộc runtime bên ngoài:

1. **Ngân sách đầu ra UTF-8 theo thuật toán water-fill và cơ chế tràn đĩa gia cố (`tools/context/output_budget.py`, `tools/context/output_offloader.py`):**
   - Phân bổ byte thuần túy kiểu water-filling (`compute_water_fill_budgets`), cắt đầu và đầu-cuối an toàn theo mã điểm UTF-8 (`DEFAULT_INLINE_MAX_BYTES = 8,800`), lọc mã điều khiển ANSI/CR của spinner terminal, lược bỏ các dòng đếm bằng 0 vô hại và gộp gọn dòng build/pass xanh (`fold_green_build_lines`).
   - Gia cố `reserve_secure_spill` và `OutputOffloader`: quyền riêng tư POSIX `0o700`/`0o600`, bảo vệ TOCTOU bằng kiểm tra `lstat` không phải symlink + `owner-UID` + `realpath`, trần payload 2 MiB và xoay vòng FIFO 20 tệp kèm TTL 24 giờ.
2. **Ảnh chụp `SessionStart` fail-open và ngưỡng chặn quy tắc `24,000 B` (`tools/core/session_snapshot.py`, `ai-agents/hooks/session_start.py`, `tools/core/agent_hooks.py`, `tools/lint/lint_ai_docs.py`):**
   - Ảnh chụp workspace gọn nhẹ dưới 50 ms và `<= 1,500 B` (hạn chót `250 ms`, cờ git chỉ đọc an toàn, bỏ qua `$HOME`/root để tránh rủi ro, liệt kê cấu trúc 2 cấp và các script phát hiện được) tích hợp thẳng vào `session_start.py` và `agent_hooks.py`.
   - Bộ phát hiện thuần `stat` dưới `1 ms` (`detect_oversized_rule_files`) cùng cổng siết tất định `lint_ai_docs.py::check_rule_file_byte_caps` cưỡng chế giới hạn `<= 24,000 B` trên `AGENTS.md`, `CLAUDE.md`, `GEMINI.md` và `.agent/rules/*.md`.
3. **Trần nội tuyến MCP, nguyên tắc đặc quyền tối thiểu `--tools`, `--schema-compat=minimal` và bảo vệ `cwd` (`tools/mcp/mcp_server.py`, `tools/mcp/synapse_meta_mcp.py`):**
   - Bảo đảm mọi phản hồi từ công cụ MCP luôn nằm trong mức `<= 8,800 B` UTF-8 kèm chân trang dẫn tới tệp spill khi bị cắt gọn.
   - Bổ sung bộ lọc danh sách cho phép `--tools` / `SYNAPSE_MCP_TOOLS`, tùy chọn `--schema-compat=minimal` làm sạch đệ quy từ khóa phạm vi mà vẫn bảo toàn các thuộc tính tên `pattern`, đồng thời từ chối `cwd` ngoài workspace (`/` và `$HOME`).
4. **Trình chỉnh sửa lô nhiều đoạn nguyên tử và `ActionBundler` cắt đầu-cuối (`tools/runtime/batch_editor.py`, `tools/runtime/action_bundler.py`):**
   - Xử lý tới 50 tệp trong một lời gọi, cam kết nguyên tử tất cả-hoặc-không-gì hoặc nguyên tử theo từng tệp với `best_effort`, kiểm soát chặt phạm vi `cwd`/`.git`/symlink, giữ nguyên CRLF và quyền tệp, tự khôi phục khi lệch vị trí duy nhất trong phạm vi `<= 50` dòng, chẩn đoán lỗi khoảng trắng/tab-vs-space, xuất diff gọn `+-2`, hỗ trợ `verify` nội tuyến và kiểm tra danh sách cờ `git` chỉ đọc cho phép.
5. **Công cụ benchmark bản ghi phiên offline và cổng căn chỉnh tiền tố (`tools/context/transcript_benchmark.py`):**
   - Trình phân tích `transcript.jsonl` cục bộ 100% offline và so sánh A/B Trước/Sau giúp tính số lượt trên mỗi 10 hành động logic, độ trễ TTFT P50/P90, tỷ lệ khớp tiền tố liên tục (`sum(cache_read_tokens) / sum(prev_total_ctx)`), tỷ lệ trượt cache `>60s`, số lần tràn đĩa và chế độ cưỡng chế `--gate`.
6. **Chống chiếm đoạt tag và xác thực `SHA256SUMS.txt` theo thời gian hằng số (`tools/lint/update_sentinel.py`):**
   - Áp dụng ghim bất biến ánh xạ tag-sang-commit-SHA trong `known_tag_commits`, xác thực `SHA256SUMS.txt` bằng `hmac.compare_digest` thời gian hằng số kèm chống thoát đường dẫn, và tùy chọn fail-closed `SYNAPSE_REQUIRE_CHECKSUMS=1`.

## Hệ quả

- **Tích cực:** Không phát sinh phụ thuộc bên thứ ba; chấm dứt tràn tệp đĩa `output.txt` từ MCP; bảo vệ `AGENTS.md`/`CLAUDE.md` khỏi bị cắt xén âm thầm ở mốc 24 KB; giảm số lượt khởi động nguội và chi phí duyệt công cụ nối tiếp; hỗ trợ đo benchmark KV-cache thực nghiệm ngay tại máy offline; gia cố cơ chế tự cập nhật trước rủi ro chiếm đoạt tag và can thiệp artifact phát hành.
- **Đánh đổi:** Các lệnh chạy đạt mặc định của `ActionBundler` vẫn giữ trần cũ `1500`/`500` ký tự nhằm bảo toàn tương thích ngược, trong khi lệnh thất bại hoặc khi truyền ngân sách tường minh sẽ dùng cơ chế gộp đầu-cuối; `SessionStart` bỏ qua ảnh chụp ở thư mục trống để không làm nhiễu các bài test client sạch.
