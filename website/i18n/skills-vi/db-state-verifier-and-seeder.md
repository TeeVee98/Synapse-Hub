## Tạo dữ liệu mẫu & kiểm chứng trực tiếp DB (SQL / NoSQL)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Tạo fixture dữ liệu cô lập trước test, kiểm chứng trực tiếp bản ghi đã ghi/sửa/xóa trong cơ sở dữ liệu (PostgreSQL, MySQL, Oracle, MongoDB, Redis) và dọn sạch dữ liệu sau test.
- **Phạm vi:** Các quy trình thuộc nhóm `07-data-and-state` liên quan tới `db-state-verifier-and-seeder`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không chạy lệnh phá hủy (`DROP`, `PURGE`, `TRUNCATE`) khi chưa có xác nhận phạm vi rõ ràng trên sandbox.
  - Không dùng khóa chính cố định gây đụng unique key khi chạy test song song.
  - Không bỏ lại dữ liệu rác trong DB sau khi test kết thúc (kể cả khi test fail).
- **Phân tách với kỹ năng lân cận:** `synthetic-test-data-generator` sinh payload dữ liệu động; kỹ năng này nạp fixture vào DB, kiểm chứng trạng thái DB và dọn dẹp sau chạy.

### 3. Quy trình thực thi

#### Nguyên tắc cốt lõi
1. **Kiểm chứng hai tầng (UI + DB):** Không chỉ dừng ở thông báo toast xanh trên UI — với luồng ghi dữ liệu, bắt buộc truy vấn DB để xác nhận bản ghi đã lưu đúng cột, khóa ngoại và các trường audit (`created_at`, `created_by`).
2. **Đóng kết nối & dọn dẹp kể cả khi fail:** Luôn bọc kết nối DB và bước xóa fixture trong `try...finally` hoặc context manager (`with`) để tránh rò rỉ connection pool.
3. **Không hardcode mật khẩu DB:** Toàn bộ chuỗi kết nối đọc từ biến môi trường (`DB_HOST`, `DB_USER`, `DB_PASS`, `MONGO_URI`, `REDIS_URL`).

#### Mẫu kiểm chứng SQL & NoSQL

```python
import os
import psycopg2

def assert_record_created(unique_code: str, expected_status: str = "ACTIVE"):
    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        database=os.getenv("DB_NAME", "qa_db"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASS", "")
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT id, status, is_deleted FROM business_entities WHERE code = %s",
                (unique_code,),
            )
            row = cursor.fetchone()
        assert row is not None, f"Record with code {unique_code} not found"
        assert row[1] == expected_status, f"Expected {expected_status}, got {row[1]}"
        assert row[2] is False, "Record flagged as deleted prematurely"
    finally:
        conn.close()
```

```python
# Kiểm tra MongoDB & tự dọn fixture trong finally
import os
from pymongo import MongoClient

def assert_mongo_document_persisted(order_id: str, expected_item_count: int):
    with MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017")) as client:
        collection = client[os.getenv("MONGO_DB", "orders_db")]["customer_orders"]
        try:
            doc = collection.find_one({"orderId": order_id})
            assert doc is not None
            assert len(doc.get("items", [])) == expected_item_count
            assert doc.get("paymentStatus") == "CONFIRMED"
        finally:
            collection.delete_one({"orderId": order_id})
```

```python
# Kiểm tra Redis cache đã được xóa (evict) sau khi cập nhật dữ liệu
import os
import redis

def assert_cache_invalidated(cache_key: str):
    r = redis.Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"))
    try:
        assert r.get(cache_key) is None, f"Cache key '{cache_key}' was not invalidated"
    finally:
        r.close()
```

#### DB Sandbox chống ô nhiễm dữ liệu (`tools/core/db_sandbox.py`)
```bash
# Chạy trong transaction savepoint tự rollback
python tools/core/db_sandbox.py rollback-test --db-path "path/to/db.sqlite"

# Chụp & khôi phục snapshot (CHỈ dùng trên sandbox cô lập, yêu cầu --confirm)
python tools/core/db_sandbox.py snapshot --id pristine_baseline
python tools/core/db_sandbox.py restore --id pristine_baseline --confirm

# Rà soát dữ liệu rác mang tiền tố AUTO_ / TEST_ (mặc định dry-run an toàn)
python tools/core/db_sandbox.py audit
python tools/core/db_sandbox.py audit --apply
```

> **Chế độ Client (`SYNAPSE_MODE=client`):** Dùng fixture DB gốc của dự án hoặc `npx @teevee98/synapse-hub verify` thay cho `./tools/`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Dữ liệu seed dùng mã định danh duy nhất theo thời gian chạy để tránh trùng khóa.
2. Assert xác nhận đủ sự tồn tại bản ghi, giá trị từng cột và quan hệ khóa ngoại.
3. Teardown dọn sạch mọi bản ghi do test tạo ra và đóng kết nối DB kể cả khi assert fail.

### 5. Bàn giao

- **Đầu ra:** Script seed fixture SQL/NoSQL, truy vấn assert DB và hook dọn dẹp / rollback.
- **Bước tiếp theo:** `api-engineer` / `test-runner`.
