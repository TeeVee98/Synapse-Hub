## Hồ sơ quyết định kiến trúc (ADR)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Ghi chép, chuẩn hóa và quản lý các bản ghi quyết định kiến trúc (Architecture Decision Records — ADR) khi có quyết định kiến trúc quan trọng, kế hoạch Tier-2 đụng nhiều module, chuyển đổi framework hoặc thay đổi contract khó đảo ngược.
- **Phạm vi:** Quản lý hồ sơ quyết định kỹ thuật lâu dài trong thư mục `docs/adr/`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không tạo ADR cho các sửa lỗi nhỏ, refactor 1 file, chỉnh format hay đổi tên biến (tránh loãng kho ADR).
  - Không sửa trực tiếp nội dung quyết định của một ADR đã `Accepted` để viết lại lịch sử; hãy tạo ADR mới đánh số tiếp theo và đánh dấu ADR cũ là `Superseded`.
  - Không bỏ qua các phương án đã bị loại, nhược điểm, điều kiện xem xét lại (revisit trigger) hoặc lệnh kiểm chứng thực tế.
- **Phân tách với kỹ năng lân cận:** `review-spec` soi tài liệu BRD/User Story trước khi code; `persistent-planning-files` theo dõi tiến độ phiên đang làm; `architecture-decision-records` lưu lại các phán quyết kiến trúc lâu dài và lý do đánh đổi.

### 3. Quy trình thực thi

#### Khi nào cần viết ADR?

| Phạm vi thay đổi | Có tạo ADR không? | Định dạng khuyên dùng | Các mục bắt buộc |
|---|---|---|---|
| **Tier-0 (sửa nhỏ <= 2 file)** | **KHÔNG** | Commit message / mô tả PR | Không cần tạo ADR |
| **Tier-1 (3–5 file, dễ hoàn tác)** | **Tùy chọn** | Nygard ADR gọn nhẹ | Context, Decision, Consequences, Revisit Trigger |
| **Tier-2 (>= 6 file, đụng schema/bảo mật/kiến trúc)** | **BẮT BUỘC** | MADR 3.0 + cổng kiểm chứng | Context, Decision Drivers, Các phương án đã cân nhắc, Quyết định, Hệ quả, Bằng chứng kiểm chứng |
| **Thay thế / loại bỏ quyết định cũ** | **BẮT BUỘC** | MADR 3.0 + link hai chiều | ADR mới ghi `Supersedes: ADR-XXXX`; ADR cũ cập nhật `Superseded by ADR-YYYY` |

#### Vòng đời trạng thái ADR

`Proposed` → `Accepted` (sau khi review & pass DoD) hoặc `Rejected` (từ chối đánh đổi). Một ADR đã `Accepted` sau này chỉ chuyển sang `Deprecated` hoặc `Superseded` bởi ADR mới.

#### Các bước viết ADR chuẩn

1. **Kiểm tra trùng lặp:** Tra cứu `docs/adr/README.md` trước khi cấp số thứ tự mới (`ADR-00XX-<slug>.md`).
2. **Nêu rõ phương án đã loại:** Ghi lại ít nhất 2 phương án thay thế cùng ưu/nhược điểm thật lòng để người sau hiểu *vì sao* không chọn cách đơn giản hơn.
3. **Gắn bằng chứng kiểm chứng:** Đính kèm chính xác lệnh chạy, bộ test hoặc chỉ số thực tế chứng minh quyết định chạy ổn.
4. **Ghi rõ mốc xem xét lại & cập nhật mục lục:** Nêu điều kiện cụ thể cần lật lại quyết định (ví dụ vượt ngưỡng tải, thư viện EOL), sau đó thêm dòng mới vào `docs/adr/README.md`.

#### Mẫu ADR rút gọn & lệnh CLI

```markdown
# ADR-0001: Adopt Clean POM Flat Architecture

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-04-03
- **Supersedes / Extends:** None

## Context
Bộ test E2E bị trùng lặp locator và hay flaky do kế thừa Page Object quá sâu và để selector thô trong file test.

## Considered Options
1. **Phương án A (Inline selector):** Viết nhanh ban đầu nhưng tốn công sửa khi UI thay đổi.
2. **Phương án B (Clean POM 2 tầng — Chọn):** Gom toàn bộ locator vào Page Class (`<= 1` cấp kế thừa `BasePage`), giữ file test sạch và dễ đọc.

## Decision
Áp dụng kiến trúc Clean POM phẳng: file test chỉ gọi hàm nghiệp vụ; Page Class giữ toàn bộ locator và smart wait.

## Consequences
- **Tích cực:** Sửa locator tại 1 chỗ duy nhất, dễ chia trách nhiệm khi review PR.
- **Đánh đổi:** Tốn 1 đợt refactor ban đầu cho các script cũ.
- **Mốc xem xét lại:** Đánh giá lại nếu có component dùng chung đa nền tảng cần composition mixin.
- **Kiểm chứng:** `agent-qa verify --json` (Gate 3 Clean POM = 100%).
```

```bash
# Chế độ dự án khách hàng (Client Mode):
ls docs/adr/ | tail -n 5
agent-qa lint-docs

# Chế độ Hub nội bộ:
python3 tools/design/plan_harvester.py --plan .synapse/plans/<slug>.md --json
python3 tools/lint/lint_ai_docs.py
```

#### Lỗi cần tránh
- Viết ADR chỉ để hợp thức hóa phương án đã chọn mà không phân tích đánh đổi.
- Tạo file `docs/adr/ADR-00XX.md` nhưng quên cập nhật vào `docs/adr/README.md`.
- Sửa đè quyết định trong ADR cũ thay vì tạo ADR thay thế.

### 4. Tiêu chí nghiệm thu (DoD)

1. File đặt tại `docs/adr/ADR-00XX-<slug>.md` với đủ các mục `Status`, `Context`, `Considered Options`, `Decision`, `Consequences`, `Verification`.
2. Chuyển trạng thái đúng vòng đời `Proposed -> Accepted -> Deprecated/Superseded` có link hai chiều.
3. Đã cập nhật mục lục `docs/adr/README.md` và `lint_ai_docs.py` báo 0 link gãy.

### 5. Bàn giao

- **Đầu ra:** File Markdown ADR đã đánh số và dòng mục lục mới trong `docs/adr/README.md`.
- **Bước tiếp theo:** `orchestrator`.
