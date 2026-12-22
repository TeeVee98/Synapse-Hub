# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Isolated 5-phase repair reproduction and verification with tri-state errors."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
import hashlib
from pathlib import Path
import shutil
import sqlite3
import tempfile
from typing import Any
import uuid

from tools.core import repair_memory
from tools.orchestration.qa_locator import (
    LocatorCandidate,
    apply_candidate_to_sandbox,
    verify_unchanged_assertions,
)

_NON_BUSINESS_NEG_PREFIXES = (
    "locatorerror",
    "timeouterror",
    "fixtureerror",
    "setuperror",
    "networkerror",
    "runnererror",
    "syntaxerror",
    "importerror",
)


@dataclass(frozen=True)
class RepairProof:
    """Verification proof requiring the intended business assertion failure on negative control."""

    revision: str
    control_digest: str
    accepted: bool
    reason: str = ""


class TrialOutcome(str, Enum):
    """Tri-state execution outcome preventing infra errors from mimicking failures."""

    PASS = "pass"
    FAIL = "fail"
    INFRA_ERROR = "infra_error"


@dataclass(frozen=True)
class TrialExecutionResult:
    """Result from one isolated trial phase inside a disposable fixture."""

    outcome: TrialOutcome
    failure_signature: str = ""
    duration_ms: int = 0
    reason: str = ""
    evidence_digest: str = ""


TrialRunner = Callable[[str, Path, Path, int], TrialExecutionResult]


@dataclass(frozen=True)
class RepairTrial:
    """Immutable verification record for an isolated locator repair attempt."""

    patch_hash: str
    reproduced: bool
    clean_runs: int
    verified: bool
    trial_id: str = ""
    target: str = ""
    expected_signature: str = ""
    reproduced_signature: str = ""
    neighbors_passed: bool = False
    negative_control_failed: bool = False
    infra_error: str | None = None
    original_tree_intact: bool = True
    cleaned_up: bool = True
    evidence_complete: bool = False
    repair_vote_recorded: bool = False
    reasons: tuple[str, ...] = ()


def _tree_digest(root: Path, exclude: frozenset[Path] = frozenset()) -> str:
    hasher = hashlib.sha256()
    resolved_root = root.resolve()
    if not resolved_root.is_dir():
        return hasher.hexdigest()
    entries = sorted(p for p in resolved_root.rglob("*") if p.is_file())
    for item in entries:
        rp = item.resolve()
        if rp in exclude or item.name.endswith((".lock", "-wal", "-shm", "-journal")):
            continue
        rel = rp.relative_to(resolved_root).as_posix()
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(item.read_bytes())
        hasher.update(b"\n")
    return hasher.hexdigest()


def _invoke_phase(
    runner: TrialRunner,
    phase: str,
    workspace: Path,
    data_dir: Path,
    timeout_s: int,
) -> TrialExecutionResult:
    data_dir.mkdir(parents=True, exist_ok=True)
    try:
        res = runner(phase, workspace, data_dir, timeout_s)
    except Exception as exc:
        detail = str(exc).strip()
        label = f"{exc.__class__.__name__}: {detail}" if detail else exc.__class__.__name__
        return TrialExecutionResult(outcome=TrialOutcome.INFRA_ERROR, reason=label)
    if not isinstance(res, TrialExecutionResult) or not isinstance(res.outcome, TrialOutcome):
        return TrialExecutionResult(outcome=TrialOutcome.INFRA_ERROR, reason="malformed_trial_result")
    return res


def verify_fail_to_pass_tristate(
    runner: TrialRunner,
    *,
    workspace: Path,
    expected_signature: str,
    data_dir: Path,
    timeout_s: int,
) -> dict[str, Any]:
    """Verify baseline failure reproduction with tri-state infrastructure error handling."""
    res = _invoke_phase(runner, "reproduce", workspace, data_dir, timeout_s)
    if res.outcome == TrialOutcome.INFRA_ERROR:
        return {
            "status": "INFRA_ERROR",
            "defect_reproduced": False,
            "repair_verified": False,
            "infra_error": res.reason or "infra_error",
            "failure_signature": "",
            "evidence_digest": res.evidence_digest,
        }
    if res.outcome == TrialOutcome.PASS:
        return {
            "status": "REJECTED_NO_FAILURE_REPRODUCED",
            "defect_reproduced": False,
            "repair_verified": False,
            "infra_error": None,
            "failure_signature": "",
            "evidence_digest": res.evidence_digest,
        }
    if res.failure_signature != expected_signature:
        return {
            "status": "REJECTED_SIGNATURE_MISMATCH",
            "defect_reproduced": False,
            "repair_verified": False,
            "infra_error": None,
            "failure_signature": res.failure_signature,
            "evidence_digest": res.evidence_digest,
        }
    return {
        "status": "FAIL_REPRODUCED",
        "defect_reproduced": True,
        "repair_verified": False,
        "infra_error": None,
        "failure_signature": res.failure_signature,
        "evidence_digest": res.evidence_digest,
    }


def _record_adr0079_vote(
    repair_db_path: Path | None,
    *,
    expected_signature: str,
    candidate: LocatorCandidate,
    trial_id: str,
    verified: bool,
) -> bool:
    if repair_db_path is None or not repair_memory.enabled():
        return False
    repair_db_path.parent.mkdir(parents=True, exist_ok=True)
    outcome = "pass" if verified else "fail"
    repair_memory.validate(expected_signature, candidate.target, candidate.new_locator, outcome, trial_id)
    with sqlite3.connect(repair_db_path) as conn:
        repair_memory.initialize(conn)
        recorded = repair_memory.record(
            conn,
            expected_signature,
            candidate.target,
            candidate.new_locator,
            outcome,
            trial_id,
            verified=verified,
        )
        conn.commit()
    return recorded


def _check_negative_control(
    neg: TrialExecutionResult,
    expected_negative_signature: str | None,
) -> tuple[bool, str | None]:
    if neg.outcome != TrialOutcome.FAIL:
        return False, "negative_control_passed_false_green"
    sig_lower = neg.failure_signature.strip().lower()
    if any(sig_lower.startswith(pfx) for pfx in _NON_BUSINESS_NEG_PREFIXES):
        return False, "negative_control_wrong_cause"
    if expected_negative_signature is not None and neg.failure_signature != expected_negative_signature:
        return False, "negative_control_wrong_cause"
    return True, None


def _run_phases(
    workspace: Path,
    data_root: Path,
    candidate: LocatorCandidate,
    expected_signature: str,
    runner: TrialRunner,
    timeout_s: int,
    *,
    expected_negative_signature: str | None = None,
) -> dict[str, Any]:
    state: dict[str, Any] = {
        "reproduced": False,
        "reproduced_signature": "",
        "clean_runs": 0,
        "neighbors_passed": False,
        "negative_control_failed": False,
        "infra_error": None,
        "digests": [],
        "reasons": [],
    }
    repro = verify_fail_to_pass_tristate(
        runner,
        workspace=workspace,
        expected_signature=expected_signature,
        data_dir=data_root / "reproduce",
        timeout_s=timeout_s,
    )
    state["digests"].append(repro.get("evidence_digest", ""))
    if repro["status"] == "INFRA_ERROR":
        state["infra_error"] = repro["infra_error"]
        state["reasons"].append("infra_error")
        return state
    if not repro["defect_reproduced"]:
        reason = "signature_mismatch" if repro["status"] == "REJECTED_SIGNATURE_MISMATCH" else "failure_not_reproduced"
        state["reproduced_signature"] = repro.get("failure_signature", "")
        state["reasons"].append(reason)
        return state
    state["reproduced"] = True
    state["reproduced_signature"] = repro["failure_signature"]

    try:
        apply_candidate_to_sandbox(workspace, candidate)
    except ValueError:
        state["reasons"].append("stale_source_digest")
        return state

    for idx, phase in enumerate(("verify_1", "verify_2"), start=1):
        res = _invoke_phase(runner, phase, workspace, data_root / phase, timeout_s)
        state["digests"].append(res.evidence_digest)
        if res.outcome == TrialOutcome.INFRA_ERROR:
            state["infra_error"] = res.reason or "infra_error"
            state["reasons"].append("infra_error")
            return state
        if res.outcome != TrialOutcome.PASS:
            state["reasons"].append("first_clean_run_failed" if idx == 1 else "second_clean_run_failed")
            return state
        state["clean_runs"] += 1

    nb = _invoke_phase(runner, "neighbors", workspace, data_root / "neighbors", timeout_s)
    state["digests"].append(nb.evidence_digest)
    if nb.outcome == TrialOutcome.INFRA_ERROR:
        state["infra_error"] = nb.reason or "infra_error"
        state["reasons"].append("infra_error")
        return state
    if nb.outcome != TrialOutcome.PASS:
        state["reasons"].append("neighbors_failed")
        return state
    state["neighbors_passed"] = True

    neg = _invoke_phase(runner, "negative_control", workspace, data_root / "negative_control", timeout_s)
    state["digests"].append(neg.evidence_digest)
    if neg.outcome == TrialOutcome.INFRA_ERROR:
        state["infra_error"] = neg.reason or "infra_error"
        state["reasons"].append("infra_error")
        return state
    ok_neg, neg_err = _check_negative_control(neg, expected_negative_signature)
    if not ok_neg:
        state["reasons"].append(neg_err or "negative_control_wrong_cause")
        return state
    state["negative_control_failed"] = True
    return state


def _execute_sandbox_copy(
    project_root: Path,
    candidate: LocatorCandidate,
    expected_signature: str,
    trial_runner: TrialRunner,
    timeout_s: int,
    wal_path: Path | None,
    expected_negative_signature: str | None,
) -> tuple[dict[str, Any], bool]:
    trial_base = Path(tempfile.mkdtemp(prefix="synapse-qa-repair-"))
    workspace = trial_base / "workspace"
    data_root = trial_base / "data"
    state: dict[str, Any] = {
        "reproduced": False, "reproduced_signature": "", "clean_runs": 0,
        "neighbors_passed": False, "negative_control_failed": False,
        "infra_error": None, "digests": [], "reasons": [],
    }
    try:
        from tools.heal.reversible_sandbox import ExecutionSandbox

        with ExecutionSandbox(
            auto_rollback_on_exit=True,
            wal_path=str(wal_path) if wal_path is not None else None,
            sandbox_root=str(trial_base),
        ) as sbx:
            sbx.record_mutation("FS_DIR", str(workspace), f"DIR_DELETE:{workspace}")
            sbx.record_mutation("FS_DIR", str(data_root), f"DIR_DELETE:{data_root}")
            shutil.copytree(project_root, workspace)
            data_root.mkdir(parents=True, exist_ok=True)
            state = _run_phases(
                workspace, data_root, candidate, expected_signature, trial_runner, timeout_s,
                expected_negative_signature=expected_negative_signature,
            )
    finally:
        cleaned_up = (not workspace.exists()) and (not data_root.exists())
        shutil.rmtree(trial_base, ignore_errors=True)
    return state, cleaned_up


def _finalize_repair_trial(
    state: dict[str, Any],
    *,
    eff_trial_id: str,
    candidate: LocatorCandidate,
    expected_signature: str,
    original_tree_intact: bool,
    cleaned_up: bool,
    repair_db_path: Path | None,
) -> RepairTrial:
    if not original_tree_intact:
        state["reasons"].append("original_tree_modified")
    if not cleaned_up:
        state["reasons"].append("cleanup_incomplete")
    digests: list[str] = state["digests"]
    all_digests_present = bool(digests) and all(isinstance(d, str) and d.strip() for d in digests)
    ran_all_five = len(digests) == 5
    evidence_complete = all_digests_present and (state["infra_error"] is None)
    verified = (
        state["reproduced"]
        and state["clean_runs"] == 2
        and state["neighbors_passed"]
        and state["negative_control_failed"]
        and state["infra_error"] is None
        and original_tree_intact
        and cleaned_up
        and evidence_complete
        and ran_all_five
    )
    if not all_digests_present and state["infra_error"] is None:
        state["reasons"].append("incomplete_evidence")
    reasons = tuple(state["reasons"]) if state["reasons"] else (("verified_isolated_repair",) if verified else ())
    vote_recorded = False
    blocked_vote_reasons = ("negative_control_wrong_cause", "business_assertion_modified", "stale_source_digest")
    if (
        evidence_complete
        and original_tree_intact
        and cleaned_up
        and not any(r in blocked_vote_reasons for r in state["reasons"])
    ):
        vote_recorded = _record_adr0079_vote(
            repair_db_path, expected_signature=expected_signature,
            candidate=candidate, trial_id=eff_trial_id, verified=verified,
        )
    return RepairTrial(
        patch_hash=candidate.patch_hash, reproduced=state["reproduced"], clean_runs=state["clean_runs"],
        verified=verified, trial_id=eff_trial_id, target=candidate.target,
        expected_signature=expected_signature, reproduced_signature=state["reproduced_signature"],
        neighbors_passed=state["neighbors_passed"], negative_control_failed=state["negative_control_failed"],
        infra_error=state["infra_error"], original_tree_intact=original_tree_intact,
        cleaned_up=cleaned_up, evidence_complete=evidence_complete,
        repair_vote_recorded=vote_recorded, reasons=reasons,
    )


def run_isolated_repair_trial(
    project_root: Path,
    candidate: LocatorCandidate,
    *,
    expected_signature: str,
    trial_runner: TrialRunner,
    timeout_s: int = 60,
    trial_id: str | None = None,
    repair_db_path: Path | None = None,
    wal_path: Path | None = None,
    expected_negative_signature: str | None = None,
    before_test_src: str | None = None,
    after_test_src: str | None = None,
) -> RepairTrial:
    """Copy fixture into an isolated sandbox and run the 5-phase verification protocol."""
    if not isinstance(expected_signature, str) or not expected_signature.strip():
        raise ValueError("expected_signature must be a non-empty string")
    if timeout_s <= 0:
        raise ValueError("timeout_s must be positive")
    eff_trial_id = trial_id or f"trial-{uuid.uuid4().hex[:12]}"
    if not candidate.eligible:
        return RepairTrial(
            patch_hash=candidate.patch_hash, reproduced=False, clean_runs=0, verified=False,
            trial_id=eff_trial_id, target=candidate.target, expected_signature=expected_signature,
            reasons=("candidate_ineligible", *candidate.reasons),
        )
    if before_test_src is not None and after_test_src is not None:
        if not verify_unchanged_assertions(before_test_src, after_test_src):
            return RepairTrial(
                patch_hash=candidate.patch_hash, reproduced=False, clean_runs=0, verified=False,
                trial_id=eff_trial_id, target=candidate.target, expected_signature=expected_signature,
                reasons=("business_assertion_modified",),
            )
    excluded = frozenset(p.resolve() for p in (repair_db_path, wal_path) if p is not None)
    before_tree = _tree_digest(project_root, excluded)
    state, cleaned_up = _execute_sandbox_copy(
        project_root, candidate, expected_signature, trial_runner, timeout_s, wal_path, expected_negative_signature
    )
    original_tree_intact = _tree_digest(project_root, excluded) == before_tree
    return _finalize_repair_trial(
        state, eff_trial_id=eff_trial_id, candidate=candidate,
        expected_signature=expected_signature, original_tree_intact=original_tree_intact,
        cleaned_up=cleaned_up, repair_db_path=repair_db_path,
    )


def recover_crashed_trials(wal_path: Path) -> list[dict[str, Any]]:
    """Recover and delete leftover trial directories recorded in a WAL journal."""
    from tools.heal.reversible_sandbox import ExecutionSandbox

    return ExecutionSandbox.recover_from_wal(wal_path=str(wal_path), silent=True)
