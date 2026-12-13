## Điều phối đa Agent theo mô hình Actor & chia shard LPT

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT (lấy cảm hứng từ AutoGen Actor Framework).

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Chỉ kích hoạt khi người dùng yêu cầu rõ `/teamwork` hoặc chạy song song nhiều agent cần hộp thư Actor tách biệt, chia tải theo thuật toán Longest Processing Time (LPT) và cô lập bằng git worktree trên các tập file hoàn toàn không chồng chéo.
- **Phạm vi:** Nhóm `10-agent-orchestration` điều phối các worker chạy test song song và phân tích lỗi pub/sub theo thời gian thực.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không tự ý sinh worker swarm khi đang chạy quy trình `/solo` tuần tự mặc định (`AGENTS.md §4` chỉ cho phép chạy swarm khi có `/teamwork`).
  - Không để 2 worker chạy song song cùng sửa trùng file; mỗi worker viết code bắt buộc sở hữu một tập file tách biệt hoàn toàn (`W_i ∩ W_j == ∅`) trong git worktree riêng.
  - Không để actor poll đồng bộ vô hạn; luôn đặt trần timeout `300s`.
- **Phân tách với kỹ năng lân cận:** `agent-orchestration-multi-agent-optimize` đo hiệu năng và phân bổ model/token; `event-stream-qa-orchestrator` ghi dòng thời gian băm SHA-256; kỹ năng này chạy broker pub/sub, chia shard LPT và chống tính trùng kết quả shard.

### 3. Quy trình thực thi

#### Quy tắc chọn chế độ chạy

| Chế độ | Điều kiện kích hoạt | Chiến lược workspace | Quy tắc ghi file | Hợp nhất cuối |
|---|---|---|---|---|
| **Mặc định (`/solo`)** | Mọi tác vụ thường & `/super-plan` | 1 workspace, chạy tuần tự `M1 → Mk` | 1 người viết duy nhất | Red/Green/Mutation/Purple |
| **Tùy chọn (`/teamwork`)** | Người dùng gọi rõ `/teamwork` | Mỗi worker 1 git worktree riêng | Tập file tách biệt 100% | Merge + 1 lượt `/review` + xóa worktree |
| **Shard test chỉ đọc** | Ma trận regression đa trình duyệt / CI | Repo read-only + thư mục artifact riêng | 0 chỉnh sửa mã nguồn | Gộp JUnit khử trùng theo `attempt_id` |

#### 5 bước vận hành
1. **Kiểm tra tập file tách biệt & tạo worktree (`agent-qa worktree create`)** cho các worker có sửa code.
2. **Chia tải bằng LPT Bin-Packing:** Sắp xếp test suite giảm dần theo thời gian chạy lịch sử và giao lần lượt cho worker đang nhẹ tải nhất (`dispatch-shards`) để rút ngắn tổng thời gian chờ.
3. **Gắn pub/sub phản hồi sự cố:** Cho `failure-analyst` lắng nghe sự kiện `TEST_FAILED` để điều tra ngay khi một shard fail mà không làm chậm các worker khỏe mạnh khác.
4. **Chống tính trùng shard theo `attempt_id`:** Nếu `checkout-2` bị giao lại từ Worker A (`attempt=1`) sang Worker B (`attempt=2`), chỉ chấp nhận kết quả `attempt=2` đúng 1 lần; gói tin trễ của `attempt=1` chỉ lưu làm log chẩn đoán, tuyệt đối không cộng dồn vào tổng pass/fail.
5. **Kiểm tra sức khỏe broker (`check-health`), merge nhánh và dọn sạch worktree tạm (`agent-qa worktree remove`).**

#### Lệnh CLI sử dụng
```bash
# Chế độ Client (Playwright shard gốc):
npx playwright test --shard=1/4 --reporter=junit
npx playwright test --shard=2/4 --reporter=junit
agent-qa verify --json

# Chế độ Hub (Actor Broker):
python3 tools/orchestration/autogen_qa_broker.py dispatch-shards \
  --suite-manifest tests/regression_manifest.json --shard-count 4 --worker-role "test-runner"
python3 tools/orchestration/autogen_qa_broker.py subscribe --actor "failure-analyst" --event "TEST_FAILED"
python3 tools/orchestration/autogen_qa_broker.py fetch-messages --actor "failure-analyst"
python3 tools/orchestration/autogen_qa_broker.py check-health
```

### 4. Tiêu chí nghiệm thu (DoD)

1. Mọi worker viết code đều nằm trong worktree riêng với tập file hoàn toàn không giao nhau.
2. Bộ tổng hợp chỉ ghi nhận đúng 1 kết quả cuối cho mỗi `shard_id` theo `attempt_id` mới nhất.
3. `check-health` báo 0 deadlock/timeout (`<= 300s`) và toàn bộ worktree tạm được dọn sạch sau merge.

### 5. Bàn giao

- **Đầu ra:** Log hộp thư Actor, manifest phân bổ shard LPT, báo cáo tổng hợp đã khử trùng và bằng chứng xóa worktree.
- **Bước tiếp theo:** `orchestrator`.
