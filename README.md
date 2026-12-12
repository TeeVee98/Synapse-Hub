# 🧠 Synapse Hub — AI Test Quality Linter & Guardrails

*Bộ Linter & Chốt Chặn Chất Lượng Test Dành Cho Thời Đại AI Viết Code*

[🇻🇳 Tiếng Việt](README.md) | [🇬🇧 English Edition](README.en.md)

> **Định vị cốt lõi:** Bộ Linter & Guardrails độc lập (zero external dependencies cho core engine & DoD gates) bảo vệ độ tin cậy của test suite khi AI viết code — Tự động bắt test "pass ảo" (0 assert, tautology), phát hiện sleep cố định, rút gọn log CI/CD và giữ tín hiệu lỗi, tối ưu token 15 tầng và chuẩn hóa cấu trúc Clean POM.\
> **Tác giả:** Thế Vị ([@TeeVee98](https://github.com/TeeVee98)) | **Giấy phép:** [MIT License](LICENSE)  
> **Phiên bản:** `v5.5.1` | **Quy mô:** 51 Kỹ năng QA, 15 Vai trò AI Agent (9 Personas + 6 Specialists), 11 Cổng kiểm định DoD, 168 Lệnh CLI (245 tên gồm bí danh), 166 Công cụ trong danh mục, 7 Quy trình agent.

[![npm version](docs/badges/npm-version.svg)](https://www.npmjs.com/package/@teevee98/synapse-hub)
[![CI Quality Gates](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![node version](https://img.shields.io/badge/node-%3E%3D18.0.0-brightgreen.svg?style=flat-square)](https://nodejs.org)
[![python version](https://img.shields.io/badge/python-%3E%3D3.10-blue.svg?style=flat-square)](https://python.org)
[![Quality Gates](https://img.shields.io/badge/Quality%20Gates-11%2F11%20DoD%20PASS-success.svg?style=flat-square)](docs/QUALITY_GATES.md)
[![license](https://img.shields.io/badge/license-MIT-green.svg?style=flat-square)](LICENSE)
[![VS Code Marketplace](docs/badges/vscode-marketplace.svg)](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode)
[![Ecosystem](https://img.shields.io/badge/AI%20Ecosystem-Antigravity%20%7C%20Cursor%20%7C%20Claude%20%7C%20Copilot%20%7C%20Windsurf-orange.svg?style=flat-square)](docs/CLIENT_SUPPORT_MATRIX.md)

## 📑 Mục Lục & Yêu Cầu Hệ Thống

- **Mục lục nhanh:** [Vấn Đề Giải Quyết](#-synapse-hub-giải-quyết-vấn-đề-gì) • [Bắt Đầu Nhanh 3 Phút](#-bắt-đầu-nhanh-trong-3-phút-theo-vai-trò-universal-onboarding-) • [Lệnh CLI Cốt Lõi](#-các-lệnh-cli-cốt-lõi-hàng-ngày) • [11 Cổng DoD](#-11-cổng-kiểm-định-chất-lượng-dod-gates) • [Tích Hợp CI/CD](#-tích-hợp-cicd--pre-commit-hook) • [Xử Lý Sự Cố Nhanh](#-xử-lý-sự-cố-nhanh-quick-troubleshooting) • [Tài Liệu & Quản Trị](#-tài-liệu-kỹ-thuật--quản-trị-diátaxis)
- **Yêu cầu hệ thống (Prerequisites):** `Python >= 3.10` (bắt buộc cho lõi thực thi), `Node.js >= 18.0.0` (khi chạy qua `npx` / `npm`), và `Git`. Kiểm tra nhanh bằng `npx @teevee98/synapse-hub doctor`.

---

## 💡 Synapse Hub Giải Quyết Vấn Đề Gì?

Khi lập trình viên và QA dùng AI (Cursor, Copilot, Claude Code, Antigravity) để viết test tự động, AI thường sinh ra mã kiểm thử có vấn đề:

| Khi để AI tự viết test (Chưa có Synapse) | Khi có Synapse Hub gác cổng 🛡️ |
| :--- | :--- |
| ❌ **Test "pass ảo":** Chạy xanh nhưng có **0 câu lệnh assert**, không kiểm tra gì cả. | ✅ **Phân tích tĩnh:** Báo lỗi test rỗng, bắt buộc assertion có ý nghĩa. |
| ❌ **Dùng sleep cứng:** Chèn `sleep(5000)` bừa bãi làm test chậm và flaky trên CI. | ✅ **Ép dùng Smart Wait:** Tự động phát hiện và hướng dẫn thay thế smart wait. |
| ❌ **Tràn context AI:** Log CI dài 20.000 dòng làm AI quá tải, tốn token vô ích. | ✅ **Tóm tắt log lỗi:** Giữ dấu hiệu lỗi được phát hiện và mã thoát nếu được cung cấp. |
| ❌ **Thủng bảo mật:** AI vô tình commit mật khẩu hoặc API token dạng plaintext. | ✅ **Chốt chặn Gate 6:** Quét và chặn đứng chuỗi nhạy cảm trước khi commit. |

```mermaid
flowchart LR
    subgraph Inputs["1. Mã Kiểm Thử Ban Đầu"]
        AI["👨‍💻 <b>Lập trình viên / QA dùng AI</b><br/><i>(Cursor, Claude Code, Antigravity, Copilot)</i>"]
        -->|Sinh mã thô| Raw["📄 <b>Mã test tự động chưa kiểm định</b><br/><i>(Playwright, Pytest, Cypress, Katalon)</i>"]
    end

    subgraph Hub["🛡️ Synapse Hub — Bộ Linter & 11 Cổng Chất Lượng DoD"]
        direction LR
        Linter["🔍 <b>Cú Pháp Tĩnh AST</b><br/>• Bắt test 0-assert & pass ảo<br/>• Loại bỏ hoàn toàn sleep cố định<br/>• Ngăn nuốt ngoại lệ try-catch"]
        --> CleanPOM["🏛️ <b>Chuẩn Clean POM</b><br/>• Cấm raw XPath/CSS trong script<br/>• Đóng gói 100% vào BasePage<br/>• Chuẩn hóa Flat Architecture"]
        --> Mutator["🧬 <b>Micro-Mutation</b><br/>• Bơm đột biến vào câu assert<br/>• Bắt buộc Kill Score &gt;= 80%<br/>• Diệt sạch test assertion yếu"]
        --> Security["🔒 <b>Bảo Mật, Token & Bản Quyền</b><br/>• Quét sạch token/mật khẩu<br/>• Kiểm soát giảm token 15 tầng<br/>• Giữ bản quyền Thế Vị @TeeVee98"]
    end

    subgraph Outputs["3. Đầu Ra Đã Kiểm Định"]
        direction TB
        Pass["✅ <b>Test Suite Chuẩn Doanh Nghiệp</b><br/><i>(Đủ điều kiện Merge PR / Xanh CI/CD)</i>"]
        Distill["⚡ <b>Tóm tắt log lỗi (distill_log)</b><br/><i>(Giữ tín hiệu lỗi)</i>"]
        Reject["❌ <b>Hard Block Test Rác</b><br/><i>(Chặn đứng lỗi, tự sửa Reflexion K=3)</i>"]
    end

    Raw ==>|Nạp vào kiểm định| Linter
    Security ==>|Đạt 11/11 Cổng DoD| Pass
    Security -.->|Phát hiện lỗi CI| Distill
    Security -.->|Vi phạm chất lượng| Reject

    classDef passClass fill:#1b4725,stroke:#2ea043,stroke-width:2px;
    classDef rejectClass fill:#4c1d1d,stroke:#da3633,stroke-width:2px;
    classDef distillClass fill:#3b2d12,stroke:#d29922,stroke-width:2px;
    class Pass passClass;
    class Reject rejectClass;
    class Distill distillClass;
```

---

## ⚡ Bắt Đầu Nhanh Trong 3 Phút Theo Vai Trò (Universal Onboarding 🚀)

Bạn **không cần học hết 51 kỹ năng** hay 166 công cụ để bắt đầu. Nếu bạn cần bản tóm tắt 1 trang cho đội QC, xem ngay **[⚡ Hướng Dẫn Nhanh 1 Trang Cho Đội QC](docs/QC_QUICKSTART.md)** — hoặc chọn lối vào phù hợp nhất với bạn:

### 👔 1. Bạn là Manual QA / QC (Zero-Code)
> *Mục tiêu: Thiết kế test case, kiểm tra logic yêu cầu, xuất file Excel 12 cột chuẩn quốc tế và tự động chuyển đổi test case thủ công thành mã Clean POM mà không cần viết code.*
* **Bước 1:** Cài tiện ích [VS Code Extension](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) bằng 1 click từ Visual Studio Marketplace (hoặc cài offline từ gói `.vsix` tại [GitHub Releases](https://github.com/TeeVee98/Synapse-Hub/releases/latest)), hoặc gõ `npx @teevee98/synapse-hub ui` để mở Local Web Studio trên trình duyệt.
* **Bước 2:** Mở biểu tượng **QA Sentinel Toolkit** bên thanh Activity Bar của VS Code.
* **Bước 3:** Nhấp **Export Excel Template** để sinh ngay bảng test case chuẩn Enterprise.
* **Bước 4:** Tự động chuyển đổi test case Markdown thủ công thành mã Playwright Clean POM hoàn chỉnh:
  ```bash
  npx @teevee98/synapse-hub scaffold-tc testcase.md --out .
  ```

### 🎓 2. Bạn là Sinh viên / Junior Automation (Playwright, Pytest)
> *Mục tiêu: Tạo dự án test mẫu, phát hiện test giả và xem trước các chỉnh sửa được hỗ trợ.*
```bash
# 1. Khởi tạo dự án kiểm thử mẫu siêu tốc (Profile Starter thân thiện cho người mới):
npx @teevee98/synapse-hub new my-tests --template playwright --profile starter

# 2. Di chuyển vào thư mục và quét lỗi test pass ảo / sleep cứng ngay lập tức:
cd my-tests && npx @teevee98/synapse-hub lint ./tests

# 3. Xem trước các chỉnh sửa được hỗ trợ. Thay sleep thủ công khi điều kiện chờ phụ thuộc ứng dụng:
npx @teevee98/synapse-hub fix ./tests --dry-run

# 4. Mở bảng điều khiển Web Studio tương tác trực quan hoặc xuất báo cáo HTML:
npx @teevee98/synapse-hub ui
# hoặc: npx @teevee98/synapse-hub lint ./tests --html
```

### 🛡️ 3. Bạn là Tech Lead / CI/CD Architect
> *Mục tiêu: Tích hợp 11 Cổng Chất Lượng DoD vào GitHub Actions/GitLab CI, chặn rò rỉ secret token và test rác.*
```bash
# 1. Kiểm tra môi trường & điều kiện tiên quyết:
npx @teevee98/synapse-hub doctor

# 2. Khởi tạo cấu hình Synapse cho dự án hiện có (Profile Standard hoặc Enterprise):
npx @teevee98/synapse-hub init --profile standard

# 3. Gắn chốt chặn pre-push bảo vệ tự động:
npx @teevee98/synapse-hub setup --target .

# 4. Chạy kiểm định toàn diện 11 Cổng DoD trên CI/CD:
npx @teevee98/synapse-hub verify .
```

> 💡 **Các Kênh Cài Đặt Chính Thức (Node.js CLI & Python GitHub Source):**  
> - **Node.js / NPX (`npx @teevee98/synapse-hub` hoặc `npm install -g @teevee98/synapse-hub`):** Khuyên dùng — đóng gói đầy đủ toàn bộ kho kỹ năng, dự án mẫu `examples/`, và cầu nối AI IDE (gọi lõi Python 3.10+ qua `bin/agent-qa.js` với 245 tên lệnh cho phép, tính cả bí danh).\
> - **Python từ GitHub (`pip install git+https://github.com/TeeVee98/Synapse-Hub.git`):** Cài đặt lõi Python CLI + SDK (`synapse` / `synapse-hub` / `agent-qa`) trực tiếp từ mã nguồn GitHub với tùy chọn mở rộng `[excel,vision,treesitter,ai-optimizer,all]` (không cần Node.js). Các bản phát hành khác được lưu tại [GitHub Releases](https://github.com/TeeVee98/Synapse-Hub/releases/latest).
>
> 📦 **Kho Dự Án Mẫu Doanh Nghiệp (Reference Suites):** Xem các dự án mẫu đã chuẩn hóa Clean POM & Guardrails tại [`examples/`](examples/):  
> [🎭 Playwright TS](examples/playwright-crm-suite) • [🌲 Cypress E2E](examples/cypress-ecommerce-suite) • [🐍 Pytest API](examples/pytest-api-suite) • [☕ Katalon Studio](examples/katalon-suite) • [🌐 Selenium Java](examples/selenium-suite) • [📱 Mobile Appium](examples/mobile-crm-suite) • [⚡ Perf k6/Locust](examples/perf-backend-suite)

---

## 🛠️ Các Lệnh CLI Cốt Lõi Hàng Ngày

```bash
# Bắt test pass ảo, sleep cố định, try-catch nuốt lỗi (đa ngôn ngữ TS/JS, Python, Groovy):
synapse-hub lint ./tests

# Chạy toàn diện 11 Cổng Kiểm Định DoD (Definition of Done):
synapse-hub verify .

# Chẩn đoán và xuất báo cáo sức khỏe dự án (PROJECT_HEALTH_REPORT.md):
synapse-hub analyze

# Tóm tắt log CI. Truyền --exit-code khi có mã thoát của runner:
synapse-hub distill --file path/to/ci.log

# Tạo workbook test case trống gồm 12 cột (cần openpyxl):
synapse-hub export-excel

# Ước lượng độ nhạy của assertion. Truyền --test-cmd để chạy các đột biến:
synapse-hub mutate ./tests

# Kiểm tra chống lệch tài liệu/link, quét bảo mật Skill/ASVS & khởi chạy MCP Server:
synapse-hub lint-docs
synapse-hub skillspector
synapse-hub mcp-serve
```

Với bảng Markdown, chạy `synapse-hub export-excel testcases.md -o cases.xlsx` để xuất các cột của bảng. Mẫu trống có trường xác suất và tác động rủi ro. Xem phạm vi kiểm chứng cho hệ điều hành, IDE và ứng dụng bên ngoài trong [Ma trận hỗ trợ](docs/CLIENT_SUPPORT_MATRIX.md).


> 🤖 **Quy trình Agentic Verification (`/solo` & `/super-plan`):** Chạy vòng lặp đơn tác nhân Red QA → Blue Dev → Purple Auditor với kiểm thử đột biến trực tiếp (`>= 80%`) qua `python3 tools/orchestration/solo_runner.py` và lập kế hoạch Spec-Driven DAG qua `python3 tools/design/super_plan_engine.py`.

---

## 🛡️ 11 Cổng Kiểm Định Chất Lượng (DoD Gates)

Mọi thay đổi mã nguồn kiểm thử đều được kiểm chứng qua 11 Cổng Chất Lượng trước khi merge PR:

- **Gate 1:** Mã Hóa Chuẩn 100% UTF-8 No BOM (Zero byte rác)
- **Gate 2:** Đường Dẫn Linh Hoạt (Zero hardcoded absolute paths)
- **Gate 3:** Kiến Trúc Clean POM (Flat Architecture) (Zero locator trong test script)
- **Gate 4:** Chống Lệch Tài Liệu AI & Link Tương Đối (Zero hallucinated PageClasses & broken links)
- **Gate 5:** Danh Sách Đen File Tạm (Zero `.tmp`, heap dump làm bẩn git)
- **Gate 6:** Bảo Vệ Bí Mật & Mật Khẩu (Zero hardcoded credentials)
- **Gate 7:** Quét Lỗi Tĩnh & Bắt Test Pass Ảo (Zero 0-assert, zero sleep)
- **Gate 8** ghi `HEURISTIC_PASS` cho kết quả phân tích tĩnh. Chạy đột biến cần lệnh kiểm thử.
- **Gate 9:** Điều Phối Kỹ Năng & Ngăn Xung Đột (Similarity $< 0.75$)
- **Gate 10** kiểm tra bằng chứng tải. Chế độ Hub ghi `SKIPPED_NO_LOAD_ARTIFACT` khi thiếu bằng chứng. Chế độ dự án yêu cầu số đo. Bộ dữ liệu loopback chỉ đo endpoint kiểm thử của nó.
- **Gate 11** kiểm tra 9 tầng dùng trong môi trường thực tế và báo kết quả cho 6 tầng mô phỏng.

### Phân Loại Mức Đảm Bảo (Assurance Tier Classification)

| Mức Đảm Bảo | Phạm Vi Áp Dụng | Bằng Chứng Cần Có |
| :--- | :--- | :--- |
| **Tự Động Quyết Định (`DETERMINISTIC`)** | Gates 1–7, Gate 9, kiểm tra đồng bộ phiên bản (`check_version_sync.py`), ranh giới quyền CI và parity CLI Node/Python. | Exit code `0` từ lần chạy cục bộ hoặc CI trên chính commit mục tiêu. |
| **Heuristic / Chạy Đột Biến Trực Tiếp (`HEURISTIC_OR_LIVE`)** | Gate 8 (`micro_mutator.py`: chế độ tĩnh ghi `HEURISTIC_PASS`; chế độ live yêu cầu lệnh `--test-cmd`) và 6/15 tầng `INFO / SIMULATION` của Gate 11. | Chỉ tính là bằng chứng sống khi chạy với `--test-cmd` (live kill rate $\ge 80\%$). |
| **Phụ Thuộc Artifact / Tích Hợp Thực (`ARTIFACT_DEPENDENT`)** | Gate 10 (`.jtl` / `perf_metrics.json`), Dashboard telemetry (`serve_dashboard.py` đánh dấu `UNVERIFIED` khi thiếu artifact), và lane `rc-evidence-lane` (staging secrets fail-closed). | Artifact có timestamp, commit SHA và mã thoát bằng `0`; không suy diễn từ giá trị mặc định. |
| **Sàn Cấu Hình vs Kết Quả CI (`SCOPED_FLOOR`)** | Ngưỡng coverage `fail_under = 70` và nhóm `mypy` nghiêm ngặt theo gói (`disable_error_code = []` cho 12 module lõi trong `pyproject.toml`). | Cấu hình là mức sàn kiểm soát; số liệu thực tế luôn lấy từ báo cáo CI của commit hiện tại. |

*(Động cơ tích hợp sẵn cơ chế kiểm tra ngầm Pre-flight Integrity Guard bảo toàn bản quyền tác giả Thế Vị @TeeVee98 & giấy phép MIT. Xem chi tiết tiêu chuẩn, mã lỗi và cách khắc phục tại [docs/QUALITY_GATES.md](docs/QUALITY_GATES.md)).*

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

---

## 🔧 Xử Lý Sự Cố Nhanh (Quick Troubleshooting)

- **Thiếu Python >= 3.10 hoặc sai PATH khi chạy `npx`:** Chạy `npx @teevee98/synapse-hub doctor` để chẩn đoán bộ thông dịch Python/Node và phiên bản trình duyệt.
- **Lỗi Gate 1 (UTF-8 BOM) hoặc test fail do encoding trên Windows:** Chạy `synapse-hub fix` hoặc cấu hình trình soạn thảo lưu UTF-8 không BOM (`PYTHONIOENCODING=utf-8`).
- **Gate 4 báo lỗi sai lệch tài liệu / đường dẫn:** Chạy `synapse-hub lint-docs` để xác định chính xác file Markdown và dòng bị lệch so với mã nguồn thực tế.

---

## 📚 Tài Liệu Kỹ Thuật & Quản Trị (Diátaxis)

| Nhóm Diátaxis | Tài Liệu | Mục Đích |
| :--- | :--- | :--- |
| **How-To Guides** | [🚀 Tích Hợp CI/CD](docs/CI_CD_INTEGRATION.md) • [🔌 Cài Đặt MCP Server](docs/MCP_SETUP.md) | Cấu hình GitHub Actions/GitLab CI và kết nối MCP với Cursor, Claude, Antigravity |
| **Reference** | [📖 Cẩm Nang CLI](docs/CLI_REFERENCE.md) • [🛡️ 11 Cổng DoD](docs/QUALITY_GATES.md) • [🧩 Ma Trận Hỗ Trợ Client](docs/CLIENT_SUPPORT_MATRIX.md) | Tra cứu 168 lệnh CLI, mã lỗi Gate 1–11 và phạm vi hỗ trợ từng AI IDE |
| **Explanation** | [🏛️ Kiến Trúc & So Sánh](docs/ARCHITECTURE.md) • [📜 Lịch Sử Phiên Bản](CHANGELOG.md) | Phân tích kiến trúc hệ thống, Clean POM và lịch sử phát hành |
| **Governance** | [🤝 Hướng Dẫn Đóng Góp](docs/CONTRIBUTING.md) • [🔒 Bảo Mật](SECURITY.md) • [⚖️ Quy Tắc Ứng Xử](.github/CODE_OF_CONDUCT.md) | Quy trình PR, báo cáo lỗ hổng bảo mật và chuẩn mực cộng đồng |

---

## 🙏 Lời Cảm Ơn & Ghi Nhận Đóng Góp (Credits & Acknowledgments)

Synapse Hub kế thừa tinh hoa và được truyền cảm hứng sâu sắc từ cộng đồng mã nguồn mở toàn cầu, đặc biệt là hệ sinh thái Agentic AI & Claude Code:

- **Nguyên lý Tư duy & Tinh gọn:** [Andrej Karpathy](https://github.com/multica-ai/andrej-karpathy-skills) (Think Before Coding, Simplicity First), [Dietrich Gebert / Ponytail](https://github.com/DietrichGebert/ponytail) (7-Rung Reuse Ladder, Lazy Senior Review).
- **Kỷ luật & Quy trình Kỹ thuật:** [Jesse Vincent / Superpowers](https://github.com/obra/superpowers) (Iron Laws, TDD, Systematic Debugging, Worktree Isolation), [Ahmad Adi / Planning-with-Files](https://github.com/OthmanAdi/planning-with-files) (Durable 3-file Planning & Completion Gate).
- **Hệ thống & Đa tác nhân:** [Garry Tan / GStack](https://github.com/garrytan/gstack) (Runaway Stopper Sentinel, Pure Headless Invariant), [Seth Hobson / Agents](https://github.com/wshobson/agents) (Agent Personas), [Bloop AI / Vibe-Kanban](https://github.com/BloopAI/vibe-kanban) (Agent Worktree Coordination).
- **Bộ nhớ, AST & Trí thức Mã nguồn:** [Graphify](https://github.com/Graphify-Labs/graphify) (Knowledge Graph & Groovy AST), [Colby McHenry / Codegraph](https://github.com/colbymchenry/codegraph) (Local MCP Code Knowledge Graph), [thedotmack / Claude-Mem](https://github.com/thedotmack/claude-mem) (Hierarchical Memory OS).
- **Tối ưu Token & Quản trị Môi trường:** [Julius Brussee / Caveman](https://github.com/JuliusBrussee/caveman) (Terse Token Compression), [Jarrod Watts / Claude-HUD](https://github.com/jarrodwatts/claude-hud) (Statusline Telemetry HUD), [Kazuki Yamada / Repomix](https://github.com/yamadashy/repomix) (Repo Packaging & Token Estimation), [farion1231 / CC-Switch](https://github.com/farion1231/cc-switch) (Centralized Multi-Provider & Skill Sync), [musistudio / Claude-Code-Router](https://github.com/musistudio/claude-code-router) (Local Model Router Gateway).
- **Kiểm thử Trực quan & Thiết kế:** [NextLevelBuilder / UI-UX-Pro-Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (BM25 Design Intelligence), [Leonxlnx / Taste-Skill](https://github.com/Leonxlnx/taste-skill) (Mechanical Finish Gate), [Hassan El Mghari / Hallmark](https://github.com/Nutlope/hallmark) (Anti-Slop Linting), [Cathryn Lavery / Diagram-Design](https://github.com/cathrynlavery/diagram-design) (Self-contained Diagram Architecture).
- **Nền tảng & Tiêu chuẩn:** [Anthropic](https://github.com/anthropics/skills) (Agent Skills Standard & Webapp Testing), [Microsoft Playwright](https://github.com/microsoft/playwright-mcp) (Playwright MCP Contract), [GitHub](https://github.com/github/github-mcp-server) (GitHub MCP Server), [Firecrawl](https://github.com/firecrawl/firecrawl) (Web Data Extraction API), [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector) (Security Taxonomy).

*Chi tiết toàn bộ trích dẫn bản quyền và danh mục các kho mã nguồn tham chiếu được lưu trữ tại [NOTICE](NOTICE) và [docs/adopted-ecosystem-tools.md](docs/adopted-ecosystem-tools.md).*

### Cảnh báo mới trong pull request (`--base-dir`)

Chế độ này giúp **chỉ báo các lỗi lint mới phát sinh trong PR**, bỏ qua các cảnh báo cũ đã tồn tại trên nhánh đích (ví dụ `main`):

- **Chạy trên máy local:** Đứng ở thư mục gốc nhánh PR, chuẩn bị một bản checkout của nhánh đích tại `../base`, rồi chạy:
  ```bash
  python tools/core/cli.py lint tests --base-dir ../base/tests
  ```
  *(Thêm `--format json` nếu cần đọc danh sách `all_defects` bằng script).*
- **Cách CI hoạt động:** Trong GitHub Actions, job `New test findings` (`pr-lint`) tải cả hai phiên bản `base` và `head` của PR, chạy bộ linter từ nhánh đích (`base`) để đối chiếu `tests/`, rồi chỉ in tên file, số dòng cùng giải thích cho cảnh báo mới. Vì CI dùng linter của nhánh đích nên nhánh đích cần có sẵn `--base-dir` trước khi job này chạy thành công.
- **Quy tắc đối chiếu & an toàn:**
  - Lỗi cũ bị dời số dòng do chèn thêm dòng bên trên vẫn được khớp theo nội dung nên không bị báo lại.
  - File bị đổi tên được tính như file mới.
  - Nếu thiếu thư mục đối chiếu `--base-dir`, CLI báo lỗi và thoát với mã `2`; trong CI, bước checkout nhánh đích thất bại sẽ dừng job trước khi quét.
