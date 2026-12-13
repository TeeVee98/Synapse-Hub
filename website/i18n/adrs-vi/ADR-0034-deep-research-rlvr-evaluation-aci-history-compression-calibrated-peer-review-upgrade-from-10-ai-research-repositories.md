<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0034: Nâng cấp nghiên cứu chuyên sâu, chấm điểm RLVR, nén lịch sử ACI và đánh giá ngang hàng hiệu chuẩn từ 10 kho nghiên cứu AI

- **Trạng thái:** Đã phê duyệt (đạt chứng nhận DoD)
- **Ngày:** 2026-11-28
- **Kế hoạch nguồn:** `evaluate-and-integrate-10-ai-research-repositori.md`
- **Người quyết định:** Đội ngũ kỹ sư và lõi Agent tự chủ Synapse Hub

---

## Bối cảnh và vấn đề cần giải quyết
### Các file mục tiêu và điểm neo cấu trúc

| Hành động | Đường dẫn file và điểm neo cấu trúc | Phạm vi và trách nhiệm |
|---|---|---|
| `[CREATE]` | `tools/context/history_processor_pipeline.py` (`HistoryProcessorPipeline`) | Pipeline nén lịch sử có thể lắp ghép kiểu SWE-agent (`LastNObservationsProcessor`, `ClosedWindowElisionProcessor`, `CacheControlBreakpointProcessor`, `RegexNoiseFilterProcessor`) + `TrajectoryChooser` chọn trước lượt thử/quỹ đạo tốt nhất |
| `[MODIFY]` | `tools/orchestration/swe_qa_aci.py` (`SweQaAci`) | Bổ sung cổng tiền nộp `review_on_submit()` kiểm tra diff/AST/Clean-POM và cầu nối `compress_history()`, bảo toàn 100% hợp đồng `view_window`/`surgical_edit`/`run_distilled` hiện có |
| `[CREATE]` | `tests/test_history_processor_pipeline.py` | Bộ kiểm thử 4 kịch bản (Tích cực: lược bớt quan sát/điểm ngắt KV/bộ chọn quỹ đạo; Tiêu cực: regex sai/cú pháp nộp lỗi; Biên: lịch sử rỗng/một lượt; CLI `--json`) |
| `[CREATE]` | `tools/reasoning/rlvr_trace_grader.py` (`RLVRTraceGrader`) | Bộ chấm điểm vết suy luận tất định từ Open-R1 + `reasoning-from-scratch` (`format_reward`, `tag_count_reward`, `reasoning_steps_reward`, `cosine_scaled_length_reward`, `ngram_repetition_penalty`, `soft_overlong_penalty`, `compute_grpo_advantages`) + `InferenceScalingController` (`extract_last_boxed`, `self_consistency_vote`, vòng lặp giới hạn `self_refinement_loop`) |
| `[MODIFY]` | `tools/reasoning/dynamic_budget_engine.py` (`DynamicBudgetEngine`) | Bổ sung bộ bảo vệ cấu hình mô hình suy luận kiểu DeepSeek-R1 (`resolve_reasoning_model_profile`: nhiệt độ `[0.5, 0.7]`, `avoid_system_prompt`, ép tiền tố `<think>\n`) + phép đo ước tính phân tích kiểu nanoGPT `estimate_kv_cache_and_flops()` |
| `[CREATE]` | `tests/test_rlvr_trace_grader.py` | Bộ kiểm thử 4 kịch bản (Tích cực: thưởng RLVR/GRPO/bỏ phiếu tự nhất quán/tự tinh chỉnh; Tiêu cực: phát hiện vòng lặp lặp từ & bỏ qua suy nghĩ; Biên: nhóm phương sai bằng 0 & vết rỗng; CLI `--json`) |
| `[CREATE]` | `tools/lint/benchmark_decontaminator.py` (`BenchmarkDecontaminator`) | Bộ phát hiện nhiễm dữ liệu benchmark theo n-gram kiểu Open-R1 (`normalize_string`, `word_ngrams`, `detect_contamination`) + `MetricPerturbationSuite` kiểu GPT-Researcher xác minh độ suy giảm đơn điệu của chỉ số khi cố tình làm hỏng báo cáo |
| `[MODIFY]` | `tools/lint/ai_eval_sentinel.py` (`evaluate_rag_triplet`) | Bổ sung các mũi dò rủi ro đối kháng từ `Prompt-Engineering-Guide` (rò rỉ prompt, jailbreak thoát dấu phân cách, che giấu bằng nhập vai, dấu hiệu xu nịnh/thiên lệch) + kiểm tra căn cứ trích dẫn, giữ nguyên schema điểm RAG cũ |
| `[CREATE]` | `tests/test_benchmark_decontaminator.py` | Bộ kiểm thử 4 kịch bản (Tích cực: phát hiện rò rỉ n-gram & chứng minh nhiễu đơn điệu; Tiêu cực: từ chối prompt tiêm nhiễm/thiếu căn cứ; Biên: văn bản ngắn `< n` & kho văn bản rỗng; CLI `--json`) |
| `[CREATE]` | `tools/context/deep_research_engine.py` (`DeepResearchTree`) | Bộ lập kế hoạch/thực thi nghiên cứu đệ quy `breadth x depth` kiểu GPT-Researcher với trần ngân sách `MAX_CONTEXT_WORDS`, bộ trích xuất khối JSON chịu lỗi, bộ lọc `UsefulnessRubricFilter` 4 mức lấy cảm hứng từ Jev (mức 0 đến 3 chấm điểm từ vựng/bằng chứng ngoại tuyến tất định + cổng tùy chọn), và bộ xếp hạng độ tin cậy `SourceCurator` |
| `[CREATE]` | `tests/test_deep_research_engine.py` | Bộ kiểm thử 4 kịch bản (Tích cực: cây đệ quy/bộ lọc tiêu chí/bộ tuyển nguồn; Tiêu cực: phục hồi JSON sai định dạng & hạ hạng nguồn kém tin cậy; Biên: depth=0/đoạn rỗng/trần ngân sách; CLI `--json`) |
| `[CREATE]` | `tools/design/storm_knowledge_synthesizer.py` (`StormKnowledgeSynthesizer`) | `PersonaGenerator` đa góc nhìn kiểu STORM + bộ theo dõi trích dẫn `[n]` trên `ConversationTurn` + cơ sở tri thức phân cấp Co-STORM `KnowledgeBase` (cây `KnowledgeNode`: `insert_from_outline_string`, `insert_information`, `trim_empty_leaf_nodes`, `merge_single_child_nodes`, `reorganize`, xuất báo cáo kiểm chứng trích dẫn `to_report`) |
| `[CREATE]` | `tests/test_storm_knowledge_synthesizer.py` | Bộ kiểm thử 4 kịch bản (Tích cực: phỏng vấn đa vai trò/sơ đồ tư duy/báo cáo có trích dẫn; Tiêu cực: từ chối trích dẫn mồ côi & nút trùng lặp; Biên: dàn ý rỗng/gộp nút con đơn; CLI `--json`) |
| `[CREATE]` | `tools/orchestration/peer_review_calibrator.py` (`CalibratedPeerReviewer`) | Bộ tiêu chí đánh giá có cấu trúc 10 chiều chuẩn ICLR kiểu AI-Scientist với hiệu chuẩn thiên hướng thận trọng, tổng hợp hội đồng N người đánh giá `synthesize_meta_review`, `NoveltyCheckedIdeaGenerator` khử trùng lặp đối chiếu với `docs/adr/`, và vòng lặp sửa thí nghiệm có giới hạn `ExperimentRepairLoop` (`max_runs`, bắt stderr, bánh cóc chỉ số) |
| `[CREATE]` | `tools/catalogs/prompt_patterns_catalog.json` | Danh mục tinh tuyển từ `Prompt-Engineering-Guide` gồm 18 kỹ thuật prompting, bảng kiểm Context Engineering và bảng tra cứu rủi ro đối kháng – biện pháp giảm thiểu |
| `[CREATE]` | `tests/test_peer_review_calibrator.py` | Bộ kiểm thử 4 kịch bản (Tích cực: đánh giá 10 chiều/tổng hợp meta-review/kiểm tra tính mới/sửa thí nghiệm; Tiêu cực: từ chối ý tưởng trùng & leo thang vượt `max_runs`; Biên: kẹp điểm số/kho lưu trữ rỗng; CLI `--json`) |
| `[MODIFY]` | `tools/lint/agent_canary.py` | Cô lập bộ nhớ đệm tiên quyết đã phê duyệt và cơ chế dự phòng khởi tạo sẵn cho lỗi hồi quy canary ở M3 |
| `[MODIFY]` | `tests/test_ai_agent_eval_hardening.py` | Các assertion hồi quy cho việc chọn bộ nhớ đệm cục bộ trong worktree và phương án dự phòng khi không đọc được cơ sở dữ liệu |

### Bán kính ảnh hưởng và các phụ thuộc hạ nguồn
- **Bên gọi trực tiếp:** `tests/test_cli_smoke.py`, `tests/test_swe_qa_aci.py`, `tests/test_token_reduction_engine.py`, `tests/test_multi_model_gateway.py`, `tests/test_multi_model_orchestration.py`, `tests/test_ai_eval_sentinel.py`, `tests/test_ai_agent_eval_hardening.py`, `tests/test_ai_eval_p0_p2.py`, `tools/core/gates/gate_11_token_reduction.py`, `tools/design/super_plan_engine.py`, `tools/orchestration/multi_model_gateway.py`, `tools/orchestration/__init__.py` (tổng `fan_in`: 12; `transitive_fan_in`: 14; `blast_radius`: 19).
- **Bài kiểm thử hạ nguồn:** 6 bộ kiểm thử hồi quy chuyên biệt mới (`tests/test_history_processor_pipeline.py`, `tests/test_rlvr_trace_grader.py`, `tests/test_benchmark_decontaminator.py`, `tests/test_deep_research_engine.py`, `tests/test_storm_knowledge_synthesizer.py`, `tests/test_peer_review_calibrator.py`) cùng các bộ hiện hữu `tests/test_swe_qa_aci.py`, `tests/test_token_reduction_engine.py`, `tests/test_multi_model_gateway.py`, `tests/test_ai_eval_sentinel.py`, `tests/test_ai_agent_eval_hardening.py`, `tests/test_ai_eval_p0_p2.py`.
- **Rủi ro hồi quy:** Thấp – Trung bình (`fan_in=12`, `cross_boundary=False`) — được kiểm soát chặt bằng phương thức chỉ bổ sung (additive-only) với giá trị mặc định tương thích ngược trên 3 module cũ được sửa đổi (`swe_qa_aci.py`, `dynamic_budget_engine.py`, `ai_eval_sentinel.py`) và thực thi trong git worktree cô lập.

---

---

## Động lực quyết định và các nguyên tắc bất biến
- Nguyên lý nền tảng: "Đọc trước – Lập kế hoạch sau" (`AGENTS.md` §5).
- Nguyên tắc chặn pass ảo (Zero Fake-Passes) và Ma trận kiểm chứng tất định.
- Đồ thị thực thi DAG có cầu chì ngắt theo mốc và bàn giao ngữ cảnh sạch.

---

## Phương án cân nhắc và quyết định kiến trúc
```python
from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional, Sequence, Tuple

UsefulnessLevel = Literal[0, 1, 2, 3]
ReviewDecision = Literal["Accept", "Reject"]
PerturbationKind = Literal[
    "strip_citations", "drop_sources", "inject_contradiction", "truncate_context"
]
RiskCategory = Literal[
    "direct_injection",
    "indirect_injection",
    "prompt_leaking",
    "delimiter_jailbreak",
    "roleplay_obfuscation",
    "sycophancy_bias",
]


@dataclass(frozen=True)
class HistoryCompressionReceiptDTO:
    original_turns: int
    processed_turns: int
    elided_observations: int
    closed_windows_elided: int
    cache_breakpoints_placed: int
    estimated_tokens_before: int
    estimated_tokens_after: int


@dataclass(frozen=True)
class TrajectoryChoiceDTO:
    chosen_index: int
    preselected_indices: Tuple[int, ...]
    scores: Tuple[float, ...]
    rationale: str


@dataclass(frozen=True)
class SubmitReviewReceiptDTO:
    approved: bool
    files_changed: Tuple[str, ...]
    syntax_valid: bool
    clean_pom_valid: bool
    blocking_reasons: Tuple[str, ...] = ()


@dataclass(frozen=True)
class RLVRTraceScoreDTO:
    format_score: float
    tag_count_score: float
    reasoning_steps_score: float
    cosine_length_score: float
    repetition_penalty: float
    overlong_penalty: float
    composite_reward: float
    extracted_answer: Optional[str] = None


@dataclass(frozen=True)
class InferenceScalingResultDTO:
    selected_answer: str
    vote_counts: Dict[str, int]
    consensus_ratio: float
    refinement_rounds: int
    stopped_early_no_gain: bool
    group_advantages: Tuple[float, ...] = ()


@dataclass(frozen=True)
class ReasoningModelProfileDTO:
    model_id: str
    temperature: float
    avoid_system_prompt: bool
    enforce_think_prefix: str
    estimated_kv_cache_mb: float
    estimated_flops_per_token: float


@dataclass(frozen=True)
class ContaminationMatchDTO:
    source_id: str
    benchmark_id: str
    matched_ngrams: int
    overlap_ratio: float
    sample_ngram: str


@dataclass(frozen=True)
class PerturbationAuditDTO:
    perturbation_kind: PerturbationKind
    baseline_score: float
    degraded_scores: Tuple[float, ...]
    is_monotonically_non_increasing: bool
    drop_magnitude: float


@dataclass(frozen=True)
class ScoredEvidenceChunkDTO:
    chunk_id: str
    source_url: str
    text: str
    usefulness_level: UsefulnessLevel
    rubric_score: float
    credibility_score: float


@dataclass(frozen=True)
class ResearchLearningDTO:
    depth: int
    query: str
    learning: str
    citations: Tuple[str, ...]
    usefulness_level: UsefulnessLevel


@dataclass(frozen=True)
class KnowledgeNodeDTO:
    node_id: str
    title: str
    path: Tuple[str, ...]
    citation_ids: Tuple[int, ...]
    summary: str
    children_ids: Tuple[str, ...] = ()


@dataclass(frozen=True)
class PeerReviewRubricDTO:
    reviewer_id: str
    originality: int
    quality: int
    clarity: int
    significance: int
    soundness: int
    presentation: int
    contribution: int
    overall: int
    confidence: int
    decision: ReviewDecision
    strengths: Tuple[str, ...] = ()
    weaknesses: Tuple[str, ...] = ()


@dataclass(frozen=True)
class MetaReviewReceiptDTO:
    reviewer_count: int
    mean_overall: float
    confidence_weighted_overall: float
    calibrated_decision: ReviewDecision
    dissent_detected: bool
    key_weaknesses: Tuple[str, ...] = ()


@dataclass(frozen=True)
class IdeaNoveltyReceiptDTO:
    idea_title: str
    is_novel: bool
    max_similarity: float
    closest_existing_id: Optional[str]
    verdict_reason: str
```

```mermaid
flowchart LR
    M1["M1: HistoryProcessorPipeline\n+ SweQaAci Review Gate (SWE-agent)"] --> M2["M2: RLVRTraceGrader\n+ InferenceScaling + R1 Profile"]
    M2 --> M3["M3: BenchmarkDecontaminator\n+ Perturbation + Eval Risks"]
    M3 --> M4["M4: DeepResearchTree\n+ 4-Level Rubric + Curator"]
    M4 --> M5["M5: StormKnowledgeSynthesizer\n+ Co-STORM MindMap"]
    M2 --> M6["M6: CalibratedPeerReviewer\n+ Novelty + Prompt Catalog"]
    M5 --> M6
```

---

## 3. Đồ thị thực thi DAG nguyên tử (chế độ tuần tự `/solo` — tối đa 3 file / mốc)

### Mốc 1: Nén lịch sử ACI kiểu SWE-Agent, điểm ngắt KV-Cache và rà soát tiền nộp (`SWE-agent`)
- **Mã nút:** `M1` | **depends_on:** `[]`
- **Tầng tính toán:** `[Model: Pro | Thinking: High | Temp: 0.1]`
- **File chỉnh sửa (tối đa 3):** `tools/context/history_processor_pipeline.py`, `tools/orchestration/swe_qa_aci.py`, `tests/test_history_processor_pipeline.py`
- **Tập ghi:** `['tools/context/history_processor_pipeline.py', 'tools/orchestration/swe_qa_aci.py', 'tests/test_history_processor_pipeline.py']`
- **Manifest giao diện định kiểu:**
  - **consumes:** `[]`
  - **produces:** `[{"contract": "HistoryCompressionContract", "fields": {"elided_observations": "int", "cache_breakpoints_placed": "int", "approved": "bool"}}]`
  - **invariants:** `["preserve_system_and_last_n_observations", "closed_window_superseded_views_elided", "review_on_submit_blocks_syntax_or_pom_violations"]`
- **Mục tiêu:** Xây dựng `HistoryProcessorPipeline` kết hợp `LastNObservationsProcessor` (thay các kết quả quan sát cũ bằng `"Old environment output: (n lines omitted)"`), `ClosedWindowElisionProcessor` (lược bớt các khung xem file đã lỗi thời sau khi file đó được mở lại hoặc chỉnh sửa), `CacheControlBreakpointProcessor` (đặt các điểm kiểm tra KV-cache tạm thời một cách tất định), `RegexNoiseFilterProcessor` (lọc bỏ mã màu ANSI/log nhiễu), và `TrajectoryChooser` (tuyển trước các ứng viên hàng đầu và chọn quỹ đạo sửa lỗi điểm cao nhất). Bổ sung thuần mở rộng `review_on_submit()` và `compress_history()` vào `tools/orchestration/swe_qa_aci.py::SweQaAci` mà không thay đổi chữ ký của `view_window`, `surgical_edit` hay `run_distilled`.
- **Cầu chì ngắt (Circuit Breaker):** Tối đa 2 lần sửa | Bảo vệ phạm vi: Dừng nếu chạm file ngoài phạm vi | Rollback: `git checkout -- tools/orchestration/swe_qa_aci.py`
- **Hook khôi phục:** `git checkout -- tools/orchestration/swe_qa_aci.py`
- **Cổng đạt:** `python3 -m pytest tests/test_history_processor_pipeline.py tests/test_swe_qa_aci.py -q`

### Mốc 2: Bộ chấm vết RLVR, lợi thế GRPO, mở rộng suy luận thời điểm chạy và cấu hình DeepSeek-R1 (`open-r1` + `LLMs-from-scratch` + `DeepSeek-R1` + `nanoGPT`)
- **Mã nút:** `M2` | **depends_on:** `[M1]`
- **Tầng tính toán:** `[Model: Pro | Thinking: High | Temp: 0.1]`
- **File chỉnh sửa (tối đa 3):** `tools/reasoning/rlvr_trace_grader.py`, `tools/reasoning/dynamic_budget_engine.py`, `tests/test_rlvr_trace_grader.py`
- **Tập ghi:** `['tools/reasoning/rlvr_trace_grader.py', 'tools/reasoning/dynamic_budget_engine.py', 'tests/test_rlvr_trace_grader.py']`
- **Manifest giao diện định kiểu:**
  - **consumes:** `[{"contract": "HistoryCompressionContract"}]`
  - **produces:** `[{"contract": "RLVRAndScalingContract", "fields": {"composite_reward": "float", "consensus_ratio": "float", "enforce_think_prefix": "str"}}]`
  - **invariants:** `["deterministic_verifiable_rewards_zero_torch", "ngram_loop_repetition_penalized", "r1_temperature_clamped_0_5_to_0_7", "self_refinement_stops_on_zero_gain"]`
- **Mục tiêu:** Xây dựng `RLVRTraceGrader` với các hàm thưởng tất định thuần Python chắt lọc từ `open-r1/src/open_r1/rewards.py` (`format_reward`, `tag_count_reward`, `reasoning_steps_reward`, `cosine_scaled_length_reward`, `ngram_repetition_penalty`, `soft_overlong_penalty`, và hàm tính lợi thế tương đối theo nhóm GRPO `compute_grpo_advantages`) cùng `InferenceScalingController` từ `reasoning-from-scratch` (`extract_last_boxed`, `self_consistency_vote`, vòng lặp có giới hạn `self_refinement_loop` dừng sớm khi mức cải thiện điểm `<= 0`). Bổ sung thuần mở rộng `resolve_reasoning_model_profile()` (nhiệt độ DeepSeek-R1 trong `[0.5, 0.7]`, `avoid_system_prompt`, ép tiền tố `<think>\n`) và `estimate_kv_cache_and_flops()` (đo ước tính phân tích kiểu nanoGPT) vào `DynamicBudgetEngine`.
- **Cầu chì ngắt (Circuit Breaker):** Tối đa 2 lần sửa | Bảo vệ phạm vi: Dừng nếu chạm file ngoài phạm vi | Rollback: `git checkout -- tools/reasoning/dynamic_budget_engine.py`
- **Hook khôi phục:** `git checkout -- tools/reasoning/dynamic_budget_engine.py`
- **Cổng đạt:** `python3 -m pytest tests/test_rlvr_trace_grader.py tests/test_token_reduction_engine.py tests/test_multi_model_gateway.py -q`

### Mốc 3: Bộ chống nhiễm dữ liệu benchmark, bộ kiểm tra nhiễu chỉ số và mở rộng phát hiện rủi ro đối kháng (`open-r1` + `gpt-researcher` + `Prompt-Engineering-Guide`)
- **Mã nút:** `M3` | **depends_on:** `[M2]`
- **Tầng tính toán:** `[Model: Pro | Thinking: High | Temp: 0.1]`
- **File chỉnh sửa (tối đa 3):** `tools/lint/benchmark_decontaminator.py`, `tools/lint/ai_eval_sentinel.py`, `tests/test_benchmark_decontaminator.py`
- **Tập ghi:** `['tools/lint/benchmark_decontaminator.py', 'tools/lint/ai_eval_sentinel.py', 'tests/test_benchmark_decontaminator.py']`
- **Manifest giao diện định kiểu:**
  - **consumes:** `[{"contract": "RLVRAndScalingContract"}]`
  - **produces:** `[{"contract": "DecontaminationAndPerturbationContract", "fields": {"contaminated_count": "int", "is_monotonically_non_increasing": "bool", "risk_categories_flagged": "int"}}]`
  - **invariants:** `["ngram_lookup_deterministic_normalized", "perturbation_proves_monotonic_metric_sensitivity", "preserve_legacy_evaluate_rag_triplet_keys"]`
- **Mục tiêu:** Xây dựng `BenchmarkDecontaminator` (chỉ mục trùng lặp 8-gram đã chuẩn hóa theo mô hình `open-r1/scripts/decontaminate.py` để phát hiện rò rỉ benchmark/prompt/fixture trong ngữ liệu Hub) và `MetricPerturbationSuite` (theo mô hình `gpt-researcher/evals/quality_eval/perturbation.py`, cố ý làm suy giảm chất lượng báo cáo theo 4 trục nhiễu — `strip_citations`, `drop_sources`, `inject_contradiction`, `truncate_context` — và xác minh điểm số giảm đơn điệu để bắt lỗi bộ chấm hỏng). Mở rộng `tools/lint/ai_eval_sentinel.py` theo hướng bổ sung các bộ phát hiện thuộc bảng phân loại rủi ro `Prompt-Engineering-Guide` (rò rỉ prompt, jailbreak thoát dấu phân cách, che giấu qua nhập vai, cờ xu nịnh/thiên lệch) đồng thời giữ nguyên 100% khóa đầu ra và ngưỡng cũ của `evaluate_rag_triplet`.
- **Cầu chì ngắt (Circuit Breaker):** Tối đa 2 lần sửa | Bảo vệ phạm vi: Dừng nếu chạm file ngoài phạm vi | Rollback: `git checkout -- tools/lint/ai_eval_sentinel.py`
- **Hook khôi phục:** `git checkout -- tools/lint/ai_eval_sentinel.py`
- **Cổng đạt:** `python3 -m pytest tests/test_benchmark_decontaminator.py tests/test_ai_eval_sentinel.py tests/test_ai_agent_eval_hardening.py tests/test_ai_eval_p0_p2.py -q`

### Mốc 4: Cây nghiên cứu chuyên sâu đệ quy, bộ lọc tiêu chí hữu ích 4 mức và bộ tuyển nguồn (`gpt-researcher`)
- **Mã nút:** `M4` | **depends_on:** `[M3]`
- **Tầng tính toán:** `[Model: Pro | Thinking: High | Temp: 0.1]`
- **File chỉnh sửa (tối đa 3):** `tools/context/deep_research_engine.py`, `tests/test_deep_research_engine.py`
- **Tập ghi:** `['tools/context/deep_research_engine.py', 'tests/test_deep_research_engine.py']`
- **Manifest giao diện định kiểu:**
  - **consumes:** `[{"contract": "DecontaminationAndPerturbationContract"}]`
  - **produces:** `[{"contract": "DeepResearchEngineContract", "fields": {"learnings_count": "int", "kept_chunks": "int", "words_used": "int"}}]`
  - **invariants:** `["recursive_depth_and_breadth_hard_capped", "max_context_words_never_exceeded", "four_level_usefulness_rubric_beats_topical_filler"]`
- **Mục tiêu:** Xây dựng `DeepResearchTree` (mở rộng truy vấn đệ quy theo `breadth x depth`, trích xuất payload JSON/markdown chịu lỗi, trần ngân sách `MAX_CONTEXT_WORDS`, và tích lũy tri thức kèm `[citation]`), `UsefulnessRubricFilter` (bộ chấm mức độ hữu ích 4 cấp lấy cảm hứng từ Jev: `0=Unrelated`, `1=Topical filler`, `2=Supporting facts`, `3=Direct factual answer` sử dụng chấm điểm mật độ từ vựng/bằng chứng ngoại tuyến tất định cộng tùy chọn chấm qua cổng), và `SourceCurator` (xếp hạng nguồn theo độ uy tín tên miền, tính cập nhật và mật độ bằng chứng).
- **Cầu chì ngắt (Circuit Breaker):** Tối đa 2 lần sửa | Bảo vệ phạm vi: Dừng nếu chạm file ngoài phạm vi | Rollback: `git checkout -- tools/context/deep_research_engine.py tests/test_deep_research_engine.py`
- **Hook khôi phục:** `git checkout -- tools/context/deep_research_engine.py tests/test_deep_research_engine.py`
- **Cổng đạt:** `python3 -m pytest tests/test_deep_research_engine.py -q`

### Mốc 5: Bộ tổng hợp đa góc nhìn theo vai trò và cơ sở tri thức phân cấp Co-STORM (`stanford-oval/storm`)
- **Mã nút:** `M5` | **depends_on:** `[M4]`
- **Tầng tính toán:** `[Model: Pro | Thinking: High | Temp: 0.1]`
- **File chỉnh sửa (tối đa 3):** `tools/design/storm_knowledge_synthesizer.py`, `tests/test_storm_knowledge_synthesizer.py`
- **Tập ghi:** `['tools/design/storm_knowledge_synthesizer.py', 'tests/test_storm_knowledge_synthesizer.py']`
- **Manifest giao diện định kiểu:**
  - **consumes:** `[{"contract": "DeepResearchEngineContract"}]`
  - **produces:** `[{"contract": "StormKnowledgeContract", "fields": {"persona_count": "int", "node_count": "int", "verified_citations": "int"}}]`
  - **invariants:** `["every_inline_citation_maps_to_registered_source", "tree_reorganization_trims_empty_and_merges_single_child", "deterministic_outline_to_report_rendering"]`
- **Mục tiêu:** Xây dựng `StormKnowledgeSynthesizer` kết hợp: (a) `PersonaGenerator` của STORM sinh các góc nhìn QA/kỹ thuật trực giao (`Security Auditor`, `State/DB Architect`, `Boundary QA`, `Reliability SRE`, `End-User Advocate`) và `SimulatedExpertInterview` ghi lại hỏi đáp `ConversationTurn` với trích dẫn nội tuyến `[n]`, và (b) cơ sở tri thức phân cấp Co-STORM `KnowledgeBase` (cây `KnowledgeNode` hỗ trợ `insert_from_outline_string`, `insert_information`, `trim_empty_leaf_nodes`, `merge_single_child_nodes`, `reorganize()`, và hàm `to_report()` có xác minh trích dẫn, đóng lỗi nghiêm ngặt nếu tồn tại tham chiếu `[n]` lơ lửng).
- **Cầu chì ngắt (Circuit Breaker):** Tối đa 2 lần sửa | Bảo vệ phạm vi: Dừng nếu chạm file ngoài phạm vi | Rollback: `git checkout -- tools/design/storm_knowledge_synthesizer.py tests/test_storm_knowledge_synthesizer.py`
- **Hook khôi phục:** `git checkout -- tools/design/storm_knowledge_synthesizer.py tests/test_storm_knowledge_synthesizer.py`
- **Cổng đạt:** `python3 -m pytest tests/test_storm_knowledge_synthesizer.py -q`

### Mốc 6: Đánh giá ngang hàng 10 chiều hiệu chuẩn, phát triển ý tưởng kiểm tra tính mới và danh mục mẫu prompt (`AI-Scientist` + `Prompt-Engineering-Guide`)
- **Mã nút:** `M6` | **depends_on:** `[M2, M5]`
- **Tầng tính toán:** `[Model: Pro | Thinking: High | Temp: 0.1]`
- **File chỉnh sửa (tối đa 3):** `tools/orchestration/peer_review_calibrator.py`, `tools/catalogs/prompt_patterns_catalog.json`, `tests/test_peer_review_calibrator.py`
- **Tập ghi:** `['tools/orchestration/peer_review_calibrator.py', 'tools/catalogs/prompt_patterns_catalog.json', 'tests/test_peer_review_calibrator.py']`
- **Manifest giao diện định kiểu:**
  - **consumes:** `[{"contract": "RLVRAndScalingContract"}, {"contract": "StormKnowledgeContract"}]`
  - **produces:** `[{"contract": "PeerReviewAndCatalogContract", "fields": {"calibrated_decision": "str", "is_novel": "bool", "pattern_count": "int"}}]`
  - **invariants:** `["iclr_ten_dimensions_strictly_range_bounded", "conservative_calibration_rejects_below_threshold", "novelty_check_flags_existing_adr_duplicates", "experiment_loop_bounded_by_max_runs"]`
- **Mục tiêu:** Xây dựng `CalibratedPeerReviewer` theo mô hình `AI-Scientist/ai_scientist/perform_review.py` áp dụng bộ tiêu chí ICLR 10 chiều (điểm thành phần `1..4`, tổng thể `1..10`, độ tin cậy `1..5`, quyết định nhị phân `Accept/Reject`) kèm hiệu chuẩn ngưỡng thận trọng, hàm tổng hợp N người đánh giá có trọng số độ tin cậy `synthesize_meta_review()`, và cảnh báo ý kiến trái chiều; bổ sung `NoveltyCheckedIdeaGenerator` đối chiếu đề xuất mới bằng độ tương đồng n-gram/Jaccard với tiêu đề và tóm tắt hiện có trong `docs/adr/`; bổ sung vòng lặp có giới hạn `ExperimentRepairLoop` (`max_runs`, bắt stderr, sổ cái tiến triển chỉ số); và biên soạn `tools/catalogs/prompt_patterns_catalog.json` lập chỉ mục trọn bộ 18 kỹ thuật của `Prompt-Engineering-Guide`, các nguyên tắc Context Engineering và biện pháp giảm thiểu rủi ro đối kháng.
- **Cầu chì ngắt (Circuit Breaker):** Tối đa 2 lần sửa | Bảo vệ phạm vi: Dừng nếu chạm file ngoài phạm vi | Rollback: `git checkout -- tools/orchestration/peer_review_calibrator.py tools/catalogs/prompt_patterns_catalog.json tests/test_peer_review_calibrator.py`
- **Hook khôi phục:** `git checkout -- tools/orchestration/peer_review_calibrator.py tools/catalogs/prompt_patterns_catalog.json tests/test_peer_review_calibrator.py`
- **Cổng đạt:** `python3 -m pytest tests/test_peer_review_calibrator.py -q`

---

## 4. Ma trận kiểm chứng ("Định nghĩa đề thi ngay trong kế hoạch")

| ID | Kịch bản kiểm thử | Đầu vào / Điều kiện tiên quyết | Đầu ra mong đợi / Assertion | Câu lệnh kiểm chứng |
|---|---|---|---|---|
| **TC-01** | Tích cực + Tiêu cực (lược bớt lịch sử, điểm ngắt KV & `review_on_submit`) | Lịch sử agent 10 lượt gồm 2 cửa sổ file đã bị thay thế; bản vá lỗi cú pháp vs bản vá sạch | Các quan sát cũ bị lược thành chuỗi giữ chỗ; cửa sổ lỗi thời được thu gọn; điểm ngắt KV được đặt; lỗi cú pháp bị `review_on_submit(approved=False)` chặn | `python3 -m pytest tests/test_history_processor_pipeline.py -k "test_history_compression_and_submit_review"` |
| **TC-02** | Tích cực + Biên (thưởng RLVR, lợi thế GRPO & cấu hình DeepSeek-R1) | Vết `<think>...</think><answer>...</answer>` hợp lệ vs vết lặp vòng; `temperature=0.95` trên mô hình R1 | Vết hợp lệ đạt `format_score=1.0`, vết lặp chịu `repetition_penalty < 0`; tổng lợi thế GRPO xấp xỉ `~0.0`; cấu hình R1 kẹp nhiệt độ về `0.7` & ép tiền tố `<think>\n` | `python3 -m pytest tests/test_rlvr_trace_grader.py -k "test_rlvr_rewards_grpo_and_r1_profile"` |
| **TC-03** | Tích cực + Nhiễu + Bảo mật (chống nhiễm 8-gram & chứng minh chỉ số đơn điệu) | Tập đánh giá dùng chung một chuỗi 8-gram với tập huấn luyện; báo cáo RAG sạch bị làm hỏng qua 4 bước nhiễu; chuỗi tiêm thoát dấu phân cách | Bộ chống nhiễm đánh dấu chính xác `ContaminationMatchDTO`; kiểm toán nhiễu khẳng định `is_monotonically_non_increasing=True`; `ai_eval_sentinel` gắn cờ `delimiter_jailbreak` | `python3 -m pytest tests/test_benchmark_decontaminator.py -k "test_decontamination_perturbation_and_risks"` |
| **TC-04** | Tích cực + Biên (cây nghiên cứu sâu, bộ lọc 4 mức hữu ích & trần ngân sách) | `breadth=2, depth=2`, `max_context_words=200`, pha trộn đoạn viết lan man đúng chủ đề vs đoạn trả lời thực tế trực tiếp | Đoạn bằng chứng trực tiếp đạt `usefulness_level=3` cao hơn đoạn lan man (`1`); tổng số từ giữ lại `<= 200`; khối JSON sai định dạng được phục hồi tất định | `python3 -m pytest tests/test_deep_research_engine.py -k "test_deep_research_rubric_and_budget"` |
| **TC-05** | Tích cực + Tiêu cực (tổng hợp vai trò STORM, tái cấu trúc MindMap & kiểm toán trích dẫn) | Chủ đề đặc tả + 4 nguồn bằng chứng + dàn ý chứa nút lá rỗng, chuỗi nút con đơn và trích dẫn lơ lửng `[99]` | `reorganize()` tỉa nút lá rỗng và gộp nút con đơn; báo cáo hợp lệ hiển thị `[1]..[4]`; trích dẫn lơ lửng `[99]` ném/gắn cờ lỗi toàn vẹn trích dẫn | `python3 -m pytest tests/test_storm_knowledge_synthesizer.py -k "test_storm_mindmap_and_citation_integrity"` |
| **TC-06** | Tích cực + Tiêu cực + CLI (`--json`) (tổng hợp meta-review ICLR, tính mới ADR & danh mục prompt) | 3 phiếu đánh giá (1 phiếu trái chiều), đề xuất ADR trùng lặp vs đề xuất mới, kiểm tra schema danh mục | `synthesize_meta_review` tính điểm tổng thể theo trọng số độ tin cậy & bật `dissent_detected=True`; ADR trùng bị đánh dấu `is_novel=False`; danh mục nạp đủ 18 kỹ thuật; CLI `--json` thoát mã 0 | `python3 -m pytest tests/test_peer_review_calibrator.py -k "test_peer_review_novelty_and_catalog"` |

---

## 5. Tự phản biện ba lỗ hổng và biện pháp giảm thiểu

1. **Lỗ hổng 1 (ReDoS và mất ngữ cảnh trong `HistoryProcessorPipeline` và `ai_eval_sentinel.py`):**
   - *Rủi ro:* Biểu thức chính quy không giới hạn do người dùng truyền vào `RegexNoiseFilterProcessor` hoặc các regex phát hiện jailbreak mở rộng trong `ai_eval_sentinel.py` có thể gây quay lui thảm họa trên log dài, hoặc việc lược bớt quan sát quá mạnh có thể xóa nhầm stack trace lỗi đang xử lý hoặc system prompt.
   - *Giảm thiểu:* Chỉ dùng các mẫu regex thời gian tuyến tính neo rõ/không lồng lặp với chiều dài dòng giới hạn (`<= 4096` ký tự mỗi đoạn), kiểm tra biên dịch regex tùy chỉnh có bắt lỗi tường minh, và áp đặt bất biến trong `HistoryProcessorPipeline` tuyệt đối không lược bỏ lượt `0` (lệnh hệ thống/đề bài) hay `N >= 1` quan sát gần nhất.
2. **Lỗ hổng 2 (Gian lận điểm chỉ số âm thầm và cảnh báo nhiễm dương tính giả trong `RLVRTraceGrader` & `BenchmarkDecontaminator`):**
   - *Rủi ro:* Vết suy luận có thể đánh lừa `reasoning_steps_reward` bằng cách lặp vô hạn `"Step 1:"`, hoặc `BenchmarkDecontaminator` với `n` quá nhỏ (ví dụ `n < 5`) có thể gán nhầm câu chữ khuôn mẫu vô hại thành rò rỉ benchmark.
   - *Giảm thiểu:* Ghép `reasoning_steps_reward` cùng `ngram_repetition_penalty` và `cosine_scaled_length_reward` để phần đệm lặp lại luôn kéo giảm `composite_reward`; giữ mặc định `ngram_size=8` (ngưỡng sàn tối thiểu `5`) và báo cáo mẫu n-gram khớp kèm tỷ lệ chồng lấp phục vụ phân loại kiểm toán; xác minh độ nhạy theo chiều của bộ chấm bằng `MetricPerturbationSuite`.
3. **Lỗ hổng 3 (Trích dẫn lơ lửng, đệ quy vô hạn và đứt gãy bên gọi hạ nguồn ở `fan_in=12`):**
   - *Rủi ro:* `DeepResearchTree` hoặc `ExperimentRepairLoop` có thể rơi vào vòng lặp đệ quy/thử lại không dừng, `StormKnowledgeSynthesizer` có thể sinh trích dẫn `[n]` không có nguồn gốc, hoặc các sửa đổi trên `swe_qa_aci.py`, `dynamic_budget_engine.py` và `ai_eval_sentinel.py` có thể làm vỡ 12 bên gọi trực tiếp.
   - *Giảm thiểu:* Chặn cứng `depth <= 4`, `breadth <= 5`, `MAX_CONTEXT_WORDS` và `max_runs <= 5`; xác thực mọi tham chiếu `[n]` với danh sách ID nguồn đã đăng ký trước khi kết xuất `to_report()`; giữ toàn bộ chỉnh sửa ở 3 file cũ ở dạng thuần bổ sung với mặc định tương thích ngược; triển khai trong git worktree cô lập được bảo vệ bởi cả bộ pytest cũ lẫn mới và `verify_all.py --mode hub --tier impact`.

---

## 6. Ma trận khôi phục và chuyển trạng thái (bảo vệ không gián đoạn)

| Pha | Kịch bản kích hoạt | Biện pháp giảm thiểu / Chế độ song song | Câu lệnh khôi phục |
|---|---|---|---|
| **M1 Lịch sử ACI & cổng tiền nộp** | Hồi quy trong `test_swe_qa_aci.py` hoặc hỏng theo dõi cửa sổ | `history_processor_pipeline.py` mới được cô lập riêng; các phương thức cũ của `SweQaAci` (`view_window`, `surgical_edit`, `run_distilled`) giữ nguyên | `git checkout -- tools/orchestration/swe_qa_aci.py` |
| **M2–M3 RLVR, cấu hình R1 & chống nhiễm** | Hồi quy trong `test_token_reduction_engine.py` hoặc sai lệch ngưỡng `test_ai_eval_sentinel.py` | Chỉ thêm phương thức hỗ trợ bổ sung; phán quyết cũ của `DynamicBudgetEngine.resolve_budget` và `evaluate_rag_triplet` giữ nguyên vẹn | `git checkout -- tools/reasoning/dynamic_budget_engine.py tools/lint/ai_eval_sentinel.py` |
| **M4–M6 Cây nghiên cứu, STORM & Peer Review** | Điểm đột biến `< 80%`, lỗi xác thực schema hoặc lỗi lint danh mục | 100% module và file JSON danh mục tạo mới cô lập; không sửa đổi file runtime cũ nào | `git checkout -- tools/context/deep_research_engine.py tools/design/storm_knowledge_synthesizer.py tools/orchestration/peer_review_calibrator.py tools/catalogs/prompt_patterns_catalog.json` |

---

## 7. Chuyển giao thực thi và thu hoạch kế hoạch

- **Chế độ thực thi:** Đơn agent tuần tự (`/solo`) — Một phiên duy nhất, một mức mô hình/suy luận khuyến nghị; thực thi tuần tự các mốc `M1 -> M2 -> M3 -> M4 -> M5 -> M6`. KHÔNG tạo worker `swarm` hay chạy subagent song song.
- **Mô hình và mức suy luận khuyến nghị:** `Gemini 4 Neon (High)` — Gói nâng cấp kiến trúc Tier-2 gồm 16 file bao phủ nén lịch sử ACI, thưởng kiểm chứng được RLVR, kiểm thử nhiễu chỉ số, nghiên cứu sâu đệ quy, tổng hợp tri thức STORM và đánh giá ngang hàng hiệu chuẩn; mức suy luận cao giúp ngăn chặn kẽ hở gian lận chỉ số, lỗi ReDoS và hồi quy bên gọi.
- **Cô lập Worktree (bắt buộc do có diff đang mở song song trên `main`):**
  ```bash
  agent-qa worktree create --agent-id evaluate-and-integrate-10-ai-research-repositori --plan .synapse/plans/evaluate-and-integrate-10-ai-research-repositori.md
  ```
- **Bàn giao ngữ cảnh sạch:**
  ```bash
  # Interactive single-agent handoff:
  # "Read .synapse/plans/evaluate-and-integrate-10-ai-research-repositori.md and execute sequentially via /solo (single-agent mode, no swarm workers)"
  # Mechanical closed-loop verification runner:
  agent-qa solo --from-plan .synapse/plans/evaluate-and-integrate-10-ai-research-repositori.md --json
  ```
- **Quy trình vá vi phẫu:** Chỉ sửa đúng các khối mục tiêu khi có phản hồi kèm cập nhật Changelog; cấm tái tạo lại toàn bộ file.
- **Hook thu hoạch kế hoạch:** Sau khi vượt qua đủ 11 cổng chất lượng DoD (`python3 tools/core/verify_all.py --mode hub --tier impact`) và đạt tỷ lệ tiêu diệt đột biến theo phạm vi diff `>= 80%`, chạy `agent-qa harvest-plan --file .synapse/plans/evaluate-and-integrate-10-ai-research-repositori.md` để xuất ADR vào `docs/adr/` và dọn bản nháp tạm trong `.synapse/plans/`.

---

## Bằng chứng thực thi

Toàn bộ sáu mốc triển khai đều vượt qua xác minh Red, Green và Purple trong một worktree cô lập duy nhất.
Phiên đánh giá chặt trên toàn bộ diff đã phê duyệt thay đổi với 0 phát hiện lỗi.

| Mốc | Năng lực | Đột biến trực tiếp theo phạm vi diff |
|---|---|---:|
| M1 | Lịch sử ACI và rà soát tiền nộp | 100.0% (40/40) |
| M2 | RLVR và mở rộng suy luận | 87.5% (35/40) |
| M3 | Kiểm toán benchmark và bộ chấm | 91.9% (34/37) |
| M4 | Nghiên cứu ngoại tuyến | 100.0% (20/20) |
| M5 | Tổng hợp tri thức STORM | 90.0% (18/20) |
| M6 | Đánh giá ngang hàng hiệu chuẩn | 100.0% (20/20) |

Cổng impact của Hub đã chạy đạt 111 bài kiểm thử trên 11 bộ test và ghi nhận chín cổng đạt trực tiếp, một cổng đạt theo heuristic tĩnh, và một cổng hiệu năng được bỏ qua.
Cổng hiệu năng bỏ qua vì Hub không có tạo tác kiểm thử tải HTTP.
Nguyên tắc bất biến 16 đã đạt.

Bản sửa bộ nhớ đệm canary được phê duyệt riêng đã đạt bốn bài kiểm thử trọng tâm, bao gồm bài hồi quy hiện có yêu cầu toàn bộ tám vector đều tự phục hồi.

---

## Hệ quả và cam kết đảm bảo
- **Tích cực:** Hợp đồng giao diện được niêm phong chặt chẽ, bán kính ảnh hưởng không gây hồi quy, thực thi lặp lại an toàn.
- **Tiêu cực / Ràng buộc:** Bắt buộc tuân thủ nghiêm ngân sách mốc nguyên tử (`<= 3` file) và các hợp đồng kiểu dữ liệu.
---

## Hiệu chuẩn kế hoạch và phân tích độ trôi lệch
- **Điểm chính xác file theo kế hoạch:** 100.0%
- **Tỷ lệ trôi lệch file kế hoạch:** 0.0
- **Điểm chính xác hợp đồng ngữ nghĩa:** 100.0%
- **Tỷ lệ trôi lệch hợp đồng ngữ nghĩa:** 0.0
- **Điểm chính xác tổng hợp của kế hoạch:** 100.0%
- **File ngoài kế hoạch (0):** Không có (chính xác 100% theo kế hoạch)
