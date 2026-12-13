## Dòng sự kiện bất biến & Checkpoint Rollback (EventStream)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT (lấy cảm hứng từ OpenHands EventStream).

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Ghi lại toàn bộ chuỗi hành động và quan sát của phiên test tự động vào file `.jsonl` bất biến có chuỗi băm SHA-256 chống sửa xóa, đặt checkpoint trước bước ghi dữ liệu và xác minh rollback có thể phát lại.
- **Phạm vi:** Nhóm `10-agent-orchestration` quản lý log audit bất biến và khôi phục trạng thái theo checkpoint.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không sửa tay file `timeline.jsonl` hay cắt bớt bản ghi lịch sử; luôn ghi thêm sự kiện bù (`ROLLBACK_EXECUTED`) qua CLI/API.
  - Không đặt `external_state_verified: true` ngay khi mới ghi log rollback — chỉ đặt `true` sau khi chạy adapter hoàn tác **và** đọc kiểm chứng lại trực tiếp từ DB/hệ thống tệp.
  - Không lưu cookie xác thực, JWT hay mật khẩu thô vào payload `.jsonl`.
- **Phân tách với kỹ năng lân cận:** `actor-qa-swarm` điều phối worker song song; `qa-memory-os` quản lý bộ nhớ 3 tầng dài hạn; kỹ năng này phụ trách nhật ký sự kiện nối chuỗi SHA-256 và replay checkpoint.

### 3. Quy trình thực thi

#### 5 pha toàn vẹn của chuỗi sự kiện

| Pha | Loại sự kiện | Bất biến chuỗi băm & trạng thái | Bằng chứng kiểm chứng |
|---|---|---|---|
| **1. Khởi tạo** | `STREAM_INIT` | `index == 0`, `prev_hash == "0" * 64`, UTF-8 No BOM | Dòng genesis hợp lệ đầu file `.jsonl` |
| **2. Hành động / Quan sát** | `ACTION_*` / `OBSERVATION_*` | `event_hash = SHA-256(prev_hash \| session_id \| event_type \| actor \| payload \| timestamp)` | `index` tăng đều, đã che secret |
| **3. Đặt mốc Checkpoint** | `CHECKPOINT` | Lưu `checkpoint_id` ngay trước bước ghi dữ liệu rủi ro | Snapshot trạng thái trước khi submit/ghi DB |
| **4. Kiểm tra chống giả mạo** | `verify-stream` | Tính lại toàn bộ băm từ `index 0` tới cuối file | Exit `0` (`valid=true`); sửa dù 1 byte sẽ báo đúng `index` lỗi |
| **5. Rollback có kiểm chứng** | `ROLLBACK_EXECUTED` | `checkpoint_logged: true`; chỉ bật `external_state_verified: true` sau readback DB/file | Truy vấn độc lập xác nhận tác dụng phụ đã biến mất |

#### Lệnh CLI sử dụng

```bash
# Chế độ Client:
pytest tests/ -k "event_stream or replay" -q
agent-qa verify --json

# Chế độ Hub (EventStream CLI):
python3 tools/orchestration/qa_event_stream.py init-stream \
  --session-id "CHECKOUT_E2E_001" --out-file .agent_memory/timeline.jsonl
python3 tools/orchestration/qa_event_stream.py record-event \
  --stream .agent_memory/timeline.jsonl --event-type ACTION_CLICK \
  --actor live-explorer --payload '{"page":"CartPage","element":"checkout_button"}'
python3 tools/orchestration/qa_event_stream.py record-event \
  --stream .agent_memory/timeline.jsonl --event-type CHECKPOINT \
  --actor test-runner --payload '{"cart_total": 99.99}' --checkpoint-id "PRE_CHECKOUT_FORM"
python3 tools/orchestration/qa_event_stream.py verify-stream --stream .agent_memory/timeline.jsonl
python3 tools/orchestration/qa_event_stream.py rollback \
  --stream .agent_memory/timeline.jsonl --to-checkpoint "PRE_CHECKOUT_FORM"
```

### 4. Tiêu chí nghiệm thu (DoD)

1. Toàn bộ sự kiện có `index`, `prev_hash`, `event_hash` hợp lệ từ đầu tới cuối (`verify-stream` trả mã `0`).
2. Biên nhận rollback tách rõ `checkpoint_logged` và `external_state_verified` (có truy vấn đọc lại độc lập).
3. File `.jsonl` 100% UTF-8 No BOM, 0 lộ secret và 0 tiến trình lắng nghe bị treo.

### 5. Bàn giao

- **Đầu ra:** File `.jsonl` nối chuỗi SHA-256, biên nhận xác minh chống giả mạo và xác nhận rollback.
- **Bước tiếp theo:** `orchestrator`.
