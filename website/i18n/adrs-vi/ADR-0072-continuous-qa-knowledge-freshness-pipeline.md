<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0072: Đường ống cập nhật độ tươi tri thức QA toàn cầu liên tục

- **Trạng thái:** Đã chấp nhận
- **Ngày:** 2026-12-16
- **Tác giả:** Thế Vị (@TeeVee98)
- **Người quyết định:** Synapse Hub Core Architecture

## Bối cảnh

Synapse Hub duy trì 51 kỹ năng QA chuyên miền trên 11 lĩnh vực kiểm thử (`skills_index.json`). Dù các cơ chế vòng khép kín hiện có (`nightly_evolution.yml`, `self_evolving_loop.py`, `rule_harvester.py`, `qa_instinct_vault.py`, `federated_knowledge_lake.py`) liên tục tiến hóa bộ luật nội bộ từ dữ liệu đo lường dự án, Hub vẫn thiếu một đường ống có hệ thống và fail-closed để giữ tri thức kỹ năng luôn bám sát chuẩn QC/QA toàn cầu, các phiên bản framework kiểm thử và tài liệu trực tiếp mà không làm phình prompt tĩnh hay phát sinh rủi ro prompt-injection từ chuỗi cung ứng.

## Quyết định

Áp dụng **Kiến trúc tri thức 2 tầng** vận hành bởi **Đường ống cập nhật độ tươi tri thức QA liên tục** gồm 5 thành phần thuần Python stdlib:

1. **Tách biệt lõi tĩnh và tài liệu runtime trực tiếp:**
   - Phương pháp luận, chuẩn mực và bất biến kiến trúc ít thay đổi nằm trong file `SKILL.md` có quản lý phiên bản, bổ sung metadata độ tươi tùy chọn (`upstream_refs`, `baseline_version`, `last_verified`, `freshness_ttl_days`) được kiểm tra bởi `tools/lint/validate_skills_schema.py` (`--check-freshness`).
   - API framework thay đổi nhanh và đầu mối tài liệu trực tiếp (`live_docs_url` / `llms.txt`) được đăng ký trong `docs/knowledge_sources.json` (22 nguồn chọn lọc trên đủ 11 miền) và cung cấp qua tài nguyên MCP chỉ đọc (`synapse://knowledge/sources` và `synapse://knowledge/freshness`) trong `tools/mcp/mcp_resources.py`.
2. **Radar QA toàn cầu 0-Token (`tools/hub/qa_radar.py`):**
   - Theo dõi tất định các GitHub Releases, Atom/RSS feed và `llms.txt` thuộc allowlist HTTPS bằng so khớp ETag/tag/SHA-256, chặn nghiêm ngặt SSRF/IP nội bộ, giới hạn exponential backoff đồng bộ (`max_retries=2`) và lưu trạng thái nguyên tử tại `.synapse/runtime/qa_radar_state.json`.
   - Tiêu tốn `0` LLM token khi nguồn upstream không đổi và hỗ trợ `--offline-fixtures` cho kiểm thử CI khép kín.
3. **Bộ tổng hợp chống đầu độc Fail-Closed & Hội đồng biên tập AI (`tools/hub/knowledge_synthesizer.py`, `tools/hub/knowledge_editorial_council.py`):**
   - Xem toàn bộ nội dung phát hành upstream là dữ liệu không tin cậy nằm trong dấu phân tách nghiêm ngặt `<UNTRUSTED_UPSTREAM_DATA>`.
   - Chạy vòng lặp biên tập 4 bước: (1) Đọc & so sánh với `SKILL.md` hiện tại, (2) Phản biện cấp Senior QA Lead & lọc nhiễu (tái sử dụng `multi_model_gateway.py` và `CriticRubricEvaluator`, tự động bỏ qua bản vá lỗi chính tả/dependency nhỏ dạng `SKIP_NOISE`, kèm nhánh dự phòng tất định offline khi chưa cấu hình API key), (3) Viết lại + tự kiểm định 4 cổng fail-closed (`skillspector.py` 71 vector chống đầu độc & ẩn ký tự Unicode, kiểm schema Agent Skills và loại bỏ tuyên bố không bằng chứng, kiểm trích dẫn HTTPS theo allowlist và trần chống phình `<= 3200` token), và (4) Định tuyến quyền tự chủ theo mức rủi ro (`level_a` mặc định mở Draft PR để con người duyệt 1 cú bấm; `level_b` tùy chọn chỉ tự động hợp nhất cho lô `UPGRADE_LOW_RISK` vượt 100% cổng và bánh cóc `eval_runner`, còn `UPGRADE_HIGH_RISK` luôn bắt buộc duyệt Draft PR thủ công).
4. **Thăng hạng kinh nghiệm thực chiến từ dưới lên (`tools/hub/knowledge_promoter.py`):**
   - Truy vấn `FederatedKnowledgeLake` các tri thức đồng thuận liên dự án (`confidence >= 0.85`, `occurrences >= 3`), tẩy sạch mật khẩu/token/email/IP nội bộ/URL nội bộ tất định (`redact_sensitive_payload`), quét qua `skillspector.py` và tạo đề xuất sẵn sàng mở Draft PR.
5. **Điều phối CI 2 Job theo nguyên tắc quyền tối thiểu:**
   - `.github/workflows/weekly_qa_radar.yml` tách biệt hoàn toàn Job 1 chỉ đọc (quét/tổng hợp/kiểm chứng) với Job 2 tạo Draft PR (`gh pr create --draft`) + gửi bản tin Telegram, sử dụng GitHub Actions ghim cứng theo mã SHA 40 ký tự.
   - `.github/workflows/monthly_skill_canary.yml` chạy định kỳ hàng tháng để kiểm tra hạn TTL độ tươi, quét chống đầu độc và xác minh bộ kiểm thử.

## Hệ quả

- **Tích cực:** Giữ toàn bộ kỹ năng Synapse Hub luôn cập nhật theo chuẩn QA/QC toàn cầu và bản phát hành framework với chi phí token gần như bằng 0 khi nhàn rỗi, đồng thời giữ 100% tương thích ngược cho toàn bộ 27 điểm gọi kế thừa của `validate_skills_schema.py` và `mcp_resources.py`.
- **Đánh đổi:** Draft PR hàng tuần cần một lượt duyệt thủ công của maintainer trước khi merge (ranh giới bảo mật chống đầu độc có chủ đích).
- **Giảm thiểu:** Tần suất gom 1 PR mỗi tuần kèm bản tin tóm tắt Telegram giúp tránh quá tải thông báo mà vẫn đảm bảo 0 văn bản ngoài chưa duyệt lọt vào `skills/`.
