# Canonical Published Lean Impact Scoreboard (Reference)

> **Provenance:** Published upstream **ponytail** benchmark (<https://github.com/DietrichGebert/ponytail>) — MIT License, Copyright (c) 2026 DietrichGebert. Adapted for Synapse Hub (Thế Vị (@TeeVee98), MIT License).
> **Dataset & Sample Size:** 39 tasks (FastAPI + React real repository tasks, bug fixes, security/privacy cases, and small apps), 5 runs per task (`Opus 5.5`).
> **Baseline & Aggregation:** Same model without the skill (`No-Skill Baseline = 100%`); aggregated via geometric mean of per-task medians.
> **Applicability Limits:** Published external reference averages only. Do NOT quote these numbers as measured savings for the current repository.

## Published Reference Table vs. Current Repository Column

| Metric | Published Baseline (No Skill) | Published Lean Mode | Published Delta | Current Repo (Unmeasured unless tool-run) |
|---|---:|---:|---:|---|
| Lines of Code Generated | 100% | 47% | -53% | *(Unmeasured)* |
| Output Tokens Consumed | 100% | 55% | -45% | *(Unmeasured)* |
| API Cost | 100% | 74% | -26% | *(Unmeasured)* |
| Agent Execution Time | 100% | 59% | -41% | *(Unmeasured)* |
| Hidden Checks Passed | 96% | 97% | +1% | *(Unmeasured)* |
| Logic Shipping With Tests | 68% | 98% | +30% | *(Unmeasured)* |

## Live Repository Inspection Commands (Populates Current Repo Separately)

```bash
agent-qa debt
python3 tools/core/analyze_project.py
python3 tools/core/verify_all.py --mode hub --tier impact
```
