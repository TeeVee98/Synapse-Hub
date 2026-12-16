## Phát hiện test flaky & quản lý cách ly (Quarantine)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Phát hiện các test lúc pass lúc fail dù không đổi code, tính điểm độ bất ổn qua nhiều lượt chạy (`N >= 5`), gắn thẻ cách ly `@quarantine` để không chặn PR và theo dõi điều kiện đưa test trở lại suite chính.
- **Phạm vi:** Các bộ test chập chờn cần ổn định hóa pipeline CI/CD.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không bỏ mặc hoặc tắt vĩnh viễn test flaky; mọi test cách ly phải có lịch chạy phòng lab ban đêm và kế hoạch sửa dứt điểm.
  - Không nhét `Thread.sleep` / `time.sleep` để chữa cháy tạm thời cho test flaky.
  - Không kết luận test ổn định chỉ sau 1–2 lần chạy lại may mắn.
- **Phân tách với kỹ năng lân cận:** `failure-autopsy-and-healing` xử lý lỗi fail xác định của 1 lượt chạy; `systematic-debugging` điều tra nguyên nhân gốc; kỹ năng này quản lý đo đếm nhiều lượt chạy, phân tầng độ flaky và vòng đời cách ly.

### 3. Quy trình thực thi

#### Công thức tính điểm & bảng phân loại đầy đủ (`N >= 5`)

- **Tỷ lệ pass:** `P = (Số lần Pass / N) × 100%`
- **Số lần đảo trạng thái (`T`):** Số lần chuyển giữa `Pass ↔ Fail` liên tiếp (`Flip Rate = T / (N - 1) × 100%`).

| Mức sức khỏe | Mẫu (`N`) | Tỷ lệ pass (`P`) | Đảo trạng thái (`T`) | Hành động bắt buộc | Ảnh hưởng CI |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`INSUFFICIENT_DATA`** | `N < 5` | Bất kỳ | Bất kỳ | Chạy đủ tối thiểu 5 lượt trước khi kết luận | Chưa gắn cờ |
| **`HEALTHY`** | `N >= 5` | `100%` | `0` | Giữ trong bộ regression chính | Chặn PR khi có bug thật |
| **`MILD_FLAKE`** | `N >= 5` | `80% <= P < 100%` | `>= 1` | Ghi cảnh báo, theo dõi 24 giờ | Vẫn giữ trong suite kèm watchpoint |
| **`REGRESSION_OR_FLAKY_INVESTIGATE`** | `N >= 5` | `0% < P < 80%` | `1` | Đổi trạng thái 1 lần (ví dụ `PPPFF` hoặc `FFPPP`) — điều tra ngay bằng `systematic-debugging` xem là bug hồi quy mới hay môi trường vừa hồi phục | Giữ trạng thái chờ điều tra |
| **`SEVERE_FLAKE`** | `N >= 5` | `0% < P < 80%` | `>= 2` | **Gắn `@quarantine` ngay lập tức** | Tách khỏi cổng chặn merge PR |
| **`DEAD`** | `N >= 5` | `0%` | `0` | Mở bug lỗi xác định cho AUT hoặc test | Fail xác định bình thường |

#### Gắn thẻ `@quarantine` & tách luồng chạy CI

```typescript
test('TC-104: Submit monthly reconciliation report @quarantine', async ({ reconciliationPage }) => {
  await reconciliationPage.openAndVerifyReconciliationPanel();
});
```

```bash
# 1. Cổng chặn PR chính: chỉ chạy các test ổn định
npx playwright test --grep-invert "@quarantine"

# 2. Phòng lab chạy đêm: chạy các test đang cách ly để thu log và sửa
npx playwright test --grep "@quarantine" --reporter=json

# 3. Quét & đo độ flaky tự động bằng Synapse CLI
synapse flaky --repeat 5 --cmd "npm test -- tests/e2e/TC-104.spec.ts"
synapse flaky --reports "reports/**/junit*.xml"
```

#### Sửa tận gốc các nguyên nhân gây flaky hay gặp

| Nguyên nhân gốc | Cách làm sai (tránh) | Cách sửa chuẩn |
| :--- | :--- | :--- |
| **Race Condition** | `Thread.sleep(3000)` / chờ mù | Dùng smart wait (`domcontentloaded` + `expect(locator).toBeVisible()`) |
| **Trùng dữ liệu DB** | Dùng cứng mã `"ORDER_001"` | Dùng mã động `BasePage.uniqueCode("AUTO_")` kèm teardown |
| **Hiệu ứng Animation che nút** | Click thẳng khi backdrop đang mờ dần | Chờ overlay ẩn hoàn toàn hoặc dùng `clickSafe()` |
| **DOM re-render sau gọi API** | Click ngay khi API chưa trả xong | Chờ đúng response API và đóng gói retry gọn trong Page Class |

Có thể ghi nhận xu hướng theo thời gian bằng `tools/report/trend_analytics.py` trước khi đổi trạng thái cách ly.

#### Chuẩn 2026 phát hiện & cô lập Flaky Test
- **Phát hiện rò rỉ trạng thái (`--shuffle`):** Chạy các test trong diện cách ly theo thứ tự ngẫu nhiên (`--shuffle`) để tách biệt lỗi ô nhiễm dữ liệu phụ thuộc thứ tự với race condition theo thời gian.
- **Chiến lược retry trì hoãn & phân mức chi tiết (Playwright v1.66.0):** Ưu tiên retry trì hoãn (`retryStrategy: 'deferred'`) kèm kiểm soát chi tiết `testConfig.retries` / `testProject.retries` và bộ lọc mẫu lỗi để tách sạch lỗi hạ tầng thoáng qua khỏi lỗi assertion tất định.
- **Đồng hồ ảo tất định:** Thay thế chờ đếm ngược/hết hạn theo thời gian thực bằng đồng hồ ảo `page.clock` (`install`/`fastForward`) để loại bỏ lỗi lệch đồng hồ.

### 4. Tiêu chí nghiệm thu (DoD — Điều kiện ra khỏi Quarantine)

1. Test sau khi sửa phải chạy headless **10 lần liên tiếp đạt 10/10 PASS**.
2. Tuân thủ UTF-8 No BOM, Clean POM phẳng, không XPath cứng, không sleep tĩnh.
3. Cập nhật `reports/quarantine_board.json` sang trạng thái `GRADUATED`.

### 5. Bàn giao

- **Đầu ra:** File test đã gắn/gỡ `@quarantine`, log đo độ flaky JSON và cập nhật bảng `reports/quarantine_board.json`.
- **Bước tiếp theo:** `failure-analyst` / `quality-gatekeeper`.
