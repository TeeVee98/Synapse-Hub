#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/design/super_plan_scaffold.py — Orthogonal Tournament & Super-Plan DAG Scaffolder
---------------------------------------------------------------------------------------
Extracted from tools/design/super_plan_engine.py behind a 100% backward-compatible facade.
Owns Orthogonal Architectural Tournament scoring, TDD milestone partitioning, AST target
anchoring, manual/code super-plan scaffolding, and context routing formatting.
"""

from __future__ import annotations

import os as os
import re
import shlex
import sys as sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.context.call_graph_indexer import get_or_build_call_graph
from tools.core.skill_router import resolve_context_skills_and_tools
from tools.design.super_plan_routing import (
    PlanningTier,
    RiskMetricDTO,
    _format_cognitive_grounding_block,
    _format_pre_plan_research_block,
    _recommend_execution_profile,
    calculate_risk_routing,
    check_ambiguities,
    extract_file_signatures,
    run_pre_plan_research,
    synthesize_cognitive_planning_brief as synthesize_cognitive_planning_brief,
    tokenize_text,
)
from tools.orchestration.solo_contracts import (
    build_plan_slug,
)


_ARCH_TOURNAMENT_KEYWORDS = frozenset({
    "architecture", "security", "contract", "schema", "isolation", "audit",
    "governance", "migration", "plugin", "sandbox", "auth", "permission",
    "guard", "receipt", "compliance", "protocol", "fsm", "orchestrator",
})
_PERF_TOURNAMENT_KEYWORDS = frozenset({
    "performance", "latency", "cache", "throughput", "async", "concurrent",
    "concurrency", "bottleneck", "memory", "scale", "shard", "sharding",
    "batch", "optimize", "optimization", "sla", "load", "speed", "fast",
})


def evaluate_orthogonal_tournament(
    task: str,
    metric: RiskMetricDTO,
    tier: PlanningTier,
) -> Dict[str, Any]:
    """
    Dynamically evaluates 3 orthogonal architectural branches (Minimalist, Clean Architecture,
    High Performance) using weighted risk metrics and task intent signals.
    """
    tokens = tokenize_text(task or "")
    arch_hits = len(tokens & _ARCH_TOURNAMENT_KEYWORDS)
    perf_hits = len(tokens & _PERF_TOURNAMENT_KEYWORDS)

    # Dynamic criteria weights sum to 1.0 (driven by genuine risk/intent signals, not unconditional tier bias)
    w_blast = 0.35 if metric.risk_score < 0.45 else 0.20
    w_arch = 0.45 if (metric.cross_boundary or metric.state_mutation or arch_hits > 0 or metric.fan_in >= 15) else 0.25
    w_perf = 0.45 if perf_hits > 0 else 0.15
    w_reg = 0.25
    total_w = w_blast + w_arch + w_perf + w_reg
    weights = {
        "blast_radius_control": round(w_blast / total_w, 3),
        "extensibility_isolation": round(w_arch / total_w, 3),
        "performance_throughput": round(w_perf / total_w, 3),
        "regression_safety": round(w_reg / total_w, 3),
    }

    # Score Branch A: Minimalist
    score_a = (
        (9.0 if metric.risk_score < 0.45 else 5.5) * weights["blast_radius_control"]
        + (5.0 if metric.cross_boundary else 7.5) * weights["extensibility_isolation"]
        + (5.0 if perf_hits > 0 else 6.5) * weights["performance_throughput"]
        + (8.5 if not metric.state_mutation else 6.0) * weights["regression_safety"]
    )
    if metric.fan_in < 10 and not metric.cross_boundary and not metric.state_mutation and perf_hits == 0:
        score_a += 1.2

    # Score Branch B: Clean Architecture
    score_b = (
        7.5 * weights["blast_radius_control"]
        + (9.5 if (metric.cross_boundary or metric.state_mutation or arch_hits > 0) else 7.5) * weights["extensibility_isolation"]
        + 6.5 * weights["performance_throughput"]
        + (9.0 if (metric.fan_in >= 10 or metric.cross_boundary or arch_hits > 0) else 7.5) * weights["regression_safety"]
    )
    if arch_hits > 0:
        score_b += min(1.5, 0.5 * arch_hits)

    # Score Branch C: High Performance
    score_c = (
        6.0 * weights["blast_radius_control"]
        + 6.5 * weights["extensibility_isolation"]
        + (9.8 if perf_hits > 0 else 7.0) * weights["performance_throughput"]
        + (6.5 if metric.state_mutation else 7.5) * weights["regression_safety"]
    )
    if perf_hits > 0:
        score_c += min(2.0, 0.65 * perf_hits)

    scores = {
        "Branch A": round(score_a, 2),
        "Branch B": round(score_b, 2),
        "Branch C": round(score_c, 2),
    }

    branch_labels = {
        "Branch A": "Branch A: Minimalist",
        "Branch B": "Branch B: Clean Architecture",
        "Branch C": "Branch C: High Performance",
    }
    winner_key = max(("Branch A", "Branch B", "Branch C"), key=lambda k: scores[k])
    selected_branch = branch_labels[winner_key]

    verdict_a = (
        f"**(Recommended)** Score {scores['Branch A']} — Lowest blast radius for bounded change"
        if winner_key == "Branch A"
        else f"Score {scores['Branch A']} — Minimalist fallback"
    )
    verdict_b = (
        f"**(Recommended)** Score {scores['Branch B']} — Best isolation for cross-boundary/high-fan-in risk"
        if winner_key == "Branch B"
        else f"Score {scores['Branch B']} — Extensible domain separation"
    )
    verdict_c = (
        f"**(Recommended)** Score {scores['Branch C']} — Highest throughput/latency optimization fit"
        if winner_key == "Branch C"
        else f"Score {scores['Branch C']} — High-traffic SLA optimization"
    )

    rationale = (
        f"risk_score={metric.risk_score}, fan_in={metric.fan_in}, "
        f"cross_boundary={metric.cross_boundary}, state_mutation={metric.state_mutation}, "
        f"tier={tier.value}, arch_signals={arch_hits}, perf_signals={perf_hits} "
        f"(scores A={scores['Branch A']}, B={scores['Branch B']}, C={scores['Branch C']})"
    )

    markdown_block = f"""
## 0. Orthogonal Architectural Tournament (Trade-off Matrix)

| Evaluation Criteria | 🏛️ Branch A: Minimalist | 📐 Branch B: Clean Architecture | ⚡ Branch C: High Performance |
|---|---|---|---|
| **Core Philosophy** | Minimal code delta, zero new files, stdlib only | Explicit interface separation & adapter pattern | Async non-blocking, zero-copy, cached hot-path |
| **Blast Radius** | Minimal (<= 2 existing files touched) | Modular (isolated domain components) | Targeted (algorithmic optimization) |
| **Regression Risk** | Lowest (preserves 100% legacy contracts) | Low (tested via clean mock adapters) | Medium (requires concurrency verification) |
| **Execution Speed** | Standard | High maintainability | Maximum sub-millisecond throughput |
| **Selection Verdict** | {verdict_a} | {verdict_b} | {verdict_c} |

> **Ruling:** Selected Branch: **[{selected_branch}]** (Heuristic Baseline — confirm/override per architecture) — {rationale}.

---
"""

    return {
        "selected_branch": selected_branch,
        "winner_key": winner_key,
        "scores": scores,
        "criteria_weights": weights,
        "rationale": rationale,
        "markdown_block": markdown_block,
    }


_ANCHOR_STOP_WORDS = frozenset({
    "add", "fix", "update", "create", "remove", "delete", "edit", "change",
    "refactor", "with", "for", "the", "and", "from", "into", "to", "in",
    "of", "on", "by", "as", "an", "a", "new", "use", "using", "get", "set",
    "run", "make", "code", "file", "files", "plan", "test", "tests", "module",
})


def _is_test_target(path: str) -> bool:
    norm = path.replace("\\", "/").strip().lower()
    base = os.path.basename(norm)
    return (
        norm.startswith("tests/")
        or "/tests/" in norm
        or base.startswith("test_")
        or base.endswith(("_test.py", ".spec.ts", ".test.ts", ".spec.js", ".test.js"))
    )


def _scaffold_pass_gate(paths: List[str], repo_root: str) -> str:
    python = "python3"
    if os.name == "nt":
        executable = (sys.executable or "python").replace("\\", "/")
        python = f'"{executable}"'
        paths = [path.replace("\\", "/") for path in paths]
    if all(path.lower().endswith(".py") for path in paths):
        tests = [path for path in paths if _is_test_target(path)]
        module = "pytest" if tests else "py_compile"
        targets = " ".join(shlex.quote(path) for path in tests or paths)
        return f"{python} -m {module} {targets} -q"

    if len(paths) == 1 and os.path.basename(paths[0]) == "SKILL.md":
        validator = "tools/lint/validate_skills_schema.py"
        if os.path.isfile(os.path.join(repo_root, validator)):
            skill_dir = os.path.dirname(os.path.dirname(paths[0])) or "."
            return f"{python} {validator} --skills-dir {shlex.quote(skill_dir)} --json"

    if all(path.lower().endswith((".yaml", ".yml", ".json")) for path in paths):
        if len(paths) == 1 and paths[0].lower().endswith(".json"):
            return f"{python} -c \"import json, pathlib; json.loads(pathlib.Path({paths[0]!r}).read_text(encoding='utf-8'))\""
        if len(paths) == 1:
            return f"{python} -c \"import pathlib; text = pathlib.Path({paths[0]!r}).read_text(encoding='utf-8').strip(); assert text\""
        return f"{python} -c \"import pathlib; [pathlib.Path(p).read_text(encoding='utf-8') for p in {paths!r}]\""

    return "<<FILL:verification_command>>"


def _derive_task_contract_names(task: str) -> Tuple[str, str, str, str, str]:
    """Derives task-grounded DTO & operation names instead of generic ExecutionInputDTO boilerplate."""
    slug = build_plan_slug(task or "")
    raw_words = [w for w in slug.split("-") if w and w.isidentifier()]
    meaningful = [w for w in raw_words if w not in _ANCHOR_STOP_WORDS]
    chosen = (meaningful or raw_words)[:4]
    if not chosen:
        chosen = ["workflow", "task"]
    pascal = "".join(w.capitalize() for w in chosen)
    if pascal.lower() == "execution":
        pascal = "WorkflowTask"
    snake = "_".join(chosen)
    if snake == "operation":
        snake = "workflow_task"
    return (
        f"{pascal}InputDTO",
        f"{pascal}ResultDTO",
        f"{pascal}IntegrationResult",
        f"execute_{snake}",
        snake,
    )


def _resolve_plan_context_routing(
    task: str,
    target_files: Sequence[str],
    repo_root: str,
    profile: str = "code",
    diff_text: str = "",
) -> Dict[str, Any]:
    """Resolves domain skill/tool routing with catalog fallback, signal_sources, and profile."""
    catalog_root = (
        repo_root
        if os.path.isfile(os.path.join(repo_root, "skills_index.json"))
        else _REPO_ROOT
    )
    routing = resolve_context_skills_and_tools(
        task=task,
        target_files=list(target_files),
        diff_text=diff_text,
        repo_root=catalog_root,
    )
    signal_sources: List[str] = []
    if any(str(f).strip() for f in target_files):
        file_only = resolve_context_skills_and_tools(
            task="", target_files=list(target_files), diff_text="", repo_root=catalog_root
        )
        if file_only.get("matched_domains"):
            signal_sources.append("files")
    if str(task or "").strip():
        task_only = resolve_context_skills_and_tools(
            task=task, target_files=[], diff_text="", repo_root=catalog_root
        )
        if task_only.get("matched_domains"):
            signal_sources.append("task")
    if str(diff_text or "").strip():
        diff_only = resolve_context_skills_and_tools(
            task="", target_files=[], diff_text=diff_text, repo_root=catalog_root
        )
        if diff_only.get("matched_domains"):
            signal_sources.append("diff")
    if routing.get("matched_domains") and not signal_sources:
        signal_sources.append("combined")
    routing["signal_sources"] = signal_sources
    routing["profile"] = profile
    return routing


def _format_context_routing_block(context_routing: Dict[str, Any]) -> str:
    """Formats concise domain skill and TOOL_CATALOG pass-gate suggestions only when domains match."""
    skills = context_routing.get("recommended_skills") or []
    tools = context_routing.get("recommended_tools") or []
    domains = context_routing.get("matched_domains") or []
    if not skills and not tools and not domains:
        return ""
    sig_srcs = ", ".join(context_routing.get("signal_sources") or []) or "none"
    prof = str(context_routing.get("profile", "code"))
    lines = [
        "\n### Domain Skills & Suggested Gates",
        f"- **Matched Domains:** {', '.join(domains) or 'none'} | **Signal Sources:** `{sig_srcs}` | **Profile:** `{prof}`",
    ]
    for sk in skills:
        lines.append(f"- **Skill:** `{sk.get('id', '')}` (`{sk.get('path', '')}`) — {sk.get('summary', '')}")
    for tl in tools:
        lines.append(f"- **Domain Gate:** `{tl.get('command', tl.get('file', ''))}` (`{tl.get('file', '')}`)")
    return "\n".join(lines) + "\n"


def _collect_direct_callers_summary(target_files: List[str], repo_root: str) -> Tuple[List[str], bool]:
    """Queries CallGraphIndexer for real direct callers of target_files."""
    try:
        graph = get_or_build_call_graph(repo_root)
        norm_targets = {f.replace("\\", "/").lstrip("./") for f in target_files}
        callers: Set[str] = set()
        for f in target_files:
            for dep in graph.get_dependents(f):
                nd = dep.replace("\\", "/").lstrip("./")
                if nd and nd not in norm_targets:
                    callers.add(nd)
        return sorted(callers), True
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        return [], False


def _partition_tdd_milestones(target_files: List[str]) -> List[List[str]]:
    """Groups >2 target files into TDD-aligned milestones (<=3 files) pairing source with matching test files."""
    tests = [f for f in target_files if _is_test_target(f)]
    sources = [f for f in target_files if not _is_test_target(f)]
    used_tests: Set[str] = set()
    ordered: List[str] = []

    for src in sources:
        src_stem = os.path.splitext(os.path.basename(src))[0].lower()
        src_toks = {t for t in re.split(r"[_\-]+", src_stem) if len(t) > 2}
        best_t: Optional[str] = None
        best_overlap = 0
        for tf in tests:
            if tf in used_tests:
                continue
            t_stem = os.path.splitext(os.path.basename(tf))[0].lower()
            t_toks = {t for t in re.split(r"[_\-]+", t_stem) if len(t) > 2 and t != "test"}
            overlap = len(src_toks & t_toks)
            if src_stem and src_stem in t_stem:
                overlap += 3
            if overlap > best_overlap:
                best_overlap = overlap
                best_t = tf
        ordered.append(src)
        if best_t is not None:
            ordered.append(best_t)
            used_tests.add(best_t)

    for tf in tests:
        if tf not in used_tests:
            ordered.append(tf)

    # Keep Python pairs together and give other targets their own verification gate.
    chunks = []
    for i in range(0, len(ordered), 2):
        pair = ordered[i : i + 2]
        if all(path.lower().endswith(".py") for path in pair):
            chunks.append(pair)
        else:
            chunks.extend([path] for path in pair)
    return chunks


def _extract_target_ast_anchor(full_path: str, task_tokens: Set[str]) -> Tuple[str, str]:
    """Resolves action ([MODIFY]/[CREATE]) and AST symbol anchor for a single target file."""
    info = extract_file_signatures(full_path)
    if not info.get("exists"):
        return "[CREATE]", "(New)"
    if not (info.get("symbols") or info.get("signatures")):
        return "[MODIFY]", "(AST: module_root)"

    meaningful_tokens = task_tokens - _ANCHOR_STOP_WORDS
    scoring_tokens = meaningful_tokens if meaningful_tokens else task_tokens

    chosen_sym_name: Optional[str] = None
    best_score = 0
    for sym in info.get("symbols", []):
        sym_name = sym.get("name", "")
        sym_tokens = tokenize_text(sym_name) - _ANCHOR_STOP_WORDS
        score = len(scoring_tokens & sym_tokens)
        if score > best_score:
            best_score = score
            chosen_sym_name = sym_name

    if not chosen_sym_name and info.get("signatures"):
        raw_sig = info["signatures"][0]
        m_anchor = re.search(r"\[AST:\s*([^\]]+)\]", raw_sig)
        if m_anchor:
            chosen_sym_name = re.sub(r"(\||:)\s*L\d+(-L?\d+)?", "", m_anchor.group(1)).strip()
        else:
            chosen_sym_name = raw_sig.split()[-1].replace("[", "").replace("]", "")

    anchor_str = f"(AST: {chosen_sym_name})" if chosen_sym_name else "(AST: module_root)"
    return "[MODIFY]", anchor_str


def _scaffold_manual_super_plan(
    task: str,
    target_files: List[str],
    tier: PlanningTier,
    metric: RiskMetricDTO,
    mode_banner: str,
    handoff_target: str,
    decisions: Optional[Dict[str, str]],
    effective_root: str,
    host: Optional[str] = None,
) -> str:
    """Generates a Manual QA Spec-Driven Super-Plan grounded in BRD requirements and 25-field rules."""
    from tools.manual.manual_pipeline_adapter import extract_manual_spec_inventory

    spec_file = next(
        (f for f in target_files if f.lower().endswith((".md", ".feature")) and ("brd" in f.lower() or "spec" in f.lower() or f.lower().endswith(".feature"))),
        target_files[0] if target_files else "docs/spec_brd.md",
    )
    tc_file = next(
        (f for f in target_files if f != spec_file and f.lower().endswith(".md")),
        "docs/manual_testcases.md",
    )

    inv = extract_manual_spec_inventory(spec_file, repo_root=effective_root)
    req_ids = inv.requirement_ids if inv.requirement_ids else ("AC-01", "AC-02", "AC-03")
    fields = inv.detected_fields if inv.detected_fields else ("text",)
    req_csv = ", ".join(f"`{r}`" for r in req_ids)
    fields_csv = ", ".join(f"`{fld}`" for fld in fields)
    rec_model, rec_rationale = _recommend_execution_profile(tier, host=host, repo_root=effective_root)
    amb_questions = check_ambiguities(task, decisions=decisions, profile="manual")
    unresolved = [q for q in amb_questions if not q.get("resolved_by_invariant", False)]
    amb_status = (
        f"Pending User Confirmation ({len(unresolved)} open business fork(s))"
        if unresolved
        else "Clear (Business rules grounded)"
    )

    return f"""<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Manual QA Super-Plan: {task}

> **Profile:** `manual`
> **Spec Source:** `{spec_file}`
> **Reference Protocol:** [AGENTS.md §5](AGENTS.md), [rbt-manual-testing](skills/02-test-design/rbt-manual-testing/SKILL.md)
> **Pre-Plan Model Fit Gate:** Recommended `{rec_model}` — {rec_rationale}
> **Execution Mode:** {mode_banner}
> **Ambiguity Gate Status:** {amb_status}
> **Plan Changelog (v1.0):** Grounded Manual QA Super-Plan with AC/REQ Coverage Contract, 25-field surface, and Spec-Mutation gates.

---

## 1. Affected Files & Blast Radius

| Action | File Path & Structural Anchor | Scope & Responsibility |
| :--- | :--- | :--- |
| `[MODIFY]` | `{spec_file}` (L1-L50) | Input BRD / User Story specification (`goldfish_score={inv.goldfish_score}`) |
| `[CREATE]` | `{tc_file}` (New) | ISO/IEC/IEEE 29119-3 13-column Manual Test Suite with REQ ID RTM mapping |

- **Regression Risk:** RiskScore `{metric.risk_score}`, BlastRadius `{metric.blast_radius}`, Requirements `{len(req_ids)}`.

---

## 2. Data Flow & Interface Signatures (Manual QA Coverage Contract)

- **Mandatory Requirement IDs (100% RTM Coverage):** {req_csv}
- **Detected 25-Field Validation Surface (`checklist_query.py`):** {fields_csv}
- **Golden Ratio Commitment:** `Golden Ratio 40% Happy / 40% Negative / 20% Security & Resilience` (or domain-specific `synapse-linter-profile`).
- **Spec-Mutation Pass Threshold:** `>= 80.0%` fault-injection kill score across boundary, RBAC/IDOR, null/Unicode, and race conditions.

---

## 3. Atomic Milestones (Execution DAG)

### Milestone 1: Lock Spec Inventory & Author Manual Test Suite
- **Node ID:** `M1`
- **depends_on:** `[]`
- **Compute Tier:** `[Model: Pro | Thinking: High]`
- **Write Set:** `['{tc_file}']`
- **Typed Interface Manifest:**
  - **consumes:** `[]`
  - **produces:** `[{{'contract': 'ManualTestSuiteRTM', 'file': '{tc_file}'}}]`
- **Circuit Breaker:** `max_fix_attempts: 2`, `scope_guard: strict`
- **Rollback Hook:** `git checkout -- {tc_file}`
- **Pass Gate:** `python3 tools/lint/manual_tc_linter.py {tc_file}`

### Milestone 2: Adversarial Spec-Mutation & Zero-Trust Manual Review
- **Node ID:** `M2`
- **depends_on:** `['M1']`
- **Compute Tier:** `[Model: Flash | Thinking: Medium]`
- **Write Set:** `['{tc_file}']`
- **Typed Interface Manifest:**
  - **consumes:** `[{{'contract': 'ManualTestSuiteRTM', 'from': 'M1'}}]`
  - **produces:** `[]`
- **Circuit Breaker:** `max_fix_attempts: 2`, `scope_guard: strict`
- **Rollback Hook:** `git checkout -- {tc_file}`
- **Pass Gate:** `python3 tools/orchestration/solo_runner.py --profile manual --mutation --spec {spec_file} --target {tc_file} --threshold 80.0 --json`

---

## 4. Verification Matrix ("Define the Exam in the Plan")

| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
| :--- | :--- | :--- | :--- | :--- |
| **TC-01** | Spec Readiness (BRD Audit) | `{spec_file}` | Goldfish BRD review passes with zero critical ambiguity | `python3 tools/orchestration/goldfish_review.py {spec_file} --mode brd --json` |
| **TC-02** | Format, Golden Ratio & Clarity | `{tc_file}` | ISO 29119-3 13-column lint passes with 0 defects and 0 vague oracles | `python3 tools/lint/manual_tc_linter.py {tc_file}` |
| **TC-03** | Spec-Mutation & RTM Coverage | `{spec_file}` + `{tc_file}` | 100% REQ/AC coverage and Spec-Mutation kill score >= 80.0% | `python3 tools/orchestration/solo_runner.py --profile manual --mutation --spec {spec_file} --target {tc_file} --json` |
| **TC-04** | Zero-Trust Manual Review | `{handoff_target}` | `/review --profile manual --strict-solo` returns `APPROVED` | `python3 tools/orchestration/senior_code_review.py --profile manual --plan {handoff_target} --strict-solo --json` |

---

## 5. Tri-Vulnerability Self-Critique & Mitigations

1. **Concurrency / Race Condition (`race_condition`):**
   - *Risk:* Double-submit or multi-tab state drift overlooked in happy-path-only manual cases.
   - *Mitigation:* Spec-Mutation injects double-submit/idempotency fault mutants requiring explicit race-condition test cases.
2. **Boundary & Resource Limits (`boundary_resource`):**
   - *Risk:* Missing empty/null, max-length, or Unicode/IME edge cases across input fields.
   - *Mitigation:* `checklist_query.py` surfaces all detected 25-field types and enforces negative/boundary test coverage.
3. **Backward Compatibility & Traceability (`backward_compat`):**
   - *Risk:* Spec changes after Red lock causing stale manual test cases or orphan TC IDs.
   - *Mitigation:* HMAC-signed `spec_hash` locks requirement scope and `/review --profile manual` blocks on `SPEC_DRIFT_AFTER_RED`.
"""


def scaffold_super_plan(
    task: str,
    target_files: Optional[List[str]] = None,
    tournament: bool = False,
    tier: Optional[PlanningTier] = None,
    execution_mode: str = "solo",
    plan_output_path: Optional[str] = None,
    decisions: Optional[Dict[str, str]] = None,
    repo_root: Optional[str] = None,
    profile: str = "code",
    host: Optional[str] = None,
    research_brief: Optional[Dict[str, Any]] = None,
) -> str:
    """Generates a task-grounded, TDD-aligned Spec-Driven Super-Plan markdown draft."""
    if execution_mode not in ("solo", "teamwork"):
        raise ValueError(
            f"Unsupported execution_mode '{execution_mode}'; expected 'solo' or 'teamwork'."
        )
    if profile not in ("code", "manual"):
        raise ValueError(
            f"Unsupported profile '{profile}'; expected 'code' or 'manual'."
        )
    is_teamwork = execution_mode == "teamwork"
    parallel_tag = " [PARALLEL_OK]" if is_teamwork else ""
    effective_root = repo_root or _REPO_ROOT

    if not target_files:
        target_files = (
            ["docs/spec_brd.md", "docs/manual_testcases.md"]
            if profile == "manual"
            else ["src/target_module.py", "tests/test_target_module.py"]
        )

    if tier is None:
        tier, metric = calculate_risk_routing(task, target_files, repo_root=effective_root, profile=profile, host=host)
    else:
        _, metric = calculate_risk_routing(task, target_files, repo_root=effective_root, profile=profile, host=host)

    handoff_target = (plan_output_path or "implementation_plan.md").replace("\\", "/")
    mode_banner = (
        "/teamwork (Multi-Worker Parallel on disjoint `[PARALLEL_OK]` milestones)"
        if is_teamwork
        else "Single-Agent Sequential (`/solo`) — One session, one recommended model/thinking level; execute milestones sequentially. Do NOT spawn `swarm` workers or parallel subagents."
    )
    if profile == "manual":
        return _scaffold_manual_super_plan(
            task=task,
            target_files=list(target_files),
            tier=tier,
            metric=metric,
            mode_banner=mode_banner,
            handoff_target=handoff_target,
            decisions=decisions,
            effective_root=effective_root,
            host=host,
        )

    rec_model, rec_rationale = _recommend_execution_profile(tier, host=host, repo_root=effective_root)
    handoff_cmd = (
        f'"Read {handoff_target} and execute via /teamwork"'
        if is_teamwork
        else f'"Read {handoff_target} and execute sequentially via /solo (single-agent mode, no swarm workers)"'
    )

    cognitive_brief = synthesize_cognitive_planning_brief(task, tier)
    cognitive_block = _format_cognitive_grounding_block(cognitive_brief)
    active_research = (
        research_brief
        if research_brief is not None
        else run_pre_plan_research(task, target_files=list(target_files), repo_root=effective_root)
    )
    research_block = _format_pre_plan_research_block(active_research)
    context_routing = _resolve_plan_context_routing(
        task=task,
        target_files=list(target_files),
        repo_root=effective_root,
        profile=profile,
    )
    context_routing_block = _format_context_routing_block(context_routing)
    input_dto, result_dto, integration_dto, entry_fn, task_snake = _derive_task_contract_names(task)

    # Real Ambiguity Gate telemetry (never hardcodes Resolved when forks remain open)
    amb_questions = check_ambiguities(task, decisions=decisions)
    unresolved_forks = [q for q in amb_questions if not q.get("resolved_by_invariant", False)]
    if decisions:
        dec_summary = ", ".join(f"{k}={v}" for k, v in sorted(decisions.items()))
    else:
        dec_summary = ""
    if unresolved_forks:
        open_cats = ", ".join(q["category"] for q in unresolved_forks)
        ambiguity_status = (
            f"Pending User Confirmation ({len(unresolved_forks)} open fork(s): {open_cats}; "
            "confirm via `--decisions`)"
        )
    elif dec_summary:
        ambiguity_status = f"Resolved (Confirmed decisions: {dec_summary})"
    elif amb_questions:
        resolved_cats = ", ".join(q["category"] for q in amb_questions)
        ambiguity_status = f"Resolved (Invariant-grounded: {resolved_cats})"
    else:
        ambiguity_status = "Clear (No open architectural forks detected)"

    # Real Regression Risk & Direct Callers from CallGraphIndexer
    direct_callers, graph_ok = _collect_direct_callers_summary(target_files, effective_root)
    if tier == PlanningTier.TIER_2_DEEP or metric.fan_in >= 15 or metric.blast_radius >= 10:
        regression_risk_label = (
            f"High (risk_score={metric.risk_score}, fan_in={metric.fan_in}, "
            f"blast_radius={metric.blast_radius}; backward-compatible adapter required)"
        )
    elif tier == PlanningTier.TIER_1_STANDARD or metric.fan_in >= 5 or metric.cross_boundary or metric.state_mutation:
        regression_risk_label = (
            f"Medium (risk_score={metric.risk_score}, fan_in={metric.fan_in}, "
            f"blast_radius={metric.blast_radius})"
        )
    else:
        regression_risk_label = (
            f"Low (risk_score={metric.risk_score}, fan_in={metric.fan_in}, "
            f"blast_radius={metric.blast_radius})"
        )

    if direct_callers:
        shown = ", ".join(f"`{c}`" for c in direct_callers[:6])
        more = f" (+{len(direct_callers) - 6} more)" if len(direct_callers) > 6 else ""
        callers_summary = f"{shown}{more} (total fan-in: {metric.fan_in})"
    elif graph_ok:
        callers_summary = f"None detected in indexed call graph (fan-in: {metric.fan_in})"
    else:
        callers_summary = f"Call graph unavailable (fallback fan-in estimate: {metric.fan_in})"

    file_rows: List[str] = []
    task_tokens = tokenize_text(task)
    for f in target_files:
        rel = os.path.relpath(f, effective_root) if os.path.isabs(f) else f
        full_path = os.path.join(effective_root, rel)
        action, anchor_str = _extract_target_ast_anchor(full_path, task_tokens)
        role_desc = "Automated test coverage" if _is_test_target(rel) else "Core implementation"
        file_rows.append(f"| `{action}` | `{rel}` {anchor_str} | {role_desc} |")

    files_table = "\n".join(file_rows)

    existing_test_targets = [f for f in target_files if _is_test_target(f)]
    primary_test_target = (
        existing_test_targets[0]
        if existing_test_targets
        else f"tests/test_{task_snake}.py"
    )

    # Fast track can use one gate when all inputs share a verification strategy.
    t0_files = list(target_files[:3])
    can_use_single_gate = len(t0_files) == 1 or all(path.lower().endswith(".py") for path in t0_files)
    if tier == PlanningTier.TIER_0_FAST and not tournament and can_use_single_gate:
        t0_files_csv = ", ".join(f"`{fp}`" for fp in t0_files)
        t0_ws_repr = repr(t0_files)
        t0_rollback = " ".join(shlex.quote(path) for path in t0_files)
        t0_gate = _scaffold_pass_gate(t0_files, effective_root)
        return f"""<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Fast-Track Micro-Plan: {task}

> **Reference Protocol:** [AGENTS.md §5](AGENTS.md) (Tier 0 Fast-Track: RiskScore {metric.risk_score} < 0.35)
> **Execution Mode:** {mode_banner}
> **Ambiguity Gate Status:** Exempt (Low complexity, blast radius <= 2 files)
> 📝 **Plan Changelog (v1.0):** Initial fast-track plan.

---

{cognitive_block}

---

{research_block}

---

## 1. Affected Files & Blast Radius

### Target Files & Structural Anchors
| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
{files_table}
{context_routing_block}
---

## 2. Data Flow & Interface Signatures

```python
# Minimal complete interface for {task}
def {entry_fn}() -> bool:
    ...
```

---

## 3. Atomic Milestones (Execution DAG)

### Milestone 1: Implementation & Verification{parallel_tag}
- **Node ID:** `M1` | **depends_on:** `[]`
- **Compute Tier:** `[Model: Flash | Thinking: Off | Temp: 0.1]`
- **Files Modified (Max 3):** {t0_files_csv}
- **Write Set:** `{t0_ws_repr}`
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: Halt if out-of-scope files touched | Rollback: `git checkout -- {t0_rollback}`
- **Rollback Hook:** `git checkout -- {t0_rollback}`
- **Pass Gate:** `{t0_gate}`

---

## 4. Verification Matrix ("Define the Exam in the Plan")

| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
|---|---|---|---|---|
| **TC-01** | Positive (Happy Path) | Valid input for `{entry_fn}` | Success, exit code 0 | `python3 -m pytest {primary_test_target} -k "test_{task_snake}_positive"` |
| **TC-02** | Boundary / Negative | Empty or invalid input | Handled gracefully, zero unhandled exceptions | `python3 -m pytest {primary_test_target} -k "test_{task_snake}_negative"` |

---

## 5. Execution Handoff
- **Recommended Execution Model & Thinking Level:** `{rec_model}` — {rec_rationale}
- **Clean Context Handoff:** {handoff_cmd}
- **Closed-Loop CLI Handoff:** `agent-qa solo --from-plan {handoff_target} --json`
"""

    include_tournament = tournament or tier == PlanningTier.TIER_2_DEEP
    tournament_block = ""
    if include_tournament:
        tournament_eval = evaluate_orthogonal_tournament(task, metric, tier)
        tournament_block = tournament_eval["markdown_block"]

    decisions_block = ""
    if dec_summary:
        decisions_block = f"\n> **Confirmed Architectural Decisions:** `{dec_summary}`"

    # Partition target_files into TDD-aligned milestones (<= 3 files per milestone)
    milestone_sections: List[str] = []
    if len(target_files) <= 2:
        f1 = target_files[0]
        f2 = target_files[1] if len(target_files) > 1 else f"tests/test_{task_snake}.py"
        if not is_teamwork and len(target_files) == 2 and f1.lower().endswith(".py") and f2.lower().endswith(".py") and _is_test_target(f2) and not _is_test_target(f1):
            # TDD order: Test Harness & Contract first (M1), Core Implementation & Regression second (M2)
            m1_file, m2_file = f2, f1
            m1_title = "Test Harness & Interface Contract (Red-First)"
            m1_gate = _scaffold_pass_gate([m1_file], effective_root)
            m2_title = "Core Business Logic & Regression Verification"
            m2_gate = _scaffold_pass_gate([m1_file], effective_root)
        else:
            m1_file, m2_file = f1, f2
            m1_title = "Interfaces, Types & Test Harness"
            m1_gate = _scaffold_pass_gate([m1_file], effective_root)
            m2_title = "Core Business Logic & Unit Tests"
            m2_gate = _scaffold_pass_gate([m2_file], effective_root)

        m2_deps = "[]" if is_teamwork else "[M1]"
        m2_consumes = "[]" if is_teamwork else f'[{{"contract": "{result_dto}"}}]'
        m2_tag = parallel_tag if is_teamwork else ""
        milestone_sections.append(
            f"""### Milestone 1: {m1_title}{parallel_tag}
- **Node ID:** `M1` | **depends_on:** `[]`
- **Compute Tier:** `[Model: Flash | Thinking: Off | Temp: 0.1]`
- **Files Modified (Max 3):** `{m1_file}`
- **Write Set:** `['{m1_file}']`
- **Typed Interface Manifest:**
  - **consumes:** `[]`
  - **produces:** `[{{"contract": "{result_dto}", "fields": {{"success": "bool"}}}}]`
  - **invariants:** `["idempotent(task_id)", "timeout_ms <= 5000"]`
- **Goal:** Define typed contracts and Red-First verification harness for `{m1_file}`.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: Halt if out-of-scope files touched | Rollback: `git checkout -- {m1_file}`
- **Rollback Hook:** `git checkout -- {m1_file}`
- **Pass Gate:** `{m1_gate}`"""
        )
        milestone_sections.append(
            f"""### Milestone 2: {m2_title}{m2_tag}
- **Node ID:** `M2` | **depends_on:** `{m2_deps}`
- **Compute Tier:** `[Model: Pro / Reasoning | Thinking: High | Best-of-3]`
- **Files Modified (Max 3):** `{m2_file}`
- **Write Set:** `['{m2_file}']`
- **Typed Interface Manifest:**
  - **consumes:** `{m2_consumes}`
  - **produces:** `[{{"contract": "{integration_dto}", "fields": {{"verified": "bool"}}}}]`
  - **invariants:** `["zero_unhandled_exceptions"]`
- **Goal:** Implement core logic in `{m2_file}` satisfying deterministic verification scenarios.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: Halt if new dependency introduced | Rollback: `git checkout -- {m2_file}`
- **Rollback Hook:** `git checkout -- {m2_file}`
- **Pass Gate:** `{m2_gate}`"""
        )
    else:
        chunks = _partition_tdd_milestones(target_files)
        prev_contract = ""
        for idx, chunk in enumerate(chunks, 1):
            node_id = f"M{idx}"
            is_first = idx == 1
            is_last = idx == len(chunks)
            depends_str = "[]" if (is_first or is_teamwork) else f"[M{idx - 1}]"
            tag = parallel_tag if (is_teamwork and not is_last) else ""
            tier_annot = (
                "[Model: Pro / Reasoning | Thinking: High | Best-of-3]"
                if idx <= max(1, len(chunks) - 1)
                else "[Model: Flash | Thinking: Off | Temp: 0.1]"
            )
            files_csv = ", ".join(f"`{fp}`" for fp in chunk)
            write_set_repr = "[" + ", ".join(f"'{fp}'" for fp in chunk) + "]"
            rollback_targets = " ".join(chunk)
            pass_gate = _scaffold_pass_gate(chunk, effective_root)
            produces_contract = (
                result_dto
                if is_first
                else (integration_dto if is_last else f"{result_dto}Stage{idx}")
            )
            if is_first or is_teamwork:
                consumes_str = "[]"
            else:
                consumes_str = f'[{{"contract": "{prev_contract}"}}]'
            prev_contract = produces_contract

            title_label = (
                "Interfaces, Contracts & TDD Harness"
                if is_first
                else ("Verification, Integration & Quality Gates" if is_last else f"Core Implementation Slice {idx}")
            )
            milestone_sections.append(
                f"""### Milestone {idx}: {title_label}{tag}
- **Node ID:** `{node_id}` | **depends_on:** `{depends_str}`
- **Compute Tier:** `{tier_annot}`
- **Files Modified (Max 3):** {files_csv}
- **Write Set:** `{write_set_repr}`
- **Typed Interface Manifest:**
  - **consumes:** `{consumes_str}`
  - **produces:** `[{{"contract": "{produces_contract}", "fields": {{"success": "bool"}}}}]`
  - **invariants:** `["idempotent(task_id)", "zero_unhandled_exceptions"]`
- **Goal:** Implement and TDD-verify `{', '.join(chunk)}` within atomic file budget (<= 3 files).
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: Halt if out-of-scope files touched | Rollback: `git checkout -- {rollback_targets}`
- **Rollback Hook:** `git checkout -- {rollback_targets}`
- **Pass Gate:** `{pass_gate}`"""
            )

    milestones_block = "\n\n".join(milestone_sections)

    return f"""<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Spec-Driven Implementation Plan: {task}

> **Reference Protocol:** [AGENTS.md §5](AGENTS.md), [standards/qa-process/plan-protocol.md](standards/qa-process/plan-protocol.md)
> **Pre-Plan Model Fit Gate:** Recommended `{rec_model}` — {rec_rationale}
> **Execution Mode:** {mode_banner}
> **Ambiguity Gate Status:** {ambiguity_status}{decisions_block}
> 📝 **Plan Changelog (v1.0):**
> - Initial super-plan drafted with verified AST grounding, real call-graph risk telemetry, and TDD DAG constraints.
{tournament_block}
---

{cognitive_block}

---

{research_block}

---

## 1. Affected Files & Blast Radius

### Target Files & Structural Anchors
| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
{files_table}
{context_routing_block}
### Blast Radius & Downstream Dependencies
- **Direct Callers:** {callers_summary}
- **Downstream Tests:** `{primary_test_target}` (targeted 4-scenario regression suite).
- **Regression Risk:** {regression_risk_label}

---

## 2. Data Flow & Interface Signatures

> **Anti-Full-Code Invariant:** Define ONLY DTOs, schemas, and function signatures with type contracts. Full implementation body is strictly deferred to the execution phase.

```python
from dataclasses import dataclass
from typing import Dict, Optional

@dataclass(frozen=True)
class {input_dto}:
    task_id: str
    payload: Dict[str, str]
    dry_run: bool = False

@dataclass(frozen=True)
class {result_dto}:
    success: bool
    message: str
    error_code: Optional[str] = None

def {entry_fn}(input_data: {input_dto}) -> {result_dto}:
    \"\"\"Executes {task} idempotently.
    Guarantees:
      - Validates schema before mutation.
      - Zero unhandled exceptions.
    Raises:
      - ValueError: on malformed task_id.
    \"\"\"
    ...
```

---

## 3. Atomic Milestones (Execution DAG)

{milestones_block}

---

## 4. Verification Matrix ("Define the Exam in the Plan")

| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
|---|---|---|---|---|
| **TC-01** | Positive (Happy Path) | `{input_dto}(task_id="T1", payload={{"valid": "true"}})` | `{result_dto}.success == True` | `python3 -m pytest {primary_test_target} -k "test_{task_snake}_positive"` |
| **TC-02** | Negative (Error Handling) | Malformed payload or downstream failure | Controlled error code returned, zero unhandled crash | `python3 -m pytest {primary_test_target} -k "test_{task_snake}_negative"` |
| **TC-03** | Boundary (Empty Input) | `{input_dto}(task_id="", payload={{}})` | Raises `ValueError` handled gracefully | `python3 -m pytest {primary_test_target} -k "test_{task_snake}_boundary"` |
| **TC-04** | Resilience / CLI Contract | Repeated idempotent invocation & `--json` output | Stable deterministic output, exit code 0 | `python3 -m pytest {primary_test_target} -k "test_{task_snake}_resilience"` |

---

## 5. Tri-Vulnerability Self-Critique & Mitigations

1. **Vulnerability 1 (Concurrency / Race Condition):**
   - *Risk:* Concurrent duplicate requests causing state drift.
   - *Mitigation:* Enforce check-and-set idempotency token validation.
2. **Vulnerability 2 (Resource Extremes / Timeout):**
   - *Risk:* Unbounded execution or network stall.
   - *Mitigation:* Apply strict 5s timeout guard with graceful fallback.
3. **Vulnerability 3 (Blast Radius / Backward Compatibility):**
   - *Risk:* Breaking changes affecting legacy callers ({callers_summary}).
   - *Mitigation:* Maintain parameter defaults and adapter wrapper.

---

## 6. Rollback & State-Migration Matrix (Zero-Downtime Guard)

| Phase | Trigger Scenario | Mitigation / Dual-mode | Rollback Command |
|---|---|---|---|
| State Migration | Schema/state corruption | Atomic transaction with checkpoint | `git checkout -- {' '.join(target_files[:3])}` |
| Service Cutover | High error rate (> 1%) | Instant flag toggle fallback | Revert commit or toggle feature flag |

---

## 7. Execution Transition & Plan Harvesting
- **Execution Mode:** {mode_banner}
- **Recommended Execution Model & Thinking Level:** `{rec_model}` — {rec_rationale}
- **Clean Context Handoff:** {handoff_cmd} (pass only this plan + AST slices).
- **Closed-Loop CLI Handoff:** `agent-qa solo --from-plan {handoff_target} --json`
- **Surgical Patch Protocol:** Edit only targeted blocks upon feedback with Changelog update; forbid whole-file regenerations.
- **Plan Harvesting Hook:** Upon passing all 11 DoD Quality Gates, harvest decisions into `docs/adr/` and clean up ephemeral `.synapse/plans/` drafts.
"""
