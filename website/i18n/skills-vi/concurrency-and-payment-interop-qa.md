## Kiểm thử đồng thời, Idempotency & cổng thanh toán ISO 8583

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Kiểm thử giao dịch tài chính, trừ ví, tranh chấp tồn kho, khóa `Idempotency-Key`, lỗi bấm gửi trùng (double-submit race condition), chống replay webhook bằng HMAC và tương thích cổng thanh toán chuẩn ISO 8583.
- **Phạm vi:** Nhóm `03-api-and-contracts` đảm bảo tính đúng đắn nguyên tử của sổ cái (ledger) dưới tải đồng thời.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không bắn bài test race condition vào cổng thanh toán production thật; chỉ chạy trên sandbox nội bộ hoặc `tools/contrib/payment_interop_simulator.py`.
  - Không dùng vòng lặp tuần tự rồi gọi đó là test đồng thời; bắt buộc dùng `threading.Barrier`, `asyncio.gather`, `ThreadPoolExecutor` hoặc `Promise.all` để nhả toàn bộ worker cùng 1 thời điểm.
  - Không lưu số thẻ PAN, CVV hay khóa bí mật HMAC thật vào fixture test.
- **Phân tách với kỹ năng lân cận:** `api-spec-to-e2e-matrix` phủ ma trận OpenAPI; `backend-load-and-stress-patterns` đo thông lượng/SLA; kỹ năng này chuyên kiểm tra tính nguyên tử của giao dịch và sổ cái khi xảy ra xung đột đồng thời.

### 3. Quy trình thực thi

#### 5 nhóm rủi ro bắt buộc phải kiểm tra

| Nhóm kiểm thử | Kịch bản tấn công / lỗi đồng thời | Điều kiện đạt bắt buộc | Lỗi bắt được |
|---|---|---|---|
| **1. Double-Submit Race (`<300ms`)** | Bắn đồng thời `N=5` lệnh `POST /payments` dùng cùng `Idempotency-Key` | Trừ tiền tối đa **1 lần**; mọi caller nhận cùng kết quả `200`/`201` đã cache hoặc `409`; 0 bản ghi trùng | Trừ tiền 2 lần |
| **2. Đổi payload với cùng `Idempotency-Key`** | Gửi lại đúng `Idempotency-Key` cũ nhưng sửa `amount` hoặc `currency` | Từ chối chắc chắn (`422` hoặc `409`) nhờ so khớp SHA-256 payload | Tráo số tiền âm thầm |
| **3. Tranh chấp sản phẩm cuối / số dư ví** | Cho `N=10` user cùng mua `stock=1` hoặc trừ `$80` từ ví `$100` | Đúng **1** request thắng (`200`), **N-1** bị chặn (`409`); sau chạy `stock >= 0` và `balance >= 0` | Bán vượt tồn kho / âm ví |
| **4. Webhook Replay & sai thứ tự** | Gửi lại webhook quá hạn `>300s`, sai chữ ký HMAC, trùng `event_id` hoặc sự kiện `settled` đến trước `authorized` | Từ chối chữ ký sai/hết hạn (`401`/`403`) bằng so sánh constant-time; trùng `event_id` trả `200` no-op; trạng thái không thụt lùi | Cộng tiền trùng / loạn trạng thái |
| **5. ISO 8583 & hoàn tiền từng phần** | Mã hóa/giải mã MTI `0100`/`0200`/`0400` reversal, hoàn tiền 1 phần | Sổ cái cân bằng `SUM(debits) == SUM(credits)`; tổng hoàn không vượt quá số tiền đã thu | Lệch sổ cái |

#### Mẫu code dùng Barrier đồng bộ chính xác từng mili-giây

```python
from concurrent.futures import ThreadPoolExecutor
import threading

def assert_no_oversell_under_barrier(checkout_fn, workers: int = 8) -> None:
    """Nhả N worker cùng 1 thời điểm để kiểm tra khóa tồn kho / số dư."""
    barrier = threading.Barrier(workers)

    def _attempt(idx: int) -> int:
        barrier.wait(timeout=5.0)
        return checkout_fn(user_id=f"U-{idx}", sku="LAST-ITEM-1", idempotency_key=f"KEY-{idx}")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        statuses = list(pool.map(_attempt, range(workers)))

    assert statuses.count(200) == 1, f"Expected exactly 1 winner, got statuses={statuses}"
    assert statuses.count(409) == workers - 1, f"Expected clean 409 conflicts, got statuses={statuses}"
```

#### Lệnh CLI chạy kiểm định

```bash
# Chế độ Client:
pytest tests/ -k "idempotency or webhook or concurrency" -q
agent-qa verify --json

# Chế độ Hub (mô phỏng ISO 8583 & payment gateway):
python3 tools/contrib/payment_interop_simulator.py --sample
```

#### Lỗi cần loại bỏ ngay
- Viết `SELECT balance; UPDATE balance` mà không có `SELECT ... FOR UPDATE` hoặc optimistic version lock (chạy đơn luồng thì pass nhưng ra production sẽ âm tiền).
- So sánh chữ ký HMAC bằng `==` thay vì `hmac.compare_digest` / `crypto.timingSafeEqual`.
- Tính tiền bằng số thực `float` thay vì đơn vị nhỏ nhất kiểu số nguyên (`cents`, `VND`).

### 4. Tiêu chí nghiệm thu (DoD)

1. Test double-submit và tranh chấp số dư có Barrier không tạo giao dịch trùng hay số dư âm.
2. Tái sử dụng `Idempotency-Key` với payload bị sửa bị từ chối rõ ràng (`422`/`409`) và không thay đổi sổ cái.
3. Webhook replay, sai HMAC và sự kiện đến sai thứ tự giữ nguyên trạng thái đơn điệu và sổ cái cân bằng.
4. `payment_interop_simulator.py --sample` (hoặc bộ sandbox client) pass với exit code `0`, không lộ secret.

### 5. Bàn giao

- **Đầu ra:** Báo cáo kết quả race test, bằng chứng cân bằng sổ cái và log mô phỏng ISO 8583.
- **Bước tiếp theo:** `api-engineer`.
