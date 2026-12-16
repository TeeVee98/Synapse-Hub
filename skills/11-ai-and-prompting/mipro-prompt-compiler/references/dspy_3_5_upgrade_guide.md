<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# DSPy 3.5.0 Upgrade, Graduated Modules & Multimodal History Reference

> **Source:** [DSPy 3.5.0 Release](https://github.com/stanfordnlp/dspy/releases/tag/3.5.0)

## 1. Key Breaking & Architectural Changes (3.4.x -> 3.5.0)
- **Re-Evaluate Compiled Prompts:** DSPy 3.5.0 changes internal prompt templates, defaults, and LM adapter internals. Never carry forward frozen compiled prompt JSONs from 3.4.x without re-running the evaluation suite and verifying monotonic score parity.
- **Graduated Core Modules:** `dspy.RLM`, `dspy.Flex`, and `dspy.GEPA` are now stable first-class modules (no longer experimental).
- **ReAct Consolidation:** `ReActV2` replaces legacy `ReAct` directly under `dspy.ReAct` with structured tool schemas.
- **Native Multimodal & Conversation State:** `dspy.Image` (`dspy.Image.from_file(...)`) and `dspy.History(messages=[...])` provide typed multi-turn and visual inputs inside `dspy.Signature` definitions.

## 2. QA Verification Checklist for DSPy 3.5.0 Programs
1. **Multi-Turn Consistency:** Assert `dspy.History` preserves prior turn facts without leaking system instructions across turns (`LLM07`).
2. **Visual Grounding:** Test `dspy.Image` signatures with both positive evidence screenshots and mismatched/blank images (verifying abstention rather than hallucination, `LLM09`).
3. **Budget & Consumption Guard (`LLM10`):** Cap `max_tokens` and optimizer trial counts when compiling with `dspy.MIPROv2` or `dspy.GEPA`.

See runnable example: [dspy_35_multimodal_history_eval.py](../examples/dspy_35_multimodal_history_eval.py).
