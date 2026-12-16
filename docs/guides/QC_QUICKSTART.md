# ⚡ Synapse Hub — Hướng Dẫn Nhanh Cho Đội QC

[🇻🇳 Tiếng Việt](QC_QUICKSTART.md) | [🇬🇧 English Edition](QC_QUICKSTART.en.md) • [🏠 Trang chủ](../README.md)

> **Tác giả:** Thế Vị ([@TeeVee98](https://github.com/TeeVee98)) | **Giấy phép:** MIT  
> **Mục tiêu:** Bắt đầu dùng Synapse Hub trong **3 phút** theo đúng 3 lộ trình trọng tâm — không cần học hết 51 kỹ năng hay 14 lệnh CLI cốt lõi.

---

## 📦 Cài Đặt (Chọn 1 Trong 2 Cách)

- **Cách A — Khuyên dùng (Node.js ≥ 18 + Python ≥ 3.10):** Chạy ngay không cần cài cố định bằng `npx @teevee98/synapse-hub <lệnh>`, hoặc cài vào dự án / toàn cục:
  ```bash
  npm install -D @teevee98/synapse-hub
  ```
- **Cách B — Thuần Python ≥ 3.10 (từ GitHub, không cần Node):**
  ```bash
  python -m pip install git+https://github.com/TeeVee98/Synapse-Hub.git
  ```

---

## 🤖 Lộ Trình 1: Automation QC & CI (4 Lệnh Cốt Lõi)

> Áp dụng cho dự án Playwright, Cypress, Pytest, Katalon để chặn test xanh giả (0 assert), sleep cứng, vi phạm Clean POM và lộ secret trước khi push:

| # | Lệnh Hàng Ngày | Mục Đích |
| :---: | :--- | :--- |
| **1** | `npx @teevee98/synapse-hub doctor` | Xác nhận Python, Node.js, Git và trạng thái môi trường đạt chuẩn |
| **2** | `npx @teevee98/synapse-hub init --profile standard --ci none --yes` | Khởi tạo tệp chính sách `.synapse.json` ở mức `standard` |
| **3** | `npx @teevee98/synapse-hub lint ./tests` | Bắt test 0-assert, sleep tĩnh (`sleep`/`waitForTimeout`), nuốt ngoại lệ |
| **4** | `npx @teevee98/synapse-hub verify . --config .synapse.json` | Chạy các cổng kiểm định theo profile (`standard`: `6 PASS, 5 SKIPPED`; `enterprise`: bật đủ 11 cổng) |

> 💡 **Lưu ý:** `SKIPPED` không phải `PASS`. Khi đường dẫn sai hoặc thư mục không có tệp hợp lệ, `lint` trả mã `2` (`NO_ELIGIBLE_FILES`) để tránh báo đạt nhầm.

---

## 🧠 Lộ Trình 2: Kết Nối 6 Trợ Lý AI (Codex, Claude, Cursor, Windsurf, Copilot, Antigravity)

> Triển khai 51 kỹ năng QA và 7 quy trình (`/manual`, `/super-plan`, `/solo`, `/debug`, `/review`, `/teamwork`, `/ship`) ngay trong thư mục gốc dự án Git:

| # | Lệnh Triển Khai | Mục Đích |
| :---: | :--- | :--- |
| **1** | `npx @teevee98/synapse-hub setup --target . --dry-run` | Xem trước toàn bộ tệp cấu hình AI sẽ được tạo/cập nhật |
| **2** | `npx @teevee98/synapse-hub setup --target . --local-only --no-git-hook` | Áp dụng cấu hình cục bộ an toàn cho dự án hiện tại |

Sau khi chạy, kiểm tra `PROJECT_AI_GUIDE.md`, `synapse.config.json`, `git status --short` rồi mở phiên chat mới. Xem thêm [Kết nối 6 AI IDE & MCP](MCP_SETUP.md) và [Ma trận hỗ trợ IDE](CLIENT_SUPPORT_MATRIX.md).

---

## 👔 Lộ Trình 3: Manual QC / Zero-Code (3 Lệnh Hàng Ngày)

> Dùng **VS Code Extension** ([QA Sentinel Toolkit](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode)) để thao tác 1 chạm, hoặc chạy 3 lệnh sau (yêu cầu `openpyxl` cho bước xuất Excel):

| # | Lệnh Hàng Ngày | Mục Đích |
| :---: | :--- | :--- |
| **1** | `npx @teevee98/synapse-hub doctor` | Kiểm tra nhanh Python, Node.js, Git và môi trường máy QC |
| **2** | `npx @teevee98/synapse-hub export-excel -o cases.xlsx` | Tạo mẫu Excel 12 cột chuẩn ISO/IEC/IEEE 29119-3 (kết hợp prompt `/manual`) |
| **3** | `npx @teevee98/synapse-hub scaffold-tc testcase.md --out tests/e2e/` | Chuyển test case Markdown thủ công sang khung Playwright Clean POM |

---

## 🔧 Xử Lý Sự Cố Nhanh Trên Windows / PATH (3 Lỗi Phổ Biến)

| Triệu Chứng | Nguyên Nhân | Cách Khắc Phục |
| :--- | :--- | :--- |
| `python3` mở Microsoft Store hoặc báo `not found` | Windows App Execution Alias trỏ vào stub `WindowsApps` | Cài Python ≥ 3.10 từ python.org, bật **Add python.exe to PATH**, hoặc tắt `python3.exe` trong *Manage app execution aliases* |
| `npx @teevee98/synapse-hub` báo thiếu Python / Node | Chưa có trên `PATH` của terminal hiện tại | Mở terminal mới sau khi cài và chạy `npx @teevee98/synapse-hub doctor` để xem đường dẫn bị thiếu |
| Lỗi hiển thị tiếng Việt / Gate 1 UTF-8 BOM trên Windows | File lưu kèm BOM hoặc console dùng codepage cũ | Lưu file ở chế độ **UTF-8** (không BOM) và đặt `PYTHONIOENCODING=utf-8` trước khi chạy |

---

> 📚 **Bước tiếp theo:** [11 Cổng DoD](QUALITY_GATES.md) · [Cẩm Nang CLI](CLI_REFERENCE.md) · [Kết nối 6 AI IDE & MCP](MCP_SETUP.md) · [Tích hợp CI/CD](CI_CD_INTEGRATION.md) · [Tổng quan Kiến trúc](ARCHITECTURE.md)
