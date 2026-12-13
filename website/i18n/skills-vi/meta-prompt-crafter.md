## Thiết kế & tối ưu prompt chuẩn production (Meta-Prompt)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Biến ý tưởng hoặc yêu cầu thô thành prompt rõ ràng, chặt chẽ, chạy ổn định cho ChatGPT, Gemini, Claude, Midjourney hoặc AI viết code (Cursor, Copilot, Antigravity).
- **Phạm vi:** Các quy trình thuộc nhóm `11-ai-and-prompting` liên quan tới `meta-prompt-crafter`.

### 2. Ranh giới & điều cần tránh

- **Nguyên tắc cốt lõi:** Nhiệm vụ duy nhất là **thiết kế bản thân câu prompt** — không tự thực thi thay model đích.
- **Không được làm:**
  - Không viết prompt chung chung thiếu định dạng đầu ra, thiếu ranh giới hoặc nhồi lời rào đón thừa.
  - Không triển khai prompt ra thực tế khi chưa thử với case biên và dữ liệu lỗi.
- **Phân tách với kỹ năng lân cận:** `mipro-prompt-compiler` tối ưu prompt bằng thuật toán Bayesian theo điểm mutation; kỹ năng này thiết kế kiến trúc prompt chuẩn ngay từ ý định người dùng.

### 3. Quy trình thực thi (3 bước)

#### Bước 1: Chốt phạm vi ý định (4 trục)
Xác định rõ: (1) **AI đích** (ChatGPT, Claude, Gemini, Midjourney, Cursor…), (2) **Mục tiêu & đầu ra mong muốn**, (3) **Người dùng & bối cảnh vận hành**, (4) **Định dạng kết quả** (bảng Markdown, JSON schema, Clean POM, checklist). Nếu còn điểm mơ hồ nghiêm trọng, hỏi tối đa **3 câu ngắn có đánh số**.

#### Bước 2: Áp khung viết prompt theo từng loại AI

- **Cho Text LLM (ChatGPT, Claude, Gemini) — Khung 7 phần:**
  1. Vai trò & góc nhìn chuyên môn.
  2. Bối cảnh & đối tượng sử dụng.
  3. Nhiệm vụ chính (dùng động từ mệnh lệnh rõ ràng, tránh *"cố gắng"*).
  4. Ràng buộc & điều bị cấm.
  5. Cấu trúc đầu ra cụ thể (tiêu đề, bảng, JSON schema).
  6. Tiêu chí tự kiểm tra trước khi trả lời.
  7. Quy tắc dự phòng: thiếu thông tin thì hỏi lại thay vì tự bịa.
- **Cho AI tạo ảnh (Midjourney, Imagen, DALL-E):** Viết bằng tiếng Anh với đủ 6 lớp: Chủ thể → Bối cảnh → Phong cách → Ánh sáng/bảng màu → Góc máy/bố cục → Tham số (`--ar`, `--v`, `--style`), trả về 1 bản chính + 1 biến thể sáng tạo.
- **Cho AI viết code / QA (Cursor, Copilot, Antigravity) — Mẫu 4 phần Context-Dump:**
  1. **Mục tiêu** (1 câu gọn), 2. **Dữ liệu & điểm chạm** (schema, đường dẫn file, mẫu input), 3. **1 ví dụ chuẩn** (test pass hoặc mẫu code đích), 4. **Ràng buộc & lệnh kiểm chứng** (không được chạm file nào, chạy lệnh nào để xác nhận xong).

#### Bước 3: Tự rà & đánh giá tách bạch
- Mọi biến người dùng cần điền đặt trong ngoặc vuông rõ ràng: `[Tên sản phẩm]`, `[Base_URL]`.
- Khi cần đầu ra cấu trúc (ví dụ JSON `{ "verdict": "APPROVE" | "BLOCK", "reason": "..." }`), luôn kèm cặp fixture đối xứng (1 ca `APPROVE`, 1 ca `BLOCK` cùng schema) và đo tách biệt **độ đúng định dạng** (`format adherence`) với **độ đúng phán quyết** (`verdict accuracy`).

```bash
# Kiểm tra chữ ký prompt và rà soát nháp trên Hub:
python3 tools/orchestration/typed_prompt_signatures.py --check
python3 tools/ai/cove_verifier.py --draft-file prompts/draft_prompt.md --json
```

> **Chế độ Client (`SYNAPSE_MODE=client`):** Chạy runner gốc hoặc `npx @teevee98/synapse-hub verify` thay cho `./tools/`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Prompt xác định rõ vai trò, phạm vi, quy tắc chặn, schema đầu ra và ví dụ minh họa.
2. Ngắn gọn, tiết kiệm token cho cửa sổ context của model đích.
3. Đánh giá tách riêng `format adherence` và `verdict accuracy` kèm mã fixture (nếu chưa chạy model đích thì ghi rõ chưa đo).

### 5. Bàn giao

- **Đầu ra:** Bản prompt sẵn sàng copy dùng ngay, schema đầu ra, bộ fixture đối xứng và bảng điểm đánh giá.
- **Bước tiếp theo:** `orchestrator`.
