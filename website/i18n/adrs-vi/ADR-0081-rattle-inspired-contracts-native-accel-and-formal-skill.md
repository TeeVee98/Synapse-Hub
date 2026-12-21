<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0081: Hợp đồng kiểm chứng lấy cảm hứng từ Rattle, lớp tăng tốc native tùy chọn và kỹ năng kiểm chứng hình thức

- **Trạng thái:** Đã chấp nhận
- **Ngày:** 2026-12-21
- **Tác giả:** Thế Vị (@TeeVee98) & Nhóm kỹ thuật Synapse Hub
- **Kế hoạch liên quan:** `.synapse/plans/implement-3-rattle-inspired-leverage-directions.md`

## Bối cảnh

Anthropic công bố **Rattle** (`anthropics/rattle`) vào ngày 17/12/2026 dưới dạng bản xem trước nghiên cứu mã nguồn mở, minh họa ngôn ngữ hệ thống giống Rust tích hợp hợp đồng hình thức (`requires`/`ensures`) được kiểm chứng xuống đến từng byte mã máy x86-64 Linux bằng trợ lý chứng minh AnTT.

Không thể chuyển đổi trực tiếp toàn bộ Synapse Hub sang Rattle vì ba lý do:
1. **Ràng buộc nền tảng:** Rattle chỉ hỗ trợ x86-64 Linux (AVX2), chưa chạy native trên macOS (kể cả Apple Silicon), Windows hay ARM64.
2. **Độ sẵn sàng cho production:** Rattle là bản xem trước nghiên cứu không được duy trì và chưa qua kiểm toán bảo mật.
3. **Kiến trúc & hệ sinh thái:** Synapse Hub gồm 915 tệp Python (~365.880 dòng), bridge Node.js và tích hợp QA động (Playwright, Pytest, OpenPyXL, Pillow, MCP, SQLite) với `pyproject.toml::dependencies = []`. Rattle không có package registry và hạn chế FFI truyền thống.

## Quyết định

Áp dụng ba hướng tận dụng thực tế, đa nền tảng lấy cảm hứng từ Rattle mà không viết lại Hub hoặc thêm phụ thuộc runtime bắt buộc:

1. **Kiểm chứng hướng hợp đồng (Contract-First) trong Python (ưu tiên stdlib):**
   - Bổ sung `tools/core/contract_verifier.py` cung cấp `@requires`, `@ensures`, `ContractViolationError`, `ContractCheckResultDTO`, `PropertyFuzzReportDTO` và trình chạy kiểm thử thuộc tính có seed (`verify_state_machine_invariants`).
   - Gắn hậu điều kiện bất biến tương thích ngược vào `tools/core/state_machine.py` (`StateMachine`), kiểm tra đơn điệu lịch sử giai đoạn vào `tools/core/fsm_enforcer.py` (`FsmEnforcer`) và Rule 19 tùy chọn vào `tools/lint/invariant_checker.py`.
   - Khai báo `hypothesis>=6.100.0` dưới dạng extra tùy chọn (`[project.optional-dependencies] contracts`), giữ nguyên `pyproject.toml::dependencies = []`.

2. **Lớp tăng tốc native Rust/PyO3 tùy chọn kèm fallback thuần Python:**
   - Bổ sung `tools/context/native_accel.py` làm ranh giới điều phối lazy cho `_synapse_native` (`strip_comments_and_strings_fast`, `sha256_file_digest_fast`) kèm fallback thuần Python và cờ `force_python=True`.
   - Điều hướng `tools/context/polyglot_ast_parser.py::strip_comments_and_strings` qua lớp này kèm kiểm thử tương đương từng byte.
   - Bổ sung scaffold crate Rust/PyO3 tùy chọn tại `native/synapse_native/` cho các bản build hiệu năng/CI mà không yêu cầu `cargo`/`rustc` trên máy phát triển.

3. **Kỹ năng QA kiểm chứng hình thức và sẵn sàng cho Rattle:**
   - Thêm `skills/08-code-quality/formal-contract-verification/SKILL.md` (và ví dụ L3 `examples/contract_walkthrough.md`) mô tả quy trình QA hướng hợp đồng, bất biến trạng thái, kiểm tra tương đương và checklist rà soát đặc tả Rattle/AnTT.
   - Đăng ký đầy đủ trên `skills_index.json`, `skills_manifest.json` (`totalSkills: 52`), `tools/core/skill_utterances_registry.py`, `skills-lock.json`, `ai-agents/personas/quality-gatekeeper.md`, `website/i18n/vi.json` và các bài kiểm thử đếm parity.

## Hệ quả

- **Tích cực:** Có ngay tính chặt chẽ của hợp đồng và fuzzing có seed trên macOS, Linux và Windows với 0 phụ thuộc bắt buộc; sẵn sàng đường nâng cấp Rust/PyO3; có kỹ năng chuẩn hóa cho AI agent.
- **Tiêu cực / Chi phí:** Cần duy trì tương đương giữa fallback Python và scaffold Rust tùy chọn, được kiểm soát bằng kiểm thử differential parity và cờ `force_python=True`.
- **Trung lập:** Giữ nguyên chữ ký CLI, ngoại lệ `TransitionGuardError`, đầu ra 10 rule mặc định của `invariant_checker` và `pyproject.toml::dependencies = []`.

## Kiểm chứng

- Kernel hợp đồng & fuzzing: `python3 -m pytest -q tests/core/test_contract_verifier.py tests/core/test_state_machine.py tests/lint/test_invariant_checker.py`
- Lớp tăng tốc native & parity: `python3 -m pytest -q tests/context/test_native_accel.py tests/context/test_polyglot_anchors.py`
- Quản trị kỹ năng & parity: `python3 tools/lint/validate_skills_schema.py --check-portability --check-depth --check-freshness --json`
