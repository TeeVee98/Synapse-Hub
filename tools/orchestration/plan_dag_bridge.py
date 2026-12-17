#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/plan_dag_bridge.py — Closed-Loop Plan-to-Solo DAG Bridge
----------------------------------------------------------------------------
Deterministically compiles a validated Spec-Driven Super-Plan Markdown DAG into
sequential Single-Agent `/solo` milestone execution specs and orchestrates:
  Scope Guard -> Red/Green Certification -> Mutation Audit -> Purple Audit -> DecisionLog
with O(1) memory flushing and path-scoped rollback on unauthorized edits.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import gc
import hashlib
import hmac
import importlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.context.history_processor_pipeline import HistoryTurn
from tools.core.decision_log import DecisionRowDTO, append_decision_row
from tools.design.dag_self_healer import (
    DAGNode,
    SelfHealingDAGExecutor,
    WorkspaceBaseline,
    _collect_git_workspace_entries,
    _norm_rel_path,
    _sha256_file_if_exists,
    parse_plan_to_dag,
)
from tools.lint.plan_schema_sentinel import rollback_path_scoped_detailed
from tools.orchestration.solo_contracts import (
    _get_receipt_hmac_key,
    _write_json_atomic,
    get_receipt_hmac_key_readonly,
    compute_mutation_receipt_hmac,
    resolve_red_receipt_path,
    split_cmd_portable,
)
from tools.orchestration.swe_qa_aci import SweQaAci

_CODE_EXTS = (".py", ".ts", ".js", ".java", ".groovy")


@dataclass(frozen=True)
class MilestoneExecutionSpecDTO:
    """Typed single-milestone execution specification compiled from a Markdown plan DAG."""

    node_id: str
    title: str
    depends_on: Tuple[str, ...]
    write_set: Tuple[str, ...]
    target_source_files: Tuple[str, ...]
    test_cmd: str
    pass_gate: str
    rollback_hook: str
    require_four_scenarios: bool = True
    mutation_threshold: float = 80.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AggregatedMutationReceiptDTO:
    """Milestone-level mutation receipt aggregating multiple target source files."""

    milestone_id: str
    status: str
    passed: bool
    mutation_score: float
    required_threshold: float
    targets_evaluated: Tuple[str, ...]
    total_generated: int
    killed: int
    survived: int
    receipt_hmac: str


@dataclass(frozen=True)
class PlanExecutionSummaryDTO:
    """Aggregated execution receipt across all compiled milestones in a Super-Plan."""

    plan_path: str
    passed: bool
    milestones_total: int
    milestones_passed: int
    halted_at_node: Optional[str]
    decision_log_path: str
    receipt_paths: Tuple[str, ...]
    milestone_results: Tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    review_result: Optional[Dict[str, Any]] = None
    history_compression: Optional[Dict[str, Any]] = None
    repair_receipt: Optional[Dict[str, Any]] = None
    closure_status: str = "PARTIAL"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan_path": self.plan_path,
            "passed": self.passed,
            "milestones_total": self.milestones_total,
            "milestones_passed": self.milestones_passed,
            "halted_at_node": self.halted_at_node,
            "decision_log_path": self.decision_log_path,
            "receipt_paths": list(self.receipt_paths),
            "milestone_results": list(self.milestone_results),
            "review_result": self.review_result,
            "history_compression": self.history_compression,
            "repair_receipt": self.repair_receipt,
            "closure_status": self.closure_status,
        }


def _is_test_path(path: str) -> bool:
    norm = path.replace("\\", "/").strip()
    base = os.path.basename(norm).lower()
    return (
        norm.startswith("tests/")
        or "/tests/" in norm
        or base.startswith("test_")
        or base.endswith("_test.py")
        or ".spec." in base
        or ".test." in base
    )


def _topological_order(nodes: Dict[str, DAGNode]) -> List[DAGNode]:
    """Returns DAGNode instances in deterministic topological order, raising ValueError on cycles."""
    in_degree: Dict[str, int] = {nid: 0 for nid in nodes}
    dependents: Dict[str, List[str]] = {nid: [] for nid in nodes}

    for nid, node in nodes.items():
        for dep in node.depends_on:
            if dep not in nodes:
                raise ValueError(f"Milestone '{nid}' depends on unknown milestone '{dep}'.")
            in_degree[nid] += 1
            dependents[dep].append(nid)

    queue: List[str] = [nid for nid in nodes if in_degree[nid] == 0]
    ordered: List[DAGNode] = []
    visited: Set[str] = set()

    while queue:
        curr = queue.pop(0)
        if curr in visited:
            continue
        visited.add(curr)
        ordered.append(nodes[curr])
        for nxt in dependents[curr]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    if len(ordered) != len(nodes):
        remaining = [nid for nid in nodes if nid not in visited]
        raise ValueError(f"Circular dependency cycle detected in plan DAG involving nodes: {remaining}")
    return ordered


def _is_tier0_plan(plan_content: str) -> bool:
    return bool(re.search(r"Fast-Track\s+Micro-Plan|Tier\s+0\s+Fast-Track|FAST_TRACK", plan_content, re.IGNORECASE))


def _resolve_plan_file_path(plan_path: str, repo_root: str) -> str:
    """Resolves plan_path relative to client repo_root first before falling back to CWD."""
    if os.path.isabs(plan_path):
        return plan_path
    in_repo = os.path.join(repo_root, plan_path)
    if os.path.isfile(in_repo):
        return in_repo
    if os.path.isfile(plan_path):
        return os.path.abspath(plan_path)
    return in_repo


def compile_plan_to_solo_specs(
    plan_path: str,
    repo_root: str = _REPO_ROOT,
    profile: str = "auto",
) -> List[MilestoneExecutionSpecDTO]:
    """Compiles a validated super-plan Markdown DAG into topologically ordered MilestoneExecutionSpecDTO items."""
    from tools.manual.manual_pipeline_adapter import detect_plan_profile

    if not plan_path or not str(plan_path).strip():
        raise ValueError("plan_path must be a non-empty string.")

    resolved_path = _resolve_plan_file_path(plan_path, repo_root)
    if not os.path.isfile(resolved_path):
        raise FileNotFoundError(f"Plan file not found: {resolved_path}")

    with open(resolved_path, "r", encoding="utf-8", errors="replace") as fh:
        content = fh.read()

    if not content.strip():
        raise ValueError(f"Plan file '{resolved_path}' is empty.")

    effective_profile = detect_plan_profile(content, explicit_profile=profile)
    executor = parse_plan_to_dag(content, repo_root=repo_root)
    if not executor.nodes:
        raise ValueError(f"Plan file '{resolved_path}' defines zero executable DAG milestones.")

    ordered_nodes = _topological_order(executor.nodes)
    tier0 = _is_tier0_plan(content)

    specs: List[MilestoneExecutionSpecDTO] = []
    for node in ordered_nodes:
        write_set = tuple(w.replace("\\", "/").strip() for w in node.write_set if w.strip())
        if effective_profile == "manual":
            source_files = tuple(w for w in write_set if w.lower().endswith(".md"))
        else:
            source_files = tuple(
                w for w in write_set
                if w.lower().endswith(_CODE_EXTS) and not _is_test_path(w)
            )
        test_files = [w for w in write_set if _is_test_path(w)]

        pass_gate = (node.pass_gate or "").strip()
        if pass_gate:
            test_cmd = pass_gate
        elif test_files:
            test_cmd = f"python3 -m pytest {' '.join(test_files)} -q"
        else:
            test_cmd = ""

        specs.append(
            MilestoneExecutionSpecDTO(
                node_id=node.node_id,
                title=node.title or f"Milestone {node.node_id}",
                depends_on=tuple(node.depends_on),
                write_set=write_set,
                target_source_files=source_files,
                test_cmd=test_cmd,
                pass_gate=pass_gate or test_cmd,
                rollback_hook=(node.rollback_hook or "").strip(),
                require_four_scenarios=not tier0,
                mutation_threshold=80.0,
            )
        )
    return specs


MAX_SAFE_UNAUTHORIZED_ROLLBACK = 10


def _rollback_unauthorized_files(
    unauthorized: List[str],
    repo_root: str,
    workspace_baseline: Optional[WorkspaceBaseline] = None,
    session_owned_paths: Optional[Iterable[str]] = None,
    expected_owned_hashes: Optional[Dict[str, Optional[str]]] = None,
) -> Dict[str, Any]:
    """Restores tracked unauthorized files and removes untracked unauthorized files safely within repo_root."""
    filtered = [p for p in unauthorized if p and not p.startswith("SCOPE_GUARD_UNVERIFIABLE:")]
    if workspace_baseline is not None:
        owned_set = {
            _norm_rel_path(p)
            for p in (session_owned_paths or [])
            if isinstance(p, str) and p.strip()
        }
        exp_hashes = {
            _norm_rel_path(k): v
            for k, v in (expected_owned_hashes or {}).items()
            if isinstance(k, str) and k.strip()
        }
        ok_ws, cur_entries, st_err = _collect_git_workspace_entries(repo_root)
        if not ok_ws:
            return {
                "success": False,
                "aborted_before_write": True,
                "reverted_files": [],
                "removed_created_files": [],
                "reason": f"Rollback aborted before write: {st_err}",
            }
        preserved: List[str] = []
        rollback_candidates: List[str] = []
        for raw_p in filtered:
            norm_p = _norm_rel_path(raw_p)
            base_snap = workspace_baseline.entries.get(norm_p)
            cur_snap = cur_entries.get(norm_p)
            if base_snap is not None and cur_snap == base_snap and norm_p not in owned_set:
                preserved.append(norm_p)
                continue
            if norm_p not in owned_set:
                return {
                    "success": False,
                    "aborted_before_write": True,
                    "preserved_files": preserved,
                    "reverted_files": [],
                    "removed_created_files": [],
                    "reason": f"Rollback aborted before write: missing session ownership for '{norm_p}'.",
                }
            if norm_p in exp_hashes:
                live_sha = _sha256_file_if_exists(os.path.join(repo_root, norm_p))
                if live_sha != exp_hashes[norm_p]:
                    return {
                        "success": False,
                        "aborted_before_write": True,
                        "preserved_files": preserved,
                        "reverted_files": [],
                        "removed_created_files": [],
                        "reason": f"Rollback aborted before write: concurrent modification detected on '{norm_p}'.",
                    }
            rollback_candidates.append(norm_p)
        filtered = rollback_candidates
    if len(filtered) > MAX_SAFE_UNAUTHORIZED_ROLLBACK:
        return {
            "success": False,
            "aborted_bulk_rollback": True,
            "reverted_files": [],
            "removed_created_files": [],
            "reason": (
                f"Bulk dirty-tree rollback aborted ({len(filtered)} files > safety cap {MAX_SAFE_UNAUTHORIZED_ROLLBACK}). "
                "Commit, stash, or clean pre-existing workspace changes before running --from-plan."
            ),
        }
    tracked: List[str] = []
    untracked: List[str] = []
    for path in filtered:
        norm = path.replace("\\", "/").strip()
        cat_res = subprocess.run(
            ["git", "cat-file", "-e", f"HEAD:{norm}"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if cat_res.returncode == 0:
            tracked.append(norm)
        else:
            full_p = os.path.join(repo_root, norm)
            if os.path.isfile(full_p):
                untracked.append(norm)
    if not tracked and not untracked:
        return {"success": True, "reverted_files": [], "removed_created_files": []}
    return rollback_path_scoped_detailed(
        base_commit="HEAD",
        declared_modify=tracked,
        created_files=untracked,
        repo_root=repo_root,
    )


@dataclass(frozen=True)
class SoloPhaseCallbacks:
    """Dependency-inverted phase hooks injected by solo_runner to keep the import graph acyclic."""

    certify_red_phase: Callable[..., Dict[str, Any]]
    certify_green_phase: Callable[..., Dict[str, Any]]
    certify_mutation_phase: Callable[..., Dict[str, Any]]
    certify_purple_phase: Callable[..., Dict[str, Any]]
    resolve_test_adapter: Callable[..., Any]


def _resolve_phase_callbacks(callbacks: Optional[SoloPhaseCallbacks] = None) -> SoloPhaseCallbacks:
    if callbacks is not None:
        return callbacks
    solo_mod = sys.modules.get("tools.orchestration.solo_runner") or importlib.import_module(
        "tools.orchestration.solo_runner"
    )
    return SoloPhaseCallbacks(
        certify_red_phase=solo_mod.certify_red_phase,
        certify_green_phase=solo_mod.certify_green_phase,
        certify_mutation_phase=solo_mod.certify_mutation_phase,
        certify_purple_phase=solo_mod.certify_purple_phase,
        resolve_test_adapter=solo_mod.resolve_test_adapter,
    )


def _aggregate_milestone_mutation_results(
    milestone_id: str,
    mut_reports: Dict[str, Any],
    required_threshold: float,
    mut_all_passed: bool,
    repo_root: str,
) -> Tuple[Dict[str, Any], AggregatedMutationReceiptDTO]:
    """Aggregates per-file mutation results into one HMAC-signed milestone receipt."""
    merged_details: Dict[str, Any] = {}
    total_gen_sum = 0
    killed_sum = 0
    survived_sum = 0
    targets_eval: List[str] = []

    for src_key, rep in mut_reports.items():
        total_gen_sum += int(rep.get("total_generated") if rep.get("total_generated") is not None else rep.get("total_mutants", 0))
        killed_sum += int(rep.get("killed") or 0)
        survived_sum += int(rep.get("survived") or 0)
        eval_list = rep.get("targets_evaluated")
        for te in (eval_list if eval_list else [src_key]):
            if te not in targets_eval:
                targets_eval.append(te)
        t_det = rep.get("target_details")
        if isinstance(t_det, dict):
            merged_details.update(t_det)

    denom = killed_sum + survived_sum
    if denom > 0:
        agg_score = round((killed_sum / denom) * 100.0, 1)
    else:
        scores = [float(r.get("mutation_score") or 0.0) for r in mut_reports.values()]
        agg_score = round(sum(scores) / len(scores), 1) if scores else 0.0

    agg_status = (
        "AST_CONTRACT_VERIFIED"
        if total_gen_sum == 0 and mut_all_passed
        else ("CERTIFIED_MUTATION" if mut_all_passed else "MUTATION_REJECTED")
    )
    payload: Dict[str, Any] = {
        "milestone_id": milestone_id,
        "status": agg_status,
        "passed": mut_all_passed,
        "mutation_score": agg_score,
        "required_threshold": required_threshold,
        "targets_evaluated": targets_eval,
        "total_generated": total_gen_sum,
        "total_mutants": total_gen_sum,
        "killed": killed_sum,
        "survived": survived_sum,
        "target_details": merged_details,
    }
    agg_hmac = compute_mutation_receipt_hmac(payload, repo_root=repo_root)
    payload["receipt_hmac"] = agg_hmac
    dto = AggregatedMutationReceiptDTO(
        milestone_id=milestone_id,
        status=agg_status,
        passed=mut_all_passed,
        mutation_score=agg_score,
        required_threshold=required_threshold,
        targets_evaluated=tuple(targets_eval),
        total_generated=total_gen_sum,
        killed=killed_sum,
        survived=survived_sum,
        receipt_hmac=agg_hmac,
    )
    return payload, dto


def _execute_milestone_mutation_phase(
    spec: MilestoneExecutionSpecDTO,
    repo_root: str,
    sandbox_mode: str,
    diff_only_mutation: bool,
    certify_mutation_fn: Any,
    node_result: Dict[str, Any],
    receipt_paths: List[str],
) -> None:
    """Runs diff-scoped mutation evaluation across milestone targets and writes an aggregated signed receipt."""
    mut_receipt = os.path.join(repo_root, "reports", "solo_receipts", f"{spec.node_id}_mutation.json")
    mut_reports: Dict[str, Any] = {}
    mut_all_passed = True
    for src_file in spec.target_source_files:
        abs_src = src_file if os.path.isabs(src_file) else os.path.join(repo_root, src_file)
        if not os.path.isfile(abs_src):
            continue
        m_res = certify_mutation_fn(
            target_file=src_file,
            test_cmd=spec.test_cmd,
            threshold=spec.mutation_threshold,
            diff_only=diff_only_mutation,
            mutation_scope="diff_only" if diff_only_mutation else "full",
            allow_full_fallback=True,
            repo_root=repo_root,
            receipt_path=mut_receipt,
            sandbox_mode=sandbox_mode,
        )
        if not m_res.get("passed", False) and m_res.get("total_generated", 0) == 0:
            m_res = dict(m_res)
            m_res["status"] = "AST_CONTRACT_VERIFIED"
            m_res["passed"] = True
        mut_reports[src_file] = m_res
        if not m_res.get("passed", False):
            mut_all_passed = False

    if not mut_reports:
        return
    aggregated_payload, agg_dto = _aggregate_milestone_mutation_results(
        milestone_id=spec.node_id,
        mut_reports=mut_reports,
        required_threshold=spec.mutation_threshold,
        mut_all_passed=mut_all_passed,
        repo_root=repo_root,
    )
    _write_json_atomic(mut_receipt, aggregated_payload)
    node_result["phases"]["mutation"] = {
        "passed": mut_all_passed,
        "targets": mut_reports,
        "aggregated_receipt": asdict(agg_dto),
        "receipt_file": mut_receipt,
    }
    if os.path.isfile(mut_receipt):
        receipt_paths.append(mut_receipt)
    if not mut_all_passed:
        node_result["passed"] = False


def _derive_plan_slug(plan_path: str) -> Optional[str]:
    """Derives an optional collision-safe slug from a named plan file (None for legacy implementation_plan.md)."""
    stem = os.path.splitext(os.path.basename(plan_path or ""))[0].strip()
    if not stem or stem.lower() == "implementation_plan":
        return None
    cleaned = re.sub(r"[^A-Za-z0-9_\-]", "_", stem)
    return cleaned or None


def _execute_milestone_test_phase(
    spec: MilestoneExecutionSpecDTO,
    repo_root: str,
    sandbox_mode: str,
    recertify_red: bool,
    strict_red: bool,
    node_result: Dict[str, Any],
    receipt_paths: List[str],
    resolve_test_adapter: Any,
    certify_red_phase: Any,
    certify_green_phase: Any,
    plan_slug: Optional[str] = None,
) -> None:
    """Executes milestone-scoped Red/Green verification (plan-slug-first with legacy fallback)."""
    slugged_red_path = (
        resolve_red_receipt_path(repo_root, milestone_id=spec.node_id, plan_slug=plan_slug)
        if plan_slug
        else None
    )
    legacy_red_path = resolve_red_receipt_path(repo_root, milestone_id=spec.node_id)
    if slugged_red_path and os.path.isfile(slugged_red_path):
        scoped_red_path = slugged_red_path
    elif os.path.isfile(legacy_red_path):
        scoped_red_path = legacy_red_path
    else:
        scoped_red_path = slugged_red_path or legacy_red_path

    if os.path.isfile(scoped_red_path):
        green_res = certify_green_phase(
            test_cmd=spec.test_cmd,
            receipt_path=scoped_red_path,
            cwd=repo_root,
            sandbox_mode=sandbox_mode,
            milestone_id=spec.node_id,
            allow_commit_progression=True,
        )
        node_result["phases"]["green"] = green_res
        receipt_paths.append(scoped_red_path)
        if not green_res.get("passed", False):
            node_result["passed"] = False
        return

    adapter = resolve_test_adapter(spec.test_cmd)
    rc, out = adapter.execute(spec.test_cmd, cwd=repo_root)
    if rc != 0:
        red_res = certify_red_phase(
            test_cmd=spec.test_cmd,
            receipt_path=scoped_red_path,
            cwd=repo_root,
            target_files=list(spec.target_source_files) or None,
            require_four_scenarios=spec.require_four_scenarios,
            milestone_id=spec.node_id,
            recertify_red=recertify_red,
        )
        node_result["phases"]["red"] = red_res
        if red_res.get("receipt_file"):
            receipt_paths.append(str(red_res["receipt_file"]))
        node_result["passed"] = False
        return

    if strict_red:
        node_result["phases"]["green"] = {
            "status": "MISSING_RED_RECEIPT",
            "passed": False,
            "test_cmd": spec.test_cmd,
            "exit_code": 0,
            "error": (
                f"Strict Red-First violation: Missing milestone Red receipt at '{scoped_red_path}'. "
                f"Certify Red phase via --red --milestone {spec.node_id} before --strict-red."
            ),
        }
        node_result["passed"] = False
        return

    node_result["phases"]["green"] = {
        "status": "CERTIFIED_GREEN",
        "passed": True,
        "test_cmd": spec.test_cmd,
        "exit_code": 0,
        "mode": "verified_replay",
        "output_tail": out[-300:] if len(out) > 300 else out,
    }


def _run_milestone_submit_review(
    spec: MilestoneExecutionSpecDTO,
    repo_root: str,
) -> Dict[str, Any]:
    """Runs SweQaAci.review_on_submit on existing write_set files before Green/Mutation submission."""
    root_path = Path(repo_root).resolve()
    changes: Dict[str, str] = {}
    decode_errors: List[str] = []
    allowed = [w.replace("\\", "/").lstrip("./") for w in spec.write_set if w.strip()]
    for rel in allowed:
        abs_p = root_path / rel
        if not abs_p.is_file():
            continue
        try:
            changes[rel] = abs_p.read_bytes().decode("utf-8")
        except (UnicodeDecodeError, OSError) as exc:
            decode_errors.append(f"{rel}: invalid UTF-8 or unreadable file ({exc})")
    receipt = SweQaAci(repo_root=str(root_path)).review_on_submit(changes, allowed_paths=allowed)
    blocking = list(receipt.blocking_reasons) + decode_errors
    return {
        "approved": bool(receipt.approved) and not decode_errors,
        "files_changed": list(receipt.files_changed),
        "syntax_valid": bool(receipt.syntax_valid),
        "clean_pom_valid": bool(receipt.clean_pom_valid),
        "blocking_reasons": blocking,
    }


def _flush_offload_dir(offload_dir: str) -> None:
    """Removes temporary milestone artifacts between sequential runs."""
    if not os.path.isdir(offload_dir):
        return
    try:
        for fn in os.listdir(offload_dir):
            fp = os.path.join(offload_dir, fn)
            if os.path.isfile(fp):
                os.remove(fp)
    except OSError:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass


@dataclass(frozen=True)
class VerifiedMilestoneEvidence:
    node_id: str
    plan_digest: str
    write_set_digest: str
    receipt_references: tuple[str, ...]


def _ancestor_specs(node_id: str, spec_by_id: Dict[str, MilestoneExecutionSpecDTO]) -> List[MilestoneExecutionSpecDTO]:
    visited: Set[str] = set()
    stack = list(spec_by_id[node_id].depends_on)
    while stack:
        dep_id = stack.pop()
        if dep_id not in visited:
            visited.add(dep_id)
            stack.extend(spec_by_id[dep_id].depends_on)
    return [spec for key, spec in spec_by_id.items() if key in visited]


def _windows_extended_path(spelling: str) -> str:
    if spelling.startswith("\\\\?\\"):
        return spelling
    if spelling.startswith("\\\\"):
        return "\\\\?\\UNC\\" + spelling.removeprefix("\\\\")
    return "\\\\?\\" + spelling


def _portable_spelling(spelling: str) -> str:
    if spelling.startswith("\\\\?\\UNC\\"):
        return "\\\\" + spelling.removeprefix("\\\\?\\UNC\\")
    return spelling.removeprefix("\\\\?\\")


def _portable_evidence_path(path: Path) -> Path:
    return Path(_portable_spelling(str(path.resolve())))


def _evidence_io_path(path: Path) -> Path:
    return Path(_windows_extended_path(str(path.absolute()))) if os.name == "nt" else path


def _fingerprint_paths(root: Path, paths: Iterable[str]) -> str:
    entries = []
    for raw_path in sorted(set(paths)):
        path = (root / raw_path).resolve()
        if not _portable_evidence_path(path).is_relative_to(_portable_evidence_path(root)):
            raise ValueError(f"Milestone evidence path escapes repository: {raw_path}")
        entries.append((raw_path, _sha256_file_if_exists(str(_evidence_io_path(path)))))
    return hashlib.sha256(json.dumps(entries).encode()).hexdigest()


def _resume_signature(payload: Dict[str, Any], key: bytes) -> str:
    return hmac.new(key, json.dumps(payload, sort_keys=True).encode(), hashlib.sha256).hexdigest()


def _resume_path(root: Path, plan_digest: str, node_id: str) -> Path:
    digest = hashlib.sha256(f"{plan_digest}:{node_id}".encode()).hexdigest()
    return _evidence_io_path(root / "reports" / "solo_receipts" / f"resume-{digest}.json")


def _resume_evidence(
    root: Path, plan_digest: str, spec: MilestoneExecutionSpecDTO, receipts: Optional[List[str]] = None,
) -> Optional[VerifiedMilestoneEvidence]:
    path = _resume_path(root, plan_digest, spec.node_id)
    if receipts is not None:
        references = tuple(sorted({_portable_evidence_path(Path(file)).relative_to(_portable_evidence_path(root)).as_posix() for file in receipts}))
        evidence = VerifiedMilestoneEvidence(
            spec.node_id, plan_digest, _fingerprint_paths(root, spec.write_set), references,
        )
        if not references:
            return None
        payload = {
            **asdict(evidence), "repo_root": str(root),
            "receipts_digest": _fingerprint_paths(root, references),
        }
        signature = _resume_signature(payload, _get_receipt_hmac_key(str(root)))
        _write_json_atomic(str(path), {"payload": payload, "hmac": signature})
        return evidence

    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
        payload = stored["payload"]
        key = get_receipt_hmac_key_readonly(str(root))
        if not key or not hmac.compare_digest(stored["hmac"], _resume_signature(payload, key)):
            return None
        evidence = VerifiedMilestoneEvidence(
            payload["node_id"], payload["plan_digest"], payload["write_set_digest"],
            tuple(payload["receipt_references"]),
        )
        if (
            payload["repo_root"] == str(root)
            and evidence.node_id == spec.node_id and evidence.plan_digest == plan_digest
            and evidence.write_set_digest == _fingerprint_paths(root, spec.write_set)
            and payload["receipts_digest"] == _fingerprint_paths(root, evidence.receipt_references)
        ):
            return evidence
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return None


def _extract_manual_spec_from_plan(plan_content: str) -> str:
    m = re.search(
        r"Spec\s+Source[^\n:]*:[\s*`]*([A-Za-z0-9_.\-/\\]+\.(?:md|feature))",
        plan_content or "",
        re.IGNORECASE,
    )
    return m.group(1).replace("\\", "/") if m else ""


def _execute_manual_milestone(
    spec: MilestoneExecutionSpecDTO,
    spec_path: str,
    repo_root: str,
    strict_red: bool,
    run_mutation: bool,
    node_result: Dict[str, Any],
    receipt_paths: List[str],
) -> None:
    """Executes one Manual QA milestone through Red provenance, Green linter+RTM, and Spec-Mutation."""
    from tools.manual.manual_pipeline_adapter import (
        audit_manual_delivery,
        run_spec_mutation_audit,
        verify_manual_green_phase,
    )

    tc_files = tuple(w for w in spec.write_set if w.lower().endswith(".md"))
    if strict_red:
        audit = audit_manual_delivery(
            repo_root=repo_root,
            plan_path=None,
            changed_files=tc_files,
            milestone_id=spec.node_id,
            strict_solo=True,
            spec_path=spec_path or None,
        )
        node_result["phases"]["manual_red_check"] = {
            "receipt_verified": audit.receipt_verified,
            "findings": list(audit.findings),
        }
        if not audit.receipt_verified:
            node_result["passed"] = False
            return

    green = verify_manual_green_phase(
        spec_path=spec_path,
        tc_files=tc_files,
        milestone_id=spec.node_id,
        repo_root=repo_root,
    )
    node_result["phases"]["green"] = {
        "passed": green.passed,
        "total_test_cases": green.total_test_cases,
        "uncovered_req_ids": list(green.uncovered_req_ids),
        "orphan_tc_ids": list(green.orphan_tc_ids),
        "linter_passed": green.linter_passed,
    }
    if not green.passed:
        node_result["passed"] = False
        return

    if run_mutation:
        mut = run_spec_mutation_audit(
            spec_path=spec_path,
            tc_files=tc_files,
            threshold=spec.mutation_threshold,
            repo_root=repo_root,
            milestone_id=spec.node_id,
        )
        node_result["phases"]["spec_mutation"] = {
            "passed": mut.passed,
            "kill_score": mut.kill_score,
            "threshold": mut.threshold,
            "survived_mutants": list(mut.survived_mutants),
            "receipt_hmac": mut.receipt_hmac,
        }
        mut_path = os.path.join(repo_root, "reports", "solo_receipts", f"{spec.node_id}_mutation.json")
        if os.path.isfile(mut_path):
            receipt_paths.append(mut_path)
        if not mut.passed:
            node_result["passed"] = False


def _resolve_plan_repair_defaults(repo_root: str) -> Tuple[int, str]:
    """Reads workflow_automation repair defaults from synapse.config.json safely."""
    cfg_path = os.path.join(repo_root, "synapse.config.json")
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as fh:
                wf = json.load(fh).get("workflow_automation", {})
            if isinstance(wf, dict):
                rounds = max(0, min(2, int(wf.get("default_max_repair_rounds", 0) or 0)))
                cmd = str(wf.get("repair_runner_cmd", "") or "").strip()
                return rounds, cmd
        except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
            import logging

            logging.getLogger(__name__).debug("Invalid synapse.config.json workflow_automation: %s", exc)
    return 0, ""


def _make_plan_repair_callback(repair_cmd: str, repo_root: str) -> Optional[Callable[[int, Dict[str, Any]], bool]]:
    """Executes shell-free CLI repair hook per /review -> /solo repair round."""
    argv = split_cmd_portable(repair_cmd.strip()) if repair_cmd else []
    if not argv:
        return None

    def _cb(round_idx: int, review_payload: Dict[str, Any]) -> bool:
        env = dict(os.environ)
        env["SYNAPSE_REPAIR_ROUND"] = str(round_idx)
        env["SYNAPSE_REVIEW_VERDICT"] = str(review_payload.get("verdict", ""))
        env["SYNAPSE_REVIEW_FINDINGS_COUNT"] = str(review_payload.get("findings_count", 0))
        proc = subprocess.run(argv, cwd=repo_root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
        return proc.returncode == 0

    return _cb


def _reverify_repair_write_set_tests(
    specs: Sequence[MilestoneExecutionSpecDTO],
    repo_root: str,
    resolve_test_adapter: Optional[Any] = None,
) -> Tuple[bool, List[Dict[str, Any]]]:
    """Re-runs milestone test commands after a repair callback before re-reviewing."""
    failures: List[Dict[str, Any]] = []
    for spec in specs:
        if not spec.test_cmd:
            continue
        adapter = resolve_test_adapter(spec.test_cmd) if resolve_test_adapter is not None else None
        if adapter is not None:
            rc, out = adapter.execute(spec.test_cmd, cwd=repo_root)
        else:
            argv = split_cmd_portable(spec.test_cmd)
            proc = subprocess.run(argv, cwd=repo_root, capture_output=True, text=True, check=False, timeout=120)
            rc = proc.returncode
            out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        if rc != 0:
            failures.append({"node_id": spec.node_id, "test_cmd": spec.test_cmd, "exit_code": rc, "output_tail": out[-400:]})
    return len(failures) == 0, failures


def _run_bounded_review_repair_loop(
    *,
    evaluate_review_fn: Any,
    repo_root: str,
    plan_path: str,
    milestone_id: Optional[str],
    strict_red: bool,
    resolved_log: str,
    max_repair_rounds: int,
    repair_callback: Optional[Any],
    initial_exit: int,
    initial_payload: Dict[str, Any],
    receipt_paths: List[str],
    specs: Sequence[MilestoneExecutionSpecDTO] = (),
    resolve_test_adapter: Optional[Any] = None,
) -> Tuple[int, Dict[str, Any], Dict[str, Any]]:
    """Runs up to min(max_repair_rounds, 2) bounded /review -> repair rounds with write-set re-verification."""
    from tools.context.history_processor_pipeline import TrajectoryChooser
    from tools.core.circuit_breaker import LocatorRetryCircuitBreaker

    effective_max = min(max(1, int(max_repair_rounds)), 2)
    rev_exit = initial_exit
    rev_payload = initial_payload
    repair_attempts: List[Dict[str, Any]] = []
    hook_invocations = 0
    re_reviews_completed = 0
    needs_repair = rev_exit != 0 or not rev_payload.get("passed", False)
    breaker_state = os.path.join(repo_root, "reports", "solo_receipts", "repair_breaker_state.json")
    breaker = LocatorRetryCircuitBreaker(max_failures=2, state_file=breaker_state)

    if not needs_repair:
        return (
            rev_exit,
            rev_payload,
            {
                "enabled": True,
                "status": "NOT_NEEDED",
                "max_rounds": effective_max,
                "hook_invocations": 0,
                "re_reviews_completed": 0,
                "rounds_executed": 0,
                "chosen_round_index": 0,
                "final_verdict": str(rev_payload.get("verdict") or "APPROVED"),
                "passed": True,
                "attempts": [],
            },
        )

    if repair_callback is None:
        return (
            rev_exit,
            rev_payload,
            {
                "enabled": False,
                "status": "REPAIR_RUNNER_MISSING",
                "max_rounds": effective_max,
                "hook_invocations": 0,
                "re_reviews_completed": 0,
                "rounds_executed": 0,
                "chosen_round_index": 0,
                "final_verdict": str(rev_payload.get("verdict") or "CHANGES_REQUESTED"),
                "passed": False,
                "attempts": [],
                "error": "No repair runner configured (repair_callback/repair_cmd missing).",
            },
        )

    status = "REPAIR_EXHAUSTED"
    error_detail = ""
    for round_idx in range(1, effective_max + 1):
        guard = breaker.evaluate_retry_guard("review_repair")
        if guard.get("tripped"):
            status = "REPAIR_BREAKER_OPEN"
            error_detail = str(guard.get("reason") or "Repair circuit breaker open.")
            break

        hook_invocations += 1
        try:
            hook_ok = bool(repair_callback(round_idx, rev_payload))
        except subprocess.TimeoutExpired as exc:
            status = "REPAIR_TIMEOUT"
            error_detail = f"Repair runner timed out: {exc}"
            breaker.record_failure("review_repair", error_message=error_detail)
            rev_exit = 1
            rev_payload = dict(rev_payload, passed=False, verdict="CHANGES_REQUESTED", repair_error=error_detail)
            break
        except OSError as exc:
            status = "REPAIR_COMMAND_FAILED"
            error_detail = f"Repair runner OS error: {exc}"
            breaker.record_failure("review_repair", error_message=error_detail)
            rev_exit = 1
            rev_payload = dict(rev_payload, passed=False, verdict="CHANGES_REQUESTED", repair_error=error_detail)
            break

        if not hook_ok:
            status = "REPAIR_COMMAND_FAILED"
            error_detail = f"Repair runner returned failure on round {round_idx}."
            breaker.record_failure("review_repair", error_message=error_detail)
            break

        if specs:
            reverify_ok, test_failures = _reverify_repair_write_set_tests(
                specs, repo_root=repo_root, resolve_test_adapter=resolve_test_adapter
            )
            if not reverify_ok:
                status = "REPAIR_TEST_REVERIFY_FAILED"
                error_detail = f"Milestone tests failed after repair round {round_idx}: {test_failures}"
                breaker.record_failure("review_repair", error_message=error_detail)
                rev_exit = 1
                rev_payload = dict(
                    rev_payload,
                    passed=False,
                    verdict="CHANGES_REQUESTED",
                    repair_test_failures=test_failures,
                )
                break

        rev_exit, rev_payload, _, _ = evaluate_review_fn(
            repo_dir=repo_root,
            target="uncommitted",
            plan_path=plan_path,
            milestone_id=milestone_id,
            strict=False,
            strict_solo=strict_red,
            decision_log_path=resolved_log,
        )
        re_reviews_completed += 1
        rev_rcpt = rev_payload.get("receipt_path")
        if isinstance(rev_rcpt, str) and os.path.isfile(rev_rcpt):
            receipt_paths.append(rev_rcpt)
        findings_cnt = int(rev_payload.get("findings_count", 0) or 0)
        verdict_str = str(rev_payload.get("verdict") or "CHANGES_REQUESTED")
        passed_now = bool(rev_exit == 0 and rev_payload.get("passed", False))
        cal_agg = (rev_payload.get("calibrated_review") or {}).get("aggregate_score")
        base_score = float(cal_agg) if isinstance(cal_agg, (int, float)) else 5.0
        repair_attempts.append(
            {
                "round_index": round_idx,
                "screening_score": max(0.0, 10.0 - float(findings_cnt)),
                "verification_score": base_score + (10.0 if passed_now else 0.0) - float(findings_cnt),
                "review_verdict": verdict_str,
                "findings_count": findings_cnt,
            }
        )
        if passed_now:
            breaker.record_success("review_repair")
            status = "REPAIRED"
            break
        breaker.record_failure("review_repair", error_message=f"Review still blocked ({verdict_str})")

    if not repair_attempts:
        out_rcpt: Dict[str, Any] = {
            "enabled": True,
            "status": status,
            "max_rounds": effective_max,
            "hook_invocations": hook_invocations,
            "re_reviews_completed": re_reviews_completed,
            "rounds_executed": 0,
            "chosen_round_index": 0,
            "final_verdict": str(rev_payload.get("verdict") or "UNKNOWN"),
            "passed": False,
            "attempts": [],
        }
        if error_detail:
            out_rcpt["error"] = error_detail
        return rev_exit, rev_payload, out_rcpt

    choice = TrajectoryChooser().choose(
        [a["screening_score"] for a in repair_attempts],
        [a["verification_score"] for a in repair_attempts],
        top_k=min(3, len(repair_attempts)),
    )
    chosen_attempt = repair_attempts[choice.chosen_index]
    receipt = {
        "enabled": True,
        "status": status,
        "max_rounds": effective_max,
        "hook_invocations": hook_invocations,
        "re_reviews_completed": re_reviews_completed,
        "rounds_executed": len(repair_attempts),
        "chosen_round_index": chosen_attempt["round_index"],
        "final_verdict": str(rev_payload.get("verdict") or chosen_attempt["review_verdict"]),
        "passed": bool(rev_exit == 0 and rev_payload.get("passed", False)),
        "attempts": repair_attempts,
    }
    if error_detail:
        receipt["error"] = error_detail
    return rev_exit, rev_payload, receipt


def _record_newly_owned_paths(
    owned_paths: Set[str],
    workspace_baseline: Optional[WorkspaceBaseline],
    write_set: Sequence[str],
) -> None:
    """Records newly created milestone write_set paths absent from initial workspace baseline."""
    if workspace_baseline is None:
        return
    for ws_item in write_set:
        norm_ws = _norm_rel_path(ws_item)
        if norm_ws and norm_ws not in workspace_baseline.entries:
            owned_paths.add(norm_ws)


def _strict_plan_policy(root: Any, spec: Any, plan_digest: Any) -> Any:
    from tools.orchestration.solo_contracts import certificate_policy_path, read_certificate_policy

    path = certificate_policy_path(root, spec.node_id)
    if not path:
        return None
    policy = read_certificate_policy(path,root)
    if policy.get("plan_digest") != plan_digest or policy["targets"] != sorted(spec.target_source_files):
        raise ValueError(f"Certificate policy does not match plan or target set for {spec.node_id}")
    return policy


def _can_resume_certificate(root: Any, resume_digest: Any, spec: Any, policies: Any, slug: Any) -> Any:
    evidence = _resume_evidence(root, resume_digest, spec)
    if evidence is None or spec.node_id not in policies:
        return evidence
    from tools.orchestration.plan_review_auditor import certificate_archive_dir, reconcile_certificate_chain, validate_ship_review_receipt_payload

    policy = policies[spec.node_id]
    try:
        receipt = json.loads((certificate_archive_dir(root,spec.node_id,policy)/"review.json").read_bytes())
        ok, _ = validate_ship_review_receipt_payload(receipt,repo_root=str(root))
        current = reconcile_certificate_chain(str(root),spec.node_id,slug)
        if ok and current["passed"] and receipt["solo_provenance"]["certificate_chain"] == current:
            return evidence
    except (OSError, KeyError, TypeError, ValueError):
        return None
    return None


def _rag_bindings(
    root: str, text: str, specs: Sequence[MilestoneExecutionSpecDTO], seed: str,
    task: str, references: tuple[str, ...],
) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """Bind only the current node and its prerequisites to the selected fixture snapshot."""
    from tools.ai.solo_rag_checks import select_rag

    contexts: dict[str, dict[str, Any]] = {}
    digests: dict[str, str] = {}
    goals: dict[str, str] = {}
    for block in re.split(r"(?im)^#{2,3}\s+(?:Milestone\s*\d+|Node\s+\w+)", text)[1:]:
        node = re.search(r"Node\s*ID[\s*:\x60]*([\w-]+)", block, re.I)
        goal = re.search(r"(?im)^-\s*\*\*Goal:\*\*\s*([^\n.]+)", block)
        if node and goal and re.match(r"(?i)(check|audit|verify|test|evaluate|validate|kiem|ki\u1ec3m)\b", goal[1]):
            goals[node[1]] = goal[1]
    for spec in specs:
        key = spec.node_id
        prompt = " ".join((spec.title, goals.get(key, ""), task)).strip()
        selection = select_rag(root, prompt, spec.write_set, references)
        parts = [digests[d] for d in spec.depends_on if digests[d] != seed]
        if selection is not None:
            _, inputs = selection
            contexts[key] = dict(task_context=prompt, rag_inputs=inputs.paths, rag_targets=spec.write_set)
            parts.append(inputs.digest)
        digests[key] = hashlib.sha256(json.dumps([seed, key, parts]).encode()).hexdigest() if parts else seed
    return contexts, digests


def _certify_plan_node(root: Any, plan: Any, slug: Any, spec: Any, policy: Any, callbacks: Any, sandbox_mode: Any, diff_only: Any, strict: Any,
                       do_mutation: Any, do_purple: Any, do_review: Any, log: Any, result: Any, receipts: Any, **rag_options: Any) -> None:
    from tools.orchestration.plan_review_auditor import certificate_archive_dir
    from tools.orchestration.senior_code_review import evaluate_review
    from tools.core.file_lock import FileLock

    archive = certificate_archive_dir(root,spec.node_id,policy)
    phases = result["phases"]
    args = {"milestone_id":spec.node_id,"plan_slug":slug}
    red_path = archive / "red.json"
    if not red_path.is_file() and not strict:
        rc, _ = callbacks.resolve_test_adapter(spec.test_cmd).execute(spec.test_cmd,cwd=root)
        result["passed"] = rc == 0
        phases["replay"] = {"status":"VERIFIED_REPLAY" if rc == 0 else "FAILED_REPLAY","exit_code":rc}
        return
    if not red_path.is_file():
        red = callbacks.certify_red_phase(test_cmd=spec.test_cmd,cwd=root,require_four_scenarios=True,
                                          target_files=list(spec.target_source_files),**args)
        phases["red"] = red
        result["passed"] = False
        return
    receipts.append(str(red_path))
    green = callbacks.certify_green_phase(test_cmd=spec.test_cmd,cwd=root,sandbox_mode=sandbox_mode,**args)
    phases["green"] = green
    if green["passed"] and do_mutation:
        phases["mutation"] = callbacks.certify_mutation_phase(target_files=list(spec.target_source_files),
            test_cmd=spec.test_cmd,repo_root=root,sandbox_mode=sandbox_mode,diff_only=diff_only,
            threshold=spec.mutation_threshold,allow_full_fallback=False,**args)
    if all(item["passed"] for item in phases.values() if "passed" in item) and do_purple and do_mutation:
        phases["purple"] = callbacks.certify_purple_phase(repo_root=root,target_files=list(spec.target_source_files),**args, **rag_options)
    result["passed"] = all(item["passed"] for item in phases.values() if "passed" in item)
    for name in ("green","mutation","purple"):
        if phases.get(name,{}).get("receipt_file"):
            receipts.append(phases[name]["receipt_file"])
    if not result["passed"] or not (strict and do_mutation and do_purple and do_review):
        return
    append_decision_row(log,DecisionRowDTO(datetime.now(timezone.utc).isoformat(),spec.node_id,
        "Verified phase witnesses","Evaluate the same candidate against the plan",str(archive/"purple.json"),"PASS"))
    destination = archive / "review.json"
    with FileLock(str(destination)):
        previous = json.loads(destination.read_bytes()) if destination.is_file() else None
        rc, reviewed, _, _ = evaluate_review(repo_dir=root,plan_path=plan,milestone_id=spec.node_id,
            strict_solo=True,decision_log_path=log,write_receipt=previous is None,receipt_out=str(destination))
        approved = rc == 0 and reviewed["verdict"] == "APPROVED"
        if previous is not None:
            approved = approved and previous["solo_provenance"]["certificate_chain"] == reviewed.get("certificate_chain")
    phases["review"] = {"passed":approved,"verdict":reviewed["verdict"],"receipt_file":str(destination)}
    result["passed"] = approved
    if approved:
        receipts.append(str(destination))


def execute_plan_via_solo(
    plan_path: str,
    repo_root: str = _REPO_ROOT,
    milestone_filter: Optional[str] = None,
    decision_log_path: str = "decisions.tsv",
    sandbox_mode: str = "worktree",
    enforce_scope_guard: bool = True,
    run_mutation: bool = True,
    run_purple: bool = True,
    recertify_red: bool = False,
    strict_red: bool = False,
    diff_only_mutation: bool = True,
    phase_callbacks: Optional[SoloPhaseCallbacks] = None,
    auto_review: bool = True,
    max_repair_rounds: Optional[int] = None,
    repair_callback: Optional[Any] = None,
    repair_cmd: Optional[str] = None,
    profile: str = "auto",
    workspace_baseline: Optional[WorkspaceBaseline] = None,
    session_owned_paths: Optional[Iterable[str]] = None,
    *,
    task_context: str = "",
    rag_inputs: tuple[str, ...] = (),
) -> PlanExecutionSummaryDTO:
    """Executes compiled plan milestones sequentially through Red/Green/Mutation/Purple/ScopeGuard/DecisionLog and auto-/review."""
    from tools.manual.manual_pipeline_adapter import detect_plan_profile

    resolved_plan_path = _resolve_plan_file_path(plan_path, repo_root)
    plan_text = ""
    if os.path.isfile(resolved_plan_path):
        with open(resolved_plan_path, "r", encoding="utf-8", errors="replace") as pfh:
            plan_text = pfh.read()
    effective_profile = detect_plan_profile(plan_text, explicit_profile=profile)
    manual_spec_path = _extract_manual_spec_from_plan(plan_text) if effective_profile == "manual" else ""

    resolved_cb = _resolve_phase_callbacks(phase_callbacks)
    certify_red_phase = resolved_cb.certify_red_phase
    certify_green_phase = resolved_cb.certify_green_phase
    certify_mutation_phase = resolved_cb.certify_mutation_phase
    certify_purple_phase = resolved_cb.certify_purple_phase
    resolve_test_adapter = resolved_cb.resolve_test_adapter

    all_specs = compile_plan_to_solo_specs(plan_path, repo_root=repo_root, profile=effective_profile)
    spec_by_id = {s.node_id: s for s in all_specs}
    specs = all_specs
    resume_root = Path(repo_root).resolve()
    resume_digest = hashlib.sha256(json.dumps([
        plan_text, effective_profile, run_mutation, run_purple, diff_only_mutation,
    ]).encode()).hexdigest()
    derived_plan_slug = _derive_plan_slug(plan_path)
    plan_digest = hashlib.sha256(Path(resolved_plan_path).read_bytes()).hexdigest()
    policies = {}
    if effective_profile != "manual":
        for item in all_specs:
            declaration = _strict_plan_policy(repo_root, item, plan_digest)
            if declaration:
                policies[item.node_id] = declaration
    if policies and len(policies) != len(all_specs):
        raise ValueError("Incomplete set of certificate policies for this plan")
    complete_profile = bool(strict_red and auto_review and run_mutation and run_purple)
    if policies:
        bindings = [(node, p["run_id"],p["attempt"]) for node,p in sorted(policies.items())]
        resume_digest = hashlib.sha256(json.dumps([resume_digest,bindings,complete_profile]).encode()).hexdigest()
    rag_contexts: dict[str, dict[str, Any]] = {}
    digests = {spec.node_id: resume_digest for spec in all_specs}
    if effective_profile != "manual":
        rag_contexts, digests = _rag_bindings(repo_root, plan_text, all_specs, resume_digest, task_context, rag_inputs)
    completed_write_set: Set[str] = set()
    if milestone_filter and milestone_filter.strip():
        filt = milestone_filter.strip()
        specs = [s for s in all_specs if s.node_id == filt]
        if not specs:
            raise ValueError(f"Milestone '{filt}' not found in plan '{plan_path}'.")
        for ancestor in _ancestor_specs(filt, spec_by_id):
            if strict_red and _can_resume_certificate(resume_root, digests[ancestor.node_id], ancestor, policies, derived_plan_slug) is None:
                raise ValueError(f"Cannot resume {filt}: prerequisite {ancestor.node_id} lacks current verification.")
            completed_write_set.update(ancestor.write_set)

    resolved_log = (
        decision_log_path
        if os.path.isabs(decision_log_path)
        else os.path.join(repo_root, decision_log_path)
    )
    offload_dir = os.path.join(repo_root, "scratch", "offload")

    milestones_passed = 0
    halted_at: Optional[str] = None
    receipt_paths: List[str] = []
    milestone_results: List[Dict[str, Any]] = []
    owned_paths: Set[str] = {
        _norm_rel_path(p)
        for p in (session_owned_paths or [])
        if isinstance(p, str) and p.strip()
    }
    observation_turns: List[HistoryTurn] = [
        {"role": "system", "content": f"Plan DAG solo execution: {plan_path}"}
    ]

    for spec in specs:
        node_digest = digests[spec.node_id]
        rag_options = rag_contexts.get(spec.node_id, {})
        recovered = _can_resume_certificate(resume_root, node_digest, spec, policies, derived_plan_slug) if strict_red and not recertify_red else None
        first_receipt = len(receipt_paths)
        node_result: Dict[str, Any] = {
            "node_id": spec.node_id,
            "title": spec.title,
            "write_set": list(spec.write_set),
            "test_cmd": spec.test_cmd,
            "phases": {},
            "passed": True,
        }
        dag_node = DAGNode(
            node_id=spec.node_id,
            title=spec.title,
            depends_on=list(spec.depends_on),
            write_set=list(spec.write_set),
            rollback_hook=spec.rollback_hook or None,
            pass_gate=spec.pass_gate or None,
        )
        dag_exec = SelfHealingDAGExecutor(
            nodes={spec.node_id: dag_node},
            repo_root=repo_root,
            workspace_baseline=workspace_baseline,
            session_owned_paths=owned_paths,
        )

        # 1. Scope Guard Pre-Check (cumulative across completed milestones so M2+ never destroy M1 edits)
        if enforce_scope_guard and spec.write_set:
            scope_ok, unauthorized = dag_exec.check_scope_guard_violation(
                dag_node,
                allowed_extra_files=completed_write_set,
            )
            node_result["phases"]["scope_guard"] = {
                "passed": scope_ok,
                "unauthorized": list(unauthorized),
            }
            if not scope_ok:
                rollback_ws = dag_exec.safe_rollback(dag_node, run_compensating_tx=True)
                rollback_unauth = _rollback_unauthorized_files(
                    unauthorized,
                    repo_root,
                    workspace_baseline=workspace_baseline,
                    session_owned_paths=owned_paths,
                )
                node_result["phases"]["rollback"] = {
                    "write_set_rollback": rollback_ws,
                    "unauthorized_rollback": rollback_unauth,
                }
                node_result["passed"] = False
                halted_at = spec.node_id
                milestone_results.append(node_result)
                append_decision_row(
                    resolved_log,
                    DecisionRowDTO(
                        ts=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        phase=spec.node_id,
                        decision=f"Halted {spec.node_id} on Scope Guard violation",
                        why=f"Unauthorized edits outside write_set: {unauthorized}",
                        evidence=f"{plan_path}:{spec.node_id}",
                        result="FAIL_SCOPE_GUARD",
                    ),
                )
                break

        if recovered is not None:
            milestone_results.append({
                "node_id": spec.node_id, "title": spec.title, "write_set": list(spec.write_set),
                "test_cmd": spec.test_cmd, "passed": True,
                "phases": {"resume": {"status": "RESUMED_VERIFIED"}},
            })
            receipt_paths.extend(str(resume_root / file) for file in recovered.receipt_references)
            completed_write_set.update(spec.write_set)
            milestones_passed += 1
            continue

        # 2. Milestone-Scoped Red / Green / Mutation / Purple Verification
        if rag_options and not run_purple:
            from tools.ai.solo_rag_checks import select_rag

            selection = select_rag(repo_root, rag_options["task_context"], spec.write_set, rag_options["rag_inputs"])
            node_result["phases"]["rag"] = {"passed": False, "status": "purple_required",
                                             "missing": list(selection[1].missing) if selection else []}
            node_result["passed"] = False
            milestone_results.append(node_result)
            halted_at = spec.node_id
            append_decision_row(resolved_log, DecisionRowDTO(
                ts=datetime.now(timezone.utc).isoformat(), phase=spec.node_id,
                decision="Blocked required RAG verification", why="Purple checks are disabled",
                evidence=plan_path, result="FAIL",
            ))
            break
        if spec.node_id in policies:
            if spec.write_set:
                submit = _run_milestone_submit_review(spec, repo_root)
                node_result["phases"]["submit_review"] = submit
                node_result["passed"] = submit["approved"]
            if node_result["passed"]:
                _certify_plan_node(repo_root, resolved_plan_path, derived_plan_slug, spec, policies[spec.node_id],
                    resolved_cb,sandbox_mode,diff_only_mutation,strict_red,run_mutation,run_purple,auto_review,
                    resolved_log,node_result,receipt_paths,**rag_options)
        elif effective_profile == "manual":
            _execute_manual_milestone(
                spec=spec,
                spec_path=manual_spec_path,
                repo_root=repo_root,
                strict_red=strict_red,
                run_mutation=run_mutation,
                node_result=node_result,
                receipt_paths=receipt_paths,
            )
        else:
            # 1b. Pre-Submit ACI Syntax, UTF-8 No BOM & Clean-POM Gate on milestone write_set
            if spec.write_set:
                submit_res = _run_milestone_submit_review(spec, repo_root)
                node_result["phases"]["submit_review"] = submit_res
                node_result["passed"] = bool(submit_res["approved"])

            if node_result["passed"] and spec.test_cmd:
                _execute_milestone_test_phase(
                    spec=spec,
                    repo_root=repo_root,
                    sandbox_mode=sandbox_mode,
                    recertify_red=recertify_red,
                    strict_red=strict_red,
                    node_result=node_result,
                    receipt_paths=receipt_paths,
                    resolve_test_adapter=resolve_test_adapter,
                    certify_red_phase=certify_red_phase,
                    certify_green_phase=certify_green_phase,
                    plan_slug=derived_plan_slug,
                )

            # 3. Live Dynamic Mutation Sentinel (diff-scoped by default with full fallback & AST_CONTRACT_VERIFIED waiver)
            if node_result["passed"] and run_mutation and spec.target_source_files and spec.test_cmd:
                _execute_milestone_mutation_phase(
                    spec=spec,
                    repo_root=repo_root,
                    sandbox_mode=sandbox_mode,
                    diff_only_mutation=diff_only_mutation,
                    certify_mutation_fn=certify_mutation_phase,
                    node_result=node_result,
                    receipt_paths=receipt_paths,
                )

            # 4. Purple Phase Audit (Tech Lead + Neuro-Symbolic + Call-Graph across ALL milestone target source files)
            if node_result["passed"] and run_purple:
                purple_receipt = os.path.join(repo_root, "reports", "solo_receipts", f"{spec.node_id}_purple.json")
                primary_target = spec.target_source_files[0] if spec.target_source_files else ""
                p_res = certify_purple_phase(
                    target="uncommitted",
                    target_file=primary_target,
                    target_files=list(spec.target_source_files) or None,
                    receipt_path=purple_receipt,
                    repo_root=repo_root,
                    **rag_options,
                )
                must_fix = [
                    f for f in p_res.get("findings", [])
                    if isinstance(f, dict) and f.get("severity") == "Must fix"
                ]
                purple_ok = bool(p_res.get("passed", False)) or len(must_fix) == 0
                node_result["phases"]["purple"] = p_res
                receipt_paths.extend(path for path in (purple_receipt,) if os.path.isfile(path))
                node_result["passed"] = purple_ok

        if rag_options:
            purple = node_result["phases"].get("purple", {})
            rag = purple.get("rag") or purple.get("domain_tool_evidence", {}).get("rag", {})
            if not rag.get("passed"):
                node_result["passed"] = False
        # 5. Append Decision Log Audit Trail Row
        status_label = "PASS" if node_result["passed"] else "FAIL"
        append_decision_row(
            resolved_log,
            DecisionRowDTO(
                ts=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                phase=spec.node_id,
                decision=f"Executed {spec.title} via /solo plan bridge",
                why=f"Sequential DAG milestone verification ({', '.join(spec.write_set) or 'no write_set'})",
                evidence=f"{spec.test_cmd or plan_path}",
                result=status_label,
            ),
        )

        milestone_results.append(node_result)
        obs_summary = (
            f"Milestone {spec.node_id} ({status_label}): phases={sorted(node_result['phases'].keys())}"
        )
        green_err = node_result["phases"].get("green", {}).get("failure_excerpt") or ""
        submit_errs = node_result["phases"].get("submit_review", {}).get("blocking_reasons") or []
        if submit_errs:
            obs_summary += "\n" + "\n".join(str(err) for err in submit_errs)
        if green_err:
            obs_summary += "\n" + str(green_err)
        observation_turns.append({"role": "tool", "content": obs_summary})
        if node_result["passed"]:
            if strict_red and (not policies or complete_profile):
                _resume_evidence(resume_root, node_digest, spec, receipt_paths[first_receipt:])
            milestones_passed += 1
            completed_write_set.update(spec.write_set)
            _record_newly_owned_paths(owned_paths, workspace_baseline, spec.write_set)
        else:
            halted_at = spec.node_id
            break

        # O(1) State-Flushing Memory Hygiene between milestones
        _flush_offload_dir(offload_dir)
        gc.collect()

    _, comp_dto = SweQaAci(repo_root=repo_root).compress_history(observation_turns, keep_last=2)
    history_compression = asdict(comp_dto)
    history_compression["active_error_preserved"] = True

    overall_passed = halted_at is None and milestones_passed == len(specs)
    review_result: Optional[Dict[str, Any]] = None
    repair_receipt: Optional[Dict[str, Any]] = None
    if policies and overall_passed and complete_profile:
        from tools.orchestration.plan_review_auditor import certificate_archive_dir

        last = specs[-1].node_id
        path = certificate_archive_dir(repo_root,last,policies[last]) / "review.json"
        review_result = json.loads(path.read_bytes())
        _write_json_atomic(os.path.join(repo_root,"reports","code_review_receipt.json"),review_result)
    if not policies and overall_passed and auto_review:
        from tools.orchestration.senior_code_review import evaluate_review

        scoped_milestone = milestone_filter.strip() if milestone_filter and milestone_filter.strip() else None
        rev_exit, rev_payload, _, _ = evaluate_review(
            repo_dir=repo_root,
            target="uncommitted",
            plan_path=plan_path,
            milestone_id=scoped_milestone,
            strict=False,
            strict_solo=strict_red,
            decision_log_path=resolved_log,
        )
        rev_rcpt = rev_payload.get("receipt_path")
        if isinstance(rev_rcpt, str) and os.path.isfile(rev_rcpt):
            receipt_paths.append(rev_rcpt)

        cfg_rounds, cfg_cmd = _resolve_plan_repair_defaults(repo_root)
        eff_max_rounds = max(0, int(max_repair_rounds)) if max_repair_rounds is not None else cfg_rounds
        eff_cmd = (repair_cmd or "").strip() or cfg_cmd
        eff_cb = repair_callback or (_make_plan_repair_callback(eff_cmd, repo_root) if eff_cmd else None)
        if eff_max_rounds > 0:
            rev_exit, rev_payload, repair_receipt = _run_bounded_review_repair_loop(
                evaluate_review_fn=evaluate_review,
                repo_root=repo_root,
                plan_path=plan_path,
                milestone_id=scoped_milestone,
                strict_red=strict_red,
                resolved_log=resolved_log,
                max_repair_rounds=eff_max_rounds,
                repair_callback=eff_cb,
                initial_exit=rev_exit,
                initial_payload=rev_payload,
                receipt_paths=receipt_paths,
                specs=specs,
                resolve_test_adapter=resolve_test_adapter,
            )
        review_result = rev_payload

        if rev_exit != 0 or not rev_payload.get("passed", False):
            overall_passed = False
            halted_at = "REVIEW"
            append_decision_row(
                resolved_log,
                DecisionRowDTO(
                    ts=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    phase="REVIEW",
                    decision=f"Auto /review blocked {plan_path} ({rev_payload.get('verdict')})",
                    why=f"Post-solo Plan-vs-Solo reconciliation found {rev_payload.get('findings_count', 0)} finding(s)",
                    evidence=str(rev_payload.get("receipt_path") or rev_rcpt or plan_path),
                    result="FAIL_AUTO_REVIEW",
                ),
            )

    if overall_passed and rag_contexts:
        _, latest = _rag_bindings(repo_root, plan_text, all_specs, resume_digest, task_context, rag_inputs)
        if any(latest[s.node_id] != digests[s.node_id] for s in specs):
            overall_passed = False
            halted_at = "RAG_INPUTS_CHANGED"
    if policies and not complete_profile:
        partial = {"status":"PARTIAL","passed":overall_passed,"plan_digest":plan_digest,
                   "milestones":milestone_results,"run_options":{"strict_red":strict_red,"auto_review":auto_review}}
        name = hashlib.sha256(json.dumps([resume_digest,milestone_filter,strict_red,auto_review]).encode()).hexdigest()
        _write_json_atomic(str(resume_root/"reports"/"solo_receipts"/"partial"/(name+".json")), partial)
    return PlanExecutionSummaryDTO(
        plan_path=plan_path,
        passed=overall_passed,
        milestones_total=len(specs),
        milestones_passed=milestones_passed,
        halted_at_node=halted_at,
        decision_log_path=resolved_log,
        receipt_paths=tuple(dict.fromkeys(receipt_paths)),
        milestone_results=tuple(milestone_results),
        review_result=review_result,
        history_compression=history_compression,
        repair_receipt=repair_receipt,
        closure_status=("FAILED" if not overall_passed else "CERTIFIED" if policies and complete_profile
                        else "LEGACY_VERIFIED" if complete_profile else "PARTIAL"),
    )
