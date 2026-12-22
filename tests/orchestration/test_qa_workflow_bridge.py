# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Acceptance contract for the project-scoped Unified Workflow Integration adapter."""
from __future__ import annotations

from contextlib import closing
from dataclasses import FrozenInstanceError
import importlib
from pathlib import Path
from typing import Any

import pytest

_MODULE_PATH = Path(__file__).resolve().parents[2] / "tools" / "orchestration" / "qa_workflow_bridge.py"


def _bridge() -> Any:
    assert _MODULE_PATH.is_file(), "tools/orchestration/qa_workflow_bridge.py is not implemented yet"
    return importlib.import_module("tools.orchestration.qa_workflow_bridge")


def _sample_results(case_id: str = "case_alpha_001", outcome: str = "passed") -> list[dict[str, Any]]:
    status = "passed" if outcome == "passed" else "failed"
    exit_code = 0 if status == "passed" else 1
    return [
        {
            "path": "tests/test_tax.py",
            "engine": "pytest",
            "sha256": "1" * 64,
            "junit_sha256": "2" * 64,
            "previous_status": "",
            "previous_run": "",
            "priority": 0,
            "reasons": [],
            "status": status,
            "exit_code": exit_code,
            "trend": "first_run",
            "duration_ms": 100,
            "runner_duration_ms": 95,
            "cases": [{"name": "test_tax", "status": outcome}],
            "attempts": [
                {
                    "case_id": case_id,
                    "name": "test_tax",
                    "suite": "TestTax",
                    "param_token": "hmac:11112222333344445555",
                    "attempt": 1,
                    "outcome": outcome,
                    "duration_ms": 50,
                    "ordinal": 1,
                    "error_kind": "AssertionError" if outcome == "failed" else "",
                }
            ],
        }
    ]


def _scope(project: str, worktree_digest: str, selection: list[str] | None = None) -> dict[str, Any]:
    return {
        "project": project,
        "revision": "rev1",
        "worktree_digest": worktree_digest,
        "env": "linux-py312",
        "runner_version": "pytest-9.2.0",
        "config_digest": "cfg001",
        "fixture_revision": "fix001",
        "selection": selection or ["tests/test_tax.py"],
        "trust": "local",
        "policy_digest": "pol001",
    }


def test_positive_dedup_ingest_exact_reuse_feedback_and_trace_links(tmp_path: Path) -> None:
    from tools.orchestration.qa_case import canonical_project_id
    from tools.orchestration import qa_history

    br = _bridge()
    proj = canonical_project_id(tmp_path)
    (tmp_path / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    wt_digest = br.compute_worktree_digest(tmp_path)
    scope = _scope(proj, wt_digest)

    ingest_p1 = br.WorkflowPrincipal(workflow="solo", rights=frozenset({"read", "ingest"}))
    ingest_p2 = br.WorkflowPrincipal(workflow="qa", rights=frozenset({"read", "ingest"}))
    reader = br.WorkflowPrincipal(workflow="review", rights=frozenset({"read"}))
    linker = br.WorkflowPrincipal(workflow="manual", rights=frozenset({"read", "link"}))
    annotator = br.WorkflowPrincipal(workflow="debug", rights=frozenset({"read", "annotate"}))

    started_ns = 1700000000000001000
    r1 = br.ingest_workflow_evidence(
        tmp_path, principal=ingest_p1, project=proj, env="linux-py312", revision="rev1",
        producer="solo", trust="local", phase="green", purpose="verification",
        receipt_ref="rcpt-001", results=_sample_results("c_tax_1", "passed"),
        started_ns=started_ns, started_utc="2026-12-22T04:00:00Z", binding_scope=scope,
    )
    r2 = br.ingest_workflow_evidence(
        tmp_path, principal=ingest_p2, project=proj, env="linux-py312", revision="rev1",
        producer="solo", trust="local", phase="green", purpose="verification",
        receipt_ref="rcpt-001", results=_sample_results("c_tax_1", "passed"),
        started_ns=started_ns, started_utc="2026-12-22T04:00:00Z", binding_scope=scope,
    )
    assert r1["run_id"] == r2["run_id"]
    assert r1["duplicate"] is False and r2["duplicate"] is True
    assert len(qa_history.load_attempts(tmp_path, case_id="c_tax_1")) == 1
    assert br.get_runner_invocations() == 0

    # Frozen WorkflowEvidence read projection
    items = br.read_workflow_evidence(tmp_path, principal=reader, case_id="c_tax_1")
    assert len(items) == 1
    ev = items[0]
    assert isinstance(ev, br.WorkflowEvidence)
    assert (ev.run_id, ev.case_id, ev.attempt, ev.producer, ev.trust, ev.complete) == (
        r1["run_id"], "c_tax_1", 1, "solo", "local", True
    )
    with pytest.raises(FrozenInstanceError):
        ev.complete = False  # type: ignore[misc]

    # Exact-scope reuse succeeds ONLY for matching scope and eligible purpose
    decision = br.evaluate_reuse(
        tmp_path, principal=reader, expected_scope=scope, purpose="review_citation",
        max_age_sec=3600, now_ns=started_ns + 10_000_000_000,
    )
    assert isinstance(decision, br.ReuseDecision)
    assert decision.reusable is True
    assert decision.reason == "exact_scope_match"
    assert decision.run_id == r1["run_id"]

    # Approved trace links persist idempotently and support bidirectional lookup
    link_a = br.TraceLink(project=proj, manual_case_id="TC-TAX-01", case_id="c_tax_1", requirement_id="REQ-1", revision="rev1")
    saved1 = br.save_trace_links(tmp_path, principal=linker, links=[link_a], approved=True)
    saved2 = br.save_trace_links(tmp_path, principal=linker, links=[link_a], approved=True)
    assert saved1["inserted"] == 1 and saved2["inserted"] == 0
    assert br.lookup_trace_links(tmp_path, principal=reader, manual_case_id="TC-TAX-01") == [link_a]
    assert br.lookup_trace_links(tmp_path, principal=reader, case_id="c_tax_1") == [link_a]
    assert br.lookup_trace_links(tmp_path, principal=reader, requirement_id="REQ-1") == [link_a]
    with pytest.raises(FrozenInstanceError):
        link_a.case_id = "mutated"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        decision.reusable = False  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        reader.workflow = "mutated"  # type: ignore[misc]

    # Binding digest determinism, ASCII escaping, and tree-hash sensitivity to path rename/separator
    assert br.compute_binding_digest({**scope, "env": "\u00e9"}) == br.compute_binding_digest({**scope, "env": "\u00e9"})
    import hashlib
    expected_b_json = '{"config_digest":"cfg001","env":"\\u00e9","fixture_revision":"fix001","policy_digest":"pol001","project":"p","revision":"rev1","runner_version":"r","selection":["a"],"trust":"local","worktree_digest":"w"}'
    assert br.compute_binding_digest({
        "project": "p", "revision": "rev1", "worktree_digest": "w", "env": "\u00e9",
        "runner_version": "r", "config_digest": "cfg001", "fixture_revision": "fix001",
        "selection": ["a"], "trust": "local", "policy_digest": "pol001",
    }) == hashlib.sha256(expected_b_json.encode("utf-8")).hexdigest()[:24]
    tree_dir = tmp_path / "tree_cmp"
    tree_dir.mkdir()
    (tree_dir / "a.txt").write_text("xy", encoding="utf-8")
    (tree_dir / "b.txt").write_text("z", encoding="utf-8")
    h1 = br._hash_non_ignored_tree(tree_dir)
    (tree_dir / "a.txt").rename(tree_dir / "c.txt")
    assert br._hash_non_ignored_tree(tree_dir) != h1
    # Boundary split ("a" + "b" vs "ab" + "") must differ because of NUL separator
    sep_a = tmp_path / "sep_a"
    sep_b = tmp_path / "sep_b"
    sep_a.mkdir()
    sep_b.mkdir()
    (sep_a / "ab").write_bytes(b"")
    (sep_b / "a").write_bytes(b"")
    (sep_a / "x").write_bytes(b"1")
    (sep_b / "x").write_bytes(b"1")
    h_sep_a = hashlib.sha256(b"ab\0" + hashlib.sha256(b"").digest() + b"x\0" + hashlib.sha256(b"1").digest()).hexdigest()[:24]
    assert br._hash_non_ignored_tree(sep_a) == h_sep_a

    # Verify compute_worktree_digest uses capture_output=True, text=True, check=False and handles git failures
    from types import SimpleNamespace
    git_calls: list[dict[str, Any]] = []
    orig_run = br.subprocess.run
    try:
        def fake_git_ok(cmd: Any, **kw: Any) -> Any:
            git_calls.append({"cmd": cmd, **kw})
            if "rev-parse" in cmd:
                return SimpleNamespace(returncode=0, stdout="deadbeef\n")
            return SimpleNamespace(returncode=0, stdout="?? app.py\n")
        br.subprocess.run = fake_git_ok  # type: ignore[assignment]
        git_digest = br.compute_worktree_digest(tmp_path)
        assert len(git_calls) == 2
        for call in git_calls:
            assert call["capture_output"] is True and call["text"] is True and call["check"] is False
        expected_git = hashlib.sha256(
            b"deadbeef\n?? app.py\napp.py" + hashlib.sha256((tmp_path / "app.py").read_bytes()).digest()
        ).hexdigest()[:24]
        assert git_digest == expected_git

        # Nonzero rev-parse or status falls back to non-ignored tree hash
        br.subprocess.run = lambda cmd, **kw: SimpleNamespace(returncode=1 if "rev-parse" in cmd else 0, stdout="x")  # type: ignore[assignment]
        assert br.compute_worktree_digest(sep_a) == h_sep_a
        br.subprocess.run = lambda cmd, **kw: SimpleNamespace(returncode=1 if "status" in cmd else 0, stdout="x")  # type: ignore[assignment]
        assert br.compute_worktree_digest(sep_a) == h_sep_a
    finally:
        br.subprocess.run = orig_run  # type: ignore[assignment]

    # Confirmed feedback annotates a failed run without altering its verdict
    fail_run = br.ingest_workflow_evidence(
        tmp_path, principal=ingest_p1, project=proj, env="linux-py312", revision="rev1",
        producer="solo", trust="local", phase="run", purpose="verification",
        receipt_ref="rcpt-002", results=_sample_results("c_tax_2", "failed"),
        started_ns=started_ns + 5, started_utc="2026-12-22T04:01:00Z", binding_scope=scope,
    )
    fb = br.annotate_workflow_feedback(
        tmp_path, principal=annotator, run_id=fail_run["run_id"],
        test_path="tests/test_tax.py", label="defect", confirmed=True, case_id="c_tax_2",
    )
    assert fb["status"] == "failed"
    assert fb["case_feedback"] == {"c_tax_2": "defect"}

    # Prior failure cannot certify a build, but CAN inform diagnosis
    cert_dec = br.evaluate_reuse(tmp_path, principal=reader, expected_scope=scope, purpose="release_gate")
    assert cert_dec.reusable is False and cert_dec.reason == "prior_failure_cannot_certify"
    diag_dec = br.evaluate_reuse(tmp_path, principal=reader, expected_scope=scope, purpose="diagnosis")
    assert diag_dec.reusable is True and diag_dec.reason == "diagnosis_evidence_matched"


def test_negative_rights_conflicts_foreign_project_and_stale_worktree(tmp_path: Path) -> None:
    from tools.orchestration.qa_case import canonical_project_id

    br = _bridge()
    proj = canonical_project_id(tmp_path)
    (tmp_path / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    scope = _scope(proj, br.compute_worktree_digest(tmp_path))

    reader = br.WorkflowPrincipal(workflow="review", rights=frozenset({"read"}))
    ingest_only = br.WorkflowPrincipal(workflow="solo", rights=frozenset({"read", "ingest"}))

    with pytest.raises(PermissionError):
        br.ingest_workflow_evidence(
            tmp_path, principal=reader, project=proj, env="linux-py312", revision="rev1",
            producer="solo", trust="local", phase="green", purpose="verification",
            receipt_ref="r", results=_sample_results(), started_ns=1700000000000002000, binding_scope=scope,
        )
    with pytest.raises(PermissionError):
        br.save_trace_links(
            tmp_path, principal=reader,
            links=[br.TraceLink(proj, "TC-1", "c_1", "REQ-1", "rev1")], approved=True,
        )
    with pytest.raises(PermissionError):
        br.annotate_workflow_feedback(
            tmp_path, principal=ingest_only, run_id="1700000000000002000-" + "a" * 20,
            test_path="tests/test_tax.py", label="defect", confirmed=True,
        )
    with pytest.raises(PermissionError):
        br.check_right(ingest_only, "execute")

    # Foreign project rejected
    with pytest.raises(ValueError, match="Foreign project"):
        br.ingest_workflow_evidence(
            tmp_path, principal=ingest_only, project="other-project-999", env="linux-py312", revision="rev1",
            producer="solo", trust="local", phase="green", purpose="verification",
            receipt_ref="r", results=_sample_results(), started_ns=1700000000000002001, binding_scope=scope,
        )

    # Local producer cannot claim trusted_ci
    with pytest.raises(ValueError, match="trusted_ci"):
        br.ingest_workflow_evidence(
            tmp_path, principal=ingest_only, project=proj, env="linux-py312", revision="rev1",
            producer="local", trust="trusted_ci", phase="green", purpose="verification",
            receipt_ref="r", results=_sample_results(), started_ns=1700000000000002002, binding_scope=scope,
        )

    # Unapproved trace links and unconfirmed feedback are rejected
    linker = br.WorkflowPrincipal(workflow="manual", rights=frozenset({"read", "link"}))
    with pytest.raises(ValueError, match="approved"):
        br.save_trace_links(tmp_path, principal=linker, links=[br.TraceLink(proj, "TC-1", "c_1", "REQ-1", "rev1")], approved=False)
    annotator = br.WorkflowPrincipal(workflow="debug", rights=frozenset({"read", "annotate"}))
    with pytest.raises(ValueError, match="confirmed"):
        br.annotate_workflow_feedback(
            tmp_path, principal=annotator, run_id="1700000000000002000-" + "a" * 20,
            test_path="tests/test_tax.py", label="defect", confirmed=False,
        )

    # Conflicting bytes under same execution timestamp raise ValueError
    br.ingest_workflow_evidence(
        tmp_path, principal=ingest_only, project=proj, env="linux-py312", revision="rev1",
        producer="solo", trust="local", phase="green", purpose="verification",
        receipt_ref="r-dup", results=_sample_results("c_conflict", "passed"),
        started_ns=1700000000000002100, binding_scope=scope,
    )
    with pytest.raises(ValueError, match="[Cc]onflict"):
        br.ingest_workflow_evidence(
            tmp_path, principal=ingest_only, project=proj, env="linux-py312", revision="rev1",
            producer="solo", trust="local", phase="green", purpose="verification",
            receipt_ref="r-dup", results=_sample_results("c_conflict", "failed"),
            started_ns=1700000000000002100, binding_scope=scope,
        )

    # Uncommitted file change invalidates reuse binding digest
    (tmp_path / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    stale_scope = _scope(proj, br.compute_worktree_digest(tmp_path))
    stale_dec = br.evaluate_reuse(tmp_path, principal=reader, expected_scope=stale_scope, purpose="review_citation")
    assert stale_dec.reusable is False and stale_dec.reason == "binding_mismatch"


def test_boundary_missing_scope_forced_fresh_purposes_expiry_and_empty_readonly(tmp_path: Path) -> None:
    from tools.orchestration.qa_case import canonical_project_id

    br = _bridge()
    proj = canonical_project_id(tmp_path)
    reader = br.WorkflowPrincipal(workflow="review", rights=frozenset({"read"}))

    # Empty project read creates ZERO files and ZERO runner invocations
    assert br.read_workflow_evidence(tmp_path, principal=reader) == []
    assert br.lookup_trace_links(tmp_path, principal=reader) == []
    assert br.get_runner_invocations() == 0
    assert not (tmp_path / ".synapse").exists()

    # Forced fresh execution purposes always deny reuse
    scope = _scope(proj, br.compute_worktree_digest(tmp_path))
    for purpose in ("red", "green", "mutation", "reproduce", "fix_verification", "policy_mandated"):
        dec = br.evaluate_reuse(tmp_path, principal=reader, expected_scope=scope, purpose=purpose)
        assert dec.reusable is False and dec.reason == "fresh_execution_required"

    # Missing scope fields return missing_scope with explicit gaps
    bad_scope = {"project": proj, "env": "linux-py312"}
    miss_dec = br.evaluate_reuse(tmp_path, principal=reader, expected_scope=bad_scope, purpose="review_citation")
    assert miss_dec.reusable is False and miss_dec.reason == "missing_scope" and len(miss_dec.gaps) > 0

    # Expired evidence denied
    ingest_p = br.WorkflowPrincipal(workflow="solo", rights=frozenset({"read", "ingest"}))
    ts = 1700000000000003000
    br.ingest_workflow_evidence(
        tmp_path, principal=ingest_p, project=proj, env="linux-py312", revision="rev1",
        producer="solo", trust="local", phase="green", purpose="verification",
        receipt_ref="r-exp", results=_sample_results("c_exp", "passed"),
        started_ns=ts, binding_scope=scope,
    )
    exp_dec = br.evaluate_reuse(
        tmp_path, principal=reader, expected_scope=scope, purpose="review_citation",
        max_age_sec=60, now_ns=ts + 120_000_000_000,
    )
    assert exp_dec.reusable is False and exp_dec.reason == "evidence_expired"


def test_resilience_trace_links_survive_sqlite_rebuild(tmp_path: Path) -> None:
    from tools.orchestration.qa_case import canonical_project_id
    from tools.orchestration import qa_history

    br = _bridge()
    proj = canonical_project_id(tmp_path)
    linker = br.WorkflowPrincipal(workflow="manual", rights=frozenset({"read", "link"}))
    reader = br.WorkflowPrincipal(workflow="review", rights=frozenset({"read"}))
    link = br.TraceLink(proj, "TC-09", "case_009", "REQ-09", "rev1")
    br.save_trace_links(tmp_path, principal=linker, links=[link], approved=True)

    # Delete disposable SQLite index and rebuild strictly from JSON sources
    db_file = qa_history.index_path(tmp_path)
    assert db_file.is_file()
    db_file.unlink()
    # Read-only lookup falls back to trace_links.json without recreating SQLite
    assert br.lookup_trace_links(tmp_path, principal=reader, manual_case_id="TC-09") == [link]
    assert not db_file.exists()

    qa_history.rebuild_index(tmp_path)
    assert db_file.is_file()
    assert br.lookup_trace_links(tmp_path, principal=reader, case_id="case_009") == [link]
    with closing(qa_history._connect(db_file)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM trace_links").fetchone()[0] == 1
