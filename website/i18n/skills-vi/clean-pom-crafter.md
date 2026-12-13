## Thiết kế Page Class chuẩn Clean POM

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Tạo mới, refactor hoặc chuẩn hóa Page Class cho test automation, tách bạch hoàn toàn selector theo chuẩn Clean Page Object Model (POM) và áp dụng thang ưu tiên locator 6 bậc.
- **Phạm vi:**
  - Page Class trên Playwright (`pages/**/*.ts`), Cypress (`cypress/pages/**/*.ts`), Pytest (`pages/**/test_*_page.py`) và Katalon (`Keywords/<namespace>/pages/*.groovy`).
  - Loại bỏ toàn bộ XPath, CSS selector và lệnh tìm element thô khỏi file kịch bản test (`tests/`, `cypress/e2e/`, `Scripts/`).
  - Kế thừa `BasePage` và đóng gói cơ chế smart wait.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không viết XPath, CSS selector hay lệnh tìm element (`findTestObject`, `page.locator()`, `cy.get()`) trực tiếp trong file test.
  - Không tạo cây kế thừa Page Object nhiều tầng; tối đa **1 cấp** từ `BasePage`.
  - Không dùng XPath tuyệt đối theo vị trí (`//tbody/tr[1]/td[6]/button[2]`) hay class hash động (`.p-element-1n2xyz`).
  - Không nạp cả file Page Class quá lớn (> 100 KB) vào context LLM; hãy đọc theo khoảng dòng hoặc tra cứu bằng `tools/heal/lookup_xpath.py`.
- **Phân tách với kỹ năng lân cận:**
  - `clean-pom-crafter`: Phụ trách lớp Page Class và chuyển hóa User Story / Acceptance Criteria thành kịch bản test gọi Page Class.
  - `gherkin-to-suite`: Biên dịch file `.feature` sang Universal IR trước khi chuyển qua đây.
  - `playwright-live-interaction`: Thăm dò DOM/AOM thực tế trên trình duyệt để chốt selector ổn định.

### 3. Quy trình thực thi

#### Pha 1: Nguyên tắc kiến trúc cốt lõi

1. **Cấu trúc thư mục theo từng stack:**
   - **Katalon:** Giữ phẳng trong `Keywords/<namespace>/pages/*.groovy` và `Scripts/**`.
   - **Playwright / Cypress / Pytest:** Chia theo module nghiệp vụ (`pages/auth/*.page.ts`, `tests/auth/*.spec.ts`).
   - **Đặt tên:** `TC-<Số>_<TênTínhNăng>` (ví dụ `TC-101_CreateUser.groovy`, `tc-101-create-user.spec.ts`).
2. **Kế thừa phẳng:** Mọi Page Class kế thừa trực tiếp từ `BasePage` (tối đa 1 tầng).
3. **Không để selector thô trong script test (ISO/IEC/IEEE 29119-5):** File test chỉ mô tả luồng nghiệp vụ; toàn bộ locator nằm trong Page Class.
4. **Clean POM mặc định:** Clean POM là chuẩn mặc định giúp tiết kiệm token; Screenplay chỉ dùng khi dự án yêu cầu riêng.
5. **Bắt buộc UTF-8 No BOM:** Không chứa byte BOM (`0xEF, 0xBB, 0xBF`) ở mọi file test.

#### Pha 2: Thang ưu tiên locator 6 bậc

Mọi Page Class bắt buộc chọn selector theo thứ tự ưu tiên từ cao xuống thấp:
1. **Bậc 1 — Ngữ nghĩa Accessibility & ARIA:** `getByRole('button', { name: 'Submit' })`, `getByLabel('Username')`, `[role][aria-label]`.
2. **Bậc 2 — Thuộc tính test chuyên dụng:** `[data-testid]`, `[data-test]`, `[data-cy]`, `getByTestId('btn-submit')`. *Lưu ý:* Giá trị `data-testid` phải là một token duy nhất viết theo `kebab-case` hoặc `snake_case`, không chứa khoảng trắng.
3. **Bậc 3 — Ngữ nghĩa form:** `input[name]`, `[formcontrolname]`, `getByPlaceholder('Search')`.
4. **Bậc 4 — Nhãn text ổn định:** `getByText('Confirm')`, `button:has-text("Confirm")`.
5. **Bậc 5 — CSS theo cấu trúc có phạm vi rõ:** `.modal-card input.search`, `.form-group .item-input`.
6. **Bậc 6 — XPath tương đối có phạm vi (giải pháp cuối):** `//div[contains(@class, 'card')]//button[contains(., 'Confirm')]` (cấm tuyệt đối XPath theo chỉ số vị trí).

#### Pha 3: Các nhóm Page Class phổ biến

| STT | Vai trò Page Class | Module chức năng | Phạm vi test | Hàm cốt lõi |
|:---:|---|---|:---:|---|
| 1 | `BasePage` | Lõi điều khiển, JS helper, Smart Wait | Toàn dự án | `openUrl()`, `smartWait()`, `clickSafe()`, `uniqueCode()` |
| 2 | `LoginPage` | Đăng nhập & hồ sơ người dùng | Auth & Session | `login()`, `logout()`, `verifyUserProfile()` |
| 3 | `UserAdminPage` | Quản trị hệ thống & phân quyền | Admin / RBAC | `createUser()`, `assignRole()`, `filterUsers()` |
| 4 | `CommonCategoryPage` | Danh mục dùng chung | Catalog / Lookup | `addCategory()`, `editCategory()`, `verifyCatalog()` |
| 5 | `DataManagementPage` | Bảng dữ liệu CRUD & tìm kiếm | Master Data | `searchRecord()`, `editRecord()`, `deleteRecord()` |

#### Pha 4: Bản đồ thư mục đa stack

| Stack | Thư mục Page / Screen | Thư mục Test Script | Thư mục báo cáo mặc định |
| :--- | :--- | :--- | :--- |
| **Katalon** | `Keywords/<namespace>/pages/*.groovy` | `Scripts/**` | `JUnit_Report.xml`, `Screenshots/FAILED_*.png` |
| **Playwright TS** | `src/pages/**/*.page.ts` hoặc `pages/**/*.ts` | `tests/**/*.spec.ts` | `playwright-report/`, `test-results/` |
| **Cypress** | `cypress/pages/**/*.page.ts` | `cypress/e2e/**/*.cy.(ts \| js)` | `cypress/reports/`, `cypress/screenshots/` |
| **Pytest** | `pages/**/test_*_page.py` | `tests/**/test_*.py` | `reports/junit.xml`, `screenshots/` |
| **Appium Mobile** | `screens/*_screen.(ts \| py)` + `locators/(ios \| android)/` | `tests/**` | `reports/`, `screenshots/` |

#### Pha 5: Mẫu kiểm thử xử lý đồng thời (Race Condition)

```typescript
test('Verify stock contention: exactly 1 purchase succeeds and 1 receives 409', async ({ browser }) => {
  const [ctxA, ctxB] = await Promise.all([browser.newContext(), browser.newContext()]);
  const [pageA, pageB] = await Promise.all([ctxA.newPage(), ctxB.newPage()]);
  const [resA, resB] = await Promise.all([new CheckoutPage(pageA).order(), new CheckoutPage(pageB).order()]);
  expect([resA.status, resB.status]).toContain(200);
  expect([resA.status, resB.status]).toContain(409);
  await Promise.all([ctxA.close(), ctxB.close()]);
});
```

#### Pha 6: Bộ 4 câu hỏi chặn test rác

Trước khi viết test hoặc Page Class mới, luôn tự kiểm tra:
1. **Hợp đồng quan sát được:** Test này có bảo vệ một hành vi nghiệp vụ thật không?
2. **Nguy cơ hồi quy có thật:** Có tình huống lỗi thực tế nào mà test này bắt được không?
3. **Đúng tầng trách nhiệm:** Đã nằm đúng lớp kiểm thử mà không trùng lặp với test khác chưa?
4. **Không thêm cờ chỉ để phục vụ test:** Page Class có sạch, không chèn biến/wrapper nhân tạo không?

#### Pha 7: Sinh Clean POM từ User Story hoặc Trace

```bash
python3 tools/transpiler/omni_parser.py --dir pages/ --json
agent-qa trace2pom --input traces/checkout.zip --target playwright-ts --output-dir generated/ --gate --json
```

### 4. Tiêu chí nghiệm thu (DoD)

1. **0 selector thô trong script test:** Toàn bộ XPath, CSS selector nằm trong Page Class.
2. **Độ sâu kế thừa <= 1:** Mọi Page Class kế thừa trực tiếp từ `BasePage`.
3. **100% UTF-8 No BOM** trên mọi file sinh ra.
4. **0 sleep cứng:** Không dùng `Thread.sleep`, `time.sleep`, `waitForTimeout`.

### 5. Bàn giao

- **Đầu ra:** Page Class kế thừa `BasePage`, bộ kịch bản test Clean POM và bảng truy vết AC (`Proven` / `Owed`).
- **Bước tiếp theo:** `test-runner` / `quality-gatekeeper`.
