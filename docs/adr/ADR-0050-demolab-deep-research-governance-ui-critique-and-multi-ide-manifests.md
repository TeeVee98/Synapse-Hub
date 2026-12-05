<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0050: Clean-Room Adoption of Deep Research Governance, Conflict-Aware STORM Synthesis, Mechanical UI Critique & Multi-IDE Plugin Manifests

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-05
- **Decision Tier:** Tier 2 (`DEEP_SUPER_PLAN`, `risk_score=0.40`, `fan_in=61`, `transitive_fan_in=79`, `blast_radius=106`)
- **Provenance:** 100% clean-room MIT Python 3.10+ stdlib architectural adoption inspired by `google-gemini/demolab` (commit `6a5e364`) without copying third-party text or adding a 52nd domain skill.

## Context

Synapse Hub's offline pre-plan research pipeline (`tools/context/deep_research_engine.py`, `tools/design/storm_knowledge_synthesizer.py`, `tools/design/super_plan_engine.py`), static UI gate (`tools/design/mechanical_ui_gate.py`), and IDE discovery layer previously lacked:
1. Proportional research fan-out governance (`<= 2` tracks for narrow queries, `3..5` for broad topics, `2..3` cap on slow/thinking models), bounded `8..12` step budgets with partial-finding preservation, straggler cancellation, primary-source authority preference (`primary_official` / `primary_pdf`), verbatim `raw_quote` retention, and `<= 1` targeted follow-up pass.
2. Conflict-transparent STORM synthesis detecting numeric value mismatches and positive/negative polarity contradictions across cited sources, paired with a concise 2-sentence executive summary and an explicit `## Unresolved` section.
3. Static `WARN`-level CSS/typography hygiene rules in `MechanicalUIGate` (`transition-all-antipattern`, `missing-reduced-motion`, `excessive-font-families`, `tiny-font-size`).
4. First-class multi-IDE plugin discovery manifests for Antigravity (`.agents/plugins/marketplace.json`), OpenAI Codex (`.codex-plugin/plugin.json`), and Cursor (`.cursor-plugin/plugin.json`) wired into atomic version synchronization and rollback.

## Decision

1. **Governed Deep Research (`tools/context/deep_research_engine.py`):** Added `ResearchTrackSpecDTO`, `ResearchTrackOutcomeDTO`, `plan_research_tracks`, `classify_source_tier`, `primary_authority_score`, and `DeepResearchTree.research_governed` while preserving legacy `DeepResearchTree.research()` and `SourceCurator.credibility_score()`.
2. **Conflict-Aware STORM Synthesis (`tools/design/storm_knowledge_synthesizer.py`):** Added `SourceConflictDTO`, `detect_source_conflicts`, `build_top_line_summary`, and opt-in `include_executive_summary` / `remaining_gaps` rendering `## Executive Summary` and `## Unresolved` while keeping legacy `to_report()` and `node_count == 6` intact.
3. **Model-Aware Pre-Plan Wiring (`tools/design/super_plan_engine.py`):** Extended `WorkflowResearchCueDTO` with trailing defaults, consulted `ModelRegistry.supports_thinking` to cap broad research fan-out on thinking models, and surfaced governance and unresolved metrics in `_format_pre_plan_research_block`.
4. **Mechanical UI Critique (`tools/design/mechanical_ui_gate.py`):** Added `UiCritiqueFindingDTO` and 4 `WARN`-only CSS/typography rules (`transition-all-antipattern`, `missing-reduced-motion`, `excessive-font-families`, `tiny-font-size`) with zero regressions on clean HTML.
5. **Multi-IDE Plugin Manifests & Atomic Version Sync (`.agents/plugins/marketplace.json`, `.codex-plugin/plugin.json`, `.cursor-plugin/plugin.json`, `tools/core/check_version_sync.py`, `tools/core/bump_version.py`):** Added MIT-licensed manifests attributing `Thế Vị (@TeeVee98)`, `PluginManifestSyncResultDTO`, `check_multi_ide_plugin_manifests`, and `update_marketplace_manifest_version` with `ORIGINAL_SNAPSHOTS` atomic rollback protection.

## Invariants Preserved

- **51-Skill Lockfile Invariant:** Exact `51/51` domain skills preserved in `skills_index.json`, `skills_manifest.json`, and `skills-lock.json`.
- **100% Offline Pure Stdlib:** Zero external runtime dependencies and zero network calls during tests or verification.
- **English-Only & UTF-8 No BOM:** Verified via `tools/lint/invariant_checker.py --rule 16` and `tools/core/gates/gate_01_utf8.py`.
- **Backward Compatibility:** All legacy callers (`DeepResearchTree.research`, `SourceCurator.credibility_score`, `StormKnowledgeSynthesizer.synthesize`, `MechanicalUIGate.audit_html_content`) pass unmodified.

## Verification Evidence

- Milestone TDD Red -> Green HMAC receipts certified sequentially across `M1..M7`.
- Live dynamic mutation testing `>= 80.0%` via `tools/orchestration/solo_runner.py --mutation`.
- Full Hub Impact DoD (`python3 tools/core/verify_all.py --mode hub --tier impact`), 30/30 version sync targets (`python3 tools/core/check_version_sync.py`), and 51/51 skill schema/parity suites verified green.
