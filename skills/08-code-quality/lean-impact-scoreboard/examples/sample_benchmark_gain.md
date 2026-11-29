# Lean Benchmark Gain — Delta Rationale (`/synapse-gain`)

> **Canonical Reference Table:** See [`sample_scoreboard.md`](sample_scoreboard.md) for the single provenance-anchored 39-task published table (source: **ponytail**, MIT License, Copyright (c) 2026 DietrichGebert) and invoke `/synapse-gain` (`commands/synapse-gain.toml`) for the one-shot ASCII bar display.

## Why the Published Deltas Occur

- **Why less code (-53% published LOC delta)?** Descending the 7-rung ladder in [`lean-code-ladder`](../../lean-code-ladder/SKILL.md) reuses existing codebase helpers, standard libraries, and native platform widgets instead of generating speculative wrappers.
- **Why fewer output tokens & lower wall-clock time (-45% tokens, -41% time)?** Smaller, focused diffs emit fewer tokens and require fewer repair turns without cutting trust-boundary checks.
- **Why higher test coverage on non-trivial logic (+30% published delta)?** The completeness invariant requires every new non-trivial branch, loop, parser, or security check to ship with a focused test proving edge-case behavior.

## Why Live Per-Repo Savings Stay Blank

In a live repository, the unbuilt bloated alternative was never written, so no controlled baseline exists to subtract from. Report real per-repo status via `agent-qa debt` (counted shortcut ledger) and `repo-quality-audit` (live actionable findings) instead of estimating synthetic savings.
