# Bắt đầu với Synapse Hub

[Tiếng Việt](QC_QUICKSTART.md) | [English](QC_QUICKSTART.en.md) • [Trang chủ](../README.md)

> **Tác giả:** Thế Vị ([@TeeVee98](https://github.com/TeeVee98)) | **Giấy phép:** MIT  
> Chọn một trong ba việc để bắt đầu. Bạn có thể chạy kiểm thử tự động, kết nối trợ lý AI hoặc tạo test case thủ công.

## Cài đặt

- **Với Node.js 18+ và Python 3.10+.** Chạy trực tiếp bằng `npx @teevee98/synapse-hub <lệnh>`, hoặc cài vào dự án.
  ```bash
  npm install -D @teevee98/synapse-hub
  ```
- **Chỉ dùng Python 3.10+.**
  ```bash
  python -m pip install git+https://github.com/TeeVee98/Synapse-Hub.git
  ```

## 1. Kiểm thử tự động và CI

> Với Playwright, Cypress, Pytest hoặc Katalon, hãy kiểm tra mã trước khi đẩy lên kho chung.

| # | Lệnh | Mục đích |
| :---: | :--- | :--- |
| **1** | `npx @teevee98/synapse-hub doctor` | Xác nhận Python, Node.js, Git và trạng thái môi trường đạt chuẩn |
| **2** | `npx @teevee98/synapse-hub init --profile standard --ci none --yes` | Khởi tạo tệp chính sách `.synapse.json` ở mức `standard` |
| **3** | `npx @teevee98/synapse-hub lint ./tests` | Tìm test thiếu bước xác minh, thời gian chờ cố định và ngoại lệ bị bỏ qua |
| **4** | `npx @teevee98/synapse-hub verify . --config .synapse.json` | Chạy các cổng kiểm định theo cấu hình đã chọn |

> **Lưu ý:** `SKIPPED` không phải `PASS`. Khi đường dẫn sai hoặc thư mục không có tệp hợp lệ, `lint` trả mã `2` (`NO_ELIGIBLE_FILES`) để tránh báo đạt nhầm.

## 2. Kết nối trợ lý AI

> Cài các kỹ năng QA và 9 quy trình (`/manual`, `/super-plan`, `/solo`, `/debug`, `/review`, `/teamwork`, `/ship`, `/cu-live`, `/release-qa`) ngay trong thư mục gốc dự án Git:

| # | Lệnh | Mục đích |
| :---: | :--- | :--- |
| **1** | `npx @teevee98/synapse-hub setup --target . --dry-run` | Xem trước toàn bộ tệp cấu hình AI sẽ được tạo/cập nhật |
| **2** | `npx @teevee98/synapse-hub setup --target . --local-only --no-git-hook` | Áp dụng cấu hình cục bộ an toàn cho dự án hiện tại |

Sau khi chạy, kiểm tra `PROJECT_AI_GUIDE.md`, `synapse.config.json`, `git status --short` rồi mở phiên chat mới. Xem thêm [Kết nối 6 AI IDE & MCP](MCP_SETUP.md) và [Ma trận hỗ trợ IDE](CLIENT_SUPPORT_MATRIX.md).

## 3. Kiểm thử thủ công

> Bạn có thể dùng [QA Toolkit cho VS Code](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) hoặc chạy lệnh trong terminal. Để xuất Excel, môi trường Python cần có `openpyxl`.

| # | Lệnh | Mục đích |
| :---: | :--- | :--- |
| **1** | `npx @teevee98/synapse-hub doctor` | Kiểm tra nhanh Python, Node.js, Git và môi trường máy QC |
| **2** | `npx @teevee98/synapse-hub export-excel -o cases.xlsx` | Tạo mẫu Excel 12 cột chuẩn ISO/IEC/IEEE 29119-3 (kết hợp prompt `/manual`) |
| **3** | `npx @teevee98/synapse-hub scaffold-tc testcase.md --out tests/e2e/` | Chuyển test case Markdown thủ công sang khung Playwright Clean POM |

## Xem báo cáo kiểm thử

Sau khi chạy kiểm thử bằng `qa run`, xuất báo cáo và mở `qa-dashboard.html` trong trình duyệt.

```bash
npx @teevee98/synapse-hub qa dashboard --export qa-dashboard.html --json
```

## Khắc phục lỗi trên Windows

| Triệu chứng | Nguyên nhân | Cách khắc phục |
| :--- | :--- | :--- |
| `python3` mở Microsoft Store hoặc báo `not found` | Windows App Execution Alias trỏ vào stub `WindowsApps` | Cài Python ≥ 3.10 từ python.org, bật **Add python.exe to PATH**, hoặc tắt `python3.exe` trong *Manage app execution aliases* |
| `npx @teevee98/synapse-hub` báo thiếu Python / Node | Chưa có trên `PATH` của terminal hiện tại | Mở terminal mới sau khi cài và chạy `npx @teevee98/synapse-hub doctor` để xem đường dẫn bị thiếu |
| Lỗi hiển thị tiếng Việt / Gate 1 UTF-8 BOM trên Windows | File lưu kèm BOM hoặc console dùng codepage cũ | Lưu file ở chế độ **UTF-8** (không BOM) và đặt `PYTHONIOENCODING=utf-8` trước khi chạy |

---

> **Bước tiếp theo:** [11 Cổng DoD](QUALITY_GATES.md) · [Cẩm nang CLI](CLI_REFERENCE.md) · [Kết nối 6 AI IDE & MCP](MCP_SETUP.md) · [Tích hợp CI/CD](CI_CD_INTEGRATION.md) · [Tổng quan kiến trúc](ARCHITECTURE.md)
