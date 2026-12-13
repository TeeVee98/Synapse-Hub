<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0028: Lõi NLP tiếng Việt thuần thư viện chuẩn và định tuyến câu lệnh hiệu chuẩn (v2.2)

- **Trạng thái:** Đã phê duyệt (đạt chứng nhận DoD)
- **Ngày:** 2026-11-26
- **Kế hoạch nguồn:** `implementation_plan.md`
- **Người quyết định:** Đội ngũ kỹ sư và lõi Agent tự chủ Synapse Hub

---

## Bối cảnh và vấn đề cần giải quyết

Trước phiên bản v2.2, Synapse Hub chuẩn hóa các câu lệnh song ngữ Việt – Anh bằng từ điển tĩnh `PHRASE_LEXICON` và bảng 64 từ `_UNACCENTED_VI_MARKERS` trong `tools/core/bilingual_intent_normalizer.py`, trong khi `tools/core/skill_router.py` xếp hạng skill ở lượt đầu tiên (khi không có file đính kèm) bằng điểm heuristic từ khóa nguyên chưa hiệu chuẩn (`+4/+3/+2/+1`). Thiết kế đó bộc lộ bốn hạn chế về cấu trúc:

1. **Mù trước tiếng Việt không dấu mới và lỗi gõ Telex:** Văn bản tiếng Việt không dấu tự do nằm ngoài 64 từ đánh dấu cố định, biến thể đặt dấu kiểu cũ/mới, cách viết tắt thông tục và lỗi gõ Telex đều lọt qua bước chuẩn hóa song ngữ.
2. **Xếp hạng skill bằng tổng nguyên chưa hiệu chuẩn:** Các câu lệnh tiếng Việt đời thường mô tả rõ ràng một tác vụ QA nhưng không chứa nguyên văn từ khóa tiếng Anh không vượt qua được ngưỡng từ vựng `+4`, trong khi tổng điểm nguyên thô không biểu diễn được xác suất định tuyến đã hiệu chuẩn trong đoạn `[0, 1]`.
3. **Lồng ghép luồng điều khiển quá sâu:** Các nhánh bảo vệ từ đồng âm `if/elif` chắp vá bên trong `normalize_bilingual_intent` và `evaluate_skill_first_trigger` tạo ra độ sâu lồng AST lên tới 5 cấp và bị Purple Audit cảnh báo.
4. **Thiếu bảng điểm thực nghiệm phân tầng:** Độ chính xác trên các nhóm câu lệnh có dấu, không dấu, Telex, teencode, pha trộn Việt–Anh, mẫu âm tính khó cần từ chối (hard-negative abstention) và bẫy từ đồng âm chưa có cổng benchmark tự động.

---

## Kiểm toán thực nghiệm 8 kho mã nguồn tham chiếu (tiếp thu và loại bỏ)

Quá trình khảo sát mã nguồn trực tiếp của tám dự án mã nguồn mở đã định hướng cho việc chắt lọc bằng thư viện chuẩn thuần Python:

1. **`aurelio-labs/semantic-router`** (`route.py`, `encoders/bm25.py`, `routers/indexed.py`, `calibration.py`):
   - *Tiếp thu:* Khai báo tuyến bất biến `SkillRouteSpec(skill_id, domain, utterances_en, utterances_vi, confidence_threshold)`; công thức ATIRE smoothed IDF `log((N + 1) / (df + 0.5))` kèm chuẩn hóa trọng số truy vấn L1 và hệ số co TF `1 / (k1 + 1)` giúp chặn chặt điểm BM25 trong đoạn `[0, 1]`; tổng hợp top-k (`max`/`mean`) theo từng tuyến; hiệu chuẩn xác suất Platt Newton-Raphson và Pool-Adjacent-Violators (`isotonic`) cùng sai số hiệu chuẩn kỳ vọng (`ECE`).
   - *Loại bỏ:* `pydantic`, `numpy`, cơ sở dữ liệu vector ngoài và vòng lặp `asyncio` chạy nền.
2. **`undertheseanlp/underthesea`** (`restore_diacritics/restorer.py`, `text_normalize/token_normalize.py`, `utils/vietnamese_ipa_rules.py`):
   - *Tiếp thu:* Bộ khôi phục dấu tiếng Việt Viterbi dựa trên bigram âm tiết (`lambda_bigram = 0.8` nội suy bigram + unigram Laplace, token ngữ cảnh số `<num>`, điểm ngắt chuỗi URL/đường dẫn/mã nguồn) trên tập ngữ liệu QA nhúng sẵn; chuẩn hóa từ viết tắt `len(token) <= 6`; kiểm định âm tiết theo luật âm vị học tiếng Việt chính xác (`onset + glide + nucleus + coda` kèm ràng buộc thanh điệu của âm cuối tắc).
   - *Loại bỏ:* Tệp nhị phân `FastText` biên dịch bằng Rust và các mô hình pickle `.bin` của `joblib`/CRF.
3. **`vncorenlp/VnCoreNLP`** (`WordSegmenter.java`, `Utils.java`):
   - *Tiếp thu:* Bộ chuẩn hóa vị trí đặt dấu từ kiểu cũ sang kiểu mới (`oa/oe/uy`), tách từ ghép Longest-Match 4 đến 5 âm tiết, và xử lý ngoại lệ theo ngữ cảnh bằng luật Ripple-Down Rules khai báo (`RDRExceptionRuleDTO`).
   - *Loại bỏ:* Môi trường thực thi JVM `.jar` và bộ từ điển miền tổng quát chiếm nhiều bộ nhớ.
4. **`trungtv/pyvi`** (`ViTokenizer.py`, `ViDiac.py`):
   - *Tiếp thu:* Tách nguyên âm/thanh điệu Telex có lớp bảo vệ (`dd, aa, aw, ee, oo, ow, uw` + `s, f, r, x, j`) đi kèm danh sách trắng thuật ngữ kỹ thuật tiếng Anh (`owasp`, `aws`, `root`, `seed`, `loop`, `hook`, `pool`, `tool`, `food`, `good`, `bool` và bộ bảo vệ số nhiều tiếng Anh).
   - *Loại bỏ:* Các tệp nhị phân pickle của `sklearn_crfsuite`.
5. **`MinishLab/model2vec`** (`distill/inference.py`):
   - *Tiếp thu:* Trọng số token Smooth Inverse Frequency (`SIF`) theo phân bố Zipf `w = sif_coeff / (sif_coeff + p_rank)` (`sif_coeff = 1e-4`) giúp giảm mượt trọng số của các động từ chung tần suất cao.
   - *Loại bỏ:* `torch`, `transformers` và các phần mở rộng Rust.
6. **`huggingface/setfit` + các kho mã nguồn khôi phục dấu dùng mạng nơ-ron:**
   - *Tiếp thu:* Phân tầng cặp câu phát biểu tương phản (dương tính và âm tính khó) cho `bilingual_vi_intent_bench.py`.
   - *Loại bỏ:* Bộ trọng số Seq2Seq trên TensorFlow và PyTorch vi phạm yêu cầu độ trễ CLI ngoại tuyến `< 5ms`.

---

## Quyết định kiến trúc (Nhánh được chọn: Nhánh B — Chắt lọc thuần thư viện chuẩn)

1. **Lõi NLP tiếng Việt thuần thư viện chuẩn (`tools/core/vietnamese_nlp_utils.py`):**
   - Cung cấp `SyllabicAnalysisDTO`, `RDRExceptionRuleDTO`, `is_valid_vietnamese_syllable`, `canonicalize_vietnamese_orthography`, `restore_qa_vietnamese_diacritics` và `resolve_longest_match_rdr` với không một phụ thuộc bên thứ ba nào và độ sâu lồng luồng điều khiển AST `<= 3`.
2. **Tái cấu trúc bộ chuẩn hóa theo RDR (`tools/core/bilingual_intent_normalizer.py`):**
   - Thay thế các nhánh `if/elif` xử lý từ đồng âm lồng sâu bằng tập luật khai báo `RDR_HOMONYM_RULES` kết hợp đối khớp dài nhất (Longest-Match), nhận diện tiếng Việt không dấu chưa từng thấy dựa trên tỷ lệ âm tiết hợp lệ về mặt âm vị học, bảo toàn 100% các trường của `NormalizedIntentDTO`, và lưu đệm kết quả bất biến qua `@lru_cache(maxsize=256)`.
3. **ATIRE BM25 chặn trong `[0, 1]`, bộ hiệu chuẩn và sổ đăng ký 60 skill (`tools/core/bm25_retriever.py`, `tools/core/skill_utterances_registry.py`):**
   - Mở rộng `BM25Index` bằng `score_bounded()` song song với việc giữ nguyên `search()` và `hybrid_search()` cũ, bổ sung `ScoreCalibrator` (`isotonic`, `platt`) và `compute_expected_calibration_error()`, đồng thời đăng ký toàn bộ 57 skill trong chỉ mục cộng thêm 3 skill cục bộ tại `.agent/skills` (`solo`, `super-plan`, `review`) kèm tập câu mẫu song ngữ.
4. **Bộ định tuyến skill lai đã hiệu chuẩn (`tools/core/skill_router.py`):**
   - Khởi tạo trễ singleton `CalibratedUtteranceRouterIndex` an toàn đa luồng (kiểm tra kép với `threading.Lock`) kết hợp bộ kích hoạt từ vựng với điểm câu mẫu top-k BM25 bị chặn + char-ngram, phơi bày thêm `calibrated_confidence` và `matched_utterances` trong khi vẫn giữ nguyên 15 khóa trả về cũ để tương thích ngược và làm phẳng độ sâu lồng AST xuống `<= 3`.
5. **Cổng benchmark phân tầng (`benchmarks/qa_eval/bilingual_vi_intent_bench.py`):**
   - Đánh giá 132 câu lệnh tiếng Việt và pha trộn Việt–Anh phân tầng, ép ngưỡng `--gate`: độ chính xác Top-1 `>= 90.0%`, tỷ lệ dương tính giả từ đồng âm (Homonym FPR) `<= 2.0%`, và độ trễ p95 `< 5.0ms`.

---

## Biện pháp giảm thiểu lỗ hổng

- **Đồng thời và an toàn luồng:** Cơ chế kiểm tra kép `threading.Lock()` bảo vệ việc khởi tạo chỉ mục singleton; toàn bộ đặc tả tuyến, từ điển và luật RDR sử dụng cấu trúc bất biến `tuple` / `MappingProxyType`; `@lru_cache(maxsize=256)` chỉ lưu đệm các đối tượng `NormalizedIntentDTO` đóng băng.
- **Biên dữ liệu và cạn kiệt tài nguyên:** Đầu vào được cắt giới hạn ở `MAX_INPUT_CHARS = 8192`; chuỗi Viterbi giới hạn tối đa `64` token (`K <= 6` ứng viên mỗi âm tiết -> trường hợp xấu nhất vẫn dưới 1 mili-giây); chỉ mục 60 tuyến lưu khoảng 480 câu mẫu ngắn (`< 512KB` RAM).
- **Tương thích ngược:** Mọi trường hiện có trên `NormalizedIntentDTO`, phương thức trên `BM25Index` và khóa trả về của `evaluate_skill_first_trigger()` đều được giữ nguyên vẹn trên toàn bộ 43 phụ thuộc bắc cầu.

---

## Hệ quả và cổng chất lượng

- **Tích cực:** Không phụ thuộc ngoài, độ trễ định tuyến p95 dưới 5ms, luồng điều khiển AST phẳng (`<= 3`), định tuyến câu lệnh song ngữ độ chính xác cao trên cả 60 skill, và các cổng benchmark/mutation đơn điệu (điểm tiêu diệt đột biến trực tiếp `>= 80%` trên toàn bộ module lõi).
- **Ràng buộc:** Mọi skill mới thêm vào `skills_index.json` hoặc `.agent/skills/` cần được khai báo một mục `SkillRouteSpec` tương ứng trong `tools/core/skill_utterances_registry.py` (được kiểm tra cơ học bởi `tests/test_vietnamese_nlp_and_hybrid_router.py`).
