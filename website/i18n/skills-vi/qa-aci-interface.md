## Đọc cửa sổ code gọn & sửa chính xác có kiểm tra AST (QA ACI)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT (lấy cảm hứng từ SWE-agent ACI).

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Đọc các file mã nguồn/test lớn (`> 200` dòng) qua cửa sổ giới hạn `40–50` dòng, sửa code chính xác có kiểm tra cú pháp/AST/BOM trước khi ghi xuống đĩa và chạy lệnh test với log đã cắt gọn đầu-cuối để tránh tràn context.
- **Phạm vi:** Nhóm `11-ai-and-prompting` cung cấp bộ 3 thao tác an toàn (đọc – sửa – chạy) cho AI Agent.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không đọc cả file hàng nghìn dòng vào prompt khi cửa sổ `40–50` dòng quanh hàm cần sửa đã đủ.
  - Không tự nhận `"SYNTAX_VALID"` cho file TypeScript, Groovy hay Java chỉ dựa trên đếm cặp ngoặc; bắt buộc chạy trình biên dịch gốc (`tsc --noEmit`, `groovyc`, `javac`) để xác nhận cú pháp/kiểu thật.
  - Không chèn XPath/CSS selector thô vào file test (`tests/`, `Scripts/`) khi sửa nhanh.
- **Phân tách với kỹ năng lân cận:** `token-and-context-optimizer` tối ưu toàn bộ chiến lược context & KV-cache; `lean-code-ladder` quyết định viết ít code nhất; kỹ năng này cung cấp 3 primitive ACI an toàn trên file và terminal.

### 3. Quy trình thực thi

#### Ma trận kiểm tra cú pháp phân tầng (`swe_qa_aci.py`)

| Đuôi file | Cơ chế kiểm tra trước khi ghi | `syntax_check_level` | Kết luận | Bước kiểm chứng tiếp theo |
|---|---|---|---|---|
| `.py` | `ast.parse()` của Python | `ast_parser` | `SYNTAX_VALID` / `SYNTAX_INVALID` | Chạy `pytest` mục tiêu |
| `.json` | `json.loads()` | `json_parser` | `SYNTAX_VALID` / `SYNTAX_INVALID` | Kiểm tra schema nếu là manifest |
| `.js`, `.mjs`, `.cjs` | `node --check` (timeout `5s`) | `node_check` | `SYNTAX_VALID` / `SYNTAX_INVALID` | Chạy `npm test` / ESLint |
| `.ts`, `.tsx`, `.groovy`, `.java` | Kiểm tra cân bằng dấu ngoặc | `bracket_balance_only` | `BRACKET_BALANCE_ONLY` (không tự nhận `SYNTAX_VALID`) | Bắt buộc chạy `tsc --noEmit` / compiler gốc |

#### 3 thao tác ACI cốt lõi
1. **Xem cửa sổ giới hạn (`view-window`):** Đọc đúng `40–50` dòng kèm số dòng quanh symbol cần sửa thay vì nạp cả file `> 16 KB`.
2. **Sửa chính xác trước khi lưu (`surgical-edit`):** Đảm bảo đoạn mục tiêu khớp duy nhất (`count === 1`), kiểm tra cú pháp/Clean POM/UTF-8 No BOM trước khi ghi file, giữ mỗi bản vá gọn (`<= 30` dòng diff).
3. **Chạy test lọc log (`run-distilled`):** Giữ nguyên exit code, 25 dòng đầu + 25 dòng cuối cùng stack trace lỗi đang hoạt động (`<= 50` dòng).

#### Lệnh CLI sử dụng

```bash
# Chế độ Client (công cụ hệ thống & compiler gốc):
nl -ba src/pages/LoginPage.ts | sed -n '20,60p'
npx tsc --noEmit && npx playwright test tests/login.spec.ts --reporter=line
agent-qa verify --json

# Chế độ Hub (ACI primitives):
python3 tools/orchestration/swe_qa_aci.py view-window \
  --file src/pages/LoginPage.ts --start-line 20 --window-size 40
python3 tools/orchestration/swe_qa_aci.py surgical-edit \
  --file src/pages/LoginPage.ts \
  --target-chunk "await this.page.click('#old-btn');" \
  --replacement-chunk "await this.clickSafe(this.loginButton);" \
  --validate-syntax
python3 tools/orchestration/swe_qa_aci.py run-distilled \
  --command "npx playwright test tests/login.spec.ts" --max-lines 50
```

### 4. Tiêu chí nghiệm thu (DoD)

1. Đọc code qua cửa sổ giới hạn `40–50` dòng có số dòng rõ ràng và khóa đường dẫn trong workspace.
2. Sửa đổi vượt qua kiểm tra cú pháp/AST, Clean POM và UTF-8 No BOM trước khi ghi xuống đĩa (kèm compiler gốc cho `.ts`/`.groovy`/`.java`).
3. Log chạy test đã rút gọn vẫn giữ chính xác exit code và stack trace lỗi.

### 5. Bàn giao

- **Đầu ra:** Biên nhận ACI JSON (ghi rõ `syntax_check_level`), unified diff tối giản (`<= 30` dòng) và log chạy đã lọc.
- **Bước tiếp theo:** `orchestrator`.
