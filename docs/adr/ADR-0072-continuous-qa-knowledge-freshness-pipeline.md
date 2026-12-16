<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0072: Continuous Global QA Knowledge Freshness Pipeline

- **Status:** Accepted
- **Date:** 2026-12-16
- **Author:** Thế Vị (@TeeVee98)
- **Deciders:** Synapse Hub Core Architecture

## Context

Synapse Hub maintains 51 domain QA skills across 11 testing disciplines (`skills_index.json`). While existing closed-loop mechanisms (`nightly_evolution.yml`, `self_evolving_loop.py`, `rule_harvester.py`, `qa_instinct_vault.py`, `federated_knowledge_lake.py`) continuously evolve internal rules from project telemetry, the Hub lacked a systematic, fail-closed pipeline to keep skill knowledge aligned with rapidly evolving global QC/QA standards, testing frameworks, and live documentation without bloating static prompts or introducing supply-chain prompt-injection risks.

## Decision

Adopt a **2-Tier Knowledge Architecture** backed by a 5-component, 100% Python stdlib **Continuous QA Knowledge Freshness Pipeline**:

1. **Static Core vs. Live Runtime Docs Separation:**
   - Slow-changing methodologies, standards, and architectural invariants remain in versioned `SKILL.md` files with optional freshness metadata (`upstream_refs`, `baseline_version`, `last_verified`, `freshness_ttl_days`) validated by `tools/lint/validate_skills_schema.py` (`--check-freshness`).
   - Fast-changing framework APIs and documentation endpoints (`live_docs_url` / `llms.txt`) are registered in `docs/knowledge_sources.json` (22 curated sources across all 11 domains) and exposed via read-only MCP resources (`synapse://knowledge/sources` and `synapse://knowledge/freshness`) in `tools/mcp/mcp_resources.py`.
2. **Zero-Token Global QA Radar (`tools/hub/qa_radar.py`):**
   - Deterministically monitors allowlisted HTTPS GitHub Releases, Atom/RSS feeds, and `llms.txt` digests using ETag/tag/SHA-256 diffing, strict SSRF/private-IP blocking, bounded synchronous exponential backoff (`max_retries=2`), and atomic state persistence in `.synapse/runtime/qa_radar_state.json`.
   - Consumes zero LLM tokens when upstream state is unchanged and supports `--offline-fixtures` for hermetic CI testing.
3. **Fail-Closed Anti-Poisoning Synthesizer & AI Editorial Council (`tools/hub/knowledge_synthesizer.py`, `tools/hub/knowledge_editorial_council.py`):**
   - Treats all upstream release text as untrusted data inside strict `<UNTRUSTED_UPSTREAM_DATA>` delimiters.
   - Runs a 4-step editorial loop: (1) Read & Compare against current `SKILL.md`, (2) Senior QA Lead Critique & Noise Filter (reusing `multi_model_gateway.py` and `CriticRubricEvaluator`, automatically skipping minor typo/dependency noise as `SKIP_NOISE`, with deterministic offline fallback when no LLM API key is configured), (3) Rewrite + 4-Gate Fail-Closed Self-Exam (`skillspector.py` 71-vector anti-poisoning & Unicode steganography, Agent Skills schema & unproven-claim rejection, allowlisted HTTPS citation grounding, and `<= 3200`-token non-bloat ceiling), and (4) Risk-Tiered Autonomy Routing (`level_a` default Draft PR for 1-click human approval; opt-in `level_b` autopilot strictly limited to `UPGRADE_LOW_RISK` batches that pass 100% of gates and the monotonic `eval_runner` ratchet, while `UPGRADE_HIGH_RISK` always requires human Draft PR approval).
4. **Bottom-Up Field Learning Promotion (`tools/hub/knowledge_promoter.py`):**
   - Queries `FederatedKnowledgeLake` for cross-project consensus instincts (`confidence >= 0.85`, `occurrences >= 3`), scrubs credentials/tokens/emails/private IPs/internal URLs deterministically (`redact_sensitive_payload`), gates redacted guidance through `skillspector.py`, and emits Draft-PR-ready proposals.
5. **Two-Job Least-Privilege CI Orchestration:**
   - `.github/workflows/weekly_qa_radar.yml` isolates read-only scan/synthesis/verification (Job 1) from Draft PR creation (`gh pr create --draft`) + Telegram digest notification (Job 2), using immutable 40-char SHA-pinned GitHub Actions.
   - `.github/workflows/monthly_skill_canary.yml` runs monthly freshness TTL, anti-poisoning, and suite verification against latest verification tooling.

## Consequences

- **Positive:** Keeps Synapse Hub skills continuously aligned with global QA/QC standards and framework releases at near-zero idle token cost while preserving 100% backward compatibility across all 27 downstream callers of `validate_skills_schema.py` and `mcp_resources.py`.
- **Negative / Trade-offs:** Weekly Draft PRs require a human maintainer review click before merging (deliberate anti-poisoning security boundary).
- **Mitigation:** Single weekly PR cadence + Telegram digest avoids notification fatigue while guaranteeing zero unreviewed external text enters `skills/`.
