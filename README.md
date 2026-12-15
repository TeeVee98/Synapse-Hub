<div align="center">

<img src="docs/diagrams/hero-banner.vi.svg" alt="Synapse Hub — Nền tảng QA Agentic, 51 kỹ năng kiểm thử và 11 cổng DoD" width="100%" />

<br />

**[Tiếng Việt](README.md)** · [English](README.en.md) · [Thử ngay trên web (Playground)](https://teevee98.github.io/Synapse-Hub/vi/#interactive-playground) · [Góp ý & Báo lỗi](https://github.com/TeeVee98/Synapse-Hub/discussions)

[![Docs Website](https://img.shields.io/badge/Docs-GitHub%20Pages-06b6d4.svg?style=flat-square)](https://teevee98.github.io/Synapse-Hub/vi/)
[![npm version](docs/badges/npm-version.svg)](https://www.npmjs.com/package/@teevee98/synapse-hub)
[![PyPI version](docs/badges/pypi-version.svg)](https://pypi.org/project/synapse-hub/)
[![CI Quality Gates](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![Quality Gates](https://img.shields.io/badge/Quality%20Gates-11%2F11%20DoD%20PASS-success.svg?style=flat-square)](docs/QUALITY_GATES.md)
[![node version](https://img.shields.io/badge/node-%3E%3D18.0.0-brightgreen.svg?style=flat-square)](https://nodejs.org)
[![python version](https://img.shields.io/badge/python-%3E%3D3.10-blue.svg?style=flat-square)](https://python.org)
[![VS Code Marketplace](docs/badges/vscode-marketplace.svg)](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode)
[![license](https://img.shields.io/badge/license-MIT-green.svg?style=flat-square)](LICENSE)
[![Ecosystem](https://img.shields.io/badge/AI%20Ecosystem-Antigravity%20%7C%20Cursor%20%7C%20Claude%20%7C%20Copilot%20%7C%20Windsurf-orange.svg?style=flat-square)](docs/CLIENT_SUPPORT_MATRIX.md)

[Vấn đề giải quyết](#vấn-đề-giải-quyết) · [Bắt đầu nhanh](#bắt-đầu-nhanh-trong-3-phút) · [Lệnh CLI](#các-lệnh-cli-hay-dùng) · [Đội ngũ Agent](#đội-ngũ-ai-agent--quy-trình-15-vai-trò--7-workflows) · [11 cổng kiểm định](#11-cổng-kiểm-định-chất-lượng-dod-gates) · [CI/CD & Hook](#tích-hợp-cicd-và-pre-commit) · [Tài liệu](#tài-liệu-tham-khảo)

</div>

---

Synapse Hub là **nền tảng kiểm thử QA và điều phối AI Agent** (lõi thực thi chạy độc lập không cần dependency ngoài), kết hợp **51 kỹ năng QA chuyên môn** (Manual RBT, Playwright E2E, API, Mobile Appium, Security DAST/ASVS, Load, WCAG), **7 quy trình agent** (`/super-plan`, `/solo`, `/review`, `/debug`, `/manual`, `/teamwork`, `/ship`), **MCP Server / VS Code Extension**, và **11 cổng kiểm định DoD** (trong đó bộ linter bắt test pass ảo & sleep cứng là chốt chặn ở Gate 7).

| 11 cổng DoD | 51 kỹ năng QA | Dùng thử ngay trên web | VS Code & CI/CD |
| :---: | :---: | :---: | :---: |
| Chặn test pass ảo & sleep cứng | 15 vai trò & 7 quy trình agent | [Interactive Playground](https://teevee98.github.io/Synapse-Hub/vi/#interactive-playground) | Quick Fix 1 chạm & SARIF PR |

> [!NOTE]
> **Tác giả:** Thế Vị ([@TeeVee98](https://github.com/TeeVee98)) | **Giấy phép:** [MIT License](LICENSE)  
> **Phiên bản:** `v5.8.1` | **Quy mô:** 51 Kỹ năng QA, 15 Vai trò AI Agent (9 Personas + 6 Specialists), 11 Cổng kiểm định DoD, 173 Lệnh CLI (250 tên gồm bí danh), 166 Công cụ trong danh mục, 7 Quy trình agent.\
> **Yêu cầu:** `Python >= 3.10` (bắt buộc cho lõi thực thi), `Node.js >= 18.0.0` (khi chạy qua `npx` / `npm`), và `Git`. Kiểm tra nhanh: `npx @teevee98/synapse-hub doctor`.  
> **Gói npm chuẩn:** Luôn dùng tên có scope **`@teevee98/synapse-hub`** (gói không scope `synapse-hub@3.0.1` là gói legacy khác trên npm).

<div align="center">

<img src="docs/diagrams/synapse-demo.vi.webp" alt="Demo 22 giây Synapse Hub: PR chặn test pass ảo do AI sinh, sửa 1 chạm bằng Quick Fix trên VS Code và đạt 11/11 cổng DoD" width="92%" />

<sub><i>Demo 22 giây (60 FPS): GitHub PR chặn test pass ảo & sleep cứng do AI sinh → mở VS Code sửa 1 chạm bằng Quick Fix → đẩy commit fix & đạt 11/11 cổng DoD.</i></sub>

</div>

---

## Vấn đề giải quyết

Khi dùng Cursor, Copilot, Claude Code hay Antigravity để sinh test tự động, bộ test rất hay dính 4 lỗi sau:

| Khi chưa có chốt chặn | Khi chạy qua Synapse Hub |
| :--- | :--- |
| ✗ **Test pass ảo:** Chạy xanh nhưng có 0 lệnh assert, hoặc điều kiện luôn đúng. | ✓ **Phân tích AST tĩnh:** Báo lỗi test rỗng, yêu cầu assertion cụ thể. |
| ✗ **Sleep cứng:** Chèn `sleep(5000)` / `waitForTimeout` làm test chậm và flaky trên CI. | ✓ **Cảnh báo hard delay:** Bắt sleep cứng và gợi ý đổi sang chờ động (smart wait). |
| ✗ **Log CI tràn context:** Log lỗi dài hàng chục nghìn dòng khiến AI đọc tốn token. | ✓ **Rút gọn log (`distill`):** Lọc giữ lại nguyên nhân lỗi và mã thoát của runner. |
| ✗ **Lộ mật khẩu / token:** AI vô tình đưa chuỗi secret dạng plaintext vào file test. | ✓ **Chốt chặn Gate 6:** Quét và chặn chuỗi nhạy cảm trước khi commit. |

```mermaid
flowchart LR
    Raw["Test scripts<br/>Playwright · Pytest · Cypress · Katalon"]
    --> Linter["AST Linter<br/>0-assert · Hard sleep · Try-catch"]
    --> POM["Clean POM<br/>Tách locator vào Page Object"]
    --> Mut["Mutation & Security<br/>Kill >= 80% · Zero secrets"]

    Mut ==>|Đạt 11/11 cổng| Pass["Đủ điều kiện merge PR"]
    Mut -.->|CI lỗi| Distill["Rút gọn log lỗi (distill)"]
    Mut -.->|Vi phạm| Reject["Chặn merge & gợi ý sửa"]

    classDef passClass fill:#1b4725,stroke:#2ea043,stroke-width:2px,color:#ffffff;
    classDef rejectClass fill:#4c1d1d,stroke:#da3633,stroke-width:2px,color:#ffffff;
    classDef distillClass fill:#7a5310,stroke:#d29922,stroke-width:2px,color:#ffffff;
    class Pass passClass;
    class Reject rejectClass;
    class Distill distillClass;
```

Kết quả chạy thật khi quét `tests/login.spec.ts` chứa `waitForTimeout(5000)` và không có `expect()`:

```diff
$ npx @teevee98/synapse-hub lint ./tests
  Target Scope : 1 Test Scripts in tests/ (Polyglot)
  Critical : 1 | Warnings : 1 | Health Score : 0.0%

! [CRITICAL] EXCESSIVE_HARD_DELAY — tests/login.spec.ts:3
- await page.waitForTimeout(5000);
+ await page.waitForLoadState('domcontentloaded'); // or expect(locator).toBeVisible()

! [WARNING] FAKE_PASS_NO_ASSERTION — tests/login.spec.ts:1
+ await expect(page.locator('#dashboard')).toBeVisible();
```

---

## Bắt đầu nhanh trong 3 phút

Bạn không cần đọc hết 51 kỹ năng để dùng được ngay. Chỉ cần chạy 3 lệnh sau trên repo hiện có:

```bash
npx @teevee98/synapse-hub doctor        # 1. Kiểm tra Python, Node.js và Git
npx @teevee98/synapse-hub lint ./tests  # 2. Quét test pass ảo và sleep cứng
npx @teevee98/synapse-hub verify .      # 3. Chạy kiểm định 11 cổng DoD
```

> [!TIP]
> Cần bản tóm tắt 1 trang để chia sẻ cho đội QC? Xem ngay **[Hướng dẫn nhanh 1 trang cho đội QC](docs/QC_QUICKSTART.md)** hoặc mở lộ trình theo vai trò bên dưới.

<details>
<summary><b>Dành cho Manual QA / QC (không cần viết code — VS Code Extension & Excel 12 cột)</b></summary>

1. Cài [VS Code Extension](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) (hoặc file `.vsix` offline tại [GitHub Releases](https://github.com/TeeVee98/Synapse-Hub/releases/latest)), hoặc mở giao diện web cục bộ bằng `npx @teevee98/synapse-hub ui`.
2. Mở **QA Sentinel Toolkit** trên Activity Bar của VS Code rồi chọn **Export Excel Template** để lấy mẫu 12 cột.
3. Chuyển test case Markdown thủ công sang Playwright theo cấu trúc Clean POM:
   ```bash
   npx @teevee98/synapse-hub scaffold-tc testcase.md --out .
   ```

</details>

<details>
<summary><b>Dành cho Junior Automation (khởi tạo dự án mẫu Playwright / Pytest)</b></summary>

```bash
npx @teevee98/synapse-hub new my-tests --template playwright --profile starter
cd my-tests && npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub fix ./tests --dry-run
npx @teevee98/synapse-hub ui   # hoặc xuất báo cáo HTML: npx @teevee98/synapse-hub lint ./tests --html
```

</details>

<details>
<summary><b>Dành cho Tech Lead / CI (gắn vào dự án sẵn có và cài pre-push hook)</b></summary>

```bash
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub init --profile standard
npx @teevee98/synapse-hub setup --target .
npx @teevee98/synapse-hub verify .
```

</details>

**Kênh cài đặt:**
- **Node.js / NPX (khuyên dùng):** `npx @teevee98/synapse-hub` hoặc `npm install -g @teevee98/synapse-hub` — đi kèm đủ 51 kỹ năng, thư mục `examples/` và cầu nối AI IDE (gọi lõi Python 3.10+ qua `bin/agent-qa.js` với 250 tên lệnh tính cả bí danh).
- **Python CLI & SDK:** `pip install git+https://github.com/TeeVee98/Synapse-Hub.git` (hỗ trợ nhóm tùy chọn `[excel,vision,treesitter,ai-optimizer,all]`, không cần Node.js). Các bản đóng gói khác có sẵn trên [PyPI](https://pypi.org/project/synapse-hub/), **Homebrew** (`brew install teevee98/tap/synapse-hub` cho macOS/Linux), [GitHub Releases](https://github.com/TeeVee98/Synapse-Hub/releases/latest) (binary độc lập & `.vsix`), và Docker GHCR.
- **Dự án mẫu Clean POM (`examples/`):** [Playwright TS](examples/playwright-crm-suite) · [Cypress](examples/cypress-ecommerce-suite) · [Pytest API](examples/pytest-api-suite) · [Katalon](examples/katalon-suite) · [Selenium Java](examples/selenium-suite) · [Mobile Appium](examples/mobile-crm-suite) · [Perf k6/Locust](examples/perf-backend-suite).

---

## Các lệnh CLI hay dùng

| Lệnh | Công dụng |
| :--- | :--- |
| `synapse-hub lint ./tests` | Bắt test pass ảo, sleep cứng, try-catch nuốt lỗi (TS/JS, Python, Groovy) |
| `synapse-hub verify .` | Chạy toàn bộ 11 cổng kiểm định DoD |
| `synapse-hub analyze` | Tổng hợp tình trạng bộ test ra file `PROJECT_HEALTH_REPORT.md` |
| `synapse-hub distill --file path/to/ci.log` | Rút gọn log CI (thêm `--exit-code` nếu có mã thoát từ runner) |
| `synapse-hub export-excel` | Tạo workbook test case trống 12 cột (cần `openpyxl`) |
| `synapse-hub mutate ./tests` | Kiểm tra độ nhạy của assertion (thêm `--test-cmd` để chạy đột biến thực) |
| `synapse-hub lint-docs` · `synapse-hub skillspector` · `synapse-hub mcp-serve` | Quét lệch tài liệu/link, kiểm tra bảo mật skill/ASVS, khởi chạy MCP Server |

Nếu đã có bảng test case dạng Markdown, chạy `synapse-hub export-excel testcases.md -o cases.xlsx` để xuất trực tiếp ra Excel (file mẫu trống có sẵn cột xác suất và mức tác động rủi ro). Xem phạm vi hỗ trợ từng hệ điều hành và IDE tại [Ma trận hỗ trợ](docs/CLIENT_SUPPORT_MATRIX.md).

---

## Đội ngũ AI Agent & quy trình (15 vai trò · 7 workflows)

### `/solo` — Vòng lặp kiểm chứng mặc định (Single-Agent Verification Loop)

Trong hầu hết tác vụ hằng ngày, Synapse Hub chạy qua **`/solo`** (kết hợp lập kế hoạch DAG bằng **`/super-plan`**) trên một phiên duy nhất để tránh chi phí và rủi ro xung đột của đa tác nhân. Mọi thay đổi đều phải đi qua **4 pha bắt buộc có biên lai ký HMAC** (`tools/orchestration/solo_runner.py`):

1. **Red QA (`--red`):** Viết test fail trước (đủ 4 kịch bản Positive, Negative, Boundary, Resilience) và đóng dấu biên lai fail thực tế.
2. **Blue Dev (`--green`):** Cài đặt tối thiểu để test chuyển xanh, không nới lỏng assertion.
3. **Live Mutation (`--mutation`):** Bơm đột biến AST vào code mới và bắt buộc kill score **`>= 80%`**.
4. **Purple Auditor (`--purple`):** Tự kiểm toán đối kháng trên diff, dò lỗi biên/null/tautology, kiểm tra downstream callers (`call_graph_indexer.py`) và chốt 11 cổng DoD.

```bash
# Chạy /solo theo từng pha hoặc đọc trực tiếp từ kế hoạch /super-plan:
python3 tools/orchestration/solo_runner.py --red --test-cmd "pytest tests/test_target.py -q"
python3 tools/orchestration/solo_runner.py --green --mutation --purple --test-cmd "pytest tests/test_target.py -q"
```

### 7 quy trình & đội ngũ 15 AI Agent (mở rộng khi cần)

| Chế độ | Khi nào dùng | Cơ chế thực thi & kiểm soát |
| :--- | :--- | :--- |
| **`/super-plan` -> `/solo`** *(mặc định)* | Hầu hết các tác vụ code, sửa bug, viết test tự động | Lập kế hoạch DAG theo spec (`super_plan_engine.py`), chạy tuần tự `Red -> Blue -> Mutation >= 80% -> Purple` với biên lai HMAC (`solo_runner.py`). |
| **`/manual` · `/debug` · `/review` · `/ship`** | Test thủ công, truy gốc lỗi, review đối kháng & đóng gói | Audit BRD & xuất bảng RBT chuẩn ISO 29119-3 (`/manual`), debug 4 pha (`/debug`), đối chiếu diff + call-graph (`senior_code_review.py`) và thu hoạch ADR (`/ship`). |
| **`/teamwork`** *(đa tác nhân, opt-in)* | Chỉ bật khi dự án lớn có các module tách biệt vùng ghi (`[PARALLEL_OK]`) | Chia tải LPT (`matrix_sharder.py`), cấp **git worktree cô lập** (`worktree_manager.py`), điều phối qua **Actor QA message broker** (`autogen_qa_broker.py`), rồi hợp nhất qua `/review`. |

<details>
<summary><b>Kiến trúc 15 vai trò AI Agent (<code>ai-agents/personas/</code> & <code>ai-agents/specialists/</code>)</b></summary>

Khai báo tại [agents_manifest.json](agents_manifest.json), đi qua cổng vào [`orchestrator`](ai-agents/personas/orchestrator.md) theo 5 pha FSM và 4 tầng năng lực model (`fast_explorer`, `code_workhorse`, `deep_architect`, `adversarial_auditor`):

| Pha FSM | Persona (`ai-agents/personas/`) | Nhiệm vụ chính |
| :--- | :--- | :--- |
| **Front-Door** | [`orchestrator`](ai-agents/personas/orchestrator.md) | Phân tích ý định, định tuyến kỹ năng và điều phối các agent chuyên biệt |
| **1. Discovery** | [`live-explorer`](ai-agents/personas/live-explorer.md) · [`test-designer`](ai-agents/personas/test-designer.md) | Quét DOM/AOM bằng Playwright, ánh xạ selector, thiết kế ma trận RBT & Excel |
| **2. Synthesis** | [`pom-crafter`](ai-agents/personas/pom-crafter.md) · [`api-engineer`](ai-agents/personas/api-engineer.md) | Sinh Clean POM (Flat Architecture), test web/mobile và bộ test API / contract |
| **3. Execution** | [`test-runner`](ai-agents/personas/test-runner.md) · [`perf-engineer`](ai-agents/personas/perf-engineer.md) · [`api-engineer`](ai-agents/personas/api-engineer.md) | Chạy headless CLI, thu JUnit XML, đo hiệu năng JMeter / k6 / Locust & Web Vitals |
| **4. Autopsy & Heal** | [`failure-analyst`](ai-agents/personas/failure-analyst.md) | Truy gốc lỗi từ JUnit XML/log/screenshot và tự sửa selector lỗi (closed-loop) |
| **5. Acceptance DoD** | [`quality-gatekeeper`](ai-agents/personas/quality-gatekeeper.md) | Chốt 11 cổng DoD, mutation score `>= 80%` và kiểm toán đối kháng trước bàn giao |

**6 chuyên gia gọi theo tình huống (`ai-agents/specialists/`):** [`silent-failure-hunter`](ai-agents/specialists/silent-failure-hunter.md) (săn pass ảo & nuốt ngoại lệ) · [`pr-test-analyzer`](ai-agents/specialists/pr-test-analyzer.md) (coverage delta & blast radius) · [`spec-miner`](ai-agents/specialists/spec-miner.md) (trích tiêu chí từ BRD/OpenAPI) · [`code-simplifier`](ai-agents/specialists/code-simplifier.md) (tinh gọn code) · [`database-reviewer`](ai-agents/specialists/database-reviewer.md) (migration & fixture DB) · [`build-error-resolver`](ai-agents/specialists/build-error-resolver.md) (gỡ lỗi build & dependency).

</details>

<details>
<summary><b>Chạy nhanh <code>/teamwork</code> (đa tác nhân song song trên worktree cô lập)</b></summary>

```bash
# 1. Lập kế hoạch DAG và kiểm tra các milestone [PARALLEL_OK] tách biệt vùng ghi:
python3 tools/design/super_plan_engine.py scaffold --execution-mode teamwork --task "<mo-ta-tac-vu>" --files <files...> --output auto --json

# 2. Kiểm tra sức khỏe Actor message broker (0 deadlock) trước khi chạy song song:
python3 tools/orchestration/autogen_qa_broker.py check-health

# 3. Khởi chạy điều phối /teamwork hoặc đối soát diff sau khi merge các worktree:
python3 tools/orchestration/workflow_cli.py teamwork
python3 tools/orchestration/senior_code_review.py --strict --json
```

*Nguyên tắc an toàn: `/teamwork` chỉ kích hoạt khi người dùng yêu cầu tường minh; mọi worker bị khóa trong git worktree riêng với vùng ghi không giao nhau và bắt buộc qua `/review` trước khi `/ship` dọn worktree.*

</details>

---

## 11 cổng kiểm định chất lượng (DoD Gates)

Mọi thay đổi trong bộ test đều được kiểm qua 11 cổng trước khi merge (xem chi tiết mã lỗi và cách xử lý tại [docs/QUALITY_GATES.md](docs/QUALITY_GATES.md)):

| Cổng | Phạm vi kiểm tra | Điều kiện đạt |
| :--- | :--- | :--- |
| **Gate 1** | Chuẩn mã hóa UTF-8 No BOM | Không chứa byte BOM |
| **Gate 2** | Tính di động của đường dẫn | Không hardcode đường dẫn tuyệt đối theo máy cá nhân |
| **Gate 3** | Cấu trúc Clean POM (Flat) | Không để raw locator XPath/CSS trong file test |
| **Gate 4** | Đồng bộ tài liệu AI & link | Không nhắc PageClass không tồn tại, không có link tương đối hỏng |
| **Gate 5** | File tạm và file rác | Không commit `.tmp`, log tạm hay heap dump |
| **Gate 6** | Bảo mật credential | Không chứa mật khẩu hoặc API token dạng plaintext |
| **Gate 7** | Lỗi tĩnh & test pass ảo | Không có test 0-assert, không dùng sleep cố định |
| **Gate 8** | Kiểm thử đột biến assertion | Phân tích tĩnh ghi `HEURISTIC_PASS`; chạy thực với `--test-cmd` cần kill score `>= 80%` |
| **Gate 9** | Xung đột trigger giữa các skill | Độ tương đồng trigger `< 0.75` |
| **Gate 10** | Dữ liệu đo hiệu năng / tải | Chế độ Hub ghi `SKIPPED_NO_LOAD_ARTIFACT` khi thiếu file đo; chế độ dự án yêu cầu số đo thực |
| **Gate 11** | Tối ưu token 15 tầng | Kiểm tra 9 tầng chạy thực tế và báo cáo 6 tầng mô phỏng |

<details>
<summary><b>Phân loại mức đảm bảo (Assurance Tiers) & kiểm tra bản quyền</b></summary>

| Mức đảm bảo | Phạm vi áp dụng | Cách xác minh |
| :--- | :--- | :--- |
| **Kiểm tra tất định (`DETERMINISTIC`)** | Gates 1–7, Gate 9, kiểm tra đồng bộ phiên bản (`check_version_sync.py`), ranh giới quyền CI và đối chiếu CLI Node/Python. | Mã thoát `0` khi chạy local hoặc CI trên chính commit đó. |
| **Heuristic / chạy đột biến thực (`HEURISTIC_OR_LIVE`)** | Gate 8 (`micro_mutator.py`: chế độ tĩnh ghi `HEURISTIC_PASS`; chế độ thực cần `--test-cmd`) và 6/15 tầng `INFO / SIMULATION` của Gate 11. | Chỉ tính là kiểm chứng thực tế khi chạy với `--test-cmd` và đạt kill rate `>= 80%`. |
| **Phụ thuộc artifact thực (`ARTIFACT_DEPENDENT`)** | Gate 10 (`.jtl` / `perf_metrics.json`), Dashboard telemetry (`serve_dashboard.py` đánh dấu `UNVERIFIED` nếu thiếu dữ liệu), và lane `rc-evidence-lane` (staging secrets fail-closed). | Artifact có timestamp, commit SHA và mã thoát `0`; không lấy số mặc định thay thế. |
| **Ngưỡng cấu hình và kết quả CI (`SCOPED_FLOOR`)** | Ngưỡng coverage toàn cục `fail_under = 80` (CI đạt `80.26%`), `mypy` `strict = true` cho toàn bộ **380/380** module `tools/` với **0 waiver**, và `requirements.lock` pin SHA-256 đa nền tảng. | Cấu hình khóa mức tối thiểu; số liệu thực tế lấy từ kết quả CI của commit hiện tại. |

*Synapse Hub tích hợp sẵn bước Pre-flight Integrity Guard để bảo toàn thông tin tác giả Thế Vị (@TeeVee98) và giấy phép MIT.*

</details>

---

## Tích hợp CI/CD và Pre-commit

```yaml
# GitHub Actions (.github/workflows/verify.yml):
- name: Run Synapse Hub Quality Gates
  uses: TeeVee98/Synapse-Hub@v5.8.1
  with:
    mode: 'target'

# Hoặc chạy trực tiếp trên CI khác (GitLab, Bitbucket, Jenkins):
- name: Run Synapse Hub Quality Gates
  run: npx @teevee98/synapse-hub verify .
```

```yaml
# Pre-commit hook (.pre-commit-config.yaml):
repos:
  - repo: https://github.com/TeeVee98/Synapse-Hub
    rev: <tag-or-commit-containing-these-hooks>
    hooks:
      - id: synapse-lint
      - id: synapse-verify
```

<details>
<summary><b>Chỉ báo lỗi lint mới phát sinh trong Pull Request (<code>--base-dir</code>)</b></summary>

Chế độ này chỉ báo các cảnh báo mới phát sinh trong PR, bỏ qua lỗi cũ đã có sẵn trên nhánh đích (ví dụ `main`):

- **Chạy local:** Đứng ở thư mục gốc nhánh PR, chuẩn bị bản checkout nhánh đích tại `../base`, rồi chạy:
  ```bash
  python tools/core/cli.py lint tests --base-dir ../base/tests
  ```
  *(Thêm `--format json` nếu cần đọc danh sách `all_defects` từ script).*
- **Chạy trên CI:** Job `New test findings` (`pr-lint`) tải cả `base` và `head` của PR, chạy linter từ nhánh đích trên `tests/` và chỉ in file, số dòng cùng mô tả cho các lỗi mới.
- **Quy tắc đối chiếu:** Lỗi cũ bị dời dòng vẫn được khớp theo nội dung nên không bị báo lại; file đổi tên được tính như file mới; thiếu thư mục `--base-dir` thì CLI thoát với mã lỗi `2`.

</details>

---

## Xử lý sự cố thường gặp

- **Thiếu Python >= 3.10 hoặc sai PATH khi chạy `npx`:** Chạy `npx @teevee98/synapse-hub doctor` để kiểm tra đường dẫn Python, Node.js, Git và trình duyệt.
- **Lỗi Gate 1 (UTF-8 BOM) hoặc lỗi encoding trên Windows:** Chạy `synapse-hub fix` hoặc chỉnh trình soạn thảo lưu UTF-8 không BOM (`PYTHONIOENCODING=utf-8`).
- **Gate 4 báo lệch tài liệu hoặc link hỏng:** Chạy `synapse-hub lint-docs` để xem chính xác file Markdown và dòng bị lệch.

---

## Tài liệu tham khảo

| Nhóm | Tài liệu | Nội dung |
| :--- | :--- | :--- |
| **Trang tài liệu web** | [Docs Website & Playground (VI)](https://teevee98.github.io/Synapse-Hub/vi/) · [English Docs](https://teevee98.github.io/Synapse-Hub/) | Tra cứu tương tác 51 kỹ năng, 14 Core CLI và chạy thử Playground trực tiếp trên trình duyệt |
| **Hướng dẫn tích hợp** | [Tích hợp CI/CD](docs/CI_CD_INTEGRATION.md) · [Cài đặt MCP Server](docs/MCP_SETUP.md) | Cấu hình GitHub Actions/GitLab CI (kèm PR SARIF Annotations) và kết nối MCP với Cursor, Claude, Antigravity |
| **Tra cứu kỹ thuật** | [Cẩm nang CLI](docs/CLI_REFERENCE.md) · [11 cổng DoD](docs/QUALITY_GATES.md) · [Ma trận hỗ trợ Client](docs/CLIENT_SUPPORT_MATRIX.md) | Tra cứu 173 lệnh CLI, mã lỗi Gate 1–11 và mức độ hỗ trợ từng IDE |
| **Kiến trúc & thay đổi** | [Kiến trúc hệ thống](docs/ARCHITECTURE.md) · [Lịch sử phiên bản](CHANGELOG.md) | Thiết kế Clean POM, cấu trúc bên trong và ghi chú phát hành |
| **Quản trị dự án** | [Hướng dẫn đóng góp](docs/CONTRIBUTING.md) · [Chính sách bảo mật](SECURITY.md) · [Quy tắc ứng xử](.github/CODE_OF_CONDUCT.md) | Quy trình gửi PR, báo cáo lỗ hổng bảo mật và quy chuẩn cộng đồng |
| **Góp ý & báo lỗi** | [Báo bug](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=bug_report.yml) · [Góp ý tưởng / Skill](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=feature_request.yml) · [Góp ý tài liệu](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=docs_and_feedback.yml) · [Discussions](https://github.com/TeeVee98/Synapse-Hub/discussions) | Báo lỗi, đề xuất ý tưởng hoặc hỏi đáp bằng tiếng Việt/tiếng Anh (không cần viết code) |

---

## Ghi nhận và bản quyền

Synapse Hub do **Thế Vị ([@TeeVee98](https://github.com/TeeVee98))** phát triển theo giấy phép [MIT License](LICENSE), học hỏi nhiều ý tưởng thiết kế từ cộng đồng mã nguồn mở.

<details>
<summary><b>Danh sách các dự án và tác giả mã nguồn mở tham chiếu (Credits)</b></summary>

- **Tư duy kỹ thuật & tối giản:** [Andrej Karpathy](https://github.com/multica-ai/andrej-karpathy-skills) (Think Before Coding, Simplicity First), [Dietrich Gebert / Ponytail](https://github.com/DietrichGebert/ponytail) (7-Rung Reuse Ladder, Lazy Senior Review).
- **Quy trình kiểm thử & kỷ luật kỹ thuật:** [Jesse Vincent / Superpowers](https://github.com/obra/superpowers) (Iron Laws, TDD, Systematic Debugging, Worktree Isolation), [Ahmad Adi / Planning-with-Files](https://github.com/OthmanAdi/planning-with-files) (Durable 3-file Planning & Completion Gate).
- **Điều phối đa tác nhân:** [Garry Tan / GStack](https://github.com/garrytan/gstack) (Runaway Stopper Sentinel, Pure Headless Invariant), [Seth Hobson / Agents](https://github.com/wshobson/agents) (Agent Personas), [Bloop AI / Vibe-Kanban](https://github.com/BloopAI/vibe-kanban) (Agent Worktree Coordination).
- **Bộ nhớ, AST và phân tích mã nguồn:** [Graphify](https://github.com/Graphify-Labs/graphify) (Knowledge Graph & Groovy AST), [Colby McHenry / Codegraph](https://github.com/colbymchenry/codegraph) (Local MCP Code Knowledge Graph), [thedotmack / Claude-Mem](https://github.com/thedotmack/claude-mem) (Hierarchical Memory OS).
- **Tối ưu token & công cụ môi trường:** [Julius Brussee / Caveman](https://github.com/JuliusBrussee/caveman) (Terse Token Compression), [Jarrod Watts / Claude-HUD](https://github.com/jarrodwatts/claude-hud) (Statusline Telemetry HUD), [Kazuki Yamada / Repomix](https://github.com/yamadashy/repomix) (Repo Packaging & Token Estimation), [farion1231 / CC-Switch](https://github.com/farion1231/cc-switch) (Centralized Multi-Provider & Skill Sync), [musistudio / Claude-Code-Router](https://github.com/musistudio/claude-code-router) (Local Model Router Gateway).
- **Kiểm thử trực quan & thiết kế:** [NextLevelBuilder / UI-UX-Pro-Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (BM25 Design Intelligence), [Leonxlnx / Taste-Skill](https://github.com/Leonxlnx/taste-skill) (Mechanical Finish Gate), [Hassan El Mghari / Hallmark](https://github.com/Nutlope/hallmark) (Anti-Slop Linting), [Cathryn Lavery / Diagram-Design](https://github.com/cathrynlavery/diagram-design) (Self-contained Diagram Architecture).
- **Nền tảng & chuẩn giao tiếp:** [Anthropic](https://github.com/anthropics/skills) (Agent Skills Standard & Webapp Testing), [Microsoft Playwright](https://github.com/microsoft/playwright-mcp) (Playwright MCP Contract), [GitHub](https://github.com/github/github-mcp-server) (GitHub MCP Server), [Firecrawl](https://github.com/firecrawl/firecrawl) (Web Data Extraction API), [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector) (Security Taxonomy).

*Chi tiết trích dẫn bản quyền và giấy phép xem tại [NOTICE](NOTICE) và [docs/adopted-ecosystem-tools.md](docs/adopted-ecosystem-tools.md).*

</details>
