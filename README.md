<div align="center">

🌐 [Tiếng Việt](README.md) · [English](README.en.md)

# 🧠 Synapse Hub

**Biến yêu cầu thành bộ kiểm thử có bằng chứng thực thi.**

Bộ kỹ năng QA chuẩn hóa cho trợ lý AI kết hợp 11 cổng kiểm định chạy trực tiếp trong terminal và CI —<br>
giúp bắt lỗi test "xanh giả", giữ sạch Clean POM và xuất bộ test Manual QA ra Excel.<br>
*Mọi lệnh kiểm tra cục bộ chạy hoàn toàn độc lập, không cần AI hay API key.*

[![CI](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![npm](https://img.shields.io/npm/v/%40teevee98%2Fsynapse-hub)](https://www.npmjs.com/package/@teevee98/synapse-hub)
[![PyPI](https://img.shields.io/pypi/v/synapse-hub)](https://pypi.org/project/synapse-hub/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

🔎 **[Tra cứu nhanh](https://teevee98.github.io/Synapse-Hub/vi/#interactive-playground)** · 📖 **[Sổ tay Wiki](https://github.com/TeeVee98/Synapse-Hub/wiki)** · ⚡ [Ví dụ 60 giây](#demo) · 🚀 [Bắt đầu nhanh](#start) · 🤖 [Tích hợp AI](#ai) · 📊 [Cổng chất lượng](#evidence) · 📚 [Tài liệu](#docs)

</div>

<br>

| 🧩 52 Kỹ năng QA | 🎭 15 Vai trò Agent | 🛡️ 11 Cổng kiểm định | 🧭 7 Quy trình đầu–cuối |
| :--- | :--- | :--- | :--- |
| Web, API, Mobile, Perf, Security & Manual RBT | 9 Personas + 6 Specialists kiểm định chéo | Fake-pass, Clean POM, bí mật, hiệu năng & đột biến | `/manual`, `/super-plan`, `/solo`, `/debug`, `/review`, `/teamwork`, `/ship` |

<div align="center">

![Minh họa hoạt ảnh phát hiện lỗi và sửa test](https://raw.githubusercontent.com/TeeVee98/Synapse-Hub/main/docs/diagrams/synapse-demo.vi.webp)

*Minh họa quy trình phát hiện lỗi từ pull request đến VS Code — [Mở kích thước đầy đủ trên GitHub](https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/diagrams/synapse-demo.vi.webp)*

</div>

---

<a name="demo"></a>

## ⚡ Thấy ngay trong 60 giây: Lỗi → Bắt lỗi → Sửa chuẩn Clean POM

### Bước 1 · Một bài test "xanh giả" không kiểm tra gì

Tạo tệp `tests/login.spec.ts` trong một thư mục thử nghiệm trống. Bài test này chỉ đợi 5 giây rồi báo đạt dù trang tổng quan chưa từng xuất hiện:

```ts
import { test } from '@playwright/test';
test('dashboard', async ({ page }) => {
  await page.waitForTimeout(5000);
});
```

### Bước 2 · Quét ngay bằng một lệnh CLI

Từ thư mục chứa `tests/` (cần Node.js 18+), chạy:

```bash
npx @teevee98/synapse-hub lint ./tests
```

Đầu ra thực tế trong terminal (mã thoát `1`):

```text
[Synapse Native-JS Linter] Scanned 1 file(s) | Clean: 0/1 | Critical: 1 | Warnings: 1 | Health: 0.0%
  [CRITICAL] EXCESSIVE_HARD_DELAY (tests/login.spec.ts:3) - Static sleep of 5000ms found ('await page.waitForTimeout(5000);'). Replace with dynamic Smart Wait.
  [WARNING] NO_ASSERTION_IN_TEST (tests/login.spec.ts:2) - Test contains no verification or assertion statements.
```

<a name="pom"></a>

### Bước 3 · Sửa sang Clean POM và kiểm chứng bằng cả `lint` lẫn `verify`

Tách locator và assertion vào `pages/DashboardPage.ts`, giữ `tests/login.spec.ts` gọn sạch (ví dụ dùng HTML trong bộ nhớ để chạy độc lập; với ứng dụng thật, thay `setContent` bằng thao tác điều hướng trang):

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

Chạy lại bộ kiểm tra (và chạy `npx playwright test tests/login.spec.ts` khi đã cài Playwright để xác nhận giao diện thực tế):

```bash
npx @teevee98/synapse-hub lint .
npx @teevee98/synapse-hub init --profile standard --ci none --yes
npx @teevee98/synapse-hub verify . --config .synapse.json
```

> [!TIP]
> **Vì sao nên chạy cả `lint` và `verify`?** Nếu viết trực tiếp `page.locator('#dashboard')` ngay trong file test, `lint` vẫn trả mã `0`, nhưng **Gate 3** trong `verify` sẽ chặn vi phạm Clean POM và trả mã `1`. Với hai tệp tách lớp ở trên, cả `lint` lẫn `verify` (`6 PASS, 5 SKIPPED`) đều đạt.

---

<a name="start"></a>

## 🚀 Bắt đầu nhanh (3 lộ trình chính)

**Tra cứu từ mã nguồn v6.1.0 đang phát triển.** Chạy `node bin/agent-qa.js help --start --lang vi` tại thư mục Hub để xem ba lộ trình dưới đây. Lệnh chỉ hiển thị hướng dẫn. Nếu đã cài bản có tính năng này, dùng `synapse-hub help --start --lang vi` tại thư mục bất kỳ.

| Bạn muốn làm gì? | Lệnh |
| :--- | :--- |
| Tìm lệnh bằng tiếng Việt không dấu | `synapse-hub help --search "xuat excel" --lang vi` |
| Xem ví dụ và yêu cầu môi trường | `synapse-hub help lab heal --lang vi` |
| Tra cứu tên chuẩn từ bí danh | `synapse-hub help jira --lang vi` |
| Lấy kết quả cho công cụ tự động | `synapse-hub help verify --json` |

Chọn đúng lộ trình theo nhu cầu của bạn — xem [điều kiện cài đặt](#install) trước khi chạy và [câu hỏi thường gặp](#help) khi cần gỡ rối.

| Lộ trình | Dành cho bạn khi muốn... | Lệnh trọng tâm |
| :--- | :--- | :--- |
| **[1. Kiểm thử tự động & CI](#track-1)** | Quét bộ test sẵn có, dựng dự án Playwright mới hoặc siết cổng CI | `lint`, `new`, `init`, `verify` |
| **[2. Kết nối Trợ lý AI](#track-2)** | Gắn 52 kỹ năng & 7 quy trình QA vào Codex, Claude, Cursor, Windsurf... | `setup --target .` |
| **[3. Manual QA/QC & Tra cứu nhanh](#track-3)** | Xuất mẫu Excel 12 cột chuẩn hoặc tra cứu kỹ năng / thử linter trên web | `export-excel` · [Tra cứu nhanh](https://teevee98.github.io/Synapse-Hub/vi/#interactive-playground) |

<a name="track-1"></a>

### 1. Kiểm thử tự động & CI

**Quét bộ test hiện có** (thay `./tests` bằng thư mục thực tế):

```bash
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub lint ./tests
```

Khi đường dẫn sai hoặc không có tệp hợp lệ, `lint` trả mã `2` và ghi `NO_ELIGIBLE_FILES` trong JSON để tránh báo đạt nhầm trên thư mục trống.

**Hoặc tạo nhanh dự án Playwright chuẩn Clean POM:**

```bash
npx @teevee98/synapse-hub new my-tests --template playwright --profile starter
cd my-tests
npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub verify .
```

Khung dự án gồm `pages/`, `tests/`, `synapse.config.json`; trên mẫu gốc `lint` quét 6 tệp và `verify` báo `3 PASS, 8 SKIPPED`. Tiếp theo chạy `npm install`, cài trình duyệt Playwright và chạy `npm test`.

**Áp dụng chính sách cho nhóm & CI:** dùng cặp lệnh `init` + `verify . --config .synapse.json` ở Bước 3 (xem thêm [Hướng dẫn CI/CD](docs/guides/CI_CD_INTEGRATION.md)).

<details>
<summary><b>Ví dụ tích hợp GitHub Actions (sau bước checkout)</b></summary>

Commit tệp `.synapse.json` vào kho mã nguồn và thêm bước sau vào workflow:

```yaml
- uses: TeeVee98/Synapse-Hub@v6.1.0
  with:
    mode: target
    config: .synapse.json
    pr-comment: 'false'
    upload-sarif: 'false'
```

</details>

<a name="track-2"></a>

### 2. Kết nối Trợ lý AI

Tại thư mục gốc dự án Git, xem trước danh sách tệp sẽ tạo rồi chạy triển khai cục bộ:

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

Mẫu tạo ra sẵn cấu trúc 12 cột (0 ca kiểm thử) để kết hợp cùng [prompt `/manual`](#flows) sinh test case và bảng truy vết từ tài liệu yêu cầu.

**Không muốn cài gì trước?** Mở [Tra cứu nhanh](https://teevee98.github.io/Synapse-Hub/vi/#interactive-playground) trên trình duyệt để duyệt danh mục kỹ năng, tìm lệnh phù hợp và dùng thử mục kiểm tra mã trực tiếp (so sánh mẫu Playwright lỗi với Clean POM).

---

<a name="install"></a>

## 📦 Cài đặt

| Kênh | Lệnh / Nguồn | Yêu cầu & Ghi chú |
| :--- | :--- | :--- |
| ⚡ **npx** | `npx @teevee98/synapse-hub <lệnh>` | Node.js 18+ và npm. Quét JS/TS chạy trực tiếp bằng Node; đầy đủ tính năng cần thêm Python 3.10+ trên `PATH` và Git. |
| 📦 **npm** | `npm install -D @teevee98/synapse-hub`<br>`npm install -g @teevee98/synapse-hub` | Cài cục bộ vào dự án (`-D`) hoặc toàn cục (`-g`). Tách biệt với lệnh `setup` cho AI IDE. |
| 🐍 **Python CLI** | `python -m pip install git+https://github.com/TeeVee98/Synapse-Hub.git` | Chạy thuần Python (`agent-qa --version`, `agent-qa doctor`, `agent-qa lint ./tests`) không cần Node. Xem thêm [PyPI](https://pypi.org/project/synapse-hub/); cài `openpyxl` nếu xuất Excel. |
| 🧩 **VS Code** | [Tiện ích VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) | Giao diện trực quan trong editor để chạy lint và xem cổng chất lượng. |

---

<a name="ai"></a>

## 🤖 Tích hợp Trợ lý AI & Quy trình

Theo [ma trận hỗ trợ](docs/CLIENT_SUPPORT_MATRIX.md), cả sáu môi trường được tích hợp theo cơ chế **Configuration Only** (triển khai quy tắc, kỹ năng và lệnh ngay trong repo dự án):

| Trợ lý AI | Tệp triển khai trong dự án | Cách kiểm tra nhanh trong phiên mới |
| :--- | :--- | :--- |
| 🔷 **OpenAI Codex** | `AGENTS.md`, `.agents/skills/`, `.codex/config.toml` | Tìm `clean-pom-crafter` trong danh sách kỹ năng (hồ sơ `core`); kiểm tra MCP riêng. |
| 🟠 **Claude Code** | `CLAUDE.md`, `.claude/commands/` | Kiểm tra `CLAUDE.md` và tìm lệnh `review` trong `.claude/commands/`. |
| ⚡ **Cursor** | `.cursor/rules/synapse-qa.mdc` | Mở mục project rules; thử hỏi trợ lý nên đặt locator ở đâu. |
| 🌊 **Windsurf** | `.windsurfrules`, `.windsurf/workflows/` | Kiểm tra `.windsurfrules` và tìm quy trình `debug` trong `.windsurf/workflows/`. |
| 🐙 **GitHub Copilot** | `.github/copilot-instructions.md` | Kiểm tra nguồn chỉ dẫn của cuộc trò chuyện và nêu rõ yêu cầu. |
| 🪐 **Antigravity** | `PROJECT_AI_GUIDE.md` | Nạp làm ngữ cảnh dự án (`setup --global` hỗ trợ đăng ký plugin tại `~/.gemini/config/plugins`). |

> [!NOTE]
> **MCP Server (stdio):** Hỗ trợ `tools/list` và gọi công cụ trực tiếp như `synapse_lint` qua gói npm hoặc `agent-qa mcp-serve` trong Python. Xem chi tiết cấu hình tại [Hướng dẫn MCP](docs/guides/MCP_SETUP.md).

<a name="flows"></a>

### 💬 Tám yêu cầu mẫu để bắt đầu

Sao chép và điều chỉnh theo tệp trong dự án của bạn (dùng tên quy trình làm lệnh tắt nếu IDE hỗ trợ):

**1. Thiết kế test case Manual QA & truy vết yêu cầu**

```text
/manual Đọc yêu cầu đặt lại mật khẩu trong story.md. Tạo test case cho liên kết hết hạn và liên kết đã dùng. Đánh dấu yêu cầu chưa rõ.
```

*Kiểm chứng:* Đối chiếu mã yêu cầu, lint bộ test case, xuất Excel và kiểm tra lại số dòng + bảng truy vết.

**2. Viết test Playwright theo chuẩn Clean POM**

```text
Dùng clean-pom-crafter viết test Playwright cho trang tổng quan. Đặt locator trong Page Object.
```

*Kiểm chứng:* Chạy `lint`, Gate 3 và Playwright; đối chiếu với [hai tệp mẫu](#pom) và kiểm tra log chạy thật.

<details>
<summary><b>6 quy trình từ lập kế hoạch đến rà soát phát hành (/super-plan → /ship)</b></summary>

| Quy trình | Prompt mẫu | Đầu ra & Cách kiểm chứng |
| :--- | :--- | :--- |
| `/super-plan` | `/super-plan Lập kế hoạch thêm bộ lọc ngày. Xét ngày trống và khoảng ngày đảo ngược.` | Kế hoạch có tiêu chí nghiệm thu; kiểm tra phụ thuộc và lệnh xác minh bằng `lint-plan`. |
| `/solo` | `/solo Thực hiện lần lượt các mốc trong kế hoạch bộ lọc. Ghi lại test lỗi trước khi sửa.` | Bản vá kèm bằng chứng Red → Green trên cùng bộ test cho từng mốc. |
| `/debug` | `/debug Tái hiện lỗi hết thời gian trong auth.spec.ts từ ci.log. Không tăng thời gian chờ.` | Rút gọn log bằng `distill`, tái hiện nguyên nhân gốc và chạy lại test xác nhận. |
| `/review` | `/review Tìm test vẫn xanh khi đăng nhập thất bại. Chỉ ra tệp và dòng cần sửa.` | Danh sách phát hiện kèm tệp/dòng, đối chiếu với một lần chạy cố tình cho đăng nhập lỗi. |
| `/teamwork` | `/teamwork Tách kiểm thử API và giao diện thành hai phần độc lập. Dừng nếu cùng sửa một tệp.` | Chỉ dùng khi host hỗ trợ chạy song song và có xác nhận; kiểm tra phạm vi ghi tách biệt. |
| `/ship` | `/ship Kiểm tra điều kiện phát hành. Báo cổng lỗi, cổng bỏ qua và bằng chứng còn thiếu. Không phát hành.` | Báo cáo `verify` đối chiếu chính sách nhóm để người phụ trách quyết định phát hành. |

</details>

---

<a name="evidence"></a>

## 📊 Đọc kết quả & 11 Cổng chất lượng

`lint` phân tích chất lượng mã nguồn test; `verify` đánh giá chính sách dự án qua tối đa **11 cổng chất lượng**.

> [!IMPORTANT]
> **`SKIPPED` không phải `PASS`.** Khi lệnh hoàn tất nhưng có cổng bị bỏ qua hoặc chỉ ước lượng tĩnh, báo cáo ghi rõ `PARTIAL_VERIFICATION` và chỉ tính các cổng đạt trực tiếp vào `summary.passed`.

Kết quả thực tế khi chạy `verify` trên hai tệp mẫu Clean POM theo từng `--profile`:

| Profile | Kết quả mẫu | Cổng thực thi | Phù hợp với |
| :--- | :--- | :--- | :--- |
| 🟢 `starter` | `3 PASS, 8 SKIPPED` | Cổng 1, 6, 7 | Dự án mới làm quen (chưa bật kiểm tra Clean POM). |
| 🔵 `standard` | `6 PASS, 5 SKIPPED` | Cổng 1, 2, 3, 5, 6, 7 | Đội ngũ automation cần siết Clean POM, đường dẫn và tệp tạm. |
| 🟣 `enterprise` | Bật toàn bộ 11 cổng | Cổng 1 → 11 | Chính sách đầy đủ (cần mã có biểu thức đột biến cho Cổng 8 và báo cáo tải như `reports/perf/k6_summary.json` cho Cổng 10). |

Ở chế độ tĩnh, Gate 8 chỉ ước lượng độ nhạy assertion — muốn đo thực nghiệm cần chạy live mutation trên bộ test thật. Xem thêm phạm vi đánh giá tại [benchmarks/qa_eval/README.md](benchmarks/qa_eval/README.md).

### So sánh năng lực AI giữa hai phiên bản

Chạy `python -m tools.report.ai_upgrade baseline.json candidate.json` từ thư mục Hub để xem các lỗi phát hiện được, bỏ sót và cảnh báo sai trên cùng bộ ca kiểm thử. Thêm `--memory-db .synapse/runtime/qa.db` để lưu những lỗi từng bị bỏ sót cho lần sau. [Hướng dẫn so sánh phiên bản](docs/guides/ai-upgrade.md) có dữ liệu mẫu, cách đối chiếu token với số liệu nhà cung cấp và điều kiện để dùng `--gate`.

### Học từ kết quả sửa lỗi

Sau khi kiểm thử, bạn có thể báo kết quả để Hub gợi ý cách sửa cho lần gặp lỗi tiếp theo trong cùng dự án và mô-đun.

```bash
synapse-hub lab heal feedback --error "ReceiptGridError after 3s" --module Grid --patch "readTotal()" --outcome pass --run-id ci-184
synapse-hub lab heal query --error "ReceiptGridError after 1s" --module Grid --json
```

Nếu lần chạy sau thất bại, báo lại với `--outcome fail` và mã lượt chạy mới. Hub sẽ ngừng gợi ý cách sửa đó. [Xem cách xếp hạng, giới hạn lưu trữ và cách tắt](docs/adr/ADR-0079-repair-learning.md).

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

Câu lệnh mô tả mục tiêu → kỹ năng chuẩn hóa phương pháp → trợ lý thực thi theo quy trình → CLI áp dụng quy tắc lên tệp và xuất bằng chứng. Khi có lỗi, rà soát bằng chứng, sửa và chạy lại — người kiểm thử luôn giữ quyết định cuối cùng về nghiệp vụ.

---

<a name="help"></a>

## ❓ Câu hỏi thường gặp & Khôi phục

<details>
<summary><b>Chi phí, API key và chế độ ngoại tuyến</b></summary>

- CLI mã nguồn mở theo giấy phép MIT; kiểm tra cục bộ không cần API key hay tài khoản AI.
- Sau khi cài đặt đủ gói, `lint` chạy được ngoại tuyến. Trợ lý AI và dịch vụ CI có thể phát sinh chi phí hoặc truyền dữ liệu theo cấu hình riêng — hãy ẩn bí mật trước khi chia sẻ log.

</details>

<details>
<summary><b>Thu hẹp phạm vi IDE, kỹ năng hoặc dùng độc lập</b></summary>

- Lệnh `lint` và `verify` chạy hoàn toàn độc lập không cần kết nối AI.
- Khi dùng `setup`, thêm `--ide codex --profile core` để giới hạn IDE và bộ kỹ năng (hồ sơ kỹ năng này tách biệt với `--profile` cổng kiểm tra của `init`).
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

## 📚 Tài liệu & Đóng góp

| Nhóm | Liên kết |
| :--- | :--- |
| **Bắt đầu & Ví dụ** | [Sổ tay Wiki](https://github.com/TeeVee98/Synapse-Hub/wiki) · [Hướng dẫn QC](docs/guides/QC_QUICKSTART.md) · [Ví dụ Playwright](examples/playwright-crm-suite/) · [Ví dụ Pytest](examples/pytest-api-suite/) |
| **Tài liệu kỹ thuật** | [Tra cứu CLI](docs/CLI_REFERENCE.md) · [Cổng chất lượng](docs/reference/QUALITY_GATES.md) · [Kiến trúc](docs/ARCHITECTURE.md) · [Trang tài liệu](https://teevee98.github.io/Synapse-Hub/vi/) |
| **Cộng đồng & Quy chuẩn** | [Đóng góp](docs/CONTRIBUTING.md) · [Báo lỗi](https://github.com/TeeVee98/Synapse-Hub/issues/new/choose) · [Thảo luận](https://github.com/TeeVee98/Synapse-Hub/discussions) · [Bảo mật](SECURITY.md) · [Quy tắc ứng xử](.github/CODE_OF_CONDUCT.md) · [Thay đổi](CHANGELOG.md) |

<details>
<summary><b>Thông số phiên bản & Hướng dẫn rút gọn log báo lỗi</b></summary>

> **Phiên bản:** `v6.1.0` | **Quy mô:** 52 Kỹ năng QA, 15 Vai trò AI Agent (9 Personas + 6 Specialists), 11 Cổng kiểm định DoD, 175 Lệnh CLI (252 tên gồm bí danh), 166 Công cụ trong danh mục, 7 Quy trình agent.

Khi gửi báo lỗi, đính kèm phiên bản, lệnh, mã thoát và ví dụ tối thiểu. Với log CI dài, rút gọn trước bằng lệnh sau và xóa thông tin nhạy cảm:

```bash
npx @teevee98/synapse-hub distill --file path/to/ci.log
```

</details>

---

## 🏆 Bản quyền & Ghi nhận

Synapse Hub do **Thế Vị ([@TeeVee98](https://github.com/TeeVee98))** phát triển theo giấy phép [MIT License](LICENSE), học hỏi nhiều ý tưởng thiết kế từ cộng đồng mã nguồn mở.

<details>
<summary><b>Danh sách dự án và tác giả mã nguồn mở tham chiếu (Credits)</b></summary>

- **Tư duy kỹ thuật & tối giản:** [Andrej Karpathy](https://github.com/multica-ai/andrej-karpathy-skills) (Think Before Coding, Simplicity First), [Dietrich Gebert / Ponytail](https://github.com/DietrichGebert/ponytail) (7-Rung Reuse Ladder, Lazy Senior Review).
- **Quy trình kiểm thử & kỷ luật kỹ thuật:** [Jesse Vincent / Superpowers](https://github.com/obra/superpowers) (Iron Laws, TDD, Systematic Debugging, Worktree Isolation), [Ahmad Adi / Planning-with-Files](https://github.com/OthmanAdi/planning-with-files) (Durable 3-file Planning & Completion Gate).
- **Điều phối đa tác nhân:** [Garry Tan / GStack](https://github.com/garrytan/gstack) (Runaway Stopper Sentinel, Pure Headless Invariant), [Seth Hobson / Agents](https://github.com/wshobson/agents) (Agent Personas), [Bloop AI / Vibe-Kanban](https://github.com/BloopAI/vibe-kanban) (Agent Worktree Coordination).
- **Bộ nhớ, AST và phân tích mã nguồn:** [Graphify](https://github.com/Graphify-Labs/graphify) (Knowledge Graph & Groovy AST), [Colby McHenry / Codegraph](https://github.com/colbymchenry/codegraph) (Local MCP Code Knowledge Graph), [thedotmack / Claude-Mem](https://github.com/thedotmack/claude-mem) (Hierarchical Memory OS).
- **Tối ưu token & công cụ môi trường:** [Julius Brussee / Caveman](https://github.com/JuliusBrussee/caveman) (Terse Token Compression), [Jarrod Watts / Claude-HUD](https://github.com/jarrodwatts/claude-hud) (Statusline Telemetry HUD), [Kazuki Yamada / Repomix](https://github.com/yamadashy/repomix) (Repo Packaging & Token Estimation), [farion1231 / CC-Switch](https://github.com/farion1231/cc-switch) (Centralized Multi-Provider & Skill Sync), [musistudio / Claude-Code-Router](https://github.com/musistudio/claude-code-router) (Local Model Router Gateway).
- **Kiểm thử trực quan & thiết kế:** [NextLevelBuilder / UI-UX-Pro-Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (BM25 Design Intelligence), [Leonxlnx / Taste-Skill](https://github.com/Leonxlnx/taste-skill) (Mechanical Finish Gate), [Hassan El Mghari / Hallmark](https://github.com/Nutlope/hallmark) (Anti-Slop Linting), [Cathryn Lavery / Diagram-Design](https://github.com/cathrynlavery/diagram-design) (Self-contained Diagram Architecture).
- **Nền tảng & chuẩn giao tiếp:** [Anthropic](https://github.com/anthropics/skills) (Agent Skills Standard & Webapp Testing), [Microsoft Playwright](https://github.com/microsoft/playwright-mcp) (Playwright MCP Contract), [GitHub](https://github.com/github/github-mcp-server) (GitHub MCP Server), [Firecrawl](https://github.com/firecrawl/firecrawl) (Web Data Extraction API), [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector) (Security Taxonomy).

*Chi tiết trích dẫn bản quyền và giấy phép xem tại [NOTICE](NOTICE) và [docs/reference/adopted-ecosystem-tools.md](docs/reference/adopted-ecosystem-tools.md).*

</details>
