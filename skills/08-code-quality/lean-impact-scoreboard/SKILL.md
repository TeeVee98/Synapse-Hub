---
name: lean-impact-scoreboard
description: "Display empirical impact scoreboards (code reduction, token savings, mutation rigor). Use when reviewing lean engineering benchmarks, token throughput, or reporting quality metrics."
category: architecture_and_analysis
version: "1.1.0"
policies:
  network: none
  shell: read-only
  filesystem: read-only
---
# Lean Impact Scoreboard — Published Benchmark Reference

> **Canonical Reference Notice:** For one-shot scoreboard rendering, invoke [`commands/synapse-gain.toml`](../../../commands/synapse-gain.toml) (`/synapse-gain`). This skill ID (`lean-impact-scoreboard`) is preserved as the provenance-anchored benchmark reference documenting dataset scope, methodology, and applicability limits.
>
> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Display empirical impact scoreboards (code reduction, token savings, mutation rigor). Use when reviewing lean engineering benchmarks, token throughput, or reporting quality metrics.
- **Activation Scope:** Domain workflows for `08-code-quality` inspecting published Lean Engineering benchmark provenance alongside [`commands/synapse-gain.toml`](../../../commands/synapse-gain.toml).

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT present published external benchmark averages as live measurements of the current repository.
  - Do NOT treat benchmark percentages as mandatory per-patch targets when applying [`lean-code-ladder`](../lean-code-ladder/SKILL.md).
  - Do NOT sacrifice safety, validation, error handling, or trust boundaries to shrink line counts.
  - Do NOT invent per-repository savings figures without running local analysis tools.
- **Sibling Skill Boundaries:**
  - [`commands/synapse-gain.toml`](../../../commands/synapse-gain.toml) renders the one-shot ASCII benchmark display.
  - `repo-quality-audit` produces live findings scoped to the active repository; `lean-code-ladder` governs implementation choices; `lean-impact-scoreboard` maintains benchmark provenance and comparison guardrails.

---

## 3. Ordered Execution Workflow

1. **Declare Provenance Before Quoting Any Metric:**
   - **Dataset Source:** Published upstream **ponytail** benchmark (<https://github.com/DietrichGebert/ponytail>) covering real FastAPI + React repository tasks, bug fixes, security/privacy cases, and small apps.
   - **Sample Size & Protocol:** `39 tasks`, `5` runs per task (`Opus 5.5`), comparing Lean Mode against the same model running without the skill (`No-Skill Baseline = 100%`).
   - **Aggregation Method:** Geometric mean of per-task medians across the 39 tasks.
   - **Applicability Limits:** Published reference averages only; per-task raw logs live in the upstream dataset, not in this repository. Never extrapolate these averages as measured savings for an unmeasured repository.

2. **Render Published Reference Alongside Unmeasured Live Column:**

| Metric | Published Baseline (No Skill) | Published Lean Mode (39-Task Reference) | Published Delta | Current Repo (Unmeasured unless tool-run) |
|---|---:|---:|---:|---|
| Lines of Code Generated | 100% | 47% | -53% | *(Unmeasured — no live A/B baseline)* |
| Output Tokens Consumed | 100% | 55% | -45% | *(Unmeasured — run telemetry audit)* |
| API Cost | 100% | 74% | -26% | *(Unmeasured — run telemetry audit)* |
| Agent Execution Time | 100% | 59% | -41% | *(Unmeasured — run telemetry audit)* |
| Hidden Checks Passed | 96% | 97% | +1% | *(Unmeasured — run test suite)* |
| Logic Shipping With Tests | 68% | 98% | +30% | *(Unmeasured — run coverage/mutation)* |

3. **Collect Real Per-Repository Measurements Separately:**
   Never populate the `Current Repo` column with synthetic savings. Use empirical tools for repository-specific health and debt:
   - `agent-qa debt` — inspect the counted shortcut ledger.
   - `python3 tools/core/analyze_project.py` — inspect repository structure and quality gate adherence.
   - `python3 tools/core/verify_all.py --mode hub --tier impact` — inspect live tier gate results.

### Worked Examples & Reference Artifacts

- [`examples/sample_scoreboard.md`](examples/sample_scoreboard.md) — canonical published benchmark reference table with dataset provenance, methodology, limits, and blank current-repo column.
- [`examples/sample_benchmark_gain.md`](examples/sample_benchmark_gain.md) — explanatory delta rationale linked to `/synapse-gain` without duplicating synthetic tables.
- [`commands/synapse-gain.toml`](../../../commands/synapse-gain.toml) — one-shot command rendering the published ASCII gain bars.

### Attribution

Adapted from **ponytail-gain** (<https://github.com/DietrichGebert/ponytail>) — MIT License, Copyright (c) 2026 DietrichGebert. Published 39-task benchmark figures cited with full provenance and re-framed for Enterprise QA governance in Synapse Hub.

---

## 4. Verification Points & DoD

1. Every published benchmark figure carries explicit provenance (source, `39 tasks`, baseline, geometric mean of per-task medians, applicability limits).
2. Live repository column remains explicitly unmeasured unless backed by fresh local tool output (`agent-qa debt`, `tools/core/analyze_project.py`, `verify_all.py`).
3. Both [`examples/sample_scoreboard.md`](examples/sample_scoreboard.md) and [`examples/sample_benchmark_gain.md`](examples/sample_benchmark_gain.md) resolve cleanly and contain zero fabricated per-repo savings.

---

## 5. Handoff Protocol

- **Deliverables:** Provenance-labeled published benchmark reference plus separate live tool-measured repo health notes (when executed).
- **Next Subagent:** orchestrator
- **Output Format:** Two-part report strictly separating published 39-task reference metrics from unmeasured/tool-measured current-repository telemetry.
