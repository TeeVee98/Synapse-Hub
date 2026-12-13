<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0022: Nâng cấp đường ống suy luận AI và xác minh 6 tầng

- **Trạng thái:** Đã chấp nhận
- **Ngày:** 2026-11-25
- **Người quyết định:** Thế Vị (@TeeVee98), Hội đồng Đánh giá Kiến trúc QA Doanh nghiệp
- **Tham chiếu kế hoạch:** `implementation_plan_ai_reasoning_upgrade.md`

## 1. Bối cảnh và vấn đề cần giải quyết

Một đợt tự xác minh 6 tầng trên các bộ máy suy luận tất định và kiểm soát chất lượng AI của Synapse Hub (`fan_in = 23` trải dài qua `super_plan_engine.py`, `solo_runner.py`, `senior_code_review.py`, `self_evolving_loop.py` và 9 bộ kiểm thử) đã phát hiện 6 lỗ hổng về độ khớp quy tắc và độ chính xác của cảm biến:
1. **Thiếu miền trừu tượng Step-Back và lệch hướng dẫn chờ:** `tools/reasoning/step_back_engine.py` chưa có danh mục trừu tượng kiến trúc/xác minh (`HARNESS_VERIFICATION_ARCHITECTURE`) và vẫn phát sinh khuyến nghị chờ `network idle` vô điều kiện, mâu thuẫn với Quy tắc 1.3 trong `AGENTS.md`.
2. **Sai lệch giới hạn thử lại trong Self-Discover:** `tools/reasoning/self_discover_engine.py` bỏ sót bộ tăng trọng số cho nhóm kiến trúc/xác minh và phát ra ngưỡng thử lại `K <= 3` thay vì `K <= 2` (Quy tắc 1.13 trong `AGENTS.md`).
3. **Semantic Entropy thiếu kiểm chứng thực địa và nhiễu thương hiệu:** `tools/reasoning/semantic_entropy.py` mặc định đưa các truy vấn kho mã chưa khớp về trạng thái phân kỳ entropy cao (`SE = 1.0`) mà không kiểm tra tệp/biểu tượng vật lý trong kho mã, đồng thời đưa cả từ khóa thương hiệu `Synapse`/`Hub` vào mục tiêu tìm kiếm nhận thức.
4. **Phản biện đa vòng lặp nội dung y hệt nhau:** `tools/reasoning/prover_verifier_games.py` sinh ra cùng một chuỗi kiểm thử sức chịu đựng dự phòng qua cả 5 vòng `1..5` khi đánh giá các đặc tả quản trị như `AGENTS.md`.
5. **Báo động giả theo chuỗi con trong CoVe và điểm mù chỉ quét một lớp:** `tools/ai/cove_verifier.py` khớp theo chuỗi con (`post`, `add`, `timeout`), chỉ kiểm tra lớp đầu tiên `classes[0]` trong `INHERITANCE_INVARIANT`, và thiếu quy tắc AST kiểm tra `EXCEPTION_HYGIENE`.
6. **Cờ `--metric` bị bỏ qua trong TextGrad và vệ sinh ngoại lệ/đồng hồ của EvalRunner:** `tools/ai/textgrad_optimizer.py` phớt lờ cờ CLI `--metric`, phạt cả các đánh dấu `# synapse-ignore`, và có nguy cơ chèn `raise RuntimeError` vào các khối khởi tạo `except ImportError`; trong khi đó `tools/core/eval_runner.py` vẫn giữ các khối `except ...: pass` trần và đo thời lượng bằng đồng hồ hệ thống `time.time()`.

## 2. Các phương án đã cân nhắc và phán quyết

Lựa chọn **Nhánh B: Kiến trúc sạch (Clean Architecture)** (giữ nguyên hợp đồng mặc định tương thích ngược trên cả 7 bộ máy) thay vì Nhánh A (chỉ vá cục bộ `eval_runner.py`) hay Nhánh C (lập chỉ mục bằng daemon bất đồng bộ):

1. **Phán quyết 1 — Gia cố đồng bộ EvalRunner và TextGrad:**
   - Gỡ bỏ các khối `pass` trần và đánh dấu `# synapse-ignore` trong `tools/core/eval_runner.py`, thu hẹp phạm vi bắt lỗi khi cấu hình lại UTF-8 stdio về `(AttributeError, OSError, ValueError)` kèm log `logger.debug` rõ ràng, chuyển `duration_sec` sang dùng `time.monotonic()`, và bổ sung `resilience_metadata` (`clock_source`, `subprocess_timeout_sec`).
   - Kết nối cờ `--metric` (`all | clean-pom | resilience`) vào `TextGradOptimizer` và `evaluate_loss()`, tôn trọng đánh dấu `# synapse-ignore` mà không tính lỗi nghiêm trọng giả, sửa lỗi kiểm tra triệt tiêu giả `isinstance(stmt, ast.Assign)`, và bảo toàn cú pháp Python hợp lệ không gây crash trong `apply_textual_update()` đối với các khối bảo vệ `except ImportError`.
2. **Phán quyết 2 — Thăm dò AST kho mã có căn cứ trong Semantic Entropy:**
   - Bổ sung `_probe_repo_grounding()` thuần thư viện chuẩn vào `SemanticEntropyEngine`, giới hạn chặt trong các tệp manifest nhẹ (`tools/tools_schema.json`, `skills_index.json`, `AGENTS.md`) và tối đa `<= 5` tệp đích (trần đọc `< 64 KB`, không duyệt đệ quy toàn kho mã), giúp các prompt bám sát kho mã hội tụ ở mức `SE <= 0.50` trong khi vẫn khóa chặt các prompt mơ hồ ở `SE > 0.50` và giữ nguyên toàn bộ bộ kích hoạt cũ.
   - Lọc bỏ nhiễu thương hiệu `Synapse`/`Hub` khỏi `_generate_epistemic_search_plan()` mà vẫn bảo toàn khả năng trích xuất biểu tượng (`BasePage`, `EvalRunner`).
3. **Phán quyết 3 — Triển khai đủ 6 tầng ở phạm vi Tier-2 và chứng nhận độc lập:**
   - Bổ sung `HARNESS_VERIFICATION_ARCHITECTURE` và rào chắn chờ hữu hạn `waitForURL` / `waitForResponse` trong `StepBackEngine`; thêm bộ tăng trọng số kiến trúc/xác minh và đồng bộ ngưỡng `K <= 2` trong `SelfDiscoverEngine`; xoay vòng 5 vector tấn công riêng biệt `ROUND_STRESS_VECTORS` qua các vòng `1..5` trong `VerifierAgent.generate_attack()`; và nâng cấp `ChainOfVerificationEngine` với regex ranh giới từ/lời gọi hàm, kiểm tra đa lớp cho `INHERITANCE_INVARIANT` cùng quy tắc `EXCEPTION_HYGIENE`.

## 3. Xác minh thực nghiệm và ma trận kiểm thử đột biến

- **Bộ kiểm thử hồi quy:** `tests/test_ai_reasoning_6layer_upgrade.py` (từ TC-01 đến TC-06 phủ đủ 4 nhóm kịch bản Tích cực, Tiêu cực, Biên và Cờ CLI) cùng toàn bộ 9 bộ kiểm thử suy luận/AI/EvalRunner hiện có đều vượt qua (`100%` pass rate, không bỏ qua hay nới lỏng bất kỳ assertion nào).
- **Chất lượng gốc của EvalRunner:** `tools/core/eval_runner.py` đạt `100.0%` (`PASS`) trên `cove_verifier.py` và `10.0/10` (`loss == 0.0`) trên `textgrad_optimizer.py --metric all`.
- **Điểm tiêu diệt đột biến động theo phạm vi diff (`solo_runner.py --mutation --threshold 80.0`):**
  - `tools/reasoning/step_back_engine.py`: `100.0%` (`4/4` bị tiêu diệt)
  - `tools/reasoning/self_discover_engine.py`: `100.0%` (`7/7` bị tiêu diệt)
  - `tools/reasoning/semantic_entropy.py`: `94.1%` (`16/17` bị tiêu diệt)
  - `tools/reasoning/prover_verifier_games.py`: `100.0%` (`14/14` bị tiêu diệt)
  - `tools/ai/cove_verifier.py`: `95.0%` (`19/20` bị tiêu diệt)
  - `tools/ai/textgrad_optimizer.py`: `85.0%` (`17/20` bị tiêu diệt)
  - `tools/core/eval_runner.py`: `80.0%` (`16/20` bị tiêu diệt)

## 4. Hệ quả

- **Tích cực:** Mọi bất biến Guide được công bố trên cả 6 tầng suy luận/xác minh AI nay đều ánh xạ trực tiếp tới một cảm biến (Sensor) tất định, dựa trên AST, không còn báo động giả do khớp chuỗi con, không còn nuốt ngoại lệ, và không phá vỡ bất kỳ caller nào (`fan_in = 23` được bảo toàn).
- **Đánh đổi:** `_probe_repo_grounding()` chủ động giới hạn phạm vi quét ở các tệp manifest cấp cao nhất và các thư mục `tools/*` tiêu chuẩn (`<= 5` tệp, `< 64 KB`) để giữ độ trễ CLI dưới 25ms; các prompt tham chiếu tới đường dẫn lồng sâu không theo chuẩn sẽ cần truyền đầu vào tường minh qua `--hypotheses-file`.
