## Quản lý phiên đăng nhập & cookie

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Quản lý phiên đăng nhập trình duyệt, `storageState`, JWT token và trạng thái nhiều vai trò (multi-role). Dùng khi cần tái sử dụng phiên đăng nhập, cookie hoặc storage state giữa các test case.
- **Phạm vi:** Các quy trình thuộc nhóm `01-web-automation` liên quan tới `auth-session-and-cookie-manager`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không lưu mật khẩu dạng plaintext hoặc token nhạy cảm trong các file được theo dõi bởi Git.
  - Không lặp lại toàn bộ thao tác đăng nhập qua form UI ở mọi test; hãy dùng file phiên đã lưu (`session.json` / `storageState.json`).
  - Không bỏ qua bước kiểm tra hạn dùng token; luôn xác minh phiên còn hạn trước khi chạy bộ test.
- **Phân tách với kỹ năng lân cận:**
  - `clean-pom-crafter` phụ trách các Page Class; kỹ năng này chỉ quản lý lưu trữ phiên, cookie xác thực và cache trạng thái đăng nhập.

### 3. Quy trình thực thi

> **Mục tiêu:** Loại bỏ thao tác điền form đăng nhập lặp đi lặp lại gây chậm bộ test bằng cách lưu, tự động làm mới và nạp trực tiếp storage state, cookie và JWT bearer token vào context trình duyệt.

#### Nguyên tắc cốt lõi

1. **Đăng nhập 0 giây (Zero-Second Auth):**
   - Chỉ đăng nhập qua UI đúng 1 lần trong bước setup để tạo file `session.json` / `storageState.json`.
   - Mọi test case chạy sau chỉ cần nạp sẵn file này khi khởi tạo browser context.
2. **Cô lập ngữ cảnh theo vai trò (Multi-Role Isolation):**
   - Tách riêng file phiên cho từng quyền (ví dụ: `admin_state.json`, `reviewer_state.json`, `viewer_state.json`).
3. **Kiểm tra hạn & tự động refresh:**
   - Kiểm tra mốc hết hạn `exp` trong payload JWT; tự động gọi API refresh khi token sắp hết hạn.
4. **An toàn thông tin đăng nhập:**
   - **Không in token ra log:** Không ghi JWT thô, session cookie hay mật khẩu vào log test, trace hoặc bộ nhớ tạm. Chỉ lưu metadata không nhạy cảm như mã băm SHA-256, thời điểm hết hạn và tên vai trò.
   - **Vòng đời phiên & dọn dẹp bắt buộc:**
     1. *Khởi tạo:* Đăng nhập 1 lần cho mỗi vai trò trong fixture setup và lưu vào `.auth/<runId>/<role>.json` (dùng UUID riêng cho mỗi lượt chạy).
     2. *Kiểm tra trước khi chạy:* Kiểm tra hạn phiên và refresh tự động nếu sắp hết hạn.
     3. *Dọn dẹp sau khi chạy (Teardown):* Thu hồi phiên qua API của provider nếu có hỗ trợ, sau đó luôn xóa thư mục `.auth/<runId>/` ngay cả khi setup hoặc test bị lỗi.
   - **Chặn commit lên Git:** Luôn thêm `.auth/` và `*storageState*.json` vào `.gitignore`.

#### Các mẫu triển khai chuẩn trên Playwright

##### Mẫu A: Tạo và lưu Storage State
```typescript
// auth-path.ts (dùng chung cho setup, test và teardown)
import path from 'node:path';

export function authRunDirectory() {
  const runId = process.env.AUTH_RUN_ID;
  if (!runId || !/^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(runId)) {
    throw new Error('AUTH_RUN_ID must be the UUID allocated by the launcher');
  }
  return path.resolve('.auth', runId);
}

export function authStatePath(role: 'admin' | 'staff' | 'manager') {
  return path.join(authRunDirectory(), role + '.json');
}

// auth.setup.ts
import { test as setup } from '@playwright/test';
import { authStatePath } from './auth-path';

const adminFile = authStatePath('admin');

setup('authenticate as admin', async ({ page }) => {
  await page.goto('/login');
  await page.fill('#username', process.env.ADMIN_USER!);
  await page.fill('#password', process.env.ADMIN_PASS!);
  await page.click('button[type="submit"]');
  await page.waitForURL('**/dashboard');

  await page.context().storageState({ path: adminFile });
});
```

##### Mẫu B: Nạp phiên trực tiếp (không phải mở form đăng nhập)
```typescript
import { test } from '@playwright/test';
import { authStatePath } from './auth-path';

test.use({ storageState: authStatePath('admin') });

test('access protected admin table directly', async ({ page }) => {
  await page.goto('/admin/users'); // Mở thẳng ở trạng thái đã đăng nhập
  // Tiếp tục thao tác nghiệp vụ ngay lập tức
});
```

##### Mẫu C: Test hai vai trò song song (Maker vs Checker)
```typescript
import { authStatePath } from './auth-path';

test('dual-role transaction approval', async ({ browser }) => {
  // Context 1: Nhân viên tạo đề xuất
  const staffContext = await browser.newContext({ storageState: authStatePath('staff') });
  const staffPage = await staffContext.newPage();
  await staffPage.goto('/proposals/new');

  // Context 2: Quản lý duyệt đề xuất
  const managerContext = await browser.newContext({ storageState: authStatePath('manager') });
  const managerPage = await managerContext.newPage();
  await managerPage.goto('/proposals/pending');
});
```

##### Mẫu D: Tự động thu hồi và xóa phiên trong Teardown
```typescript
import { test as teardown } from '@playwright/test';
import { rm } from 'node:fs/promises';
import { authRunDirectory } from './auth-path';
import { revokeRunSessions } from './provider-fixture';

teardown('revoke and purge this run’s sessions', async () => {
  const directory = authRunDirectory();
  try {
    await revokeRunSessions(directory);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});
```

#### Kiểm chứng cô lập nhiều phiên song song

Chạy song song lượt A và B trên cùng checkout với 2 `AUTH_RUN_ID` tách biệt. Cho lượt A fail sau khi đăng nhập, xác nhận file phiên của A đã bị xóa sạch nhưng request dùng phiên đã lưu của B vẫn hoạt động bình thường.

Lưu trạng thái phiên theo vai trò bằng `python -m tools.core.session_vault save --role qa --file state.json`, và kiểm tra hạn bằng `python -m tools.core.session_vault check --role qa` trước khi tái sử dụng.

### 4. Tiêu chí nghiệm thu (DoD)

1. File `session.json` / `storageState` được lưu thành công và có hạn dùng hợp lệ.
2. Cookie xác thực tuân thủ tiêu chuẩn bảo mật (`HttpOnly`, `SameSite`).
3. Không có mật khẩu hoặc token plaintext nào bị commit trong script test.

### 5. Bàn giao

- **Đầu ra:** File trạng thái phiên, auth fixture tái sử dụng được và helper kiểm tra cookie.
- **Bước tiếp theo:** `pom-crafter` / `test-runner`.
