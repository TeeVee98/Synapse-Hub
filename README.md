[Tiếng Việt](README.md) · [English](README.en.md)

# Synapse Hub

**Từ yêu cầu đến ca kiểm thử có bằng chứng.**

Synapse Hub kết hợp hướng dẫn cho trợ lý AI với công cụ kiểm tra chất lượng trong terminal và CI. Bạn có thể xuất test case ra Excel, phát hiện bài test không có bước xác nhận và xem chính xác cổng chất lượng nào đã chạy. Các lệnh kiểm tra cục bộ dùng được cả khi không có AI.

[![CI](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![npm](https://img.shields.io/npm/v/%40teevee98%2Fsynapse-hub)](https://www.npmjs.com/package/@teevee98/synapse-hub)
[![PyPI](https://img.shields.io/pypi/v/synapse-hub)](https://pypi.org/project/synapse-hub/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**[Thử trên Playground](https://teevee98.github.io/Synapse-Hub/vi/#interactive-playground)** · [Bắt đầu nhanh](#start) · [Cài đặt](#install) · [Tích hợp AI](#ai) · [Tài liệu](#docs) · [Góp ý](https://github.com/TeeVee98/Synapse-Hub/discussions)

## Khi test báo đạt dù chưa kiểm tra gì

Lưu đoạn sau vào `tests/login.spec.ts` trong thư mục thử nghiệm trống. Bài test đợi 5 giây rồi kết thúc, kể cả khi trang tổng quan chưa từng xuất hiện.

```ts
import { test } from '@playwright/test';
test('dashboard', async ({ page }) => {
  await page.waitForTimeout(5000);
});
```

Từ thư mục chứa `tests/`, với Node.js 18+ và npm, chạy lệnh sau.

```bash
npx @teevee98/synapse-hub lint ./tests
```

**Kết quả đã kiểm tra** trên [v5.8.1](https://github.com/TeeVee98/Synapse-Hub/releases/tag/v5.8.1), Windows, Node 24 và Python 3.12. Trình kiểm tra JS và CLI Python đều trả mã `1`, báo `EXCESSIVE_HARD_DELAY` ở dòng 3 và cảnh báo `NO_ASSERTION_IN_TEST` ở dòng 2. Đây là phân tích mã nguồn. Muốn biết giao diện có hoạt động, bạn vẫn cần chạy Playwright. [Xem cách sửa](#pom).

<details>
<summary>Xem minh họa quy trình từ pull request đến VS Code</summary>

Đây là mô phỏng. Các con số và thao tác sửa nhanh trong video minh họa một kịch bản, không phản ánh trạng thái CI hiện tại. Hãy kiểm tra lại cả Page Object sau khi sửa.

[Xem toàn bộ hoạt ảnh trên GitHub](https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/diagrams/synapse-demo.vi.webp)

![Minh họa phát hiện lỗi và sửa test](synapse/media/synapse-demo.vi.webp)

</details>

<a name="start"></a>

## Bắt đầu theo mục tiêu

Các kết quả bên dưới được ghi nhận trên v5.8.1. Chọn một lộ trình. Ngoài Playground, hãy xem [điều kiện cài đặt](#install) trước khi chạy. Nếu kết quả khác dự kiến, xem [cách xử lý](#help).

### A. Thử ngay trên trình duyệt

Mở [Playground](https://teevee98.github.io/Synapse-Hub/vi/#interactive-playground), chọn mục kiểm tra mã trực tiếp rồi so sánh mẫu Playwright có lỗi với mẫu Clean POM. Quan sát danh sách lỗi thay đổi. Bạn chỉ cần trình duyệt, không cần thư mục dự án hay lệnh cài đặt. Thử tiếp với mã của bạn ở mục C.

### B. Kết nối trợ lý AI

Tại thư mục gốc dự án đã sao lưu, xem trước rồi chạy dòng thứ hai nếu đồng ý với phạm vi thay đổi.

```bash
npx @teevee98/synapse-hub setup --target . --dry-run
npx @teevee98/synapse-hub setup --target . --local-only --no-git-hook
```

Kiểm tra `PROJECT_AI_GUIDE.md`, `synapse.config.json` và `git status --short`. Bản xem trước có thể liệt kê cả bộ nhớ toàn cục dù mặc định chỉ cài cho dự án. Đối chiếu [tệp của từng trợ lý](#ai) rồi mở phiên mới.

### C. Kiểm tra bộ test hiện có

Từ gốc dự án có test, thay `./tests` bằng thư mục thực tế.

```bash
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub lint ./tests
```

Xem số tệp đã quét. Với bản dựng từ nhánh này, khi đường dẫn sai hoặc không có tệp phù hợp, lint trả mã `2` và ghi `NO_ELIGIBLE_FILES` trong JSON. Bản cũ có thể trả `0` dù chưa quét tệp nào. Hãy kiểm tra đường dẫn và danh sách loại trừ. Xem mục F để áp dụng quy tắc của nhóm.

### D. Tạo mẫu Excel cho Manual QA/QC

Trong thư mục có quyền ghi, dùng Python có `openpyxl` và chọn tên tệp chưa tồn tại.

```bash
npx @teevee98/synapse-hub export-excel -o cases.xlsx
```

Mở `cases.xlsx` và kiểm tra 12 cột. Mẫu ban đầu có 0 ca kiểm thử. Để điền từ yêu cầu, dùng [ví dụ Manual QA](#flows) và rà soát từng kết quả mong đợi.

### E. Tạo dự án Playwright

Trong thư mục cha chưa có `my-tests`, chạy lần lượt các lệnh sau.

```bash
npx @teevee98/synapse-hub new my-tests --template playwright --profile starter
cd my-tests
npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub verify .
```

Kiểm tra `pages/`, `tests/` và `synapse.config.json`. Trên mẫu gốc, lint quét 6 tệp và `verify` báo `3 PASS, 8 SKIPPED`. Tiếp theo, chạy `npm install` trong dự án mới, cài trình duyệt cho Playwright và chạy `npm test`.

### F. Áp dụng quy tắc cho nhóm và CI

Tại gốc dự án chưa có `.synapse.json`, chạy dòng đầu một lần. Nếu đã có tệp, hãy đọc cấu hình trước. Chạy dòng thứ hai ở máy cá nhân và trong CI sau khi lấy mã nguồn và cài công cụ.

```bash
npx @teevee98/synapse-hub init --profile standard --ci none --yes
npx @teevee98/synapse-hub verify . --config .synapse.json
```

`--ci none` bỏ qua bước tạo workflow mẫu. Bản dựng từ nhánh này ưu tiên `--config`, sau đó là `synapse.config.json`, cuối cùng là `.synapse.json` do `init` tạo. Chỉ định tệp như trên để dùng cùng cấu hình trên các phiên bản. Kiểm tra [các cổng đã chạy](#evidence), lưu báo cáo cùng kết quả test thật và đặt bước CI bắt buộc nếu muốn chặn hợp nhất khi lỗi. [Hướng dẫn CI/CD](docs/CI_CD_INTEGRATION.md).

<details>
<summary>Ví dụ GitHub Actions sau bước checkout</summary>

Chỉ dùng khi [thẻ phát hành](https://github.com/TeeVee98/Synapse-Hub/tags) bên dưới đã có trên GitHub. Nếu chưa có, dùng lệnh CLI ở trên với bản đã kiểm tra. Tệp `.synapse.json` phải có trong kho. Ví dụ này không đăng bình luận hay tải SARIF lên.

```yaml
- uses: TeeVee98/Synapse-Hub@v5.8.2
  with:
    mode: target
    config: .synapse.json
    pr-comment: 'false'
    upload-sarif: 'false'
```

</details>

### G. Dùng CLI Python

Trong môi trường ảo Python 3.10+ đang hoạt động, có Git, chạy từ gốc dự án. Lệnh cài lấy nhánh mặc định. Khi dùng trong CI, hãy cố định bản đã đánh giá.

```bash
python -m pip install git+https://github.com/TeeVee98/Synapse-Hub.git
agent-qa --version
agent-qa doctor
```

Xác nhận phiên bản và đường dẫn Python rồi thử `agent-qa lint ./tests`. Các lệnh Python này không cần Node.

<a name="install"></a>

## Cài đặt và phạm vi thay đổi

- **npx** dùng Node.js 18+ và npm, có thể tải gói vào bộ nhớ đệm. Khi chỉ quét JS/TS với tùy chọn cơ bản, lint có thể chạy trực tiếp bằng Node. Chuẩn bị Python 3.10+ trên `PATH` và Git cho toàn bộ lộ trình.
- **npm** · `npm install -D @teevee98/synapse-hub` lưu CLI vào dự án. `npm install -g @teevee98/synapse-hub` đưa lệnh lên `PATH` của môi trường npm. Cả hai đều tách biệt với `setup`.
- **Python** · Dùng mục G hoặc xem [PyPI](https://pypi.org/project/synapse-hub/). Nếu thiếu thư viện Excel, chạy `python -m pip install openpyxl` trong môi trường mà CLI sử dụng.
- **VS Code** · [Tiện ích](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) cung cấp giao diện riêng. Cài tiện ích không xác nhận MCP đã kết nối hay CI đang chạy.

<a name="ai"></a>

## Trợ lý AI nhận được gì?

[Ma trận hỗ trợ](docs/CLIENT_SUPPORT_MATRIX.md) xếp cả sáu môi trường ở mức **Configuration Only**. Mục B triển khai cấu hình theo dự án. Kiểm tra các tệp dưới đây trong phiên mới.

- **OpenAI Codex** · `AGENTS.md`, `.agents/skills/`, `.codex/config.toml`. Tìm `clean-pom-crafter` trong danh sách kỹ năng khi dùng hồ sơ `core`. Kiểm tra MCP riêng.
- **Claude Code** · Kiểm tra `CLAUDE.md` và tìm `review` trong danh sách lệnh từ `.claude/commands/`.
- **Cursor** · Kiểm tra `.cursor/rules/synapse-qa.mdc` trong danh sách quy tắc của dự án. Yêu cầu trợ lý nêu nơi đặt locator.
- **Windsurf** · Kiểm tra `.windsurfrules` và tìm `debug` trong các quy trình từ `.windsurf/workflows/`.
- **GitHub Copilot** · Kiểm tra `.github/copilot-instructions.md` trong nguồn chỉ dẫn của cuộc trò chuyện. Nêu rõ nhiệm vụ cần làm.
- **Antigravity** · Dùng `PROJECT_AI_GUIDE.md` làm ngữ cảnh. `setup --global` có thể ghi plugin vào `~/.gemini/config/plugins` và khởi tạo bộ nhớ chung. Kiểm tra plugin trong IDE. Không có lựa chọn `--ide antigravity` ở bản này.

**Cách xác nhận** · Tệp tồn tại → trợ lý liệt kê được kỹ năng → có thể chọn quy trình → nhật ký cho thấy đã chạy lệnh → bạn đối chiếu kết quả với yêu cầu. Việc tự kích hoạt phụ thuộc ứng dụng và mô hình. Nếu thiếu lệnh tắt, hãy yêu cầu bằng lời và chỉ rõ tệp hướng dẫn.

> **MCP** · Gói npm dựng từ nhánh này đã chạy qua stdio, trả danh sách bằng `tools/list` và xử lý lời gọi `synapse_lint`. Danh sách phụ thuộc vào các mô-đun đã cài. Gói npm [v5.8.1](https://github.com/TeeVee98/Synapse-Hub/releases/tag/v5.8.1) từng thiếu `tools.api.api_fuzzer`. Nếu gặp lỗi này, dùng `agent-qa mcp-serve` trong môi trường Python theo [hướng dẫn MCP](docs/MCP_SETUP.md).

<a name="flows"></a>

## Tám yêu cầu có thể thử

Đây là ví dụ để sao chép và điều chỉnh. Mỗi mục nêu cách kiểm tra và đầu ra mong đợi. Dùng tên quy trình làm lệnh tắt nếu ứng dụng hỗ trợ.

> /manual Đọc yêu cầu đặt lại mật khẩu trong story.md. Tạo test case cho liên kết hết hạn và liên kết đã dùng. Đánh dấu yêu cầu chưa rõ.

Đối chiếu mã yêu cầu, chạy kiểm tra test case và xuất Excel. Mở lại tệp, kiểm tra số dòng và bảng truy vết.

> Dùng clean-pom-crafter viết test Playwright cho trang tổng quan. Đặt locator trong Page Object.

Chạy lint, Gate 3 và Playwright. Xem [hai tệp mẫu](#pom) và yêu cầu nhật ký chạy.

<details>
<summary>Từ lập kế hoạch đến rà soát phát hành</summary>

> /super-plan Lập kế hoạch thêm bộ lọc ngày. Xét ngày trống và khoảng ngày đảo ngược.

Kiểm tra phụ thuộc và lệnh xác minh bằng `lint-plan`. Nhận kế hoạch có tiêu chí nghiệm thu.

> /solo Thực hiện lần lượt các mốc trong kế hoạch bộ lọc. Ghi lại test lỗi trước khi sửa.

Đối chiếu kết quả trước và sau trên cùng bộ test. Yêu cầu bản sửa và bằng chứng từng mốc.

> /debug Tái hiện lỗi hết thời gian trong auth.spec.ts từ ci.log. Không tăng thời gian chờ.

Rút gọn log bằng `distill`, chạy lại test và yêu cầu nguyên nhân kèm bước tái hiện.

> /review Tìm test vẫn xanh khi đăng nhập thất bại. Chỉ ra tệp và dòng cần sửa.

Đối chiếu lint với một lần chạy có lỗi đăng nhập chủ đích trong môi trường thử. Nhận danh sách phát hiện kèm bằng chứng.

> /teamwork Tách kiểm thử API và giao diện thành hai phần độc lập. Dừng nếu cùng sửa một tệp.

Chỉ dùng khi có hỗ trợ chạy song song và đã cho phép. Kiểm tra phạm vi ghi và chạy lại bộ test sau khi ghép.

> /ship Kiểm tra điều kiện phát hành. Báo cổng lỗi, cổng bỏ qua và bằng chứng còn thiếu. Không phát hành.

Đối chiếu kết quả `verify` với chính sách của nhóm. Người phụ trách quyết định phát hành.

</details>

<a name="pom"></a>

## Sửa bài test và kiểm chứng

Trong thư mục thử nghiệm ở đầu trang, thêm `pages/DashboardPage.ts` và thay nội dung `tests/login.spec.ts`. Ví dụ tự tạo HTML trong bộ nhớ để chạy độc lập. Trong ứng dụng thật, thay `setContent` bằng thao tác mở trang.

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

Chạy `npx @teevee98/synapse-hub lint .` để quét cả hai tệp, rồi dùng hai lệnh ở mục F. Với `@playwright/test` và trình duyệt đã cài, chạy `npx playwright test tests/login.spec.ts`.

**Vì sao phải kiểm tra cả hai?** Khi dùng trực tiếp `page.locator('#dashboard')` trong bài test, lint trả `0` nhưng Gate 3 báo vi phạm Clean POM và `verify` trả `1`. Với hai tệp trên, lint và Gate 3 đều đạt. Playwright chạy thành công một test trên Chrome. Kết quả chỉ áp dụng cho HTML mẫu.

<a name="evidence"></a>

## Đọc kết quả đúng cách

`lint` phân tích mã. `verify` đánh giá chính sách của dự án. Bộ công cụ có 11 cổng. Hãy phân biệt cổng được bật, cổng thực sự chạy và kết quả từng cổng. `SKIPPED` không phải `PASS`. Bản dựng từ nhánh này ghi `PARTIAL_VERIFICATION` khi lệnh hoàn tất với cổng bị bỏ qua hoặc chỉ đánh giá bằng ước lượng. Chỉ cổng đạt trực tiếp được tính vào `summary.passed`.

Kết quả chạy lại với hai tệp mẫu với cấu hình tạo bằng mục F, lần lượt thay giá trị `--profile` trong thư mục mới.

- `starter` · `3 PASS, 8 SKIPPED`. Chạy cổng 1, 6, 7. Không kiểm tra Clean POM.
- `standard` · `6 PASS, 5 SKIPPED`. Chạy thêm cổng 2, 3, 5.
- `enterprise` · Bật 11 cổng. Cổng 8 không tìm thấy biểu thức có thể đột biến trong `tests/` và cổng 10 thiếu dữ liệu hiệu năng. Mã thoát `1`. Xem từng dòng vì có kiểm tra riêng cho Hub bị bỏ qua ở dự án khách.

**Nếu lint đạt nhưng verify lỗi** · Ở thư mục trống chưa cấu hình, `verify .` chạy ở chế độ `target` và lỗi tại Gate 10. Nếu chính sách yêu cầu dữ liệu hiệu năng, hãy chạy kiểm thử tải đã được phê duyệt, đặt kết quả thật như `reports/perf/k6_summary.json` vào dự án rồi đối chiếu độ trễ và tỷ lệ lỗi với ngưỡng đã đặt.

Gate 8 ở chế độ phân tích tĩnh chỉ ước lượng độ nhạy của test. Muốn đo bằng thực nghiệm, cần chạy lại test trên mã đã tạo đột biến. [Bộ đánh giá mô phỏng](benchmarks/qa_eval/README.md) không đo khả năng suy luận chung của AI hay tỷ lệ báo sai trong dự án của bạn.

### Cách các thành phần phối hợp

```mermaid
flowchart TD
  A[Yêu cầu] --> B[Trợ lý AI]
  B --> C[Kỹ năng và quy tắc QA]
  C --> D[Quy trình thực hiện]
  D --> E[Kiểm tra bằng CLI và test]
  F[Người dùng hoặc CI] --> E
  E --> G[Bằng chứng và phản hồi]
  G --> H[Người phụ trách rà soát]
```

Câu lệnh mô tả mục tiêu. Kỹ năng cung cấp cách làm có thể dùng lại. Trợ lý thực hiện từng bước theo quy trình. CLI áp dụng quy tắc trên tệp và báo cáo. Khi có lỗi, xem lại bằng chứng, sửa và chạy lại. Người kiểm thử vẫn phải xác định kết quả nghiệp vụ đúng.

<a name="help"></a>

## Câu hỏi thường gặp và khôi phục

<details>
<summary>Chi phí, API key, dữ liệu và chế độ ngoại tuyến</summary>

CLI mã nguồn mở theo MIT. Kiểm tra mã cục bộ không yêu cầu khóa API hay thuê bao AI. Khi đã có công cụ và thư viện, có thể chạy lint ngoại tuyến. `npx` có thể truy cập kho gói. Trợ lý AI và dịch vụ CI có thể tính phí và gửi dữ liệu theo cấu hình riêng. Xem lại cấu hình và loại bỏ bí mật trước khi chia sẻ log.

</details>

<details>
<summary>Chỉ dùng lint, chọn kỹ năng hoặc giới hạn trong một dự án</summary>

Mục C dùng độc lập. Với mục B, thêm `--ide codex --profile core` để giới hạn tích hợp và nhóm kỹ năng. Đây là hồ sơ kỹ năng, khác với hồ sơ kiểm tra của `init`. `setup` có thể cập nhật tệp sẵn có, ghi trạng thái và tạo báo cáo. Nếu bỏ `--no-git-hook` trong kho Git, hãy kiểm tra `pre-push` và `post-merge`. Hook chạy theo sự kiện Git. Cài CLI không tự chạy quy trình AI.

</details>

<details>
<summary>Cập nhật hoặc gỡ bỏ an toàn</summary>

Cập nhật theo kênh đã dùng, ví dụ `npm update @teevee98/synapse-hub` cho bản cục bộ. Kiểm tra phiên bản, xem thay đổi rồi chạy lại bản xem trước ở mục B. Trước khi gỡ, sao lưu cả tệp chưa được Git theo dõi và hook.

```bash
npx @teevee98/synapse-hub setup --target . --uninstall --dry-run
```

Chỉ bỏ `--dry-run` sau khi xem danh sách. Thao tác có thể xóa cả `synapse.config.json` và tệp trạng thái. Khôi phục phần cấu hình riêng từ bản sao lưu, kiểm tra `git status` và các tệp còn lại. Quản lý plugin toàn cục và tiện ích VS Code riêng. Gỡ CLI bằng `npm uninstall @teevee98/synapse-hub` (thêm `-g` nếu đã cài toàn cục) hoặc `python -m pip uninstall synapse-hub` trong môi trường tương ứng.

</details>

<a name="docs"></a>

## Tài liệu và đóng góp

- [Hướng dẫn QC](docs/QC_QUICKSTART.md) · [Ví dụ Playwright](examples/playwright-crm-suite/) · [Ví dụ Pytest](examples/pytest-api-suite/)
- [Tra cứu CLI](docs/CLI_REFERENCE.md) · [Cổng chất lượng](docs/QUALITY_GATES.md) · [Kiến trúc](docs/ARCHITECTURE.md) · [Tài liệu trực tuyến](https://teevee98.github.io/Synapse-Hub/vi/)
- [Đóng góp](docs/CONTRIBUTING.md) · [Báo lỗi](https://github.com/TeeVee98/Synapse-Hub/issues/new/choose) · [Bảo mật](SECURITY.md) · [Quy tắc ứng xử](.github/CODE_OF_CONDUCT.md) · [Thay đổi](CHANGELOG.md)

<details>
<summary>Danh mục theo phiên bản và cách báo lỗi</summary>

> **Phiên bản:** `v5.8.2` | **Quy mô:** 51 Kỹ năng QA, 15 Vai trò AI Agent (9 Personas + 6 Specialists), 11 Cổng kiểm định DoD, 173 Lệnh CLI (250 tên gồm bí danh), 166 Công cụ trong danh mục, 7 Quy trình agent.

Khi báo lỗi, gửi phiên bản, lệnh, mã thoát và ví dụ tối thiểu. Với log dài, thay đường dẫn bên dưới bằng tệp của bạn rồi kiểm tra nội dung trước khi gửi.

```bash
npx @teevee98/synapse-hub distill --file path/to/ci.log
```

</details>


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
