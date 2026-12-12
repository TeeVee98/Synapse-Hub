# 🧠 Synapse Hub — AI Test Quality Linter & Guardrails

*Bộ Linter & Chốt Chặn Chất Lượng Test Dành Cho Thời Đại AI Viết Code*

[🇻🇳 Tiếng Việt](README.md) | [🇬🇧 English Edition](README.en.md)

> **Định vị cốt lõi:** Bộ Linter & Guardrails độc lập (zero external dependencies cho core engine & DoD gates) bảo vệ độ tin cậy của test suite khi AI viết code — tự động bắt test "pass ảo" (0 assert, tautology), phát hiện sleep cố định, rút gọn log CI/CD giữ nguyên tín hiệu lỗi, kiểm soát tối ưu token 15 tầng và chuẩn hóa Clean POM.  
> **Tác giả:** Thế Vị ([@TeeVee98](https://github.com/TeeVee98)) | **Giấy phép:** [MIT License](LICENSE)  
> **Phiên bản:** `v5.5.1` | **Quy mô:** 51 Kỹ năng QA, 15 Vai trò AI Agent (9 Personas + 6 Specialists), 11 Cổng kiểm định DoD, 168 Lệnh CLI (245 tên gồm bí danh), 166 Công cụ trong danh mục, 7 Quy trình agent.

[![npm version](docs/badges/npm-version.svg)](https://www.npmjs.com/package/@teevee98/synapse-hub)
[![PyPI version](https://img.shields.io/pypi/v/synapse-hub?style=flat-square&color=blue)](https://pypi.org/project/synapse-hub/)
[![CI Quality Gates](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![Quality Gates](https://img.shields.io/badge/Quality%20Gates-11%2F11%20DoD%20PASS-success.svg?style=flat-square)](docs/QUALITY_GATES.md)
[![node version](https://img.shields.io/badge/node-%3E%3D18.0.0-brightgreen.svg?style=flat-square)](https://nodejs.org)
[![python version](https://img.shields.io/badge/python-%3E%3D3.10-blue.svg?style=flat-square)](https://python.org)
[![VS Code Marketplace](docs/badges/vscode-marketplace.svg)](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode)
[![license](https://img.shields.io/badge/license-MIT-green.svg?style=flat-square)](LICENSE)
[![Ecosystem](https://img.shields.io/badge/AI%20Ecosystem-Antigravity%20%7C%20Cursor%20%7C%20Claude%20%7C%20Copilot%20%7C%20Windsurf-orange.svg?style=flat-square)](docs/CLIENT_SUPPORT_MATRIX.md)

**Mục lục nhanh:** [Vấn Đề](#-synapse-hub-giải-quyết-vấn-đề-gì) • [Bắt Đầu 3 Phút](#-bắt-đầu-nhanh-trong-3-phút) • [Lệnh CLI](#-các-lệnh-cli-cốt-lõi-hàng-ngày) • [11 Cổng DoD](#-11-cổng-kiểm-định-chất-lượng-dod-gates) • [CI/CD & Hook](#-tích-hợp-cicd--pre-commit-hook) • [Sự Cố](#-xử-lý-sự-cố-nhanh) • [Tài Liệu](#-tài-liệu-kỹ-thuật--quản-trị-diátaxis)  
**Yêu cầu hệ thống:** `Python >= 3.10` (lõi thực thi), `Node.js >= 18.0.0` (khi dùng `npx` / `npm`), và `Git`. Kiểm tra nhanh: `npx @teevee98/synapse-hub doctor`.

---

## 💡 Synapse Hub Giải Quyết Vấn Đề Gì?

Khi lập trình viên và QA dùng AI (Cursor, Copilot, Claude Code, Antigravity) để viết test tự động, mã kiểm thử thường vướng 4 lỗi chết người sau:

| Khi để AI tự viết test (Chưa có Synapse) | Khi có Synapse Hub gác cổng 🛡️ |
| :--- | :--- |
| ❌ **Test "pass ảo":** Chạy xanh nhưng **0 assert** hoặc điều kiện luôn đúng. | ✅ **Phân tích AST tĩnh:** Bắt test rỗng, ép assertion có ý nghĩa thực. |
| ❌ **Sleep cứng bừa bãi:** Chèn `sleep(5000)` gây chậm và flaky trên CI. | ✅ **Ép dùng Smart Wait:** Cảnh báo sleep cứng và hướng dẫn chờ động. |
| ❌ **Tràn context AI:** Log CI 20.000 dòng làm AI quá tải, tốn token vô ích. | ✅ **Tóm tắt log lỗi (`distill`):** Giữ tín hiệu lỗi chính xác kèm exit code. |
| ❌ **Rò rỉ bảo mật:** AI vô tình commit mật khẩu hoặc API token plaintext. | ✅ **Chốt chặn Gate 6:** Quét và chặn chuỗi nhạy cảm trước khi commit. |

```mermaid
flowchart LR
    Raw["📄 <b>AI Test Scripts</b><br/><i>Playwright · Pytest · Cypress · Katalon</i>"]
    --> Linter["🔍 <b>AST Linter</b><br/>0-assert · No sleep · No swallow"]
    --> POM["🏛️ <b>Clean POM</b><br/>No raw XPath/CSS in specs"]
    --> Mut["🧬 <b>Mutation & Security</b><br/>Kill >= 80% · Zero secrets"]

    Mut ==>|Đạt 11/11 DoD| Pass["✅ <b>Sẵn Sàng Merge PR</b>"]
    Mut -.->|CI lỗi| Distill["⚡ <b>Tóm Tắt Log (distill)</b>"]
    Mut -.->|Vi phạm| Reject["❌ <b>Chặn & Tự Sửa (Reflexion)</b>"]

    classDef passClass fill:#1b4725,stroke:#2ea043,stroke-width:2px,color:#ffffff;
    classDef rejectClass fill:#4c1d1d,stroke:#da3633,stroke-width:2px,color:#ffffff;
    classDef distillClass fill:#7a5310,stroke:#d29922,stroke-width:2px,color:#ffffff;
    class Pass passClass;
    class Reject rejectClass;
    class Distill distillClass;
```

```text
$ npx @teevee98/synapse-hub lint ./tests
[CRITICAL] tests/login.spec.ts:14  EMPTY_TEST_CASE     — Test block contains 0 assertions (fake pass)
[WARNING]  tests/login.spec.ts:27  HARD_SLEEP_DETECTED — Replace waitForTimeout(5000) with web-first expect()
Health Score: 72.0% | Critical Defects: 1 | Status: BLOCKED (Fix before merge)
```

---

## ⚡ Bắt Đầu Nhanh Trong 3 Phút

Bạn **không cần học hết 51 kỹ năng** để bắt đầu. Chỉ cần 3 lệnh để kiểm tra ngay kho test hiện tại (hoặc xem **[⚡ Hướng Dẫn 1 Trang Cho Đội QC](docs/QC_QUICKSTART.md)**):

```bash
npx @teevee98/synapse-hub doctor        # 1. Kiểm tra Python/Node/Git
npx @teevee98/synapse-hub lint ./tests  # 2. Quét test pass ảo & sleep cứng
npx @teevee98/synapse-hub verify .      # 3. Chạy kiểm định 11 Cổng DoD
```

<details>
<summary><b>👔 Lối vào cho Manual QA / QC (Zero-Code — VS Code Extension & Excel 12 cột)</b></summary>

*Mục tiêu: Thiết kế test case, xuất file Excel 12 cột chuẩn Enterprise và chuyển đổi test case Markdown sang Playwright Clean POM mà không cần viết code.*

1. Cài [VS Code Extension](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) (hoặc `.vsix` offline tại [GitHub Releases](https://github.com/TeeVee98/Synapse-Hub/releases/latest)), hoặc chạy `npx @teevee98/synapse-hub ui` để mở Local Web Studio.
2. Mở biểu tượng **QA Sentinel Toolkit** trên thanh Activity Bar của VS Code → bấm **Export Excel Template**.
3. Tự động sinh mã Playwright Clean POM từ test case Markdown thủ công:
   ```bash
   npx @teevee98/synapse-hub scaffold-tc testcase.md --out .
   ```

</details>

<details>
<summary><b>🎓 Lối vào cho Sinh viên / Junior Automation (Playwright, Pytest)</b></summary>

*Mục tiêu: Tạo dự án mẫu chuẩn Clean POM, bắt lỗi test giả và xem báo cáo trực quan.*

```bash
npx @teevee98/synapse-hub new my-tests --template playwright --profile starter
cd my-tests && npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub fix ./tests --dry-run
npx @teevee98/synapse-hub ui   # hoặc: npx @teevee98/synapse-hub lint ./tests --html
```

</details>

<details>
<summary><b>🛡️ Lối vào cho Tech Lead / CI/CD Architect (Khởi tạo & Gắn Hook Pre-Push)</b></summary>

*Mục tiêu: Áp dụng 11 Cổng Chất Lượng DoD cho dự án hiện có và chặn rò rỉ secret/test rác tự động.*

```bash
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub init --profile standard
npx @teevee98/synapse-hub setup --target .
npx @teevee98/synapse-hub verify .
```

</details>

> 💡 **Kênh cài đặt chính thức:**
> - **Node.js / NPX (Khuyên dùng):** `npx @teevee98/synapse-hub` hoặc `npm install -g @teevee98/synapse-hub` — đóng gói đầy đủ 51 kỹ năng, `examples/`, cầu nối AI IDE (gọi lõi Python 3.10+ qua `bin/agent-qa.js` với 245 tên lệnh gồm bí danh).
> - **Python CLI & SDK:** `pip install git+https://github.com/TeeVee98/Synapse-Hub.git` (hỗ trợ `[excel,vision,treesitter,ai-optimizer,all]`, không cần Node.js) hoặc xem gói phát hành tại [PyPI](https://pypi.org/project/synapse-hub/), [GitHub Releases](https://github.com/TeeVee98/Synapse-Hub/releases/latest) (Standalone Binaries Windows/macOS/Linux & `.vsix`), và Docker GHCR.
>
> 📦 **Dự án mẫu Clean POM (`examples/`):** [🎭 Playwright TS](examples/playwright-crm-suite) • [🌲 Cypress](examples/cypress-ecommerce-suite) • [🐍 Pytest API](examples/pytest-api-suite) • [☕ Katalon](examples/katalon-suite) • [🌐 Selenium Java](examples/selenium-suite) • [📱 Mobile Appium](examples/mobile-crm-suite) • [⚡ Perf k6/Locust](examples/perf-backend-suite)

---

## 🛠️ Các Lệnh CLI Cốt Lõi Hàng Ngày

| Lệnh | Công Dụng Chính |
| :--- | :--- |
| `synapse-hub lint ./tests` | Bắt test pass ảo, sleep cứng, try-catch nuốt lỗi (TS/JS, Python, Groovy) |
| `synapse-hub verify .` | Chạy toàn diện 11 Cổng Kiểm Định DoD (Definition of Done) |
| `synapse-hub analyze` | Xuất báo cáo sức khỏe dự án (`PROJECT_HEALTH_REPORT.md`) |
| `synapse-hub distill --file path/to/ci.log` | Tóm tắt log CI (truyền `--exit-code` khi có mã thoát của runner) |
| `synapse-hub export-excel` | Tạo workbook test case trống 12 cột (cần `openpyxl`) |
| `synapse-hub mutate ./tests` | Ước lượng độ nhạy assertion (truyền `--test-cmd` để chạy đột biến thực) |
| `synapse-hub lint-docs` · `synapse-hub skillspector` · `synapse-hub mcp-serve` | Quét lệch tài liệu/link, kiểm toán bảo mật Skill/ASVS & chạy stdio MCP Server |

Với bảng Markdown, chạy `synapse-hub export-excel testcases.md -o cases.xlsx` để xuất trực tiếp sang Excel (mẫu trống có sẵn cột xác suất và tác động rủi ro). Xem phạm vi hỗ trợ OS/IDE tại [Ma trận hỗ trợ](docs/CLIENT_SUPPORT_MATRIX.md).

> 🤖 **Quy trình Agentic Verification (`/solo` & `/super-plan`):** Chạy vòng lặp Red QA → Blue Dev → Purple Auditor kèm mutation live (`>= 80%`) qua `python3 tools/orchestration/solo_runner.py` và lập kế hoạch DAG qua `python3 tools/design/super_plan_engine.py`.

---

## 🛡️ 11 Cổng Kiểm Định Chất Lượng (DoD Gates)

Mọi thay đổi mã nguồn kiểm thử đều đi qua 11 Cổng Chất Lượng trước khi merge PR (chi tiết mã lỗi tại [docs/QUALITY_GATES.md](docs/QUALITY_GATES.md)):

| Cổng | Nội Dung Kiểm Định | Tiêu Chuẩn Đạt |
| :--- | :--- | :--- |
| **Gate 1** | Mã hóa chuẩn UTF-8 No BOM | 0 byte BOM rác |
| **Gate 2** | Đường dẫn đa nền tảng | 0 đường dẫn tuyệt đối hardcoded |
| **Gate 3** | Kiến trúc Clean POM (Flat) | 0 raw locator XPath/CSS trong test script |
| **Gate 4** | Chống lệch tài liệu AI & Link | 0 PageClass ảo, 0 link tương đối hỏng |
| **Gate 5** | Danh sách đen file tạm | 0 file `.tmp`, heap dump làm bẩn git |
| **Gate 6** | Bảo vệ bí mật & mật khẩu | 0 plaintext token/credential |
| **Gate 7** | Quét lỗi tĩnh & test pass ảo | 0 test 0-assert, 0 sleep cố định |
| **Gate 8** | Kiểm thử đột biến Assertion | Phân tích tĩnh ghi `HEURISTIC_PASS`; chạy live với `--test-cmd` đạt `>= 80%` |
| **Gate 9** | Điều phối kỹ năng & xung đột | Độ tương đồng trigger `< 0.75` |
| **Gate 10** | Bằng chứng hiệu năng / tải | Chế độ Hub ghi `SKIPPED_NO_LOAD_ARTIFACT` khi thiếu artifact; dự án yêu cầu số đo thực |
| **Gate 11** | Tối ưu Token 15 tầng | Kiểm tra 9 tầng thực tế + báo cáo 6 tầng mô phỏng |

<details>
<summary><b>📊 Xem Bảng Phân Loại Mức Đảm Bảo (Assurance Tier Classification) & Pre-flight Integrity Guard</b></summary>

| Mức Đảm Bảo | Phạm Vi Áp Dụng | Bằng Chứng Cần Có |
| :--- | :--- | :--- |
| **Tự Động Quyết Định (`DETERMINISTIC`)** | Gates 1–7, Gate 9, đồng bộ phiên bản (`check_version_sync.py`), ranh giới quyền CI và parity CLI Node/Python. | Exit code `0` từ lần chạy cục bộ hoặc CI trên chính commit mục tiêu. |
| **Heuristic / Chạy Đột Biến Trực Tiếp (`HEURISTIC_OR_LIVE`)** | Gate 8 (`micro_mutator.py`: chế độ tĩnh ghi `HEURISTIC_PASS`; chế độ live yêu cầu `--test-cmd`) và 6/15 tầng `INFO / SIMULATION` của Gate 11. | Chỉ tính là bằng chứng sống khi chạy động với `--test-cmd` (live kill rate `>= 80%`). |
| **Phụ Thuộc Artifact / Tích Hợp Thực (`ARTIFACT_DEPENDENT`)** | Gate 10 (`.jtl` / `perf_metrics.json`), Dashboard telemetry (`serve_dashboard.py` đánh dấu `UNVERIFIED` khi thiếu artifact), và lane `rc-evidence-lane` (staging secrets fail-closed). | Artifact có timestamp, commit SHA và mã thoát `0`; không suy diễn từ giá trị mặc định. |
| **Sàn Cấu Hình vs Kết Quả CI (`SCOPED_FLOOR`)** | Ngưỡng coverage toàn cục `fail_under = 80` (CI đạt `80.26%`), `mypy` `strict = true` toàn bộ **359/359** module `tools/` với **0 waiver**, và `requirements.lock` pin SHA-256 đa nền tảng. | Cấu hình khóa mức sàn bắt buộc; số liệu thực tế luôn lấy từ báo cáo CI của commit hiện tại. |

*(Động cơ tích hợp sẵn Pre-flight Integrity Guard bảo toàn bản quyền tác giả Thế Vị @TeeVee98 & giấy phép MIT).*

</details>

---

## 🔄 Tích Hợp CI/CD & Pre-commit Hook

```yaml
# GitHub Actions (.github/workflows/verify.yml):
- name: Run Synapse Hub Quality Gates
  uses: TeeVee98/Synapse-Hub@v5.5.1
  with:
    mode: 'target'

# Hoặc chạy trực tiếp trên bất kỳ CI nào (GitLab, Bitbucket, Jenkins):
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
<summary><b>🔍 Chỉ báo cảnh báo mới phát sinh trong Pull Request (<code>--base-dir</code>)</b></summary>

Chế độ này **chỉ báo các lỗi lint mới phát sinh trong PR**, bỏ qua cảnh báo cũ đã tồn tại trên nhánh đích (ví dụ `main`):

- **Chạy trên máy local:** Đứng ở thư mục gốc nhánh PR, có sẵn bản checkout nhánh đích tại `../base`, rồi chạy:
  ```bash
  python tools/core/cli.py lint tests --base-dir ../base/tests
  ```
  *(Thêm `--format json` nếu cần đọc danh sách `all_defects` bằng script).*
- **Cách CI hoạt động:** Job `New test findings` (`pr-lint`) tải cả `base` và `head` của PR, chạy linter từ nhánh đích đối chiếu `tests/`, chỉ in file/dòng/giải thích cho cảnh báo mới.
- **Quy tắc đối chiếu & an toàn:** Lỗi cũ bị dời dòng vẫn được khớp theo nội dung; file đổi tên tính như file mới; thiếu thư mục `--base-dir` sẽ fail-closed với mã thoát `2`.

</details>

---

## 🔧 Xử Lý Sự Cố Nhanh

- **Thiếu Python >= 3.10 hoặc sai PATH khi chạy `npx`:** Chạy `npx @teevee98/synapse-hub doctor` để kiểm tra Python, Node.js, Git và trình duyệt.
- **Lỗi Gate 1 (UTF-8 BOM) hoặc encoding trên Windows:** Chạy `synapse-hub fix` hoặc bật lưu UTF-8 không BOM (`PYTHONIOENCODING=utf-8`).
- **Gate 4 báo lệch tài liệu / link hỏng:** Chạy `synapse-hub lint-docs` để định vị chính xác file Markdown và dòng bị lệch.

---

## 📚 Tài Liệu Kỹ Thuật & Quản Trị (Diátaxis)

| Nhóm Diátaxis | Tài Liệu | Mục Đích |
| :--- | :--- | :--- |
| **How-To Guides** | [🚀 Tích Hợp CI/CD](docs/CI_CD_INTEGRATION.md) • [🔌 Cài Đặt MCP Server](docs/MCP_SETUP.md) | Cấu hình GitHub Actions/GitLab CI và kết nối MCP với Cursor, Claude, Antigravity |
| **Reference** | [📖 Cẩm Nang CLI](docs/CLI_REFERENCE.md) • [🛡️ 11 Cổng DoD](docs/QUALITY_GATES.md) • [🧩 Ma Trận Hỗ Trợ Client](docs/CLIENT_SUPPORT_MATRIX.md) | Tra cứu 168 lệnh CLI, mã lỗi Gate 1–11 và phạm vi hỗ trợ từng AI IDE |
| **Explanation** | [🏛️ Kiến Trúc & So Sánh](docs/ARCHITECTURE.md) • [📜 Lịch Sử Phiên Bản](CHANGELOG.md) | Phân tích kiến trúc hệ thống, Clean POM và lịch sử phát hành |
| **Governance** | [🤝 Hướng Dẫn Đóng Góp](docs/CONTRIBUTING.md) • [🔒 Bảo Mật](SECURITY.md) • [⚖️ Quy Tắc Ứng Xử](.github/CODE_OF_CONDUCT.md) | Quy trình PR, báo cáo lỗ hổng bảo mật và chuẩn mực cộng đồng |

---

## 🙏 Lời Cảm Ơn & Bản Quyền

Synapse Hub được xây dựng bởi **Thế Vị ([@TeeVee98](https://github.com/TeeVee98))** dưới giấy phép [MIT License](LICENSE), kế thừa cảm hứng từ cộng đồng mã nguồn mở Agentic AI toàn cầu.

<details>
<summary><b>📜 Xem danh sách 20+ dự án & tác giả mã nguồn mở truyền cảm hứng (Credits & Acknowledgments)</b></summary>

- **Nguyên lý Tư duy & Tinh gọn:** [Andrej Karpathy](https://github.com/multica-ai/andrej-karpathy-skills) (Think Before Coding, Simplicity First), [Dietrich Gebert / Ponytail](https://github.com/DietrichGebert/ponytail) (7-Rung Reuse Ladder, Lazy Senior Review).
- **Kỷ luật & Quy trình Kỹ thuật:** [Jesse Vincent / Superpowers](https://github.com/obra/superpowers) (Iron Laws, TDD, Systematic Debugging, Worktree Isolation), [Ahmad Adi / Planning-with-Files](https://github.com/OthmanAdi/planning-with-files) (Durable 3-file Planning & Completion Gate).
- **Hệ thống & Đa tác nhân:** [Garry Tan / GStack](https://github.com/garrytan/gstack) (Runaway Stopper Sentinel, Pure Headless Invariant), [Seth Hobson / Agents](https://github.com/wshobson/agents) (Agent Personas), [Bloop AI / Vibe-Kanban](https://github.com/BloopAI/vibe-kanban) (Agent Worktree Coordination).
- **Bộ nhớ, AST & Trí thức Mã nguồn:** [Graphify](https://github.com/Graphify-Labs/graphify) (Knowledge Graph & Groovy AST), [Colby McHenry / Codegraph](https://github.com/colbymchenry/codegraph) (Local MCP Code Knowledge Graph), [thedotmack / Claude-Mem](https://github.com/thedotmack/claude-mem) (Hierarchical Memory OS).
- **Tối ưu Token & Quản trị Môi trường:** [Julius Brussee / Caveman](https://github.com/JuliusBrussee/caveman) (Terse Token Compression), [Jarrod Watts / Claude-HUD](https://github.com/jarrodwatts/claude-hud) (Statusline Telemetry HUD), [Kazuki Yamada / Repomix](https://github.com/yamadashy/repomix) (Repo Packaging & Token Estimation), [farion1231 / CC-Switch](https://github.com/farion1231/cc-switch) (Centralized Multi-Provider & Skill Sync), [musistudio / Claude-Code-Router](https://github.com/musistudio/claude-code-router) (Local Model Router Gateway).
- **Kiểm thử Trực quan & Thiết kế:** [NextLevelBuilder / UI-UX-Pro-Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (BM25 Design Intelligence), [Leonxlnx / Taste-Skill](https://github.com/Leonxlnx/taste-skill) (Mechanical Finish Gate), [Hassan El Mghari / Hallmark](https://github.com/Nutlope/hallmark) (Anti-Slop Linting), [Cathryn Lavery / Diagram-Design](https://github.com/cathrynlavery/diagram-design) (Self-contained Diagram Architecture).
- **Nền tảng & Tiêu chuẩn:** [Anthropic](https://github.com/anthropics/skills) (Agent Skills Standard & Webapp Testing), [Microsoft Playwright](https://github.com/microsoft/playwright-mcp) (Playwright MCP Contract), [GitHub](https://github.com/github/github-mcp-server) (GitHub MCP Server), [Firecrawl](https://github.com/firecrawl/firecrawl) (Web Data Extraction API), [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector) (Security Taxonomy).

*Chi tiết toàn bộ trích dẫn bản quyền và danh mục tham chiếu xem tại [NOTICE](NOTICE) và [docs/adopted-ecosystem-tools.md](docs/adopted-ecosystem-tools.md).*

</details>
