## Biên dịch & tối ưu prompt QA bằng MIPROv2 Bayesian

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT (lấy cảm hứng từ Stanford DSPy MIPROv2 & Optuna TPE).

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Tối ưu câu lệnh hướng dẫn và chọn bộ ví dụ few-shot tốt nhất cho bộ sinh assertion QA bằng thuật toán MIPROv2 Bayesian, kiểm định trực tiếp bằng điểm bắt lỗi đột biến AST (`>= 85%`) mà vẫn giữ tổng prompt dưới `800` token.
- **Phạm vi:** Các quy trình thuộc nhóm `11-ai-and-prompting` liên quan tới `mipro-prompt-compiler`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không tối ưu prompt mà thiếu thước đo khách quan đo được.
  - Không để overfit vào tập mẫu quá nhỏ hoặc thiên lệch; luôn kiểm định lại trên tập held-out qua `ai-rag-and-llm-eval`.
  - Không sửa tay file JSON module đã biên dịch (khi yêu cầu đổi, hãy chạy lại `compile-module`).
- **Phân tách với kỹ năng lân cận:** `meta-prompt-crafter` thiết kế kiến trúc prompt ban đầu; kỹ năng này tinh chỉnh prompt và few-shot theo thuật toán Bayesian gắn với cổng mutation AST.

### 3. Quy trình thực thi (2 giai đoạn tách bạch)

1. **Giai đoạn 1 — Sàng lọc ngoại tuyến (`compile-module`):**
   - Thử nghiệm các cách diễn đạt và tập ví dụ few-shot (20 lượt thử) không tốn gọi API LLM.
   - Luôn xuất `measurement_kind: "heuristic_screening"`, `mutation_status: "UNMEASURED"`, `certification: "SCREENED_ONLY"` — **không bao giờ** đánh tráo điểm sàng lọc ngoại tuyến thành điểm mutation thật.
2. **Giai đoạn 2 — Kiểm định đột biến AST thật (`evaluate` / `evaluate_with_mutator`):**
   - Kết nối trực tiếp `tools/lint/micro_mutator.py` để chạy mutant cú pháp thật.
   - Fail-closed (`UNMEASURED` / `REJECTED`) nếu `applicable_mutants == 0`.
   - Chỉ cấp `APPROVED` khi `mutation_status == "MEASURED"`, `applicable_mutants > 0` và tỷ lệ diệt mutant đạt **`>= 85%`** (`evaluate`) hoặc **`>= 80%`** (`evaluate_with_mutator`), đồng thời tổng prompt `<= 800` token.

#### Lệnh CLI sử dụng

```bash
# 1. Sàng lọc và biên dịch prompt sinh assertion (xuất SCREENED_ONLY / UNMEASURED)
python3 tools/lint/mipro_assertion_tuner.py compile-module \
  --signature "AssertionGenerator" \
  --trials 20 \
  --out-module compiled/optimized_assertion_gen.json

# 2. Chấm điểm thật bằng mutation testing (fail-closed nếu chưa đo live mutation)
python3 tools/lint/mipro_assertion_tuner.py evaluate \
  --module compiled/optimized_assertion_gen.json

# 3. Kiểm tra thêm độ bám sát & chống bịa cho đầu ra LLM/RAG
agent-qa ai-eval --query "..." --context "..." --answer "..." --gate-faithfulness 0.8
```

#### Chuẩn trình biên dịch 2026 (DSPy 3.5.0)
- Tận dụng các LM adapter gọn nhẹ của **DSPy 3.5.0**, các mô-đun lõi đã ổn định (`dspy.RLM`, `dspy.Flex`, `dspy.GEPA`, `dspy.ReAct`) cùng hỗ trợ gốc cho `History` và hình ảnh đa phương thức. Hướng dẫn nâng cấp: `references/dspy_3_5_upgrade_guide.md` | ví dụ: `examples/dspy_35_multimodal_history_eval.py`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Chạy ngoại tuyến `compile-module` ghi rõ `mutation_status: "UNMEASURED"` và `certification: "SCREENED_ONLY"`.
2. `evaluate` và `evaluate_with_mutator` từ chối cấp `APPROVED` nếu `applicable_mutants == 0` hoặc chưa đo mutation thật.
3. Kết quả đánh giá ghi đầy đủ `measurement_kind`, `applicable_mutants`, `killed_mutants`, `mutation_status` và giữ prompt `<= 800` token.

### 5. Bàn giao

- **Đầu ra:** File JSON prompt đã biên dịch, log các lượt thử Bayesian và bảng chênh lệch điểm đánh giá.
- **Bước tiếp theo:** `orchestrator`.
