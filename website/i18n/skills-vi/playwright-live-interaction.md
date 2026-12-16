## Thăm dò DOM/AOM & debug nhanh trên Playwright

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Soi trực tiếp cây DOM / Accessibility (AOM) trên trang web đang chạy, kiểm chứng độ duy nhất của selector, debug ngay tại màn hình đang lỗi mà không phải chạy lại test từ đầu.
- **Phạm vi:** Phiên Playwright qua MCP (`browser_run_code_unsafe`, `browser_click`, `browser_snapshot`) trên các ứng dụng web động (Angular, PrimeNG, React, Vue).

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không tắt mở lại trình duyệt chạy lại từ bước 1 khi bước $N$ bị lỗi; hãy giữ nguyên màn hình hiện tại để soi lỗi ngay tại chỗ.
  - Không đưa selector chưa kiểm chứng hoặc XPath vị trí dễ vỡ vào Page Class.
  - Không khẳng định cảm tính kiểu "luôn chạy dưới 200ms"; luôn đo và kiểm chứng thực tế trên DOM đang mở.
- **Phân tách với kỹ năng lân cận:**
  - `clean-pom-crafter`: Đóng gói selector đã chốt vào Page Class lâu dài.
  - `e2e-testing-patterns`: Quản lý cấu trúc suite và vòng đời server ứng dụng.
  - `playwright-live-interaction`: Chuyên soi DOM/AOM trực tiếp và debug vòng lặp nhanh trên trình duyệt.

### 3. Quy trình thực thi

#### Pha 1: Vòng lặp khám phá & kiểm chứng nhanh

1. **Khám phá ứng viên (Discovery):** Dùng `locator.ariaSnapshot()` hoặc soi DOM để tìm các phần tử ứng viên (`count() > 0` chỉ chứng tỏ phần tử có tồn tại, **chưa đủ** để chấp nhận làm locator).
2. **Chốt locator nghiêm ngặt (`count() === 1`) & kiểm tra kết quả sau thao tác:** Khoanh vùng vào container có ngữ nghĩa (`dialog`, `region`, `form`), yêu cầu `await expect(target).toHaveCount(1)` rồi mới chốt vào Page Class, sau đó kiểm chứng thay đổi trạng thái thật sau khi click.

```typescript
// Tình huống: trang có 2 nút "Save" (trên toolbar và trong modal)
const allSaveButtons = page.getByRole('button', { name: 'Save' });
const candidateCount = await allSaveButtons.count(); // Trả về 2 (bị trùng -> loại)
expect(candidateCount).toBeGreaterThan(1);

// Khoanh vùng vào đúng dialog đang mở và bắt buộc khớp duy nhất 1 phần tử
const dialog = page.getByRole('dialog', { name: 'Edit Record' });
const dialogSaveButton = dialog.getByRole('button', { name: 'Save' });
await expect(dialogSaveButton).toHaveCount(1);

// Bấm và kiểm chứng trạng thái sau khi lưu
await dialogSaveButton.click();
await expect(dialog).toBeHidden();
await expect(page.getByRole('status')).toContainText('Saved');
```

3. **Debug tại chỗ (In-Place Debugging):** Khi bước $N$ lỗi, giữ nguyên phiên trình duyệt tại màn hình đó và dùng `page.evaluate()` để soi xem nút bị disabled hay bị overlay/modal che khuất.

#### Pha 2: Bảng quy đổi thao tác (Playwright Live ↔ Clean POM)

| Thao tác UI | Playwright Live (MCP) | Clean POM Groovy / Java | Clean POM TypeScript |
|---|---|---|---|
| **Nhập ô input** | `await page.locator(sel).fill(val);` | `WebElement el = findElement(By.cssSelector(sel)); jsSetInput(el, val);` | `await this.inputField.fill(val);` |
| **Click an toàn** | `await page.locator(sel).click();` | `WebElement el = findElement(By.cssSelector(sel)); clickElement(el);` | `await this.submitButton.click();` |
| **Chọn Dropdown** | `await page.locator('p-dropdown').click(); await page.locator('.p-dropdown-item:has-text("X")').click();` | `selectDropdownByText(dropdownEl, "X")` | `await this.dropdown.selectOption("X");` |
| **Chọn ngày** | `await page.locator('p-calendar input').fill('2026-10-25');` | `jsSetInput(calendarInput, "25/10/2026")` | `await this.datePicker.fill("2026-10-25");` |
| **Bắt thông báo Toast** | `await page.waitForSelector('.toast-success')` | `verifyToastMessage("Success")` | `await expect(this.toast).toBeVisible();` |

#### Pha 3: Chu trình Quan sát → Thao tác → Trích xuất (Observe → Act → Extract)

1. **Quan sát trước khi bấm:** Chụp snapshot AOM gọn (`window.__qa.ariaSnapshot()`) và chỉ chọn phần tử dựa trên bằng chứng thực tế.
2. **Thao tác dứt khoát từng bước:** Click, điền form hoặc gõ phím (có thể gộp thao tác theo lô qua `window.__qa.batch()` trong `tools/browser_helpers.js`).
3. **Trích xuất để assert:** Đọc lại trạng thái thực tế từ trang và kiểm chứng giá trị trả về.

#### Bổ sung chuẩn 2026 (Playwright 1.6x, ARIA Snapshots & Clock API)
- **ARIA Snapshots (`toMatchAriaSnapshot`):** Ưu tiên assertion trên cây trợ năng YAML ngữ nghĩa thay vì snapshot DOM/CSS dễ vỡ để kiểm tra đồng thời role, tên và trạng thái trợ năng.
- **Clock API tất định (`page.clock`):** Dùng `page.clock.install()` / `tick()` / `fastForward()` khi dò bộ đếm ngược, khoảng debounce hoặc hết hạn phiên thay vì chờ theo thời gian thực.
- **Thanh tra phiên Agent & tự động hóa hộp thoại tệp:** Tận dụng `@playwright/mcp`, lớp phủ `page.screencast()` và chuẩn W3C WebDriver BiDi `browser.setFileDialogBehavior` để tự động hóa hộp thoại tải lên/tải xuống gốc một cách tất định.

### 4. Tiêu chí nghiệm thu (DoD)

1. **Selector duy nhất:** Mọi locator chốt vào Page Class đều khớp đúng `1` phần tử trên DOM/AOM.
2. **Phản hồi nhanh:** Thao tác phần tử hoàn tất dưới 1 giây ở tải bình thường.
3. **Kích hoạt đúng sự kiện form:** Nhập liệu kích hoạt đủ cơ chế validate của framework (không bypass).
4. **Chuẩn UTF-8 No BOM** trên mọi fixture sinh ra.

### 5. Bàn giao

- **Đầu ra:** Bản đồ selector đã kiểm chứng, snapshot AOM và ghi chú debug tại chỗ.
- **Bước tiếp theo:** `pom-crafter` / `failure-analyst`.
