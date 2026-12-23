#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/plan_review_auditor.py — Zero-Trust Plan-vs-Solo Review Auditor
-----------------------------------------------------------------------------------
Independent post-code reconciliation engine that audits /solo implementation artifacts
and git diffs against /super-plan specifications:
  1. Plan Scope & Write-Set Reconciliation (missing, undeleted, unplanned files)
  2. DTO & Signature Contract Drift (missing symbols, arity break, Any widening, frozen DTO)
  3. Verification Matrix Realization (test existence + non-tautological AST assertions)
  4. /solo Forensic Provenance & Anti-Tamper (constant-time HMAC, post-Red test_tree_hash,
     mutation threshold & survivor surfacing, strict decisions.tsv audit)
  5. Beyond-the-Diff Caller Compatibility & Import Acyclicity (CallGraphIndexer + DependencyCycleSolver)
  6. Signed Unified Review Receipt (atomic temp-file + os.replace + HMAC-SHA256)

Architectural Layering Guard:
  NEVER imports solo_runner.py (relying exclusively on leaf modules solo_contracts,
  call_graph_indexer, neuro_symbolic_solver, dag_self_healer, and decision_log) so
  senior_code_review -> plan_review_auditor stays 100% acyclic with solo_runner.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.decision_log import audit_decision_log
from tools.design.dag_self_healer import parse_plan_to_dag
from tools.orchestration.solo_contracts import (
    _get_receipt_hmac_key as _get_receipt_hmac_key,
    get_receipt_hmac_key_readonly as get_receipt_hmac_key_readonly,
)

MAX_CALLER_FILES = 50
HIGH_FAN_IN_THRESHOLD = 15

from tools.orchestration.plan_reconciliation_core import (  # noqa: F401
    _EPHEMERAL_PREFIXES,
    PlanReconciliationDTO as PlanReconciliationDTO,
    _norm_rel,
    _safe_relpath,
    _is_test_file,
    _make_finding,
    _extract_section,
    _parse_section1_targets,
    _is_frozen_dataclass,
    _annotation_text,
    _inspect_py_class_def,
    _extract_python_contracts,
    _extract_func_params,
    _collect_actual_python_symbols,
    _function_has_real_assertion,
    _match_k_expression,
    _collect_py_test_functions,
    _audit_matrix_py_file,
    _audit_matrix_py_dir,
    _audit_verification_matrix,
    _reconcile_class_fields_and_methods,
    _reconcile_plan,
)

from tools.orchestration.plan_review_provenance import (  # noqa: F401
    SoloProvenanceAuditDTO as SoloProvenanceAuditDTO,
    CallerCompatibilityDTO as CallerCompatibilityDTO,
    _compute_live_test_tree_hash,
    _extract_survived_mutants,
    _verify_red_receipt_payload,
    _parse_def_header_params,
    _extract_removed_def_signatures,
    _enrich_removed_defs_from_git_head,
    _resolve_local_import_target,
    _is_optional_import_try,
    _extract_local_imports,
    _check_call_against_spec,
    _collect_import_from_bindings,
    _collect_imported_bindings_for_target,
    _scan_dependent_caller_ast,
    _audit_callers_and_cycles as _audit_callers_and_cycles,
    _audit_solo_provenance as _audit_solo_provenance_impl,
)


def _audit_solo_provenance(*args: Any, **kwargs: Any) -> Optional[SoloProvenanceAuditDTO]:
    kwargs.setdefault("reconcile_chain_fn", reconcile_certificate_chain)
    return _audit_solo_provenance_impl(*args, **kwargs)


@dataclass(frozen=True)
class UnifiedReviewReceiptDTO:
    verdict: str
    passed: bool
    target_scope: str
    files_changed: int
    must_fix_count: int
    should_fix_count: int
    nice_to_have_count: int
    plan_reconciliation: Optional[PlanReconciliationDTO]
    solo_provenance: Optional[SoloProvenanceAuditDTO]
    caller_compatibility: CallerCompatibilityDTO
    receipt_hmac: str
    receipt_version: int = 2
    repo_identity: str = ""
    base_sha: str = ""
    head_sha: str = ""
    snapshot_digest: str = ""


REVIEW_RECEIPT_VERSION = 2






def _audit_manual_profile_execution(
    abs_root: str,
    changed_files: List[str],
    plan_path: Optional[str],
    milestone_id: Optional[str],
    strict_solo: bool,
    baseline_files: Optional[Sequence[str]],
    findings: List[Dict[str, str]],
    decision_log_path: Optional[str] = None,
) -> Tuple[Optional[PlanReconciliationDTO], Optional[SoloProvenanceAuditDTO], CallerCompatibilityDTO]:
    """Audits Manual QA deliveries (BRD, test suites, HMAC Red Spec-Hash & Spec-Mutation) cleanly."""
    from tools.manual.manual_pipeline_adapter import audit_manual_delivery, list_manual_red_receipts

    plan_dto: Optional[PlanReconciliationDTO] = None
    planned_files: List[str] = []
    missing: List[str] = []
    unplanned: List[str] = []
    if plan_path and str(plan_path).strip():
        resolved_plan = plan_path if os.path.isabs(plan_path) else os.path.join(abs_root, plan_path)
        if os.path.isfile(resolved_plan):
            plan_content = open(resolved_plan, "r", encoding="utf-8", errors="replace").read()
            create_mod_all, delete_all = _parse_section1_targets(plan_content)
            dag = parse_plan_to_dag(plan_content, repo_root=abs_root)
            if milestone_id and milestone_id.strip() and milestone_id.strip() in dag.nodes:
                planned_files = list(dict.fromkeys(_norm_rel(w) for w in dag.nodes[milestone_id.strip()].write_set))
            else:
                planned_files = list(dict.fromkeys(list(create_mod_all) + list(delete_all)))
            missing = [f for f in planned_files if not os.path.exists(os.path.join(abs_root, f))]
            for mf in missing:
                findings.append(
                    _make_finding(
                        severity="Must fix",
                        code="UNIMPLEMENTED_PLANNED_FILES",
                        title=f"Planned manual artifact missing on disk: {mf}",
                        file_path=mf,
                        line_no=1,
                        what_is=f"Artifact '{mf}' is declared in the manual plan but missing on disk.",
                        problem="Manual QA delivery is incomplete relative to the approved plan.",
                        fix=f"Author '{mf}' before requesting /review.",
                        if_skipped="Planned QA deliverables ship incomplete.",
                    )
                )
            plan_rel = _safe_relpath(resolved_plan, abs_root)
            planned_set = set(planned_files)
            baseline_set = {_norm_rel(str(b)) for b in (baseline_files or ()) if str(b).strip()}
            unplanned = [
                _norm_rel(cf)
                for cf in changed_files
                if _norm_rel(cf)
                and _norm_rel(cf) not in planned_set
                and _norm_rel(cf) not in baseline_set
                and _norm_rel(cf) != plan_rel
                and not _norm_rel(cf).startswith(_EPHEMERAL_PREFIXES)
                and os.path.basename(_norm_rel(cf)) not in ("decisions.tsv", "decisions.tsv.lock")
            ]
            for uf in unplanned:
                findings.append(
                    _make_finding(
                        severity="Should fix",
                        code="UNPLANNED_SCOPE_CREEP",
                        title=f"Unplanned file modified outside manual plan write set: {uf}",
                        file_path=uf,
                        line_no=1,
                        what_is=f"Changed file '{uf}' is not listed in the manual plan write set.",
                        problem="Out-of-scope edits bypass manual plan review boundaries.",
                        fix=f"Revert '{uf}' if unrelated, or declare it in the manual plan.",
                        if_skipped="Unreviewed scope creep bypasses plan blast-radius guards.",
                    )
                )
        else:
            missing = [plan_path]
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="PLAN_FILE_NOT_FOUND",
                    title=f"Plan file not found: {plan_path}",
                    file_path=plan_path,
                    line_no=1,
                    what_is="The --plan target file does not exist on disk.",
                    problem="Cannot reconcile manual QA delivery against a missing Super-Plan.",
                    fix="Provide a valid path to the manual Super-Plan Markdown file.",
                    if_skipped="Plan fidelity cannot be verified.",
                )
            )

    existing_planned = [f for f in planned_files if os.path.isfile(os.path.join(abs_root, f))]
    effective_files = tuple(dict.fromkeys([*changed_files, *existing_planned]))
    manual_report = audit_manual_delivery(
        repo_root=abs_root,
        plan_path=plan_path,
        changed_files=effective_files,
        milestone_id=milestone_id,
        strict_solo=strict_solo,
    )
    for item in manual_report.findings:
        findings.append(
            _make_finding(
                severity=item.get("severity", "Must fix"),
                code=item.get("code", "MANUAL_AUDIT_FINDING"),
                title=item.get("title", "Manual QA audit finding"),
                file_path=item.get("file_path", "docs/"),
                line_no=int(item.get("line_no", "1") or 1),
                what_is=item.get("what_is", ""),
                problem=item.get("problem", ""),
                fix=item.get("fix", ""),
                if_skipped=item.get("if_skipped", ""),
            )
        )

    if plan_path and str(plan_path).strip():
        uncovered = tuple(manual_report.coverage_audit.uncovered_req_ids)
        plan_passed = len(missing) == 0 and len(uncovered) == 0 and manual_report.coverage_audit.linter_passed
        align_pct = 100.0 if plan_passed else max(0.0, 100.0 - 25.0 * (len(missing) + len(uncovered)))
        plan_dto = PlanReconciliationDTO(
            plan_path=plan_path,
            milestone_scope=milestone_id,
            planned_files=tuple(planned_files),
            missing_planned_files=tuple(missing),
            undeleted_files=(),
            unplanned_modified_files=tuple(unplanned),
            drifted_contracts=tuple(manual_report.coverage_audit.field_checklist_gaps),
            missing_matrix_tests=uncovered,
            alignment_score_pct=round(align_pct, 2),
            passed=plan_passed,
        )

    mut_scores: Dict[str, float] = {}
    survived_summaries: Tuple[str, ...] = ()
    if manual_report.spec_mutation is not None:
        key_name = manual_report.spec_mutation.spec_path or "manual_spec"
        mut_scores[key_name] = manual_report.spec_mutation.kill_score
        survived_summaries = manual_report.spec_mutation.survived_mutants

    discovered_reds = list_manual_red_receipts(abs_root, milestone_id)
    decisions_p = (
        decision_log_path
        if (decision_log_path and os.path.isabs(decision_log_path))
        else os.path.join(abs_root, decision_log_path or "decisions.tsv")
    )
    decision_log_valid = True
    if os.path.isfile(decisions_p):
        dl_res = audit_decision_log(decisions_p, strict=True)
        decision_log_valid = bool(dl_res.get("valid", False))
        if not decision_log_valid:
            issues = dl_res.get("issues") or []
            issues_str = "; ".join(str(item) for item in issues[:5]) or "Malformed decisions.tsv entries."
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="INVALID_DECISION_LOG",
                    title="Decision log audit failed for manual delivery",
                    file_path=_safe_relpath(decisions_p, abs_root),
                    line_no=1,
                    what_is=issues_str,
                    problem="Corrupted decision log breaks /solo audit trail.",
                    fix="Fix malformed rows in decisions.tsv.",
                    if_skipped="Audit traceability is compromised.",
                )
            )

    solo_passed = (
        (manual_report.receipt_verified or not strict_solo)
        and decision_log_valid
        and (manual_report.spec_mutation is None or manual_report.spec_mutation.passed)
    )
    solo_dto = SoloProvenanceAuditDTO(
        solo_detected=manual_report.receipt_verified or bool(mut_scores) or bool(discovered_reds),
        milestones_checked=(milestone_id,) if milestone_id else ("M1",),
        valid_red_receipts=discovered_reds if manual_report.receipt_verified else (),
        tampered_or_invalid_receipts=() if manual_report.receipt_verified else discovered_reds,
        post_red_tampered_tests=(),
        mutation_scores=mut_scores,
        survived_mutant_summaries=survived_summaries,
        decision_log_valid=decision_log_valid,
        provenance_score_pct=100.0 if solo_passed else 0.0,
        passed=solo_passed,
    )
    caller_dto = CallerCompatibilityDTO(
        modified_symbols=(),
        broken_call_sites=(),
        import_cycles=(),
        high_fan_in_targets=(),
        passed=True,
    )
    return plan_dto, solo_dto, caller_dto


def audit_plan_and_solo_execution(
    repo_root: str,
    changed_files: List[str],
    diff_text: str,
    plan_path: Optional[str] = None,
    milestone_id: Optional[str] = None,
    strict_solo: bool = False,
    require_mutation_receipt: bool = True,
    decision_log_path: Optional[str] = None,
    baseline_files: Optional[Sequence[str]] = None,
    profile: str = "auto",
) -> Tuple[Optional[PlanReconciliationDTO], Optional[SoloProvenanceAuditDTO], CallerCompatibilityDTO, List[Dict[str, str]]]:
    """Reconciles git diff & disk state against /super-plan contracts, /solo HMAC receipts, and CallGraph callers."""
    from tools.manual.manual_pipeline_adapter import detect_plan_profile

    abs_root = os.path.abspath(repo_root)
    findings: List[Dict[str, str]] = []
    clean_plan_path = str(plan_path).strip() if plan_path else ""
    has_plan = bool(clean_plan_path)

    plan_text = ""
    if has_plan:
        rp = clean_plan_path
        rp_abs = rp if os.path.isabs(rp) else os.path.join(abs_root, rp)
        if os.path.isfile(rp_abs):
            plan_text = open(rp_abs, "r", encoding="utf-8", errors="replace").read()

    effective_profile = detect_plan_profile(plan_text, explicit_profile=profile)
    if effective_profile == "manual":
        p_dto, s_dto, c_dto = _audit_manual_profile_execution(
            abs_root=abs_root,
            changed_files=changed_files,
            plan_path=plan_path,
            milestone_id=milestone_id,
            strict_solo=strict_solo,
            baseline_files=baseline_files,
            findings=findings,
            decision_log_path=decision_log_path,
        )
        return p_dto, s_dto, c_dto, findings

    plan_dto: Optional[PlanReconciliationDTO] = None
    if has_plan:
        plan_dto = _reconcile_plan(
            repo_root=abs_root,
            changed_files=changed_files,
            plan_path=clean_plan_path,
            milestone_id=milestone_id,
            findings=findings,
            baseline_files=baseline_files,
        )

    planned_set = set(plan_dto.planned_files) if plan_dto and plan_dto.planned_files else None
    solo_dto = _audit_solo_provenance(
        repo_root=abs_root,
        milestone_id=milestone_id,
        strict_solo=strict_solo,
        findings=findings,
        planned_files=planned_set,
        plan_slug=(os.path.splitext(os.path.basename(clean_plan_path))[0] if has_plan and
                   os.path.basename(clean_plan_path).lower() != "implementation_plan.md" else None),
        changed_files=changed_files,
        has_plan=has_plan,
        require_mutation_receipt=require_mutation_receipt,
        decision_log_path=decision_log_path,
    )

    caller_dto = _audit_callers_and_cycles(
        repo_root=abs_root,
        changed_files=changed_files,
        diff_text=diff_text,
        findings=findings,
    )

    return plan_dto, solo_dto, caller_dto, findings


def _extract_severity(finding: Any) -> str:
    if isinstance(finding, dict):
        return str(finding.get("severity", ""))
    return str(getattr(finding, "severity", ""))


def compute_review_verdict(findings: Sequence[Any], strict: bool = False) -> Tuple[str, bool, int]:
    """Returns (verdict, passed, exit_code) with strict escalation on Should fix items."""
    must_count = sum(1 for f in findings if _extract_severity(f) == "Must fix")
    should_count = sum(1 for f in findings if _extract_severity(f) == "Should fix")
    nice_count = sum(1 for f in findings if _extract_severity(f) == "Nice to have")

    if must_count > 0 or (strict and should_count > 0):
        return "CHANGES_REQUESTED", False, 1
    if should_count > 0 or nice_count > 0:
        return "APPROVED_WITH_NOTES", True, 0
    return "APPROVED", True, 0


def _is_snapshot_ephemeral(rel_path: str) -> bool:
    norm = _norm_rel(rel_path)
    if not norm:
        return True
    parts = norm.rstrip("/").split("/")
    return (
        norm.startswith(
            (
                ".git/",
                ".synapse/",
                "reports/",
                "scratch/",
                ".cache/",
                ".pytest_cache/",
                ".agent_memory/",
                ".venv/",
                "venv/",
                "node_modules/",
            )
        )
        or "__pycache__" in parts
        or os.path.basename(norm) in ("decisions.tsv", "decisions.tsv.lock")
    )


def _sha256_disk_file(abs_path: str) -> str:
    if not os.path.isfile(abs_path):
        return "DELETED"
    h = hashlib.sha256()
    with open(abs_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_repo_identity_hash(repo_root: str) -> str:
    """Computes deterministic SHA-256 identity for the target repository checkout."""
    real_root = os.path.realpath(os.path.abspath(repo_root or "."))
    return hashlib.sha256(real_root.encode("utf-8")).hexdigest()


def _read_index_blob_sha(abs_root: str, staged_xy: str, rel_path: str) -> str:
    """Returns git index blob SHA for staged entries (empty for untracked/unmodified/deleted)."""
    if staged_xy in (" ", "?", "D"):
        return ""
    br = subprocess.run(
        ["git", "rev-parse", "--verify", f":{rel_path}"],
        cwd=abs_root,
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    return br.stdout.strip() if br.returncode == 0 else ""


def _collect_staged_snapshot_entries(abs_root: str) -> Dict[str, Dict[str, str]]:
    """Collects deterministic status/blob entries for git staged changes."""
    entries_map: Dict[str, Dict[str, str]] = {}
    st = subprocess.run(
        ["git", "diff", "--cached", "--name-status", "-z"],
        cwd=abs_root,
        capture_output=True,
        text=False,
        check=False,
        timeout=20,
    )
    recs = [r for r in st.stdout.split(b"\x00") if r]
    idx = 0
    while idx < len(recs):
        status = recs[idx].decode("utf-8", errors="replace")
        idx += 1
        if idx >= len(recs):
            break
        p = _norm_rel(recs[idx].decode("utf-8", errors="replace"))
        idx += 1
        if status.startswith(("R", "C")) and idx < len(recs):
            p = _norm_rel(recs[idx].decode("utf-8", errors="replace"))
            idx += 1
        if _is_snapshot_ephemeral(p):
            continue
        blob_sha = "DELETED" if status.startswith("D") else (_read_index_blob_sha(abs_root, "M", p) or "DELETED")
        entries_map[p] = {"status": status, "blob": blob_sha}
    return entries_map


def _collect_uncommitted_snapshot_entries(
    abs_root: str,
    untracked_paths: Optional[Sequence[str]] = None,
) -> Dict[str, Dict[str, str]]:
    """Collects deterministic status/blob/hash entries for the uncommitted working tree scope."""
    entries_map: Dict[str, Dict[str, str]] = {}
    st = subprocess.run(
        ["git", "status", "--porcelain=v1", "-z", "-uall"],
        cwd=abs_root,
        capture_output=True,
        text=False,
        check=False,
        timeout=20,
    )
    recs = st.stdout.split(b"\x00")
    idx = 0
    while idx < len(recs):
        rec = recs[idx]
        idx += 1
        if not rec or len(rec) < 4:
            continue
        rec_s = rec.decode("utf-8", errors="replace")
        xy = rec_s[:2]
        p = _norm_rel(rec_s[3:])
        if xy[0] in ("R", "C") and idx < len(recs):
            idx += 1
        if _is_snapshot_ephemeral(p):
            continue
        entries_map[p] = {
            "xy": xy,
            "index_blob": _read_index_blob_sha(abs_root, xy[0], p),
            "disk_sha256": _sha256_disk_file(os.path.join(abs_root, p)),
        }
    for raw_u in untracked_paths or ():
        np_u = _norm_rel(str(raw_u))
        if not np_u or _is_snapshot_ephemeral(np_u) or np_u in entries_map:
            continue
        abs_u = os.path.join(abs_root, np_u)
        if os.path.isfile(abs_u):
            entries_map[np_u] = {
                "xy": "??",
                "index_blob": "",
                "disk_sha256": _sha256_disk_file(abs_u),
            }
    return entries_map


def compute_review_snapshot_digest(
    repo_root: str,
    target_scope: str = "uncommitted",
    diff_text: Optional[str] = None,
    untracked_paths: Optional[Sequence[str]] = None,
) -> Tuple[str, str, str]:
    """Computes canonical (snapshot_digest, base_sha, head_sha) for the exact reviewed scope."""
    abs_root = os.path.abspath(repo_root or ".")
    scope = (target_scope or "uncommitted").strip()
    head_sha = ""
    base_sha = ""
    in_git = False
    try:
        chk = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=abs_root,
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
        in_git = chk.returncode == 0 and chk.stdout.strip().lower() == "true"
    except (OSError, subprocess.SubprocessError):
        in_git = False

    entries_map: Dict[str, Dict[str, str]] = {}
    if in_git:
        hd = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=abs_root,
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
        if hd.returncode == 0:
            head_sha = hd.stdout.strip()

        if scope == "staged":
            base_sha = head_sha
            entries_map = _collect_staged_snapshot_entries(abs_root)
        elif scope == "uncommitted":
            base_sha = head_sha
            entries_map = _collect_uncommitted_snapshot_entries(abs_root, untracked_paths)
        else:
            ref_target = scope.split("..")[0] if ".." in scope else scope
            br = subprocess.run(
                ["git", "rev-parse", ref_target],
                cwd=abs_root,
                capture_output=True,
                text=True,
                check=False,
                timeout=20,
            )
            if br.returncode == 0:
                base_sha = br.stdout.strip()
            df = subprocess.run(
                ["git", "diff", "--no-ext-diff", "--binary", scope],
                cwd=abs_root,
                capture_output=True,
                text=False,
                check=False,
                timeout=20,
            )
            entries_map["__branch_diff__"] = {
                "diff_sha256": hashlib.sha256(df.stdout).hexdigest(),
            }
    else:
        for root_d, _, files_d in os.walk(abs_root):
            for fn in sorted(files_d):
                abs_f = os.path.join(root_d, fn)
                rel_f = _safe_relpath(abs_f, abs_root)
                if _is_snapshot_ephemeral(rel_f):
                    continue
                entries_map[rel_f] = {"disk_sha256": _sha256_disk_file(abs_f)}
        if diff_text:
            entries_map["__diff_text__"] = {
                "diff_sha256": hashlib.sha256(diff_text.encode("utf-8", errors="replace")).hexdigest(),
            }

    canonical = {
        "scope": scope,
        "base_sha": base_sha,
        "head_sha": head_sha,
        "entries": {k: entries_map[k] for k in sorted(entries_map)},
    }
    digest = hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return digest, base_sha, head_sha


def compute_review_receipt_hmac(payload: Dict[str, Any], key: Optional[bytes] = None) -> str:
    """Computes canonical HMAC-SHA256 over security-critical UnifiedReviewReceiptDTO fields."""
    secret = key if key is not None else _get_receipt_hmac_key()
    canonical: Dict[str, Any] = {
        "verdict": payload.get("verdict"),
        "passed": payload.get("passed"),
        "target_scope": payload.get("target_scope"),
        "files_changed": payload.get("files_changed"),
        "must_fix_count": payload.get("must_fix_count"),
        "should_fix_count": payload.get("should_fix_count"),
        "nice_to_have_count": payload.get("nice_to_have_count"),
        "plan_reconciliation": payload.get("plan_reconciliation"),
        "solo_provenance": payload.get("solo_provenance"),
        "caller_compatibility": payload.get("caller_compatibility"),
    }
    is_v2 = (
        int(payload.get("receipt_version", 1) or 1) >= REVIEW_RECEIPT_VERSION
        or any(k in payload for k in ("receipt_version", "repo_identity", "base_sha", "head_sha", "snapshot_digest"))
    )
    if is_v2:
        canonical["receipt_version"] = payload.get("receipt_version", REVIEW_RECEIPT_VERSION)
        canonical["repo_identity"] = payload.get("repo_identity", "")
        canonical["base_sha"] = payload.get("base_sha", "")
        canonical["head_sha"] = payload.get("head_sha", "")
        canonical["snapshot_digest"] = payload.get("snapshot_digest", "")
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(secret, raw, hashlib.sha256).hexdigest()


def verify_review_receipt_hmac(payload: Dict[str, Any], key: Optional[bytes] = None) -> bool:
    """Verifies code_review_receipt.json HMAC using constant-time comparison."""
    if not isinstance(payload, dict):
        return False
    actual = payload.get("receipt_hmac")
    if not isinstance(actual, str) or len(actual) != 64:
        return False
    expected = compute_review_receipt_hmac(payload, key=key)
    return hmac.compare_digest(expected, actual)


def validate_ship_review_receipt_payload(
    data: Any,
    repo_root: str,
) -> Tuple[bool, Dict[str, Any]]:
    """Fail-closed validation of code_review_receipt.json schema, HMAC, repo identity, and live snapshot."""
    if not isinstance(data, dict):
        return False, {
            "passed": False,
            "verdict": "INVALID",
            "error": "Ship gate blocked: review receipt JSON root must be an object.",
        }

    verdict = data.get("verdict")
    passed_val = data.get("passed")
    must_fix = data.get("must_fix_count")
    receipt_version = data.get("receipt_version")
    repo_identity = data.get("repo_identity")
    target_scope = data.get("target_scope")
    snapshot_digest = data.get("snapshot_digest")

    if not isinstance(verdict, str) or not isinstance(passed_val, bool):
        return False, {
            "passed": False,
            "verdict": str(verdict) if verdict is not None else "INVALID",
            "error": "Ship gate blocked: invalid 'verdict' or 'passed' field types in review receipt.",
        }
    if not isinstance(must_fix, int) or isinstance(must_fix, bool):
        return False, {
            "passed": False,
            "verdict": verdict,
            "error": "Ship gate blocked: invalid 'must_fix_count' field type in review receipt.",
        }
    if not (verdict == "APPROVED" and passed_val is True and must_fix == 0):
        return False, {
            "passed": False,
            "verdict": verdict,
            "must_fix_count": must_fix,
            "error": (
                f"Ship gate blocked: /review receipt must be APPROVED with passed=true and 0 must_fix findings "
                f"(found verdict={verdict}, must_fix={must_fix})."
            ),
        }

    if not isinstance(receipt_version, int) or isinstance(receipt_version, bool) or receipt_version < REVIEW_RECEIPT_VERSION:
        return False, {
            "passed": False,
            "verdict": verdict,
            "must_fix_count": must_fix,
            "error": "Ship gate blocked: legacy or unversioned review receipt missing snapshot provenance; re-run /review.",
        }
    if not isinstance(target_scope, str) or not target_scope.strip():
        return False, {
            "passed": False,
            "verdict": verdict,
            "error": "Ship gate blocked: missing 'target_scope' in review receipt; re-run /review.",
        }
    if not isinstance(snapshot_digest, str) or len(snapshot_digest) != 64:
        return False, {
            "passed": False,
            "verdict": verdict,
            "error": "Ship gate blocked: missing or invalid 'snapshot_digest' in review receipt; re-run /review.",
        }
    if not isinstance(repo_identity, str) or len(repo_identity) != 64:
        return False, {
            "passed": False,
            "verdict": verdict,
            "error": "Ship gate blocked: missing or invalid 'repo_identity' in review receipt; re-run /review.",
        }

    expected_repo_id = compute_repo_identity_hash(repo_root)
    if not hmac.compare_digest(repo_identity, expected_repo_id):
        return False, {
            "passed": False,
            "verdict": verdict,
            "error": "Ship gate blocked: review receipt belongs to a different repository checkout; re-run /review.",
        }

    key = get_receipt_hmac_key_readonly(repo_root)
    if key is None or not verify_review_receipt_hmac(data, key=key):
        return False, {
            "passed": False,
            "verdict": verdict,
            "error": "Ship gate blocked: invalid or missing review receipt HMAC signature; re-run /review.",
        }

    live_digest, _, _ = compute_review_snapshot_digest(repo_root, target_scope=target_scope.strip())
    if not hmac.compare_digest(snapshot_digest, live_digest):
        return False, {
            "passed": False,
            "verdict": verdict,
            "error": "Ship gate blocked: workspace snapshot changed after /review; re-run /review.",
        }

    return True, {
        "passed": True,
        "verdict": verdict,
        "must_fix_count": must_fix,
        "receipt_version": receipt_version,
        "target_scope": target_scope,
        "snapshot_digest": snapshot_digest,
    }


def _atomic_write_json(path: str, payload: Dict[str, Any]) -> None:
    abs_path = os.path.abspath(path)
    parent = os.path.dirname(abs_path)
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".review_receipt_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_path, abs_path)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass
        raise


def sign_and_write_review_receipt(
    receipt_path: str,
    repo_root: str,
    verdict: str,
    passed: bool,
    target_scope: str,
    files_changed: int,
    must_fix_count: int,
    should_fix_count: int,
    nice_to_have_count: int,
    plan_reconciliation: Optional[PlanReconciliationDTO],
    solo_provenance: Optional[SoloProvenanceAuditDTO],
    caller_compatibility: CallerCompatibilityDTO,
    receipt_version: int = REVIEW_RECEIPT_VERSION,
    repo_identity: Optional[str] = None,
    base_sha: Optional[str] = None,
    head_sha: Optional[str] = None,
    snapshot_digest: Optional[str] = None,
) -> UnifiedReviewReceiptDTO:
    """Signs UnifiedReviewReceiptDTO with HMAC-SHA256 and atomically writes receipt_path."""
    eff_repo_id = repo_identity if repo_identity is not None else compute_repo_identity_hash(repo_root)
    if snapshot_digest is None or base_sha is None or head_sha is None:
        comp_digest, comp_base, comp_head = compute_review_snapshot_digest(repo_root, target_scope=target_scope)
        eff_digest = comp_digest if snapshot_digest is None else snapshot_digest
        eff_base = comp_base if base_sha is None else base_sha
        eff_head = comp_head if head_sha is None else head_sha
    else:
        eff_digest = snapshot_digest
        eff_base = base_sha
        eff_head = head_sha

    payload: Dict[str, Any] = {
        "receipt_version": receipt_version,
        "repo_identity": eff_repo_id,
        "base_sha": eff_base,
        "head_sha": eff_head,
        "snapshot_digest": eff_digest,
        "verdict": verdict,
        "passed": passed,
        "target_scope": target_scope,
        "files_changed": files_changed,
        "must_fix_count": must_fix_count,
        "should_fix_count": should_fix_count,
        "nice_to_have_count": nice_to_have_count,
        "plan_reconciliation": asdict(plan_reconciliation) if plan_reconciliation else None,
        "solo_provenance": asdict(solo_provenance) if solo_provenance else None,
        "caller_compatibility": asdict(caller_compatibility),
    }
    key = _get_receipt_hmac_key(repo_root)
    sig = compute_review_receipt_hmac(payload, key=key)
    payload["receipt_hmac"] = sig
    _atomic_write_json(receipt_path, payload)

    return UnifiedReviewReceiptDTO(
        verdict=verdict,
        passed=passed,
        target_scope=target_scope,
        files_changed=files_changed,
        must_fix_count=must_fix_count,
        should_fix_count=should_fix_count,
        nice_to_have_count=nice_to_have_count,
        plan_reconciliation=plan_reconciliation,
        solo_provenance=solo_provenance,
        caller_compatibility=caller_compatibility,
        receipt_hmac=sig,
        receipt_version=receipt_version,
        repo_identity=eff_repo_id,
        base_sha=eff_base,
        head_sha=eff_head,
        snapshot_digest=eff_digest,
    )

def certificate_archive_dir(root: Any, milestone: Any, policy: Any) -> Any:
    from pathlib import Path

    digest = policy["plan_digest"]
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}",digest):
        raise ValueError("Expected canonical plan digest")
    namespace = hashlib.sha256(json.dumps([digest, policy["run_id"]], separators=(",", ":")).encode()).hexdigest()
    if not re.fullmatch(r"[A-Za-z0-9_-]+",milestone) or type(policy["attempt"]) is not int or policy["attempt"] < 1:
        raise ValueError("Invalid archive scope")
    path = Path(root, "reports", "solo_receipts", "archive", namespace, milestone, str(policy["attempt"]))
    if os.name == "nt" and len(str(path.absolute())) >= 210:
        absolute = str(path.absolute())
        if not absolute.startswith("\\\\?\\"):
            absolute = "\\\\?\\UNC\\" + absolute[2:] if absolute.startswith("\\\\") else "\\\\?\\" + absolute
        return Path(absolute)
    return path


def _validate_strict_phase(phase: Any, body: Any, policy: Any, root: Any, snapshot: Any, red: Any) -> None:
    import tools.orchestration.solo_contracts as evidence
    from tools.lint.micro_mutator import audit_mutation_sample

    if phase == "red":
        if evidence.red_witness_verdict(policy, 1, body["outcomes"]) != "CERTIFIED_RED":
            raise ValueError("Red lacks required failure witnesses")
        inputs = evidence.scoped_test_inputs(str(root),policy)
        hashes = {os.path.normpath(path): digest for path, digest in evidence.certificate_input_hashes(root,inputs).items()}
        manifest = "".join(f"{path}:{hashes[path]}\n" for path in sorted(hashes))
        if hashlib.sha256(manifest.encode()).hexdigest() != body["identity"]["test_manifest_digest"]:
            raise ValueError("Test inputs changed after Red")
        return
    if (body["normalized_cmd"] != red["normalized_cmd"]
            or body["identity"]["test_manifest_digest"] != red["identity"]["test_manifest_digest"]):
        raise ValueError("Changed test manifest or command")
    if phase == "green":
        outcomes = body["outcomes"]
        if (set(outcomes) != set(policy["cases"]) or body["case_count"] != len(outcomes)
                or any(r.get("outcome") != "passed" or r.get("executions") != 1 for r in outcomes.values())
                or sorted(k for shard in body["executed_shards"] for k in shard) != sorted(outcomes)):
            raise ValueError("Green lacks complete shard outcomes")
    if phase == "mutation":
        raw = {name:{"mode":"DYNAMIC","scope_used":obj["scope"],"baseline_exit":obj["baseline_exit"],
                     "mutants":[dict(row,description=row["operator"]) for row in obj["rows"]]}
               for name,obj in body["sample"]["targets"].items()}
        sample = audit_mutation_sample(raw,policy["critical_faults"],body["threshold"])
        if not sample["passed"] or sample != body["sample"] or set(raw) != set(policy["targets"]):
            raise ValueError("Mutation counts, critical coverage or targets differ")
    if phase == "purple":
        checks = body["checks"]
        required = policy["purple_required"]
        if (not required or body["passed"] is not True or body["missing"]
                or any(checks[n]["outcome"] not in ("sampled","exhaustive")
                       or not checks[n]["required"] or checks[n]["witness_count"] < 1 for n in required)
                or any(row["input_digest"] != snapshot for row in checks.values())):
            raise ValueError("Purple lacks required checks")


def reconcile_certificate_chain(repo_root: Any, milestone: Any, plan_slug: Any=None) -> Any:
    """Independently validate the signed phase records for a single live candidate."""
    import tools.orchestration.solo_contracts as evidence
    from tools.orchestration.qa_event_stream import QaEventStream

    from pathlib import Path

    root = Path(repo_root)
    phase = "policy"
    try:
        policy = evidence.read_certificate_policy(evidence.certificate_policy_path(root, milestone), root)
        key = evidence.get_receipt_hmac_key_readonly(str(root))
        if not key:
            raise ValueError("Missing verification key")
        start = compute_review_snapshot_digest(str(root))
        repo = compute_repo_identity_hash(str(root))
        red_path = Path(evidence.resolve_red_receipt_path(str(root), milestone_id=milestone, plan_slug=plan_slug))
        journal = root / "reports" / "solo_receipts" / hashlib.sha256(policy["run_id"].encode()).hexdigest() / "events.jsonl"
        if "plan_digest" in policy:
            journal = certificate_archive_dir(root,milestone,policy).parent.parent / "events.jsonl"
        stream = QaEventStream(repo_root=str(root))
        first, seen = stream._inspect_certificates(journal, key)
        if not first["verified"]:
            raise ValueError("Corrupt certificate journal")
        red = None
        chain = {}
        parents: List[Any] = []
        for phase in ("red", "green", "mutation", "purple"):
            path = red_path if phase == "red" else red_path.with_name(f"{red_path.stem}.{phase}.json")
            if "plan_digest" in policy:
                path = certificate_archive_dir(root,milestone,policy) / (phase+".json")
            body = json.loads(path.read_bytes())
            if not evidence.verify_phase_receipt(body, key=key):
                raise ValueError("Invalid phase signature or historical format")
            identity = body["identity"]
            if (identity["phase"] != phase or identity["milestone_id"] != milestone
                    or identity["repo_identity"] != repo or identity["run_id"] != policy["run_id"]
                    or identity["attempt"] != policy["attempt"] or identity["base_sha"] != start[2]
                    or identity["policy_version"] != policy["policy_version"] or body["policy"] != policy
                    or body["target_paths"] != policy["targets"] or identity["parent_digests"] != parents
                    or body["status"] != "CERTIFIED_" + phase.upper()):
                raise ValueError("Scope, policy, verdict or parent differs")
            if phase != "red" and identity["snapshot_digest"] != start[0]:
                raise ValueError("Candidate snapshot changed")
            recorded = seen.get(json.dumps([milestone, phase, identity["attempt"]]))
            if not recorded or recorded[0] != {"digest":body["payload_digest"], "phase":phase}:
                raise ValueError("Receipt missing from verified journal")
            if phase == "red":
                red = body
            _validate_strict_phase(phase, body, policy, root, start[0], red)
            chain[phase] = body["payload_digest"]
            parents = [body["payload_digest"]]
        final, _ = stream._inspect_certificates(journal, key)
        if final != first or compute_review_snapshot_digest(str(root)) != start:
            raise ValueError("Evidence changed during reconciliation")
        return {"passed":True,"milestone":milestone,"plan_slug":plan_slug,"run_id":policy["run_id"],
                "attempt":policy["attempt"],"phases":chain,"snapshot_digest":start[0],
                "checkpoint":recorded[1]}
    except (ValueError, TypeError, KeyError, OSError, AttributeError) as err:
        return {"passed":False,"milestone":milestone,"phase":phase,"error":str(err)}


def verify_release_certificates(data: Any, repo_root: Any, requested_plan: Any=None) -> Any:
    """Re-read strict siblings and their approvals before release, using only existing keys."""
    from pathlib import Path
    from tools.orchestration.solo_contracts import certificate_policy_path, read_certificate_policy

    root = Path(repo_root)
    scope = data.get("plan_reconciliation") or {}
    chain = (data.get("solo_provenance") or {}).get("certificate_chain")
    try:
        plan_name = requested_plan or (scope.get("plan_path") if chain else None)
        nodes = {}
        digest = None
        slug = None
        if plan_name and (root/plan_name).is_file():
            plan = root/plan_name
            text = plan.read_text(encoding="utf8")
            nodes = parse_plan_to_dag(text,repo_root=repo_root).nodes
            digest = hashlib.sha256(plan.read_bytes()).hexdigest()
            slug = plan.stem if plan.stem.lower() != "implementation_plan" else None
        relevant = [m for m in nodes if certificate_policy_path(root,m)]
        if not chain and not relevant:
            return {"passed":True}
        if not isinstance(chain,dict) or not chain.get("passed"):
            raise ValueError("Missing strict review for the requested code certification")
        milestone = chain["milestone"]
        if plan_name and (not nodes or milestone not in nodes or len(relevant)!=len(nodes)):
            raise ValueError("Plan does not identify a complete set of certified milestones")
        verified = {}
        for node in list(nodes) or [milestone]:
            policy = read_certificate_policy(certificate_policy_path(root,node),root)
            current = reconcile_certificate_chain(repo_root,node,slug if nodes else chain.get("plan_slug"))
            if not current["passed"]:
                raise ValueError(f"{node} phase evidence refused: {current.get('phase')}: {current.get('error')}")
            approval = data
            if nodes:
                if policy.get("plan_digest") != digest:
                    raise ValueError("Plan digest differs from the signed policy")
                archive = certificate_archive_dir(root,node,policy)
                approval = json.loads((archive/"review.json").read_bytes())
                ok, reason = validate_ship_review_receipt_payload(approval,repo_root)
                if not ok:
                    raise ValueError(f"{node} approval refused: {reason.get('error')}")
            if (approval["solo_provenance"]["certificate_chain"] != current
                    or (node == milestone and data["receipt_hmac"] != approval["receipt_hmac"])):
                raise ValueError(f"Review does not match current {node} evidence")
            verified[node] = {"review_digest":approval["receipt_hmac"],"checkpoint":current["checkpoint"],
                              "phases":current["phases"]}
        return {"passed":True,"certificates":verified,"plan_digest":digest}
    except (OSError,KeyError,AttributeError,TypeError,ValueError) as err:
        return {"passed":False,"error":str(err)}

