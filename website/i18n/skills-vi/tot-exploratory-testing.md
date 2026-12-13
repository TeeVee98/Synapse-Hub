## Kiểm thử thăm dò đa nhánh (Tree-of-Thoughts Exploratory)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Phân rã User Story phức tạp thành cây kịch bản exploratory 3 nhánh (Happy Path, Boundary/Race, Negative/Chaos) có chấm điểm rủi ro bằng Beam Search, hoặc điều tra lỗi phức tạp theo nhiều giả thuyết song song (multi-hypothesis RCA).
- **Phạm vi:** Các quy trình thuộc nhóm `02-test-design` liên quan tới `tot-exploratory-testing`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không bấm mò tự phát thiếu mục tiêu; luôn bám theo exploratory charter rõ ràng.
  - Không thăm dò mà không ghi lại các nhánh đã thử và trạng thái chuyển đổi.
  - Không đóng phiên khi chưa ghi nhận đầy đủ phân tích lỗi cho các bất thường gặp phải.
- **Phân tách với kỹ năng lân cận:** `rbt-manual-testing` xây dựng bộ test case kịch bản sẵn; `tot-exploratory-testing` tập trung vào tư duy phân nhánh exploratory 3 chiều và truy tìm nguyên nhân đa giả thuyết.

### 3. Quy trình thực thi

> **Nguyên tắc cốt lõi:** Vượt qua lối viết test tuyến tính chỉ toàn happy path. Tách mọi luồng trọng yếu thành 3 nhánh rủi ro, chấm điểm từ `0.0` đến `1.0` để ưu tiên nguồn lực vào những chỗ dễ gãy nhất.

#### Cây tư duy 3 nhánh

1. **Nhánh 1 — Happy Path (mức rủi ro thấp ~0.25):** Luồng CRUD chuẩn theo tài liệu.
2. **Nhánh 2 — Biên, Race Condition & Phiên đăng nhập (mức rủi ro cao ~0.88):** Bấm đúp nút thanh toán, token hết hạn giữa chừng, mở 2 tab cùng sửa một bản ghi.
3. **Nhánh 3 — Negative & Lỗi hạ tầng / Chaos (mức rủi ro cao ~0.72):** Backend trả 500, DB timeout, rớt mạng giữa giao dịch.

#### Phân tích nguyên nhân gốc theo đa giả thuyết (Multi-Hypothesis RCA)

Thay vì vội kết luận theo một phỏng đoán duy nhất, hãy lập bảng so sánh các giả thuyết cạnh tranh (`DOM_TIMEOUT`, `ASYNC_RACE`, `DB_LOCK`, `BACKEND_500`, `STALE_SELECTOR`) cùng thí nghiệm giúp phân biệt dứt khoát giữa chúng:

| Giả thuyết | Bằng chứng ủng hộ | Bằng chứng bác bỏ | Thí nghiệm phân biệt |
|---|---|---|---|
| DOM render chậm / timeout | Khung app đã tải xong nhưng nút checkout vẫn ẩn | Nút đã hiển thị trước thao tác lỗi | Ghi cùng 1 trace cả thời điểm DOM hiện lẫn thời gian trả API |
| Backend bị treo | Nút checkout ẩn trong lúc request tạo đơn đang chờ | Request đã trả về xong trước khi UI bị đứng | Chạy lại với mock fixture trả response tức thì để so sánh thời điểm hiện nút |

- Khi hết timebox mà bằng chứng vẫn chưa phân biệt được các giả thuyết còn lại, báo thẳng là chưa đủ kết luận và bàn giao lại dữ liệu quan sát kèm thí nghiệm tiếp theo.

#### Lệnh CLI hỗ trợ

```bash
# 1. Phân rã User Story thành cây Tree-of-Thoughts
python tools/orchestration/tot_exploratory_tester.py expand-story \
  --story-file docs/stories/US_PAYMENT_GATEWAY.md \
  --max-depth 3 \
  --beam-width 3 \
  --out-graph reports/tot_payment_graph.json

# 2. Chạy đánh giá nguyên nhân gốc theo nhiều giả thuyết từ file log lỗi
python tools/orchestration/tot_exploratory_tester.py rca-hypotheses \
  --error-log reports/failed_run.log \
  --hypotheses "DOM_TIMEOUT,ASYNC_RACE,DB_LOCK,BACKEND_500"
```

- Có thể kết hợp `tools/design/break_ui_generator.py` để lấy bộ dữ liệu biên phá giao diện cho một nhánh exploratory và ghi lại input nhỏ nhất tái hiện được lỗi.
- **Chế độ Client (`SYNAPSE_MODE=client`):** Chạy runner gốc hoặc `npx @teevee98/synapse-hub verify` thay vì các tool nội bộ trong `./tools/`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Các nhánh thăm dò bám đủ 3 trục (Happy Path, Boundary/Race, Negative/Chaos).
2. Mọi lỗi phát hiện đều có bước tái hiện, network trace và screenshot.
3. Báo cáo tóm tắt chỉ rõ các hành trình đã phủ và điểm nóng rủi ro.

### 5. Bàn giao

- **Đầu ra:** Exploratory charter, đồ thị nhánh quyết định và báo cáo phân tích bất thường.
- **Bước tiếp theo:** `test-designer` / `failure-analyst`.
