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

- **Sổ cái ngân sách (`R=4k`, `P=3k`):** Mỗi bản sao chạy 4 lượt probe (`base`, `inv`, `dom`, `compose`) và 3 phiên đề xuất (`inv`, `dom`, `compose`), từ chối nhãn trùng lặp, ghi nhận không phụ thuộc thứ tự hoàn thành, áp trần USD/token cứng và dừng sớm khi lặp lại `KEEP_BASE`.
- **Giữ lại chỉnh sửa hợp lệ khi thử lại:** Nếu đề xuất trộn tệp hợp lệ trên bề mặt với tệp bất biến hoặc ngoài bề mặt, chỉ tệp vi phạm bị loại bỏ và chỉnh sửa hợp lệ được giữ sang lượt thử lại thay vì quay về `base`.
- **Cổng opt-in chạy live:** Chế độ gọi mô hình thực mặc định tắt và thất bại đóng trừ khi có ĐỒNG THỜI cờ `--live` và `SYNAPSE_HARNESS_EVOLVE=1` (cùng adapter nhà cung cấp được cấu hình).
- **Lựa chọn Hai Tầng tất định ưu tiên:** Tầng 1 loại mọi ứng viên trượt `verify_all`, `pytest` hoặc `micro_mutator >= 80%`. Quá giờ hoặc lỗi giám khảo giữ nguyên `None` (chưa chấm điểm), không bao giờ ép thành đạt hoặc `0.0`. `base` luôn nằm trong nhóm ứng viên và thắng khi ứng viên mới tụt độ nhạy mutation dưới `80%` (trường hợp bị phủ quyết). Tầng 2 phá hòa ẩn danh theo seed (`A..Z`).
- **Hoàn tác:** Đặt `SYNAPSE_HARNESS_EVOLVE=0`, không dùng `--live`, hủy worktree nháp và tiếp tục dùng harness tĩnh v8.0.0.
