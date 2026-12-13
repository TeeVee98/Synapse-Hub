<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0006: Khắc phục kết quả kiểm toán Synapse Hub và gia cố cơ chế chốt chất lượng đơn điệu (Monotonic Ratchet)

- **Trạng thái:** Đã chấp nhận (Đạt chứng nhận DoD)
- **Ngày:** 2026-11-24
- **Kế hoạch nguồn:** `implementation_plan.md`
- **Mốc kiểm toán cơ sở:** Commit `8060843beafc41c74a51699d99222f93384f24e8`
- **Người quyết định:** Synapse Hub Autonomous Agent Core & Đội ngũ Kỹ thuật

---

## Bối cảnh và vấn đề cần giải quyết

Một đợt kiểm toán kiến trúc toàn diện đối với Synapse Hub đã chỉ ra các khoảng trống về cưỡng chế cơ học và tính trung thực của dữ liệu đo lường (telemetry) trên 5 trụ cột (điểm trung bình cộng `67.6/100`), cụ thể gồm:
1. Các trường hợp biên bị mở lỏng (fail-open) trong cơ chế hoàn tác và bảo vệ phạm vi (`P0.1`).
2. Biên nhận TDD Red chưa được ký/xác thực và thiếu tích hợp cầu chì ngắt mạch thử lại (`P0.2`).
3. Thiếu môi trường sandbox cô lập để chạy kiểm thử và các biến thể mutation (`P0.3`).
4. Thiếu hụt độ phủ kịch bản Red, âm thầm rơi về chạy mutation toàn tệp khi chỉ định diff-only, các giai đoạn vòng đời `super-plan` bị rời rạc, các bộ bảo vệ FSM/semantic entropy bị fail-open, và kiểm tra độ lệch schema CLI còn hời hợt (`P1.1`–`P1.5`).
5. Thuật ngữ "10 Gates" đã lỗi thời, ước lượng token gắn cứng theo hệ số ký tự `/ 3.8`, tuyên bố nén schema chưa đo đạc thực tế, payload của `ContextSlicer` không có ngưỡng trần, và thiếu bước kiểm tra checksum trước khi cắt tỉa ngữ cảnh (`P2.1`–`P2.5`).

---

## Động lực quyết định và các bất biến

- **Bất biến xác minh đóng an toàn (Fail-Closed Verification Invariant):** Mọi trạng thái git không thể xác minh, biên nhận bị chỉnh sửa, phân tích gặp lỗi, hoặc hành động workflow không xác định đều phải dừng chặn (fail closed) thay vì âm thầm cho qua.
- **Bất biến ràng buộc mật mã và cô lập (Cryptographic Binding & Isolation Invariant):** Biên nhận xác minh phải gắn chặt với đúng commit, lệnh thực thi và ảnh chụp bộ test; các bài test và mutant phải chạy trong sandbox tạm thời trước khi thăng hạng artifact.
- **Bất biến trung thực khoa học (Scientific Honesty Invariant):** Tách bạch rõ dữ liệu đo lường trên đĩa/ước lượng (`provider_observed=false`) với lượng sử dụng thực tế do nhà cung cấp báo cáo (`provider_observed=true`), đồng thời phân tách các tầng `production_active` khỏi các mô-đun `research_simulation`.
- **Nền tảng ưu tiên thư viện chuẩn (`AGENTS.md §0.3`):** Không áp đặt phụ thuộc runtime bên ngoài bắt buộc cho việc chạy cục bộ, chỉ bật các lớp gia cố tùy chọn khi môi trường hỗ trợ.

---

## Các phán quyết kiến trúc

### 1. Sandbox tạm thời dạng cắm-rút (`WorktreeSandbox` mặc định + `DockerSandbox` tùy chọn)
- Chọn `WorktreeSandbox` viết bằng thư viện chuẩn (bản sao tạm / `git worktree` có làm sạch `HOME`/`TMPDIR`/`SYNAPSE_SANDBOX=1` và chỉ đẩy artifact ra sau khi vượt qua) làm backend mặc định, kèm tùy chọn `DockerSandbox` (`--sandbox worktree|docker|host`) khi cần cô lập container nghiêm ngặt.
- Duy trì trải nghiệm cục bộ và CI không cần cài đặt phụ thuộc ngoài, đồng thời loại bỏ hoàn toàn việc trông cậy vào `chmod 0o444` như một ranh giới bảo mật.

### 2. Biên nhận Red có chữ ký mật mã và rào chắn cầu chì ngắt mạch
- `certify_red_phase()` ký đối tượng chuẩn hóa `{status, certified_at, commit_hash, normalized_cmd, executed_tests, test_tree_hash, failure_sha256, ttl_seconds}` bằng HMAC-SHA256.
- `certify_green_phase()` từ chối biên nhận bị giả mạo, quá hạn hoặc sai commit, đồng thời yêu cầu khớp lệnh nghiêm ngặt và nối trực tiếp với `LocatorRetryCircuitBreaker` (ngắt mạch sau 2 lần thất bại liên tiếp).

### 3. FSM Middleware đóng an toàn và bộ bảo vệ Semantic Entropy
- `FsmMiddleware.check_precondition()` từ chối các hành động không nằm trong định nghĩa (`UNKNOWN_ACTION_BLOCKED`) bất cứ khi nào có một workflow FSM được kiểm soát đang chạy, trong khi vẫn giữ tương thích ngược cho chế độ chưa khởi tạo hoặc không kiểm soát.
- Mọi ngoại lệ trong `SemanticEntropyEngine` đều fail closed (`semantic_entropy=None`, `uncertainty_status="ERROR_REVIEW_REQUIRED"`, `code_write_permission=False`).

### 4. Cảm biến Schema CLI chiều sâu và phân loại 157 helper nội bộ
- `tools/lint/cli_schema_sentinel.py::validate_schema_drift()` kiểm tra tính tương đồng ở cấp từng trường (`type`, `required`, `default`, `choices`) so với sự thật mã nguồn AST và hỗ trợ metadata `excluded_internal_tools` trong `tools/tools_schema.json`.
- Cờ `--fail-unregistered` từ chối một cách tất định mọi công cụ CLI công khai chưa được phân loại, đồng thời loại trừ gọn gàng 157 tệp helper nội bộ đã được kiểm kê.

### 5. Đo lường token lai trung thực và cắt ngữ cảnh có trần cứng
- Thay thế phép ước lượng ký tự `/ 3.8` gắn cứng trong `CachePrefixEnforcer` và `gate_11_token_reduction.py` bằng `tools/core/token_estimator.py::count_tokens` + `get_estimator_info()` (dùng `tiktoken cl100k_base` nếu có, dự phòng bằng hệ số đa ngôn ngữ hiệu chuẩn `3.85`/`1.80`) gắn nhãn `provider_observed=False`.
- Gate 11 đo trực tiếp tỷ lệ nén trên đĩa giữa `tools/tools_schema.json` và `tools/tools_schema.min.json`, đồng thời báo cáo tách biệt `production_active` (`9/9`) và `research_simulation` (`6/6`).
- `ContextSlicer.slice_context()` áp đặt ngưỡng trần cứng tùy chọn `max_tokens` (đóng sạch các khối mã rào chắn trước dấu hiệu cắt xén), và `TaskMemoryManager.check_compaction_trigger()` yêu cầu xác minh toàn vẹn SHA-256 trên đĩa (`verify_integrity()`) trước khi cho phép cắt tỉa ngữ cảnh.
- Đồng bộ toàn bộ tham chiếu trong `verify_all.py`, `tools_schema.json` và `.github/workflows/ci_quality_gates.yml` về **11 Quality Gates**, đồng thời bổ sung job CI `audit-ratchet-verification`.

---

## Hệ quả

- **Tích cực:** Loại bỏ các cơ chế rơi dự phòng âm thầm và phép ước lượng lỗi thời trên toàn bộ khâu kiểm định schema, đo lường token, cắt ngữ cảnh và an toàn nén bộ nhớ; cưỡng chế các kiểm tra chốt chất lượng trong CI thông qua `audit-ratchet-verification`.
- **Đánh đổi / Lưu ý:** Các bộ dữ liệu test tổng hợp vốn được căn chỉnh theo tỷ lệ ký tự `/ 3.8` cần tính đến số lượng token BPE `cl100k_base` chính xác khi môi trường có cài đặt `tiktoken`; tệp `tools/tools_schema.json` cần chạy `--sync` hoặc cập nhật `excluded_internal_tools` mỗi khi thêm CLI dùng `argparse` mới dưới thư mục `tools/`.
