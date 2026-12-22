# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Acceptance contract for M16A /debug verified feedback bridge."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from tools.orchestration import qa_platform as qp
from tools.orchestration import qa_workflow_bridge as bridge
from tools.orchestration import workflow_cli as wc
from tools.orchestration.qa_case import canonical_project_id


def _require_m16a() -> None:
    for sym in ("DiagnosticFeedback", "submit_debug_qa_feedback"):
        assert hasattr(wc, sym), f"workflow_cli.{sym} not implemented yet"


def _seed_failing_qa_run(root: Path) -> dict[str, str]:
    test_file = root / "tests" / "test_pay.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_charge() -> None: assert False\n", encoding="utf-8")
    file_sha = hashlib.sha256(test_file.read_bytes()).hexdigest()
    proj = canonical_project_id(root)
    started_ns = 1700000000000016100
    sig = {
        "case_id": "case_pay_1",
        "family": "AssertionError",
        "frame_hash": "deadbeef01020304",
        "env": "linux-py312",
        "frame_token": "src/pay/charge.py:charge",
        "locator_fingerprint": "unknown",
        "env_health": "ok",
        "request_signature": "unknown",
        "assertion_signature": "equality_mismatch",
        "step_token": "charge",
        "component": "pay",
    }
    report: dict[str, Any] = {
        "schema": 2,
        "project": proj,
        "started_ns": started_ns,
        "started_utc": "2026-12-22T07:10:00Z",
        "env": "linux-py312",
        "revision": "rev-m16a",
        "producer": "local",
        "trust": "local",
        "phase": "run",
        "purpose": "verification",
        "receipt_ref": "",
        "binding_digest": "bind-m16a",
        "exclude_from_product_stats": False,
        "status": "failed",
        "counts": {"passed": 0, "failed": 1, "skipped": 0},
        "results": [{
            "path": "tests/test_pay.py",
            "engine": "pytest",
            "sha256": file_sha,
            "previous_status": "",
            "previous_run": "",
            "priority": 0,
            "reasons": [],
            "status": "failed",
            "exit_code": 1,
            "trend": "first_run",
            "duration_ms": 20,
            "cases": [{"name": "test_charge", "status": "failed"}],
            "attempts": [{
                "case_id": "case_pay_1",
                "name": "test_charge",
                "suite": "tests.test_pay",
                "param_token": "",
                "attempt": 1,
                "outcome": "failed",
                "duration_ms": 12,
                "ordinal": 1,
                "error_kind": "AssertionError",
            }],
            "signals": [sig],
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
    rev = qp.review(root, run_id)
    cluster_id = rev["diagnoses"][0]["cluster_id"]
    return {"run_id": run_id, "project": proj, "test_path": "tests/test_pay.py", "case_id": "case_pay_1", "cluster_id": cluster_id}


def test_positive_debug_confirmed_feedback_idempotency_correction_and_reproduction(tmp_path: Path) -> None:
    _require_m16a()
    seeded = _seed_failing_qa_run(tmp_path)
    annotator = bridge.WorkflowPrincipal(workflow="debug", rights=frozenset({"read", "annotate", "ingest"}))

    # Confirm the same cause twice -> exactly ONE ledger entry
    fb1 = wc.submit_debug_qa_feedback(
        str(tmp_path),
        run_id=seeded["run_id"],
        case_id=seeded["case_id"],
        cluster_id=seeded["cluster_id"],
        label="product",
        reviewer="debug-alice",
        confirmed=True,
        principal=annotator,
    )
    assert isinstance(fb1, wc.DiagnosticFeedback)
    assert fb1.persisted is True
    assert fb1.status == "confirmed"
    assert fb1.run_id == seeded["run_id"]
    assert fb1.case_id == seeded["case_id"]
    assert fb1.evidence_digest
    assert fb1.triage_id.startswith("tr-")
    assert fb1.supersedes is None
    assert fb1.runner_invocations == 0
    assert fb1.reproduction_run_id is None
    with pytest.raises(FrozenInstanceError):
        fb1.label = "automation"  # type: ignore[misc]

    fb1_dup = wc.submit_debug_qa_feedback(
        str(tmp_path),
        run_id=seeded["run_id"],
        case_id=seeded["case_id"],
        cluster_id=seeded["cluster_id"],
        label="product",
        reviewer="debug-alice",
        confirmed=True,
        principal=annotator,
    )
    assert fb1_dup.triage_id == fb1.triage_id
    assert len(qp.load_triage_ledger(tmp_path, seeded["run_id"])) == 1

    # Confirmed correction references predecessor, keeps old verdict failed, updates future ranking
    plan_prod = qp.plan(tmp_path, [seeded["test_path"]], [], env="linux-py312")
    assert plan_prod[0]["priority"] >= 100

    fb2 = wc.submit_debug_qa_feedback(
        str(tmp_path),
        run_id=seeded["run_id"],
        case_id=seeded["case_id"],
        cluster_id=seeded["cluster_id"],
        label="environment",
        reviewer="debug-bob",
        confirmed=True,
        supersedes=fb1.triage_id,
        principal=annotator,
    )
    assert fb2.persisted is True
    assert fb2.supersedes == fb1.triage_id
    assert len(qp.load_triage_ledger(tmp_path, seeded["run_id"])) == 2
    assert qp.review(tmp_path, seeded["run_id"])["status"] == "failed"
    plan_env = qp.plan(tmp_path, [seeded["test_path"]], [], env="linux-py312")
    assert plan_env[0]["priority"] < 100

    # run_debug_workflow integrates qa_feedback and records explicit reproduction separately
    repro_results = [{
        "path": seeded["test_path"],
        "engine": "pytest",
        "sha256": "a" * 64,
        "status": "failed",
        "exit_code": 1,
        "cases": [{"name": "test_charge", "status": "failed"}],
        "attempts": [{
            "case_id": seeded["case_id"],
            "name": "test_charge",
            "suite": "tests.test_pay",
            "param_token": "",
            "attempt": 1,
            "outcome": "failed",
            "duration_ms": 14,
            "ordinal": 1,
            "error_kind": "AssertionError",
        }],
    }]
    dbg = wc.run_debug_workflow(
        target_dir=str(tmp_path),
        error_signature="AssertionError: charge mismatch",
        query_cache=False,
        qa_run_id=seeded["run_id"],
        qa_case_id=seeded["case_id"],
        qa_cluster_id=seeded["cluster_id"],
        qa_label="environment",
        qa_confirmed=True,
        qa_reviewer="debug-bob",
        qa_principal=annotator,
        qa_reproduce_results=repro_results,
    )
    assert dbg["passed"] is True
    qa_fb = dbg["qa_feedback"]
    assert qa_fb["persisted"] is True
    assert qa_fb["reproduction_run_id"]
    assert qa_fb["reproduction_run_id"] != seeded["run_id"]
    assert qa_fb["runner_invocations"] == 0
    repro_rev = qp.review(tmp_path, qa_fb["reproduction_run_id"])
    assert repro_rev["exclude_from_product_stats"] is True


def test_negative_unauthorized_unconfirmed_missing_and_unknown_diagnoses(tmp_path: Path) -> None:
    _require_m16a()
    seeded = _seed_failing_qa_run(tmp_path)
    read_only = bridge.WorkflowPrincipal(workflow="debug", rights=frozenset({"read"}))
    annotator = bridge.WorkflowPrincipal(workflow="debug", rights=frozenset({"read", "annotate"}))

    # Unauthorized principal raises PermissionError with zero ledger writes (both annotate & read)
    no_rights = bridge.WorkflowPrincipal(workflow="debug", rights=frozenset())
    with pytest.raises(PermissionError):
        wc.submit_debug_qa_feedback(
            str(tmp_path),
            run_id=seeded["run_id"],
            case_id=seeded["case_id"],
            cluster_id=seeded["cluster_id"],
            label="product",
            reviewer="debug-alice",
            confirmed=False,
            principal=no_rights,
        )
    with pytest.raises(PermissionError):
        wc.submit_debug_qa_feedback(
            str(tmp_path),
            run_id=seeded["run_id"],
            case_id=seeded["case_id"],
            cluster_id=seeded["cluster_id"],
            label="product",
            reviewer="debug-alice",
            confirmed=True,
            principal=read_only,
        )
    assert not (tmp_path / ".synapse/runtime/qa/triage_ledger.jsonl").exists()

    # Unconfirmed hypothesis stays proposal_only with zero writes
    prop = wc.submit_debug_qa_feedback(
        str(tmp_path),
        run_id=seeded["run_id"],
        case_id=seeded["case_id"],
        cluster_id=seeded["cluster_id"],
        label="product",
        reviewer="debug-alice",
        confirmed=False,
        principal=annotator,
    )
    assert prop.persisted is False
    assert prop.status == "proposal_only"
    assert prop.proposal is not None
    assert not (tmp_path / ".synapse/runtime/qa/triage_ledger.jsonl").exists()

    # Unknown or unsupported label leaves label unset
    unk = wc.submit_debug_qa_feedback(
        str(tmp_path),
        run_id=seeded["run_id"],
        case_id=seeded["case_id"],
        cluster_id=seeded["cluster_id"],
        label="unknown",
        reviewer="debug-alice",
        confirmed=True,
        principal=annotator,
    )
    assert unk.persisted is False
    assert unk.status == "unsupported_or_unknown"
    assert not (tmp_path / ".synapse/runtime/qa/triage_ledger.jsonl").exists()

    # Missing run / empty run ID / invalid cluster leaves label unset with missing_evidence
    empty_run = wc.submit_debug_qa_feedback(
        str(tmp_path), run_id="", case_id=seeded["case_id"], label="product", reviewer="debug-alice", confirmed=True, principal=annotator,
    )
    assert empty_run.persisted is False and empty_run.run_id == "" and empty_run.status == "missing_evidence"
    miss = wc.submit_debug_qa_feedback(
        str(tmp_path),
        run_id="1700000000000000000-" + "0" * 20,
        case_id=seeded["case_id"],
        cluster_id=seeded["cluster_id"],
        label="product",
        reviewer="debug-alice",
        confirmed=True,
        principal=annotator,
    )
    assert miss.persisted is False
    assert miss.status == "missing_evidence"

    # Empty reviewer on confirmed write fails closed
    with pytest.raises(ValueError, match="Reviewer"):
        wc.submit_debug_qa_feedback(
            str(tmp_path),
            run_id=seeded["run_id"],
            case_id=seeded["case_id"],
            cluster_id=seeded["cluster_id"],
            label="product",
            reviewer="   ",
            confirmed=True,
            principal=annotator,
        )

    # Conflicting label without supersedes raises ValueError and preserves first entry
    wc.submit_debug_qa_feedback(
        str(tmp_path),
        run_id=seeded["run_id"],
        case_id=seeded["case_id"],
        cluster_id=seeded["cluster_id"],
        label="product",
        reviewer="debug-alice",
        confirmed=True,
        principal=annotator,
    )
    with pytest.raises(ValueError, match="supersedes"):
        wc.submit_debug_qa_feedback(
            str(tmp_path),
            run_id=seeded["run_id"],
            case_id=seeded["case_id"],
            cluster_id=seeded["cluster_id"],
            label="automation",
            reviewer="debug-bob",
            confirmed=True,
            principal=annotator,
        )
    assert len(qp.load_triage_ledger(tmp_path, seeded["run_id"])) == 1


def test_boundary_and_resilience_missing_label_and_flakiness_separation(tmp_path: Path) -> None:
    _require_m16a()
    seeded = _seed_failing_qa_run(tmp_path)
    annotator = bridge.WorkflowPrincipal(workflow="debug", rights=frozenset({"read", "annotate"}))

    # Passing no qa_label and no cluster_id resolves via case_id and returns proposal only
    auto_prop = wc.submit_debug_qa_feedback(
        str(tmp_path),
        run_id=seeded["run_id"],
        case_id=seeded["case_id"],
        cluster_id=None,
        label=None,
        reviewer="debug-bot",
        confirmed=False,
        principal=annotator,
    )
    assert auto_prop.persisted is False
    assert auto_prop.status == "proposal_only"
    assert auto_prop.proposal is not None and auto_prop.proposal["category"] == "product"
    assert auto_prop.flakiness_state == "insufficient"
    assert not (tmp_path / ".synapse/runtime/qa/triage_ledger.jsonl").exists()
    # Direct helper check ensures DiagnosticFeedback defaults persisted=False and wrong case_id returns None
    blank_fb = wc.DiagnosticFeedback(run_id="r", case_id="c", evidence_digest="d", label="product", reviewer="rv")
    assert blank_fb.persisted is False
    assert wc._resolve_debug_proposal(qp.review(tmp_path, seeded["run_id"]), None, "nonexistent_case") == (None, "", "insufficient")

    # Unknown cluster ID returns missing_evidence cleanly
    bad_clu = wc.submit_debug_qa_feedback(
        str(tmp_path),
        run_id=seeded["run_id"],
        case_id=seeded["case_id"],
        cluster_id="clu-does-not-exist",
        label="product",
        reviewer="debug-alice",
        confirmed=True,
        principal=annotator,
    )
    assert bad_clu.persisted is False
    assert bad_clu.status == "missing_evidence"
    assert bridge.get_runner_invocations() == 0

    # Default run_debug_workflow without QA args omits qa_feedback cleanly
    clean = wc.run_debug_workflow(target_dir=str(tmp_path), error_signature="", query_cache=False)
    assert clean["passed"] is True
    assert "qa_feedback" not in clean


def test_tc31_m23o_debug_feedback_simplified_parity(tmp_path: Path) -> None:
    """TC-31 (M23O): run_debug_workflow and submit_debug_qa_feedback stay <= 100 lines with unchanged parity."""
    import inspect

    _require_m16a()
    assert len(inspect.getsourcelines(wc.run_debug_workflow)[0]) <= 100
    assert len(inspect.getsourcelines(wc.submit_debug_qa_feedback)[0]) <= 100

    seeded = _seed_failing_qa_run(tmp_path)
    read_only = bridge.WorkflowPrincipal(workflow="debug", rights=frozenset({"read"}))
    annotator = bridge.WorkflowPrincipal(workflow="debug", rights=frozenset({"read", "annotate"}))

    with pytest.raises(PermissionError):
        wc.submit_debug_qa_feedback(
            str(tmp_path), run_id=seeded["run_id"], case_id=seeded["case_id"],
            cluster_id=seeded["cluster_id"], label="product", reviewer="rv-a",
            confirmed=True, principal=read_only,
        )

    fb1 = wc.submit_debug_qa_feedback(
        str(tmp_path), run_id=seeded["run_id"], case_id=seeded["case_id"],
        cluster_id=seeded["cluster_id"], label="product", reviewer="rv-a",
        confirmed=True, principal=annotator,
    )
    fb_dup = wc.submit_debug_qa_feedback(
        str(tmp_path), run_id=seeded["run_id"], case_id=seeded["case_id"],
        cluster_id=seeded["cluster_id"], label="product", reviewer="rv-a",
        confirmed=True, principal=annotator,
    )
    assert fb1.persisted is True and fb_dup.triage_id == fb1.triage_id
    assert len(qp.load_triage_ledger(tmp_path, seeded["run_id"])) == 1

    fb_corr = wc.submit_debug_qa_feedback(
        str(tmp_path), run_id=seeded["run_id"], case_id=seeded["case_id"],
        cluster_id=seeded["cluster_id"], label="automation", reviewer="rv-b",
        confirmed=True, supersedes=fb1.triage_id, principal=annotator,
    )
    assert fb_corr.persisted is True and fb_corr.supersedes == fb1.triage_id

    out = wc.run_debug_workflow(
        target_dir=str(tmp_path), error_signature="AssertionError: charge mismatch", query_cache=False,
        qa_run_id=seeded["run_id"], qa_case_id=seeded["case_id"], qa_cluster_id=seeded["cluster_id"],
        qa_label="automation", qa_confirmed=True, qa_reviewer="rv-b", qa_principal=annotator,
    )
    assert out["passed"] is True
    assert out["qa_feedback"]["triage_id"] == fb_corr.triage_id
    assert out["qa_feedback"]["persisted"] is True
