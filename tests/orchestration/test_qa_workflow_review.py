# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Acceptance contract for M16B read-only QA review evidence attachment in /review."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from tools.orchestration import qa_platform as qp
from tools.orchestration import qa_workflow_bridge as bridge
from tools.orchestration import senior_code_review as scr
from tools.orchestration.qa_case import canonical_project_id


def _require_m16b() -> None:
    for sym in ("ReviewAttachment", "collect_qa_review_attachment"):
        assert hasattr(scr, sym), f"senior_code_review.{sym} not implemented yet"


def _snapshot_tree(root: Path) -> dict[str, bytes]:
    syn = root / ".synapse"
    if not syn.exists():
        return {}
    return {
        str(p.relative_to(root).as_posix()): p.read_bytes()
        for p in sorted(syn.rglob("*"))
        if p.is_file()
    }


def _seed_qa_run(
    root: Path,
    *,
    status: str = "passed",
    env: str = "linux-py312",
    project_override: str | None = None,
    binding_scope: dict[str, Any] | None = None,
    test_body: str = "def test_ok() -> None: assert 1 == 1\n",
) -> dict[str, Any]:
    test_file = root / "tests" / "test_app.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(test_body, encoding="utf-8")
    file_sha = hashlib.sha256(test_file.read_bytes()).hexdigest()
    proj = project_override or canonical_project_id(root)
    started_ns = 1700000000000016200
    binding_digest = bridge.compute_binding_digest(binding_scope) if binding_scope else "bind-m16b"
    outcome = "failed" if status == "failed" else "passed"
    is_blocked = status == "blocked"
    report: dict[str, Any] = {
        "schema": 2,
        "project": proj,
        "started_ns": started_ns,
        "started_utc": "2026-12-22T07:20:00Z",
        "env": env,
        "revision": "rev-m16b",
        "producer": "local",
        "trust": "local",
        "phase": "run",
        "purpose": "verification",
        "receipt_ref": "",
        "binding_digest": binding_digest,
        "exclude_from_product_stats": False,
        "status": status,
        "counts": {
            "passed": 1 if status == "passed" else 0,
            "failed": 1 if status == "failed" else 0,
            "skipped": 0,
        },
        "results": [{
            "path": "tests/test_app.py",
            "engine": "pytest",
            "sha256": file_sha,
            "previous_status": "",
            "previous_run": "",
            "priority": 0,
            "reasons": [],
            "status": status,
            "exit_code": 2 if is_blocked else (0 if status == "passed" else 1),
            "trend": "first_run",
            "duration_ms": 15,
            **({"reason": "timeout"} if is_blocked else {}),
            "cases": [] if is_blocked else [{"name": "test_ok", "status": outcome}],
            "attempts": [] if is_blocked else [{
                "case_id": "case_app_1",
                "name": "test_ok",
                "suite": "tests.test_app",
                "param_token": "",
                "attempt": 1,
                "outcome": outcome,
                "duration_ms": 10,
                "ordinal": 1,
                "error_kind": "" if status == "passed" else "AssertionError",
            }],
            "signals": [] if status != "failed" else [{
                "case_id": "case_app_1",
                "family": "AssertionError",
                "frame_hash": "1234567890abcdef",
                "env": env,
                "frame_token": "src/app.py:calc",
                "locator_fingerprint": "unknown",
                "env_health": "ok",
                "request_signature": "unknown",
                "assertion_signature": "equality_mismatch",
                "step_token": "calc",
                "component": "app",
            }],
        }],
    }
    clean = {k: v for k, v in report.items() if k != "payload_digest"}
    report["payload_digest"] = hashlib.sha256(
        json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    raw = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    run_id = f"{started_ns}-{hashlib.sha256(raw).hexdigest()[:20]}"
    store = root / ".synapse/runtime/qa"
    store.mkdir(parents=True, exist_ok=True)
    (store / f"{run_id}.json").write_bytes(raw)
    return {"run_id": run_id, "project": proj, "binding_digest": binding_digest, "test_path": "tests/test_app.py"}


def _scope_for(root: Path, *, env: str = "linux-py312", worktree_digest: str = "wt-1") -> dict[str, Any]:
    return {
        "project": canonical_project_id(root),
        "revision": "rev-m16b",
        "worktree_digest": worktree_digest,
        "env": env,
        "runner_version": "pytest-8",
        "config_digest": "cfg-1",
        "fixture_revision": "fix-1",
        "selection": ["tests/test_app.py"],
        "trust": "local",
        "policy_digest": "pol-1",
    }


def test_positive_matching_run_cited_once_and_confirmed_debug_notes_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _require_m16b()
    scope = _scope_for(tmp_path)
    seeded = _seed_qa_run(tmp_path, status="failed", binding_scope=scope)
    # Record one trusted confirmed /debug note and one untrusted proposal
    qp.record_triage(
        tmp_path,
        seeded["run_id"],
        test=seeded["test_path"],
        case_id="case_app_1",
        label="product",
        reviewer="debug-alice",
        trusted=True,
        source="debug_workflow",
    )
    qp.record_triage(
        tmp_path,
        seeded["run_id"],
        test=seeded["test_path"],
        case_id="case_app_1",
        label="data",
        reviewer="bot",
        trusted=False,
        source="proposal",
    )
    before = _snapshot_tree(tmp_path)
    reader = bridge.WorkflowPrincipal(workflow="review", rights=frozenset({"read"}))
    att = scr.collect_qa_review_attachment(
        str(tmp_path),
        snapshot_digest="snap-abc",
        run_id=seeded["run_id"],
        expected_scope=scope,
        required_paths=("tests/test_app.py",),
        expected_env="linux-py312",
        principal=reader,
    )
    assert isinstance(att, scr.ReviewAttachment)
    assert att.run_id == seeded["run_id"]
    assert att.snapshot_digest == "snap-abc"
    assert att.evidence_state == "matched"
    assert att.gaps == ()
    assert att.runner_invocations == 0
    assert len(att.confirmed_debug_notes) == 1
    assert att.confirmed_debug_notes[0]["label"] == "product"
    assert _snapshot_tree(tmp_path) == before
    with pytest.raises(FrozenInstanceError):
        att.evidence_state = "stale"  # type: ignore[misc]

    # Integrate cleanly into evaluate_review with monkeypatched clean git diff
    monkeypatch.setattr(scr, "get_git_diff", lambda *a, **kw: "")
    monkeypatch.setattr(scr, "audit_diff_bloat", lambda *a, **kw: {"diff_bloat_passed": True, "diff_bloat_warnings": 0, "diff_bloat_violations": [], "diff_audit_error": None})
    monkeypatch.setattr(scr, "compute_review_snapshot_digest", lambda *a, **kw: ("snap-abc", "base", "head"))
    ec, payload, report_md, _ = scr.evaluate_review(
        str(tmp_path),
        target="uncommitted",
        write_receipt=False,
        attach_qa_evidence=True,
        qa_run_id=seeded["run_id"],
        qa_expected_scope=scope,
        qa_required_paths=("tests/test_app.py",),
        qa_expected_env="linux-py312",
        qa_principal=reader,
    )
    assert ec == 0
    assert payload["qa_evidence"]["run_id"] == seeded["run_id"]
    assert payload["qa_evidence"]["evidence_state"] == "matched"
    assert payload["qa_evidence"]["runner_invocations"] == 0
    assert report_md.count(seeded["run_id"]) == 1
    assert _snapshot_tree(tmp_path) == before


def test_negative_failing_source_review_stays_failing_despite_green_qa(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _require_m16b()
    scope = _scope_for(tmp_path)
    seeded = _seed_qa_run(tmp_path, status="passed", binding_scope=scope)
    before = _snapshot_tree(tmp_path)
    # Inject a Must-fix swallowed exception in diff
    bad_diff = (
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n+++ b/app.py\n"
        "@@ -1,1 +1,2 @@\n"
        "+try:\n"
        "+    x = 1\n"
        "+except Exception: pass\n"
    )
    monkeypatch.setattr(scr, "get_git_diff", lambda *a, **kw: bad_diff)
    monkeypatch.setattr(scr, "audit_diff_bloat", lambda *a, **kw: {"diff_bloat_passed": True, "diff_bloat_warnings": 0, "diff_bloat_violations": [], "diff_audit_error": None})
    monkeypatch.setattr(scr, "compute_review_snapshot_digest", lambda *a, **kw: ("snap-bad", "base", "head"))
    ec, payload, _, _ = scr.evaluate_review(
        str(tmp_path),
        target="uncommitted",
        write_receipt=False,
        attach_qa_evidence=True,
        qa_run_id=seeded["run_id"],
        qa_expected_scope=scope,
        qa_required_paths=("tests/test_app.py",),
        qa_expected_env="linux-py312",
    )
    assert ec == 1
    assert payload["verdict"] == "CHANGES_REQUESTED"
    assert payload["passed"] is False
    assert payload["qa_evidence"]["qa_status"] == "passed"
    assert payload["qa_evidence"]["evidence_state"] == "matched"
    assert _snapshot_tree(tmp_path) == before


def test_negative_mismatched_worktree_missing_foreign_env_scope_and_rights(tmp_path: Path) -> None:
    _require_m16b()
    # Missing artifact reports explicit gap without creating .synapse
    miss = scr.collect_qa_review_attachment(str(tmp_path), snapshot_digest="s0")
    assert miss.evidence_state == "missing"
    assert "missing_qa_report" in miss.gaps
    assert not (tmp_path / ".synapse").exists()

    # Unauthorized principal raises PermissionError
    no_read = bridge.WorkflowPrincipal(workflow="other", rights=frozenset())
    with pytest.raises(PermissionError):
        scr.collect_qa_review_attachment(str(tmp_path), snapshot_digest="s0", principal=no_read)

    scope = _scope_for(tmp_path, worktree_digest="wt-clean")
    seeded = _seed_qa_run(tmp_path, status="passed", binding_scope=scope, env="linux-py312")

    # Changed test file bytes invalidate evidence
    (tmp_path / "tests" / "test_app.py").write_text("def test_ok() -> None: assert 2 == 2\n", encoding="utf-8")
    stale_file = scr.collect_qa_review_attachment(
        str(tmp_path), snapshot_digest="s1", run_id=seeded["run_id"], expected_scope=scope,
    )
    assert stale_file.evidence_state == "stale"
    assert "working_tree_changed" in stale_file.gaps

    # Restore file, test binding/env/required_paths mismatch
    (tmp_path / "tests" / "test_app.py").write_text("def test_ok() -> None: assert 1 == 1\n", encoding="utf-8")
    dirty_scope = _scope_for(tmp_path, worktree_digest="wt-dirty")
    mismatch = scr.collect_qa_review_attachment(
        str(tmp_path),
        snapshot_digest="s2",
        run_id=seeded["run_id"],
        expected_scope=dirty_scope,
        expected_env="windows-py312",
        required_paths=("tests/test_app.py", "tests/test_missing.py"),
    )
    assert mismatch.evidence_state == "mismatch"
    assert "binding_mismatch" in mismatch.gaps
    assert "env_mismatch" in mismatch.gaps
    assert "missing_required_scope" in mismatch.gaps

    # Foreign project report rejected as mismatch gap
    foreign_dir = tmp_path / "foreign"
    foreign_dir.mkdir()
    f_seeded = _seed_qa_run(foreign_dir, status="passed", project_override="other-proj-999")
    foreign_att = scr.collect_qa_review_attachment(
        str(foreign_dir), snapshot_digest="s3", run_id=f_seeded["run_id"],
    )
    assert foreign_att.evidence_state == "mismatch"
    assert "foreign_project" in foreign_att.gaps


def test_boundary_and_resilience_corrupt_report_blocked_run_and_backward_compat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _require_m16b()
    monkeypatch.setattr(scr, "get_git_diff", lambda *a, **kw: "")
    monkeypatch.setattr(scr, "audit_diff_bloat", lambda *a, **kw: {"diff_bloat_passed": True, "diff_bloat_warnings": 0, "diff_bloat_violations": [], "diff_audit_error": None})
    monkeypatch.setattr(scr, "compute_review_snapshot_digest", lambda *a, **kw: ("snap-clean", "base", "head"))
    ec, payload, _, _ = scr.evaluate_review(str(tmp_path), target="uncommitted", write_receipt=False)
    assert ec == 0
    assert "qa_evidence" not in payload
    assert not (tmp_path / ".synapse").exists()

    # Corrupt report ID degrades cleanly with gap, never crashes review
    bad_att = scr.collect_qa_review_attachment(str(tmp_path), snapshot_digest="s-bad", run_id="../escape")
    assert bad_att.evidence_state == "missing"
    assert "invalid_or_corrupt_qa_report" in bad_att.gaps

    # Blocked QA run is never treated as matched proof
    blocked_dir = tmp_path / "blocked_proj"
    blocked_dir.mkdir()
    seeded_blk = _seed_qa_run(blocked_dir, status="blocked")
    blk_att = scr.collect_qa_review_attachment(str(blocked_dir), snapshot_digest="s-blk", run_id=seeded_blk["run_id"])
    assert blk_att.evidence_state == "incomplete"
    assert "qa_run_blocked" in blk_att.gaps
