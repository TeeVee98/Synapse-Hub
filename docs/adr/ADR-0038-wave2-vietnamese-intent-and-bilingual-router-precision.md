<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0038: Wave 2 Vietnamese Intent Detection, Bilingual Router Disambiguation, and Held-Out Evaluation

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-11-29
- **Source Plan:** `.synapse/plans/skill-audit-wave2-router-vi.md`
- **Deciders:** Synapse Hub Autonomous Agent Core & Engineering Team
- **Builds On:** `docs/adr/ADR-0028-stdlib-vietnamese-nlp-and-calibrated-utterance-routing.md`

---

## Context

The repository skill audit (`docs/reports/skill-audit-2026-11-29.vi.md`) confirmed `64/64` exact slash-command routing (`/<id>` across 57 indexed skills + 7 `.agent/skills` workflows), but exposed systemic precision drops on natural-language Vietnamese prompts (`26/64` exact, `15/64` wrong/sibling ID, `23/64` unselected):

1. **Pre-Scoring `INQUIRY` Misclassification (`15/23` Drops):** Natural Vietnamese engineering verbs (`tách`, `cách ly`, `định vị`, `khóa`, `rút gọn`, `thu hẹp`, `đối soát`, `đọc diff`, `truy ngược`, `đóng`, `lưu`, `phân shard`, `soạn`, `biên dịch`, `kiểm toán`, etc.) were absent from `classify_intent` patterns, dropping actionable tasks as `INQUIRY` before route scoring.
2. **Polysemy Collisions & Accented-VI Telex Mangling:** Unconditional lexicon expansions caused cross-domain hijacking (`đăng nhập` pulling `mobile-appium-som` into auth sessions, `giả lập mạng` pulling CWV throttling into API mocking, `tạo dữ liệu`/`dữ liệu` pulling PostgreSQL seeding and Excel validation into synthetic data generation, `rà soát` pulling BRD spec review into repo audit), while Telex expansion corrupted English `"test"` into `"tét"` inside already-accented Vietnamese sentences.
3. **Stale Registry Metadata & Scoring Dilution:** `tools/core/skill_utterances_registry.py` still declared `60-Skill` / `3 local .agent/skills workflows` instead of `64` routes, concatenated bilingual text diluted single-language BM25/n-gram scores, and file-present ranking previously ignored calibrated utterance similarity.

---

## Decision

We adopt **Branch B — Intent + RDR Lexicon + 64-Route Utterance Disambiguation + Dual-Leg Scoring Fusion + Independent Held-Out Benchmark**, strictly preserving zero external dependencies (pure Python stdlib):

1. **Intent Classification with Conceptual Inquiry Guard (`tools/core/skill_router.py`):** Expand accented and unaccented Vietnamese action/diagnostic verb coverage with `_IMPERATIVE_DIAGNOSTIC_LEAD` and `_CONCEPTUAL_INQUIRY_GUARD_RE` so conceptual inquiries (`What is a test?`, `là gì`, `như thế nào`, `giải thích`, `tại sao`) remain strictly `INQUIRY`.
2. **Ripple-Down Rules (RDR) Domain Lexicon & Accented-VI Telex Guard (`tools/core/bilingual_intent_normalizer.py`):** Add multi-word Vietnamese technical phrases across all 11 domains and 7 Hub workflows, enforce 7 contextual RDR homonym guards, and pass `expand_guarded_telex=not has_raw_diacritics` so accented Vietnamese preserves English tokens (`test`, `rest`, `list`) while unaccented Telex continues working.
3. **64-Route Registry & Dual-Leg File-Less / File-Present Fusion (`tools/core/skill_utterances_registry.py`, `tools/core/skill_router.py`):** Update registry documentation to 64 routes, disambiguate contrastive utterances across the 15 confused pairs and 7 workflows, upgrade `CalibratedUtteranceRouterIndex.match_routes(..., raw_query=...)` to dual-leg canonical+raw scoring, fuse utterance confidence into `_rank_file_matched_candidates`, and export `ViEvalCaseDTO` and `ViRouterEvalSummaryDTO`.
4. **Independent Held-Out Vietnamese Evaluation Suite (`tests/core/test_skill_router_vi_eval.py`):** Establish a 75-case held-out benchmark (64 fresh paraphrases with 0/64 verbatim appendix overlap + 11 inquiry/unknown-slash/empty controls) asserting `exact_accuracy >= 0.75`, `effective_accuracy >= 0.88`, `100%` true-negative rejection, and `64/64` slash accuracy across both file-less and file-present modes.

---

## Consequences

- **Positive:**
  - Held-out file-less accuracy improved from **40.62% exact / 45.31% effective** (`ddae98f`) to **92.19% exact / 95.31% effective** (`59/64` exact, `2` acceptable siblings, `11/11` true-negative rejections).
  - Held-out file-present accuracy improved from **50.00% exact / 54.69% effective** to **95.31% exact / 98.44% effective** (`61/64` exact, `2` acceptable siblings, `0` false abstentions, `11/11` true-negative rejections).
  - Verified with `88 passed` across router/bilingual/workflow suites, live mutation scores **90.0%** (`skill_router.py`, 18/20 killed) and **100.0%** (`bilingual_intent_normalizer.py`, 1/1 killed), `CERTIFIED_PURPLE` (`0` findings), `/review --strict --strict-solo` (`APPROVED`, `100%` plan reconciliation & provenance), and `verify_all.py --mode hub --tier impact` (`100% DoD COMPLIANT`).
- **Trade-offs:** Adding future skills or workflows requires keeping `SKILL_ROUTE_SPECS`, RDR homonym guards, and `HELD_OUT_POSITIVE_CASES` aligned so the held-out suite stays balanced across all routes without memorizing benchmark prompts.
