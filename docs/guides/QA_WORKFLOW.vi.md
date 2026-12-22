<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Lập kế hoạch, chạy kiểm thử và phân tích lịch sử với Synapse Hub

Mở thư mục gốc của dự án tin cậy đã có Python 3.10 trở lên và pytest hoặc Playwright. Nếu dùng bản mã nguồn trên Windows trước khi phát hành, thay `synapse-hub` bằng `node "D:\Synapse Hub\bin\agent-qa.js"`. Xem thêm [ADR-0083](../adr/ADR-0083-project-qa-workflow.md) và [ADR-0084](../adr/ADR-0084-case-evidence-and-release-decisions.md).

## Từ thay đổi mã nguồn đến bằng chứng xác minh

```sh
synapse-hub qa plan tests --changed src/cart.py --env linux-py312
synapse-hub qa run tests --changed src/cart.py --env linux-py312 --timeout 120 --json
synapse-hub qa review
synapse-hub qa history --env linux-py312 --limit 30 --json
```

- `plan` chỉ xem thứ tự ưu tiên theo tệp và từng ca (`cases`), không chạy test và không ghi tệp. Dùng lặp lại `--changed` cho từng tệp thay đổi. Mặc định Hub quét trong `tests`. Tệp ưu tiên thấp vẫn được giữ lại và chạy đầy đủ.
- `run` tính lại kế hoạch, chạy lần lượt từng tệp (mặc định 120 giây/tệp), ghi báo cáo schema 2 bất biến theo cơ chế nguyên tử và cập nhật chỉ mục `.synapse/runtime/qa/history.sqlite3`. Hub chạy pytest cho `test_*.py`, `*_test.py` và Playwright cài trong dự án cho `.spec.ts`, `.spec.js`, `.spec.mjs`, `.spec.mts`.
- `review` đọc được cả báo cáo cũ schema 1 và báo cáo mới schema 2 (kèm `project`, `env`, `revision`, `producer`, `trust`, `payload_digest`, `attempts` từng ca và `runner_duration_ms` tách riêng khỏi thời lượng JUnit).
- `history` xem lịch sử chạy và độ ổn định từng ca. Thao tác đọc không tạo thư mục `.synapse/` và không chạy test. Hỗ trợ `--case`, `--env`, `--limit` và đường dẫn tùy chọn.

## Ghi nhận nguyên nhân và ví dụ bị từ chối

Thay `RUN_ID`, đường dẫn và mã `CASE_ID` bằng dữ liệu thật từ báo cáo.

```sh
synapse-hub qa feedback RUN_ID --test tests/test_cart.py --label defect
synapse-hub qa feedback RUN_ID --test tests/test_cart.py --case CASE_ID --label defect --json
synapse-hub qa plan tests --env linux-py312
synapse-hub qa run tests/test_cart.py --env linux-py312
```

Chọn `defect` (+100), `flaky` (+20) hoặc `environment` (+10). Thay đổi liên quan cộng 50, tệp/ca lỗi cộng 40, bị chặn cộng 15 trong cửa sổ 30 lần chạy gần nhất. Gửi lại cùng nhãn là idempotent và không ghi đè kết quả gốc.

Ví dụ bị từ chối: truyền `--case fake_case_123`, chọn ca đã đạt, gửi nhãn xung đột, đường dẫn thoát dự án (`../escape.py`), hoặc `--limit 0` đều trả mã thoát `2` kèm thông báo lỗi rõ ràng và không thay đổi dữ liệu đã lưu.

## Cách đọc định danh ca và chỉ số ổn định

- **Định danh ca (`v1`).** Kết hợp dự án, engine, đường dẫn tương đối chuẩn hóa, suite/class, tên test, token tham số ẩn danh và `repeat_index`. Tham số trong ngoặc vuông `[...]` được băm bằng HMAC-SHA256 với khóa dự án (`.synapse/runtime/qa/.identity.key`) trước khi rút gọn nhãn hiển thị để không lộ dữ liệu nhạy cảm hay log lỗi trong JSON và SQLite.
- **Nhóm so sánh và ngưỡng.** Độ ổn định tính trên các lượt chạy đầu (`attempt == 1`) trong cùng nhóm `(case_id, env, revision, trust)`. Cần ít nhất **10** lượt đầu hợp lệ: 9 lượt vẫn là `insufficient`; 10 lượt lỗi liên tiếp là `persistent_failure`; từ 2 lỗi và 2 lần đảo trạng thái trên 10+ lượt là `suspected_flaky`; 1 lần chuyển đạt sang lỗi là `deterministic_regression`. Kết quả luôn kèm `support`, `flips`, khoảng tin cậy Wilson 95% (`wilson_low`, `wilson_high`), `p50_ms`, `p95_ms`, `timing_samples` và `retry_conflicts`.
- **Retry và chống bỏ test.** Một lần lỗi luôn thắng dù lần thử lại sau đạt hay mã thoát tiến trình bằng `0`. Lượt retry không làm tăng `support`. Hệ thống không tự quarantine hay ẩn test (`quarantined` luôn là `false`).
- **Dữ liệu thiếu hoặc sai.** Thiếu `time` được giữ là `null`; `NaN`, `Inf`, thời gian âm, XML quá 8 MiB hoặc ca trùng không phân biệt được bị đánh dấu `blocked`.

## Tích hợp quy trình hợp nhất (`/manual` và `/solo`)

Các workflow dùng chung `.synapse/runtime/qa/` và một cơ sở dữ liệu SQLite duy nhất qua `tools/orchestration/qa_workflow_bridge.py` với phân quyền rõ ràng (`read`, `link`, `ingest`, `annotate`, `execute`):

- **`/manual`:** Liên kết hai chiều yêu cầu và mã test thủ công với các `CaseKey` automation (kể cả biến thể tham số) sau khi được phê duyệt. Báo cáo rõ liên kết chưa khớp, mơ hồ hoặc khác dự án. Kết quả automation đạt không tự đổi kết quả kiểm thử thủ công.
- **`/solo`:** Tự động ghi nhận bằng chứng JUnit có cấu trúc từ lần chạy Green vào lịch sử mà không chạy lại test lần hai. Các pha `red`, `mutation`, `control`, `diagnostic` được gắn cờ loại trừ để không làm sai thống kê lỗi sản phẩm. Nếu thiếu hoặc hỏng artifact JUnit, hệ thống ghi `evidence_gap` rõ ràng.

## Học thích ứng và gợi ý rủi ro cho `/super-plan` (`qa learn`)

```sh
synapse-hub qa learn --env linux-py312 --mode shadow --json
synapse-hub qa learn --env linux-py312 --promote --json
synapse-hub qa learn --rollback --json
```

1. **Tập huấn luyện theo thời gian (`qa_dataset.py`).** Đặc trưng nhân quả trước khi chạy (`impacted`, `prior_fail_rate`, `prior_flake_rate`, `recency_decay`, `prior_duration_log`, `prior_defect_rate`, `prior_support_log`) chỉ được lấy từ các lần chạy trước đó, gom nguyên cụm theo build `(run_id, revision)` và chỉ nhận nhãn phản hồi được xác nhận trước mốc `cutoff`. Ca lỗi chưa có nhãn giữ `label=None` (không bị ép thành `0`), đồng thời loại trừ retry, pha loại trừ `/solo` và dữ liệu không tin cậy.
2. **Ngưỡng chạy thử trước khi bật chính thức (`qa_rank.py`).** Mô hình được lưu thuần dữ liệu JSON trong `.synapse/runtime/qa/models/` có kiểm tra `artifact_digest` SHA-256. Chỉ được chuyển sang `active` khi đạt tối thiểu **500** mẫu có nhãn, **50** mẫu lỗi xác nhận, **3** cửa sổ validation xuôi thời gian (mỗi cửa sổ `>= 10` mẫu dương tính), tăng trung bình tối thiểu **+5 điểm phần trăm** recall lỗi trong 20% thời gian đầu, Brier score `<=` đường cơ sở quy tắc đã hiệu chuẩn, không có mẫu số rỗng và dưới **2** cửa sổ suy giảm.
3. **Ví dụ bị từ chối.** Truyền `--promote` khi chưa đủ điều kiện sẽ giữ nguyên chế độ `shadow` và liệt kê rõ `ineligible_reasons`. Truyền `--min-samples 0`, `--min-positives 0`, hoặc `--mode` sai sẽ trả mã thoát `2`.
4. **Xếp hạng tư vấn & khôi phục.** `qa plan` giữ nguyên thứ tự quy tắc v7.1.0 ở chế độ `rules` và `shadow`, kèm giải thích `risk_order`, `contributions`, `prior_rules_rank` và `shadow_rank`. Ở chế độ `active`, mọi tệp được chọn vẫn chạy đầy đủ. Tệp trọng số hỏng hoặc trôi dạt (`>= 2` cửa sổ suy giảm) tự động quay về quy tắc cũ; có thể rollback thủ công bằng `qa learn --rollback --json` hoặc xóa `.synapse/runtime/qa/models/`.
5. **Tích hợp `/super-plan`.** `super_plan_routing.consult_qa_planning_risk` chỉ đọc lịch sử và mô hình theo phạm vi (`runner_invocations: 0`, không ghi `.synapse/`), gắn `qa_planning_risk` vào kết quả `route` mà không bao giờ hạ ngưỡng rủi ro kiến trúc hoặc bỏ kiểm thử bắt buộc.

## Phân tích lỗi thông minh, `/debug` và `/review` (v7.3.0)

```sh
synapse-hub qa review RUN_ID --json
synapse-hub qa feedback RUN_ID --cluster CLUSTER_ID --label product --reviewer qa-lead --json
synapse-hub qa feedback RUN_ID --cluster CLUSTER_ID --label automation --reviewer qa-lead --supersedes TRIAGE_ID --json
```

1. **Thu tín hiệu chẩn đoán đã khử nhạy cảm (`qa_evidence.py`, `qa_execution.py`).** Trước khi xóa JUnit XML tạm thời, các lượt lỗi chỉ trích xuất trường nằm trong danh sách cho phép (`family`, `frame_hash`, `frame_token`, `locator_fingerprint` HMAC, `request_signature` chuẩn hóa, `assertion_signature`, `env_health`, `step_token`, `component`). Tên tham số gốc, thông điệp lỗi, HTML, URL, thông tin xác thực và header tuyệt đối không lưu vào JSON hay SQLite. Dữ liệu tùy chọn thiếu sẽ hạ về `unknown`.
2. **Gom cụm sự cố và quy chiếu nguyên nhân (`qa_diagnosis.py`).** Các ca lỗi liên quan được gom theo `(build, env, component, frame_hash, step_token)`; sự cố hạ tầng diện rộng cùng `(build, env, env_health)` được hợp nhất qua nhiều thành phần. Chỉ dùng 5 nhóm: `product`, `automation`, `environment`, `data` và `unknown`. Độ chập chờn (`flakiness_state`) tách biệt độc lập với nguyên nhân lỗi. Bằng chứng mâu thuẫn hoặc thiếu dữ liệu sẽ trả về `unknown` kèm `alternates`. Hệ thống không bao giờ quy trách nhiệm cá nhân.
3. **Sổ cái sửa nhãn nối tiếp (`triage_ledger.jsonl`).** `qa feedback` hỗ trợ `--test`, `--case`, hoặc `--cluster`, ghi rõ người duyệt (`--reviewer`), giữ nguyên dự đoán ban đầu (`predicted_category`, `predicted_confidence`), và xuất precision/recall kèm khoảng tin cậy Wilson 95%, tỷ lệ abstention và overturn trong `qa review`. Gửi lại giống hệt là idempotent. Đổi nhãn xung đột bắt buộc phải truyền `--supersedes TRIAGE_ID`, giữ nguyên kết quả lần chạy gốc và cập nhật thứ tự ưu tiên tương lai cũng như nhãn quan sát (shadow) cho chính sách phát hành.
4. **Ví dụ bị từ chối.** Gửi nhãn xung đột không có `--supersedes`, truyền `--cluster` hoặc `--supersedes` không tồn tại, `--reviewer` rỗng, nhãn không hợp lệ, hoặc thiếu cả `--test` và `--cluster` đều trả mã thoát `2` và không sửa dữ liệu.
5. **Tích hợp `/debug` và `/review`.** `workflow_cli.submit_debug_qa_feedback` (cùng các tham số `qa_*` tùy chọn trên `run_debug_workflow`) chỉ ghi nhãn đã xác nhận dưới quyền `annotate`, giữ phỏng đoán ở dạng đề xuất và lưu lần tái hiện lỗi riêng (`exclude_from_product_stats: true`). `senior_code_review.collect_qa_review_attachment` (cùng `evaluate_review(..., attach_qa_evidence=True)`) dùng chung đường đọc chỉ đọc của `synapse_qa_review` (`runner_invocations: 0`, không ghi `.synapse/`), trích dẫn đúng mã lần chạy một lần, báo rõ thiếu bằng chứng (`stale`, `mismatch`, `missing`, `incomplete`), và không bao giờ biến kết quả review code thất bại thành `APPROVED`.
6. **Quay lui vận hành.** Khi cần ẩn gợi ý mà vẫn giữ triage thủ công và lịch sử gốc, chỉ cần bỏ qua trường `diagnoses` / `diagnosis_quality` (hoặc không truyền `attach_qa_evidence=True`) và tiếp tục gắn nhãn thủ công bằng `qa feedback --test ... --label defect|flaky|environment`.

## Khôi phục, CI và AI

Nếu tệp chỉ mục `.synapse/runtime/qa/history.sqlite3` bị xóa hoặc hỏng, dựng lại nguyên tử từ các báo cáo JSON hợp lệ, tệp `.label` và `trace_links.json`:

```sh
synapse-hub qa history --rebuild --json
```

Báo cáo cũ schema 1 vẫn đọc được trực tiếp ở cấp tệp. Khi cần quay về chế độ cũ, có thể xóa chỉ mục SQLite tạm thời và dùng `qa review` trên các báo cáo đã lưu.

Cả sáu lệnh (`plan`, `run`, `review`, `feedback`, `history`, `learn`) đều hỗ trợ `--json`. `run` và `review` trả `0` khi đạt, `1` khi có lỗi, `2` khi bị chặn hoặc đầu vào sai. `plan`, `feedback`, `history` và `learn` trả `0` khi thành công và `2` khi lỗi đầu vào.

Công cụ MCP chỉ đọc `synapse_qa_review` nhận `{}` hoặc `{"run_id":"RUN_ID"}` và hỗ trợ cả schema 1 lẫn schema 2 trong phạm vi workspace hiện tại (`SYNAPSE_PROJECT_ROOT`), không chạy test, không dựng lại chỉ mục và không sửa nhãn.
