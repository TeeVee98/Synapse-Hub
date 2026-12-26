#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/solo_runner.py — Automated Solo 4-Pillar Verification Orchestrator

Integrates the 4 verification pillars of single-agent engineering rigor into an automated, deterministic pipeline:
  - Pillar 1: Test-First Inversion (Red-First Invariant with Forensic Red Receipt & Anti-Cheat Tautology Sentinel)
  - Pillar 2: 3-Phase Cognitive Persona Shifting (Red QA -> Blue Dev -> Purple Auditor)
  - Pillar 3: Live Dynamic Mutation Sentinel (micro_mutator with Diff-Scoped Targeting & >= 80% Threshold)
  - Pillar 4: Zero-Sum Prover-Verifier Debate (Nash Equilibrium extraction of 4 Contrarian Adversarial Perspectives)
"""

import argparse
from contextlib import contextmanager
import json
import os
import shutil  # noqa: F401
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
_MODULE_REPO_ROOT = _REPO_ROOT
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:
    pass

from tools.api.cross_service_contract_graph import (
    CrossServiceContractGraph,
    ServiceContractNode,
    EphemeralServiceSandbox,
)
from tools.core.circuit_breaker import LocatorRetryCircuitBreaker
from tools.lint.micro_mutator import evaluate_target  # noqa: F401
from tools.orchestration.goldfish_review import review_file as run_goldfish_review  # noqa: F401
from tools.orchestration.qa_event_stream import QaEventStream  # noqa: F401
from tools.orchestration.qa_instinct_vault import QAInstinctVault  # noqa: F401
from tools.orchestration.senior_code_review import (  # noqa: F401
    analyze_diff,
    get_git_diff,
    parse_diff,
    run_cross_llm_semantic_audit,
)
from tools.orchestration.worktree_manager import WorktreeManager  # noqa: F401
from tools.reasoning.constrained_decoding import ConstrainedDecoder  # noqa: F401
from tools.reasoning.formal_contract_verifier import FormalContractVerifier  # noqa: F401
from tools.reasoning.prover_verifier_games import ProverVerifierGame  # noqa: F401
from tools.reasoning.semantic_entropy import SemanticEntropyEngine  # noqa: F401
from tools.report.pinpoint_failure import compute_error_fingerprint  # noqa: F401
from tools.orchestration.solo_contracts import (
    AstTautologyAnalyzer,  # noqa: F401
    ClosedLoopRepairReceiptDTO,  # noqa: F401
    MicroContextExtractor,  # noqa: F401
    MicroContextPayload,  # noqa: F401
    REQUIRED_RED_SCENARIOS,  # noqa: F401
    ReadOnlyTestGuard,  # noqa: F401
    ScopedRedReceiptDTO,  # noqa: F401
    SignedRedReceipt,  # noqa: F401
    SpeculativeCandidatePrompt,  # noqa: F401
    WorkflowRepairAttemptDTO,  # noqa: F401
    _ANSI_ESCAPE_RE,  # noqa: F401
    _SCENARIO_PATTERNS,  # noqa: F401
    _build_green_failure_triage,  # noqa: F401
    _extract_file_imports,  # noqa: F401
    _extract_target_identifiers,  # noqa: F401
    _get_receipt_hmac_key as _contracts_get_receipt_hmac_key,
    _git_toplevel,  # noqa: F401
    _make_cli_repair_hook,  # noqa: F401
    _resolve_workflow_repair_defaults,  # noqa: F401
    _strip_ansi_and_nul,  # noqa: F401
    _verify_red_receipt_hmac as _contracts_verify_red_receipt_hmac,
    _write_json_atomic,  # noqa: F401
    calculate_composite_fitness_score,  # noqa: F401
    classify_test_failure,  # noqa: F401
    compress_solo_log_history,  # noqa: F401
    compute_mutation_receipt_hmac,  # noqa: F401
    compute_pareto_front,  # noqa: F401
    compute_red_receipt_hmac as _contracts_compute_red_receipt_hmac,
    detect_tautological_red,  # noqa: F401
    is_literal_constant,  # noqa: F401
    is_tautological_assertion,  # noqa: F401
    normalize_test_command,  # noqa: F401
    recertify_red_receipt_payload,  # noqa: F401
    resolve_active_plan_path,  # noqa: F401
    resolve_client_git_root,  # noqa: F401
    resolve_red_receipt_path,
    resolve_red_receipt_ttl,  # noqa: F401
    run_domain_verification_adapters,  # noqa: F401
    run_pre_submit_aci_gate,  # noqa: F401
    select_best_repair_trajectory,  # noqa: F401
    select_tournament_winner,  # noqa: F401
    split_cmd_portable,  # noqa: F401
    verify_red_target_relevance,  # noqa: F401
)


def _get_receipt_hmac_key() -> bytes:
    return _contracts_get_receipt_hmac_key(repo_root=_REPO_ROOT)


def compute_red_receipt_hmac(payload: Dict[str, Any], key: Optional[bytes] = None) -> str:
    effective_key = key if key is not None else _get_receipt_hmac_key()
    return _contracts_compute_red_receipt_hmac(payload, key=effective_key)


def _verify_red_receipt_hmac(payload: Dict[str, Any], key: Optional[bytes] = None) -> bool:
    effective_key = key if key is not None else _get_receipt_hmac_key()
    return _contracts_verify_red_receipt_hmac(payload, key=effective_key)


DEFAULT_RECEIPT_PATH = os.path.join(_REPO_ROOT, "reports", "tdd_red_receipt.json")
DEFAULT_PURPLE_RECEIPT_PATH = os.path.join(_REPO_ROOT, "reports", "tdd_purple_receipt.json")
DEFAULT_MUTATION_RECEIPT_PATH = os.path.join(_REPO_ROOT, "reports", "tdd_mutation_receipt.json")
DEFAULT_BATCH_RECEIPT_PATH = os.path.join(_REPO_ROOT, "reports", "solo_swarm_batch_receipt.json")
DEFAULT_EVENT_STREAM_PATH = os.path.join(_REPO_ROOT, "reports", "solo_swarm_event_stream.jsonl")
DEFAULT_MUTATION_THRESHOLD = 80.0

from tools.orchestration import solo_debate_oracle as _solo_debate_oracle  # noqa: E402
from tools.orchestration.solo_debate_oracle import (  # noqa: E402, F401
    CONTRARIAN_PERSPECTIVES,
    resolve_auto_targets as _resolve_auto_targets_impl,
    prepare_stateless_oracle_context,
    _decode_oracle_output,
    execute_external_oracle as _execute_external_oracle_impl,
    FormalContractStatus,
    SoloContractSummary,
    verify_neuro_symbolic_constraints as _verify_neuro_symbolic_constraints_impl,
    run_deterministic_race_audit,
    run_debate as _run_debate_impl,
)


@contextmanager
def _sync_solo_runtime() -> Any:
    targets = [
        (_solo_debate_oracle, "_REPO_ROOT", _REPO_ROOT),
        (_solo_debate_oracle, "record_solo_swarm_event", record_solo_swarm_event),
        (_solo_debate_oracle, "FormalContractVerifier", FormalContractVerifier),
        (_solo_debate_oracle, "SemanticEntropyEngine", SemanticEntropyEngine),
        (_solo_debate_oracle, "ConstrainedDecoder", ConstrainedDecoder),
        (_solo_debate_oracle, "get_git_diff", get_git_diff),
        (_solo_phase_certifier, "_REPO_ROOT", _REPO_ROOT),
        (_solo_phase_certifier, "record_solo_swarm_event", record_solo_swarm_event),
        (_solo_phase_certifier, "_unchanged_scope_digest", _unchanged_scope_digest),
        (_solo_phase_certifier, "_write_json_atomic", _write_json_atomic),
        (_solo_purple_engine, "_REPO_ROOT", _REPO_ROOT),
        (_solo_purple_engine, "_write_json_atomic", _write_json_atomic),
        (_solo_purple_engine, "record_solo_swarm_event", record_solo_swarm_event),
        (_solo_purple_engine, "_current_parent", _current_parent),
        (_solo_purple_engine, "_publish_child", _publish_child),
        (_solo_purple_engine, "_run_host_mutation_eval", _run_host_mutation_eval),
        (_solo_purple_engine, "_run_mutation_in_sandbox", _run_mutation_in_sandbox),
        (_solo_purple_engine, "get_git_diff", get_git_diff),
        (_solo_purple_engine, "analyze_diff", analyze_diff),
        (_solo_purple_engine, "parse_diff", parse_diff),
        (_solo_purple_engine, "run_cross_llm_semantic_audit", run_cross_llm_semantic_audit),
        (_solo_purple_engine, "run_goldfish_review", run_goldfish_review),
        (_solo_purple_engine, "evaluate_target", evaluate_target),
        (_solo_purple_engine, "run_pre_submit_aci_gate", run_pre_submit_aci_gate),
        (_solo_purple_engine, "run_domain_verification_adapters", run_domain_verification_adapters),
        (_solo_purple_engine, "resolve_auto_targets", resolve_auto_targets),
        (_solo_purple_engine, "verify_neuro_symbolic_constraints", verify_neuro_symbolic_constraints),
        (_solo_purple_engine, "execute_external_oracle", execute_external_oracle),
    ]
    saved = [(mod, attr, getattr(mod, attr)) for mod, attr, _ in targets]
    for mod, attr, val in targets:
        setattr(mod, attr, val)
    try:
        yield
    finally:
        for mod, attr, prev in saved:
            setattr(mod, attr, prev)


def resolve_auto_targets(*args: Any, **kwargs: Any) -> Any:
    with _sync_solo_runtime():
        return _resolve_auto_targets_impl(*args, **kwargs)


def execute_external_oracle(*args: Any, **kwargs: Any) -> Any:
    with _sync_solo_runtime():
        return _execute_external_oracle_impl(*args, **kwargs)


def verify_neuro_symbolic_constraints(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    with _sync_solo_runtime():
        return _verify_neuro_symbolic_constraints_impl(*args, **kwargs)


def run_debate(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    with _sync_solo_runtime():
        return _run_debate_impl(*args, **kwargs)


from tools.orchestration.solo_adapters import (  # noqa: E402, F401
    BaseTestAdapter,
    JestPlaywrightAdapter,
    JUnitXMLAdapter,
    PytestAdapter,
    _normalize_python_command,
    resolve_test_adapter,
    _build_shard_command_args,
    _format_shard_command,
    _resolve_shard_tmp_root,
    extract_test_files_from_cmd,
    shard_test_execution,
)


from tools.orchestration import solo_phase_certifier as _solo_phase_certifier  # noqa: E402
from tools.orchestration.solo_phase_certifier import (  # noqa: E402, F401
    _certify_witnessed_green,
    _certify_witnessed_red,
    _current_parent,
    _is_git_ancestor,
    _persist_witnessed_certificate as _persist_witnessed_certificate_impl,
    _phase_path,
    _publish_child,
    _store_immutable_certificate,
    _strict_archive_paths,
    _unchanged_scope_digest,
    certify_green_phase as _certify_green_phase_impl,
    certify_red_phase as _certify_red_phase_impl,
    compute_test_files_snapshot,
    lock_test_files,
    query_instinct_guidance,
    record_instinct_observation,
    record_solo_swarm_event as _record_solo_swarm_event_impl,
    unlock_test_files,
)


def _persist_witnessed_certificate(*args: Any, **kwargs: Any) -> Any:
    with _sync_solo_runtime():
        return _persist_witnessed_certificate_impl(*args, **kwargs)


def record_solo_swarm_event(
    event_type: str,
    actor: str,
    payload: Dict[str, Any],
    stream_path: Optional[str] = None,
    repo_root: Optional[str] = None,
    certificate_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    prev_root = _solo_phase_certifier._REPO_ROOT
    _solo_phase_certifier._REPO_ROOT = _REPO_ROOT
    try:
        return _record_solo_swarm_event_impl(
            event_type=event_type,
            actor=actor,
            payload=payload,
            stream_path=stream_path,
            repo_root=repo_root or _REPO_ROOT,
            certificate_path=certificate_path,
        )
    finally:
        _solo_phase_certifier._REPO_ROOT = prev_root


from dataclasses import dataclass


@dataclass(frozen=True)
class SoloRun:
    """Immutable receipt describing an explicitly opted-in /solo CU surface resolution."""

    run_id: str
    opted_in: bool
    surface: str = "cli_api"


def resolve_solo_execution_surface(
    task_summary: str,
    *,
    has_api: bool = False,
    has_dom: bool = False,
    has_mobile_session: bool = False,
    has_desktop_ax: bool = False,
    sidecar_available: bool = False,
    enabled_override: Optional[bool] = None,
) -> Optional[Any]:
    """Opt-in SurfaceRouter hook; returns None when computer_use.enabled is false."""
    enabled = enabled_override
    if enabled is None:
        cfg_path = os.path.join(_REPO_ROOT, "synapse.config.json")
        try:
            with open(cfg_path, "r", encoding="utf-8") as fh:
                cfg = json.load(fh)
            cu_cfg = cfg.get("computer_use", {}) if isinstance(cfg, dict) else {}
            enabled = bool(cu_cfg.get("enabled", False)) if isinstance(cu_cfg, dict) else False
        except (OSError, ValueError):
            enabled = False
    if not enabled:
        return None
    import importlib

    optional_cu_router = ("tools", "computer_use", "surface_router")
    try:
        mod = importlib.import_module(".".join(optional_cu_router))
    except ModuleNotFoundError:
        return None
    select_execution_surface = mod.select_execution_surface

    return select_execution_surface(
        task_summary,
        has_api=has_api,
        has_dom=has_dom,
        has_mobile_session=has_mobile_session,
        has_desktop_ax=has_desktop_ax,
        sidecar_available=sidecar_available,
    )


def certify_red_phase(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    with _sync_solo_runtime():
        return _certify_red_phase_impl(*args, **kwargs)


def certify_green_phase(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    with _sync_solo_runtime():
        return _certify_green_phase_impl(*args, **kwargs)


from tools.orchestration import solo_purple_engine as _solo_purple_engine  # noqa: E402
from tools.orchestration.solo_purple_engine import (  # noqa: E402, F401
    _run_mutation_in_sandbox,
    _run_host_mutation_eval,
    _load_cli_batch_specs,
    _publish_purple_checks as _publish_purple_checks_impl,
    evaluate_tournament_candidate,
    ZeroTokenArbiter,
    AsyncCandidateSpeculator,
    run_tournament,
    certify_mutation_phase as _certify_mutation_phase_impl,
    certify_purple_phase as _certify_purple_phase_impl,
)


def _publish_purple_checks(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    with _sync_solo_runtime():
        return _publish_purple_checks_impl(*args, **kwargs)


def certify_mutation_phase(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    with _sync_solo_runtime():
        return _certify_mutation_phase_impl(*args, **kwargs)


def certify_purple_phase(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    with _sync_solo_runtime():
        return _certify_purple_phase_impl(*args, **kwargs)




def get_status(
    receipt_path: Optional[str] = None,
    repo_root: Optional[str] = None,
    milestone_id: Optional[str] = None,
    plan_slug: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Returns current Solo-Swarm verification status along with additive Delivery State Projection.
    """
    from tools.orchestration.delivery_state import resolve_delivery_state

    target_receipt = receipt_path or DEFAULT_RECEIPT_PATH
    has_red = os.path.exists(target_receipt)
    red_data = None
    if has_red:
        try:
            with open(target_receipt, "r", encoding="utf-8") as f:
                red_data = json.load(f)
        except Exception:
            red_data = {"status": "CORRUPTED"}

    root = repo_root or _REPO_ROOT
    delivery_state = resolve_delivery_state(
        repo_root=root,
        milestone_id=milestone_id,
        plan_slug=plan_slug,
        receipt_path=target_receipt,
    )

    return {
        "red_receipt_exists": has_red,
        "receipt_file": target_receipt,
        "red_details": red_data,
        "protocol": "Solo 4-Weapon Orchestrator",
        "standards_reference": "standards/qa-process/solo-protocol.md",
        "contrarian_perspectives_count": len(CONTRARIAN_PERSPECTIVES),
        "delivery_state": delivery_state,
    }


def execute_state_flushing_batch(
    batch_specs: List[Dict[str, Any]],
    repo_root: Optional[str] = None,
    event_stream_path: Optional[str] = None,
    batch_receipt_path: Optional[str] = None,
    contract_graph_path: Optional[str] = None,
    use_sandbox: bool = True,
) -> Dict[str, Any]:
    """
    Massive Distributed Systems Enhancement: State-Flushing DAG Pipeline with Typed Contract Sentinel.
    Iteratively executes Solo-Swarm verification across multiple services / modules sequentially,
    wiping working context memory, offload files, and Python GC between steps while enforcing
    cross-service contract compatibility (OpenAPI/CDC) and ephemeral sandboxing.
    """
    import gc

    root = repo_root or _REPO_ROOT
    out_receipt = batch_receipt_path or DEFAULT_BATCH_RECEIPT_PATH
    start_time = datetime.now(timezone.utc)
    step_results = []
    all_passed = True

    offload_dir = os.path.join(root, "scratch", "offload")
    batch_breaker = LocatorRetryCircuitBreaker(
        max_failures=2,
        state_file=os.path.join(os.path.dirname(os.path.abspath(out_receipt)), ".batch_breaker_state.json"),
    )
    batch_breaker.reset()

    # Initialize Cross-Service Contract Graph if contracts are present
    contract_graph: Optional[CrossServiceContractGraph] = None
    if contract_graph_path and os.path.isfile(contract_graph_path):
        try:
            with open(contract_graph_path, "r", encoding="utf-8") as f:
                c_data = json.load(f)
            contract_graph = CrossServiceContractGraph.from_dict(c_data)
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass
    elif any(
        spec.get("contracts") or spec.get("spec_data") or spec.get("consumes") or spec.get("spec_path")
        for spec in batch_specs
    ):
        contract_graph = CrossServiceContractGraph()
        for s in batch_specs:
            s_id = s.get("target_id", "")
            s_spec_data = s.get("spec_data") or s.get("contracts") or {}
            s_consumes = s.get("consumes", [])
            s_spec_path = s.get("spec_path")
            if s_spec_path and not s_spec_data and os.path.isfile(s_spec_path):
                try:
                    with open(s_spec_path, "r", encoding="utf-8") as f:
                        s_spec_data = json.load(f)
                except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                    pass
            contract_graph.register_service(ServiceContractNode(
                service_id=s_id,
                version=s.get("version", "1.0.0"),
                spec_path=s_spec_path,
                spec_data=s_spec_data,
                consumes=s_consumes,
                metadata=s.get("metadata", {}),
            ))

    for idx, spec in enumerate(batch_specs, 1):
        target_id = spec.get("target_id", f"target_{idx}")
        target_file = spec.get("target_file", "")
        test_cmd = spec.get("test_cmd", "")
        threshold = spec.get("threshold", DEFAULT_MUTATION_THRESHOLD)

        step_entry: Dict[str, Any] = {
            "index": idx,
            "target_id": target_id,
            "target_file": target_file,
            "test_cmd": test_cmd,
            "phases": {},
        }

        # Inject Cross-Service Contract context
        if contract_graph and target_id in contract_graph.nodes:
            try:
                svc_ctx = contract_graph.get_service_context(target_id)
                step_entry["contract_context"] = {
                    "upstream_dependencies": list(svc_ctx["upstream_dependencies"].keys()),
                    "downstream_consumers": [c["consumer_id"] for c in svc_ctx["downstream_consumers"]],
                }
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass

        record_solo_swarm_event(
            event_type="BATCH_STEP_STARTED",
            actor="batch-orchestrator",
            payload={"step": idx, "target_id": target_id, "target_file": target_file},
            stream_path=event_stream_path,
            repo_root=root,
        )

        step_passed = True

        # Ephemeral Micro-Sandbox manager
        sandbox_mgr = (
            EphemeralServiceSandbox(
                service_id=target_id,
                base_dir=os.path.join(root, "scratch", "sandboxes"),
                port_offset=idx,
            )
            if use_sandbox
            else None
        )

        def _run_step_body() -> bool:
            nonlocal step_passed
            # 1. Run Green Phase if test_cmd provided
            if test_cmd:
                require_red = spec.get("require_red", False)
                step_milestone = spec.get("milestone_id")
                step_receipt = spec.get("receipt_path") or (
                    resolve_red_receipt_path(root, milestone_id=step_milestone)
                    if step_milestone
                    else DEFAULT_RECEIPT_PATH
                )
                if require_red:
                    green_res = certify_green_phase(
                        test_cmd=test_cmd,
                        receipt_path=step_receipt,
                        cwd=root,
                        event_stream_path=event_stream_path,
                        sandbox_mode="host" if not use_sandbox else "worktree",
                        milestone_id=step_milestone,
                    )
                else:
                    adapter = resolve_test_adapter(test_cmd)
                    s_code, s_out = adapter.execute(test_cmd, cwd=root)
                    green_res = {
                        "status": "CERTIFIED_GREEN" if s_code == 0 else "GREEN_FAILED",
                        "passed": s_code == 0,
                        "exit_code": s_code,
                        "test_cmd": test_cmd,
                        "output": s_out[-500:] if len(s_out) > 500 else s_out,
                    }
                step_entry["phases"]["green"] = green_res
                if not green_res.get("passed", False):
                    step_passed = False

            # 2. Run Mutation Phase if target_file and test_cmd provided
            run_mutation = spec.get("mutation", True) and not spec.get("skip_mutation", False)
            if target_file and test_cmd and step_passed and run_mutation:
                mut_res = certify_mutation_phase(
                    target_file=target_file,
                    test_cmd=test_cmd,
                    threshold=threshold,
                    repo_root=root,
                    event_stream_path=event_stream_path,
                )
                step_entry["phases"]["mutation"] = mut_res
                if not mut_res.get("passed", False):
                    step_passed = False

            # 3. Run Purple Audit when explicitly enabled on batch spec
            if spec.get("purple", False) and step_passed:
                purple_res = certify_purple_phase(
                    target="uncommitted",
                    target_file=target_file,
                    repo_root=root,
                    event_stream_path=event_stream_path,
                )
                step_entry["phases"]["purple"] = purple_res
                if not purple_res.get("passed", False):
                    step_passed = False

            # 3. Run Neuro-Symbolic contract verification if target_file exists
            if target_file:
                abs_f = os.path.join(root, target_file) if not os.path.isabs(target_file) else target_file
                if os.path.isfile(abs_f):
                    ns_res = verify_neuro_symbolic_constraints(
                        target_file=target_file,
                        repo_root=root,
                        event_stream_path=event_stream_path,
                    )
                    step_entry["phases"]["neuro_symbolic"] = ns_res
                    if not ns_res.get("passed", False):
                        step_passed = False

            # 4. Cross-Service Contract Drift Verification
            new_spec = spec.get("new_spec") or spec.get("new_spec_data")
            if contract_graph and target_id in contract_graph.nodes and new_spec:
                compat = contract_graph.verify_contract_compatibility(target_id, new_spec)
                if not compat["is_compatible"]:
                    step_entry["phases"]["contract"] = {
                        "status": "CONTRACT_DRIFT_DETECTED",
                        "passed": False,
                        "breaking_changes": compat["breaking_changes"],
                        "impacted_consumers": compat["impacted_consumers"],
                        "contract_health_score": compat.get("contract_health_score", 0.0),
                    }
                    step_passed = False
                    record_solo_swarm_event(
                        event_type="CONTRACT_DRIFT_DETECTED",
                        actor="batch-orchestrator",
                        payload={
                            "target_id": target_id,
                            "breaking_changes": compat["breaking_changes"],
                            "impacted_consumers": compat["impacted_consumers"],
                        },
                        stream_path=event_stream_path,
                        repo_root=root,
                    )
                else:
                    step_entry["phases"]["contract"] = {
                        "status": "CONTRACT_VERIFIED",
                        "passed": True,
                        "contract_health_score": compat.get("contract_health_score", 100.0),
                    }
            elif contract_graph and target_id in contract_graph.nodes:
                step_entry["phases"]["contract"] = {
                    "status": "CONTRACT_VERIFIED",
                    "passed": True,
                    "contract_health_score": 100.0,
                }

            return step_passed

        if batch_breaker.is_tripped(target_id):
            cb_state = batch_breaker.evaluate_retry_guard(target_id)
            step_passed = False
            step_entry["phases"]["circuit_breaker"] = {
                "status": "CIRCUIT_BREAKER_OPEN",
                "passed": False,
                "circuit_breaker": cb_state,
                "error": f"Batch target '{target_id}' halted by Circuit Breaker after {cb_state['failure_count']} consecutive failures.",
            }
        elif sandbox_mgr:
            with sandbox_mgr:
                _run_step_body()
        else:
            _run_step_body()

        if step_passed:
            batch_breaker.record_success(target_id)
        elif "circuit_breaker" not in step_entry["phases"]:
            batch_breaker.record_failure(target_id, error_message=f"Batch step {idx} failed for target '{target_id}'")
        step_entry["circuit_breaker"] = batch_breaker.evaluate_retry_guard(target_id)

        step_entry["passed"] = step_passed
        if not step_passed:
            all_passed = False

        step_results.append(step_entry)

        # STATE-FLUSHING MEMORY RESET
        if os.path.isdir(offload_dir):
            try:
                for fn in os.listdir(offload_dir):
                    fp = os.path.join(offload_dir, fn)
                    if os.path.isfile(fp):
                        os.remove(fp)
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass
        gc.collect()

        record_solo_swarm_event(
            event_type="BATCH_STEP_COMPLETED",
            actor="batch-orchestrator",
            payload={"step": idx, "target_id": target_id, "passed": step_passed},
            stream_path=event_stream_path,
            repo_root=root,
        )

    total_duration = (datetime.now(timezone.utc) - start_time).total_seconds()
    batch_summary = {
        "status": "BATCH_CERTIFIED" if all_passed else "BATCH_FAILED",
        "passed": all_passed,
        "total_targets": len(batch_specs),
        "targets_passed": sum(1 for s in step_results if s["passed"]),
        "targets_failed": sum(1 for s in step_results if not s["passed"]),
        "total_duration_sec": total_duration,
        "steps": step_results,
        "receipt_file": out_receipt,
    }

    try:
        os.makedirs(os.path.dirname(os.path.abspath(out_receipt)), exist_ok=True)
        with open(out_receipt, "w", encoding="utf-8") as f:
            json.dump(batch_summary, f, indent=2)
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

    return batch_summary


def _task_summary(value: str) -> str:
    """Accept one concise line, never an entire transcript."""
    summary = value.strip()
    if not summary or len(summary) > 2048 or not summary.isprintable():
        raise argparse.ArgumentTypeError("Provide one short task summary (1 to 2048 printable characters).")
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="solo_runner.py",
        description="Solo 4-Pillar Verification Orchestrator: Automated Test-First, Cognitive Shift, Mutation & Debate Runner.",
    )
    group = parser.add_argument_group("Solo Action Modes")
    parser.add_argument("--task-context", type=_task_summary, help="Solo task summary for local evaluation or phase routing")
    parser.add_argument("--rag-input", action="append", default=[], help="Trusted client fixture path (repeatable)")
    group.add_argument("--proposal", type=str, help="Pillar 4: Run Prover-Verifier debate on architectural/test proposal")
    group.add_argument("--red", action="store_true", help="Pillar 1: Verify and certify Red Phase (test must fail)")
    group.add_argument("--green", action="store_true", help="Pillar 2: Verify and certify Green Phase (test must pass)")
    group.add_argument("--mutation", action="store_true", help="Pillar 3: Run live dynamic mutation testing")
    group.add_argument("--purple", action="store_true", help="Pillar 2 Phase 3: Verify and certify Purple Phase (Tech Lead & Security Auditor)")
    group.add_argument("--tournament", nargs="*", help="Swarm Tournament: Run head-to-head tournament evaluation between candidate paths or worktrees")
    group.add_argument("--speculate", type=int, nargs="?", const=2, default=None, help="MCI Swarm: Run async multi-candidate speculative generation (default count: 2)")
    group.add_argument("--oracle-cmd", type=str, help="Stateless external model / CLI oracle command for adversarial verification (eliminates single-LLM cognitive bias)")
    group.add_argument("--neuro-symbolic", action="store_true", help="Run Tier 15 formal neuro-symbolic solver verification on target module contracts")
    group.add_argument("--batch-queue", type=str, help="Path to JSON file containing target specifications for state-flushing multi-service execution")
    group.add_argument("--batch-json", type=str, help="JSON string representing a list of batch targets for state-flushing execution")
    group.add_argument("--from-plan", type=str, default="", help="Compile and execute a Spec-Driven Super-Plan Markdown DAG sequentially via /solo")
    group.add_argument("--contract-graph", type=str, help="Cross-Service Contract Graph JSON file for multi-service dependency and breaking change tracking")
    group.add_argument("--no-sandbox", action="store_true", help="Disable ephemeral micro-sandbox isolation during batch execution")
    group.add_argument("--lock-tests", nargs="*", help="Milestone 2: Lock specified or discovered test files to OS read-only mode (0o444)")
    group.add_argument("--unlock-tests", nargs="*", help="Milestone 2: Restore write permissions (0o644) to test files")
    group.add_argument("--status", action="store_true", help="Display current Solo-Swarm verification state")

    parser.add_argument("--test-cmd", type=str, default="", help="Dynamic test command (e.g. 'pytest tests/test_target.py')")
    parser.add_argument("--profile", choices=["code", "manual"], default="code", help="Verification profile: code (default) or manual")
    parser.add_argument("--spec", type=str, default="", help="Specification/BRD file path for --profile manual verification")
    parser.add_argument("--target", "--target-file", dest="target", type=str, default="", help="Target source file for mutation testing or static audit (auto-resolved from git diff if omitted)")
    parser.add_argument("--milestone", type=str, default="", help="Milestone Node ID (e.g. M1) for milestone-scoped receipts and --from-plan filtering")
    parser.add_argument("--plan-slug", type=str, default="", help="Optional plan slug to namespace milestone Red receipts (<slug>__<milestone>_red.json)")
    parser.add_argument("--require-four-scenarios", action="store_true", help="Enforce 4-scenario coverage (positive, negative, boundary, cli/resilience) during --red certification")
    parser.add_argument("--recertify-red", action="store_true", help="Audited Red recertification chaining recertified_from_hmac to the prior Red receipt")
    parser.add_argument("--strict-red", action="store_true", help="Require prior milestone Red receipt in --from-plan instead of allowing verified_replay (default on CLI)")
    parser.add_argument("--allow-replay", action="store_true", help="Allow verified_replay in --from-plan without prior milestone Red receipt")
    parser.add_argument("--no-review", action="store_true", help="Skip automatic closed-loop /review verification in --from-plan or standalone --purple")
    parser.add_argument("--ttl", type=int, default=None, help="Red receipt TTL in seconds (default: 900 or SYNAPSE_RED_RECEIPT_TTL_SEC)")
    parser.add_argument("--decision-log", type=str, default="decisions.tsv", help="Path to append-only decisions.tsv log for --from-plan execution")
    parser.add_argument("--rounds", type=int, default=3, help="Debate rounds for Pillar 4 (default: 3)")
    parser.add_argument("--judge-mode", choices=["strict", "evidence_weighted", "consensus"], default="strict", help="Debate judge mode")
    parser.add_argument("--threshold", type=float, default=DEFAULT_MUTATION_THRESHOLD, help="Minimum mutation score threshold (default: 80.0)")
    parser.add_argument("--timeout", type=float, default=60.0, help="Per-mutant test execution timeout in seconds")
    parser.add_argument("--receipt-path", type=str, default=DEFAULT_RECEIPT_PATH, help="Path to TDD Red Receipt file")
    parser.add_argument("--diff-only", action="store_true", default=True, help="Scope mutations strictly to line ranges modified in git diff (default: True)")
    parser.add_argument("--full-file", action="store_true", help="Force mutation testing across full file instead of diff-scoped lines")
    parser.add_argument("--runner", choices=["auto", "pytest", "jest", "playwright", "junit"], default="auto", help="Test runner adapter (default: auto)")
    parser.add_argument("--sandbox", choices=["worktree", "docker", "host"], default="worktree", help="Execution isolation backend for Green & Mutation phases (default: worktree)")
    parser.add_argument("--shard", type=int, default=1, help="Actor Swarm Sharding: Partition test files across N shards via LPT bin-packing")
    parser.add_argument("--max-repair-rounds", type=int, default=None, help="Bounded /review -> /solo repair rounds in --from-plan (capped at 2; defaults to synapse.config.json)")
    parser.add_argument("--repair-cmd", type=str, default="", help="Optional shell-free CLI repair runner hook executed per bounded repair round")
    parser.add_argument("--event-stream", type=str, default="", help="Path to cryptographic event stream JSONL log")
    parser.add_argument("--cross-llm", action="store_true", help="Enable opt-in orthogonal Cross-Family Semantic Auditor inside --purple")
    parser.add_argument("--property-evidence", type=str, default="", help="Record or inspect local append-only Python contract property evidence DB")
    parser.add_argument("--property-key", type=str, default=None, help="Contract property ID for --property-evidence (record or inspect)")
    parser.add_argument("--property-function", type=str, default="", help="Python function name in --target to formally verify & record into --property-evidence")
    parser.add_argument("--property-predicate", type=str, default=None, help="Optional contract predicate expression for --property-function")
    parser.add_argument("--property-covers", nargs="*", default=None, help="Optional extra covered file paths for --property-evidence fingerprint")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    return parser


def main() -> int:
    from tools.orchestration.solo_cli import run_cli_main
    return run_cli_main(sys.modules[__name__])


if __name__ == '__main__':
    sys.exit(main())
