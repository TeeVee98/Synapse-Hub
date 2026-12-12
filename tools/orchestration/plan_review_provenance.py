#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/plan_review_provenance.py — Solo Provenance & Beyond-the-Diff Caller Compatibility
------------------------------------------------------------------------------------------------------
Extracted from tools/orchestration/plan_review_auditor.py behind a 100% backward-compatible facade.
Preserves strict architectural layering (never imports solo_runner or plan_review_auditor).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
import glob
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.context.call_graph_indexer import get_or_build_call_graph
from tools.core.decision_log import audit_decision_log
from tools.orchestration.plan_reconciliation_core import (
    _extract_func_params,
    _is_test_file,
    _make_finding,
    _norm_rel,
    _safe_relpath,
)
from tools.orchestration.solo_contracts import (
    _verify_red_receipt_hmac,
    get_receipt_hmac_key_readonly,
    verify_mutation_receipt_hmac,
)
from tools.reasoning.neuro_symbolic_solver import DependencyCycleSolver

MAX_CALLER_FILES = 50
HIGH_FAN_IN_THRESHOLD = 15


@dataclass(frozen=True)
class SoloProvenanceAuditDTO:
    solo_detected: bool
    milestones_checked: Tuple[str, ...]
    valid_red_receipts: Tuple[str, ...]
    tampered_or_invalid_receipts: Tuple[str, ...]
    post_red_tampered_tests: Tuple[str, ...]
    mutation_scores: Dict[str, float]
    survived_mutant_summaries: Tuple[str, ...]
    decision_log_valid: bool
    provenance_score_pct: float
    passed: bool
    certificate_chain: Optional[Dict[str, Any]] = None


@dataclass(frozen=True)
class CallerCompatibilityDTO:
    modified_symbols: Tuple[str, ...]
    broken_call_sites: Tuple[str, ...]
    import_cycles: Tuple[str, ...]
    high_fan_in_targets: Tuple[str, ...]
    passed: bool


def _compute_live_test_tree_hash(
    repo_root: str,
    recorded_files: Dict[str, str],
    executed_tests: Sequence[str],
) -> Tuple[str, List[str]]:
    """Recomputes SHA-256 hashes of Red-certified test files and returns (tree_hash, tampered_paths)."""
    target_rels = sorted(recorded_files.keys()) if recorded_files else sorted(_norm_rel(t) for t in executed_tests if t)
    live_hashes: Dict[str, str] = {}
    tampered: List[str] = []

    for rel in target_rels:
        norm_rel = _norm_rel(rel)
        abs_p = os.path.join(repo_root, norm_rel)
        if not os.path.isfile(abs_p):
            tampered.append(norm_rel)
            continue
        try:
            with open(abs_p, "rb") as fh:
                digest = hashlib.sha256(fh.read()).hexdigest()
            live_hashes[rel] = digest
            if rel in recorded_files and not hmac.compare_digest(recorded_files[rel], digest):
                tampered.append(norm_rel)
        except OSError:
            tampered.append(norm_rel)

    if live_hashes:
        tree_body = "".join(f"{k}:{live_hashes[k]}\n" for k in sorted(live_hashes.keys()))
        tree_hash = hashlib.sha256(tree_body.encode("utf-8")).hexdigest()
    else:
        tree_hash = ""
    return tree_hash, tampered


def _extract_survived_mutants(payload: Dict[str, Any], label: str) -> List[str]:
    summaries: List[str] = []
    details = payload.get("target_details")
    if isinstance(details, dict):
        for target_file, t_info in details.items():
            if not isinstance(t_info, dict):
                continue
            for key in ("survived_mutants", "survivors"):
                items = t_info.get(key)
                if isinstance(items, list):
                    for m in items:
                        if isinstance(m, dict):
                            ln = m.get("line", "?")
                            op = m.get("operator", m.get("mutation", "mutant"))
                            desc = m.get("description", "")
                            summaries.append(f"[{label}] {target_file}:{ln} ({op}) {desc}".strip())
                        elif m:
                            summaries.append(f"[{label}] {target_file}: {m}")
    return summaries


_MUTATION_CODE_EXTS = (".py", ".ts", ".js", ".java", ".groovy")


def _verify_red_receipt_payload(
    repo_root: str,
    rel_rf: str,
    payload: Dict[str, Any],
    hmac_key: Optional[bytes],
    hub_fallback_key: Optional[bytes],
    ms_label: str,
    executed_tests: List[Any],
    tampered_receipts: List[str],
    post_red_tampered: List[str],
    findings: List[Dict[str, str]],
) -> bool:
    """Verifies HMAC, CERTIFIED_RED status, and SHA-256 test_tree_hash for one Red receipt."""
    hmac_ok = (hmac_key is not None and _verify_red_receipt_hmac(payload, key=hmac_key)) or (
        hub_fallback_key is not None and _verify_red_receipt_hmac(payload, key=hub_fallback_key)
    )
    if not hmac_ok:
        tampered_receipts.append(rel_rf)
        findings.append(
            _make_finding(
                severity="Must fix",
                code="TAMPERED_RED_RECEIPT",
                title=f"Invalid or tampered Red receipt HMAC: {rel_rf}",
                file_path=rel_rf,
                line_no=1,
                what_is=f"Constant-time HMAC-SHA256 verification failed on '{rel_rf}'.",
                problem="The Red receipt was forged, altered manually, or signed with an unknown key.",
                fix="Re-run agent-qa solo --red to generate an authentic signed receipt.",
                if_skipped="Forged Red-phase proof undermines zero-trust auditing.",
            )
        )
        return False

    red_status = str(payload.get("status") or "")
    expected_tree = str(payload.get("test_tree_hash") or "")
    recorded_files = payload.get("test_files") if isinstance(payload.get("test_files"), dict) else {}
    if red_status != "CERTIFIED_RED" or not expected_tree:
        tampered_receipts.append(rel_rf)
        findings.append(
            _make_finding(
                severity="Must fix",
                code="INVALID_RED_RECEIPT",
                title=f"Invalid Red receipt status or missing test_tree_hash: {rel_rf}",
                file_path=rel_rf,
                line_no=1,
                what_is=f"Red receipt '{rel_rf}' has status='{red_status}' and test_tree_hash='{expected_tree}'.",
                problem="Red receipts without CERTIFIED_RED status and SHA-256 test_tree_hash cannot certify TDD.",
                fix="Re-run agent-qa solo --red to generate a valid CERTIFIED_RED receipt.",
                if_skipped="Unverified or failed Red states could mask missing TDD coverage.",
            )
        )
        return False

    live_tree, tampered_paths = _compute_live_test_tree_hash(
        repo_root,
        recorded_files if isinstance(recorded_files, dict) else {},
        executed_tests,
    )
    tree_mismatch = not hmac.compare_digest(expected_tree, live_tree)
    if tampered_paths or tree_mismatch:
        flagged = tampered_paths or [_norm_rel(str(t)) for t in executed_tests] or [rel_rf]
        for tp in flagged:
            if tp not in post_red_tampered:
                post_red_tampered.append(tp)
        findings.append(
            _make_finding(
                severity="Must fix",
                code="TEST_DRIFT_AFTER_RED",
                title=f"Test file modified after Red certification ({ms_label}): {', '.join(flagged)}",
                file_path=flagged[0],
                line_no=1,
                what_is=f"SHA-256 test_tree_hash drifted from signed Red receipt '{rel_rf}'.",
                problem="Editing or weakening tests after --red without --recertify-red invalidates TDD proof.",
                fix=f"Restore original Red assertions or re-certify via agent-qa solo --red --milestone {ms_label} --recertify-red.",
                if_skipped="Weakened assertions could mask real implementation defects.",
            )
        )
        return False
    return True


def _audit_solo_provenance(
    repo_root: str,
    milestone_id: Optional[str],
    strict_solo: bool,
    findings: List[Dict[str, str]],
    planned_files: Optional[Set[str]] = None,
    changed_files: Optional[Sequence[str]] = None,
    has_plan: bool = False,
    require_mutation_receipt: bool = True,
    decision_log_path: Optional[str] = None,
    plan_slug: Optional[str] = None,
    reconcile_chain_fn: Optional[Any] = None,
) -> Optional[SoloProvenanceAuditDTO]:
    from pathlib import Path
    from tools.orchestration.solo_contracts import certificate_policy_path, resolve_red_receipt_path

    if strict_solo and milestone_id:
        red_path = Path(resolve_red_receipt_path(repo_root,milestone_id=milestone_id,plan_slug=plan_slug))
        if (certificate_policy_path(repo_root,milestone_id) or red_path.with_name(red_path.stem+".green.json").exists()) and reconcile_chain_fn is not None:
            chain = reconcile_chain_fn(repo_root,milestone_id,plan_slug)
            log_ok = True
            log_path = Path(repo_root,decision_log_path or "decisions.tsv")
            if has_plan or log_path.is_file():
                log_ok = log_path.is_file() and bool(audit_decision_log(str(log_path), strict=True).get("valid"))
            passed = chain["passed"] and log_ok
            if not passed:
                findings.append(_make_finding("Must fix","INCOMPLETE_CERTIFICATE_CHAIN","Strict certificate chain rejected",
                    str(red_path),1,chain.get("error","Invalid decision log"),"Current evidence is incomplete.",
                    "Re-run the first rejected phase.", "Closure would attest an unverified candidate."))
            return SoloProvenanceAuditDTO(True,(milestone_id,), (str(red_path),) if chain["passed"] else (),
                () if passed else (chain.get("phase","decisions"),),(),{},(),log_ok,100.0 if passed else 0.0,passed,chain)
    solo_dir = os.path.join(repo_root, "reports", "solo_receipts")
    red_files: List[str] = []
    mut_files: List[str] = []

    legacy_red = os.path.join(repo_root, "reports", "tdd_red_receipt.json")
    legacy_mut = os.path.join(repo_root, "reports", "tdd_mutation_receipt.json")
    has_milestone = bool(milestone_id and milestone_id.strip())
    has_legacy_standalone = (not has_milestone) and (not planned_files) and (
        os.path.isfile(legacy_red) or os.path.isfile(legacy_mut)
    )

    if os.path.isdir(solo_dir) and not has_legacy_standalone:
        if has_milestone:
            safe_ms = re.sub(r"[^A-Za-z0-9_\-]", "_", str(milestone_id).strip())
            slugged_reds = sorted(glob.glob(os.path.join(solo_dir, f"*__{safe_ms}_red.json")))
            r_cand = os.path.join(solo_dir, f"{safe_ms}_red.json")
            m_cand = os.path.join(solo_dir, f"{safe_ms}_mutation.json")
            for sr in slugged_reds:
                if os.path.isfile(sr):
                    red_files.append(sr)
            if os.path.isfile(r_cand):
                red_files.append(r_cand)
            if os.path.isfile(m_cand):
                mut_files.append(m_cand)
        else:
            red_files.extend(sorted(glob.glob(os.path.join(solo_dir, "*_red.json"))))
            mut_files.extend(sorted(glob.glob(os.path.join(solo_dir, "*_mutation.json"))))

    if not has_milestone:
        if os.path.isfile(legacy_red):
            red_files.append(legacy_red)
        if os.path.isfile(legacy_mut):
            mut_files.append(legacy_mut)

    changed_scope: Optional[Set[str]] = (
        {_norm_rel(str(cf)) for cf in changed_files if _norm_rel(str(cf))}
        if changed_files
        else None
    )
    scope_files: Optional[Set[str]] = (
        planned_files
        if planned_files
        else (changed_scope if (not has_milestone and not has_legacy_standalone) else None)
    )

    decisions_path = (
        decision_log_path
        if (decision_log_path and os.path.isabs(decision_log_path))
        else os.path.join(repo_root, decision_log_path or "decisions.tsv")
    )
    has_decisions = os.path.isfile(decisions_path)
    solo_detected = bool(red_files or mut_files or has_decisions)

    if not solo_detected:
        if not strict_solo:
            return None
        findings.append(
            _make_finding(
                severity="Must fix",
                code="MISSING_SOLO_RECEIPTS",
                title="Missing /solo forensic receipts under --strict-solo",
                file_path="reports/solo_receipts/",
                line_no=1,
                what_is="No /solo Red/Mutation receipts or decisions.tsv were found.",
                problem="--strict-solo requires cryptographically signed Red and Mutation evidence.",
                fix="Run agent-qa solo --red/--green/--mutation before requesting /review.",
                if_skipped="Unverified code bypasses /solo TDD and mutation gates.",
            )
        )
        return SoloProvenanceAuditDTO(
            solo_detected=False,
            milestones_checked=(),
            valid_red_receipts=(),
            tampered_or_invalid_receipts=(),
            post_red_tampered_tests=(),
            mutation_scores={},
            survived_mutant_summaries=(),
            decision_log_valid=False,
            provenance_score_pct=0.0,
            passed=False,
        )

    hmac_key = get_receipt_hmac_key_readonly(repo_root)
    hub_fallback_key = (
        get_receipt_hmac_key_readonly(_REPO_ROOT)
        if os.path.abspath(repo_root) != os.path.abspath(_REPO_ROOT)
        else None
    )
    milestones_checked: List[str] = []
    valid_reds: List[str] = []
    valid_muts: List[str] = []
    tampered_receipts: List[str] = []
    post_red_tampered: List[str] = []
    mutation_scores: Dict[str, float] = {}
    survived_summaries: List[str] = []
    total_checks = 0
    failed_checks = 0

    for rf in red_files:
        rel_rf = _safe_relpath(rf, repo_root)
        try:
            with open(rf, "r", encoding="utf-8") as fh:
                payload = json.load(fh)
            if not isinstance(payload, dict):
                raise ValueError("Receipt JSON root must be an object.")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            total_checks += 1
            failed_checks += 1
            tampered_receipts.append(rel_rf)
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="CORRUPT_SOLO_RECEIPT",
                    title=f"Corrupt or unreadable /solo Red receipt: {rel_rf}",
                    file_path=rel_rf,
                    line_no=1,
                    what_is=f"Failed to parse JSON receipt '{rel_rf}': {exc}",
                    problem="Corrupted forensic receipt cannot be cryptographically verified.",
                    fix="Re-certify the milestone Red phase via agent-qa solo --red.",
                    if_skipped="TDD provenance cannot be trusted.",
                )
            )
            continue

        # Skip historical milestone receipts unrelated to the active plan or diff scope
        exec_tests_raw = payload.get("executed_tests") if isinstance(payload.get("executed_tests"), list) else []
        if scope_files and exec_tests_raw:
            norm_exec = {_norm_rel(str(t)) for t in exec_tests_raw}
            if not (norm_exec & scope_files):
                continue

        total_checks += 1
        ms_label = str(payload.get("milestone_id") or os.path.basename(rf).replace("_red.json", ""))
        if ms_label and ms_label not in milestones_checked:
            milestones_checked.append(ms_label)

        if not _verify_red_receipt_payload(
            repo_root=repo_root,
            rel_rf=rel_rf,
            payload=payload,
            hmac_key=hmac_key,
            hub_fallback_key=hub_fallback_key,
            ms_label=ms_label,
            executed_tests=exec_tests_raw if isinstance(exec_tests_raw, list) else [],
            tampered_receipts=tampered_receipts,
            post_red_tampered=post_red_tampered,
            findings=findings,
        ):
            failed_checks += 1
            continue

        valid_reds.append(rel_rf)

    for mf in mut_files:
        rel_mf = _safe_relpath(mf, repo_root)
        try:
            with open(mf, "r", encoding="utf-8") as fh:
                payload = json.load(fh)
            if not isinstance(payload, dict):
                raise ValueError("Mutation receipt JSON root must be an object.")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            total_checks += 1
            failed_checks += 1
            tampered_receipts.append(rel_mf)
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="CORRUPT_SOLO_RECEIPT",
                    title=f"Corrupt /solo Mutation receipt: {rel_mf}",
                    file_path=rel_mf,
                    line_no=1,
                    what_is=f"Failed to parse mutation receipt '{rel_mf}': {exc}",
                    problem="Corrupted mutation receipt cannot verify assertion sensitivity.",
                    fix="Re-run agent-qa solo --mutation for this milestone.",
                    if_skipped="Mutation testing gate is bypassed.",
                )
            )
            continue

        ms_label = os.path.basename(mf).replace("_mutation.json", "").replace("tdd_mutation_receipt.json", "global")
        targets_eval = payload.get("targets_evaluated") if isinstance(payload.get("targets_evaluated"), list) else []
        if scope_files and targets_eval:
            norm_targets = {_norm_rel(str(t)) for t in targets_eval}
            if not (norm_targets & scope_files) and ms_label not in milestones_checked:
                continue

        total_checks += 1
        if ms_label and ms_label not in milestones_checked:
            milestones_checked.append(ms_label)

        if "receipt_hmac" in payload:
            mut_hmac_ok = (
                hmac_key is not None and verify_mutation_receipt_hmac(payload, key=hmac_key, repo_root=repo_root)
            ) or (
                hub_fallback_key is not None
                and verify_mutation_receipt_hmac(payload, key=hub_fallback_key, repo_root=repo_root)
            )
            if not mut_hmac_ok:
                failed_checks += 1
                tampered_receipts.append(rel_mf)
                findings.append(
                    _make_finding(
                        severity="Must fix",
                        code="TAMPERED_MUTATION_RECEIPT",
                        title=f"Invalid or tampered Mutation receipt HMAC: {rel_mf}",
                        file_path=rel_mf,
                        line_no=1,
                        what_is=f"Constant-time HMAC-SHA256 verification failed on '{rel_mf}'.",
                        problem="The Mutation receipt was altered manually or signed with an unknown key.",
                        fix="Re-run agent-qa solo --mutation to generate an authentic signed receipt.",
                        if_skipped="Forged mutation scores hide weak test assertions.",
                    )
                )
                continue

        status = str(payload.get("status", ""))
        score = float(payload.get("mutation_score", 0.0) or 0.0)
        threshold = float(payload.get("required_threshold", 80.0) or 80.0)
        total_gen = int(payload.get("total_generated", payload.get("total_mutants", 0)) or 0)
        passed_flag = bool(payload.get("passed", False))
        mutation_scores[ms_label] = score
        survived_summaries.extend(_extract_survived_mutants(payload, ms_label))

        valid_ast_waiver = status == "AST_CONTRACT_VERIFIED" and total_gen == 0
        if not valid_ast_waiver and (not passed_flag or score < threshold):
            failed_checks += 1
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="MUTATION_THRESHOLD_FAILED",
                    title=f"Mutation score below threshold for {ms_label}: {score:.1f}% < {threshold:.1f}%",
                    file_path=rel_mf,
                    line_no=1,
                    what_is=f"Mutation receipt '{rel_mf}' reported {score:.1f}% (required >= {threshold:.1f}%).",
                    problem="Weak test assertions allow injected code mutants to survive.",
                    fix="Add stronger assertions killing survived mutants and re-run --mutation.",
                    if_skipped="Regressions can slip through under-specified tests.",
                )
            )
        else:
            valid_muts.append(rel_mf)

    decision_log_valid = True
    if has_decisions:
        total_checks += 1
        d_report = audit_decision_log(decisions_path, strict=True)
        decision_log_valid = bool(d_report.get("valid", False))
        if not decision_log_valid:
            failed_checks += 1
            issues_str = "; ".join(d_report.get("issues", [])[:3])
            findings.append(
                _make_finding(
                    severity="Must fix" if strict_solo else "Should fix",
                    code="INVALID_DECISION_LOG",
                    title="Strict decisions.tsv audit failed",
                    file_path="decisions.tsv",
                    line_no=1,
                    what_is=f"decisions.tsv failed strict 6-column integrity check: {issues_str}",
                    problem="Incomplete decision trail weakens auditability of engineering choices.",
                    fix="Ensure all rows in decisions.tsv have non-empty ts/phase/decision/why/evidence/result.",
                    if_skipped="Execution rationale cannot be reconstructed during incident triage.",
                )
            )
    elif strict_solo and has_plan:
        total_checks += 1
        failed_checks += 1
        decision_log_valid = False
        findings.append(
            _make_finding(
                severity="Must fix",
                code="MISSING_DECISION_LOG",
                title="Missing decisions.tsv audit trail under --plan --strict-solo",
                file_path="decisions.tsv",
                line_no=1,
                what_is="Plan-driven --strict-solo review requires decisions.tsv, but none exists on disk.",
                problem="Without decisions.tsv, milestone execution rationale and verification gates are unrecorded.",
                fix="Execute the plan via agent-qa solo --from-plan or log milestone decisions in decisions.tsv.",
                if_skipped="Audit trail cannot be reconstructed for plan execution.",
            )
        )

    if strict_solo and not valid_reds:
        red_failure_codes = {
            "TAMPERED_RED_RECEIPT",
            "INVALID_RED_RECEIPT",
            "CORRUPT_SOLO_RECEIPT",
            "TEST_DRIFT_AFTER_RED",
            "MISSING_SOLO_RECEIPTS",
        }
        if not any(f.get("code") in red_failure_codes for f in findings):
            failed_checks += 1
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="MISSING_SOLO_RECEIPTS",
                    title="Missing valid signed /solo Red receipt under --strict-solo",
                    file_path="reports/solo_receipts/" if has_milestone else "reports/tdd_red_receipt.json",
                    line_no=1,
                    what_is="No valid signed Red receipt matched the active /solo review scope.",
                    problem="--strict-solo requires an authentic, untampered Red receipt for the current changes.",
                    fix=(
                        f"Run agent-qa solo --red --milestone {milestone_id} before requesting /review."
                        if has_milestone
                        else "Run agent-qa solo --red --test-cmd '<cmd>' (or pass --milestone <ID>) before requesting /review."
                    ),
                    if_skipped="Unverified code bypasses /solo TDD Red-First gates.",
                )
            )

    if strict_solo and require_mutation_receipt and not valid_muts:
        mut_failure_codes = {
            "MUTATION_THRESHOLD_FAILED",
            "TAMPERED_MUTATION_RECEIPT",
            "CORRUPT_SOLO_RECEIPT",
            "MISSING_SOLO_RECEIPTS",
            "MISSING_MUTATION_RECEIPT",
        }
        active_sources = [
            f
            for f in (scope_files or changed_scope or ())
            if f.endswith(_MUTATION_CODE_EXTS) and not _is_test_file(f)
        ]
        if active_sources and not any(f.get("code") in mut_failure_codes for f in findings):
            failed_checks += 1
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="MISSING_MUTATION_RECEIPT",
                    title="Missing valid /solo Mutation receipt under --strict-solo",
                    file_path="reports/solo_receipts/" if has_milestone else "reports/tdd_mutation_receipt.json",
                    line_no=1,
                    what_is="Non-test source changes lack a matching Mutation receipt under --strict-solo.",
                    problem="--strict-solo requires live mutation verification (>= 80%) on changed source files.",
                    fix="Run agent-qa solo --mutation --target <source.py> --test-cmd '<cmd>' before /review.",
                    if_skipped="Weak assertions in tests remain undetected.",
                )
            )

    provenance_pct = (
        round(max(0.0, (1.0 - failed_checks / max(total_checks, 1)) * 100.0), 1)
        if total_checks > 0
        else 100.0
    )
    mut_required_missing = any(f.get("code") == "MISSING_MUTATION_RECEIPT" for f in findings)
    overall_ok = (
        not tampered_receipts
        and not post_red_tampered
        and failed_checks == 0
        and not mut_required_missing
        and decision_log_valid
        and (not strict_solo or bool(valid_reds))
    )
    return SoloProvenanceAuditDTO(
        solo_detected=True,
        milestones_checked=tuple(milestones_checked),
        valid_red_receipts=tuple(valid_reds),
        tampered_or_invalid_receipts=tuple(tampered_receipts),
        post_red_tampered_tests=tuple(post_red_tampered),
        mutation_scores=mutation_scores,
        survived_mutant_summaries=tuple(survived_summaries),
        decision_log_valid=decision_log_valid,
        provenance_score_pct=provenance_pct,
        passed=overall_ok,
    )


def _parse_def_header_params(header_lines: List[str]) -> Optional[Tuple[str, List[str]]]:
    """Parses a single-line or multi-line Python def header into (fn_name, param_names)."""
    raw_src = "\n".join(header_lines).strip()
    if ":" not in raw_src:
        raw_src = raw_src.rstrip() + ":"
    try:
        tree = ast.parse(raw_src + "\n    pass")
    except SyntaxError:
        m = re.match(r"^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\((.*)\)", " ".join(header_lines), re.DOTALL)
        if not m:
            return None
        fn_name = m.group(1)
        params = [
            p.strip().lstrip("*").split(":")[0].split("=")[0].strip()
            for p in m.group(2).split(",")
            if p.strip()
        ]
        return fn_name, [p for p in params if p and p not in ("self", "cls")]

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            info = _extract_func_params(node)
            return node.name, info["names"]
    return None


def _extract_removed_def_signatures(
    diff_text: str,
    repo_root: Optional[str] = None,
) -> Dict[str, Dict[str, List[str]]]:
    """Extracts prior Python function parameter lists from git HEAD and multi-line diff headers."""
    removed_by_file: Dict[str, Dict[str, List[str]]] = {}
    current_file: Optional[str] = None
    file_re = re.compile(r'^diff --git (?:"a/.+?"|a/\S+) ("b/.+?"|b/\S+)$')
    def_start_re = re.compile(r"^\s*(?:async\s+)?def\s+[A-Za-z_]\w*\s*\(")

    # 1. Multi-line paren-balanced parser across diff hunks (handles synthetic & live diffs)
    collecting = False
    has_removed_line = False
    buf: List[str] = []
    paren_depth = 0

    def _flush_buf() -> None:
        nonlocal collecting, has_removed_line, buf, paren_depth
        if collecting and has_removed_line and current_file and buf:
            parsed = _parse_def_header_params(buf)
            if parsed:
                fn_name, pnames = parsed
                removed_by_file.setdefault(current_file, {})[fn_name] = pnames
        collecting = False
        has_removed_line = False
        buf = []
        paren_depth = 0

    for line in diff_text.splitlines():
        fm = file_re.match(line)
        if fm:
            _flush_buf()
            raw_b = fm.group(1).strip()
            if len(raw_b) >= 2 and raw_b.startswith('"') and raw_b.endswith('"'):
                raw_b = raw_b[1:-1]
            current_file = _norm_rel(raw_b[2:] if raw_b.startswith("b/") else raw_b)
            continue
        if not current_file or not current_file.endswith(".py"):
            continue
        if line.startswith("@@"):
            _flush_buf()
            continue
        if line.startswith("+") and not line.startswith("+++"):
            # Added lines belong to the new signature, not the old one
            continue
        if line.startswith("\\"):
            continue
        if line.startswith("---"):
            continue

        is_removed = line.startswith("-")
        code = line[1:] if is_removed or line.startswith(" ") else line

        if not collecting:
            if def_start_re.match(code):
                collecting = True
                has_removed_line = is_removed
                buf = [code.lstrip()]
                paren_depth = code.count("(") - code.count(")")
                if paren_depth <= 0 and ")" in code:
                    _flush_buf()
        else:
            if is_removed:
                has_removed_line = True
            buf.append(code.strip())
            paren_depth += code.count("(") - code.count(")")
            if paren_depth <= 0:
                _flush_buf()
    _flush_buf()

    # 2. Enrich from git HEAD AST when available (handles edits that didn't touch the def line directly)
    if repo_root and os.path.isdir(os.path.join(repo_root, ".git")):
        for rel, def_map in removed_by_file.items():
            _enrich_removed_defs_from_git_head(repo_root, rel, def_map)
    return removed_by_file


def _enrich_removed_defs_from_git_head(
    repo_root: str,
    rel: str,
    def_map: Dict[str, List[str]],
) -> None:
    """Updates parsed removed signatures using AST parameter lists from git HEAD:<rel> when available."""
    try:
        res = subprocess.run(
            ["git", "show", f"HEAD:{rel}"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=5.0,
        )
        if res.returncode != 0 or not res.stdout:
            return
        tree = ast.parse(res.stdout, filename=rel)
    except (OSError, SyntaxError, subprocess.SubprocessError):
        return
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in def_map:
            def_map[node.name] = _extract_func_params(node)["names"]


def _resolve_local_import_target(repo_root: str, src_rel: str, module_name: str, level: int = 0) -> Optional[str]:
    """Resolves a Python import module name to a local .py or __init__.py relative path under repo_root."""
    src_dir = os.path.dirname(src_rel)
    if level > 0:
        base_parts = [p for p in src_dir.split("/") if p]
        up = max(0, level - 1)
        if up > len(base_parts):
            return None
        prefix_parts = base_parts[: len(base_parts) - up]
        mod_parts = [p for p in (module_name or "").split(".") if p]
        candidates_parts = [prefix_parts + mod_parts]
    else:
        mod_parts = [p for p in (module_name or "").split(".") if p]
        if not mod_parts:
            return None
        candidates_parts = [mod_parts]
        if src_dir:
            candidates_parts.append([p for p in src_dir.split("/") if p] + mod_parts)

    for parts in candidates_parts:
        if not parts:
            continue
        rel_py = "/".join(parts) + ".py"
        if os.path.isfile(os.path.join(repo_root, rel_py)):
            return _norm_rel(rel_py)
        rel_init = "/".join(parts + ["__init__.py"])
        if os.path.isfile(os.path.join(repo_root, rel_init)):
            return _norm_rel(rel_init)
    return None


def _is_optional_import_try(node: ast.AST) -> bool:
    """Returns True if an ast.Try handles ImportError/ModuleNotFoundError/Exception around optional imports."""
    if not isinstance(node, ast.Try):
        return False
    for handler in node.handlers:
        if handler.type is None:
            return True
        if isinstance(handler.type, ast.Name) and handler.type.id in ("ImportError", "ModuleNotFoundError", "Exception"):
            return True
        if isinstance(handler.type, ast.Tuple):
            for elt in handler.type.elts:
                if isinstance(elt, ast.Name) and elt.id in ("ImportError", "ModuleNotFoundError", "Exception"):
                    return True
    return False


def _extract_local_imports(repo_root: str, rel_path: str) -> List[str]:
    abs_p = os.path.join(repo_root, rel_path)
    if not os.path.isfile(abs_p):
        return []
    try:
        tree = ast.parse(open(abs_p, "r", encoding="utf-8", errors="replace").read(), filename=rel_path)
    except (OSError, SyntaxError):
        return []

    targets: List[str] = []

    def _visit(node: ast.AST) -> None:
        if _is_optional_import_try(node):
            return
        if isinstance(node, ast.Import):
            for alias in node.names:
                resolved = _resolve_local_import_target(repo_root, rel_path, alias.name, level=0)
                if resolved and resolved != rel_path and resolved not in targets:
                    targets.append(resolved)
            return
        if isinstance(node, ast.ImportFrom):
            resolved = _resolve_local_import_target(repo_root, rel_path, node.module or "", level=node.level)
            if resolved and resolved != rel_path and resolved not in targets:
                targets.append(resolved)
            else:
                for alias in node.names:
                    sub_mod = f"{node.module}.{alias.name}" if node.module else alias.name
                    sub_res = _resolve_local_import_target(repo_root, rel_path, sub_mod, level=node.level)
                    if sub_res and sub_res != rel_path and sub_res not in targets:
                        targets.append(sub_res)
            return
        for child in ast.iter_child_nodes(node):
            _visit(child)

    _visit(tree)
    return targets


def _check_call_against_spec(call: ast.Call, spec: Dict[str, Any]) -> Optional[str]:
    has_starred = any(isinstance(arg, ast.Starred) for arg in call.args)
    has_kw_unpack = any(kw.arg is None for kw in call.keywords)
    kw_names = [kw.arg for kw in call.keywords if kw.arg is not None]

    if not spec["has_kwarg"]:
        for kw in kw_names:
            if kw not in spec["accepted_kw"]:
                return f"unexpected keyword argument '{kw}'"

    if not has_starred and not spec["has_vararg"]:
        pos_count = len(call.args)
        if pos_count > spec["max_pos"]:
            return f"passes {pos_count} positional arg(s), max accepted is {spec['max_pos']}"
        if not has_kw_unpack:
            pos_supplied_by_kw = sum(1 for kw in kw_names if kw in spec["pos_names"])
            if pos_count + pos_supplied_by_kw < spec["required_pos"]:
                return f"passes {pos_count + pos_supplied_by_kw} arg(s), requires at least {spec['required_pos']}"

    if not has_kw_unpack:
        for req_kw in spec["required_kwonly"]:
            if req_kw not in kw_names:
                return f"missing required keyword-only argument '{req_kw}'"
    return None


def _collect_import_from_bindings(
    repo_root: str,
    dep_rel: str,
    node: ast.ImportFrom,
    norm_target: str,
    sym_names: Set[str],
    mod_aliases: Set[str],
) -> bool:
    """Collects imported symbols/aliases for one ImportFrom node; returns True on wildcard import."""
    resolved = _resolve_local_import_target(repo_root, dep_rel, node.module or "", level=node.level)
    if resolved == norm_target:
        wildcard = False
        for alias in node.names:
            if alias.name == "*":
                wildcard = True
            else:
                sym_names.add(alias.asname or alias.name)
        return wildcard

    for alias in node.names:
        sub_mod = f"{node.module}.{alias.name}" if node.module else alias.name
        if _resolve_local_import_target(repo_root, dep_rel, sub_mod, level=node.level) == norm_target:
            mod_aliases.add(alias.asname or alias.name)
    return False


def _collect_imported_bindings_for_target(
    repo_root: str,
    dep_rel: str,
    dep_tree: ast.AST,
    target_rel: str,
) -> Tuple[Set[str], Set[str], bool]:
    """Returns (imported_symbol_names, imported_module_aliases, imports_star_or_module) for target_rel."""
    sym_names: Set[str] = set()
    mod_aliases: Set[str] = set()
    wildcard = False
    norm_target = _norm_rel(target_rel)

    for node in ast.walk(dep_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _resolve_local_import_target(repo_root, dep_rel, alias.name, level=0) == norm_target:
                    mod_aliases.add(alias.asname or alias.name)
            continue
        if isinstance(node, ast.ImportFrom):
            if _collect_import_from_bindings(repo_root, dep_rel, node, norm_target, sym_names, mod_aliases):
                wildcard = True
    return sym_names, mod_aliases, wildcard


def _scan_dependent_caller_ast(
    repo_root: str,
    dep_rel: str,
    target_rel: str,
    sig_map: Dict[str, Dict[str, Any]],
    broken_call_sites: List[str],
    findings: List[Dict[str, str]],
) -> None:
    """Scans one downstream Python file's AST for broken call sites targeting sig_map."""
    abs_dep = os.path.join(repo_root, dep_rel)
    if not os.path.isfile(abs_dep):
        return
    try:
        dep_tree = ast.parse(open(abs_dep, "r", encoding="utf-8", errors="replace").read(), filename=dep_rel)
    except (OSError, SyntaxError):
        return

    imported_syms, mod_aliases, has_wildcard = _collect_imported_bindings_for_target(
        repo_root, dep_rel, dep_tree, target_rel
    )
    has_binding_info = bool(imported_syms or mod_aliases or has_wildcard)
    for node in ast.walk(dep_tree):
        if not isinstance(node, ast.Call):
            continue
        callee_name: Optional[str] = None
        if isinstance(node.func, ast.Name):
            if has_binding_info and not has_wildcard and node.func.id not in imported_syms:
                continue
            callee_name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            recv = ast.unparse(node.func.value) if hasattr(ast, "unparse") else ""
            if has_binding_info and recv not in mod_aliases:
                continue
            if not has_binding_info and isinstance(node.func.value, ast.Call):
                continue
            callee_name = node.func.attr
        if not callee_name or callee_name not in sig_map:
            continue
        err = _check_call_against_spec(node, sig_map[callee_name])
        if not err:
            continue
        site = f"{dep_rel}:{node.lineno} -> {callee_name}() ({err})"
        if site not in broken_call_sites:
            broken_call_sites.append(site)
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="BROKEN_DOWNSTREAM_CALLER",
                    title=f"Broken downstream caller at {dep_rel}:{node.lineno} calling {callee_name}()",
                    file_path=dep_rel,
                    line_no=node.lineno,
                    what_is=f"Call to modified symbol '{callee_name}' fails new signature: {err}.",
                    problem="Downstream caller outside the current diff will raise TypeError at runtime.",
                    fix=f"Update call site at {dep_rel}:{node.lineno} or preserve backward-compatible parameter defaults.",
                    if_skipped="Production caller will crash with TypeError.",
                )
            )


def _audit_callers_and_cycles(
    repo_root: str,
    changed_files: List[str],
    diff_text: str,
    findings: List[Dict[str, str]],
) -> CallerCompatibilityDTO:
    py_changed = [_norm_rel(f) for f in changed_files if _norm_rel(f).endswith(".py")]
    modified_symbols: List[str] = []
    broken_call_sites: List[str] = []
    import_cycles: List[str] = []
    high_fan_in_targets: List[str] = []
    syntax_failed = False

    if not py_changed:
        return CallerCompatibilityDTO(
            modified_symbols=(),
            broken_call_sites=(),
            import_cycles=(),
            high_fan_in_targets=(),
            passed=True,
        )

    # 1. Parse live AST of changed Python files (explicit SyntaxError finding, never crash)
    live_funcs_by_file: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for rel in py_changed:
        abs_p = os.path.join(repo_root, rel)
        if not os.path.isfile(abs_p):
            continue
        try:
            source = open(abs_p, "r", encoding="utf-8", errors="replace").read()
            tree = ast.parse(source, filename=rel)
        except SyntaxError as exc:
            syntax_failed = True
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="SYNTAX_ERROR",
                    title=f"Python syntax error in {rel}",
                    file_path=rel,
                    line_no=exc.lineno or 1,
                    what_is=f"File '{rel}' failed ast.parse: {exc.msg}",
                    problem="Syntax errors break module imports and crash execution.",
                    fix="Fix the syntax error and re-run pytest.",
                    if_skipped="Code cannot compile or execute.",
                )
            )
            continue
        except OSError:
            continue

        file_funcs: Dict[str, Dict[str, Any]] = {}
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                file_funcs[node.name] = _extract_func_params(node)
        live_funcs_by_file[rel] = file_funcs

    # 2. Identify changed function signatures via removed diff def lines vs live AST
    removed_defs = _extract_removed_def_signatures(diff_text, repo_root=repo_root)
    changed_sigs_by_file: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for rel, old_map in removed_defs.items():
        live_map = live_funcs_by_file.get(rel, {})
        for fn_name, old_params in old_map.items():
            live_spec = live_map.get(fn_name)
            if live_spec is not None and live_spec["names"] != old_params:
                changed_sigs_by_file.setdefault(rel, {})[fn_name] = live_spec
                if fn_name not in modified_symbols:
                    modified_symbols.append(fn_name)

    # 3. CallGraphIndexer lookup for downstream callers & high Fan-In alerts
    has_test_change = any(_is_test_file(f) for f in changed_files)
    graph = get_or_build_call_graph(repo_root)

    checked_callers = 0
    caller_scan_truncated = False
    for rel in py_changed:
        if _is_test_file(rel):
            continue
        fan_in = graph.get_fan_in(rel)
        if fan_in >= HIGH_FAN_IN_THRESHOLD:
            high_fan_in_targets.append(f"{rel} (fan_in={fan_in})")
            if not has_test_change:
                findings.append(
                    _make_finding(
                        severity="Should fix",
                        code="HIGH_FAN_IN_TARGET",
                        title=f"High fan-in module modified without caller test coverage: {rel} (fan_in={fan_in})",
                        file_path=rel,
                        line_no=1,
                        what_is=f"'{rel}' is referenced by {fan_in} downstream files but no tests were updated.",
                        problem="High fan-in edits carry elevated blast-radius regression risk.",
                        fix="Add or run caller regression tests covering modified symbols.",
                        if_skipped="Downstream consumers may break silently.",
                    )
                )

        sig_map = changed_sigs_by_file.get(rel)
        if not sig_map:
            continue

        dependents = graph.get_dependents(rel)
        for dep in dependents:
            dep_rel = _norm_rel(dep)
            if dep_rel == rel or not dep_rel.endswith(".py"):
                continue
            if checked_callers >= MAX_CALLER_FILES:
                caller_scan_truncated = True
                break
            checked_callers += 1
            _scan_dependent_caller_ast(repo_root, dep_rel, rel, sig_map, broken_call_sites, findings)

    if caller_scan_truncated:
        findings.append(
            _make_finding(
                severity="Nice to have",
                code="CALLER_SCAN_TRUNCATED",
                title=f"Downstream caller scan capped at {MAX_CALLER_FILES} files",
                file_path=py_changed[0],
                line_no=1,
                what_is=f"Caller AST check stopped after {MAX_CALLER_FILES} dependent files.",
                problem="Additional downstream callers beyond the cap were not inspected.",
                fix="Run full test suite across downstream packages to verify remaining callers.",
                if_skipped="Callers past the scan cap might require manual verification.",
            )
        )

    # 4. Import Acyclicity check (BFS depth <= 2 from changed .py files)
    edges: List[List[str]] = []
    seen_edges: Set[Tuple[str, str]] = set()
    frontier: List[Tuple[str, int]] = [(rel, 0) for rel in py_changed]
    visited: Set[str] = set()
    while frontier:
        curr, depth = frontier.pop(0)
        if curr in visited or depth > 2:
            continue
        visited.add(curr)
        for target in _extract_local_imports(repo_root, curr):
            edge = (curr, target)
            if edge not in seen_edges:
                seen_edges.add(edge)
                edges.append([curr, target])
            if target not in visited and depth < 2:
                frontier.append((target, depth + 1))

    if edges:
        cycle_sol = DependencyCycleSolver.solve(edges)
        if cycle_sol.has_cycle:
            for cyc in cycle_sol.cycles_found:
                cyc_str = " -> ".join(cyc)
                if cyc_str not in import_cycles:
                    import_cycles.append(cyc_str)
                    findings.append(
                        _make_finding(
                            severity="Must fix",
                            code="CIRCULAR_IMPORT_DETECTED",
                            title=f"Circular import cycle detected: {cyc_str}",
                            file_path=cyc[0] if cyc else py_changed[0],
                            line_no=1,
                            what_is=f"Module dependency cycle found across touched files: {cyc_str}.",
                            problem="Circular imports trigger ImportError or partial module initialization at runtime.",
                            fix="Extract shared contracts/DTOs into a leaf module so dependencies remain strictly one-way.",
                            if_skipped="Module import order becomes fragile and fails unpredictably.",
                        )
                    )

    passed = not syntax_failed and not broken_call_sites and not import_cycles
    return CallerCompatibilityDTO(
        modified_symbols=tuple(modified_symbols),
        broken_call_sites=tuple(broken_call_sites),
        import_cycles=tuple(import_cycles),
        high_fan_in_targets=tuple(high_fan_in_targets),
        passed=passed,
    )
