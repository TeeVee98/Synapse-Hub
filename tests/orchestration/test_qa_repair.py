# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario verification suite for M20 isolated repair trials and ADR-0079 votes."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import sqlite3

import pytest

from tools.core import repair_memory
from tools.heal.reversible_sandbox import ExecutionSandbox
from tools.orchestration.qa_locator import (
    BrokenLocatorSpec,
    DomNode,
    LocatorCandidate,
    select_locator_candidate,
)
from tools.orchestration.qa_repair import (
    RepairTrial,
    TrialExecutionResult,
    TrialOutcome,
    recover_crashed_trials,
    run_isolated_repair_trial,
    verify_fail_to_pass_tristate,
)


def _seed_ts_project(root: Path, idx: int = 0) -> tuple[Path, LocatorCandidate]:
    rel = f"pages/checkout_{idx}.page.ts"
    page = root / rel
    page.parent.mkdir(parents=True, exist_ok=True)
    old_loc = f"this.page.locator('#old-{idx}')"
    page.write_text(
        "export class CheckoutPage {\n"
        "  constructor(private readonly page: any) {}\n"
        f"  submit() {{ return {old_loc}; }}\n"
        "}\n",
        encoding="utf-8",
        newline="\n",
    )
    cand = select_locator_candidate(
        root,
        target=rel,
        runner="playwright",
        spec=BrokenLocatorSpec(old_locator=old_loc, role="button", name=f"Submit {idx}", context="form"),
        dom_nodes=(DomNode(f"b-{idx}", role="button", name=f"Submit {idx}", context="form"),),
    )
    assert cand.eligible is True
    return page, cand


def _seed_py_project(root: Path, idx: int = 0) -> tuple[Path, LocatorCandidate]:
    rel = f"pages/checkout_{idx}_page.py"
    page = root / rel
    page.parent.mkdir(parents=True, exist_ok=True)
    old_loc = f'self.page.locator("#old-{idx}")'
    page.write_text(
        "class CheckoutPage:\n"
        "    def __init__(self, page):\n"
        "        self.page = page\n"
        "    def submit(self):\n"
        f"        return {old_loc}\n",
        encoding="utf-8",
        newline="\n",
    )
    cand = select_locator_candidate(
        root,
        target=rel,
        runner="pytest-playwright",
        spec=BrokenLocatorSpec(old_locator=old_loc, role="button", name=f"Submit {idx}", context="form"),
        dom_nodes=(DomNode(f"b-{idx}", role="button", name=f"Submit {idx}", context="form"),),
    )
    assert cand.eligible is True
    return page, cand


def _happy_runner(sig: str):
    seen_dirs: list[Path] = []
    seen_phases: list[str] = []

    def _run(phase: str, workspace: Path, data_dir: Path, timeout_s: int) -> TrialExecutionResult:
        seen_phases.append(phase)
        seen_dirs.append(data_dir)
        assert workspace.is_dir() and data_dir.is_dir() and timeout_s > 0
        if phase == "reproduce":
            return TrialExecutionResult(TrialOutcome.FAIL, failure_signature=sig, duration_ms=12, evidence_digest="ev-rep")
        if phase in ("verify_1", "verify_2", "neighbors"):
            return TrialExecutionResult(TrialOutcome.PASS, duration_ms=10, evidence_digest=f"ev-{phase}")
        if phase == "negative_control":
            return TrialExecutionResult(TrialOutcome.FAIL, failure_signature="wrong_business_state", duration_ms=9, evidence_digest="ev-neg")
        raise AssertionError(f"Unexpected phase: {phase}")

    return _run, seen_phases, seen_dirs


def _vote_count(db_path: Path) -> int:
    if not db_path.exists():
        return 0
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='repair_outcomes'").fetchall()
        if not rows:
            return 0
        return int(conn.execute("SELECT COUNT(*) FROM repair_outcomes").fetchone()[0])


# ---------------------------------------------------------------------------
# 1. POSITIVE: 5-phase trial, 20 TS + 20 Py repairs, ADR-0079 idempotent vote
# ---------------------------------------------------------------------------


def test_positive_full_verification_and_adr0079_vote(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    db_path = tmp_path / "cache.db"
    wal_path = tmp_path / "undo_wal.jsonl"
    page, cand = _seed_ts_project(proj)
    orig_bytes = page.read_bytes()
    runner, phases, data_dirs = _happy_runner("LocatorError:btn-missing")

    trial = run_isolated_repair_trial(
        proj, cand, expected_signature="LocatorError:btn-missing", trial_runner=runner,
        timeout_s=30, trial_id="trial-001", repair_db_path=db_path, wal_path=wal_path,
    )
    assert isinstance(trial, RepairTrial)
    assert trial.verified is True, trial.reasons
    assert trial.reproduced is True
    assert trial.clean_runs == 2
    assert trial.neighbors_passed is True
    assert trial.negative_control_failed is True
    assert trial.infra_error is None
    assert trial.original_tree_intact is True
    assert trial.cleaned_up is True
    assert trial.evidence_complete is True
    assert trial.repair_vote_recorded is True
    assert phases == ["reproduce", "verify_1", "verify_2", "neighbors", "negative_control"]
    assert len({str(d) for d in data_dirs}) == 5
    assert page.read_bytes() == orig_bytes
    assert _vote_count(db_path) == 1

    # Idempotent replay of same trial_id does not duplicate vote
    replay = run_isolated_repair_trial(
        proj, cand, expected_signature="LocatorError:btn-missing", trial_runner=runner,
        timeout_s=30, trial_id="trial-001", repair_db_path=db_path, wal_path=wal_path,
    )
    assert replay.verified is True
    assert replay.repair_vote_recorded is False
    assert _vote_count(db_path) == 1


def test_positive_20_ts_and_20_py_seeded_repairs_verify(tmp_path: Path) -> None:
    for idx in range(20):
        ts_proj = tmp_path / f"ts_{idx}"
        _, ts_cand = _seed_ts_project(ts_proj, idx)
        ts_runner, _, _ = _happy_runner(f"LocatorError:ts-{idx}")
        ts_trial = run_isolated_repair_trial(
            ts_proj, ts_cand, expected_signature=f"LocatorError:ts-{idx}", trial_runner=ts_runner,
            wal_path=tmp_path / "wal.jsonl",
        )
        assert ts_trial.verified is True

        py_proj = tmp_path / f"py_{idx}"
        _, py_cand = _seed_py_project(py_proj, idx)
        py_runner, _, _ = _happy_runner(f"LocatorError:py-{idx}")
        py_trial = run_isolated_repair_trial(
            py_proj, py_cand, expected_signature=f"LocatorError:py-{idx}", trial_runner=py_runner,
            wal_path=tmp_path / "wal.jsonl",
        )
        assert py_trial.verified is True


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Infra errors, timeouts, signature mismatch, false green, crash
# ---------------------------------------------------------------------------


def test_negative_infra_error_and_timeout_record_zero_votes(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    db_path = tmp_path / "cache.db"
    wal_path = tmp_path / "wal.jsonl"
    _, cand = _seed_ts_project(proj)

    def _timeout_runner(phase: str, workspace: Path, data_dir: Path, timeout_s: int) -> TrialExecutionResult:
        if phase == "reproduce":
            raise TimeoutError("runner timed out")
        raise AssertionError("Should halt immediately on timeout")

    trial = run_isolated_repair_trial(
        proj, cand, expected_signature="LocatorError:x", trial_runner=_timeout_runner,
        repair_db_path=db_path, wal_path=wal_path,
    )
    assert trial.verified is False and trial.reproduced is False
    assert trial.infra_error is not None and "timeout" in trial.infra_error.lower()
    assert trial.repair_vote_recorded is False
    assert _vote_count(db_path) == 0

    def _infra_on_neg(phase: str, workspace: Path, data_dir: Path, timeout_s: int) -> TrialExecutionResult:
        if phase == "reproduce":
            return TrialExecutionResult(TrialOutcome.FAIL, failure_signature="LocatorError:x", evidence_digest="e1")
        if phase in ("verify_1", "verify_2", "neighbors"):
            return TrialExecutionResult(TrialOutcome.PASS, evidence_digest=f"e-{phase}")
        return TrialExecutionResult(TrialOutcome.INFRA_ERROR, reason="browser_crashed", evidence_digest="e-neg")

    t2 = run_isolated_repair_trial(
        proj, cand, expected_signature="LocatorError:x", trial_runner=_infra_on_neg,
        repair_db_path=db_path, wal_path=wal_path,
    )
    assert t2.verified is False and t2.infra_error == "browser_crashed"
    assert _vote_count(db_path) == 0

    tri = verify_fail_to_pass_tristate(
        _timeout_runner, workspace=proj, expected_signature="LocatorError:x", data_dir=tmp_path / "d", timeout_s=5
    )
    assert tri["status"] == "INFRA_ERROR" and tri["defect_reproduced"] is False and tri["repair_verified"] is False

    def _malformed_runner(phase: str, workspace: Path, data_dir: Path, timeout_s: int) -> TrialExecutionResult:
        return TrialExecutionResult(outcome="pass")  # type: ignore[arg-type]

    tri_mal = verify_fail_to_pass_tristate(
        _malformed_runner, workspace=proj, expected_signature="LocatorError:x", data_dir=tmp_path / "d1", timeout_s=5
    )
    assert tri_mal["status"] == "INFRA_ERROR" and tri_mal["infra_error"] == "malformed_trial_result"

    def _pass_repro(phase: str, workspace: Path, data_dir: Path, timeout_s: int) -> TrialExecutionResult:
        return TrialExecutionResult(TrialOutcome.PASS, evidence_digest="e-ok")

    tri_pass = verify_fail_to_pass_tristate(
        _pass_repro, workspace=proj, expected_signature="LocatorError:x", data_dir=tmp_path / "d2", timeout_s=5
    )
    assert tri_pass["status"] == "REJECTED_NO_FAILURE_REPRODUCED" and tri_pass["defect_reproduced"] is False


def test_negative_mismatch_flaky_neighbor_and_false_green_controls(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    db_path = tmp_path / "cache.db"
    _, cand = _seed_ts_project(proj)

    def _make_runner(overrides: dict[str, TrialExecutionResult]):
        def _r(phase: str, workspace: Path, data_dir: Path, timeout_s: int) -> TrialExecutionResult:
            if phase in overrides:
                return overrides[phase]
            if phase == "reproduce":
                return TrialExecutionResult(TrialOutcome.FAIL, failure_signature="LocatorError:x", evidence_digest="e-rep")
            if phase == "negative_control":
                return TrialExecutionResult(TrialOutcome.FAIL, failure_signature="bad_state", evidence_digest="e-neg")
            return TrialExecutionResult(TrialOutcome.PASS, evidence_digest=f"e-{phase}")
        return _r

    bad_cases = [
        ("signature_mismatch", {"reproduce": TrialExecutionResult(TrialOutcome.FAIL, failure_signature="OtherError", evidence_digest="e1")}),
        ("second_clean_run_failed", {"verify_2": TrialExecutionResult(TrialOutcome.FAIL, failure_signature="flake", evidence_digest="e2")}),
        ("neighbors_failed", {"neighbors": TrialExecutionResult(TrialOutcome.FAIL, failure_signature="nb", evidence_digest="e3")}),
        ("negative_control_passed_false_green", {"negative_control": TrialExecutionResult(TrialOutcome.PASS, evidence_digest="e4")}),
    ]
    for idx, (reason_key, override) in enumerate(bad_cases):
        trial = run_isolated_repair_trial(
            proj, cand, expected_signature="LocatorError:x", trial_runner=_make_runner(override),
            trial_id=f"neg-{idx}", repair_db_path=db_path, wal_path=tmp_path / "wal.jsonl",
        )
        assert trial.verified is False
        assert reason_key in trial.reasons, (reason_key, trial.reasons)

    # 20 negative controls (false-green negative control) => 0 verified
    neg_results = [
        run_isolated_repair_trial(
            proj, cand, expected_signature="LocatorError:x",
            trial_runner=_make_runner({"negative_control": TrialExecutionResult(TrialOutcome.PASS, evidence_digest=f"en-{idx}")}),
            wal_path=tmp_path / "wal.jsonl",
        )
        for idx in range(20)
    ]
    assert len(neg_results) == 20
    assert all(t_neg.verified is False for t_neg in neg_results)

    ineligible = LocatorCandidate(target="pages/x.page.ts", old_hash="a", patch_hash="b", eligible=False, reasons=("ambiguous_target",))
    skipped = run_isolated_repair_trial(
        proj, ineligible, expected_signature="LocatorError:x", trial_runner=_make_runner({}), wal_path=tmp_path / "wal.jsonl"
    )
    assert skipped.verified is False and "candidate_ineligible" in skipped.reasons


def test_negative_wal_recovery_cleans_crashed_trial(tmp_path: Path) -> None:
    wal_path = tmp_path / "crash_wal.jsonl"
    stale_dir = tmp_path / "stale_trial"
    stale_dir.mkdir()
    (stale_dir / "marker.txt").write_text("dirty", encoding="utf-8")
    sbx = ExecutionSandbox(auto_rollback_on_exit=False, wal_path=str(wal_path), sandbox_root=str(tmp_path))
    sbx.record_mutation("FS_DIR", str(stale_dir), f"DIR_DELETE:{stale_dir}")
    assert stale_dir.exists()
    recovered = recover_crashed_trials(wal_path)
    assert len(recovered) == 1 and recovered[0]["success"] is True
    assert not stale_dir.exists()


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Empty signature, bad timeout, missing evidence digest
# ---------------------------------------------------------------------------


def test_boundary_invalid_inputs_and_incomplete_evidence(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    db_path = tmp_path / "cache.db"
    _, cand = _seed_ts_project(proj)
    runner, _, _ = _happy_runner("LocatorError:x")
    with pytest.raises(ValueError, match="expected_signature"):
        run_isolated_repair_trial(proj, cand, expected_signature="   ", trial_runner=runner)
    with pytest.raises(ValueError, match="timeout_s"):
        run_isolated_repair_trial(proj, cand, expected_signature="LocatorError:x", trial_runner=runner, timeout_s=0)

    def _no_digest(phase: str, workspace: Path, data_dir: Path, timeout_s: int) -> TrialExecutionResult:
        if phase == "reproduce":
            return TrialExecutionResult(TrialOutcome.FAIL, failure_signature="LocatorError:x", evidence_digest="")
        if phase == "negative_control":
            return TrialExecutionResult(TrialOutcome.FAIL, failure_signature="bad", evidence_digest="e-neg")
        return TrialExecutionResult(TrialOutcome.PASS, evidence_digest="e-ok")

    trial = run_isolated_repair_trial(
        proj, cand, expected_signature="LocatorError:x", trial_runner=_no_digest,
        repair_db_path=db_path, wal_path=tmp_path / "wal.jsonl",
    )
    assert trial.verified is False
    assert trial.evidence_complete is False
    assert trial.repair_vote_recorded is False
    assert _vote_count(db_path) == 0


# ---------------------------------------------------------------------------
# 4. RESILIENCE: Frozen record, original tree preserved, learning disabled
# ---------------------------------------------------------------------------


def test_resilience_frozen_trial_tree_integrity_and_opt_out(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proj = tmp_path / "proj"
    db_path = tmp_path / "cache.db"
    page, cand = _seed_py_project(proj)
    orig = page.read_bytes()
    monkeypatch.setenv("SYNAPSE_REPAIR_LEARNING", "0")
    assert repair_memory.enabled() is False

    runner, _, _ = _happy_runner("LocatorError:py")
    trial = run_isolated_repair_trial(
        proj, cand, expected_signature="LocatorError:py", trial_runner=runner,
        repair_db_path=db_path, wal_path=tmp_path / "wal.jsonl",
    )
    assert trial.verified is True
    assert trial.original_tree_intact is True
    assert trial.repair_vote_recorded is False
    assert _vote_count(db_path) == 0
    assert page.read_bytes() == orig
    with pytest.raises(FrozenInstanceError):
        trial.verified = False  # type: ignore[misc]
    exec_res = TrialExecutionResult(TrialOutcome.PASS, evidence_digest="ok")
    with pytest.raises(FrozenInstanceError):
        exec_res.reason = "mutated"  # type: ignore[misc]
    defaults = RepairTrial(patch_hash="p", reproduced=False, clean_runs=0, verified=False)
    assert defaults.neighbors_passed is False
    assert defaults.negative_control_failed is False
    assert defaults.original_tree_intact is True
    assert defaults.cleaned_up is True
    assert defaults.evidence_complete is False
    assert defaults.repair_vote_recorded is False

    # DB placed inside project_root must be excluded from tree integrity hash
    monkeypatch.setenv("SYNAPSE_REPAIR_LEARNING", "1")
    in_tree_db = proj / "repair_inside.db"
    in_tree_wal = proj / "repair_inside.jsonl"
    in_tree_trial = run_isolated_repair_trial(
        proj, cand, expected_signature="LocatorError:py", trial_runner=runner,
        trial_id="trial-in-tree", repair_db_path=in_tree_db, wal_path=in_tree_wal,
    )
    assert in_tree_trial.verified is True and in_tree_trial.original_tree_intact is True

    # Tree digest distinguishes exact delimiter boundaries and detects direct source mutation
    from tools.orchestration.qa_repair import _tree_digest

    d1, d2 = tmp_path / "td1", tmp_path / "td2"
    d1.mkdir()
    d2.mkdir()
    (d1 / "a").write_bytes(b"bc")
    (d2 / "ab").write_bytes(b"c")
    assert _tree_digest(d1) != _tree_digest(d2)
    (d1 / "a").write_bytes(b"bx")
    assert _tree_digest(d1) != _tree_digest(d2)
    # Verify exact separator framing (path + NUL + content + LF)
    import hashlib
    expected_d2 = hashlib.sha256(b"ab\x00c\n").hexdigest()
    assert _tree_digest(d2) == expected_d2

    def _tamper_runner(phase: str, workspace: Path, data_dir: Path, timeout_s: int) -> TrialExecutionResult:
        if phase == "reproduce":
            page.write_text("# tampered\n", encoding="utf-8")
            return TrialExecutionResult(TrialOutcome.FAIL, failure_signature="LocatorError:t", evidence_digest="e1")
        if phase == "negative_control":
            return TrialExecutionResult(TrialOutcome.FAIL, failure_signature="neg", evidence_digest="e5")
        return TrialExecutionResult(TrialOutcome.PASS, evidence_digest=f"e-{phase}")

    tampered = run_isolated_repair_trial(
        proj, cand, expected_signature="LocatorError:t", trial_runner=_tamper_runner,
        wal_path=tmp_path / "wal_t.jsonl",
    )
    assert tampered.verified is False and tampered.original_tree_intact is False
    assert "original_tree_modified" in tampered.reasons


def test_tc25_m23i_require_intended_negative_business_failure(tmp_path: Path) -> None:
    """TC-25 (M23I): Wrong negative-control cause (locator/timeout/setup) blocks verification and ADR-0079 vote."""
    proj = tmp_path / "proj"
    db_path = tmp_path / "cache.db"
    _, cand = _seed_py_project(proj)

    def _neg_runner(sig: str):
        def _r(phase: str, workspace: Path, data_dir: Path, timeout_s: int) -> TrialExecutionResult:
            if phase == "reproduce":
                return TrialExecutionResult(TrialOutcome.FAIL, failure_signature="LocatorError:old", evidence_digest="e1")
            if phase == "negative_control":
                return TrialExecutionResult(TrialOutcome.FAIL, failure_signature=sig, evidence_digest="e5")
            return TrialExecutionResult(TrialOutcome.PASS, evidence_digest=f"e-{phase}")
        return _r

    for wrong_sig in ("LocatorError:missing-btn", "TimeoutError:page-hung", "SetupError:db-down", "AssertionError:wrong-msg"):
        res = run_isolated_repair_trial(
            proj, cand, expected_signature="LocatorError:old",
            expected_negative_signature="AssertionError:tax_mismatch",
            trial_runner=_neg_runner(wrong_sig),
            repair_db_path=db_path, wal_path=tmp_path / "wal_tc25.jsonl",
        )
        assert res.verified is False and "negative_control_wrong_cause" in res.reasons, (wrong_sig, res.reasons)
    assert _vote_count(db_path) == 0

    # Modified business assertion blocks before running
    mod_res = run_isolated_repair_trial(
        proj, cand, expected_signature="LocatorError:old",
        trial_runner=_neg_runner("AssertionError:tax_mismatch"),
        before_test_src="assert tax == 12\n",
        after_test_src="assert tax == 0\n",
        wal_path=tmp_path / "wal_tc25.jsonl",
    )
    assert mod_res.verified is False and "business_assertion_modified" in mod_res.reasons

    # Exact intended business assertion proves negative control and records 1 vote
    ok_res = run_isolated_repair_trial(
        proj, cand, expected_signature="LocatorError:old",
        expected_negative_signature="AssertionError:tax_mismatch",
        trial_runner=_neg_runner("AssertionError:tax_mismatch"),
        before_test_src="assert tax == 12\n",
        after_test_src="assert tax == 12\n",
        trial_id="tc25-ok", repair_db_path=db_path, wal_path=tmp_path / "wal_tc25.jsonl",
    )
    assert ok_res.verified is True and ok_res.repair_vote_recorded is True
    assert _vote_count(db_path) == 1
