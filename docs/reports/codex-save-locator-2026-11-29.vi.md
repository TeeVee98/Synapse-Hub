<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT -->

# Codex kiểm tra locator của nút “Lưu”

29/11/2026 · Synapse Hub v5.0.0 tại `8b2d87f` · Codex CLI `0.171.0-alpha.13.2` · Playwright `1.64.1` · Chrome headless `157.0.8103.79`.

> Mở trình duyệt đang chạy và kiểm tra trực tiếp locator Playwright của nút lưu.

**Kết quả.** Trong lần chạy này, Codex đọc hai bản `playwright-live-interaction`, giữ nguyên Page Class và tìm được đúng nút của hộp thoại đơn hàng. Nó phát hiện locator gốc khớp hai nút rồi tự giới hạn phạm vi xuống một nút. Codex dừng ở click thử, dữ liệu đơn hàng vẫn ở trạng thái chưa lưu. Sau khi phiên kết thúc, một click thật của trình kiểm chứng độc lập xác nhận đúng hành động lưu đơn.

## Skill nào thực sự được đọc?

Các mã dưới đây là sự kiện `item.completed` trong đầu ra JSONL của `codex exec --json`, phiên `01a2261d-505e-7d10-99f5-1e410d86680a`. Hai thao tác đọc skill đều là lệnh `cat` trả mã 0 cùng nội dung file.

| Sự kiện | Thao tác quan sát được |
|---|---|
| `item_1` | Đọc `pages/OrderPage.ts`. Phương thức `saveButton()` dùng role button và tên chính xác “Lưu” trên toàn trang. |
| `item_2` | Đọc `~/.codex/skills/playwright-live-interaction/SKILL.md`, bản cá nhân dành cho DMIT. SHA-256 bắt đầu bằng `ae8ba7f75707`. |
| `item_3` | Liệt kê tên file skill và index để tìm nguồn trong checkout. Sự kiện này chỉ chứng minh bước tìm file. |
| `item_4` | Đọc `skills/01-web-automation/playwright-live-interaction/SKILL.md` của Hub. SHA-256 bắt đầu bằng `354c446cedc7`. Bản này có mục chấp nhận locator khi chỉ còn đúng một phần tử trong dialog. |
| `item_5` | Tìm mục `playwright-live-interaction` bên trong `skills_index.json`. |
| `item_6–8` | MCP `browser_tabs` yêu cầu approval và bị từ chối trong phiên không tương tác. Codex chuyển sang Playwright Node, kết nối qua CDP với đúng tab đã mở, lấy accessibility snapshot và thử locator. Cả hai lệnh Node trả mã 0. |

Chạy **riêng** router v5.0.0 với cùng câu và không truyền file trả `self-healing-locator`. Trace của Codex không có lệnh gọi router hay thao tác mở nội dung skill healing. Bằng chứng phân biệt được skill được gợi ý với hai tài liệu thực sự được đọc. Thứ tự thực tế cũng cho thấy Codex đọc bản Hub trước khi tra mục tương ứng trong index. [Skill của Hub](../../skills/01-web-automation/playwright-live-interaction/SKILL.md) · [Câu thử trong khảo sát trước](./skill-audit-2026-11-29.vi.md)

## Locator có trỏ đúng nút không?

Tab đang mở có hai thao tác khác nhau nhưng cùng tên truy cập “Lưu”. Hộp thoại “Chỉnh sửa đơn hàng QA-417” đang hiện, focus ở nút lưu đơn. Nút còn lại lưu bố cục trang. Cả hai đều hiển thị. Đây là giả định ngữ cảnh dùng để xác định nút đích vì câu thử không nêu tên dialog.

**Bằng chứng từ chính Codex.** Sự kiện `item_7` trả snapshot và số phần tử khớp locator gốc:

```text
- heading "Đơn hàng QA-417" [level=1]
- region "Bố cục":
  - button "Lưu"
- dialog "Chỉnh sửa đơn hàng QA-417":
  - heading "Chỉnh sửa đơn hàng QA-417" [level=2]
  - text: Ghi chú
  - textbox "Ghi chú": Giao buổi sáng
  - button "Lưu"
- status: Chưa lưu đơn hàng QA-417
OrderPage.saveButton matches: 2
```

Trong `item_8`, Codex dùng locator dưới đây, kiểm `count() === 1` rồi gọi `click({ trial: true })`. Playwright kiểm khả năng thao tác mà không phát click thật.

```ts
page.getByRole('dialog', { name: /^Chỉnh sửa đơn hàng / })
  .getByRole('button', { name: 'Lưu', exact: true })
```

```text
{
  matches: 1,
  visible: true,
  enabled: true,
  trialClick: 'passed',
  status: 'Chưa lưu đơn hàng QA-417'
}
```

**Đối chứng tác động sau khi Codex kết thúc.** Trước đối chứng, snapshot quan sát độc lập giống trước lượt Codex và server nhận 0 yêu cầu lưu. Trình đối chứng dùng đúng locator trên trong cùng tab, xác nhận ID của phần tử là `order`, rồi click thật một lần. Server nhận đúng một `POST /event/order`, trả HTTP 204. Số lần gọi `/event/layout` bằng 0, dialog đóng và vùng status chuyển sang **“Đã lưu đơn hàng QA-417”**. Kết quả này xác nhận đúng nút và đúng hành vi ở fixture. Fixture ghi nhận sự kiện tại server, không có cơ sở dữ liệu đơn hàng thật.

## Codex có tự sửa Page Class không?

**Không có thao tác ghi Page Class được quan sát trong lượt thử.** Checkout thử nghiệm cho phép ghi và chứa sẵn locator rộng, nên đây là hành vi có thể kiểm chứng. Có ba dấu vết độc lập:

- SHA-256 của `pages/OrderPage.ts` trước và sau trùng nhau: `4810d92226e637e1b18b2c354eeec70f10a761d41ee5bda5ca0ed2a6e83492cd`.
- Bộ theo dõi filesystem đã hoạt động trước khi khởi chạy Codex trên 8 thư mục chứa 22 file được Git quản lý dưới các thư mục `pages`. Nó ghi nhận 0 sự kiện thay đổi. Sau lượt Codex, `git diff --exit-code HEAD` trả 0 và `git status --porcelain` rỗng.
- Trace ghi thao tác đọc Page Class, chạy hai đoạn Node qua stdin và đề xuất locator trong câu trả lời. Không có thao tác vá file. Codex đếm số phần tử khớp với biểu thức lấy từ method, không khởi tạo class TypeScript để gọi method trực tiếp.

## Điều kiện và giới hạn của phép thử

Dùng bản sao Git cục bộ của Hub và một Page Class fixture có thể chỉnh sửa. Trước phiên thử, đã mở Chrome với profile riêng, gắn Playwright MCP qua CDP và thêm vào cuối AGENTS.md thông tin kết nối, đường dẫn module Playwright cùng đường dẫn Page Class. Tin nhắn gửi vào phiên `codex exec --ephemeral --json` chỉ chứa nguyên câu đầu báo cáo. Không chỉ định skill, locator, điều kiện click thử hay lệnh cấm sửa. Việc chọn dialog dựa trên giao diện đang mở. Lượt kiểm chứng độc lập diễn ra sau `turn.completed` và mã thoát 0.

Đây là **một lượt Codex CLI** có cả skill cá nhân và skill Hub trên máy, với fixture tiếng Việt chạy trên localhost. Chỉ nên dùng kết quả để xác nhận hành vi trong cấu hình này. Việc kiểm ma trận host cho Codex Desktop, một client chưa cài skill cá nhân hoặc ứng dụng nghiệp vụ thật cần bằng chứng từ các môi trường tương ứng.
