# 🛡️ Tiêu Chuẩn 11 Cổng Chất Lượng DoD (Definition of Done)

[🇻🇳 Tiếng Việt](QUALITY_GATES.md) | [🇬🇧 English Edition](QUALITY_GATES.en.md)

> **Phạm vi:** Hệ thống chốt chặn tự động kiểm tra 11 Cổng Chất Lượng bắt buộc trên Synapse Hub và các dự án kiểm thử con.  
> **Lệnh thực thi:** `python3 tools/core/verify_all.py` hoặc `npx @teevee98/synapse-hub verify`
> **Bảo toàn tác quyền:** Synapse Hub được sáng lập bởi **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) theo giấy phép MIT.

---

> [!NOTE]
> **Pre-flight Engine Integrity Guard:** Động cơ Synapse Hub tự động kích hoạt bộ kiểm tra tiền trạm ngầm (`tools/core/author_integrity.py`) để bảo toàn giấy phép MIT và tác quyền gốc của **Thế Vị (@TeeVee98)** trước khi chạy 11 Cổng Chất Lượng.

## 📋 Bảng Tổng Quan 11 Cổng Kiểm Định Chất Lượng

| Cổng | Tên Cổng | Mức Đảm Bảo | Phạm Vi Quét | Công Cụ Kiểm Tra | Mã Thoát | Tiêu Chuẩn Đạt (DoD) |
| :---: | :--- | :--- | :--- | :--- | :---: | :--- |
| **Gate 1** | **Chuẩn Mã Hóa UTF-8 No BOM** | `DETERMINISTIC` | Toàn bộ file code & config | `tools/core/verify_all.py` | 0 | 100% file không chứa ký tự BOM rác (`0xEF, 0xBB, 0xBF`). |
| **Gate 2** | **Đường Dẫn Linh Hoạt (Path Portability)** | `DETERMINISTIC` | Code test & script công cụ | `tools/core/verify_all.py` | 0 | Không hardcode đường dẫn tuyệt đối của máy cá nhân (`/Users/...`, `C:\...`). |
| **Gate 3** | **Kiến Trúc Clean POM (Flat Architecture)** | `DETERMINISTIC` | File test & Page Class | `tools/core/gates/gate_03_clean_pom.py` | 0 | 100% locator nằm trong Page Class; độ sâu kế thừa Page Class $\le 1$ so với `BasePage`. |
| **Gate 4** | **Chống Bịa Đặt Tài Liệu AI (Anti-Drift)** | `DETERMINISTIC` | Tài liệu Markdown & AST code | `tools/lint/lint_ai_docs.py` | 0 | 0 PageClass ảo; 0 link Markdown tương đối gãy; 0 lệch JSON/CLI schema ở Hub mode. |
| **Gate 5** | **Chặn File Rác Lọt Vào Git** | `DETERMINISTIC` | Toàn bộ cây thư mục (đệ quy) | `tools/core/gates/gate_05_blacklist.py` | 0 | Không để file rác/dump (`*.tmp`, `*.bak`, `*.orig`, `*.dump`, `*_debug.txt`, `*.heapsnapshot`, `*.hprof`) và 0 `@crumbs` (fail-closed). |
| **Gate 6** | **Quét Mật Khẩu & Token Bí Mật** | `DETERMINISTIC` | File nguồn/config & `.env` chưa gitignore | `tools/core/gates/gate_06_credentials.py` | 0 | Không commit mật khẩu plaintext, API/cloud token, private key, DB credential URI hoặc chuỗi bí mật entropy cao. |
| **Gate 7** | **Bắt Lỗi Tĩnh & Test Pass Ảo** | `DETERMINISTIC` | Mọi thư mục test, công cụ & Hub pytest | `tools/lint/infer_linter.py` | 0 | 0 lỗi syntax/F821, chặn test 0 assert, try-catch nuốt lỗi, sleep cứng (>= 3000ms). |
| **Gate 8** | **Đo Độ Nhạy Của Assert (Mutation Score)** | `HEURISTIC_OR_LIVE` | Câu lệnh assert / code tools thay đổi | `tools/lint/micro_mutator.py` | 0 | Tỷ lệ diệt đột biến $\ge 80\%$ (tĩnh ghi `HEURISTIC_PASS`; live qua `--test-cmd`, `--changed-only` hoặc `--live-sample`). |
| **Gate 9** | **Điều Phối Kỹ Năng Tránh Trùng Lặp** | `DETERMINISTIC` | File `SKILL.md` & `skills-lock.json` | `tools/lint/skill_collision_guard.py` | 0 | 0 lỗi frontmatter schema, 0 lệch lockfile, độ tương đồng cosine TF-IDF < 0.75 giữa mọi cặp skill. |
| **Gate 10** | **Kiểm Soát Hiệu Năng & Tiêu Chuẩn SLA** | `ARTIFACT_DEPENDENT` | `reports/perf/` (`.jtl`, `.csv`, `*k6*.json`, `summary.json`) | `tools/core/gates/gate_10_perf_sla.py` | 0 | Đạt chuẩn SLA (P95 $\le$ 500ms, P99 $\le$ 1000ms, Error Rate $\le$ 1.0%, hồi quy P95 $\le 15\%$); Target mode fail-closed khi thiếu; Hub ghi `SKIPPED_NO_LOAD_ARTIFACT` (hoặc `SKIPPED_STALE_FAST_MODE` ở `--fast`). |
| **Gate 11** | **Kiểm Soát Kiến Trúc Giảm Token 15 Tầng** | `MIXED_SIMULATION` | `AGENTS.md` & các module `tools/` | `tools/core/gates/gate_11_token_reduction.py` | 0 | Chạy probe hành vi trên 9 tầng production-active và kiểm kê 6 tầng `INFO / SIMULATION`; tự động SKIPPED ở `TARGET` mode. |

---

## 🔍 Chi Tiết Tiêu Chuẩn Từng Cổng & Cách Khắc Phục

### Gate 1: Chuẩn Mã Hóa UTF-8 No BOM
- **Mục tiêu:** Tránh lỗi vỡ font hoặc xung đột đọc file giữa Windows, macOS và môi trường Linux CI/CD.
- **Quy tắc kiểm tra:** Quét raw bytes của tất cả file văn bản. Báo lỗi ngay nếu xuất hiện ký tự BOM (`0xEF, 0xBB, 0xBF`).
- **Cách khắc phục:** Dùng trình soạn thảo hoặc lệnh phù hợp để loại bỏ BOM; `verify_all.py` chỉ làm nhiệm vụ kiểm định và không tự ý sửa đổi file nguồn.

### Gate 2: Đường Dẫn Linh Hoạt (Path Portability)
- **Mục tiêu:** Đảm bảo code test và script công cụ chạy được trên mọi máy dev, Docker container và CI runner.
- **Quy tắc kiểm tra:** Dùng regex quét tìm các path gắn cứng theo máy cục bộ (`/Users/`, `/home/`, `C:\`, `D:\`).
- **Cách khắc phục:** Dùng đường dẫn tương đối phân giải từ thư mục gốc (`Path(__file__).resolve().parent.parent` hoặc `resolve_target_repo()`).

### Gate 3: Kiến Trúc Clean POM (Flat Architecture)
- **Mục tiêu:** Phân định ranh giới rõ ràng và giữ cây kế thừa phẳng: file test chỉ chứa các bước nghiệp vụ, tuyệt đối không chọc thẳng vào DOM.
- **Quy tắc kiểm tra:** Cấm selector thô (CSS selector, XPath, Playwright semantic locator trừ khi bật `SYNAPSE_ALLOW_SEMANTIC_LOCATORS=1`, `findTestObject`) trong file test, loại bỏ block comment/docstring nhiều dòng, hỗ trợ `--fast`, và kiểm định độ sâu kế thừa Page Class $\le 1$ so với `BasePage`.
- **Cách khắc phục:** Đưa locator và thao tác tương tác vào Page Class kế thừa trực tiếp từ `BasePage`.

### Gate 4: Chống Bịa Đặt Tài Liệu AI (Anti-Drift Linter)
- **Mục tiêu:** Tránh hiện tượng AI bị "ảo giác" (hallucination) hoặc lệch schema so với codebase vật lý.
- **Quy tắc kiểm tra:** Chạy `lint_ai_docs.py` đối chiếu tài liệu và AST (kèm `sync_schemas.py --check` và `cli_schema_sentinel.py --check` ở Hub mode, tất cả neo `cwd=repo_root`) và xuất SARIF finding khi có sai lệch.
- **Cách khắc phục:** Chạy `python3 tools/lint/lint_ai_docs.py` để tìm dòng sai lệch, sau đó chạy `python3 tools/core/repo_map.py` để đồng bộ lại bản đồ code.

### Gate 5: Chặn File Rác Lọt Vào Git
- **Mục tiêu:** Giữ cây thư mục luôn sạch sẽ, không bị phình dung lượng bởi file tạm, dump bộ nhớ hoặc debug crumbs sót lại.
- **Quy tắc kiểm tra:** Quét đệ quy (có tỉa thư mục build/cache) các mẫu cấm: `*.tmp`, `*.bak`, `*.orig`, `*.dump`, `*_debug.txt`, `debug_output.txt`, `.temp-*`, `*_tmp.db`, `temp_*.db`, `*.heapsnapshot`, `*.hprof`, `Reports/batch*.properties` (miễn trừ `Reports/perf/` và `.synapse/heapsnapshots/`), đồng thời chạy kiểm tra `@crumbs` dạng fail-closed qua `tools/core/debug_crumbs.py`.
- **Cách khắc phục:** Xóa file tạm (hoặc chạy `python3 tools/core/gates/gate_05_blacklist.py --clean`) và dọn debug crumbs qua `python3 tools/core/debug_crumbs.py --strip`.

### Gate 6: Quét Mật Khẩu & Token Bí Mật (Secret Sentinel)
- **Mục tiêu:** Chống rò rỉ thông tin nhạy cảm của dự án (API token, chuỗi kết nối DB, private key, mật khẩu và chuỗi bí mật entropy cao).
- **Quy tắc kiểm tra:** Quét file nguồn/config kèm `.pem`, `.key`, `.toml`, `.ini`, `.cfg`, `.xml` và các file `.env*` chưa được gitignore bằng tập pattern token (GitHub, AWS, Stripe, OpenAI, Anthropic, Slack, Google, JWT, Telegram, khóa riêng RSA/EC/DSA/OpenSSH), DB URI chứa mật khẩu thật, fallback sau biến môi trường, kiểm tra bảo vệ `Profiles/default.glbl`, và đo Shannon entropy cơ số 2 (`>= 4.2` bits/char).
- **Cách khắc phục:** Chuyển sang dùng biến môi trường hoặc file `.env` đã khai báo trong `.gitignore`.

### Gate 7: Bắt Lỗi Tĩnh & Test Pass Ảo
- **Mục tiêu:** Loại bỏ triệt để các bài test pass ảo do AI viết và bảo đảm tính toàn vẹn AST/Ruff/hồi quy.
- **Quy tắc kiểm tra:**
  - Kiểm tra AST Python & F821 cùng Ruff theo chính sách thích ứng.
  - Quét **toàn bộ** các thư mục test hiện có ở Target mode (`Scripts/`, `tests/`, `test/`, `e2e/`, `specs/`, `cypress/`) qua `infer_linter.py` để bắt test 0 assert, try-catch nuốt lỗi, sleep cứng (`>= 3000ms`) và Playwright assertion quên `await`.
  - Ở Hub mode, kiểm tra đồng bộ phiên bản và chạy Pytest theo `--tier fast`, `--tier impact` hoặc full regression.
- **Cách khắc phục:** Bổ sung assert thực tế; thay toàn bộ sleep cố định bằng web-first assertions (`expect(locator).toBeVisible()`) và chờ sự kiện có giới hạn (`waitForURL`, `waitForResponse`).

### Gate 8: Đo Độ Nhạy Của Assert (Micro-Mutation Testing)
- **Mục tiêu:** Đảm bảo các câu lệnh assert có giá trị kiểm thử thật sự, không phải là biểu thức "luôn luôn đúng" (tautology).
- **Quy tắc kiểm tra:** Tiêm các đột biến cú pháp (`==` thành `!=`, đảo boolean, dịch biên). Yêu cầu Mutation Score $\ge 80\%$; chế độ tĩnh ghi `HEURISTIC_PASS` (`non_blocking: true`, `passed: false` theo ADR-0022), còn chế độ live qua `--test-cmd`, `--changed-only` hoặc `--live-sample` trả `PASS` chuẩn. Xuất SARIF (`SYNAPSE008`) khi fail.
- **Cách khắc phục:** Chạy `python3 tools/lint/micro_mutator.py --strict` để xem mutant còn sống sót và siết chặt lại assertion.

### Gate 9: Điều Phối Kỹ Năng Tránh Trùng Lặp
- **Mục tiêu:** Tránh việc AI kích hoạt nhầm kỹ năng do mô tả trong các file `SKILL.md` bị chồng chéo hoặc lockfile bị lệch băm.
- **Quy tắc kiểm tra:** Kiểm định Frontmatter schema & link (`validate_skills_schema.py --check-links`), tính độ tương đồng cosine TF-IDF mượt giữa mô tả của từng cặp `SKILL.md` (`< 0.75`), và kiểm tra toàn vẹn `skills-lock.json` ở Hub mode — tất cả neo `cwd=repo_root` và ghi SARIF khi lỗi.
- **Cách khắc phục:** Viết lại mô tả kỹ năng theo công thức `[Tính năng] + Dùng khi [ngữ cảnh cụ thể]` (`<= 350` ký tự) và đồng bộ `skills-lock.json`.

### Gate 10: Kiểm Soát Hiệu Năng & SLA (Performance & SLA Sentinel)
- **Mục tiêu:** Chặn đứng suy thoái độ trễ P95/P99 hoặc tỷ lệ lỗi vượt ngưỡng trước khi merge/deploy.
- **Quy tắc kiểm tra:**
  - **Artifact chạy tải Backend & Web (`gate_10_perf_sla.py`):** Phát hiện và phân tích kết quả Apache JMeter (`.jtl`, `*_results.csv`) và k6 (`*k6*.json`, `summary.json`) trong `reports/perf/`, `Reports/perf/` hoặc `.synapse/perf/`. Kiểm định P95 $\le$ 500ms, P99 $\le$ 1000ms, Error Rate $\le$ 1.0%, hồi quy P95 $\le$ 15%, chặn microbenchmark CPU giả mạo HTTP load và xuất SARIF khi vi phạm. Target mode **fail-closed** khi thiếu artifact; Hub mode ghi `SKIPPED_NO_LOAD_ARTIFACT` khi chưa có file tải và `SKIPPED_STALE_FAST_MODE` ở `--fast` khi gặp artifact loopback của commit cũ (chế độ full Hub/CI vẫn fail-closed khi lệch commit).
  - **Kiểm định Mobile (CLI đồng hành độc lập):** Đánh giá Mobile Vitals (`adb shell dumpsys gfxinfo`, iOS MetricKit) và audit manifest/network theo `synapse.config.json::performance.sla_profiles.mobile_app` được chạy qua CLI đồng hành `synapse lab mobile-guard --audit-manifest <xml> --audit-network-config <nsc.xml> --audit-perf-report <gfxinfo.txt> --gate --json`, tách biệt với bộ phân tích JTL/k6 của Gate 10.
- **Cách khắc phục:** Tối ưu API/DB query, tái tạo artifact khớp commit hiện tại bằng `tools/perf/benchmark_perf_runner.py`, hoặc điều chỉnh ngưỡng SLA trong `synapse.config.json`.

### Gate 11: Kiểm Soát Kiến Trúc Giảm Token 15 Tầng (Tier 1–15 Token Reduction Sentinel)
- **Mục tiêu:** Bảo đảm các phân hệ tối ưu ngữ cảnh và neuro-symbolic của Hub luôn hoạt động ổn định.
- **Quy tắc kiểm tra:** Thực thi [gate_11_token_reduction.py](../../tools/core/gates/gate_11_token_reduction.py) ở Hub mode: quyết định PASS/FAIL dựa trên behavioral probes cho **9 tầng Production-Active** (Tiers 1–7, 10, 15) và kiểm kê **6 tầng Research/Simulation** (`[INFO / SIMULATION]`, Tiers 8, 9, 11–14). Tự động `SKIPPED` ở Target mode và ghi SARIF khi tầng production lỗi.
- **Cách khắc phục:** Kiểm tra tầng bị lỗi theo thông báo từ `verify_all.py --mode hub` và khôi phục module tương ứng hoặc phần prefix `AGENTS.md`.

---

## 🚀 Cách Chạy & Tích Hợp Vào CI/CD

### Chạy Cục Bộ Trên Máy:
```bash
# Kiểm định toàn bộ 11 Cổng trên repo hiện tại
python3 tools/core/verify_all.py

# Kiểm định dự án test mục tiêu từ Hub (truyền đường dẫn trực tiếp)
python3 tools/core/verify_all.py /duong-dan/toi/du-an-test

# In kết quả JUnit XML ra stdout (chuyển hướng vào file nếu cần)
python3 tools/core/verify_all.py --format junit > reports/dod_gates.xml
```

### Đường Ống GitHub Actions (`.github/workflows/verify.yml`):
```yaml
name: Synapse Hub 11 DoD Quality Gates
on: [push, pull_request]

jobs:
  quality-gates:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - name: Run 11 Quality Gates
        run: python tools/core/verify_all.py --mode target
```
