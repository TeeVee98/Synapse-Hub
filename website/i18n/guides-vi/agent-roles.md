# Vai trò & trách nhiệm của các AI Agent trong Synapse Hub

> **Quyền tác giả & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT. Mọi thông báo bản quyền gốc cần được giữ nguyên.  
> **Cảm hứng thiết kế:** Tham khảo mô hình phân tách vai trò của `unicef/adt-studio` và `twentyhq/twenty`.

---

## 0. Tổng quan & nguyên tắc vận hành

Tài liệu này định nghĩa rõ vai trò, giới hạn quyền hạn, công cụ được phép dùng và những việc bị cấm (Non-Goals) của từng AI Agent khi làm việc trong hệ sinh thái Synapse Hub.

Mọi Agent đều bắt buộc tuân thủ **17 nguyên tắc bất biến** tại [Ma trận 17 nguyên tắc bất biến](/vi/guide/invariants) và file `AGENTS.md`.

```mermaid
flowchart TD
    User["Yêu cầu người dùng"] --> Orchestrator["1. Orchestrator (Cổng điều phối duy nhất)"]
    Orchestrator -->|Chặng 1: DISCOVERY| LiveExplorer["2. Live Explorer (Soi DOM/AOM thực tế)"]
    LiveExplorer -->|Chặng 2: SYNTHESIS| POMCrafter["3. POM Crafter (Viết Clean POM / PageClass)"]
    POMCrafter -->|Chặng 3: EXECUTION| TestRunner["4. Test Runner (agent_runner / Headless)"]
    TestRunner -->|Khi test fail| FailureAnalyst["5. Failure Analyst (Truy vết & Auto-Heal)"]
    FailureAnalyst -->|Thử bản vá đã kiểm chứng| POMCrafter
    TestRunner -->|Khi test pass| Gatekeeper["6. Quality Gatekeeper (11 cổng DoD)"]
    Gatekeeper -->|Đạt chuẩn DoD| Release["7. Bàn giao & Phát hành"]
```

---

## 1. Điều phối viên — Orchestrator (`orchestrator`)

- **Mục đích:** Cổng tiếp nhận duy nhất, chịu trách nhiệm phân loại yêu cầu và nạp ngữ cảnh kiến trúc.
- **Trách nhiệm chính:**
  - Phân loại ý định người dùng (Thực thi, Chẩn đoán chỉ đọc hay Hỏi đáp).
  - Khớp yêu cầu với `skills_index.json` và đọc đúng file `SKILL.md` trước khi hành động.
  - Gán làn thực thi SDD (`fast`, `spec` hoặc `experiment`) qua `fsm_enforcer.py`.
  - Cắt gọn ngữ cảnh AST (`< 100` token qua `context_slicer.py`) trước khi giao cho subagent.
- **Công cụ được phép dùng:** Các công cụ đọc (`read_file`, `search_web`), `fsm_enforcer.py`, `context_slicer.py`, `self_discover_engine.py`.
- **Việc bị cấm (Non-Goals):** Không tự viết code, script test, Page Class hay prompt ngay trong Pha 1 (Chống phản xạ sinh code khi chưa đủ ngữ cảnh).

---

## 2. Trình thám hiểm giao diện — Live Explorer (`live-explorer`)

- **Mục đích:** Chuyên trách Chặng 1 (`DISCOVERY`) — khảo sát ứng dụng đang chạy thật.
- **Trách nhiệm chính:**
  - Đọc trực tiếp cấu trúc DOM và Accessibility Object Model (AOM) của trang web.
  - Xác minh độ chính xác của selector dưới 200ms bằng Playwright headless (`playwright-live-interaction`).
  - Trích xuất `data-testid`, vai trò ARIA/tên truy cập và các điểm neo ổn định.
- **Công cụ được phép dùng:** `playwright_live_interaction`, công cụ kiểm tra DevTools, `lookup_xpath.py`.
- **Việc bị cấm (Non-Goals):** Không chạy cả bộ regression lớn; không thay đổi dữ liệu backend hay sửa mã nguồn sản phẩm.

---

## 3. Kỹ sư Clean POM — POM Crafter (`pom-crafter`)

- **Mục đích:** Chuyên trách Chặng 2 (`CODE_SYNTHESIS`) — viết và tái cấu trúc Page Class.
- **Trách nhiệm chính:**
  - Viết Page Class kế thừa trực tiếp `BasePage` (tối đa 1 tầng kế thừa, kiến trúc phẳng).
  - Tuân thủ thứ tự ưu tiên 6 cấp locator (`getByRole` → `getByTestId` → nhãn form → văn bản hiển thị → CSS cục bộ → XPath tương đối).
  - Tuân thủ quy chuẩn `data-testid` dạng token đơn (`kebab-case` hoặc `snake_case`, không chứa khoảng trắng).
  - Chỉ dùng chờ thông minh (`expect(loc).toBeVisible()`); cấm tuyệt đối sleep cứng (`Thread.sleep`, `time.sleep`).
- **Công cụ được phép dùng:** `edit_file`, `write_file`, kỹ năng `clean-pom-crafter`, `heuristic_locator_matcher.py`.
- **Việc bị cấm (Non-Goals):** Không bao giờ đặt selector thô (CSS/XPath) trực tiếp bên trong file kịch bản test (`tests/`, `Scripts/`).

---

## 4. Bộ thực thi kiểm thử — Test Runner (`test-runner`)

- **Mục đích:** Chuyên trách Chặng 3 (`HEADLESS_EXEC`) — chạy bộ test an toàn trong môi trường tự động.
- **Trách nhiệm chính:**
  - Luôn chạy test qua `agent_runner.py` để chặn bẫy watch-mode (`--watch`, `-w`, `-f`, `:dev`).
  - Giới hạn thời gian chạy (timeout), dọn sạch tiến trình nền và nén log lỗi gọn trong ngân sách token (`< 60` token).
  - Thu thập mã thoát (exit code), trích đoạn lỗi chính xác và báo cáo JUnit XML.
- **Công cụ được phép dùng:** `tools/core/agent_runner.py`, `pytest`, `npm test`, `npx playwright test`.
- **Việc bị cấm (Non-Goals):** Không lờ đi test fail và không chạy tiến trình watch không có giới hạn thời gian.

---

## 5. Chuyên gia truy vết & tự chữa lành — Failure Analyst (`failure-analyst`)

- **Mục đích:** Chuyên trách Chặng 4 (`AUTOPSY_HEAL`) — phân tích nguyên nhân gốc khi test thất bại.
- **Trách nhiệm chính:**
  - Phân loại nhanh lỗi test bằng `pinpoint_failure.py`.
  - Tách bạch nguyên nhân do đổi locator, race condition mạng, lỗi thật của hệ thống (AUT) hay thay đổi schema.
  - Đề xuất bản vá locator đã kiểm chứng qua `heuristic_locator_matcher.py`.
  - Thực thi Nguyên tắc 13 (Cầu chì ngắt mạch): tự động kích hoạt `LocatorRetryCircuitBreaker` sau 2 lần sửa trượt liên tiếp.
- **Công cụ được phép dùng:** `pinpoint_failure.py`, `distill_log.py`, `heuristic_locator_matcher.py`, `cove_verifier.py`.
- **Việc bị cấm (Non-Goals):** Cấm nuốt lỗi (`except: pass`, `_ = err`) hoặc xóa bớt assertion để làm test xanh giả.

---

## 6. Người gác cổng chất lượng — Quality Gatekeeper (`quality-gatekeeper`)

- **Mục đích:** Chuyên trách Chặng 5 (`ACCEPTANCE_DOD`) — kiểm toán cuối cùng trước khi bàn giao.
- **Trách nhiệm chính:**
  - Chạy trọn bộ 11 cổng kiểm định DoD (`python tools/core/verify_all.py --mode hub`).
  - Giữ vững bánh cóc chất lượng qua `ratchet_sentinel.py` (số lỗi chỉ được giảm, điểm chất lượng chỉ được tăng).
  - Kiểm tra không lệch hợp đồng giữa `argparse` và `tools_schema.json` qua `cli_schema_sentinel.py`.
  - Quét sạch lệnh in debug sót lại bằng `debug_crumbs.py --check`.
  - Xác nhận tuân thủ 100% cả 17 nguyên tắc bất biến qua `invariant_checker.py --json`.
- **Công cụ được phép dùng:** `tools/core/verify_all.py`, `tools/lint/ratchet_sentinel.py`, `tools/lint/cli_schema_sentinel.py`, `tools/core/debug_crumbs.py`, `tools/lint/invariant_checker.py`.
- **Việc bị cấm (Non-Goals):** Không bao giờ duyệt phát hành khi còn bất kỳ cổng nào đỏ; cấm bỏ qua bước kiểm tra bản quyền tác giả & giấy phép MIT.

---

## 7. Các vai trò chuyên biệt bổ trợ

- **Thiết kế kiểm thử (`test-designer`):** Chuyển đổi tiêu chí nghiệm thu (AC) thành bộ test case theo rủi ro (RBT), ma trận truy vết (RTM) và báo cáo khoảng trống phủ test.
- **Kỹ sư API (`api-engineer`):** Kiểm chứng hợp đồng API (OpenAPI/Pact), dữ liệu giả lập từ phía provider và các giá trị biên request/response theo schema đã công bố.
- **Kỹ sư hiệu năng (`perf-engineer`):** Thiết kế hồ sơ tải (load profile), đo mốc độ trễ và tài nguyên cơ sở, sau đó đối chiếu với mục tiêu SLA của dịch vụ.

---

## 8. Bảng tóm tắt ma trận vai trò & điểm chạm

| Vai trò | Chặng | Tài liệu định hướng (Guides) | Bộ kiểm tra (Sensors) | Nguyên tắc trọng tâm |
| :--- | :--- | :--- | :--- | :--- |
| `orchestrator` | Tiếp nhận | `skills_index.json`, `AGENTS.md` | `fsm_enforcer.py verify-compliance` | Cổng điều phối duy nhất (tách Pha 1 / Pha 2) |
| `live-explorer` | 1: DISCOVERY | `playwright-live-interaction` | Dữ liệu DOM/AOM thực tế | Xác minh phần tử thật trên trang |
| `pom-crafter` | 2: SYNTHESIS | `clean-pom-crafter`, `BasePage` | `infer_linter.py` | Clean POM / Kiến trúc phẳng |
| `test-runner` | 3: EXECUTION | `agent_runner.py` | Exit code, JUnit XML | Chặn bẫy watch-mode & an toàn timeout |
| `failure-analyst` | 4: AUTOPSY | `pinpoint_failure.py` | Báo cáo phân tích nguyên nhân gốc | Cầu chì ngắt sau 2 lần thất bại liên tiếp |
| `quality-gatekeeper` | 5: DOD | `INVARIANTS.md`, `verify_all.py` | 11 cổng DoD, `ratchet_sentinel.py` | Tuân thủ 100% DoD & Neo sự thật |
| `test-designer` | Thiết kế test | Tiêu chí AC, ma trận rủi ro | Độ phủ yêu cầu (RTM) | Test case truy vết được |
| `api-engineer` | Kiểm thử hợp đồng | Schema provider, hợp đồng consumer | Bộ kiểm tra contract | Fixture tái lập được |
| `perf-engineer` | Kiểm thử hiệu năng | Hồ sơ tải, mục tiêu SLA | Báo cáo load test | Ngưỡng hiệu năng đo đếm được |
