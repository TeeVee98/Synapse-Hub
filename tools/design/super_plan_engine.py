#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/design/super_plan_engine.py — Mechanical Engine for /super-plan Workflow
--------------------------------------------------------------------------------
Provides CLI automation for the 5-phase Super-Plan pipeline:
  1. ambiguity-check: Scans tasks for architectural forks & generates up to 3 MCQs.
  2. scaffold: Generates a grounded Execution-DAG implementation plan skeleton.
  3. validate: Runs strict plan schema sentinel verification.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, asdict
import json
import os
from pathlib import Path
import re
import io
import sys
from typing import Any, Dict, List, Optional, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.lint.plan_schema_sentinel import validate_plan_content
from tools.lint.plan_mutator import run_plan_mutation_audit
from tools.lint.plan_quality_loss import evaluate_plan_markdown_loss
from tools.reasoning.step_back_engine import StepBackEngine
from tools.reasoning.self_discover_engine import SelfDiscoverEngine
from tools.design.dag_self_healer import parse_plan_to_dag
from tools.design.plan_harvester import harvest_plan
from tools.core.debt_harvester import run_debt_harvest
from tools.orchestration.peer_review_calibrator import NoveltyCheckedIdeaGenerator
from tools.orchestration.solo_contracts import (
    build_plan_slug,
    inspect_workspace_concurrency,
    resolve_slugged_plan_path,
)


@dataclass(frozen=True)
class CalibratedSuperPlanDTO:
    """Typed calibration summary produced by super_plan_engine."""

    plan_path: str
    risk_score: float
    textgrad_loss: float
    quality_score: float = 10.0
    status: str = "CALIBRATED"


@dataclass(frozen=True)
class PipelineStageArtifact:
    """Typed stage receipt persisted by run_super_plan_pipeline (M5 P1.3)."""
    stage: str
    lifecycle_state: str
    artifact_path: str
    passed: bool
    metrics: Dict[str, Any]

# Enforce UTF-8 stdout/stderr encoding
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


from tools.design.super_plan_routing import (  # noqa: F401
    FacadeExportParityDTO,
    verify_facade_export_parity,
    PlanningTier,
    _get_planning_config,
    tokenize_text,
    HARD_CRITICAL_PATHS,
    SOFT_CRITICAL_PATHS,
    DEFAULT_MAX_MODEL_AGE_SEC,
    PlanningRisk,
    consult_qa_planning_risk,
    RiskMetricDTO,
    _estimate_fallback_fan_in,
    _compute_manual_req_boost,
    calculate_risk_routing as _calculate_risk_routing_impl,
    AMBIGUITY_DEFINITIONS,
    _NEGATION_PREFIX_RE,
    _match_keyword_polarity,
    _parse_decisions_arg,
    _evaluate_ambiguity_category,
    MANUAL_AMBIGUITY_DEFINITIONS,
    check_ambiguities,
    assess_intent_clarity,
    extract_file_signatures,
    _TIER_TO_FSM_STAGE,
    _format_cognitive_grounding_block,
    _collect_local_research_chunks,
    WorkflowResearchCueDTO,
    _EXTERNAL_RESEARCH_KEYWORDS,
    _THINKING_MODEL_HEURISTICS,
    _is_thinking_or_slow_model,
    evaluate_external_research_cue,
    run_pre_plan_research,
    _format_pre_plan_research_block,
    _HOST_ALIASES,
    _CODEX_ENV_VARS,
    _CLAUDE_ENV_VARS,
    _ANTIGRAVITY_ENV_VARS,
    _HOST_EXECUTION_PROFILES,
    _env_flag_active,
    _normalize_host_name,
    _infer_host_from_model,
    detect_active_host,
    _classify_active_model_rank,
    _recommend_execution_profile,
    assess_pre_plan_model_fit,
    synthesize_cognitive_planning_brief as _synthesize_cognitive_planning_brief_impl,
)


def synthesize_cognitive_planning_brief(
    task: str,
    tier: PlanningTier = PlanningTier.TIER_1_STANDARD,
) -> Dict[str, Any]:
    """Backward-compatible facade preserving module-level StepBackEngine/SelfDiscoverEngine patchability."""
    return _synthesize_cognitive_planning_brief_impl(
        task,
        tier=tier,
        step_back_cls=StepBackEngine,
        self_discover_cls=SelfDiscoverEngine,
    )



from contextlib import contextmanager  # noqa: E402
from tools.design import super_plan_scaffold as _super_plan_scaffold  # noqa: E402
from tools.design.super_plan_scaffold import (  # noqa: E402, F401
    _ARCH_TOURNAMENT_KEYWORDS,
    _PERF_TOURNAMENT_KEYWORDS,
    evaluate_orthogonal_tournament,
    _ANCHOR_STOP_WORDS,
    _is_test_target,
    _derive_task_contract_names,
    _resolve_plan_context_routing,
    _format_context_routing_block,
    _collect_direct_callers_summary,
    _partition_tdd_milestones,
    _extract_target_ast_anchor,
    _scaffold_manual_super_plan,
    _scaffold_pass_gate as _scaffold_pass_gate_impl,
    scaffold_super_plan as _scaffold_super_plan_impl,
)


def calculate_risk_routing(*args: Any, **kwargs: Any) -> Tuple[PlanningTier, RiskMetricDTO]:
    """Backward-compatible facade preserving AST symbol anchoring in super_plan_engine.py."""
    return _calculate_risk_routing_impl(*args, **kwargs)


@contextmanager
def _sync_scaffold_runtime() -> Any:
    prev_os = _super_plan_scaffold.os
    prev_sys = _super_plan_scaffold.sys
    prev_synth: Any = _super_plan_scaffold.synthesize_cognitive_planning_brief
    _super_plan_scaffold.os = os
    _super_plan_scaffold.sys = sys
    setattr(_super_plan_scaffold, "synthesize_cognitive_planning_brief", synthesize_cognitive_planning_brief)
    try:
        yield
    finally:
        _super_plan_scaffold.os = prev_os
        _super_plan_scaffold.sys = prev_sys
        setattr(_super_plan_scaffold, "synthesize_cognitive_planning_brief", prev_synth)


def _scaffold_pass_gate(*args: Any, **kwargs: Any) -> str:
    with _sync_scaffold_runtime():
        return _scaffold_pass_gate_impl(*args, **kwargs)


def scaffold_super_plan(*args: Any, **kwargs: Any) -> str:
    with _sync_scaffold_runtime():
        return _scaffold_super_plan_impl(*args, **kwargs)




def calibrate_and_refine_plan(
    plan_path: str,
    repo_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Calibrates a markdown plan via DAG parsing, dry-run harvesting, and TextGrad loss evaluation."""
    if not plan_path or not str(plan_path).strip():
        raise FileNotFoundError("Plan path must be a non-empty file path.")

    effective_root = repo_root or _REPO_ROOT
    resolved_path = (
        plan_path
        if os.path.isabs(plan_path) or os.path.isfile(plan_path)
        else os.path.join(effective_root, plan_path)
    )
    if not os.path.isfile(resolved_path):
        raise FileNotFoundError(f"Plan file not found: {resolved_path}")

    with open(resolved_path, "r", encoding="utf-8", errors="replace") as fh:
        plan_content = fh.read()

    executor = parse_plan_to_dag(plan_content)
    dag_nodes = [node.to_dict() for node in executor.nodes.values()]
    ready_nodes = [node.node_id for node in executor.get_ready_nodes()]

    adr_dir = os.path.join(effective_root, "docs", "adr")
    harvest_output_dir = (
        adr_dir
        if os.path.isdir(adr_dir)
        else os.path.dirname(os.path.abspath(resolved_path))
    )
    harvest_ok, harvest_message, harvest_data = harvest_plan(
        resolved_path,
        output_dir=harvest_output_dir,
        dry_run=True,
    )
    calibration = harvest_data.get("calibration", {}) if harvest_ok else {}

    loss_dto = evaluate_plan_markdown_loss(
        plan_content,
        filename=os.path.basename(resolved_path),
    )
    textgrad_loss = float(loss_dto.loss)
    textgrad_gradients = [g.to_dict() for g in loss_dto.gradients]
    textgrad_quality_score = float(loss_dto.quality_score)

    if not plan_content.strip():
        status = "EMPTY_PLAN"
    elif textgrad_loss > 0.0:
        status = "NEEDS_REFINEMENT"
    else:
        status = "CALIBRATED"

    return {
        "status": status,
        "loss_engine": "plan_quality_loss",
        "plan_path": resolved_path,
        "dag_node_count": len(dag_nodes),
        "dag_nodes": dag_nodes,
        "ready_nodes": ready_nodes,
        "harvest_dry_run": bool(harvest_data.get("dry_run", True)),
        "harvest_message": harvest_message,
        "calibration": calibration,
        "textgrad_loss": textgrad_loss,
        "textgrad_quality_score": textgrad_quality_score,
        "textgrad_gradient_count": len(textgrad_gradients),
        "textgrad_gradients": textgrad_gradients,
    }


def _write_stage_json(path: str, data: Dict[str, Any]) -> str:
    """Writes stage artifact JSON atomically with UTF-8 encoding."""
    abs_path = os.path.abspath(path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    with open(abs_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    return abs_path


def run_super_plan_pipeline(
    task: str,
    target_files: Optional[List[str]] = None,
    tier: Optional[PlanningTier] = None,
    execution_mode: str = "solo",
    output_dir: Optional[str] = None,
    plan_output_path: Optional[str] = None,
    mutation_threshold: float = 90.0,
    non_interactive: bool = True,
    execute_dod_harvest: bool = False,
    debt_scan_dir: Optional[str] = None,
    repo_root: Optional[str] = None,
    decisions: Optional[Dict[str, str]] = None,
    profile: str = "code",
    host: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Unified Super-Plan stage orchestrator chaining:
      route -> ambiguity -> scaffold -> validate -> mutate -> calibrate -> [debt_harvest]
    Persists per-stage JSON/Markdown artifacts and enforces distinct lifecycle states:
      PLAN_GENERATED -> PLAN_VALIDATED -> PLAN_EXECUTED (only when post-DoD harvest runs).
    """
    if not task or not str(task).strip():
        raise ValueError("Task description must be a non-empty string.")

    effective_root = repo_root or _REPO_ROOT
    slug = build_plan_slug(task)
    if plan_output_path:
        resolved_plan_path = os.path.abspath(
            plan_output_path if os.path.isabs(plan_output_path) else os.path.join(effective_root, plan_output_path)
        )
    elif output_dir:
        resolved_plan_path = os.path.abspath(os.path.join(output_dir, "03_implementation_plan.md"))
    else:
        resolved_plan_path = os.path.abspath(resolve_slugged_plan_path(task, effective_root))

    stage_dir = os.path.abspath(
        output_dir or os.path.join(effective_root, "reports", "super_plan_pipeline", slug)
    )
    os.makedirs(stage_dir, exist_ok=True)

    stages: List[PipelineStageArtifact] = []
    stage_transitions: List[str] = []

    def _record_stage(
        stage: str,
        lifecycle_state: str,
        artifact_path: str,
        passed: bool,
        metrics: Dict[str, Any],
    ) -> PipelineStageArtifact:
        art = PipelineStageArtifact(
            stage=stage,
            lifecycle_state=lifecycle_state,
            artifact_path=artifact_path,
            passed=passed,
            metrics=metrics,
        )
        stages.append(art)
        if lifecycle_state not in stage_transitions:
            stage_transitions.append(lifecycle_state)
        return art

    # Stage 1: Route
    computed_tier, metric = calculate_risk_routing(
        task, target_files, repo_root=effective_root, profile=profile, host=host
    )
    chosen_tier = tier or computed_tier
    context_routing = _resolve_plan_context_routing(
        task=task,
        target_files=list(target_files or []),
        repo_root=effective_root,
        profile=profile,
    )
    route_payload = {
        "task": task,
        "profile": profile,
        "detected_host": metric.detected_host,
        "tier": chosen_tier.value,
        "computed_tier": computed_tier.value,
        "risk_score": metric.risk_score,
        "context_routing": context_routing,
        "metrics": asdict(metric),
    }
    route_path = _write_stage_json(os.path.join(stage_dir, "01_route.json"), route_payload)
    _record_stage("route", "ROUTED", route_path, True, {"tier": chosen_tier.value, "risk_score": metric.risk_score})

    # Stage 1b: Pre-Plan Research, STORM Citation Synthesis & ADR Novelty Check
    research_payload = run_pre_plan_research(
        task=task,
        target_files=target_files,
        repo_root=effective_root,
    )
    research_path = _write_stage_json(os.path.join(stage_dir, "01b_research.json"), research_payload)
    _record_stage(
        "research",
        "RESEARCHED",
        research_path,
        True,
        {
            "is_novel": bool(research_payload["novelty"]["is_novel"]),
            "closest_existing_id": research_payload["novelty"]["closest_existing_id"],
            "learnings_count": int(research_payload["deep_research"]["learnings_count"]),
            "verified_citations": int(research_payload["storm_synthesis"]["verified_citations"]),
        },
    )

    # Stage 2: Ambiguity Gate
    questions = check_ambiguities(task, decisions=decisions, profile=profile)
    unresolved = [q for q in questions if not q.get("resolved_by_invariant", False)]
    amb_blocked = bool(non_interactive and unresolved)
    amb_state = "AMBIGUITY_BLOCKED" if amb_blocked else "AMBIGUITY_CLEARED"
    amb_payload = {
        "task": task,
        "profile": profile,
        "status": amb_state,
        "non_interactive": non_interactive,
        "questions_count": len(questions),
        "unresolved_count": len(unresolved),
        "questions": questions,
    }
    amb_path = _write_stage_json(os.path.join(stage_dir, "02_ambiguity.json"), amb_payload)
    _record_stage(
        "ambiguity",
        amb_state,
        amb_path,
        not amb_blocked,
        {"questions_count": len(questions), "unresolved_count": len(unresolved)},
    )

    if amb_blocked:
        manifest = {
            "task": task,
            "profile": profile,
            "passed": False,
            "lifecycle_state": "AMBIGUITY_BLOCKED",
            "stage_transitions": stage_transitions,
            "plan_path": None,
            "research": research_payload,
            "tournament": None,
            "stages": [asdict(s) for s in stages],
        }
        manifest_path = _write_stage_json(os.path.join(stage_dir, "pipeline_manifest.json"), manifest)
        manifest["manifest_path"] = manifest_path
        return manifest

    # Stage 3: Scaffold (PLAN_GENERATED)
    include_tournament = chosen_tier == PlanningTier.TIER_2_DEEP
    tournament_eval = (
        evaluate_orthogonal_tournament(task, metric, chosen_tier) if include_tournament else None
    )
    try:
        rel_plan_display = os.path.relpath(resolved_plan_path, effective_root).replace("\\", "/")
    except ValueError:
        rel_plan_display = resolved_plan_path.replace("\\", "/")
    plan_md = scaffold_super_plan(
        task,
        target_files=target_files,
        tournament=include_tournament,
        tier=chosen_tier,
        execution_mode=execution_mode,
        plan_output_path=rel_plan_display,
        decisions=decisions,
        repo_root=effective_root,
        profile=profile,
        host=host,
        research_brief=research_payload,
    )
    os.makedirs(os.path.dirname(resolved_plan_path), exist_ok=True)
    with open(resolved_plan_path, "w", encoding="utf-8") as fh:
        fh.write(plan_md)

    scaffold_payload = {
        "task": task,
        "profile": profile,
        "tier": chosen_tier.value,
        "execution_mode": execution_mode,
        "plan_path": resolved_plan_path,
        "context_routing": context_routing,
        "tournament": (
            {
                "selected_branch": tournament_eval["selected_branch"],
                "scores": tournament_eval["scores"],
                "rationale": tournament_eval["rationale"],
            }
            if tournament_eval
            else None
        ),
    }
    scaffold_path = _write_stage_json(os.path.join(stage_dir, "03_scaffold.json"), scaffold_payload)
    _record_stage(
        "scaffold",
        "PLAN_GENERATED",
        scaffold_path,
        True,
        {"plan_path": resolved_plan_path, "chars": len(plan_md)},
    )

    # Stage 4: Validate (PLAN_VALIDATED vs PLAN_VALIDATION_FAILED)
    val_mode = "standard" if chosen_tier == PlanningTier.TIER_0_FAST else "super"
    val_passed, val_issues, val_details = validate_plan_content(
        plan_md, filename=resolved_plan_path, mode=val_mode, profile=profile, repo_root=effective_root
    )
    val_state = "PLAN_VALIDATED" if val_passed else "PLAN_VALIDATION_FAILED"
    val_path = _write_stage_json(
        os.path.join(stage_dir, "04_validate.json"),
        {"passed": val_passed, "mode": val_mode, "issues": val_issues, "details": val_details},
    )
    _record_stage(
        "validate",
        val_state,
        val_path,
        val_passed,
        {"issue_count": len(val_issues), "mode": val_mode},
    )

    # Stage 5: Plan Mutation Red-Teaming
    if chosen_tier == PlanningTier.TIER_0_FAST:
        mut_passed = True
        mut_payload: Dict[str, Any] = {
            "passed": True,
            "skipped": True,
            "reason": "Tier 0 Fast-Track exempt from heavy plan mutation audit",
            "kill_score": 100.0,
        }
    else:
        mut_report = run_plan_mutation_audit(plan_md, threshold=mutation_threshold, repo_root=effective_root)
        mut_passed = bool(mut_report.passed)
        mut_payload = asdict(mut_report)
    mut_state = "PLAN_MUTATION_VERIFIED" if mut_passed else "PLAN_MUTATION_FAILED"
    mut_path = _write_stage_json(os.path.join(stage_dir, "05_mutate.json"), mut_payload)
    _record_stage(
        "mutate",
        mut_state,
        mut_path,
        mut_passed,
        {"kill_score": mut_payload.get("kill_score", 0.0)},
    )

    # Stage 6: Calibrate & Refine
    cal_result = calibrate_and_refine_plan(resolved_plan_path, repo_root=effective_root)
    cal_path = _write_stage_json(os.path.join(stage_dir, "06_calibrate.json"), cal_result)
    _record_stage(
        "calibrate",
        "PLAN_CALIBRATED",
        cal_path,
        True,
        {
            "dag_node_count": cal_result.get("dag_node_count", 0),
            "textgrad_loss": cal_result.get("textgrad_loss", 0.0),
        },
    )

    # Stage 7: Optional Post-DoD Debt Harvest -> PLAN_EXECUTED
    debt_payload: Optional[Dict[str, Any]] = None
    if execute_dod_harvest:
        scan_target = debt_scan_dir or effective_root
        raw_debt = run_debt_harvest(scan_target, return_payload=True)
        debt_payload = raw_debt if isinstance(raw_debt, dict) else {"status": "ERROR", "total": 0}
        debt_path = _write_stage_json(os.path.join(stage_dir, "07_debt_harvest.json"), debt_payload)
        _record_stage(
            "debt_harvest",
            "PLAN_EXECUTED",
            debt_path,
            True,
            {
                "total_shortcuts": debt_payload.get("total", 0),
                "no_trigger_count": debt_payload.get("no_trigger_count", 0),
                "status": debt_payload.get("status", "CLEAN"),
            },
        )

    overall_passed = val_passed and mut_passed
    if not val_passed:
        final_lifecycle = "PLAN_VALIDATION_FAILED"
    elif not mut_passed:
        final_lifecycle = "PLAN_MUTATION_FAILED"
    elif execute_dod_harvest:
        final_lifecycle = "PLAN_EXECUTED"
    else:
        final_lifecycle = "PLAN_VALIDATED"

    manifest = {
        "task": task,
        "profile": profile,
        "tier": chosen_tier.value,
        "execution_mode": execution_mode,
        "passed": overall_passed,
        "lifecycle_state": final_lifecycle,
        "stage_transitions": stage_transitions,
        "plan_path": resolved_plan_path,
        "context_routing": context_routing,
        "external_research_status": research_payload.get("external_research_status", "PENDING_EXTERNAL_RESEARCH"),
        "research": research_payload,
        "tournament": (
            {
                "selected_branch": tournament_eval["selected_branch"],
                "scores": tournament_eval["scores"],
                "rationale": tournament_eval["rationale"],
            }
            if tournament_eval
            else None
        ),
        "debt_harvest": debt_payload,
        "stages": [asdict(s) for s in stages],
    }
    manifest_path = _write_stage_json(os.path.join(stage_dir, "pipeline_manifest.json"), manifest)
    manifest["manifest_path"] = manifest_path
    return manifest


def _effective_cli_repo_root(repo_root_arg: Optional[str] = None) -> str:
    """Resolves workspace root for CLI invocations (explicit -> env -> active cwd worktree/temp -> _REPO_ROOT)."""
    if repo_root_arg and str(repo_root_arg).strip():
        return os.path.abspath(str(repo_root_arg).strip())
    env_root = os.environ.get("SYNAPSE_REPO_ROOT", "").strip()
    if env_root:
        return os.path.abspath(env_root)
    cwd = os.path.abspath(os.getcwd())
    if os.path.exists(os.path.join(cwd, ".git")) or cwd != os.path.abspath(_REPO_ROOT):
        return cwd
    return _REPO_ROOT


def main() -> int:
    parser = argparse.ArgumentParser(description="Super-Plan Engine: Automated scaffold, ambiguity gate, and validator")
    subparsers = parser.add_subparsers(dest="command", help="Available sub-commands")

    # route sub-command
    route_parser = subparsers.add_parser("route", help="Determines deterministic planning tier and risk score")
    route_parser.add_argument("--task", required=True, help="Task description")
    route_parser.add_argument("--files", nargs="*", help="Candidate target files")
    route_parser.add_argument("--profile", choices=["code", "manual"], default="code", help="Planning profile: code (default) or manual")
    _host_opt = route_parser.add_argument("--host", choices=["auto", "antigravity", "codex", "claude", "cursor", "copilot", "windsurf", "deepseek", "local"], default="auto", help="AI host override for model recommendations (default auto)")
    route_parser.add_argument("--repo-root", help="Optional target repository/worktree root")
    route_parser.add_argument("--json", action="store_true", help="Output in JSON format")

    # ambiguity-check sub-command
    amb_parser = subparsers.add_parser("ambiguity-check", help="Detects architectural forks and outputs MCQs")
    amb_parser.add_argument("--task", required=True, help="Task description")
    amb_parser.add_argument("--profile", choices=["code", "manual"], default="code", help="Planning profile: code (default) or manual")
    amb_parser.add_argument("--non-interactive", "--auto-recommend", action="store_true", dest="auto_recommend", help="Headless CI mode: auto-selects (Recommended) choices without blocking")
    amb_parser.add_argument("--json", action="store_true", help="Output results in JSON format")

    # scaffold sub-command
    scaff_parser = subparsers.add_parser("scaffold", help="Generates grounded implementation plan draft")
    scaff_parser.add_argument("--task", required=True, help="Task description")
    scaff_parser.add_argument("--files", nargs="*", help="List of candidate files")
    scaff_parser.add_argument("--tier", choices=["fast", "standard", "deep", "auto"], default="auto", help="Planning tier override (default auto)")
    scaff_parser.add_argument("--execution-mode", choices=["solo", "teamwork"], default="solo", help="Execution mode: sequential single-agent /solo (default) or multi-worker /teamwork")
    scaff_parser.add_argument("--profile", choices=["code", "manual"], default="code", help="Planning profile: code (default) or manual")
    _host_opt = scaff_parser.add_argument("--host", choices=["auto", "antigravity", "codex", "claude", "cursor", "copilot", "windsurf", "deepseek", "local"], default="auto", help="AI host override for model recommendations (default auto)")
    scaff_parser.add_argument("--tournament", action="store_true", help="Generate 3-way orthogonal tournament Trade-off Matrix")
    scaff_parser.add_argument("--decisions", help="Optional JSON or k=v,k2=v2 architectural decisions resolving Ambiguity Gate forks")
    scaff_parser.add_argument("--output", help="Optional output filepath to save plan (pass 'auto' for .synapse/plans/<slug>.md)")
    scaff_parser.add_argument("--repo-root", help="Optional target repository/worktree root")
    scaff_parser.add_argument("--json", action="store_true", help="Output metadata in JSON format")

    # validate sub-command
    val_parser = subparsers.add_parser("validate", help="Validates an implementation plan")
    val_parser.add_argument("--file", required=True, help="Path to markdown plan")
    val_parser.add_argument("--mode", choices=["standard", "super", "auto"], default="super")
    val_parser.add_argument("--profile", choices=["auto", "code", "manual"], default="auto", help="Validation profile (auto, code, or manual)")
    val_parser.add_argument("--json", action="store_true", help="Output in JSON format")

    # mutate sub-command
    mut_parser = subparsers.add_parser("mutate", help="Runs mechanical plan mutation testing")
    mut_parser.add_argument("--file", required=True, help="Path to markdown plan")
    mut_parser.add_argument("--threshold", type=float, default=90.0, help="Pass gate threshold (default 90.0)")
    mut_parser.add_argument("--json", action="store_true", help="Output in JSON format")

    # calibrate sub-command
    cal_parser = subparsers.add_parser(
        "calibrate",
        help="Calibrates a plan via DAG parsing, dry-run harvesting, and TextGrad loss evaluation",
    )
    cal_parser.add_argument("--file", required=True, help="Path to markdown plan")
    cal_parser.add_argument("--repo-root", help="Optional target repository/worktree root")
    cal_parser.add_argument("--json", action="store_true", help="Output in JSON format")

    # run-pipeline sub-command (reuses registered flag names)
    pipe_parser = subparsers.add_parser(
        "run-pipeline",
        help="Chains route -> ambiguity -> scaffold -> validate -> mutate -> calibrate with persisted stage artifacts",
    )
    pipe_parser.add_argument("--task", required=True, help="Task description")
    pipe_parser.add_argument("--files", nargs="*", help="List of candidate files")
    pipe_parser.add_argument("--tier", choices=["fast", "standard", "deep", "auto"], default="auto", help="Planning tier override (default auto)")
    pipe_parser.add_argument("--execution-mode", choices=["solo", "teamwork"], default="solo", help="Execution mode: sequential single-agent /solo (default) or multi-worker /teamwork")
    pipe_parser.add_argument("--profile", choices=["code", "manual"], default="code", help="Planning profile: code (default) or manual")
    _host_opt = pipe_parser.add_argument("--host", choices=["auto", "antigravity", "codex", "claude", "cursor", "copilot", "windsurf", "deepseek", "local"], default="auto", help="AI host override for model recommendations (default auto)")
    pipe_parser.add_argument("--output", help="Optional output directory to persist pipeline stage artifacts")
    pipe_parser.add_argument("--repo-root", help="Optional target repository/worktree root")
    pipe_parser.add_argument("--threshold", type=float, default=90.0, help="Pass gate threshold (default 90.0)")
    pipe_parser.add_argument("--decisions", help="Optional JSON or k=v,k2=v2 architectural decisions resolving Ambiguity Gate forks")
    pipe_parser.add_argument("--non-interactive", action="store_true", help="Headless CI mode: fail closed on unresolved architectural forks")
    pipe_parser.add_argument("--json", action="store_true", help="Output in JSON format")

    # assess-idea sub-command (Spec-Kit go / needs-clarification / kill gate)
    assess_parser = subparsers.add_parser("assess-idea", help="Evaluate an idea across 6 criteria (go / needs-clarification / kill)")
    assess_parser.add_argument("--slug", required=True, help="Normalized slug for the idea")
    assess_parser.add_argument("--criteria", required=True, help="Comma-separated k=v criteria ratings (strong|adequate|weak|unknown)")
    assess_parser.add_argument("--unshaped", action="store_true", help="Mark concept as unshaped (downgrades go -> needs-clarification)")
    assess_parser.add_argument("--json", action="store_true", help="Output in JSON format")

    # converge sub-command (Spec-Kit spec-vs-code delta reconciler)
    conv_parser = subparsers.add_parser("converge", help="Reconcile a plan's milestones against live workspace files")
    conv_parser.add_argument("--file", required=True, help="Path to markdown plan")
    conv_parser.add_argument("--repo-root", help="Optional target repository/worktree root")
    conv_parser.add_argument("--json", action="store_true", help="Output in JSON format")

    args = parser.parse_args()
    dispatch = {
        "route": _cli_handle_route,
        "ambiguity-check": _cli_handle_ambiguity_check,
        "scaffold": _cli_handle_scaffold,
        "validate": _cli_handle_validate,
        "mutate": _cli_handle_mutate,
        "calibrate": _cli_handle_calibrate,
        "run-pipeline": _cli_handle_run_pipeline,
        "assess-idea": _cli_handle_assess_idea,
        "converge": _cli_handle_converge,
    }
    handler = dispatch.get(args.command)
    if handler is None:
        parser.print_help()
        return 1
    return handler(args)


def _parse_tier_override(tier_arg: str) -> Optional[PlanningTier]:
    mapping = {
        "fast": PlanningTier.TIER_0_FAST,
        "standard": PlanningTier.TIER_1_STANDARD,
        "deep": PlanningTier.TIER_2_DEEP,
    }
    return mapping.get(tier_arg)


def _cli_handle_route(args: argparse.Namespace) -> int:
    target_root = _effective_cli_repo_root(getattr(args, "repo_root", None))
    profile = getattr(args, "profile", "code")
    host_arg = getattr(args, "host", "auto")
    tier, metric = calculate_risk_routing(args.task, args.files, repo_root=target_root, profile=profile, host=host_arg)
    model_fit = assess_pre_plan_model_fit(tier, host=host_arg, repo_root=target_root)
    concurrency = inspect_workspace_concurrency(target_root, task=args.task)
    clean_topic = " ".join((args.task or "").splitlines()).strip() or "Planning Task"
    novelty_check = asdict(NoveltyCheckedIdeaGenerator(archive=Path(target_root) / "docs" / "adr").evaluate(clean_topic))
    context_routing = _resolve_plan_context_routing(
        task=args.task,
        target_files=list(args.files or []),
        repo_root=target_root,
        profile=profile,
    )
    if args.json:
        print(json.dumps({
            "task": args.task,
            "profile": profile,
            "detected_host": metric.detected_host,
            "tier": tier.value,
            "risk_score": metric.risk_score,
            "recommended_model": metric.recommended_model,
            "model_fit": model_fit,
            "novelty_check": novelty_check,
            "context_routing": context_routing,
            "qa_planning_risk": metric.qa_planning_risk,
            "suggested_plan_path": concurrency["suggested_plan_path"],
            "concurrency_status": concurrency["concurrency_status"],
            "active_plans": concurrency["active_plans"],
            "dirty_files_count": concurrency["dirty_files_count"],
            "recommended_worktree_cmd": concurrency["recommended_worktree_cmd"],
            "metrics": {
                "fan_in": metric.fan_in,
                "transitive_fan_in": metric.transitive_fan_in,
                "coupling_memory_penalty": metric.coupling_memory_penalty,
                "blast_radius": metric.blast_radius,
                "cross_boundary": metric.cross_boundary,
                "state_mutation": metric.state_mutation,
                "history_drift": metric.history_drift,
            }
        }, indent=2))
        return 0
    print(f"[RISK ROUTING] Task: '{args.task}'")
    print(f"  -> Detected Host: {metric.detected_host}")
    print(f"  -> Planning Tier: {tier.value} (RiskScore: {metric.risk_score})")
    print(
        f"  -> Breakdown: FanIn={metric.fan_in}, TransitiveFanIn={metric.transitive_fan_in}, "
        f"CouplingPenalty={metric.coupling_memory_penalty}, BlastRadius={metric.blast_radius}, "
        f"CrossBoundary={metric.cross_boundary}, StateMutation={metric.state_mutation}, "
        f"HistoryDrift={metric.history_drift}"
    )
    print(f"  -> Recommended Model: {metric.recommended_model}")
    if isinstance(metric.qa_planning_risk, dict):
        qr = metric.qa_planning_risk
        print(
            f"  -> QA Case Risk: source={qr.get('source')} model={qr.get('model_id')} "
            f"support={qr.get('support')} elevated={len(qr.get('elevated_cases') or [])}"
        )
    nov_label = "NOVEL" if novelty_check["is_novel"] else f"OVERLAP ({novelty_check['closest_existing_id']})"
    print(f"  -> ADR Novelty: {nov_label} (max_similarity={novelty_check['max_similarity']:.3f})")
    print(f"  -> Suggested Plan Path: {concurrency['suggested_plan_path']} ({concurrency['concurrency_status']})")
    if concurrency["concurrency_status"] == "CONCURRENT_SESSION_DETECTED":
        print(f"  -> Isolate Workspace: {concurrency['recommended_worktree_cmd']}")
    return 0


def _cli_handle_ambiguity_check(args: argparse.Namespace) -> int:
    questions = check_ambiguities(args.task, profile=getattr(args, "profile", "code"))
    if getattr(args, "auto_recommend", False):
        unresolved = [q for q in questions if not q.get("resolved_by_invariant", False)]
        if unresolved:
            if args.json:
                print(json.dumps({
                    "task": args.task,
                    "status": "UNRESOLVED_FORK",
                    "has_ambiguity": True,
                    "auto_recommended": False,
                    "unresolved_count": len(unresolved),
                    "questions": questions,
                }, indent=2))
            else:
                print(f"[AMBIGUITY GATE BLOCKED — UNRESOLVED_FORK] {len(unresolved)} ungrounded architectural fork(s) require explicit user or invariant specification:")
                for idx, q in enumerate(unresolved, 1):
                    print(f"  {idx}. {q['question']} (specify concrete choice instead of generic trigger noun)")
            return 3
        if questions:
            auto_choices = [q["options"][0] for q in questions]
            if args.json:
                print(json.dumps({
                    "task": args.task,
                    "status": "RESOLVED_BY_INVARIANT",
                    "has_ambiguity": True,
                    "auto_recommended": True,
                    "selected": auto_choices,
                    "questions": questions,
                }, indent=2))
            else:
                print(f"[AMBIGUITY GATE AUTO-RECOMMEND] Headless mode resolved {len(questions)} grounded choice(s):")
                for idx, q in enumerate(questions, 1):
                    print(f"  {idx}. {q['question']} -> {q['options'][0]}")
            return 0
        if args.json:
            print(json.dumps({"task": args.task, "status": "CLEAR", "has_ambiguity": False, "auto_recommended": True, "questions": []}, indent=2))
        else:
            print("[AMBIGUITY GATE CLEAR] Task has unambiguous constraints. Ready for planning.")
        return 0

    if args.json:
        print(json.dumps({"task": args.task, "has_ambiguity": len(questions) > 0, "questions": questions}, indent=2))
        return 0
    if not questions:
        print("[AMBIGUITY GATE CLEAR] Task has unambiguous constraints. Ready for planning.")
        return 0
    print(f"[AMBIGUITY GATE TRIGGERED] Found {len(questions)} architectural decision fork(s):")
    for idx, q in enumerate(questions, 1):
        print(f"\n{idx}. {q['question']}")
        for opt in q["options"]:
            print(f"   - {opt}")
            counter = q.get("counter_arguments", {}).get(opt, "")
            if counter:
                print(f"     ⚠️ {counter}")
    return 0


def _cli_handle_scaffold(args: argparse.Namespace) -> int:
    chosen_tier = _parse_tier_override(getattr(args, "tier", "auto"))
    target_root = _effective_cli_repo_root(getattr(args, "repo_root", None))
    out_arg = getattr(args, "output", None)
    resolved_out = None
    display_out = None
    if out_arg:
        resolved_out = os.path.abspath(
            resolve_slugged_plan_path(args.task, target_root, explicit_path=out_arg, auto_unique=True)
        )
        try:
            display_out = os.path.relpath(resolved_out, target_root).replace("\\", "/")
        except ValueError:
            display_out = resolved_out.replace("\\", "/")

    parsed_decisions = _parse_decisions_arg(getattr(args, "decisions", None))
    profile = getattr(args, "profile", "code")
    plan_md = scaffold_super_plan(
        args.task,
        args.files,
        tournament=getattr(args, "tournament", False),
        tier=chosen_tier,
        execution_mode=getattr(args, "execution_mode", "solo"),
        plan_output_path=display_out,
        decisions=parsed_decisions or None,
        repo_root=target_root,
        profile=profile,
        host=getattr(args, "host", "auto"),
    )
    if resolved_out:
        os.makedirs(os.path.dirname(resolved_out), exist_ok=True)
        with open(resolved_out, "w", encoding="utf-8") as fh:
            fh.write(plan_md)
        if args.json:
            print(json.dumps({"task": args.task, "profile": profile, "plan_path": resolved_out, "plan_rel_path": display_out, "plan_markdown": plan_md}, indent=2))
        else:
            print(f"[SCAFFOLD COMPLETE] Saved grounded plan to {resolved_out}")
        return 0
    if args.json:
        print(json.dumps({"task": args.task, "profile": profile, "plan_markdown": plan_md}, indent=2))
    else:
        print(plan_md)
    return 0


def _cli_handle_validate(args: argparse.Namespace) -> int:
    if not os.path.isfile(args.file):
        message = f"File not found: {args.file}"
        print(json.dumps({"passed": False, "issues": [message]}) if args.json else f"Error: {message}")
        return 1
    with open(args.file, "r", encoding="utf-8", errors="replace") as fh:
        content = fh.read()
    passed, issues, details = validate_plan_content(
        content,
        filename=args.file,
        mode=args.mode,
        profile=getattr(args, "profile", "auto"),
    )
    if args.json:
        print(json.dumps({"passed": passed, "issues": issues, "details": details}, indent=2))
        return 0 if passed else 1
    status_str = "PASS" if passed else "FAIL"
    print(f"[{status_str}] {args.file}")
    for issue in issues:
        print(f"  - [X] {issue}")
    return 0 if passed else 1


def _cli_handle_mutate(args: argparse.Namespace) -> int:
    if not os.path.isfile(args.file):
        print(f"Error: File not found: {args.file}")
        return 1
    with open(args.file, "r", encoding="utf-8", errors="replace") as fh:
        content = fh.read()
    report = run_plan_mutation_audit(content, threshold=args.threshold)
    if args.json:
        print(json.dumps(asdict(report), indent=2))
        return 0 if report.passed else 1
    status_str = "PASS" if report.passed else "FAIL"
    print(f"[{status_str}] Plan Mutation Kill Score: {report.kill_score}% ({report.killed_mutants}/{report.total_mutants})")
    for m, res in report.details.items():
        k_str = "[KILL]" if res["killed"] else "[SURVIVE]"
        print(f"  {k_str} {m}: {res['verdict']}")
    return 0 if report.passed else 1


def _cli_handle_calibrate(args: argparse.Namespace) -> int:
    target_root = _effective_cli_repo_root(getattr(args, "repo_root", None))
    try:
        result = calibrate_and_refine_plan(args.file, repo_root=target_root)
    except FileNotFoundError as exc:
        if args.json:
            print(json.dumps({"status": "ERROR", "error": str(exc)}, indent=2))
        else:
            print(f"Error: {exc}")
        return 1
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(
            f"[CALIBRATE:{result['status']}] {result['plan_path']} "
            f"(DAG nodes: {result['dag_node_count']}, "
            f"TextGrad loss: {result['textgrad_loss']}, "
            f"Accuracy: {result['calibration'].get('accuracy_score', 1.0)})"
        )
    return 0


def _cli_handle_run_pipeline(args: argparse.Namespace) -> int:
    chosen_tier = _parse_tier_override(getattr(args, "tier", "auto"))
    target_root = _effective_cli_repo_root(getattr(args, "repo_root", None))
    try:
        parsed_decisions = _parse_decisions_arg(getattr(args, "decisions", None))
        pipe_res = run_super_plan_pipeline(
            task=args.task,
            target_files=args.files,
            tier=chosen_tier,
            execution_mode=getattr(args, "execution_mode", "solo"),
            output_dir=args.output,
            mutation_threshold=getattr(args, "threshold", 90.0),
            non_interactive=True,
            repo_root=target_root,
            decisions=parsed_decisions or None,
            profile=getattr(args, "profile", "code"),
            host=getattr(args, "host", "auto"),
        )
    except ValueError as exc:
        if args.json:
            print(json.dumps({"status": "ERROR", "passed": False, "error": str(exc)}, indent=2))
        else:
            print(f"Error: {exc}")
        return 1
    if args.json:
        print(json.dumps(pipe_res, indent=2))
    else:
        print(
            f"[PIPELINE:{pipe_res['lifecycle_state']}] passed={pipe_res['passed']} "
            f"stages={len(pipe_res['stages'])} manifest={pipe_res['manifest_path']}"
        )
    return 0 if pipe_res.get("passed", False) else 1


IDEA_ASSESSMENT_CRITERIA: Tuple[str, ...] = (
    "problem_validity",
    "evidence_strength",
    "value_vs_inaction",
    "feasibility_fit",
    "strategic_fit",
    "risk_posture",
)
VALID_CRITERION_RATINGS: Tuple[str, ...] = ("strong", "adequate", "weak", "unknown")


@dataclass(frozen=True)
class IdeaAssessmentDTO:
    slug: str
    criteria: Dict[str, str]
    verdict: str
    downgraded_from_go: bool
    decisive_reason: str
    required_clarifications: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["required_clarifications"] = list(self.required_clarifications)
        return payload


def _normalize_strict_slug(raw_slug: str) -> str:
    cleaned = re.sub(r"[\s_]+", "-", (raw_slug or "").strip().lower())
    cleaned = re.sub(r"[^a-z0-9-]", "", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
    if not cleaned:
        raise ValueError(f"Invalid empty normalized slug from input: {raw_slug!r}")
    return cleaned


def resolve_safe_plan_path(slug: str, repo_root: str = _REPO_ROOT) -> str:
    """Normalizes slug and blocks any symlink or directory-traversal escape outside repo_root."""
    norm_slug = _normalize_strict_slug(slug)
    root_real = os.path.realpath(os.path.abspath(repo_root))
    synapse_dir = os.path.join(root_real, ".synapse")
    plans_dir = os.path.join(synapse_dir, "plans")

    for ancestor in (synapse_dir, plans_dir):
        if os.path.islink(ancestor):
            raise ValueError(f"Symlink escape blocked on ancestor path: {ancestor}")
        if os.path.exists(ancestor):
            anc_real = os.path.realpath(ancestor)
            if anc_real != root_real and not anc_real.startswith(root_real + os.sep):
                raise ValueError(f"Path traversal escape blocked outside repo root: {ancestor}")

    target_path = os.path.join(plans_dir, f"{norm_slug}.md")
    if os.path.islink(target_path):
        raise ValueError(f"Symlink escape blocked on target plan path: {target_path}")
    target_real = os.path.realpath(target_path)
    if not target_real.startswith(root_real + os.sep):
        raise ValueError(f"Path traversal escape blocked for slug '{slug}'")
    return target_path


def assess_idea_gate(slug: str, criteria: Dict[str, str], concept_shaped: bool = True) -> IdeaAssessmentDTO:
    """Spec-Kit evidence-gated verdict (go / needs-clarification / kill) across 6 explicit criteria."""
    norm_slug = _normalize_strict_slug(slug)
    normalized: Dict[str, str] = {}
    for key in IDEA_ASSESSMENT_CRITERIA:
        val = str(criteria.get(key, "unknown")).strip().lower()
        if val not in VALID_CRITERION_RATINGS:
            raise ValueError(f"Invalid rating '{val}' for criterion '{key}'")
        normalized[key] = val

    weak_keys = [k for k, v in normalized.items() if v == "weak"]
    unknown_keys = [k for k, v in normalized.items() if v == "unknown"]

    # Kill condition: invalid problem or >= 3 weak dimensions.
    if normalized["problem_validity"] == "weak" or len(weak_keys) >= 3:
        return IdeaAssessmentDTO(
            slug=norm_slug,
            criteria=normalized,
            verdict="kill",
            downgraded_from_go=False,
            decisive_reason=f"Killed: weak criteria detected ({', '.join(weak_keys)}).",
            required_clarifications=(),
        )

    clarifications: List[str] = []
    downgraded = False
    if normalized["evidence_strength"] in ("weak", "unknown"):
        downgraded = True
        clarifications.append("Gather empirical evidence (evidence_strength must be adequate or strong before go).")
    if not concept_shaped:
        downgraded = True
        clarifications.append("Shape a concrete concept option before handing off to /super-plan scaffold.")
    for k in unknown_keys:
        if k != "evidence_strength":
            clarifications.append(f"Clarify unknown criterion '{k}'.")
    if normalized["problem_validity"] == "unknown" or normalized["risk_posture"] == "weak":
        clarifications.append("Resolve problem validity and high unmitigated risks before specifying.")

    if clarifications:
        return IdeaAssessmentDTO(
            slug=norm_slug,
            criteria=normalized,
            verdict="needs-clarification",
            downgraded_from_go=downgraded,
            decisive_reason="; ".join(clarifications),
            required_clarifications=tuple(clarifications),
        )

    return IdeaAssessmentDTO(
        slug=norm_slug,
        criteria=normalized,
        verdict="go",
        downgraded_from_go=False,
        decisive_reason="All mandatory criteria meet adequate/strong bar with shaped concept.",
        required_clarifications=(),
    )


def converge_plan_delta(plan_content: str, repo_root: str = _REPO_ROOT) -> Dict[str, Any]:
    """Reconciles plan milestone Write Sets against live workspace files to emit unbuilt delta."""
    root_abs = os.path.abspath(repo_root)
    completed: List[str] = []
    remaining: List[str] = []
    existing_files: List[str] = []
    missing_files: List[str] = []

    current_node: Optional[str] = None
    milestones: Dict[str, List[str]] = {}
    for line in plan_content.splitlines():
        m_node = re.search(r"Node\s+ID\*{0,2}:\*{0,2}\s*`?([A-Za-z0-9_-]+)`?", line, re.IGNORECASE)
        if m_node:
            current_node = m_node.group(1)
            milestones.setdefault(current_node, [])
            continue
        m_ws = re.search(r"Write\s+Set\*{0,2}:\*{0,2}\s*`?(\[[^\]]*\])`?", line, re.IGNORECASE)
        if m_ws and current_node is not None:
            raw_items = re.findall(r"['\"]([^'\"]+)['\"]", m_ws.group(1))
            milestones[current_node].extend(raw_items)

    for node_id, files in milestones.items():
        node_missing = []
        for rel in files:
            full = os.path.join(root_abs, rel)
            if os.path.exists(full):
                if rel not in existing_files:
                    existing_files.append(rel)
            else:
                node_missing.append(rel)
                if rel not in missing_files:
                    missing_files.append(rel)
        if files and not node_missing:
            completed.append(node_id)
        else:
            remaining.append(node_id)

    total_m = len(milestones)
    ratio = round(len(completed) / total_m, 4) if total_m > 0 else 1.0
    return {
        "total_milestones": total_m,
        "completed_milestones": completed,
        "remaining_milestones": remaining,
        "existing_files": existing_files,
        "missing_files": missing_files,
        "convergence_ratio": ratio,
    }


def score_milestone_complexity(
    files: List[str],
    has_state_mutation: bool = False,
    cross_boundary: bool = False,
    fan_in: int = 0,
) -> Dict[str, Any]:
    """Quantitative milestone complexity scorer (1..10) inspired by claude-task-master & shrimp reflect."""
    score = 1 + min(3, len(files))
    if has_state_mutation:
        score += 2
    if cross_boundary:
        score += 2
    if fan_in >= 25:
        score += 2
    elif fan_in >= 10:
        score += 1
    bounded = max(1, min(10, score))
    expand = bounded >= 7
    reflect_notes: List[str] = []
    if expand:
        reflect_notes.append("Complexity >= 7: consider splitting milestone into smaller <=2-file TDD nodes.")
    if has_state_mutation:
        reflect_notes.append("Reflect check: ensure atomic write locking and rollback hook cover state schema.")
    return {
        "complexity_score": bounded,
        "expand_recommended": expand,
        "reflect_notes": reflect_notes,
    }


def _cli_handle_assess_idea(args: argparse.Namespace) -> int:
    parsed_criteria = _parse_decisions_arg(args.criteria)
    try:
        res = assess_idea_gate(
            slug=args.slug,
            criteria=parsed_criteria,
            concept_shaped=not getattr(args, "unshaped", False),
        )
    except ValueError as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        else:
            print(f"Error: {exc}")
        return 1
    if args.json:
        print(json.dumps(res.to_dict(), indent=2))
    else:
        print(f"[ASSESS-IDEA:{res.verdict.upper()}] {res.slug} — {res.decisive_reason}")
    return 0


def _cli_handle_converge(args: argparse.Namespace) -> int:
    if not os.path.isfile(args.file):
        print(f"Error: File not found: {args.file}")
        return 1
    target_root = _effective_cli_repo_root(getattr(args, "repo_root", None))
    with open(args.file, "r", encoding="utf-8", errors="replace") as fh:
        content = fh.read()
    delta = converge_plan_delta(content, repo_root=target_root)
    if args.json:
        print(json.dumps(delta, indent=2))
    else:
        print(
            f"[CONVERGE] completed={delta['completed_milestones']} "
            f"remaining={delta['remaining_milestones']} ratio={delta['convergence_ratio']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
