<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0032. Siết chặt nghiệm thu phát hành theo cơ chế fail-closed cho v4.11.0

**Trạng thái:** Đã phê duyệt (Accepted). **Ngày:** 2026-11-28. **Mở rộng từ:** `ADR-0031` (`docs/adr/ADR-0031-release-readiness-evidence.md`). **Người chịu trách nhiệm quyết định:** Người duy trì Hub và trưởng nhóm QA.

## Bối cảnh

Tiếp nối kiến trúc bằng chứng nền tảng thiết lập ở `ADR-0031`, đợt kiểm toán sẵn sàng phát hành cho phiên bản v4.11.0 đã phát hiện 6 lỗ hổng fail-open hoặc suy giảm âm thầm trên các mảng đóng gói, báo cáo truy vết, cổng nghiệm thu CI, bảng điểm thí điểm, đánh giá mô hình trên tập giữ lại và đồng bộ phiên bản ma trận hỗ trợ:

1. **Lệch danh mục mô hình khi đóng gói:** `package.json` bỏ sót `models_manifest.json`, còn `pyproject.toml` và `MANIFEST.in` thiếu cả `models_manifest.json` lẫn `synapse.config.json`; trong khi đó `ModelRegistry` chỉ tra cứu tại `_REPO_ROOT`. Các bản cài đặt sạch ở phía khách hàng âm thầm tụt từ 18 mô hình chuẩn xuống bản dự phòng nội bộ chỉ gồm 11 mô hình. Ngoài ra, `.github/workflows/publish_npm.yml` hạ `--cov-fail-under=65` thấp hơn ngưỡng chuẩn `fail_under = 70` trong `pyproject.toml`.
2. **Đối chiếu RTM trên Excel còn thô:** `compare_workbook_semantics` chỉ kiểm tra số lượng phân loại xử lý mà chưa đối chiếu từng ô (cell-by-cell) cho cả 5 vai trò `_WRITTEN_TRACE_ROLES` (`requirement_id`, `document_version`, `source_anchor`, `disposition`, `candidate_build`) khi mở lại tệp, cũng chưa gắn cờ các lượt ghi truy vết bị công thức Excel chặn.
3. **Manifest bản ứng viên phát hành (RC) fail-open và tuyên bố tĩnh:** `validate_candidate_manifest` bỏ qua bước kiểm tra producer mỗi khi trường `producers` vắng mặt (`None`), nhánh `rc-evidence-lane` phát hành manifest không có producer, phép khớp shard bỏ qua đường dẫn thư mục tương đối của artifact, và `ci_summary_generator.py` vẫn in tuyên bố tĩnh `"100% verified"` ngay cả trên thư mục artifact trống.
4. **Checksum thí điểm giả lập và điểm cơ sở gây hiểu nhầm:** `release_pilot.py` chấp nhận chuỗi bất kỳ không rỗng (như `"r1"`) cho `receipt_sha256` mà không kiểm tra định dạng 64 ký tự hex hay đối chiếu byte tệp trên đĩa, đồng thời chỉ hiển thị `achieved_total` (`67/100` trên manifest rỗng) mà không tách bạch `verified_total` (`0/100`).
5. **Mã băm bộ đánh giá chỉ dựa trên ID:** `benchmarks/qa_eval/live_evaluation.py::compute_dataset_digest` chỉ băm danh sách `task_ids` trần, cho phép sửa nội dung prompt hoặc thang chấm điểm (rubric) mà `dataset_digest` không đổi, và thiếu tổng hợp theo từng nhóm (`plan`, `code`, `review`).
6. **Thông tin hỗ trợ đã xác minh bị cũ:** `docs/CLIENT_SUPPORT_MATRIX.md` vẫn kẹt ở `4.10.0` vì `check_version_sync.py` chưa kiểm toán các hàng gói ở trạng thái `Verified`.

## Quyết định

Áp dụng Nhánh B (**Hợp đồng bằng chứng sạch theo cơ chế fail-closed**) mà không bổ sung bất kỳ phụ thuộc runtime bên ngoài nào:

1. **Đồng nhất đóng gói và Registry:** Đưa `models_manifest.json` và `synapse.config.json` vào cả npm (`package.json`), wheel (`pyproject.toml`) và sdist (`MANIFEST.in`), phân giải tài nguyên đóng gói một cách tất định qua `resolve_packaged_resource_path` (`explicit_path` -> `_REPO_ROOT` -> `_TOOLS_ROOT` -> `importlib.resources`), kiểm chứng sự tương đương đủ 18 mô hình giữa mã nguồn, gói npm `.tgz` và cài đặt sạch `.whl` trong `tests/test_packaging_parity.py`, đồng thời gỡ bỏ cờ ghi đè `--cov-fail-under=65` khỏi `publish_npm.yml`.
2. **Đối chiếu Excel chi tiết từng ô:** Đối chiếu từng cột đã ánh xạ trong `_WRITTEN_TRACE_ROLES` theo từng `case_id` bên trong `compare_workbook_semantics`, trả về bản ghi có cấu trúc `cell_mismatches` (`{sheet, cell, row, case_id, role, expected, actual}`) và đánh trượt `reconciled`/`passed` ngay khi bất kỳ ô nào hoặc lượt ghi truy vết bị chặn bởi công thức phát sinh sai lệch.
3. **RC Manifest fail-closed và bảng tóm tắt CI trung thực:** Yêu cầu ánh xạ `producers` không rỗng bao phủ đủ mọi `REQUIRED_RC_PRODUCERS` ở chế độ chạy thật (không phải `offline`) cùng định danh build/run trùng khớp trên làn `release-candidate`; khớp đường dẫn thư mục shard tương đối với `--expected-shards`; điền đầy đủ producer gắn với môi trường staging trong `ci_quality_gates.yml`; và hiển thị trung thực `"Unverified"` / `"Not configured (unverified)"` bất cứ khi nào thiếu artifact của cổng tĩnh hoặc shard kỳ vọng.
4. **Xác thực SHA-256 tệp vật lý và tách biệt điểm đã kiểm chứng:** Bắt buộc định dạng 64 ký tự hex viết thường cho SHA-256 trong `release_pilot.py`, băm luồng tệp vật lý tại `artifact_path` trên đĩa (từng khối `65536` byte) để phát hiện sai lệch dù chỉ 1 byte hoặc tệp bị thiếu (`--verify-artifacts`), đồng thời tách rõ `verified_total` khỏi `audit_total` và `achieved_total`.
5. **Mã băm bộ đánh giá theo nội dung:** Băm payload chuẩn hóa của `tasks` (`task_id`, `category`, `prompt`, `expected_criteria`) và `rubric` trong `compute_dataset_digest` và `compute_rubric_digest`, từ chối manifest lệch mã băm (`manifest_digest_mismatch`) và xuất chỉ số theo từng nhóm (`plan`, `code`, `review`).
6. **Cổng bảo vệ phiên bản ma trận hỗ trợ:** Đồng bộ các hàng gói CLI `Verified` trong `docs/CLIENT_SUPPORT_MATRIX.md` lên `4.11.0`, giữ trung thực trạng thái `Configuration Only` / `Pending` cho các hàng IDE và trình đọc màn hình cho tới khi có biên nhận xác nhận trực tiếp từ người vận hành, và thực thi kiểm tra đồng bộ phiên bản hàng `Verified` trong `tools/core/check_version_sync.py`.

## Phương án thay thế và hệ quả

- **Bản vá tối thiểu (Bị loại):** Chỉ sửa `package.json` và kiểm tra truthy cho `producers` sẽ bỏ ngỏ bản cài wheel, truy vết từng ô Excel, checksum vật lý của bản thí điểm và sự sai lệch ở prompt/rubric.
- **Dịch vụ chứng thực bên ngoài (Bị loại):** Vi phạm ràng buộc thiết kế ưu tiên thư viện chuẩn và vận hành khép kín không mạng (`AGENTS.md` §0.3).
- **Hệ quả:** Toàn bộ lỗ hổng về phần mềm, đóng gói và kiểm định đều được đóng kín ở chế độ offline bằng các cổng unit test và mutation tất định; trong khi các nghi thức vận hành thực tế (`workflow_dispatch` trên staging, bản ghi chạy thật trên Codex host, ký duyệt VoiceOver/NVDA có giám sát và lượt chạy đánh giá LLM đa nhà cung cấp) vẫn giữ nguyên là hành động tường minh của người vận hành, không thể làm giả offline.

## Áp dụng và hoàn tác

Mọi tham số từ khóa tùy chọn mới (`expected_case_traces`, `require_producers`, `base_dir`, `verify_artifacts`, `rubric`) đều giữ nguyên tương thích ngược cho các caller hiện hữu. Các cờ CLI mới (`--expected-shards`, `--verify-artifacts`) đã được đồng bộ vào `tools/tools_schema.json`. Từng cột mốc có thể hoàn tác độc lập bằng hook rollback theo phạm vi đường dẫn mà không ảnh hưởng tới các phân hệ khác.
