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

## Tự động sửa lỗi định vị có kiểm soát (v7.4.0)

Nếu cài từ các gói tách riêng, hãy giải nén `optional.zip` vào cùng thư mục với `core.zip` trước khi dùng `--heal`. Bản cài đầy đủ đã bao gồm tính năng này.

```sh
synapse-hub qa run tests --heal local --heal-authority local-only --json
synapse-hub qa run tests --heal draft-pr --heal-authority none --json
```

1. **Giới hạn ứng viên locator (`qa_locator.py`).** Chỉ hỗ trợ Page Object đã duyệt của Playwright (`playwright`) và pytest-Playwright (`pytest-playwright`) khi chẩn đoán là `automation` và dữ liệu DOM đã được che dấu nhạy cảm từ lần tái hiện tin cậy. Chỉ được sửa đúng một literal locator duy nhất và phải giữ nguyên toàn bộ assertion nghiệp vụ. Các phần tử mơ hồ, ẩn/vô hiệu hóa, tệp `BasePage` dùng chung, tệp test spec, diff tùy ý, click cưỡng bức (`force`), `sleep`/`waitForTimeout`, XPath vị trí, DOM chứa HTML thô/thông tin xác thực và driver không hỗ trợ đều bị từ chối.
2. **Tái hiện và xác minh cô lập 5 pha (`qa_repair.py`).** Mỗi thử nghiệm sao chép fixture tin cậy sang thư mục tạm do `ExecutionSandbox` (có WAL dọn dẹp khi sập) quản lý cùng thư mục dữ liệu riêng cho từng pha: tái hiện đúng chữ ký lỗi gốc, áp dụng bản vá trong bản sao, đạt 2 lần chạy sạch, đạt các test lân cận và đảm bảo ca đối chứng trạng thái nghiệp vụ sai vẫn bắt được lỗi. Timeout và lỗi hạ tầng trả `INFRA_ERROR`, không giả làm lỗi gốc và không ghi phiếu học ADR-0079.
3. **Đề xuất bản vá và PR nháp tùy chọn (`qa_proposal.py`).** `qa run` mặc định `--heal off` và `--heal-authority none`, giữ nguyên báo cáo `<run_id>.json` bất biến và kết quả lỗi ban đầu. Khi bật tùy chọn, chỉ thử nghiệm đã xác minh mới tái sử dụng `heal_pr_automator.generate_pr_draft` để tạo nhánh theo phạm vi (`qa-heal/<sha>/<patch>`) và bản vá cục bộ tại `.synapse/runtime/qa/proposals/`. Mở PR nháp bắt buộc có quyền `HealAuthority` đúng dự án và remote đã cấu hình (chỉ `draft=True`, tuyệt đối không tự merge).
4. **Ví dụ bị từ chối.** Truyền `--heal auto-merge` hoặc `--heal-authority admin` trả mã thoát `2`. Truyền `--heal draft-pr` khi thiếu quyền, sai dự án hoặc chưa có remote sẽ hạ về `local_patch_only` và không gọi remote. Thử nghiệm chưa xác minh hoặc chẩn đoán khác `automation` không tạo bản vá và không mở PR.
5. **Quay lui vận hành.** Giữ mặc định `--heal off`, xóa các bản vá nháp trong `.synapse/runtime/qa/proposals/`, đóng PR nháp và giữ nguyên báo cáo lỗi gốc. Nếu thử nghiệm bị ngắt giữa chừng, khôi phục và dọn thư mục tạm bằng `qa_repair.recover_crashed_trials(wal_path)`.

## Tính đúng đắn, an toàn sửa lỗi và cổng sẵn sàng v7.5.0 (v7.4.1–v7.4.2)

1. **Tính đúng đắn và an toàn sửa lỗi (`M23A–M23I`).** Hợp nhất nhãn triage giữ đúng một quyết định hiệu lực và không làm sống lại nhãn đã bị thay thế (`qa_diagnosis.py`, `qa_dataset.py`). Nhận diện flaky chỉ gom các lần chạy tương thích cùng dự án/môi trường/phiên bản/mức tin cậy (`qa_stability.py`). Cửa sổ đánh giá tương lai tách biệt bản dựng và commit để chặn rò rỉ nhãn tương lai (`qa_dataset.py`). Recall theo ngân sách thời gian chỉ tính lỗi thực sự hoàn tất trong thứ tự chạy theo tệp (`qa_rank.py`). Tên ca kiểm thử riêng tư được che bằng HMAC trước khi xuất (`qa_case.py`). Kiểm tra locator trên trình duyệt ép duy nhất chính xác, đúng frame và component (`qa_locator.py`). Đề xuất gắn bản vá với commit gốc, mã băm tệp và vùng dòng sửa (`qa_proposal.py`). Ca đối chứng âm tính bắt buộc thất bại đúng assertion nghiệp vụ; mọi nguyên nhân sai, sửa assertion hoặc mã nguồn cũ đều không ghi phiếu ADR-0079 (`qa_repair.py`).
2. **Bảo mật và khả năng bảo trì (`M23J–M23O`).** `qa_history.py` dùng truy vấn SQL tĩnh có tham số (sạch cảnh báo Bandit `B608`, không dùng `# nosec`). Bảy hàm vượt ngưỡng trong `qa_dataset.py`, `qa_evidence.py`, `super_plan_routing.py`, `solo_phase_certifier.py`, `workflow_cli.py`, `qa_repair.py` và `qa_proposal.py` đã được tách helper dưới 100 dòng mà vẫn giữ nguyên hành vi.
3. **Đánh giá thực địa và cổng sẵn sàng (`M23P–M23S`).** Chạy các công cụ chỉ đọc sau trước khi mở v7.5.0 (`M24`):

```sh
python tools/report/qa_learning_pilot.py --manifest .synapse/runtime/qa-readiness/learning.json --json
python tools/report/qa_diagnosis_pilot.py --manifest .synapse/runtime/qa-readiness/diagnosis.json --json
python tools/report/qa_healing_pilot.py --manifest .synapse/runtime/qa-readiness/healing.json --json
python tools/report/qa_readiness.py --evidence .synapse/runtime/qa-readiness/manifest.json --require-ready --json
```

`qa_readiness.py` chỉ trả `0` khi đạt `READY`, trả `1` khi `HOLD` (thiếu dữ liệu thật, dữ liệu giả lập, hết hạn, checkout bẩn hoặc chưa đủ chữ ký), trả `3` khi `DENY` (lỗi đã xác nhận, job bị bỏ qua, cảnh báo mở hoặc sai commit) và trả `2` khi manifest lỗi.

## Chạy kiểm thử phân tán ở chế độ thử nghiệm

[English](../guides/QA_WORKFLOW.en.md)

Mặc định các tệp vẫn chạy tuần tự. Ngoại lệ phát hành v7.5.0 chỉ áp dụng cho chế độ `shadow` khi người dùng chủ động đối chiếu kết quả pytest có chữ ký giữa các máy tin cậy. M23S vẫn ở trạng thái HOLD và phải đạt READY trước khi dùng kết quả phân tán làm kết quả chính thức. Kết quả thử nghiệm không cấp quyền phê duyệt, không ghi vào lịch sử chạy tuần tự và không bật tự sửa lỗi.

### Chuẩn bị lượt chạy

Dùng CLI từ nhánh này. Bắt đầu tại thư mục gốc Git sạch với ít nhất hai tệp pytest độc lập trong `tests/`. Đưa `.synapse/` và bộ nhớ đệm Python vào danh sách Git bỏ qua. Các máy cần cùng commit, cùng nội dung tệp được Git theo dõi, hệ điều hành, Python và phiên bản thư viện đã khóa. Dùng trình quản lý bí mật để cấp cùng một khóa riêng `SYNAPSE_QA_KEY` dạng hex từ ít nhất 32 byte ngẫu nhiên cho mỗi máy. Tách khóa theo dự án. Ai giữ khóa đều ký được kết quả. Không ghi khóa vào câu lệnh, nhật ký hoặc gói kết quả.

Để thử trên một máy, chạy lần lượt các lệnh sau trong cùng thư mục dự án. Mỗi lần thử lại, thay `trial` bằng tên mới ở cả bốn lệnh.

```sh
synapse-hub qa run tests --distributed trial --project demo --workers 2 --json
synapse-hub qa worker --distributed trial --project demo --slot 1 --json
synapse-hub qa worker --distributed trial --project demo --slot 2 --json
synapse-hub qa run --distributed trial --project demo --merge --json
```

Khi dùng nhiều máy, chạy lệnh đầu trên máy điều phối. Chuyển `.synapse/runtime/distributed/trial/state.json` qua kênh đã xác thực đến đúng đường dẫn tương đối đó trên mỗi máy chạy test. Mỗi máy chỉ chạy lệnh ứng với số thứ tự được giao. Chuyển `worker-1.json` và `worker-2.json` về cùng thư mục trên máy điều phối trước khi chạy lệnh cuối. Nếu số nhóm việc ít hơn số máy, dùng số `slots` trả về. Muốn xác minh hai máy độc lập, cần thêm bằng chứng từ CI.

### Đọc biên nhận và khôi phục

Kiểm tra `manifest_id` trùng nhau. Mã 0 ở worker chỉ xác nhận đã giao kết quả. Khi hợp nhất, `received` là số tệp đã nhận và `missing` là số tệp còn thiếu. Mỗi lượt thử ghi đường dẫn, mã ca kiểm thử, mã tham số, số thứ tự và kết quả. Thiếu tệp sẽ chặn cả lượt chạy. Lần chạy lại thành công vẫn giữ lỗi cũ. Ca bị bỏ qua không được tính là đạt. Lệnh hợp nhất trả mã 0 khi đạt, 1 khi có lỗi và 2 khi bị chặn hoặc đầu vào sai.

Với cùng khóa và trạng thái trên, lệnh sau bị từ chối với mã 2 vì số thứ tự bắt đầu từ 1.

```sh
synapse-hub qa worker --distributed trial --project demo --slot 0 --json
```

Nếu thiếu kết quả, chuyển lại đúng tệp đã ký trước khi hết hạn. Giữ nguyên tệp khi có xung đột. Khi gặp `stale_base`, đổi mã nguồn, hủy hoặc hết hạn, hãy dừng các máy chạy test, giữ bằng chứng cũ và tạo lượt mới. Để quay về chạy tuần tự, dùng `synapse-hub qa run tests --json`.

Khi chủ động dùng `/teamwork`, chạy `synapse-hub lab teamwork --manifest .synapse/team.json --json` với tệp JSON chứa `"kind": "qa-shadow-v1"`, `"action": "plan"`, `"project": "demo"`, một `run_id` mới và `"tests": ["tests"]`. Chạy các lệnh worker với mã đó. Đổi hành động thành `merge`, bỏ trường `tests` và chạy lại lệnh teamwork. Xem `team_evidence` để đối chiếu SHA và kiểm tra đã đủ kết quả chưa. Tách việc sửa mã và phân công tác tử sang worktree riêng. Sau khi tích hợp mã phải chạy lại. Mặc định `/solo` không khởi tạo các worker này.

## Trí tuệ QA chia sẻ (v7.6.0)

[English](../guides/QA_WORKFLOW.en.md)

Dùng `qa sync` để liên kết workspace cục bộ với dịch vụ bằng chứng chia sẻ có xác thực theo dự án (`tools/orchestration/qa_service.py`), đẩy outbox ngoại tuyến theo kiểu idempotent, kéo sự kiện từ xa, dựng lại projection `ReplicaState` giao hoán, và tổng hợp tóm tắt tri thức có thời hạn `KnowledgeView` (`qa_knowledge.py`). Lệnh xem trạng thái trên workspace chưa liên kết không tạo tệp trong `.synapse/`. Nhật ký thô, dữ liệu khách hàng, thông tin xác thực và mã nguồn bản vá tạm thời đều bị từ chối trước khi vào outbox.

### Điều kiện tiên quyết và ví dụ chạy

Cấp khóa ký theo dự án qua `SYNAPSE_QA_SYNC_KEY` (ít nhất 32 byte ngẫu nhiên dạng hex) và khóa sao lưu dịch vụ qua `SYNAPSE_QA_SERVICE_KEY`.

```sh
synapse-hub qa sync --action status --json
synapse-hub qa sync --action bind --project alpha --service-dir /secure/qa-svc --principal alice --key-id ak1 --json
synapse-hub qa sync --action sync --json
synapse-hub qa sync --action knowledge --json
```

### Trường hợp bị từ chối, diễn giải bằng chứng và khôi phục

Chạy `synapse-hub qa sync --action push --json` khi thiếu `SYNAPSE_QA_SYNC_KEY`, hoặc truy cập chéo dự án, sẽ thất bại an toàn với mã thoát `2` (hoặc `PermissionError` tại dịch vụ). Một `ReplicaState` có `pending > 0`, `conflicts > 0`, `cursor < watermark` hoặc `stale: true` không đủ điều kiện xác nhận phát hành (`can_attest_release` trả `False`).

Khi đính chính nhãn phân loại (`product` sang `environment`) hoặc ghi nhận `tombstone`, các bản ghi `KnowledgeView` phái sinh sẽ bị thu hồi (`withdrawn` tăng) mà không thay đổi kết luận bất biến của lượt chạy cũ. Để khôi phục khi projection cục bộ lỗi, chạy `synapse-hub qa sync --action rebuild --json`, hoặc khôi phục dịch vụ trung tâm từ snapshot có chữ ký kèm tệp đuôi `events.jsonl`. Khi cần tạm dừng đồng bộ, ngừng gọi `qa sync` và giữ nguyên các báo cáo bất biến cục bộ.

## Trung tâm chỉ huy chất lượng (v7.7.0)

[English](../guides/QA_WORKFLOW.en.md)

Dùng `qa dashboard` để xuất hoặc kiểm tra khung nhìn chỉ đọc `QualityView` (`tools/orchestration/qa_view.py`) và báo cáo HTML độc lập `DashboardResult` (`tools/dashboard/serve_dashboard.py`) cho cả workspace ngoại tuyến lẫn dịch vụ `SharedEvidenceService` có xác thực. Bảng điều khiển tuyệt đối không có thao tác ghi qua HTTP hay MCP, thoát ký tự HTML với nhãn chưa tin cậy, và không tạo tệp dưới `.synapse/` khi đọc cục bộ.

### Điều kiện tiên quyết và ví dụ chạy

Với chế độ cục bộ ngoại tuyến, chạy trực tiếp tại thư mục dự án (không cần dịch vụ nền). Với chế độ nhóm, liên kết trước bằng `qa sync --action bind` và cấp biến môi trường `SYNAPSE_QA_SYNC_KEY` (cùng `SYNAPSE_QA_SERVICE_KEY`).

```sh
synapse-hub qa dashboard --json
synapse-hub qa dashboard --engine pytest --status failed --page 1 --page-size 25 --json
synapse-hub qa dashboard --export qa-dashboard.html --json
```

### Trường hợp bị từ chối, diễn giải bằng chứng và khôi phục

Truyền tham số phân trang sai như `synapse-hub qa dashboard --page 0 --json` trả mã thoát `2`. Trên máy chủ loopback có xác thực, mọi lệnh ghi (`POST`/`PUT`/`DELETE`/`PATCH`) trả `405 Method Not Allowed`, thiếu/sai token trả `401`, và tài khoản chéo dự án hoặc đã thu hồi nhận ngay `403` với không dòng dữ liệu nào trên cả trang tổng quan lẫn deep link.

Luôn đối chiếu `watermark`, `total_cases` (bằng `passed + failed + skipped + blocked`), `missing_timing_samples`, `unknown_counts`, tử số/mẫu số độ chập chờn và hiệu chuẩn rủi ro, cùng `incomplete`. Khi `stale: true` (hoặc banner HTML hiển thị `data-stale="true"`), không xác nhận phát hành. Để khôi phục, chạy `synapse-hub qa sync --action sync --json` (hoặc `rebuild`) rồi xuất lại bằng `qa dashboard --export ...`.

## Tự động hóa vòng đời lỗi (v7.8.0)

[English](../guides/QA_WORKFLOW.en.md)

Dùng `qa defects` để kiểm tra, tạm dừng, tiếp tục, đối soát thủ công và đồng bộ các liên kết Jira khử trùng lặp `IssueLink` (`tools/orchestration/qa_issues.py`) cùng biên lai kiểm thử lại gắn SHA bản vá `RetestReceipt` (`tools/orchestration/qa_lifecycle.py`). Tạo bug tái sử dụng `JiraClient`, ẩn dữ liệu bí mật/PII trước khi gửi, tuần tự hóa tạo đồng thời theo dấu vân tay cụm lỗi và tìm kiếm theo correlation token sau timeout mơ hồ trước khi tạo ticket mới.

### Điều kiện tiên quyết và ví dụ chạy

Lệnh đọc trạng thái hoạt động ngoại tuyến và không tạo tệp dưới `.synapse/`. Khi đồng bộ với sandbox Jira, truyền `--project` và cấu hình `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN` (hoặc `JIRA_PAT`).

```sh
synapse-hub qa defects --action status --json
synapse-hub qa defects --action sync --project demo --json
synapse-hub qa defects --action pause --json
```

### Trường hợp bị từ chối, diễn giải bằng chứng và khôi phục

Truyền giới hạn poll không hợp lệ như `synapse-hub qa defects --action status --poll-limit 0 --json` trả mã thoát `2`. Bước đóng lỗi luôn fail-closed (`outcome: "blocked_for_review"`, `transition_applied: ""`) khi thiếu hoặc lệch `fix_sha`, độ tin cậy thấp, còn xung đột chưa xử lý, `QualityView` cũ/chưa đủ dữ liệu hoặc thiếu test bị ảnh hưởng (`partial_retest`). Sự kiện webhook thiếu/sai chữ ký bị từ chối trước khi ghi trạng thái.

Kiểm tra `links`, `by_state`, `retests`, `paused`, `manual_overrides` và `blocked_reasons` trước khi tin cậy trạng thái ticket. Khi timeout tạo ticket không xác minh được phía Jira, liên kết dừng ở `reconcile_required` (`issue_key: null`) để tránh tạo trùng. Để khôi phục, tạm dừng bằng `qa defects --action pause --json`, kiểm tra key trên Jira, gắn thủ công qua `qa defects --action reconcile --fingerprint OCC_ID --issue-key DEMO-1 --json`, rồi mở lại bằng `--action resume`.

## Học từ sự cố thực tế (v7.9.0)

[English](../guides/QA_WORKFLOW.en.md)

Dùng `qa incident` để kiểm tra, tiếp nhận, bật/tắt công tắc dừng, cách ly và thu hồi dữ liệu phái sinh từ bản ghi sự cố đã làm sạch `Incident` (`tools/orchestration/qa_incidents.py`), bằng chứng hồi quy red/green/mutation `RegressionProof` (`tools/orchestration/qa_regression.py`) và đề xuất bản nháp `CoverageLink` (`tools/orchestration/qa_proposal.py`). Dữ liệu khách hàng được thay bằng fixture tổng hợp tất định; trường lạ, bí mật, văn bản thực thi, payload quá lớn và replay trực tiếp vào production đều bị từ chối fail-closed; chỉ mục bao phủ chỉ cập nhật sau khi merge có duyệt.

### Điều kiện tiên quyết và ví dụ chạy

Lệnh đọc trạng thái hoạt động ngoại tuyến và không tạo tệp dưới `.synapse/`. Khi tiếp nhận sự cố, cung cấp tệp JSON đã được phê duyệt (`--input`) gắn với `--project`, không gọi trực tiếp vào production.

```sh
synapse-hub qa incident --action status --json
synapse-hub qa incident --action disable --json
synapse-hub qa incident --action enable --json
```

### Trường hợp bị từ chối, diễn giải bằng chứng và khôi phục

Chạy `synapse-hub qa incident --action ingest --json` khi thiếu `--project` và `--input` trả mã thoát `2`. Bộ làm sạch cũng từ chối trường không nằm trong allowlist, khóa/token bí mật, mã thực thi hoặc prompt injection, payload quá giới hạn, ID trùng lặp và URL replay production. Đề xuất hồi quy bị chặn khi thiếu/lặp lại oracle, thiếu hoặc trùng snapshot, chạy green chập chờn, không bắt được mutation, trùng lặp hoặc `QualityView` cũ/chưa đủ dữ liệu.

Phân biệt rõ `incidents`, `needs_oracle`, `drafts`, `merged_cases`, `quarantined`, `revoked` và `intake_enabled` cùng danh sách lý do không hỗ trợ. Bản nháp không cập nhật `trace_links.json` hay `coverage_summary.json` trước khi người duyệt xác nhận merge. Khi cần dừng khẩn cấp, chạy `qa incident --action disable --json`, sau đó `qa incident --action quarantine --incident-id INC_ID --json` hoặc `--action revoke` để thu hồi bản nháp và trace link phái sinh mà vẫn giữ nguyên báo cáo chạy bất biến.

## Kỹ thuật chất lượng tự chủ (v8.0.0)

[English](../guides/QA_WORKFLOW.en.md)

Dùng `qa cycle` và `qa gate` để điều phối chu trình QA khép kín có thể khôi phục (`tools/orchestration/qa_cycle.py`) và đánh giá quyết định phát hành tất định `ALLOW`, `HOLD`, hoặc `DENY` (`tools/orchestration/qa_policy.py`). Mọi `Decision`, `ShipEligibility`, `GateReceipt` và `ReleaseReceipt` đều gắn chặt với `build_sha`, `source_ref`, `artifact_digest`, `target`, `attempt` và `policy_hash`. Trong `/ship` (`workflow_cli.py`), tham số `--release-policy-input` gọi cùng bộ đánh giá với CI trước khi dọn dẹp và tuyệt đối không tự động xuất bản.

### Điều kiện tiên quyết và ví dụ chạy

Lệnh đọc trạng thái `cycle` và `gate` chạy ngoại tuyến và không tạo tệp dưới `.synapse/`. Trong giai đoạn diễn tập CI, luôn chạy chế độ bóng (`--shadow`) trước và giữ độc lập các bước phê duyệt thủ công (`inputs.publish == true`, OIDC, SLSA).

```sh
synapse-hub qa cycle --action status --json
synapse-hub qa gate --action status --json
```

### Trường hợp bị từ chối, diễn giải bằng chứng và khôi phục

Chạy `synapse-hub qa gate --action evaluate --json` khi thiếu `--policy` và `--evidence` trả mã thoát `2`. Thiếu trường ràng buộc, đích không hợp lệ, bằng chứng bị sửa đổi, yêu cầu override, case trọng yếu fail, retest bị mở lại hoặc còn lỗi nghiêm trọng mở sẽ trả `DENY`; thiếu môi trường, shard chưa đủ, replica chưa đồng bộ, bằng chứng quá hạn hoặc thiếu duyệt sẽ trả `HOLD`. Ngoại lệ `PolicyException` có chữ ký sẽ tự hết hạn và không thể miễn trừ lỗi giả mạo hay override.

Kiểm tra `decision_id`, `policy_hash`, `outcome`, `reasons`, `binding_digest`, `exceptions_applied` và `shadow`. Toàn bộ job fan-out phát hành trong `release.yml` đều yêu cầu `decision_outcome == 'ALLOW'`. Khi cần khôi phục, giữ chặn các job xuất bản, quay lại `policy_hash` hoặc quy trình thủ công đã được duyệt, và không bao giờ tự động phát hành lại một tag đã tồn tại.

## Guided QA (v8.1.0)

[English guide](../guides/QA_WORKFLOW.en.md) | [Hướng dẫn tiến hóa harness](HARNESS_EVOLUTION.vi.md) | [ADR-0087](../adr/ADR-0087-guided-qa.md)

Sử dụng `synapse-hub qa guide` làm tuyến tư vấn chỉ đọc, chạy ngoại tuyến với 0 LLM token để đi từ câu hỏi ngôn ngữ tự nhiên tới bản xem trước quy trình, báo cáo tóm tắt 5 dòng từ bằng chứng xác thực hoặc so sánh 2 tuần UTC theo yêu cầu. Lệnh không bao giờ tự chạy test, không gọi mạng, không chờ stdin và không tạo tệp dưới `.synapse/`.

### Ví dụ sử dụng

```sh
synapse-hub qa guide --goal "Reduce daily checkout regression work" --locale en --json
synapse-hub qa guide --run-id RUN_ID --locale en
synapse-hub qa guide --weekly --env staging --json
```

### Trường hợp bị từ chối, chế độ không chạy test và bàn giao

- **Trường hợp bị từ chối (mã thoát `2`, không sửa dữ liệu):** kết hợp `--goal`, `--run-id` và `--weekly`; gọi `--weekly` thiếu `--env`; truyền `--env` ngoài `--weekly`; lệch cặp `--monthly-runs`/`--minutes`; quá 5 mục tiêu; mục tiêu quá 512 ký tự; hoặc `--run-id` sai/thiếu (không bao giờ tự chọn lần chạy mới nhất).
- **Chế độ không chạy test:** với phạm vi `chat-only` hoặc `files-only`, `qa guide` chỉ xuất checklist ghi rõ `unverified` và đánh dấu `runner`/`checker` chưa khả dụng. Công cụ đã cài không tự cấp quyền thực thi hoặc ghi dữ liệu.
- **Giới hạn so sánh tuần:** so sánh hai cửa sổ UTC liền kề `[now-14d, now-7d)` và `[now-7d, now)` theo `started_ns` đã xác minh (không dùng mtime tệp), giới hạn tối đa 200 lần chạy kèm cờ cắt bớt, chỉ đối chiếu cùng bộ suite và engine, và chỉ trả số liệu mô tả (`proposals` rỗng) khi một trong hai tuần có dưới 5 lần chạy tương thích hoặc bằng chứng không đầy đủ. Không tự đổi trọng số xếp hạng.
- **Bàn giao Manual và Playwright:** yêu cầu kiểm thử thủ công chuyển sang `/manual` với tiêu chí nghiệm thu truy vết được và không tự bịa độ phủ automation; tác vụ Playwright hoặc pytest chuyển tường minh sang `qa plan`, `qa run` và `qa review` khi đã được cấp quyền.
- **Hoàn tác:** gỡ bỏ các mô-đun Guided QA, mục catalog và gợi ý cầu nối cùng lúc, giữ nguyên báo cáo QA bất biến và lệnh cũ (`help --start`, `qa review`).

## Khôi phục, CI và AI

Nếu tệp chỉ mục `.synapse/runtime/qa/history.sqlite3` bị xóa hoặc hỏng, dựng lại nguyên tử từ các báo cáo JSON hợp lệ, tệp `.label` và `trace_links.json`:

```sh
synapse-hub qa history --rebuild --json
```

Báo cáo cũ schema 1 vẫn đọc được trực tiếp ở cấp tệp. Khi cần quay về chế độ cũ, có thể xóa chỉ mục SQLite tạm thời và dùng `qa review` trên các báo cáo đã lưu.

Cả mười sáu lệnh (`plan`, `run`, `worker`, `review`, `feedback`, `history`, `learn`, `sync`, `dashboard`, `defects`, `incident`, `cycle`, `gate`, `harness`, `guide`, `network`) đều hỗ trợ `--json`. `run`, `review`, `guide --run-id` và `gate --action evaluate` ở chế độ thực thi trả `0` khi đạt/`ALLOW`, `1` khi lỗi/`DENY`, `2` khi bị chặn/`HOLD` hoặc đầu vào sai. `harness validate` trả `0` khi hợp lệ và `2` khi vi phạm bề mặt hoặc rò rỉ. `plan`, `feedback`, `history`, `learn`, `sync`, `dashboard`, `defects`, `incident`, `cycle`, `harness inspect`, `guide` intake/preview, `guide --weekly` và `network` (`status`, `preview`, `subscribe`, `submit`, `pull`, `verify`, `withdraw`, `disable`) trả `0` khi thành công và `2` khi lỗi hoặc bị từ chối đầu vào.

Công cụ MCP chỉ đọc `synapse_qa_review` nhận `{}` hoặc `{"run_id":"RUN_ID"}` và hỗ trợ cả schema 1 lẫn schema 2 trong phạm vi workspace hiện tại (`SYNAPSE_PROJECT_ROOT`), không chạy test, không dựng lại chỉ mục và không sửa nhãn.
