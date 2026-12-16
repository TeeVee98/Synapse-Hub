<div align="center">

🌐 [Tiếng Việt](README.md) · [English](README.en.md)

# 🧠 Synapse Hub

**Từ yêu cầu đến ca kiểm thử có bằng chứng.**

Synapse Hub kết hợp bộ kỹ năng QA cho trợ lý AI với các cổng kiểm tra chạy trực tiếp trong terminal và CI.<br>
Xuất test case ra Excel, phát hiện bài test không có bước xác nhận và xem chính xác cổng chất lượng nào đã chạy.<br>
*Các lệnh kiểm tra cục bộ hoạt động độc lập ngay cả khi không dùng AI.*

[![CI](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![npm](https://img.shields.io/npm/v/%40teevee98%2Fsynapse-hub)](https://www.npmjs.com/package/@teevee98/synapse-hub)
[![PyPI](https://img.shields.io/pypi/v/synapse-hub)](https://pypi.org/project/synapse-hub/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

🔎 **[Tra cứu nhanh](https://teevee98.github.io/Synapse-Hub/vi/#interactive-playground)** · 🚀 [Bắt đầu nhanh](#start) · 📦 [Cài đặt](#install) · 🤖 [Tích hợp AI](#ai) · 📚 [Tài liệu](#docs) · 💬 [Góp ý](https://github.com/TeeVee98/Synapse-Hub/discussions)

</div>

> 🏷️ **Phiên bản:** `v5.8.2` | 🧩 **Quy mô:** 51 Kỹ năng QA, 15 Vai trò AI Agent (9 Personas + 6 Specialists), 11 Cổng kiểm định DoD, 173 Lệnh CLI (250 tên gồm bí danh), 166 Công cụ trong danh mục, 7 Quy trình agent.

---

## 🚨 Khi test báo đạt dù chưa kiểm tra gì

Lưu đoạn sau vào `tests/login.spec.ts` trong một thư mục thử nghiệm trống. Bài test đợi 5 giây rồi kết thúc, kể cả khi trang tổng quan chưa từng xuất hiện:

```ts
import { test } from '@playwright/test';
test('dashboard', async ({ page }) => {
  await page.waitForTimeout(5000);
});
```

Từ thư mục chứa `tests/` (cần Node.js 18+ và npm), chạy lệnh kiểm tra:

```bash
npx @teevee98/synapse-hub lint ./tests
```

Đầu ra thực tế trong terminal (mã thoát `1`):

```text
[Synapse Native-JS Linter] Scanned 1 file(s) | Clean: 0/1 | Critical: 1 | Warnings: 1 | Health: 0.0%
  [CRITICAL] EXCESSIVE_HARD_DELAY (tests/login.spec.ts:3) - Static sleep of 5000ms found ('await page.waitForTimeout(5000);'). Replace with dynamic Smart Wait.
  [WARNING] NO_ASSERTION_IN_TEST (tests/login.spec.ts:2) - Test contains no verification or assertion statements.
```

> [!NOTE]
> **Kết quả đã kiểm chứng** trên [v5.8.1](https://github.com/TeeVee98/Synapse-Hub/releases/tag/v5.8.1) (Windows, Node 24, Python 3.12): cả trình kiểm tra JS lẫn CLI Python đều trả mã `1`, báo `EXCESSIVE_HARD_DELAY` ở dòng 3 và cảnh báo `NO_ASSERTION_IN_TEST` ở dòng 2. Đây là phân tích mã nguồn tĩnh — để xác nhận giao diện thực tế, bạn vẫn cần chạy Playwright. 🛠️ [Xem cách sửa sang Clean POM →](#pom)

<div align="center">

![Minh họa phát hiện lỗi và sửa test](synapse/media/synapse-demo.vi.webp)

*🎬 Hình ảnh mô phỏng quy trình từ pull request đến VS Code (không phản ánh trạng thái CI trực tiếp; hãy kiểm tra lại Page Object sau khi sửa).*<br>
🔗 [Xem toàn bộ hoạt ảnh trên GitHub](https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/diagrams/synapse-demo.vi.webp)

</div>

---

<a name="start"></a>

## 🚀 Bắt đầu theo mục tiêu

Chọn nhanh lộ trình phù hợp bên dưới (kết quả mẫu được ghi nhận trên v5.8.1). Trừ mục Tra cứu nhanh, hãy xem [điều kiện cài đặt](#install) trước khi chạy và xem [cách xử lý](#help) nếu gặp khác biệt.

| Lộ trình | Phù hợp khi bạn muốn... | Yêu cầu tối thiểu |
| :--- | :--- | :--- |
| 🌐 **[A. Thử ngay trên trình duyệt](#path-a)** | Trải nghiệm linter trực tiếp không cần cài đặt | Chỉ cần trình duyệt |
| 🤖 **[B. Kết nối trợ lý AI](#path-b)** | Gắn kỹ năng & quy trình QA vào Codex, Claude, Cursor... | Node.js 18+ & dự án Git |
| 🔍 **[C. Kiểm tra bộ test hiện có](#path-c)** | Quét nhanh bộ test sẵn có tìm lỗi fake-pass / hard sleep | Node.js 18+ |
| 📊 **[D. Tạo mẫu Excel cho Manual QA/QC](#path-d)** | Khởi tạo file Excel 12 cột chuẩn cho kiểm thử thủ công | Node.js 18+ & Python + `openpyxl` |
| 🎭 **[E. Tạo dự án Playwright](#path-e)** | Dựng nhanh khung dự án Playwright theo chuẩn Clean POM | Node.js 18+ |
| 🛡️ **[F. Áp dụng quy tắc cho nhóm và CI](#path-f)** | Thiết lập profile cổng chất lượng và chạy tự động trong CI | Node.js 18+ & Python 3.10+ |
| 🐍 **[G. Dùng CLI Python](#path-g)** | Chạy bộ lệnh `agent-qa` thuần Python không cần Node | Python 3.10+ & Git |

<a name="path-a"></a>

### A. 🌐 Thử ngay trên trình duyệt

Mở [Tra cứu nhanh](https://teevee98.github.io/Synapse-Hub/vi/#interactive-playground), chọn mục kiểm tra mã trực tiếp rồi chuyển qua lại giữa mẫu Playwright có lỗi và mẫu Clean POM để quan sát danh sách lỗi thay đổi. Không cần thư mục dự án hay cài đặt; sau đó thử với mã thật của bạn ở mục C.

<a name="path-b"></a>

### B. 🤖 Kết nối trợ lý AI

Tại thư mục gốc dự án đã sao lưu, xem trước thay đổi rồi chạy lệnh thứ hai nếu phạm vi phù hợp:

```bash
npx @teevee98/synapse-hub setup --target . --dry-run
npx @teevee98/synapse-hub setup --target . --local-only --no-git-hook
```

- ✅ **Kiểm tra sau khi chạy:** Xem `PROJECT_AI_GUIDE.md`, `synapse.config.json` và `git status --short`.
- ℹ️ **Lưu ý:** Bản xem trước có thể nhắc tới bộ nhớ toàn cục dù mặc định chỉ cài cục bộ cho dự án. Đối chiếu [tệp của từng trợ lý](#ai) rồi mở phiên mới.

<a name="path-c"></a>

### C. 🔍 Kiểm tra bộ test hiện có

Từ thư mục gốc dự án có test (thay `./tests` bằng thư mục thực tế của bạn):

```bash
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub lint ./tests
```

- ✅ **Kiểm tra:** Đối chiếu số tệp đã quét và danh sách loại trừ.
- ⚠️ **Mã thoát khi thư mục trống:** Khi đường dẫn sai hoặc không có tệp hợp lệ, `lint` trả mã `2` và ghi `NO_ELIGIBLE_FILES` trong JSON (các bản phát hành cũ hơn có thể trả `0`). Xem mục F để áp dụng quy tắc cho cả nhóm.

<a name="path-d"></a>

### D. 📊 Tạo mẫu Excel cho Manual QA/QC

Trong thư mục có quyền ghi (cần Python có `openpyxl` và tên tệp chưa tồn tại):

```bash
npx @teevee98/synapse-hub export-excel -o cases.xlsx
```

Mở `cases.xlsx` và kiểm tra cấu trúc 12 cột (mẫu ban đầu có 0 ca kiểm thử). Dùng [ví dụ Manual QA](#flows) để sinh test case từ tài liệu yêu cầu và rà soát từng kết quả mong đợi.

<a name="path-e"></a>

### E. 🎭 Tạo dự án Playwright

Trong thư mục cha chưa có `my-tests`, chạy lần lượt:

```bash
npx @teevee98/synapse-hub new my-tests --template playwright --profile starter
cd my-tests
npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub verify .
```

- ✅ **Kết quả kỳ vọng trên mẫu gốc:** Tạo `pages/`, `tests/` và `synapse.config.json`; `lint` quét 6 tệp và `verify` báo `3 PASS, 8 SKIPPED`.
- ➡️ **Bước tiếp theo:** Chạy `npm install`, cài trình duyệt Playwright và chạy `npm test`.

<a name="path-f"></a>

### F. 🛡️ Áp dụng quy tắc cho nhóm và CI

Tại gốc dự án chưa có `.synapse.json`, chạy dòng đầu một lần (nếu đã có, đọc kỹ cấu hình trước). Chạy dòng thứ hai ở máy cá nhân và trong CI sau bước checkout và cài công cụ:

```bash
npx @teevee98/synapse-hub init --profile standard --ci none --yes
npx @teevee98/synapse-hub verify . --config .synapse.json
```

- `--ci none` bỏ qua bước sinh workflow mẫu.
- Thứ tự ưu tiên cấu hình: `--config` → `synapse.config.json` → `.synapse.json`. Nên truyền `--config .synapse.json` tường minh để đồng nhất giữa các phiên bản.
- Kiểm tra [các cổng đã chạy](#evidence), lưu báo cáo cùng kết quả test thật và đặt bước CI bắt buộc nếu muốn chặn merge khi lỗi. Xem thêm [Hướng dẫn CI/CD](docs/CI_CD_INTEGRATION.md).

<details>
<summary><b>⚙️ Ví dụ GitHub Actions sau bước checkout</b></summary>

Chỉ dùng khi [thẻ phát hành](https://github.com/TeeVee98/Synapse-Hub/tags) bên dưới đã có trên GitHub (nếu chưa, dùng lệnh CLI ở trên). Tệp `.synapse.json` cần được commit trong kho; ví dụ dưới giữ mặc định tắt bình luận PR và tải SARIF.

```yaml
- uses: TeeVee98/Synapse-Hub@v5.8.2
  with:
    mode: target
    config: .synapse.json
    pr-comment: 'false'
    upload-sarif: 'false'
```

</details>

<a name="path-g"></a>

### G. 🐍 Dùng CLI Python

Trong môi trường ảo Python 3.10+ đang hoạt động (có sẵn Git), chạy từ gốc dự án. Khi đưa vào CI, hãy cố định phiên bản/revision đã kiểm duyệt:

```bash
python -m pip install git+https://github.com/TeeVee98/Synapse-Hub.git
agent-qa --version
agent-qa doctor
```

Xác nhận phiên bản và đường dẫn Python rồi thử `agent-qa lint ./tests`. Các lệnh Python này hoạt động độc lập không cần Node.

---

<a name="install"></a>

## 📦 Cài đặt và phạm vi thay đổi

| Kênh cài đặt | Lệnh / Nguồn | Phạm vi & Yêu cầu |
| :--- | :--- | :--- |
| ⚡ **npx** | `npx @teevee98/synapse-hub <lệnh>` | Cần Node.js 18+ và npm (có thể lưu gói vào cache). Quét JS/TS cơ bản chạy trực tiếp bằng Node; đầy đủ lộ trình cần thêm Python 3.10+ trên `PATH` và Git. |
| 📦 **npm** | `npm install -D @teevee98/synapse-hub`<br>`npm install -g @teevee98/synapse-hub` | Bản `-D` lưu CLI vào dự án; bản `-g` đưa lệnh lên `PATH` của môi trường npm. Cả hai tách biệt với bước `setup`. |
| 🐍 **Python** | Mục G hoặc [PyPI](https://pypi.org/project/synapse-hub/) | Cài CLI `agent-qa` thuần Python. Nếu cần xuất Excel, cài thêm `python -m pip install openpyxl` trong đúng môi trường CLI sử dụng. |
| 🧩 **VS Code** | [Tiện ích VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) | Cung cấp giao diện điều khiển ngay trong editor. Việc cài tiện ích không tự xác nhận MCP đã kết nối hay CI đang chạy. |

---

<a name="ai"></a>

## 🤖 Trợ lý AI nhận được gì?

[Ma trận hỗ trợ](docs/CLIENT_SUPPORT_MATRIX.md) xếp cả sáu môi trường ở mức **Configuration Only**. Lộ trình B triển khai cấu hình theo dự án; kiểm tra các tệp sau trong một phiên làm việc mới:

| Trợ lý AI | Tệp triển khai trong dự án | Cách kiểm tra nhanh trong phiên mới |
| :--- | :--- | :--- |
| 🔷 **OpenAI Codex** | `AGENTS.md`, `.agents/skills/`, `.codex/config.toml` | Tìm `clean-pom-crafter` trong danh sách kỹ năng (hồ sơ `core`); kiểm tra MCP riêng. |
| 🟠 **Claude Code** | `CLAUDE.md`, `.claude/commands/` | Kiểm tra `CLAUDE.md` và tìm lệnh `review` trong `.claude/commands/`. |
| ⚡ **Cursor** | `.cursor/rules/synapse-qa.mdc` | Kiểm tra danh sách project rules; thử hỏi trợ lý nên đặt locator ở đâu. |
| 🌊 **Windsurf** | `.windsurfrules`, `.windsurf/workflows/` | Kiểm tra `.windsurfrules` và tìm quy trình `debug` trong `.windsurf/workflows/`. |
| 🐙 **GitHub Copilot** | `.github/copilot-instructions.md` | Kiểm tra tệp trong nguồn chỉ dẫn của chat và nêu rõ nhiệm vụ cần thực hiện. |
| 🪐 **Antigravity** | `PROJECT_AI_GUIDE.md` | Nạp làm ngữ cảnh. `setup --global` có thể ghi plugin vào `~/.gemini/config/plugins` và khởi tạo bộ nhớ chung (bản này chưa có cờ `--ide antigravity`). |

🔎 **Chuỗi xác nhận 5 bước:** `Tệp tồn tại` → `Trợ lý liệt kê được kỹ năng` → `Chọn được quy trình` → `Nhật ký xác nhận đã chạy lệnh` → `Bạn đối chiếu kết quả với yêu cầu`. Việc tự kích hoạt phụ thuộc vào ứng dụng và mô hình; nếu thiếu lệnh tắt, hãy yêu cầu bằng lời và chỉ rõ tệp hướng dẫn.

> [!IMPORTANT]
> **🔌 Trạng thái MCP:** Gói npm hiện tại đã chạy qua stdio, trả danh sách bằng `tools/list` và xử lý lời gọi `synapse_lint` (danh sách công cụ phụ thuộc các mô-đun đã cài). Gói npm [v5.8.1](https://github.com/TeeVee98/Synapse-Hub/releases/tag/v5.8.1) từng thiếu `tools.api.api_fuzzer` — nếu gặp lỗi này, chạy `agent-qa mcp-serve` trong môi trường Python theo [hướng dẫn MCP](docs/MCP_SETUP.md).

---

<a name="flows"></a>

## 💬 Tám yêu cầu có thể thử

Sao chép và điều chỉnh các mẫu bên dưới theo tệp dự án của bạn (dùng tên quy trình làm lệnh tắt nếu trợ lý hỗ trợ):

**📋 1. Thiết kế test case Manual QA & truy vết yêu cầu**

```text
/manual Đọc yêu cầu đặt lại mật khẩu trong story.md. Tạo test case cho liên kết hết hạn và liên kết đã dùng. Đánh dấu yêu cầu chưa rõ.
```

↳ *Kiểm chứng:* Đối chiếu mã yêu cầu, chạy kiểm tra test case và xuất Excel; mở lại tệp để kiểm tra số dòng và bảng truy vết.

**🎭 2. Viết test Playwright theo chuẩn Clean POM**

```text
Dùng clean-pom-crafter viết test Playwright cho trang tổng quan. Đặt locator trong Page Object.
```

↳ *Kiểm chứng:* Chạy `lint`, Gate 3 và Playwright; đối chiếu [hai tệp mẫu](#pom) và kiểm tra nhật ký chạy.

<details>
<summary><b>🧭 6 quy trình từ lập kế hoạch đến rà soát phát hành (/super-plan → /ship)</b></summary>

| Quy trình | Prompt mẫu | Cách kiểm chứng & đầu ra mong đợi |
| :--- | :--- | :--- |
| 🗺️ `/super-plan` | `/super-plan Lập kế hoạch thêm bộ lọc ngày. Xét ngày trống và khoảng ngày đảo ngược.` | Kiểm tra phụ thuộc và lệnh xác minh bằng `lint-plan`; nhận kế hoạch có tiêu chí nghiệm thu. |
| 🎯 `/solo` | `/solo Thực hiện lần lượt các mốc trong kế hoạch bộ lọc. Ghi lại test lỗi trước khi sửa.` | Đối chiếu kết quả trước/sau trên cùng bộ test; yêu cầu bản vá và bằng chứng từng mốc. |
| 🐞 `/debug` | `/debug Tái hiện lỗi hết thời gian trong auth.spec.ts từ ci.log. Không tăng thời gian chờ.` | Rút gọn log bằng `distill`, chạy lại test và yêu cầu nguyên nhân gốc kèm bước tái hiện. |
| 🔎 `/review` | `/review Tìm test vẫn xanh khi đăng nhập thất bại. Chỉ ra tệp và dòng cần sửa.` | Đối chiếu `lint` với một lần chạy cố tình cho đăng nhập lỗi trong môi trường thử; nhận danh sách phát hiện kèm bằng chứng. |
| 🤝 `/teamwork` | `/teamwork Tách kiểm thử API và giao diện thành hai phần độc lập. Dừng nếu cùng sửa một tệp.` | Chỉ dùng khi host hỗ trợ chạy song song và đã cho phép; kiểm tra phạm vi ghi và chạy lại bộ test sau khi ghép. |
| 🚢 `/ship` | `/ship Kiểm tra điều kiện phát hành. Báo cổng lỗi, cổng bỏ qua và bằng chứng còn thiếu. Không phát hành.` | Đối chiếu báo cáo `verify` với chính sách của nhóm; người phụ trách đưa ra quyết định phát hành cuối cùng. |

</details>

---

<a name="pom"></a>

## 🛠️ Sửa bài test và kiểm chứng

Trong thư mục thử nghiệm ở đầu trang, thêm `pages/DashboardPage.ts` và thay nội dung `tests/login.spec.ts` (ví dụ nạp HTML trong bộ nhớ để chạy độc lập; với ứng dụng thật, thay `setContent` bằng thao tác mở trang):

**📄 `pages/DashboardPage.ts`**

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

**🧪 `tests/login.spec.ts`**

```ts
import { test } from '@playwright/test';
import { DashboardPage } from '../pages/DashboardPage';

test('dashboard is ready', async ({ page }) => {
  const dashboard = new DashboardPage(page);
  await dashboard.open();
  await dashboard.expectReady();
});
```

Chạy `npx @teevee98/synapse-hub lint .` để quét cả hai tệp, sau đó chạy hai lệnh ở mục F. Khi đã cài `@playwright/test` và trình duyệt, chạy `npx playwright test tests/login.spec.ts`.

> [!TIP]
> **💡 Vì sao phải chạy cả `lint` lẫn `verify`?** Nếu đặt trực tiếp `page.locator('#dashboard')` trong bài test, `lint` vẫn trả `0` nhưng **Gate 3** sẽ báo vi phạm Clean POM và `verify` trả `1`. Với hai tệp tách lớp như trên, cả `lint`, Gate 3 và bài test Playwright trên Chrome đều đạt (kết quả áp dụng cho HTML mẫu).

---

<a name="evidence"></a>

## 📊 Đọc kết quả đúng cách

`lint` phân tích chất lượng mã nguồn, còn `verify` đánh giá chính sách của dự án qua tối đa **11 cổng chất lượng**.

> [!WARNING]
> **`SKIPPED` không phải `PASS`.** Hãy luôn phân biệt cổng được bật, cổng thực sự chạy và kết quả từng cổng. Khi lệnh hoàn tất nhưng có cổng bị bỏ qua hoặc chỉ ước lượng tĩnh, hệ thống ghi nhãn `PARTIAL_VERIFICATION` và chỉ tính các cổng đạt trực tiếp vào `summary.passed`.

Kết quả đối chiếu trên hai tệp mẫu ở trên khi chạy lại mục F trong thư mục sạch cho từng `--profile`:

| Profile | Kết quả mẫu | Các cổng thực thi | Lưu ý vận hành |
| :--- | :--- | :--- | :--- |
| 🟢 `starter` | `3 PASS, 8 SKIPPED` | Cổng 1, 6, 7 | Không kiểm tra Clean POM. |
| 🔵 `standard` | `6 PASS, 5 SKIPPED` | Cổng 1, 2, 3, 5, 6, 7 | Bổ sung kiểm tra đường dẫn, Clean POM và tệp tạm. |
| 🟣 `enterprise` | Mã thoát `1` (trên mẫu tối giản) | Bật toàn bộ 11 cổng | Cổng 8 không tìm thấy biểu thức đột biến trong `tests/` và Cổng 10 thiếu dữ liệu hiệu năng; xem từng dòng vì một số kiểm tra dành riêng cho Hub được bỏ qua ở dự án khách. |

- ⚠️ **Nếu `lint` đạt nhưng `verify` lỗi:** Ở thư mục trống chưa cấu hình, `verify .` chạy chế độ `target` và lỗi tại Gate 10. Nếu chính sách yêu cầu dữ liệu hiệu năng, hãy chạy bài kiểm thử tải được phê duyệt, đưa kết quả thật (ví dụ `reports/perf/k6_summary.json`) vào dự án rồi đối chiếu độ trễ và tỷ lệ lỗi với ngưỡng cấu hình.
- 🧪 **Giới hạn của Gate 8 tĩnh & benchmark:** Ở chế độ phân tích tĩnh, Gate 8 chỉ ước lượng độ nhạy của assertion — muốn đo thực nghiệm, cần chạy lại test trên mã đã tạo đột biến. [Bộ đánh giá mô phỏng](benchmarks/qa_eval/README.md) không đo khả năng suy luận chung của AI hay tỷ lệ báo sai trên dự án của bạn.

### 🔗 Cách các thành phần phối hợp

```mermaid
flowchart LR
  subgraph AI["🤖 Lớp Trợ lý AI"]
    A["📝 Yêu cầu"] --> B["🤖 Trợ lý AI"]
    B --> C["🧩 Kỹ năng & Quy tắc QA"]
    C --> D["⚙️ Quy trình thực hiện"]
  end

  subgraph Verify["🛡️ Lớp Kiểm định CLI & CI"]
    D --> E["🧪 CLI & Bộ test"]
    F["👤 Người dùng / CI"] --> E
    E --> G["📊 Bằng chứng & Phản hồi"]
  end

  G --> H["✅ Người phụ trách rà soát"]
```

Câu lệnh mô tả mục tiêu → kỹ năng cung cấp phương pháp chuẩn hóa → trợ lý thực thi theo quy trình → CLI áp dụng quy tắc lên tệp và xuất bằng chứng. Khi có lỗi, kiểm tra bằng chứng, sửa và chạy lại; người kiểm thử vẫn là người quyết định tính đúng đắn về nghiệp vụ.

---

<a name="help"></a>

## ❓ Câu hỏi thường gặp và khôi phục

<details>
<summary><b>💰 Chi phí, API key, dữ liệu và chế độ ngoại tuyến</b></summary>

- CLI mã nguồn mở theo giấy phép MIT; các lệnh kiểm tra cục bộ không yêu cầu API key hay thuê bao AI.
- Sau khi đã cài công cụ và thư viện, `lint` chạy được ngoại tuyến (`npx` có thể kết nối registry nếu chưa có cache).
- Trợ lý AI và dịch vụ CI có thể tính phí và truyền dữ liệu theo cấu hình riêng — hãy rà soát cài đặt và xóa bí mật trước khi chia sẻ log.

</details>

<details>
<summary><b>🎯 Chỉ dùng lint, chọn lọc kỹ năng hoặc giới hạn trong một dự án</b></summary>

- Lộ trình C chạy hoàn toàn độc lập không cần kết nối AI.
- Ở lộ trình B, thêm `--ide codex --profile core` để thu hẹp IDE và bộ kỹ năng (hồ sơ kỹ năng này tách biệt với `--profile` cổng kiểm tra của `init`).
- `setup` có thể cập nhật tệp sẵn có, ghi trạng thái và tạo báo cáo; nếu bỏ `--no-git-hook` trong kho Git, hãy kiểm tra `pre-push` và `post-merge`. Việc cài CLI không tự chạy quy trình AI.

</details>

<details>
<summary><b>🔄 Cập nhật hoặc gỡ bỏ an toàn</b></summary>

Cập nhật theo kênh đã dùng (ví dụ `npm update @teevee98/synapse-hub`), kiểm tra phiên bản và chạy lại bản xem trước ở mục B. Trước khi gỡ, sao lưu cả các tệp chưa theo dõi trong Git và Git hooks:

```bash
npx @teevee98/synapse-hub setup --target . --uninstall --dry-run
```

- Chỉ bỏ `--dry-run` sau khi rà soát danh sách tệp sẽ gỡ (có thể bao gồm `synapse.config.json` và tệp trạng thái).
- Khôi phục cấu hình tùy chỉnh từ bản sao lưu và kiểm tra lại `git status`.
- Gỡ riêng plugin toàn cục, tiện ích VS Code và CLI (`npm uninstall @teevee98/synapse-hub` / thêm `-g`, hoặc `python -m pip uninstall synapse-hub`).

</details>

---

<a name="docs"></a>

## 📚 Tài liệu và đóng góp

| Nhóm | Tài liệu & Liên kết |
| :--- | :--- |
| 🚀 **Bắt đầu & Ví dụ thực tế** | [Hướng dẫn QC](docs/QC_QUICKSTART.md) · [Ví dụ Playwright](examples/playwright-crm-suite/) · [Ví dụ Pytest](examples/pytest-api-suite/) |
| 📘 **Tài liệu kỹ thuật** | [Tra cứu CLI](docs/CLI_REFERENCE.md) · [Cổng chất lượng](docs/QUALITY_GATES.md) · [Kiến trúc](docs/ARCHITECTURE.md) · [Tài liệu trực tuyến](https://teevee98.github.io/Synapse-Hub/vi/) |
| 🤝 **Cộng đồng & Quy chuẩn** | [Đóng góp](docs/CONTRIBUTING.md) · [Báo lỗi](https://github.com/TeeVee98/Synapse-Hub/issues/new/choose) · [Bảo mật](SECURITY.md) · [Quy tắc ứng xử](.github/CODE_OF_CONDUCT.md) · [Thay đổi](CHANGELOG.md) |

<details>
<summary><b>🪵 Hướng dẫn thu gọn log khi báo lỗi</b></summary>

Khi báo lỗi, đính kèm phiên bản, lệnh đã chạy, mã thoát và ví dụ tối thiểu tái hiện lỗi. Nếu log CI dài, rút gọn bằng lệnh sau rồi kiểm tra loại bỏ dữ liệu nhạy cảm trước khi gửi:

```bash
npx @teevee98/synapse-hub distill --file path/to/ci.log
```

</details>

---

## 🏆 Ghi nhận và bản quyền

Synapse Hub do **Thế Vị ([@TeeVee98](https://github.com/TeeVee98))** phát triển theo giấy phép [MIT License](LICENSE), học hỏi nhiều ý tưởng thiết kế từ cộng đồng mã nguồn mở.

<details>
<summary><b>🙏 Danh sách các dự án và tác giả mã nguồn mở tham chiếu (Credits)</b></summary>

- **Tư duy kỹ thuật & tối giản:** [Andrej Karpathy](https://github.com/multica-ai/andrej-karpathy-skills) (Think Before Coding, Simplicity First), [Dietrich Gebert / Ponytail](https://github.com/DietrichGebert/ponytail) (7-Rung Reuse Ladder, Lazy Senior Review).
- **Quy trình kiểm thử & kỷ luật kỹ thuật:** [Jesse Vincent / Superpowers](https://github.com/obra/superpowers) (Iron Laws, TDD, Systematic Debugging, Worktree Isolation), [Ahmad Adi / Planning-with-Files](https://github.com/OthmanAdi/planning-with-files) (Durable 3-file Planning & Completion Gate).
- **Điều phối đa tác nhân:** [Garry Tan / GStack](https://github.com/garrytan/gstack) (Runaway Stopper Sentinel, Pure Headless Invariant), [Seth Hobson / Agents](https://github.com/wshobson/agents) (Agent Personas), [Bloop AI / Vibe-Kanban](https://github.com/BloopAI/vibe-kanban) (Agent Worktree Coordination).
- **Bộ nhớ, AST và phân tích mã nguồn:** [Graphify](https://github.com/Graphify-Labs/graphify) (Knowledge Graph & Groovy AST), [Colby McHenry / Codegraph](https://github.com/colbymchenry/codegraph) (Local MCP Code Knowledge Graph), [thedotmack / Claude-Mem](https://github.com/thedotmack/claude-mem) (Hierarchical Memory OS).
- **Tối ưu token & công cụ môi trường:** [Julius Brussee / Caveman](https://github.com/JuliusBrussee/caveman) (Terse Token Compression), [Jarrod Watts / Claude-HUD](https://github.com/jarrodwatts/claude-hud) (Statusline Telemetry HUD), [Kazuki Yamada / Repomix](https://github.com/yamadashy/repomix) (Repo Packaging & Token Estimation), [farion1231 / CC-Switch](https://github.com/farion1231/cc-switch) (Centralized Multi-Provider & Skill Sync), [musistudio / Claude-Code-Router](https://github.com/musistudio/claude-code-router) (Local Model Router Gateway).
- **Kiểm thử trực quan & thiết kế:** [NextLevelBuilder / UI-UX-Pro-Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (BM25 Design Intelligence), [Leonxlnx / Taste-Skill](https://github.com/Leonxlnx/taste-skill) (Mechanical Finish Gate), [Hassan El Mghari / Hallmark](https://github.com/Nutlope/hallmark) (Anti-Slop Linting), [Cathryn Lavery / Diagram-Design](https://github.com/cathrynlavery/diagram-design) (Self-contained Diagram Architecture).
- **Nền tảng & chuẩn giao tiếp:** [Anthropic](https://github.com/anthropics/skills) (Agent Skills Standard & Webapp Testing), [Microsoft Playwright](https://github.com/microsoft/playwright-mcp) (Playwright MCP Contract), [GitHub](https://github.com/github/github-mcp-server) (GitHub MCP Server), [Firecrawl](https://github.com/firecrawl/firecrawl) (Web Data Extraction API), [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector) (Security Taxonomy).

*Chi tiết trích dẫn bản quyền và giấy phép xem tại [NOTICE](NOTICE) và [docs/adopted-ecosystem-tools.md](docs/adopted-ecosystem-tools.md).*

</details>
