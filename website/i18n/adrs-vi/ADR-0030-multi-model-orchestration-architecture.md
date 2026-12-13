<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0030: Điều phối đa mô hình lai và ghép cặp phản biện đối kháng chéo họ mô hình

### Trạng thái
Đã phê duyệt

### Bối cảnh
Trước đây, mã định danh mô hình, bảng giá token, giới hạn chuỗi dừng và danh sách dự phòng bị phân tán ở sáu module riêng biệt (`synapse.config.json`, `qa_model_router.py`, `circuit_breaker.py`, `dynamic_budget_engine.py`, `cache_prefix_enforcer.py`, `super_plan_engine.py` và `count_tokens.py`), đồng thời mặc định gắn chặt vào các chuỗi tên của Google Gemini. Sự gắn kết này tạo ra ba rủi ro vận hành:
1. Mỗi khi cập nhật hoặc bổ sung mô hình mới thuộc Anthropic Claude, OpenAI/Codex, DeepSeek hay các endpoint nội bộ cách ly mạng Local Ollama/vLLM, kỹ sư phải chỉnh sửa đồng bộ tới sáu file khác nhau.
2. Việc chạy cả bước sinh mã (`/solo`) và bước kiểm toán hậu lập trình (`--purple` / `/review`) trên cùng một họ mô hình khiến các điểm mù tương quan bị lặp lại.
3. Các phiên chạy CLI/CI không giao diện thiếu một tầng truyền tải HTTP đa nhà cung cấp không phụ thuộc SDK có cơ chế chuyển đổi dự phòng giữ nguyên phân hạng năng lực.

### Quyết định
Áp dụng kiến trúc Điều phối đa mô hình gồm ba phần:
1. **`models_manifest.json` chuẩn hóa + `ModelRegistry` (`tools/core/model_registry.py`):** Lưu tập trung siêu dữ liệu mô hình, đơn giá token, cửa sổ ngữ cảnh, năng lực suy luận (thinking) và chuỗi phân hạng ưu tiên cho năm họ nhà cung cấp (`gemini`, `anthropic`, `openai`, `deepseek`, `local_openai`), hỗ trợ tự động khám phá/đồng bộ trực tiếp theo chế độ tự nguyện (`sync_models_manifest_live`, `--sync-manifest`) trong khi vẫn giữ tương thích ngược 100% với `synapse.config.json::model_router.models` (`flash_lite`, `flash`, `pro`) làm cấu hình ghi đè của người dùng.
2. **Định tuyến theo tầng năng lực, cầu nối IDE chỉ đọc và ghép cặp chéo họ (`qa_model_router.py`, `circuit_breaker.py`, `ide_cli_bridge.py`, `senior_code_review.py`, `solo_runner.py`):** Ánh xạ tác vụ và các vai trò trong `agents_manifest.json` vào bốn tầng logic (`fast_explorer`, `code_workhorse`, `deep_architect`, `adversarial_auditor`). Tự động ghép một `ProviderFamily` trực giao cho bước xác minh `--purple` / `/review` khi có từ hai nhà cung cấp trở lên, chuyển mạch sang nhà cung cấp ngang hạng khi gặp HTTP 429/503 trước khi hạ bậc, và hỗ trợ kiểm toán ngữ nghĩa tùy chọn (`--cross-llm`) qua cầu nối CLI chỉ đọc nghiêm ngặt (`ide_cli_bridge.py`) trước khi rơi về cổng HTTP.
3. **Mặt phẳng điều khiển lai + cổng HTTP streaming tùy chọn bằng thư viện chuẩn (`tools/orchestration/multi_model_gateway.py`, `tools/reasoning/dynamic_budget_engine.py`):** Giữ chế độ IDE Host ngoại tuyến theo mặc định (`network_opt_in=False`), đồng thời cung cấp cổng HTTP viết bằng `urllib.request` trong thư viện chuẩn Python (`0` gói bên thứ ba, timeout socket `<= 30s`, che ẩn header bí mật, SSE streaming kèm bộ phân tích `NormalizedToolCallDTO` chuẩn hóa và cắt ngắn bằng `detect_partial_stop_sequence`) chỉ bật khi người dùng chủ động cho phép (`SYNAPSE_GATEWAY_ENABLED=1` hoặc `network_opt_in=True`).

### Hệ quả
- **Tích cực:** Xóa bỏ sự lệ thuộc vào một nhà cung cấp duy nhất trên cả máy chủ IDE lẫn CI runner, thiết lập tính độc lập kiểm chứng chéo họ mô hình, hỗ trợ kiểm toán đa CLI chỉ đọc và SSE streaming tùy chọn mà không thêm bất kỳ SDK ngoài nào, đồng thời thống nhất bảng chi phí token.
- **Tiêu cực:** Phát sinh thêm một file manifest gốc là `models_manifest.json` cần được giữ đồng bộ về schema và đơn giá trong các đợt cập nhật mô hình lớn; tính năng ghép cặp chéo họ đòi hỏi phải cấu hình ít nhất hai nhà cung cấp để tránh rơi về chế độ đơn họ.
- **Tuân thủ:** Được ép kiểm qua `tests/test_model_registry.py`, `tests/test_ide_cli_bridge.py`, `tests/test_multi_model_orchestration.py`, `tests/test_multi_model_gateway.py` và `tools/core/verify_all.py --mode hub --tier impact`.
