## Bộ nhớ 3 tầng cho kiểm thử dài hạn (QA Memory OS)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT (lấy cảm hứng từ MemGPT / Letta AI & `brainmaxxing`).

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Quản lý trạng thái phiên test dài hạn qua 3 tầng bộ nhớ SQLite (`Core`, `Recall`, `Archival`) có gắn phiên bản ứng dụng (`aut_version`) để tránh dùng nhầm locator cũ (memory rot) và duy trì kho tri thức Markdown (`brain/`).
- **Phạm vi:** Các quy trình thuộc nhóm `10-agent-orchestration` liên quan tới `qa-memory-os`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không nhét file nhị phân lớn hay toàn bộ mã nguồn repo vào DB bộ nhớ.
  - Tuyệt đối không lưu mật khẩu plaintext, JWT hay session cookie thô vào DB bộ nhớ (chỉ lưu metadata không nhạy cảm như mã băm SHA-256, thời điểm hết hạn và vai trò).
  - Không để DB bộ nhớ phình vượt trần **50 MB** hay áp dụng locator đã sửa từ bản app `v2.1` sang bản `v2.2` không tương thích.
- **Phân tách với kỹ năng lân cận:** `persistent-planning-files` lưu kế hoạch Markdown dễ đọc; `auth-session-and-cookie-manager` xử lý đăng nhập & thu hồi token phía server; kỹ năng này quản lý bộ nhớ 3 tầng trên SQLite và chỉ mục `brain/`.

### 3. Quy trình thực thi

#### Kiến trúc bộ nhớ 3 tầng (`.agent_memory/qa_memory.db`)

1. **Tầng 1 — Core Memory (`core_memory`):** Khối JSON key-value đọc tức thì: URL ứng dụng, mốc hết hạn token, vai trò, đường dẫn `storage_state.json`, feature flags (đã lọc sạch mọi secret).
2. **Tầng 2 — Recall Memory (`recall_memory`):** Nhật ký các bước thao tác, sự kiện điều hướng và lỗi theo trình tự thời gian; tự động xoay vòng/xóa bản ghi quá 30 ngày.
3. **Tầng 3 — Archival Memory (`archival_memory`):** Kho tri thức dài hạn lưu lịch sử sửa locator và mẫu lỗi flaky, bắt buộc gắn nhãn `aut_version` (ví dụ `v2.1` vs `v2.2`) để lọc chính xác theo bản phát hành.

#### Lệnh CLI quản lý bộ nhớ (`--db-path` luôn đứng trước subcommand)

```bash
# 1. Khởi tạo DB bộ nhớ cô lập
python3 tools/core/test_memory_os.py --db-path .agent_memory/qa_memory.db init

# 2. Cập nhật và đọc lại khối Core Memory (chỉ lưu metadata an toàn)
python3 tools/core/test_memory_os.py --db-path .agent_memory/qa_memory.db update-core \
  --block auth_state \
  --data '{"token_expiry": "2026-11-05T00:00:00Z", "storage_state": "storage_state.json"}'
python3 tools/core/test_memory_os.py --db-path .agent_memory/qa_memory.db get-core --block auth_state

# 3. Lưu & tìm kiếm lịch sử sửa locator theo đúng phiên bản ứng dụng
python3 tools/core/test_memory_os.py --db-path .agent_memory/qa_memory.db archival-insert \
  --key LOCATOR_MUTATION \
  --payload '{"page": "CheckoutPage", "old": "#submit-btn", "new": "button[data-testid=submit]"}' \
  --aut-version "v2.1" --tags "checkout,submit,button"

python3 tools/core/test_memory_os.py --db-path .agent_memory/qa_memory.db archival-search \
  --query "Checkout submit button locator history" --aut-version "v2.1" --top-k 3 --json

# 4. Dọn rác & quét che secret định kỳ
python3 tools/core/test_memory_os.py --db-path .agent_memory/qa_memory.db gc --scrub-secrets --max-age-days 30
```

#### Kho tri thức Markdown (`brain/`) & vòng lặp Reflect / Meditate
- **Reflect:** Trước khi viết ghi chú vào `brain/`, ưu tiên kiểm tra xem bài học đó có biến thành rule lint hoặc script kiểm tra tự động được không; chỉ ghi vào `brain/` những nguyên tắc hoặc bẫy kiến trúc không tự động hóa được.
- **Lập chỉ mục & kiểm tra link:** Chạy `python3 tools/core/brain_indexer.py --dir brain --strict --json` (hoặc `agent-qa brain-index --dir brain --strict --json`) để cập nhật `brain/index.md` và bắt mọi `[[wikilink]]` gãy.
- **Meditate:** Định kỳ dọn ghi chú lỗi thời, gộp trùng lặp và đúc kết mẫu lặp lại (>= 2 bằng chứng độc lập) thành nguyên tắc.

### 4. Tiêu chí nghiệm thu (DoD)

1. Bản ghi bộ nhớ được đánh chỉ mục theo loại tác vụ, dấu hiệu lỗi và phiên bản `aut_version`.
2. Truy vấn trả kết quả dưới 1 giây và cô lập hoàn toàn giữa các file `--db-path`.
3. Toàn bộ secret được lọc/che (`[MASKED_SECRET]`) và kích thước DB luôn dưới 50 MB.

### 5. Bàn giao

- **Đầu ra:** Snapshot SQLite 3 tầng (`Core` / `Recall` / `Archival`), log truy vấn và chỉ mục `brain/index.md`.
- **Bước tiếp theo:** `orchestrator`.
