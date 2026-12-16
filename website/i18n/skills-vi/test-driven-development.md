## Phát triển hướng kiểm thử (TDD: Red – Green – Refactor)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT (chuyển thể từ `superpowers/test-driven-development`, MIT License).

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Khi viết mới helper, thêm phương thức Page Class, sửa bug hoặc thay đổi bất kỳ hành vi nào trong codebase kiểm thử theo đúng chu trình Đỏ → Xanh → Tái cấu trúc.
- **Phạm vi:** Nhóm `06-healing-and-resilience` liên quan tới `test-driven-development`.

### 2. Ranh giới & điều cần tránh

- **Nguyên tắc sắt:** **KHÔNG VIẾT CODE CHỨC NĂNG TRƯỚC KHI ĐÃ CÓ TEST FAIL THẬT.**
- **Không được làm:**
  - Không viết test chỉ để khẳng định điều hiển nhiên hay chi tiết cài đặt bên trong; luôn test hành vi quan sát được.
  - Không bỏ qua bước Refactor sau khi test đã xanh.
- **Phân tách với kỹ năng lân cận:** `lean-code-ladder` giữ diff gọn nhẹ; kỹ năng này kiểm soát kỷ luật viết test trước (Red-Green-Refactor).

### 3. Quy trình thực thi

#### Chu trình 3 bước

1. **RED — Viết test fail trước:**
   - Mỗi test chỉ kiểm chứng 1 hành vi rõ ràng; dùng code thật (chỉ mock khi bất khả kháng).
   - **Bắt buộc chạy để tận mắt thấy nó fail đúng lý do** (thiếu chức năng hoặc dính bug, không phải lỗi gõ nhầm cú pháp/import). Nếu vừa viết đã pass ngay thì test đó chưa chứng minh được gì.
2. **GREEN — Viết code tối giản để pass:**
   - Viết đoạn code đơn giản nhất đủ làm test xanh — không ôm đồm tính năng phụ hay refactor lan man.
   - Chạy lại cả test mới lẫn bộ test chung của dự án; mọi test fail phát sinh đều phải báo rõ tên, không bỏ qua.
3. **REFACTOR — Làm gọn khi đang xanh:**
   - Xóa trùng lặp, đặt tên rõ nghĩa, tách helper nhưng không thêm hành vi mới và giữ toàn bộ test tiếp tục xanh.

#### Tiêu chuẩn của một bài test tốt

| Tiêu chí | Nên làm | Tránh làm |
|---|---|---|
| **Gọn** | Mỗi test 1 mục tiêu (tên có chữ "và" thì tách đôi) | `test('validates email and domain and whitespace')` |
| **Rõ ý** | Tên mô tả hành vi mong đợi | `test('test1')` |
| **Trung thực** | Assert hành vi thật — chỉ ra được sửa dòng code nào sẽ làm test đỏ | Chỉ assert trên giá trị tự mock |

#### Kết hợp với công cụ chốt chặn trên Hub
- Viết test trước giúp vượt qua Gate 7 (`tools/lint/infer_linter.py` — bắt 0-assert / pass ảo) và Gate 8 (`tools/lint/micro_mutator.py` — đòi Mutation Score `>= 80%`) một cách thực chất.
- Có thể dùng `tools/heal/assertion_optimizer.py eval` và `tools/heal/ast_assertion_optimizer.py` để soi các mutant còn sống và bổ sung assertion còn thiếu.
- **Chế độ Client (`SYNAPSE_MODE=client`):** Chạy runner gốc (`pytest`, `npx playwright test`) hoặc `npx @teevee98/synapse-hub verify`.

#### Dấu hiệu cảnh báo cần làm lại từ RED
- Đã viết code trước rồi mới bổ sung test sau.
- Test vừa chạy lần đầu đã xanh ngay lập tức.
- Không giải thích được vì sao test fail ở bước RED.
- Tự nhủ *"làm xong rồi test sau"* hoặc *"đơn giản quá, bỏ qua lần này"*.

#### Lưu ý tương thích Runner 2026 (Pytest 9.2.0)
- Rà soát fixture cũ, hook đã ngừng hỗ trợ và luật marker/config nghiêm ngặt đối chiếu với các thay đổi gỡ bỏ và phá vỡ tương thích ngược của **Pytest 9.2.0** (tham số keyword-only của `parametrize`, kiểm tra cờ `-c`, mã thoát `3`/`4`). Checklist nâng cấp: `references/pytest_9_2_migration.md`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Có bằng chứng test fail trước khi cài đặt (RED).
2. Cài đặt tối giản giúp test mới và bộ test dự án pass 100% (GREEN).
3. Code đã được dọn gọn mà vẫn giữ xanh toàn bộ test (REFACTOR).

### 5. Bàn giao

- **Đầu ra:** Log chứng nhận RED, diff cài đặt tối giản và log chạy xanh toàn bộ suite.
- **Bước tiếp theo:** `pom-crafter` / `quality-gatekeeper`.
