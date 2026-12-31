<div align="center">

🌐 [Tiếng Việt](README.md) · [English](README.en.md)

<p align="center"><img src="assets/logo.svg" width="60" height="60" alt="Synapse Hub" /></p>

# Synapse Hub

**Biến yêu cầu thành bộ kiểm thử có bằng chứng chạy thật.**

Bộ kỹ năng QA chuẩn hóa cho trợ lý AI, đi kèm 11 cổng kiểm định chạy trực tiếp trong terminal và CI.<br>
Hỗ trợ bắt test "xanh giả", giữ sạch Clean POM và xuất bộ test Manual QA ra Excel.<br>
*Mọi lệnh kiểm tra cục bộ chạy hoàn toàn độc lập, không cần AI hay API key.*

[![CI](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![npm](https://img.shields.io/npm/v/%40teevee98%2Fsynapse-hub?style=flat-square&labelColor=0F172E&color=006C6A)](https://www.npmjs.com/package/@teevee98/synapse-hub)
[![PyPI](https://img.shields.io/pypi/v/synapse-hub?style=flat-square&labelColor=0F172E&color=006C6A)](https://pypi.org/project/synapse-hub/)
[![Python](https://img.shields.io/badge/python-3.10%2B-2058BD?style=flat-square&labelColor=0F172E)](https://www.python.org/)
[![MIT](https://img.shields.io/badge/license-MIT-00633A?style=flat-square&labelColor=0F172E)](LICENSE)

🔎 **[Tra cứu nhanh](https://teevee98.github.io/Synapse-Hub/vi/#interactive-playground)** · 📖 **[Sổ tay Wiki](https://github.com/TeeVee98/Synapse-Hub/wiki)** · ⚡ [Ví dụ 60 giây](#demo) · 🚀 [Bắt đầu nhanh](#start) · 🤖 [Tích hợp AI](#ai) · 📊 [Cổng chất lượng](#evidence) · 📚 [Tài liệu](#docs)

</div>

<br>

| 52 Kỹ năng QA | 15 Vai trò Agent | 11 Cổng kiểm định | 9 Quy trình đầu-cuối |
| :--- | :--- | :--- | :--- |
| Web, API, Mobile, Perf, Security & Manual RBT | 9 Personas + 6 Specialists kiểm định chéo | Test xanh giả, Clean POM, lộ secret, hiệu năng & mutation | `/manual`, `/super-plan`, `/solo`, `/debug`, `/review`, `/teamwork`, `/ship`, `/cu-live`, `/release-qa` |

<div align="center">

![Ảnh động minh họa quy trình phát hiện lỗi và sửa test](https://raw.githubusercontent.com/TeeVee98/Synapse-Hub/main/docs/diagrams/synapse-demo.vi.webp)

*Minh họa quy trình phát hiện lỗi từ pull request đến VS Code ([mở kích thước đầy đủ trên GitHub](https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/diagrams/synapse-demo.vi.webp))*

</div>

---

<a name="demo"></a>

[Hướng dẫn npm ngoại tuyến](CLIENT_GUIDE.md) · Dùng `synapse-hub capabilities` để xem các mô-đun đã cài và `synapse-hub new --interactive` để chọn mẫu dự án.

## Thử nhanh trong 60 giây: Bắt test "xanh giả" và sửa sang Clean POM

### Bước 1: Một bài test "xanh giả" không kiểm tra gì

Tạo file `tests/login.spec.ts` trong một thư mục trống. Đoạn test này chỉ chờ cứng 5 giây rồi báo pass, kể cả khi trang Dashboard chưa từng tải xong:

```ts
import { test } from '@playwright/test';
test('dashboard', async ({ page }) => {
  await page.waitForTimeout(5000);
});
```

### Bước 2: Quét ngay bằng một lệnh CLI

Từ thư mục chứa `tests/` (cần Node.js 18+), chạy:

```bash
npx @teevee98/synapse-hub lint ./tests
```

Kết quả trên terminal (exit code `1`):

```text
[Synapse Native-JS Linter] Scanned 1 file(s) | Clean: 0/1 | Critical: 1 | Warnings: 1 | Health: 0.0%
  [CRITICAL] EXCESSIVE_HARD_DELAY (tests/login.spec.ts:3) - Static sleep of 5000ms found ('await page.waitForTimeout(5000);'). Replace with dynamic Smart Wait.
  [WARNING] NO_ASSERTION_IN_TEST (tests/login.spec.ts:2) - Test contains no verification or assertion statements.
```

<a name="pom"></a>

### Bước 3: Sửa sang Clean POM và kiểm chứng bằng cả `lint` lẫn `verify`

Tách locator và assertion vào `pages/DashboardPage.ts` để `tests/login.spec.ts` chỉ giữ các bước nghiệp vụ (ví dụ nạp HTML trực tiếp để chạy thử độc lập; với ứng dụng thật, thay `setContent` bằng `page.goto(...)`):

**`pages/DashboardPage.ts`**

```ts
import { expect, type Page } from '@playwright/test';

export class DashboardPage {
  constructor(private readonly page: Page) {}

  async open() {
    await this.page.setContent('<h1>Dashboard</h1>');
  }

  async expectReady() {
    await expect(this.page.getByRole('heading', { name: 'Dashboard' })).toBeVisible();
  }
}
```

**`tests/login.spec.ts`**

```ts
import { test } from '@playwright/test';
import { DashboardPage } from '../pages/DashboardPage';

test('dashboard is ready', async ({ page }) => {
  const dashboard = new DashboardPage(page);
  await dashboard.open();
  await dashboard.expectReady();
});
```

Chạy lại bộ kiểm tra (và chạy `npx playwright test tests/login.spec.ts` khi đã cài Playwright để xác nhận test chạy thật trên trình duyệt):

```bash
npx @teevee98/synapse-hub lint .
npx @teevee98/synapse-hub init --profile standard --ci none --yes
npx @teevee98/synapse-hub verify . --config .synapse.json
```

> [!TIP]
> **Vì sao nên chạy cả `lint` và `verify`?** Nếu viết trực tiếp `page.locator('#dashboard')` ngay trong file test, `lint` vẫn trả về exit code `0`, nhưng **Gate 3** trong `verify` sẽ chặn vi phạm Clean POM và trả về exit code `1`. Với hai file tách lớp ở trên, cả `lint` lẫn `verify` (`6 PASS, 5 SKIPPED`) đều đạt.

---

<a name="start"></a>

## Bắt đầu nhanh (3 lộ trình chính)

Chọn đúng lộ trình theo nhu cầu của bạn. Nên xem [điều kiện cài đặt](#install) trước khi chạy và [câu hỏi thường gặp](#help) nếu gặp lỗi khi chạy.

| Lộ trình | Dành cho bạn khi muốn... | Lệnh trọng tâm |
| :--- | :--- | :--- |
| **[1. Kiểm thử tự động & CI](#track-1)** | Quét bộ test sẵn có, dựng dự án Playwright mới hoặc siết cổng CI | `lint`, `new`, `init`, `verify` |
| **[2. Kết nối Trợ lý AI](#track-2)** | Gắn 52 kỹ năng & 8 quy trình QA vào Codex, Claude, Cursor, Windsurf... | `setup --target .` |
| **[3. Manual QA/QC & Tra cứu nhanh](#track-3)** | Xuất mẫu Excel 12 cột chuẩn hoặc tra cứu kỹ năng / thử linter trên web | `export-excel` · [Tra cứu nhanh](https://teevee98.github.io/Synapse-Hub/vi/#interactive-playground) |

<details>
<summary><b>Tra cứu nhanh lệnh trực tiếp trong terminal (<code>help</code>)</b></summary>

Chạy `synapse-hub help --start --lang vi` (hoặc `node bin/agent-qa.js help --start --lang vi` nếu chạy từ mã nguồn Hub) để xem hướng dẫn ngay trên terminal:

| Bạn muốn làm gì? | Lệnh |
| :--- | :--- |
| Tìm lệnh bằng tiếng Việt không dấu | `synapse-hub help --search "xuat excel" --lang vi` |
| Xem ví dụ và yêu cầu môi trường | `synapse-hub help lab heal --lang vi` |
| Tra cứu tên chuẩn từ bí danh | `synapse-hub help jira --lang vi` |
| Lấy kết quả cho công cụ tự động | `synapse-hub help verify --json` |

</details>

<a name="track-1"></a>

### 1. Kiểm thử tự động & CI

**Quét bộ test hiện có** (thay `./tests` bằng thư mục thực tế):

```bash
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub lint ./tests
```

Khi đường dẫn sai hoặc không có file hợp lệ, `lint` trả về exit code `2` và ghi `NO_ELIGIBLE_FILES` trong JSON để tránh báo pass nhầm trên thư mục trống.

**Hoặc tạo nhanh dự án Playwright chuẩn Clean POM:**

```bash
npx @teevee98/synapse-hub new my-tests --template playwright --profile starter
cd my-tests
npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub verify .
```

Khung dự án gồm `pages/`, `tests/`, `synapse.config.json`. Với cấu trúc mặc định này, `lint` quét 6 file và `verify` báo `3 PASS, 8 SKIPPED`. Tiếp theo chạy `npm install`, cài trình duyệt Playwright và chạy `npm test`.

**Áp dụng chính sách cho nhóm & CI:** dùng cặp lệnh `init` + `verify . --config .synapse.json` ở Bước 3 (xem thêm [Hướng dẫn CI/CD](docs/guides/CI_CD_INTEGRATION.md)).

<details>
<summary><b>Ví dụ tích hợp GitHub Actions (sau bước checkout)</b></summary>

Commit tệp `.synapse.json` vào kho mã nguồn và thêm bước sau vào workflow:

```yaml
- uses: TeeVee98/Synapse-Hub@v10.6.0
  with:
    mode: target
    config: .synapse.json
    pr-comment: 'false'
    upload-sarif: 'false'
```

</details>

<a name="track-2"></a>

### 2. Kết nối Trợ lý AI

Tại thư mục gốc dự án Git, xem trước danh sách file sẽ tạo rồi cài cấu hình cục bộ:

```bash
npx @teevee98/synapse-hub setup --target . --dry-run
npx @teevee98/synapse-hub setup --target . --local-only --no-git-hook
```

Kiểm tra `PROJECT_AI_GUIDE.md`, `synapse.config.json` và `git status --short`, đối chiếu [bảng 6 trợ lý AI](#ai) rồi mở một phiên chat mới.

<a name="track-3"></a>

### 3. Manual QA/QC & Tra cứu nhanh

**Tạo mẫu Excel 12 cột** cho kiểm thử thủ công (yêu cầu Python có `openpyxl`):

```bash
npx @teevee98/synapse-hub export-excel -o cases.xlsx
```

File tạo ra có sẵn khung 12 cột chuẩn (0 ca kiểm thử), dùng cùng [prompt `/manual`](#flows) để sinh test case và bảng truy vết từ tài liệu yêu cầu.

**Không muốn cài gì trước?** Mở [Tra cứu nhanh](https://teevee98.github.io/Synapse-Hub/vi/#interactive-playground) trên trình duyệt để duyệt danh mục kỹ năng, tìm lệnh phù hợp và dùng thử trình kiểm tra code trực tiếp (so sánh mẫu Playwright lỗi với Clean POM).

---

<a name="install"></a>

## Cài đặt

| Kênh | Lệnh / Nguồn | Yêu cầu & Ghi chú |
| :--- | :--- | :--- |
| **npx** | `npx @teevee98/synapse-hub <lệnh>` | Node.js 18+ và npm. Quét JS/TS chạy trực tiếp bằng Node; đầy đủ tính năng cần thêm Python 3.10+ trên `PATH` và Git. |
| **npm** | `npm install -D @teevee98/synapse-hub`<br>`npm install -g @teevee98/synapse-hub` | Cài cục bộ vào dự án (`-D`) hoặc toàn cục (`-g`). Tách biệt với lệnh `setup` cho AI IDE. |
| **Python CLI** | `python -m pip install git+https://github.com/TeeVee98/Synapse-Hub.git` | Chạy thuần Python (`agent-qa --version`, `agent-qa doctor`, `agent-qa lint ./tests`) không cần Node. Xem thêm [PyPI](https://pypi.org/project/synapse-hub/); cài `openpyxl` nếu xuất Excel. |
| **VS Code** | [Tiện ích VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) | Giao diện trực quan trong editor để chạy lint và xem cổng chất lượng. |

---

<a name="ai"></a>

## Tích hợp Trợ lý AI & Quy trình

Theo [ma trận hỗ trợ](docs/CLIENT_SUPPORT_MATRIX.md), cả sáu môi trường được tích hợp theo cơ chế **Configuration Only** (triển khai quy tắc, kỹ năng và lệnh ngay trong repo dự án):

| Trợ lý AI | Tệp triển khai trong dự án | Cách kiểm tra nhanh trong phiên mới |
| :--- | :--- | :--- |
| **OpenAI Codex** | `AGENTS.md`, `.agents/skills/`, `.codex/config.toml` | Tìm `clean-pom-crafter` trong danh sách kỹ năng (profile `core`); kiểm tra MCP riêng. |
| **Claude Code** | `CLAUDE.md`, `.claude/commands/` | Kiểm tra `CLAUDE.md` và tìm lệnh `review` trong `.claude/commands/`. |
| **Cursor** | `.cursor/rules/synapse-qa.mdc` | Mở mục project rules; thử hỏi trợ lý nên đặt locator ở đâu. |
| **Windsurf** | `.windsurfrules`, `.windsurf/workflows/` | Kiểm tra `.windsurfrules` và tìm quy trình `debug` trong `.windsurf/workflows/`. |
| **GitHub Copilot** | `.github/copilot-instructions.md` | Kiểm tra phần References/Instructions trong khung chat để chắc chắn Copilot đã nạp file hướng dẫn. |
| **Antigravity** | `PROJECT_AI_GUIDE.md` | Nạp làm ngữ cảnh dự án (`setup --global` hỗ trợ đăng ký plugin tại `~/.gemini/config/plugins`). |

> [!NOTE]
> **MCP Server (stdio):** Hỗ trợ `tools/list` và gọi công cụ trực tiếp như `synapse_lint` qua gói npm hoặc `agent-qa mcp-serve` trong Python. Xem chi tiết cấu hình tại [Hướng dẫn MCP](docs/guides/MCP_SETUP.md).

<a name="flows"></a>

### 8 prompt mẫu để bắt đầu

Sao chép và điều chỉnh theo file trong dự án của bạn (dùng tên quy trình làm lệnh tắt nếu IDE hỗ trợ):

**1. Thiết kế test case Manual QA & truy vết yêu cầu**

```text
/manual Đọc yêu cầu đặt lại mật khẩu trong story.md. Tạo test case cho link hết hạn và link đã sử dụng. Đánh dấu yêu cầu chưa rõ.
```

*Kiểm chứng:* Đối chiếu mã yêu cầu, lint bộ test case, xuất Excel và kiểm tra lại số dòng kèm bảng truy vết.

**2. Viết test Playwright theo chuẩn Clean POM**

```text
Dùng clean-pom-crafter viết test Playwright cho trang tổng quan. Đặt locator trong Page Object.
```

*Kiểm chứng:* Chạy `lint`, Gate 3 và Playwright. Đối chiếu với [hai file mẫu](#pom) và kiểm tra log chạy thật.

<details>
<summary><b>6 quy trình từ lập kế hoạch đến rà soát phát hành (/super-plan → /ship)</b></summary>

| Quy trình | Prompt mẫu | Đầu ra & Cách kiểm chứng |
| :--- | :--- | :--- |
| `/super-plan` | `/super-plan Lập kế hoạch thêm bộ lọc ngày. Xét ngày trống và khoảng ngày đảo ngược.` | Kế hoạch có tiêu chí nghiệm thu; kiểm tra phụ thuộc và lệnh xác minh bằng `lint-plan`. |
| `/solo` | `/solo Thực hiện lần lượt các mốc trong kế hoạch bộ lọc. Ghi lại test lỗi trước khi sửa.` | Thay đổi kèm bằng chứng Red → Green trên cùng bộ test cho từng mốc. |
| `/debug` | `/debug Tái hiện lỗi timeout trong auth.spec.ts từ ci.log. Không tăng thời gian chờ.` | Rút gọn log bằng `distill`, tái hiện nguyên nhân gốc và chạy lại test xác nhận. |
| `/review` | `/review Tìm test vẫn xanh khi đăng nhập thất bại. Chỉ ra tệp và dòng cần sửa.` | Danh sách phát hiện kèm file/dòng, đối chiếu với một lần chạy cố tình cho đăng nhập lỗi. |
| `/teamwork` | `/teamwork Tách kiểm thử API và giao diện thành hai phần độc lập. Dừng nếu cùng sửa một tệp.` | Chỉ dùng khi host hỗ trợ chạy song song và có xác nhận; kiểm tra để các tác vụ không sửa chung file. |
| `/ship` | `/ship Kiểm tra điều kiện phát hành. Báo cổng lỗi, cổng bỏ qua và bằng chứng còn thiếu. Không phát hành.` | Báo cáo `verify` đối chiếu chính sách nhóm để người phụ trách quyết định phát hành. |

</details>

---

<a name="evidence"></a>

## Đọc kết quả & 11 Cổng chất lượng

`lint` phân tích chất lượng mã nguồn test. `verify` đánh giá chính sách dự án qua tối đa **11 cổng chất lượng**.

> [!IMPORTANT]
> **`SKIPPED` không phải `PASS`.** Khi lệnh hoàn tất nhưng có cổng bị bỏ qua hoặc chỉ ước lượng tĩnh, báo cáo ghi rõ `PARTIAL_VERIFICATION` và chỉ tính các cổng đạt trực tiếp vào `summary.passed`.

Kết quả thực tế khi chạy `verify` trên hai tệp mẫu Clean POM theo từng `--profile`:

| Profile | Kết quả mẫu | Cổng thực thi | Phù hợp với |
| :--- | :--- | :--- | :--- |
| `starter` | `3 PASS, 8 SKIPPED` | Cổng 1, 6, 7 | Dự án mới làm quen (chưa bật kiểm tra Clean POM). |
| `standard` | `6 PASS, 5 SKIPPED` | Cổng 1, 2, 3, 5, 6, 7 | Đội automation cần siết Clean POM, đường dẫn và file tạm. |
| `enterprise` | Bật toàn bộ 11 cổng | Cổng 1 → 11 | Chính sách đầy đủ (Cổng 8 cần mã nguồn có logic để chạy mutation, Cổng 10 cần báo cáo hiệu năng như `reports/perf/k6_summary.json`). |

Ở chế độ tĩnh, Gate 8 chỉ ước lượng độ nhạy assertion. Muốn đo thực nghiệm cần chạy live mutation trên bộ test thật. Xem thêm phạm vi đánh giá tại [benchmarks/qa_eval/README.md](benchmarks/qa_eval/README.md).

### Kiến trúc phối hợp

```mermaid
flowchart LR
  subgraph AI["AI Assistant Layer"]
    A[Yêu cầu] --> B[Trợ lý AI]
    B --> C[Kỹ năng & Quy tắc QA]
    C --> D[Quy trình thực hiện]
  end

  subgraph Verify["Deterministic CLI & CI Layer"]
    D --> E[CLI & Bộ test]
    F[Người dùng / CI] --> E
    E --> G[Bằng chứng & Phản hồi]
  end

  G --> H[Người phụ trách rà soát]
```

Trợ lý AI đọc yêu cầu, áp dụng kỹ năng và quy trình QA để tạo hoặc sửa test, sau đó CLI chạy quy tắc kiểm tra trên file thật và trả về bằng chứng. Khi có lỗi, bạn xem kết quả, sửa nguyên nhân gốc rồi chạy lại. Người kiểm thử vẫn giữ quyết định cuối cùng về nghiệp vụ.

### So sánh năng lực AI giữa hai phiên bản

Chạy `python -m tools.report.ai_upgrade baseline.json candidate.json` từ thư mục Hub để so sánh số lỗi phát hiện được, bỏ sót và cảnh báo sai trên cùng bộ test case. Thêm `--memory-db .synapse/runtime/qa.db` để lưu các lỗi từng bị bỏ sót cho lần chạy sau. Xem [Hướng dẫn so sánh phiên bản](docs/guides/ai-upgrade.md) để lấy dữ liệu mẫu, đối chiếu token với số liệu nhà cung cấp và xem điều kiện dùng `--gate`.

### Học từ kết quả sửa lỗi

Sau khi kiểm thử, bạn có thể ghi nhận kết quả sửa lỗi để Hub gợi ý lại nếu lỗi tương tự lặp lại trong cùng dự án và module:

```bash
synapse-hub lab heal feedback --error "ReceiptGridError after 3s" --module Grid --patch "readTotal()" --outcome pass --run-id ci-184
synapse-hub lab heal query --error "ReceiptGridError after 1s" --module Grid --json
```

Nếu lần chạy sau thất bại, chỉ cần gửi lại `--outcome fail` kèm mã lượt chạy mới để Hub ngừng gợi ý cách sửa đó ([cách xếp hạng, giới hạn lưu trữ và tùy chọn tắt](docs/adr/ADR-0079-repair-learning.md)).

---

<a name="help"></a>

## Câu hỏi thường gặp & Gỡ cài đặt

<details>
<summary><b>Chi phí, API key và chế độ ngoại tuyến</b></summary>

- CLI mã nguồn mở theo giấy phép MIT. Kiểm tra cục bộ không cần API key hay tài khoản AI.
- Sau khi cài đặt đủ gói, `lint` chạy được ngoại tuyến. Trợ lý AI và dịch vụ CI có thể phát sinh chi phí hoặc truyền dữ liệu theo cấu hình riêng. Hãy che thông tin nhạy cảm (token, mật khẩu, API key) trước khi chia sẻ log.

</details>

<details>
<summary><b>Thu hẹp phạm vi IDE, kỹ năng hoặc dùng độc lập</b></summary>

- Lệnh `lint` và `verify` chạy hoàn toàn độc lập không cần kết nối AI.
- Khi dùng `setup`, thêm `--ide codex --profile core` để giới hạn IDE và bộ kỹ năng (profile kỹ năng này tách biệt với `--profile` cổng kiểm tra của `init`).
- Nếu bỏ `--no-git-hook` trong kho Git, kiểm tra lại `pre-push` và `post-merge`.

</details>

<details>
<summary><b>Cập nhật hoặc gỡ bỏ an toàn</b></summary>

Cập nhật theo kênh cài đặt (ví dụ `npm update @teevee98/synapse-hub`), sau đó chạy lại `setup --target . --dry-run`. Trước khi gỡ, sao lưu cấu hình riêng và chạy xem trước:

```bash
npx @teevee98/synapse-hub setup --target . --uninstall --dry-run
```

Chỉ bỏ `--dry-run` sau khi kiểm tra danh sách tệp sẽ gỡ (có thể gồm `synapse.config.json` và tệp trạng thái), sau đó gỡ riêng CLI bằng `npm uninstall @teevee98/synapse-hub` (hoặc `python -m pip uninstall synapse-hub`).

</details>

---

<a name="docs"></a>

## Tài liệu & Đóng góp

| Nhóm | Liên kết |
| :--- | :--- |
| **Bắt đầu & Ví dụ** | [Sổ tay Wiki](https://github.com/TeeVee98/Synapse-Hub/wiki) · [Hướng dẫn QC](docs/guides/QC_QUICKSTART.md) · [Ví dụ Playwright](examples/playwright-crm-suite/) · [Ví dụ Pytest](examples/pytest-api-suite/) |
| **Tài liệu kỹ thuật** | [Tra cứu CLI](docs/CLI_REFERENCE.md) · [Cổng chất lượng](docs/reference/QUALITY_GATES.md) · [Kiến trúc](docs/ARCHITECTURE.md) · [Trang tài liệu](https://teevee98.github.io/Synapse-Hub/vi/) |
| **Cộng đồng & Quy chuẩn** | [Đóng góp](docs/CONTRIBUTING.md) · [Báo lỗi](https://github.com/TeeVee98/Synapse-Hub/issues/new/choose) · [Thảo luận](https://github.com/TeeVee98/Synapse-Hub/discussions) · [Bảo mật](SECURITY.md) · [Quy tắc ứng xử](.github/CODE_OF_CONDUCT.md) · [Thay đổi](CHANGELOG.md) |

<details>
<summary><b>Thông số phiên bản & Hướng dẫn rút gọn log báo lỗi</b></summary>

> **Phiên bản:** `v10.6.0` | **Quy mô:** 52 Kỹ năng QA, 15 Vai trò AI Agent (9 Personas + 6 Specialists), 11 Cổng kiểm định DoD, 184 Lệnh CLI (261 tên gồm bí danh), 166 Công cụ trong danh mục, 9 Quy trình agent.

Khi gửi báo lỗi, đính kèm phiên bản, lệnh, mã thoát và ví dụ tối thiểu. Với log CI dài, rút gọn trước bằng lệnh sau và xóa thông tin nhạy cảm:

```bash
npx @teevee98/synapse-hub distill --file path/to/ci.log
```

</details>

<details>
<summary><b>Công cụ tối ưu ngữ cảnh, bộ lọc TOML & kiểm tra an toàn đa ngôn ngữ (ADR-0094)</b></summary>

- **Phát hiện lệnh bỏ lỡ nén & học sửa lỗi CLI (offline):**
  ```bash
  npx @teevee98/synapse-hub discover --discover --files events.jsonl --json
  npx @teevee98/synapse-hub heal mine-corrections --events events.jsonl --persist --json
  ```
- **Chế độ chỉ đọc cho Meta-Tool MCP & kiểm tra bijection checksum phát hành:**
  ```bash
  npx @teevee98/synapse-hub meta-mcp --read-only-default   # hoặc SYNAPSE_MCP_READ_ONLY=1 / synapse.config.json::context_runtime
  npx @teevee98/synapse-hub package-release --output-dir dist --verify-checksums dist/SHA256SUMS
  ```
- **Bộ lọc TOML & cổng tự động:** 8 bộ lọc QA mặc định (`pre-commit`, `pytest-summary`, `playwright-noise`, `vitest-noise`, `git-compact`, `npm-noise`, `gradle-katalon`, `docker-build`) cùng drop-in `.synapse/filters/*.toml`; `call_graph_indexer.py` hỗ trợ kiểm tra symbol chưa có test và an toàn xóa cho Python, TypeScript/JavaScript và Groovy; **Gate 11** tự động chạy kiểm tra hồi quy `nDCG@5 >= 0.95`.

</details>

---

## Bản quyền & Ghi nhận

Synapse Hub do **Thế Vị ([@TeeVee98](https://github.com/TeeVee98))** phát triển theo giấy phép [MIT License](LICENSE), học hỏi nhiều ý tưởng thiết kế từ cộng đồng mã nguồn mở.

<details>
<summary><b>Danh sách dự án và tác giả mã nguồn mở tham chiếu (Credits)</b></summary>

- **Tư duy kỹ thuật & tối giản:** [Andrej Karpathy](https://github.com/multica-ai/andrej-karpathy-skills) (Think Before Coding, Simplicity First), [Dietrich Gebert / Ponytail](https://github.com/DietrichGebert/ponytail) (7-Rung Reuse Ladder, Lazy Senior Review).
- **Quy trình kiểm thử & kỷ luật kỹ thuật:** [Jesse Vincent / Superpowers](https://github.com/obra/superpowers) (Iron Laws, TDD, Systematic Debugging, Worktree Isolation), [Ahmad Adi / Planning-with-Files](https://github.com/OthmanAdi/planning-with-files) (Durable 3-file Planning & Completion Gate).
- **Điều phối đa tác nhân:** [Garry Tan / GStack](https://github.com/garrytan/gstack) (Runaway Stopper Guard, Pure Headless Invariant), [Seth Hobson / Agents](https://github.com/wshobson/agents) (Agent Personas), [Bloop AI / Vibe-Kanban](https://github.com/BloopAI/vibe-kanban) (Agent Worktree Coordination).
- **Bộ nhớ, AST và phân tích mã nguồn:** [Graphify](https://github.com/Graphify-Labs/graphify) (Knowledge Graph & Groovy AST), [Colby McHenry / Codegraph](https://github.com/colbymchenry/codegraph) (Local MCP Code Knowledge Graph), [thedotmack / Claude-Mem](https://github.com/thedotmack/claude-mem) (Hierarchical Memory OS).
- **Tối ưu token & công cụ môi trường:** [Julius Brussee / Caveman](https://github.com/JuliusBrussee/caveman) (Terse Token Compression), [Jarrod Watts / Claude-HUD](https://github.com/jarrodwatts/claude-hud) (Statusline Telemetry HUD), [Kazuki Yamada / Repomix](https://github.com/yamadashy/repomix) (Repo Packaging & Token Estimation), [farion1231 / CC-Switch](https://github.com/farion1231/cc-switch) (Centralized Multi-Provider & Skill Sync), [musistudio / Claude-Code-Router](https://github.com/musistudio/claude-code-router) (Local Model Router Gateway).
- **Kiểm thử trực quan & thiết kế:** [NextLevelBuilder / UI-UX-Pro-Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (BM25 Design Intelligence), [Leonxlnx / Taste-Skill](https://github.com/Leonxlnx/taste-skill) (Mechanical Finish Gate), [Hassan El Mghari / Hallmark](https://github.com/Nutlope/hallmark) (Anti-Slop Linting), [Cathryn Lavery / Diagram-Design](https://github.com/cathrynlavery/diagram-design) (Self-contained Diagram Architecture).
- **Nền tảng & chuẩn giao tiếp:** [Anthropic](https://github.com/anthropics/skills) (Agent Skills Standard & Webapp Testing), [Microsoft Playwright](https://github.com/microsoft/playwright-mcp) (Playwright MCP Contract), [GitHub](https://github.com/github/github-mcp-server) (GitHub MCP Server), [Firecrawl](https://github.com/firecrawl/firecrawl) (Web Data Extraction API), [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector) (Security Taxonomy).

*Chi tiết trích dẫn bản quyền và giấy phép xem tại [NOTICE](NOTICE) và [docs/reference/adopted-ecosystem-tools.md](docs/reference/adopted-ecosystem-tools.md).*

</details>
