<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Hướng dẫn bề mặt Harness có thể chỉnh sửa và chống rò rỉ (v8.1.0)

[English guide](HARNESS_EVOLUTION.en.md) | [Quy trình QA](QA_WORKFLOW.vi.md) | [ADR-0085](../adr/ADR-0085-recursive-harness-evolution-boundaries.md)

Sử dụng `qa harness inspect` và `qa harness validate` để kiểm tra tệp harness có thể chỉnh sửa, xác minh danh sách tệp cốt lõi bất biến, tính định danh SHA-256 đầy đủ và quét rò rỉ đáp án chấm điểm hoặc canary với 0 LLM token và không ghi tệp.

## 1. Danh sách tệp cốt lõi bất biến

Theo [ADR-0085](../adr/ADR-0085-recursive-harness-evolution-boundaries.md), mọi đề xuất chỉnh sửa đều bị từ chối tuyệt đối nếu tác động vào:

- `tools/core/author_integrity.py`
- `tools/core/verify_all.py`
- `tools/orchestration/qa_policy.py`
- Tiền tố neo bộ nhớ đệm của `AGENTS.md` (Mục `0` đến `1.1`, trước `## 2. RECOMMENDED`).

Quy tắc clean-room cũng nghiêm cấm sao chép nguyên văn Apache-2.0, chèn `third_party/` và mọi cờ bỏ qua quyền hoặc sandbox (`--dangerously-*`, `--no-sandbox`, `--disable-sandbox`, `--allow-unrestricted`).

## 2. Kiểm định bề mặt, định danh lần chạy và lọc biến môi trường

- **`SurfaceSpec` (`tools/harness/surface.py`):** Tệp không sửa được kế thừa nguyên vẹn từ cây nền. `validate_surface` chặn duyệt thư mục (`..`), đường dẫn tuyệt đối, ký tự ổ đĩa, byte NUL, prompt luôn bật vượt `always_on_max`, skill thiếu YAML frontmatter (`name`, `description`) hoặc thiếu tham chiếu kích hoạt nguyên văn, và tham chiếu script bị thiếu. `diversity()` tính khoảng cách line-Jaccard trung bình theo từng cặp.
- **Định danh & khóa tệp (`tools/harness/runmark.py`):** `compute_run_identity` tính băm SHA-256 64 ký tự hex cho cây harness, đầu vào tác vụ và `policy_hash`. `write_runmark` ghi dấu hoàn thành nguyên tử dưới khóa độc quyền đa nền tảng (`fcntl` trên POSIX, `msvcrt` trên Windows). Mọi thay đổi byte, đầu vào, `policy_hash` hoặc marker hỏng đều hủy quyền tái sử dụng.
- **Lọc thông tin xác thực (`tools/harness/env_scrubber.py`):** `scrub_env()` mặc định loại bỏ 25 biến môi trường nhạy cảm của host, cloud, GitHub, Jira, Slack, nhà cung cấp AI và khóa ký Synapse (cùng các biến có tên chứa mẫu bí mật) trừ khi nằm trong `provider_keys()`. `provision_worker_sandbox()` tạo thư mục tạm, npm và Python userbase ngắn gọn trong giới hạn AF_UNIX mà không sửa `HOME` hoặc `USERPROFILE`.
- **Chống rò rỉ (`tools/harness/leak_tripwire.py`):** `scan_tree_for_leaks` thất bại đóng trước tên tệp cấm (`RUBRICS.json`, `*answer_key*`, `*grader*`, `*ground_truth*`, `*gold_patch*`, `*expected_verdict*`, `*scorecard*`), dấu hiệu nội dung chấm điểm (`pass_rate`, `grader_verdict`, `rubric_score`), mẫu canary ADR-0084 và các từ đo lường bị cấm trong prompt đề xuất (`benchmark`, `evaluation`, `grader`, `rubric`, `score`). Chế độ `names` chỉ kiểm tra tên tệp và không đọc nội dung.

## 3. Ví dụ sử dụng CLI

```sh
synapse-hub qa harness inspect --json
synapse-hub qa harness validate --json
```

Có thể truyền `--surface-root <rel-dir>` để chọn thư mục con tương đối trong dự án, `--policy-hash <hash>` để gắn phiên bản chính sách cụ thể, hoặc `--mode names` để chỉ quét tên tệp kết quả mà không đọc nội dung.

## 4. Trường hợp rò rỉ bị từ chối

Nếu thư mục làm việc chứa `RUBRICS.json` hoặc nội dung `pass_rate = 1.0`, lệnh:

```sh
synapse-hub qa harness validate --json
```

trả mã thoát `2` với `"valid": false`, `"leak_verdict": {"clean": false, ...}` và chẩn đoán chi tiết `path:line:col:rule`. Không có tệp nào bị tạo hoặc sửa dưới `.synapse/`.

## 5. Khôi phục và hoàn tác

Di chuyển hoặc cách ly tệp bị rò rỉ ra khỏi bề mặt có thể chỉnh sửa, khôi phục tệp bất biến từ quản lý mã nguồn, rồi chạy lại `synapse-hub qa harness validate --json`. Để hoàn tác toàn bộ công cụ harness v8.1.0, ngừng sử dụng `tools/harness/` (và đặt `SYNAPSE_HARNESS_EVOLVE=0` ở các bản sau) đồng thời giữ nguyên harness tĩnh v8.0.0.

## 6. Propose-Probe-Compose và lựa chọn Hai Tầng (v8.2.0)

Chạy tiến hóa khô tất định với 0 LLM token qua hai proposer trực giao `INV` và `DOM` bên trong sandbox đường dẫn ngắn cô lập:

```sh
synapse-hub qa harness evolve --dry-run --k 1 --json
```

- **Sổ cái ngân sách (`R=4k`, `P=3k`):** Mỗi bản sao chạy 4 lượt probe (`base`, `inv`, `dom`, `compose`) và 3 phiên đề xuất (`inv`, `dom`, `compose`), từ chối nhãn trùng lặp, ghi nhận không phụ thuộc thứ tự hoàn thành, áp trần token tất định (cùng `--max-cost-usd` đóng vai trò ngưỡng cảnh báo chi phí USD đi kèm), và dừng sớm khi lặp lại `KEEP_BASE`.
- **Giữ lại chỉnh sửa hợp lệ khi thử lại:** Nếu đề xuất trộn tệp hợp lệ trên bề mặt với tệp bất biến hoặc ngoài bề mặt, chỉ tệp vi phạm bị loại bỏ và chỉnh sửa hợp lệ được giữ sang lượt thử lại thay vì quay về `base`.
- **Cổng opt-in chạy live:** Chế độ gọi mô hình thực mặc định tắt và thất bại đóng trừ khi có ĐỒNG THỜI cờ `--live` và `SYNAPSE_HARNESS_EVOLVE=1` (cùng adapter nhà cung cấp được cấu hình). Ví dụ:

```sh
SYNAPSE_HARNESS_EVOLVE=1 synapse-hub qa harness evolve --live --k 1 --max-cost-usd 0.50 --json
```

- **Phạm vi đóng gói:** `tools/harness/` có mặt đầy đủ trong bản Hub mã nguồn; gói npm client gọn nhẹ không kèm bộ tiến hóa harness dành riêng cho Hub trừ khi được đóng gói tường minh.
- **Lựa chọn Hai Tầng tất định ưu tiên:** Tầng 1 loại mọi ứng viên trượt `verify_all`, `pytest` hoặc `micro_mutator >= 80%`. Quá giờ hoặc lỗi giám khảo giữ nguyên `None` (chưa chấm điểm), không bao giờ ép thành đạt hoặc `0.0`. `base` luôn nằm trong nhóm ứng viên và thắng khi ứng viên mới tụt độ nhạy mutation dưới `80%` (trường hợp bị phủ quyết). Tầng 2 phá hòa ẩn danh theo seed (`A..Z`).
- **Hoàn tác:** Đặt `SYNAPSE_HARNESS_EVOLVE=0`, không dùng `--live`, hủy worktree nháp và tiếp tục dùng harness tĩnh v8.0.0.

## 7. Thư viện kinh nghiệm nhân quả và báo cáo (v8.3.0)

Sử dụng bộ prompt theo miền QA có kiểu dữ liệu rõ ràng, gán nhãn nhân quả và truy xuất theo tiền tố có giới hạn TTL để tận dụng kinh nghiệm đã kiểm chứng mà không làm nhiễm bẩn ngữ cảnh đề xuất:

```sh
synapse-hub qa harness library --library-action list --json
synapse-hub qa harness library --library-action replay --json
synapse-hub qa harness report --json
```

- **Năm bộ prompt miền QA (`tools/harness/prompt_packs.py`):** Gói bất biến ASCII bao gồm `web_pom`, `api_contract`, `flaky_triage`, `manual_rbt`, và `security_dast`, neo vào `AGENTS.md §0-§1.1` và được `leak_tripwire` kiểm tra loại bỏ từ đo lường bị cấm.
- **Nhãn nhân quả và loại trừ `confounded` (`tools/harness/causal_reflector.py`):** Mọi chỉnh sửa ứng viên (kể cả ứng viên bị loại) đều được so khớp với `base` và gắn nhãn `helped`, `hurt`, `no observed effect`, hoặc `confounded`. Thay đổi đa thành phần không có bằng chứng cô lập luôn bị gắn `confounded` kể cả khi được chọn (được chấp nhận không đồng nghĩa có bằng chứng nhân quả). Kết quả `None` chưa chấm điểm sẽ phát `NO_ENTRY`.
- **Chống đầu độc, TTL và cổng va chạm Gate 9 (`tools/harness/experience_library.py`):** Mục hợp lệ được lưu tách biệt theo chế độ (`agg`/`seq`) tại `.synapse/runtime/harness_library/` dưới dạng `entries.json`, `INDEX.md`, `EXPERIENCE.md`, và `components/<domain>/<entry_id>.md`. Chỉ bài học có xác minh, không phải `confounded`, vượt qua `leak_tripwire`, lọc mẫu nhạy cảm, đúng bề mặt chỉnh sửa, giới hạn `4096` byte và độ tương đồng va chạm Gate 9 TF-IDF `< 0.75` mới được nạp. Bản ghi `confounded` chỉ lưu làm telemetry tại `telemetry/confounded.jsonl` và không bao giờ đưa vào ngữ cảnh proposer.
- **Phát lại an toàn theo tiền tố (`tools/harness/loop.py`):** `replay_library_stream` chỉ đọc các mục có `task_seq` nhỏ hơn tác vụ hiện tại trong cùng miền và cô lập hoàn toàn `agg`/`seq`, đảm bảo `leaked_future == 0` và mã băm `INDEX.md` tất định qua nhiều lần chạy.
- **Chẩn đoán, cắt tỉa và cách ly khôi phục:** Chạy `synapse-hub qa harness library --library-action prune --json` để áp dụng TTL `90` ngày, trần `2048` mục và dọn tệp thành phần mồ côi. Khi nghi ngờ dữ liệu bất thường, hãy cách ly hoặc xóa `.synapse/runtime/harness_library/` và chạy lại `qa harness validate --json`.
- **Diễn giải báo cáo (`qa harness report`):** Báo cáo `k1_noise_floor_pt` (chỉ tính khi có `>= 2` độ lệch `k=1` đã chấm; nếu không trả `None`), `fell_back`, `KEEP_BASE`, `unscored_none_count` (không bao giờ ép `None` thành `0.0`) và `mixed_unit_warnings` khi trộn đơn vị tỷ lệ (`0..1`) với điểm phần trăm (`> 1`). Các công cụ MCP tiếp tục giữ chế độ chỉ đọc.

## 8. Thăng cấp có kiểm soát, Liên kết tri thức, Cổng Pilot và Sentinel Bước 7 (v9.0.0)

```sh
synapse-hub qa harness promote --input candidate.json --json
synapse-hub qa harness federate --input bundle.json --json
synapse-hub qa harness pilot --input pilot_manifest.json --json
```

- **Thăng cấp (`qa harness promote`):** Kiểm định `PromotionDraft` có chữ ký (mặc định `draft_only=true`). Cờ `--promotion-draft` trên `/ship` (`workflow_cli.py`) chỉ kiểm tra chữ ký HMAC ở chế độ chỉ đọc và không bao giờ tự merge.
- **Liên kết (`qa harness federate`):** Làm sạch gói bài học chia sẻ, cách ly mục mới vào vùng quarantine, từ chối tệp thực thi/hook hoặc chỉnh sửa tệp bất biến và lưu bền vững biên nhận cách ly mà không chèn văn bản chưa xác minh vào prompt đề xuất.
- **Cổng Pilot (`qa harness pilot`):** Đánh giá bằng chứng held-out trên ba miền `web_pom`, `api_contract` và `flaky_triage`. Trả `HOLD` với dữ liệu tổng hợp, thiếu miền, thoái lui fake-pass hoặc độ tăng nằm trong nhiễu `k=1`; chỉ trả `ALLOW` (mã thoát `0`) khi đạt mọi tiêu chí.
- **Sentinel Bước 7 (`tools/hub/harness_sentinel.py`):** Kiểm soát giới hạn số hữu hạn và xác nhận hợp đồng 7 Bước trước khi thăng cấp.
