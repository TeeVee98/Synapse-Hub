## Sinh dữ liệu test tổng hợp & fuzz biên

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Sinh dữ liệu test giả lập theo giá trị biên kèm timestamp/UUID duy nhất để tránh đụng khóa DB khi chạy song song, gồm cả dữ liệu Việt Nam (số điện thoại, CCCD 12 số, tiền VND) và các vector fuzz biên (Unicode, emoji, BiDi, chuỗi dài).
- **Phạm vi:** Các quy trình thuộc nhóm `07-data-and-state` liên quan tới `synthetic-test-data-generator`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Tuyệt đối không copy dữ liệu khách hàng thật (PII) hay mật khẩu production vào fixture test.
  - Không dùng dữ liệu cứng lặp đi lặp lại làm che giấu lỗi giá trị biên và gây đụng khóa DB.
  - Không quên đăng ký ID vừa sinh vào hàng đợi teardown để dọn sạch sau test.
- **Phân tách với kỹ năng lân cận:** `db-state-verifier-and-seeder` lo nạp/xóa/assert DB; `localization-and-i18n-qa` lo kiểm tra hiển thị theo locale; kỹ năng này chuyên sinh bộ dữ liệu đầu vào động và fuzz biên.

### 3. Quy trình thực thi

#### Nguyên tắc cốt lõi
1. **Tiền tố duy nhất theo thời gian chạy:** Mọi mã/tên thực thể đều gắn tiền tố nhận diện (`AUTO_`, `PERF_AUTO_`, `AUTO_RACE_`) kèm timestamp/random để chạy song song không xung đột.
2. **Phủ đủ giá trị biên:** Rỗng / chỉ khoảng trắng, `Min-1 / Min / Max / Max+1` (`255`, `1024`, `10000` ký tự), tiếng Việt có dấu, ký tự đặc biệt, emoji 4-byte, BiDi/Zero-Width và số âm / `0` / `Number.MAX_SAFE_INTEGER`.
3. **Dữ liệu chuẩn Việt Nam:** Đầu số viễn thông (`03x`, `05x`, `07x`, `08x`, `09x`), CCCD 12 chữ số và định dạng VND (`100.000 ₫`).

#### Các mẫu Factory sinh dữ liệu

```typescript
export class TestDataFactory {
  static uniqueName(prefix: string = 'AUTO'): string {
    const timestamp = Date.now().toString(36).toUpperCase();
    const randomSuffix = Math.random().toString(36).substring(2, 6).toUpperCase();
    return `${prefix}_${timestamp}_${randomSuffix}`;
  }

  static validEmail(prefix: string = 'tester'): string {
    return `${prefix}.${Date.now()}@example-testing.com`;
  }
}

export class VietnamDataFactory {
  static validPhone(): string {
    const prefixes = ['032', '038', '039', '056', '070', '079', '081', '085', '090', '091', '098'];
    const prefix = prefixes[Math.floor(Math.random() * prefixes.length)];
    const suffix = Math.floor(1000000 + Math.random() * 9000000).toString().substring(0, 7);
    return `${prefix}${suffix}`;
  }

  static validCCCD(): string {
    const randomSeq = Math.floor(100000 + Math.random() * 900000).toString();
    return `001098${randomSeq}`;
  }

  static formattedVND(amount: number): string {
    return new Intl.NumberFormat('vi-VN', { style: 'currency', currency: 'VND' }).format(amount);
  }
}
```

#### Bộ payload fuzz kiểm tra sanitize đầu vào (`tools/api/fuzz_payloads.py`)
```bash
python tools/api/fuzz_payloads.py --field username --type string
python tools/api/fuzz_payloads.py --category sqli --json
```
- **SQLi / XSS kiểm tra sanitize:** Ứng dụng phải trả HTTP `400` hoặc thoát ký tự an toàn, tuyệt đối không bắn `500 SQLException`.
- **BiDi / Zero-Width (`\u202E`, `\u200B`, `\uFEFF`) & Emoji ZWJ (`👨‍👩‍👧‍👦`, `🏳️‍🌈`):** Đảm bảo cột `utf8mb4` lưu trọn vẹn không cắt cụt hay lỗi mã hóa.
- **Buffer dài (`"A".repeat(10000)`):** API phải từ chối bằng `400/413 Payload Too Large` và ô input phải chặn theo `maxlength`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Bộ dữ liệu phủ đủ edge case (Unicode, độ dài biên, ký tự đặc biệt).
2. Mọi mã thực thể dùng tiền tố động kèm timestamp (`BasePage.uniqueCode()`).
3. 0 dữ liệu PII thật hay mật khẩu production trong tập dữ liệu test.

### 5. Bàn giao

- **Đầu ra:** Data factory, bộ payload fuzz và file fixture JSON/CSV có tiền tố `AUTO_`.
- **Bước tiếp theo:** `pom-crafter` / `api-engineer`.
