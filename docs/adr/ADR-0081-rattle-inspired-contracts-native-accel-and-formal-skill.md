<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0081: Rattle-Inspired Contract Verification, Optional Native Accelerator Seam, and Formal QA Skill

- **Status:** Accepted
- **Date:** 2026-12-21
- **Authors:** Thế Vị (@TeeVee98) & Synapse Hub Engineering
- **Related Plan:** `.synapse/plans/implement-3-rattle-inspired-leverage-directions.md`

## Context

Anthropic released **Rattle** (`anthropics/rattle`) on 2026-12-17 as an open-source research preview demonstrating Rust-like systems programming with embedded formal contracts (`requires`/`ensures`) checked down to x86-64 Linux machine bytes via the AnTT proof assistant.

Direct conversion of Synapse Hub to Rattle is blocked for three concrete reasons:
1. **Platform constraints:** Rattle targets x86-64 Linux (AVX2) only; it does not run natively on macOS (including Apple Silicon), Windows, or ARM64.
2. **Production readiness:** Rattle is explicitly an unmaintained, unaudited research preview and must not be used in production.
3. **Architecture & ecosystem:** Synapse Hub comprises 915 Python files (~365,880 lines), Node.js CLI bridges, and dynamic QA integrations (Playwright, Pytest, OpenPyXL, Pillow, MCP, SQLite) with `pyproject.toml::dependencies = []`. Rattle omits a package registry and restricts traditional FFI.

## Decision

Adopt three pragmatic, cross-platform engineering directions inspired by Rattle without rewriting the Hub or adding mandatory runtime dependencies:

1. **Contract-First Verification in Python (Stdlib-First):**
   - Introduce `tools/core/contract_verifier.py` providing `@requires`, `@ensures`, `ContractViolationError`, `ContractCheckResultDTO`, `PropertyFuzzReportDTO`, and a deterministic seeded stateful property runner (`verify_state_machine_invariants`).
   - Bind backward-compatible invariant postconditions onto `tools/core/state_machine.py` (`StateMachine`), monotonic stage-evidence checks onto `tools/core/fsm_enforcer.py` (`FsmEnforcer`), and an opt-in Rule 19 check onto `tools/lint/invariant_checker.py`.
   - Expose `hypothesis>=6.100.0` solely as an optional extra (`[project.optional-dependencies] contracts`), keeping `pyproject.toml::dependencies = []`.

2. **Optional Rust/PyO3 Native Accelerator Seam with Byte-Identical Pure-Python Fallback:**
   - Introduce `tools/context/native_accel.py` as a lazy dispatch seam for `_synapse_native` (`strip_comments_and_strings_fast`, `sha256_file_digest_fast`) with guaranteed pure-Python stdlib fallback and a `force_python=True` toggle.
   - Route `tools/context/polyglot_ast_parser.py::strip_comments_and_strings` through this seam with differential byte-for-byte parity tests.
   - Provide an optional standalone Rust/PyO3 crate scaffold under `native/synapse_native/` for opt-in CI/performance builds without requiring `cargo`/`rustc` on developer laptops or `pip`/`npx` installs.

3. **Formal-Verification & Rattle-Ready QA Skill:**
   - Add `skills/08-code-quality/formal-contract-verification/SKILL.md` documenting contract-first QA workflows, stateful invariants, differential oracle checks, and Rattle/AnTT spec review checklists while explicitly scoping Rattle as an x86-64 Linux research preview.
   - Register the skill across `skills_index.json`, `skills_manifest.json` (`totalSkills: 52`), `tools/core/skill_utterances_registry.py`, `skills-lock.json`, and hardcoded parity test assertions.

## Consequences

- **Positive:** Immediate contract rigor and stateful fuzzing on macOS, Linux, and Windows with zero mandatory dependencies; clean future path to Rust/PyO3 native speedups; reusable formal-verification guidance for AI agents.
- **Negative / Cost:** Minor parity maintenance between the pure-Python fallback and the optional Rust crate scaffold, mitigated by differential equivalence tests and explicit `force_python=True` verification.
- **Neutral:** Existing CLI signatures, `StateMachine` transition exceptions (`TransitionGuardError`), `invariant_checker` default 10-rule output, and `pyproject.toml::dependencies = []` remain 100% backward-compatible.

## Verification

- Contract kernel & fuzzing: `python3 -m pytest -q tests/core/test_contract_verifier.py tests/core/test_state_machine.py tests/lint/test_invariant_checker.py`
- Native accelerator seam & parity: `python3 -m pytest -q tests/context/test_native_accel.py tests/context/test_polyglot_anchors.py`
- Skill governance & parity: `python3 tools/lint/validate_skills_schema.py --check-portability --check-depth --check-freshness --json`
