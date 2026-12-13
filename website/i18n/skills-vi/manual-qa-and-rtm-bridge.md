## Thực thi Manual QA, truy vết RTM & chốt Go/No-Go

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Chạy chu kỳ kiểm thử thủ công (ISO/IEC/IEEE 29119-2/3), viết bug report chuẩn 6 trường, chấm điểm chọn case đưa lên automation (ISTQB CTAL-TAE v2.0), gắn thẻ truy vết RTM khi chuyển sang script và lập báo cáo chốt release Go/No-Go.
- **Phạm vi:** Các quy trình thực thi Manual QA, quản lý lỗi và cầu nối chuyển sang Automation trên mọi tech stack.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không log bug thiếu `REQ_ID/TC_ID`, thiếu kết quả mong đợi vs thực tế hoặc thiếu bước tái hiện rõ ràng.
  - Không chọn đưa lên automation các case đang chập chờn, đổi UI liên tục hoặc chưa cô lập được dữ liệu test.
  - Không duyệt Go-Live nếu còn bất kỳ case `P0` nào fail hoặc còn bug `Blocker` / `Critical` chưa đóng.
- **Phân tách với kỹ năng lân cận:** `rbt-manual-testing` phụ trách thiết kế ma trận test case theo rủi ro (12/13 cột); `manual-qa-and-rtm-bridge` phụ trách giai đoạn chạy test, log bug, chấm điểm automation và báo cáo chốt release.

### 3. Quy trình thực thi

#### 1. Chuẩn viết Bug Report (ISO/IEC/IEEE 29119-2/3)

Mỗi lỗi log lên hệ thống bắt buộc có đủ 6 thông tin:
- `Bug_ID` & `REQ_ID / TC_ID`: Gắn ngược về yêu cầu và test case phát hiện lỗi.
- `Severity` (`Blocker` / `Critical` / `Major` / `Minor`) & `Priority` (`P0`–`P3`).
- `Environment`: Bản build / Commit SHA, OS / trình duyệt / thiết bị, tài khoản test đã che mật khẩu.
- `Steps to Reproduce`: Các bước tối giản, tái hiện chắc chắn 100%.
- `Expected vs Actual Result`: Đối chiếu trực tiếp với Acceptance Criteria.
- `Evidence`: Ảnh chụp / video + console log / HAR / request-response (đã che PII và JWT).

#### 2. Chọn bộ Regression & nghiệm thu UAT
- Khi có thay đổi code, tối thiểu phải chạy: (1) Bộ Smoke P0 toàn hệ thống + (2) Toàn bộ case thuộc module vừa sửa + (3) Các luồng phụ thuộc trọng yếu (Auth, Thanh toán, DB).
- Khi cùng 1 `TC-045` chạy trên nhiều môi trường (ví dụ pass ở Chromium nhưng fail ở Firefox kèm `BUG-317`), ghi nhận 2 lượt chạy, 1 TC duy nhất, 1 REQ và yêu cầu pass đủ mọi môi trường bắt buộc mới được sign-off.

#### 3. Cầu nối Manual → Automation (ISTQB CTAL-TAE v2.0)

Chỉ gắn cờ `Auto_Ready = YES` cho các test case thỏa **>= 3/4** tiêu chí:
1. **Rủi ro & tần suất:** Thuộc luồng P0/P1 hoặc phải chạy lại ở mọi đợt Regression.
2. **Độ ổn định:** Giao diện/API đã ổn định, không sắp đại tu trong sprint.
3. **Xác định (Deterministic):** Tạo được dữ liệu test cô lập và assert rõ ràng bằng máy.
4. **Hiệu quả ROI:** Chi phí viết & bảo trì thấp hơn công chạy tay lặp đi lặp lại.

Khi chuyển sang code automation, luôn giữ nguyên thẻ `REQ_ID` và `TC_ID`:

```typescript
// Playwright gắn thẻ truy vết RTM
test('[REQ-102][TC-045] Verify checkout calculation with discount', {
  tag: ['@P0', '@REQ-102', '@TC-045'],
}, async ({ checkoutPage }) => {
  await checkoutPage.applyCoupon('DISCOUNT10');
  await checkoutPage.assertTotalWithDiscount();
});
```

```python
# Pytest gắn marker truy vết RTM
@pytest.mark.p0
@pytest.mark.req("REQ-102")
@pytest.mark.tc("TC-045")
def test_checkout_discount_calculation(checkout_client):
    res = checkout_client.apply_coupon("DISCOUNT10")
    assert res.total_discounted == 90.0
```

#### Lệnh CLI hỗ trợ báo cáo bug, đồng bộ ALM & chuyển sang Playwright

```bash
# 1. Tạo bug report định dạng Jira/Markdown từ log lỗi
python tools/report/bug_reporter.py --test-id TC-045 --title "Checkout discount mismatch" --error "AssertionError: expected 90.0" --format jira

# 2. Đẩy bug hoặc đồng bộ kết quả JUnit XML lên Jira/Xray/TestRail (dùng --dry-run khi chạy thử)
python tools/alm/alm_bridge.py push-bug --summary "Checkout discount mismatch" --trace "AssertionError: expected 90.0" --dry-run
python tools/alm/alm_bridge.py sync-exec --report reports/junit.xml --platform xray --dry-run

# 3. Chuyển file Manual TC Markdown sang Playwright Clean POM
python tools/design/testcase_transpiler.py path/to/manual_tcs.md --out tests/generated/
```

#### 4. Cổng chốt Release (Go / No-Go) & Báo cáo kết thúc (Exit Report)

Chỉ chốt **GO** khi đồng thời đạt cả 3 điều kiện:
- **100% test case P0 pass** (gộp cả Manual và Automation).
- **0 lỗi Blocker / Critical đang mở**.
- **0 vi phạm Quality Gate** (bảo mật, SLA hiệu năng, linter chặn 0-assert).

Báo cáo kết thúc đợt test (ISO 29119-3) cần có đủ 4 phần:
1. **Bảng tổng hợp thực thi:** Tổng TC, Passed, Failed, Blocked, Skipped, Untested, Execution Rate và Pass Rate.
2. **Bảng phân loại lỗi theo mức độ:** Đếm số lượng Open / Fixed / Deferred cho P0–P3.
3. **Chỉ số chất lượng & rủi ro tồn đọng:** DRE (`>= 90%`), Defect Leakage (`<= 5%`) và phương án xử lý rủi ro còn mở.
4. **Bảng xác nhận ký duyệt:** QA Lead, Dev Lead và PO/PM chọn `GO` hoặc `NO-GO`.

#### 5. Phiếu phiên Exploratory Testing (SBTM Charter)
- Mỗi phiên exploratory dài **60–90 phút** (chuẩn 75 phút), ghi rõ `Charter ID`, mục tiêu khám phá, môi trường build, phân bổ thời gian (**Setup 10–15% | Chạy test 65–75% | Điều tra & log bug 15–20%**) và biên bản debrief sau phiên.

> **Chế độ Client (`SYNAPSE_MODE=client`):** Dùng `agent-qa verify` / `npx @teevee98/synapse-hub` thay vì gọi trực tiếp `./tools/alm/alm_bridge.py`.

### 4. Tiêu chí nghiệm thu (DoD)

1. 100% bug report đủ 6 trường chuẩn ISO 29119-3.
2. Danh sách ứng viên automation chấm đủ 4 tiêu chí CTAL-TAE (đạt >= 3/4).
3. Script sinh ra giữ đầy đủ thẻ `REQ_ID` và `TC_ID`.
4. Báo cáo chốt release có đủ bảng thực thi, phân loại lỗi, DRE/Leakage, rủi ro tồn đọng và khung ký duyệt.

### 5. Bàn giao

- **Đầu ra:** Bug report Markdown/Jira, ma trận RTM Excel, bảng chấm điểm automation và Exit Report.
- **Bước tiếp theo:** `pom-crafter` / `quality-gatekeeper`.
