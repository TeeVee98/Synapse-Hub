<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0050: Tiếp thu phòng sạch về quản trị nghiên cứu sâu, tổng hợp STORM nhận diện xung đột, đánh giá UI cơ học và manifest plugin đa IDE

- **Trạng thái:** Đã phê duyệt (đạt chứng nhận DoD)
- **Ngày:** 2026-12-05
- **Cấp quyết định:** Tier 2 (`DEEP_SUPER_PLAN`, `risk_score=0.40`, `fan_in=61`, `transitive_fan_in=79`, `blast_radius=106`)
- **Nguồn gốc:** Tiếp thu kiến trúc theo phương pháp phòng sạch 100% bằng thư viện chuẩn Python 3.10+ dưới giấy phép MIT, lấy cảm hứng từ `google-gemini/demolab` (commit `6a5e364`) mà không sao chép văn bản bên thứ ba hay thêm skill chuyên miền thứ 52.

## Bối cảnh

Pipeline nghiên cứu tiền kế hoạch ngoại tuyến của Synapse Hub (`tools/context/deep_research_engine.py`, `tools/design/storm_knowledge_synthesizer.py`, `tools/design/super_plan_engine.py`), cổng kiểm định UI tĩnh (`tools/design/mechanical_ui_gate.py`) và lớp khám phá IDE trước đây còn thiếu bốn năng lực:
1. Cơ chế quản trị độ mở nhánh nghiên cứu tương xứng (`<= 2` nhánh cho truy vấn hẹp, `3..5` cho chủ đề rộng, trần `2..3` đối với mô hình chậm/suy luận sâu), ngân sách giới hạn `8..12` bước có bảo toàn phát hiện từng phần, hủy bỏ các nhánh chạy chậm quá hạn, ưu tiên thẩm quyền nguồn gốc chính thức (`primary_official` / `primary_pdf`), lưu giữ nguyên văn `raw_quote`, và tối đa `<= 1` lượt truy vấn bổ sung có mục tiêu.
2. Tổng hợp STORM minh bạch hóa xung đột bằng cách phát hiện độ lệch giá trị số và mâu thuẫn cực tính khẳng định/phủ định giữa các nguồn trích dẫn, đi kèm bản tóm tắt điều hành gọn trong 2 câu và mục tường minh `## Unresolved`.
3. Các quy tắc vệ sinh CSS/typography tĩnh mức `WARN` trong `MechanicalUIGate` (`transition-all-antipattern`, `missing-reduced-motion`, `excessive-font-families`, `tiny-font-size`).
4. Các manifest khám phá plugin đa IDE hạng nhất cho Antigravity (`.agents/plugins/marketplace.json`), OpenAI Codex (`.codex-plugin/plugin.json`) và Cursor (`.cursor-plugin/plugin.json`) được nối trực tiếp vào quy trình đồng bộ phiên bản nguyên tử và khôi phục rollback.

## Quyết định

1. **Nghiên cứu sâu có quản trị (`tools/context/deep_research_engine.py`):** Bổ sung `ResearchTrackSpecDTO`, `ResearchTrackOutcomeDTO`, `plan_research_tracks`, `classify_source_tier`, `primary_authority_score` và `DeepResearchTree.research_governed` trong khi vẫn bảo toàn `DeepResearchTree.research()` và `SourceCurator.credibility_score()` cũ.
2. **Tổng hợp STORM nhận diện xung đột (`tools/design/storm_knowledge_synthesizer.py`):** Bổ sung `SourceConflictDTO`, `detect_source_conflicts`, `build_top_line_summary`, cùng các tham số tùy chọn `include_executive_summary` / `remaining_gaps` để kết xuất `## Executive Summary` và `## Unresolved`, đồng thời giữ nguyên `to_report()` cũ và `node_count == 6`.
3. **Đấu nối tiền kế hoạch nhận biết mô hình (`tools/design/super_plan_engine.py`):** Mở rộng `WorkflowResearchCueDTO` bằng các tham số mặc định ở cuối, tra cứu `ModelRegistry.supports_thinking` để giới hạn độ mở nhánh nghiên cứu rộng trên mô hình suy luận sâu, và hiển thị chỉ số quản trị cùng tồn đọng chưa giải quyết trong `_format_pre_plan_research_block`.
4. **Đánh giá UI cơ học (`tools/design/mechanical_ui_gate.py`):** Bổ sung `UiCritiqueFindingDTO` và 4 quy tắc CSS/typography chỉ ở mức `WARN` (`transition-all-antipattern`, `missing-reduced-motion`, `excessive-font-families`, `tiny-font-size`) không gây bất kỳ hồi quy nào trên HTML sạch.
5. **Manifest plugin đa IDE & đồng bộ phiên bản nguyên tử (`.agents/plugins/marketplace.json`, `.codex-plugin/plugin.json`, `.cursor-plugin/plugin.json`, `tools/core/check_version_sync.py`, `tools/core/bump_version.py`):** Bổ sung các manifest giấy phép MIT ghi nhận tác giả `Thế Vị (@TeeVee98)`, `PluginManifestSyncResultDTO`, `check_multi_ide_plugin_manifests` và `update_marketplace_manifest_version` được bảo vệ rollback nguyên tử bằng `ORIGINAL_SNAPSHOTS`.

## Các nguyên tắc bất biến được bảo toàn

- **Bất biến khóa 51 skill:** Bảo toàn chính xác `51/51` skill chuyên miền trong `skills_index.json`, `skills_manifest.json` và `skills-lock.json`.
- **100% thư viện chuẩn ngoại tuyến:** Không phụ thuộc runtime bên ngoài và không phát sinh lời gọi mạng trong quá trình kiểm thử hay kiểm định.
- **Thuần tiếng Anh & UTF-8 không BOM:** Đã xác minh qua `tools/lint/invariant_checker.py --rule 16` và `tools/core/gates/gate_01_utf8.py`.
- **Tương thích ngược:** Toàn bộ bên gọi cũ (`DeepResearchTree.research`, `SourceCurator.credibility_score`, `StormKnowledgeSynthesizer.synthesize`, `MechanicalUIGate.audit_html_content`) tiếp tục vượt qua kiểm thử mà không cần sửa đổi.

## Bằng chứng kiểm chứng

- Các biên lai TDD Red -> Green ký HMAC theo mốc đã được chứng nhận tuần tự xuyên suốt từ `M1..M7`.
- Kiểm thử đột biến động trực tiếp đạt `>= 80.0%` qua `tools/orchestration/solo_runner.py --mutation`.
- Cổng Hub Impact DoD đầy đủ (`python3 tools/core/verify_all.py --mode hub --tier impact`), 30/30 mục tiêu đồng bộ phiên bản (`python3 tools/core/check_version_sync.py`), và bộ kiểm tra schema/đối xứng cho 51/51 skill đều đã xác minh đạt xanh.
