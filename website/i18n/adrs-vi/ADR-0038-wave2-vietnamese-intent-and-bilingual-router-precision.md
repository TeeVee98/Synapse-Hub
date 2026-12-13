<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0038: Đợt 2 — Nhận diện ý định tiếng Việt, khử nhập nhằng bộ định tuyến song ngữ và đánh giá trên tập kiểm thử độc lập

- **Trạng thái:** Đã chấp nhận (Đạt chứng nhận DoD)
- **Ngày:** 2026-11-29
- **Kế hoạch nguồn:** `.synapse/plans/skill-audit-wave2-router-vi.md`
- **Người quyết định:** Synapse Hub Autonomous Agent Core & Đội ngũ Kỹ thuật
- **Kế thừa từ:** `docs/adr/ADR-0028-stdlib-vietnamese-nlp-and-calibrated-utterance-routing.md`

---

## Bối cảnh

Báo cáo kiểm toán skill của kho mã (`docs/reports/skill-audit-2026-11-29.vi.md`) xác nhận khả năng định tuyến lệnh gạch chéo chính xác `64/64` (`/<id>` trên 57 skill đã lập chỉ mục + 7 workflow trong `.agent/skills`), nhưng bộc lộ sự suy giảm độ chính xác mang tính hệ thống đối với các prompt tiếng Việt ngôn ngữ tự nhiên (`26/64` chính xác, `15/64` ra sai ID hoặc nhầm ID anh em, `23/64` không chọn được tuyến nào):

1. **Phân loại nhầm sang `INQUIRY` trước khi chấm điểm (`15/23` trường hợp bị rớt):** Các động từ kỹ thuật tiếng Việt tự nhiên (`tách`, `cách ly`, `định vị`, `khóa`, `rút gọn`, `thu hẹp`, `đối soát`, `đọc diff`, `truy ngược`, `đóng`, `lưu`, `phân shard`, `soạn`, `biên dịch`, `kiểm toán`, v.v.) bị thiếu trong các mẫu `classify_intent`, khiến nhiều tác vụ cần hành động bị loại xuống `INQUIRY` trước cả khi chấm điểm định tuyến.
2. **Xung đột từ đa nghĩa và lỗi biến dạng Telex trên tiếng Việt có dấu:** Việc mở rộng từ điển vô điều kiện gây hiện tượng cướp tuyến xuyên miền (`đăng nhập` kéo `mobile-appium-som` sang phiên xác thực, `giả lập mạng` kéo điều tiết CWV sang API mocking, `tạo dữ liệu`/`dữ liệu` kéo nạp dữ liệu PostgreSQL và kiểm định Excel sang sinh dữ liệu tổng hợp, `rà soát` kéo duyệt đặc tả BRD sang kiểm toán kho mã); đồng thời bước bung Telex làm hỏng từ tiếng Anh `"test"` thành `"tét"` ngay bên trong câu tiếng Việt đã có đủ dấu.
3. **Siêu dữ liệu đăng ký lỗi thời và loãng điểm chấm:** `tools/core/skill_utterances_registry.py` vẫn khai báo `60-Skill` / `3 local .agent/skills workflows` thay vì `64` tuyến; việc nối chuỗi song ngữ làm loãng điểm BM25/n-gram đơn ngữ; và xếp hạng khi có tệp đính kèm trước đó đã bỏ qua độ tương đồng câu lệnh đã hiệu chuẩn.

---

## Quyết định

Chúng tôi áp dụng **Nhánh B — Nhận diện ý định + Từ điển RDR + Khử nhập nhằng phát ngôn 64 tuyến + Hợp nhất điểm hai nhánh + Bộ chuẩn đánh giá độc lập (Held-Out Benchmark)**, tuân thủ tuyệt đối nguyên tắc không phụ thuộc thư viện ngoài (thuần thư viện chuẩn Python):

1. **Phân loại ý định kèm lớp bảo vệ câu hỏi khái niệm (`tools/core/skill_router.py`):** Mở rộng độ phủ động từ hành động/chẩn đoán tiếng Việt cả có dấu lẫn không dấu với `_IMPERATIVE_DIAGNOSTIC_LEAD` và `_CONCEPTUAL_INQUIRY_GUARD_RE` để các câu hỏi thuần khái niệm (`What is a test?`, `là gì`, `như thế nào`, `giải thích`, `tại sao`) vẫn giữ chặt nhãn `INQUIRY`.
2. **Từ điển miền theo luật Ripple-Down Rules (RDR) và lớp chặn Telex cho tiếng Việt có dấu (`tools/core/bilingual_intent_normalizer.py`):** Bổ sung cụm từ kỹ thuật đa từ tiếng Việt xuyên suốt cả 11 miền và 7 workflow của Hub, áp đặt 7 bộ lọc đồng âm theo ngữ cảnh RDR, và truyền `expand_guarded_telex=not has_raw_diacritics` để tiếng Việt có dấu bảo toàn nguyên vẹn các token tiếng Anh (`test`, `rest`, `list`) trong khi kiểu gõ Telex không dấu vẫn hoạt động bình thường.
3. **Danh bạ 64 tuyến và hợp nhất điểm hai nhánh cho chế độ có tệp / không tệp (`tools/core/skill_utterances_registry.py`, `tools/core/skill_router.py`):** Cập nhật tài liệu danh bạ lên 64 tuyến, tách bạch các phát ngôn tương phản trên 15 cặp dễ nhầm và 7 workflow, nâng cấp `CalibratedUtteranceRouterIndex.match_routes(..., raw_query=...)` lên cơ chế chấm điểm hai nhánh chuẩn hóa + nguyên bản, trộn độ tin cậy phát ngôn vào `_rank_file_matched_candidates`, và xuất hai cấu trúc `ViEvalCaseDTO` cùng `ViRouterEvalSummaryDTO`.
4. **Bộ đánh giá tiếng Việt độc lập (`tests/test_skill_router_vi_eval.py`):** Thiết lập bộ chuẩn 75 ca held-out (64 câu diễn đạt mới hoàn toàn với tỷ lệ trùng nguyên văn phụ lục `0/64` + 11 ca đối chứng gồm câu hỏi khái niệm, lệnh gạch chéo lạ và chuỗi rỗng), khẳng định `exact_accuracy >= 0.75`, `effective_accuracy >= 0.88`, tỷ lệ từ chối âm tính thật `100%`, và độ chính xác lệnh gạch chéo `64/64` trên cả hai chế độ không tệp và có tệp.

---

## Hệ quả

- **Tích cực:**
  - Độ chính xác chế độ không tệp trên tập held-out tăng từ **40.62% chính xác / 45.31% hiệu dụng** (`ddae98f`) lên **92.19% chính xác / 95.31% hiệu dụng** (`59/64` chính xác, `2` skill anh em chấp nhận được, `11/11` từ chối âm tính thật).
  - Độ chính xác chế độ có tệp trên tập held-out tăng từ **50.00% chính xác / 54.69% hiệu dụng** lên **95.31% chính xác / 98.44% hiệu dụng** (`61/64` chính xác, `2` skill anh em chấp nhận được, `0` lần từ chối sai, `11/11` từ chối âm tính thật).
  - Đã xác minh với `88 passed` trên toàn bộ bộ kiểm thử router/song ngữ/workflow, điểm đột biến trực tiếp đạt **90.0%** (`skill_router.py`, tiêu diệt 18/20) và **100.0%** (`bilingual_intent_normalizer.py`, tiêu diệt 1/1), `CERTIFIED_PURPLE` (`0` phát hiện lỗi), `/review --strict --strict-solo` (`APPROVED`, đối chiếu kế hoạch và nguồn gốc đạt `100%`), và `verify_all.py --mode hub --tier impact` (`100% DoD COMPLIANT`).
- **Đánh đổi:** Khi bổ sung skill hoặc workflow mới trong tương lai, cần duy trì sự đồng bộ giữa `SKILL_ROUTE_SPECS`, các bộ lọc đồng âm RDR và `HELD_OUT_POSITIVE_CASES` để bộ đánh giá độc lập luôn cân bằng trên mọi tuyến mà không học thuộc lòng các prompt chuẩn.
