## Kiểm chứng thực tế trước khi báo hoàn thành

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT (chuyển thể từ `superpowers/verification-before-completion`, MIT License).

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Trước mọi tuyên bố *"xong rồi"*, *"đã sửa"*, *"test pass"*, trước khi commit, mở PR hoặc đóng tác vụ — bắt buộc có bằng chứng lệnh chạy mới ngay trong phiên hiện tại kèm output thật.
- **Phạm vi:** Nhóm `06-healing-and-resilience` áp dụng xuyên suốt mọi tác vụ lập trình và kiểm thử.

### 2. Ranh giới & điều cần tránh

- **Nguyên tắc sắt:** **KHÔNG BÁO HOÀN THÀNH KHI CHƯA CÓ BẰNG CHỨNG KIỂM CHỨNG MỚI.**
- **Không được làm:**
  - Không dùng trí nhớ của lượt chạy cũ hay câu cảm tính (*"chắc chạy ổn rồi"*, *"có vẻ đúng"*).
  - Không chấp nhận báo cáo xanh khi thiếu exit code `0` và output terminal thật.
  - Không nới lỏng assertion hay tắt test case để ép ra kết quả pass.

### 3. Quy trình thực thi (5 bước bắt buộc)

1. **XÁC ĐỊNH:** Lệnh nào chứng minh trực tiếp cho tuyên bố sắp đưa ra?
2. **CHẠY THẬT:** Chạy đầy đủ lệnh đó ngay trong lượt hiện tại (không chạy nửa vời).
3. **ĐỌC HẾT:** Xem trọn output, mã thoát (`exit code`) và số ca fail.
4. **ĐỐI CHIẾU:** Output có thực sự xác nhận tuyên bố không? Nếu chưa → báo đúng trạng thái thật kèm bằng chứng.
5. **SAU ĐÓ MỚI BÁO:** Chỉ kết luận khi đã có bằng chứng khớp 1-1.

#### Bảng đối chiếu Tuyên bố → Bằng chứng bắt buộc

| Tuyên bố | Bằng chứng bắt buộc | Không được tính là đủ |
|---|---|---|
| **Test pass** | Output chạy ngay trong phiên: `collected > 0`, `0` fail, exit code `0` | Lượt chạy trước, *"chắc là pass"*, hoặc `0 tests collected` với exit `0` |
| **Quality gates pass** | Output mới của `verify_all.py --mode hub --tier <tier>` ghi rõ `{tier, selected, executed, passed, failed, skipped}` với `failed == 0` và `executed > 0` | Nhãn `10/10` viết cứng không khớp tier đã chạy |
| **Không pass ảo** | `python3 tools/lint/infer_linter.py` trả về `0` lỗi | *"Nhìn assertion có vẻ ổn"* |
| **Đạt ngưỡng mutation** | `micro_mutator.py` đạt `>= 80%` với mẫu số mutant `> 0` | *"Đã có test nên chắc bắt được mutant"* |
| **Bug đã sửa** | Test tái hiện fail trước đó nay chạy pass | Đã đổi code rồi đoán là hết |
| **Subagent làm xong** | Đã tự soi diff và chạy lại lệnh kiểm chứng độc lập | Chỉ tin lời subagent báo *"success"* |

> **Quy tắc chặn 0 test (`NO_TESTS_COLLECTED`):** Nếu runner thoát mã `0` nhưng in `0 tests collected` / `0 passed` (do sai đường dẫn hoặc lọc `-k` quá hẹp), **tuyệt đối không** báo pass — phải chạy lại với selector hợp lệ.

#### Mẫu tiêu đề trạng thái kiểm chứng
```text
> SENTINEL STATUS: VERIFIED (Exit Code: 0 | Tier: impact | Executed: 8/8 selected | Passed: 7 | Failed: 0 | Skipped/N-A: 1)
```
Nếu `failed_gates > 0`, `executed_gates == 0` hoặc thu được `0` test thì phải phát trạng thái `LOCKED` và chuyển sang `systematic-debugging` / `failure-autopsy-and-healing`.

> **Chế độ Client (`SYNAPSE_MODE=client`):** Chạy runner gốc của dự án hoặc `npx @teevee98/synapse-hub verify` thay cho `tools/core/verify_all.py`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Mọi thay đổi code đều có bằng chứng lệnh chạy mới ngay trong phiên hiện tại.
2. Bộ test chạy trọn vẹn với `collected > 0` và `0` ca fail.
3. Kiểm tra `git status` sạch, không sót file tạm hay chỉnh sửa dở dang ngoài phạm vi.

### 5. Bàn giao

- **Đầu ra:** Log terminal gốc ánh xạ 1-1 với từng tuyên bố hoàn thành và xác nhận DoD.
- **Bước tiếp theo:** `quality-gatekeeper`.
