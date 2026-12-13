## Tối ưu điều phối đa Agent & thông lượng token

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Đo hiệu năng, tối ưu phân chia tải công việc, phân tầng model (model nhẹ cho tìm kiếm, model sâu cho phân tích/sửa lỗi) và quản lý ngân sách token khi chạy nhiều agent.
- **Phạm vi:** Các quy trình thuộc nhóm `10-agent-orchestration` liên quan tới `agent-orchestration-multi-agent-optimize`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không giao việc cho subagent bằng mô tả mập mờ, thiếu đầu ra kỳ vọng.
  - Không chạy song song các tác vụ vốn phụ thuộc tuần tự lẫn nhau.
  - Không bỏ qua giới hạn timeout và bộ ngắt vòng lặp token cho worker.
- **Phân tách với kỹ năng lân cận:** `actor-qa-swarm` chạy mailbox và worktree cho `/teamwork`; `event-stream-qa-orchestrator` ghi dòng sự kiện SHA-256; kỹ năng này đo chuẩn throughput và tối ưu chi phí token/phân vai.

### 3. Quy trình thực thi

#### 4 nguyên tắc điều phối cốt lõi
1. **Một cửa điều phối (`orchestrator`):** Mọi đầu việc đi qua một mối để tránh xung đột hai đầu.
2. **Cô lập workspace (`Workspace: 'share'`):** Tránh đụng `.git/index.lock` và giữ context sạch.
3. **Tóm tắt quan sát (Observation Distillation):** Subagent chỉ trả về bản tóm tắt 3–5 dòng kèm đường dẫn file log trên đĩa, không đổ hàng nghìn dòng stdout về agent cha.
4. **Phân tầng model linh hoạt:** Model nhẹ (`flash`, `flash_lite`) cho thăm dò phần tử và lọc log; model sâu (`inherit`, `pro`) cho tìm nguyên nhân gốc và mutation testing.

#### Tác động tối ưu token theo từng tầng

| Tầng tối ưu | Cách làm thô | Cách làm chuẩn Synapse | Mức tiết kiệm |
| :--- | :--- | :--- | :--- |
| **Log CLI** | Đổ thẳng 3.000 dòng | `tools/core/distill_log.py` (< 50 token) | **95%** |
| **Đọc codebase** | Mở đọc trọn cả class lớn | `python tools/core/repo_map.py` (< 600 token) | **90%** |
| **Tra cứu lỗi cũ** | Vòng lặp hỏi đáp nhiều lượt | Tra cache SQLite (< 0.1s) | **> 90%** |
| **Soi DOM** | Đổ raw HTML cả trang | Snapshot AOM gọn (< 500 token) | **90%** |

#### Chia tải & ủy quyền phân cấp
- Với 2 worker và thời lượng file `[10, 1, 10, 1]` giây: chia vòng tròn (round-robin) gây lệch `20s / 2s`, còn chia LPT cân bằng thành `11s / 11s` (cần đo riêng chi phí khởi tạo worktree).
- Khi bài toán quá lớn cho 1 lượt điều phối phẳng, chuyển sang **ủy quyền phân cấp tối đa 2 tầng** (`orchestrator → specialist → sub-task`), luôn có cổng kiểm định chất lượng giữa các bước (ủy quyền không bao giờ bỏ qua Truth Anchor hay Quality Gates).
- Đo baseline bằng `tools/orchestration/synapse_qa_bench.py --json` và giám sát vòng lặp bằng `tools/core/circuit_breaker.py --turns <N> --tokens <T> --json`.

> **Chế độ Client (`SYNAPSE_MODE=client`):** Dùng runner gốc của dự án hoặc `npx @teevee98/synapse-hub verify` thay cho `./tools/`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Công việc được tách thành các mốc độc lập, song song hóa được rõ ràng.
2. Mọi brief giao cho subagent đều tự đủ ngữ cảnh và đầu ra cụ thể.
3. Kết quả tổng hợp được kiểm chứng lại toàn vẹn theo DoD trước khi đóng mốc.

### 5. Bàn giao

- **Đầu ra:** Báo cáo benchmark throughput/token theo tác vụ, lịch DAG song song và tóm tắt nghiệm thu.
- **Bước tiếp theo:** `orchestrator`.
