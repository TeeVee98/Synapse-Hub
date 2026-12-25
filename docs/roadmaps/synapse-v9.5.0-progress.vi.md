<!--
SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
SPDX-License-Identifier: MIT
Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Báo cáo tiến độ & bàn giao Synapse Hub v9.5.0 (M21–M26)

- **Phiên bản:** `v9.5.0` — Risk-based regression (`M21`–`M26`)
- **Nhánh làm việc:** `feat/v9.5.0-m21-m26` (tạo từ `main` tại `4d89f265`)
- **HEAD hiện tại:** `ee38618e` (chưa merge vào `main`, chưa push)
- **Điểm dừng:** Dừng sạch tại **M26** (chưa triển khai `M27` / `v9.6.0` và chưa triển khai Studio Phase B)
- **Trạng thái cổng nghiệm thu:** `R92 = HOLD`, `R93 = HOLD`, `R94 = HOLD`, **`R95 = HOLD`**

---

## 1. Trạng thái từng milestone (`M21`–`M26`)

| Milestone | Commit | Nội dung chính | Mutation / Kiểm định | Ruff |
|---|---|---|---|---|
| **M21** — Change inventory | `ecb2d679` | Bổ sung `ChangeEntry`, `ImpactInventory`, `validate_relative_change_path`, `normalize_change_inventory`, `build_impact_inventory` trong `tools/core/test_impact.py`; bổ sung `build_change_impact_set` (hợp nhất graph trực tiếp/gián tiếp với `business_trace_edges`) trong `tools/orchestration/qa_platform.py`. | `test_impact.py`: **85.0% (17/20)** (chạy qua `unittest`); `qa_platform.py`: **92.9% (13/14)** | PASS |
| **M22** — Mandatory regression floor | `68b36075` | Bổ sung `RegressionFloorPolicy`, `RegressionFloorDecision`, `evaluate_regression_floor` trong `tools/orchestration/qa_policy.py` và `plan_regression_scope` trong `tools/orchestration/qa_platform.py`; ghim test bắt buộc trước ranking, giữ full suite mặc định, chặn giảm phạm vi khi thiếu `role`/`env`/fallback hoặc ngân sách `<= 0`. | `qa_policy.py`: **85.0% (17/20)**; `qa_platform.py`: **100.0% (6/6)** | PASS |
| **M23** — Leakage-free ranking | `339ae1e3` | Bổ sung `filter_leakage_free_training` trong `tools/orchestration/qa_dataset.py`; bổ sung `ShadowRankComparison`, `evaluate_shadow_ranking` trong `tools/orchestration/qa_rank.py` so sánh ở cùng ngân sách thời gian, loại bỏ nhãn tương lai & rerun cùng lỗi `(revision, case_id)`, fallback deterministic khi nhãn thưa/cũ. | `qa_dataset.py`: **100.0% (18/18)**; `qa_rank.py`: **100.0% (20/20)**; Purple **0 findings** | PASS |
| **M24** — Explain and approve scope | `12137c77` | Bổ sung `explain_regression_scope` trong `tools/orchestration/qa_platform.py`; mở rộng `ProjectPlan`, `_compute_selection_digest`, `plan_project_regression`, `verify_selection_digest`, `project_worker` trong `desktop/qc_project.py` (tương thích ngược digest cũ, tách riêng `shadow_result`, chặn thực thi `stale` khi đổi file/chính sách/revision, vẫn cho xem thủ công khi thiếu runtime). | `qc_project.py`: **90.0% (18/20)**; `qa_platform.py`: **89.5% (17/19)** | PASS |
| **M25** — Show regression choices | `30addd02` | Bổ sung radiogroup điều hướng bàn phím (`#qcRegScopeChoices`: Full mặc định, Mandatory, Shadow), vô hiệu hóa giảm phạm vi khi diff chưa rõ, hiển thị lý do theo file/excluded/ước tính thời gian/build binding, khối shadow tách biệt, phân trang `0 / 0`, `1 / 1`, `1 / N` và xóa phê duyệt khi đổi dự án/build trong `desktop/ui/runs.js`; sửa lỗi cuộn ngoài viewport cho `#qcRegPageNext`; bổ sung `m25Page` trong `desktop/ui-contract.mjs`. | `CERTIFIED_GREEN`, `CERTIFIED_PURPLE` | N/A |
| **M26** — Compare with independent truth | `36d0f5f9` + `ee38618e` | Bổ sung `SelectionPairRecord`, `SelectionTrial`, `evaluate_selection_trial` trong `tools/orchestration/qa_regression.py`; bổ sung `SelectionPilotVerdict`, `evaluate_r95_regression_pilot` và cờ `--r95` trong `tools/report/qa_learning_pilot.py`; đồng bộ `--r95` vào `tools/tools_schema.json` (`ee38618e`). | `qa_regression.py`: **85.0% (17/20)**; `qa_learning_pilot.py`: **85.0% (17/20)**; Purple **0 findings** | PASS |

---

## 2. Kết quả kiểm thử & chất lượng (Stage 2)

- **6 Pass Gate `v9.5.0` (kèm `test_qa_learning_pilot.py`):** `88 passed in 27.16s`
- **Hồi quy mở rộng (`tests/desktop`, `tests/computer_use`, `qa_history`, `qa_knowledge`, `qa_dataset`):** `359 passed in 50.69s`
- **UI contract (`desktop/ui-contract.mjs`):** PASS (`p95=20.9ms`, `max=36.9ms`, `externalRequests=0`)
- **Ruff (13 tệp Python M21–M26):** PASS (`All checks passed!`)
- **Infer linter:** `49/49 (100.0%)`
- **Cargo release unit tests (`desktop/src-tauri`):** `8 passed; 0 failed`
- **Hub DoD (`tools/core/verify_all.py --mode hub --tier impact`):** `9 PASS, 1 HEURISTIC (92.12%), 1 SKIPPED, 0 FAIL` (Gate 4 & Gate 11 đều PASS; Gate 7 chạy 64 tests PASS).

---

## 3. Nghiệm thu R95 & phân định nền tảng

- **Diễn tập shadow 20 cặp (`.synapse/runtime/hub-v95/r95_eval.json`):**
  - 2 dự án cách ly, 10 lỗi xác nhận duy nhất (gồm 1 lỗi phân quyền critical), 100% critical recall, 100% overall recall, 0 critical miss, median saving `32%`, 2 fallback (`deleted_path`, `unknown_dependency`), 1 ca flaky tách riêng, giữ đủ 20 receipt full-suite.
  - Verdict từ `evaluate_r95_regression_pilot`: **`HOLD`** (`reasons: ["synthetic_or_unverified_origin"]`).
- **Tình trạng theo nền tảng:**
  - **Windows x64:** PASS (tự động, UI contract, Cargo test, Release NSIS, `--verify-engine`, khởi chạy trial cô lập).
  - **macOS:** `NOT_RUN` (chưa thực thi trên máy macOS).
  - **Linux:** `NOT_RUN` (chưa thực thi trên máy Linux).
  - **Dữ liệu 20 cặp từ dự án thật:** `PENDING`.
- Do đó **`R95` giữ nguyên trạng thái `HOLD`**.

---

## 4. Đóng gói Windows Release

- **Bộ cài NSIS:** `Synapse Studio_0.1.0_x64-setup.exe` (`316,345,489` bytes, `NotSigned`)
- **SHA-256 installer:** `78be20c30a98261d289c9a1246aefbc32bd18dc6c2c6f29c5b5e746d172c3150`
- **Bundle identity:** `commit = ee38618ecb3e6bbd49000f5b81265f0cb60eec9a`, `source_delta = e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (cây nguồn sạch)
- **Kiểm tra engine:** `--verify-engine` exit `0`; `--smoke-worker` exit `0` (`valid_rows: 100`, `B1: 0/1 -> B2: 1/1`, `elapsed_ms: 5404`); `studio-uia.exe` phản hồi `{}` exit `0`.
- **Hồ sơ chạy thử cô lập:** `Trial-v95` (không tác động dữ liệu cá nhân).

---

## 5. Phát hiện harness & lưu ý kỹ thuật

1. **`tools/lint/micro_mutator.py` + `pytest` (`AssertionRewritingHook`):** Khi chạy mutation trên module nguồn có tên bắt đầu bằng `test_` (`tools/core/test_impact.py`), `AssertionRewritingHook` của `pytest` được chèn trước `sitecustomize.py` nên bỏ qua `_SynapseShadowFinder`. Đã khắc phục trong phạm vi M21 bằng cách chạy mutation qua `python -m unittest tests/core/test_test_impact_deep.py` (không sửa `micro_mutator.py` ngoài Write Set).
2. **Chu trình import cũ (ngoài phạm vi):** `qa_routes -> qa_brief -> qa_platform -> qa_routes` và `desktop/qc_project.py` vẫn giữ nguyên theo Invariant 6.
3. **Nốt công việc tiếp theo (sau khi người dùng duyệt):**
   - Kiểm tra bản dùng thử `Trial-v95`.
   - Khi được phép: commit tài liệu bàn giao này, merge `feat/v9.5.0-m21-m26` về `main`, dọn worktree thừa, rồi mới chuyển sang **Hub `v9.6.0` (`M27`–`M34`)**.

---

## 6. Lệnh kiểm thử tái hiện

```text
python -m pytest -q tests/core/test_test_impact_deep.py tests/orchestration/test_qa_platform.py tests/orchestration/test_qa_rank.py tests/desktop/test_qc_project.py tests/orchestration/test_qa_regression.py tests/report/test_qa_learning_pilot.py
node desktop/ui-contract.mjs
python tools/core/verify_all.py --mode hub --tier impact
python -m desktop.package --verify-engine <engine_dir>
```
