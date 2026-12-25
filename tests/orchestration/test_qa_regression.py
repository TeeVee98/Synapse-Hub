# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Tests for v7.9.0 M45–M46 regression proofs, proposals, merge lineage and CLI routes."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tools.orchestration import qa_platform
from tools.orchestration.qa_incidents import Incident, IncidentStore, SanitizerPolicy
from tools.orchestration.qa_proposal import (
    CoverageLink,
    FakeGitRemote,
    HealAuthority,
    incident_coverage_status,
    propose_regression,
    quarantine_regression_proposals,
    record_reviewed_merge,
)
from tools.orchestration.qa_regression import (
    DEFAULT_PAGE_METHODS,
    OracleContract,
    RegressionProof,
    evaluate_incident_batch,
    generate_regression_template,
    run_pytest_snapshot_phase,
    validate_regression_candidate,
)
from tools.orchestration.qa_repair import TrialExecutionResult, TrialOutcome
from tools.orchestration.qa_view import QualityView


def _make_incident(
    incident_id: str = "INC-100",
    *,
    shape: str = "api",
    operation: str = "checkout.submit",
    outcome_class: str = "calculation_mismatch",
    expected_behavior: str = "total_equals_110",
    needs_oracle: bool = False,
    signature: str | None = None,
    build: str = "build-100",
) -> Incident:
    return Incident(
        incident_id=incident_id,
        build=build,
        contract_id=f"contract-{incident_id.lower()}",
        signature=signature or f"sig-{incident_id.lower()}",
        project="demo",
        shape=shape,
        operation=operation,
        outcome_class=outcome_class,
        synthetic_inputs=(("amount", "100"), ("tax", "10")),
        expected_behavior=expected_behavior,
        needs_oracle=needs_oracle,
        source_digest="a" * 64,
        recorded_utc="2026-12-23T01:00:00Z",
    )


def _pass_fail_runner(
    *,
    red: TrialExecutionResult | None = None,
    green_seq: list[TrialExecutionResult] | None = None,
    mutation: TrialExecutionResult | None = None,
) -> Any:
    green_calls = {"n": 0}
    greens = green_seq or [
        TrialExecutionResult(outcome=TrialOutcome.PASS, duration_ms=10),
        TrialExecutionResult(outcome=TrialOutcome.PASS, duration_ms=10),
    ]

    def _run(phase: str, _code: str, _case_id: str, _work_dir: Path) -> TrialExecutionResult:
        if phase == "red":
            return red or TrialExecutionResult(
                outcome=TrialOutcome.FAIL,
                failure_signature="AssertionError: expected_total_mismatch",
                duration_ms=12,
            )
        if phase == "green":
            idx = min(green_calls["n"], len(greens) - 1)
            green_calls["n"] += 1
            return greens[idx]
        return mutation or TrialExecutionResult(
            outcome=TrialOutcome.FAIL,
            failure_signature="AssertionError: mutation_regression_caught",
            duration_ms=11,
        )

    return _run


def test_positive_real_pytest_snapshot_proof_red_green_mutation_and_cleanup(tmp_path: Path) -> None:
    red_dir = tmp_path / "snap_red"
    green_dir = tmp_path / "snap_green"
    mut_dir = tmp_path / "snap_mut"
    for d in (red_dir, green_dir, mut_dir):
        d.mkdir()
    # Known-bad snapshot drops tax
    (red_dir / "sut_app.py").write_text(
        "def execute_operation(op, inputs):\n    return {'result': '100', 'status': 200}\n",
        encoding="utf-8",
    )
    # Fixed snapshot adds tax
    (green_dir / "sut_app.py").write_text(
        "def execute_operation(op, inputs):\n    return {'result': '110', 'status': 200}\n",
        encoding="utf-8",
    )
    # Deliberate regression snapshot returns wrong value
    (mut_dir / "sut_app.py").write_text(
        "def execute_operation(op, inputs):\n    return {'result': '999', 'status': 200}\n",
        encoding="utf-8",
    )

    inc = _make_incident("INC-REAL")
    oracle = OracleContract(
        expected_behavior="total_equals_110",
        expected_status=200,
        expected_field="result",
        expected_value="110",
    )
    snaps = {"red": red_dir, "green": green_dir, "mutation": mut_dir}

    def runner(phase: str, code: str, case_id: str, work_dir: Path) -> TrialExecutionResult:
        return run_pytest_snapshot_phase(phase, snaps[phase], code, case_id, work_dir, timeout_s=20)

    proof = validate_regression_candidate(
        inc,
        oracle,
        red_sha="1" * 40,
        green_sha="2" * 40,
        runner=runner,
        repeat_green=2,
    )
    assert isinstance(proof, RegressionProof)
    assert proof.verified is True
    assert proof.red_failed_expected is True
    assert proof.green_clean_runs == 2
    assert proof.mutation_caught is True
    assert proof.cleaned_up is True
    assert proof.engine == "pytest"
    assert proof.evidence_gap == ""
    assert proof.code_sha256


def test_positive_ui_playwright_template_uses_page_object_without_raw_selectors_or_sleeps() -> None:
    inc = _make_incident("INC-UI-1", shape="ui", operation="ui.checkout.submit", outcome_class="wrong_state")
    oracle = OracleContract(
        expected_behavior="confirmation_banner_visible",
        expected_value="confirmed",
        page_method="CheckoutPage.submit_order",
    )
    engine, target, code, gap = generate_regression_template(inc, oracle, known_page_methods=DEFAULT_PAGE_METHODS)
    assert engine == "playwright"
    assert target.endswith(".spec.ts")
    assert gap == ""
    assert "CheckoutPage" in code and "submit_order" in code
    assert "expect(" in code
    assert "afterEach" in code
    for forbidden in ("waitForTimeout", "xpath=", "document.querySelector", "page.locator('#", "page.locator('."):
        assert forbidden not in code


@pytest.mark.parametrize(
    ("inc_kwargs", "oracle", "runner_kwargs", "expected_reason"),
    [
        ({"needs_oracle": True, "expected_behavior": ""}, OracleContract(expected_behavior=""), {}, "missing_oracle"),
        (
            {"outcome_class": "calculation_mismatch"},
            OracleContract(expected_behavior="calculation_mismatch"),
            {},
            "tautological_oracle",
        ),
        (
            {"shape": "graphql", "operation": "graphql.query"},
            OracleContract(expected_behavior="valid_response"),
            {},
            "unsupported_pattern",
        ),
        (
            {"shape": "ui", "operation": "ui.checkout.submit"},
            OracleContract(expected_behavior="banner_ok", page_method="UnknownPage.do_magic"),
            {},
            "missing_page_method",
        ),
        (
            {},
            OracleContract(expected_behavior="total_equals_110", expected_value="110"),
            {"red": TrialExecutionResult(outcome=TrialOutcome.PASS)},
            "red_did_not_fail",
        ),
        (
            {},
            OracleContract(expected_behavior="total_equals_110", expected_value="110"),
            {"red": TrialExecutionResult(outcome=TrialOutcome.INFRA_ERROR, failure_signature="ImportError")},
            "red_did_not_fail",
        ),
        (
            {},
            OracleContract(expected_behavior="total_equals_110", expected_value="110"),
            {
                "green_seq": [
                    TrialExecutionResult(outcome=TrialOutcome.PASS),
                    TrialExecutionResult(outcome=TrialOutcome.FAIL, failure_signature="AssertionError"),
                ]
            },
            "green_failed_or_flaky",
        ),
        (
            {},
            OracleContract(expected_behavior="total_equals_110", expected_value="110"),
            {"mutation": TrialExecutionResult(outcome=TrialOutcome.PASS)},
            "mutation_not_caught",
        ),
    ],
)
def test_negative_regression_candidate_rejects_invalid_oracles_flaky_and_surviving_mutants(
    inc_kwargs: dict[str, Any],
    oracle: OracleContract,
    runner_kwargs: dict[str, Any],
    expected_reason: str,
) -> None:
    inc = _make_incident("INC-NEG", **inc_kwargs)
    proof = validate_regression_candidate(
        inc,
        oracle,
        red_sha="a" * 40,
        green_sha="b" * 40,
        runner=_pass_fail_runner(**runner_kwargs),
    )
    assert proof.verified is False
    assert expected_reason in proof.reasons or proof.evidence_gap == expected_reason


def test_negative_duplicate_missing_snapshots_and_canary_leak() -> None:
    inc = _make_incident("INC-DUP")
    oracle = OracleContract(expected_behavior="total_equals_110", expected_value="110")

    dup = validate_regression_candidate(
        inc,
        oracle,
        red_sha="a" * 40,
        green_sha="b" * 40,
        runner=_pass_fail_runner(),
        existing_signatures={inc.signature: "case-existing"},
    )
    assert dup.verified is False
    assert dup.duplicate_of == "case-existing"
    assert "duplicate_case" in dup.reasons

    same_sha = validate_regression_candidate(
        inc,
        oracle,
        red_sha="a" * 40,
        green_sha="a" * 40,
        runner=_pass_fail_runner(),
    )
    assert same_sha.verified is False
    assert "missing_snapshots" in same_sha.reasons

    leak = validate_regression_candidate(
        inc,
        OracleContract(expected_behavior="total_equals_CANARY_999", expected_value="CANARY_999"),
        red_sha="a" * 40,
        green_sha="b" * 40,
        runner=_pass_fail_runner(),
        forbidden_canaries=("CANARY_999",),
    )
    assert leak.verified is False
    assert "canary_leak_detected" in leak.reasons


def test_positive_20_synthetic_incident_batch_yields_at_least_15_verified_proofs() -> None:
    items: list[tuple[Incident, OracleContract]] = []
    for i in range(16):
        is_ui = i % 2 == 1
        inc = _make_incident(
            f"INC-B{i:02d}",
            shape="ui" if is_ui else "api",
            operation="ui.checkout.submit" if is_ui else "checkout.submit",
            outcome_class="wrong_state" if is_ui else "calculation_mismatch",
            expected_behavior=f"expected_contract_{i}",
        )
        oracle = OracleContract(
            expected_behavior=f"expected_contract_{i}",
            expected_status=None if is_ui else 200,
            expected_value=f"ok_{i}",
            page_method="CheckoutPage.submit_order" if is_ui else "",
        )
        items.append((inc, oracle))
    # 4 unsupported incidents reported separately
    for j in range(4):
        inc = _make_incident(
            f"INC-U{j:02d}",
            shape="grpc",
            operation="grpc.stream",
            outcome_class="timeout",
            expected_behavior=f"stream_done_{j}",
        )
        items.append((inc, OracleContract(expected_behavior=f"stream_done_{j}")))

    report = evaluate_incident_batch(
        items,
        red_sha="1" * 40,
        green_sha="2" * 40,
        runner=_pass_fail_runner(),
        forbidden_canaries=("CUST-CANARY-991",),
    )
    assert report["total"] == 20
    assert report["verified_count"] >= 15
    assert report["unsupported_count"] == 4
    assert "unsupported_pattern" in report["unsupported_reasons"]
    for proof in report["proofs"]:
        if proof.verified:
            assert proof.red_failed_expected is True
            assert proof.green_clean_runs >= 2
            assert proof.mutation_caught is True
            assert "CUST-CANARY-991" not in proof.generated_code


def test_m46_proposal_draft_only_no_premerge_coverage_then_merge_and_kill_switch(tmp_path: Path) -> None:
    store = IncidentStore(tmp_path)
    policy = SanitizerPolicy(project="demo")
    intake = store.ingest(
        {
            "incident_id": "INC-M46",
            "project": "demo",
            "build": "build-2026-12-01",
            "contract_id": "cart-v1",
            "shape": "api",
            "operation": "checkout.submit",
            "outcome_class": "calculation_mismatch",
            "trace_steps": ["checkout.submit"],
            "customer_inputs": {"email": "secret.customer@example.org"},
            "expected_behavior": "total_equals_110",
            "exported_at": "2026-12-23T01:00:00Z",
        },
        policy,
    )
    assert intake.accepted and intake.incident is not None
    inc = intake.incident
    oracle = OracleContract(expected_behavior="total_equals_110", expected_status=200, expected_value="110")
    proof = validate_regression_candidate(
        inc, oracle, red_sha="1" * 40, green_sha="2" * 40, runner=_pass_fail_runner(),
    )
    assert proof.verified is True

    # Stale QualityView blocks draft eligibility
    stale_view = QualityView(project="demo", watermark="1", incomplete=0, stale=True)
    blocked = propose_regression(tmp_path, incident=inc, proof=proof, quality_view=stale_view)
    assert blocked.draft_url is None and blocked.state == "rejected_stale_view"

    # Manual local draft works without connector, no trace_links created yet
    local_link = propose_regression(tmp_path, incident=inc, proof=proof, policy="local")
    assert isinstance(local_link, CoverageLink)
    assert local_link.state == "local_draft_only"
    assert local_link.draft_url is None and local_link.merged_case is None
    assert not (tmp_path / ".synapse/runtime/qa/trace_links.json").exists()
    assert not (tmp_path / ".synapse/runtime/qa/incidents/coverage_summary.json").exists()
    patch_file = Path(local_link.proposal_path)
    assert patch_file.is_file() and b"\r\n" not in patch_file.read_bytes()
    assert "secret.customer@example.org" not in patch_file.read_text(encoding="utf-8")

    # Authorized draft PR path creates draft only (never auto-merged)
    remote = FakeGitRemote()
    auth = HealAuthority(project="demo", allow_draft_pr=True, actor="qa-lead")
    pr_link = propose_regression(
        tmp_path, incident=inc, proof=proof, policy="draft-pr", authority=auth, remote=remote,
    )
    assert pr_link.state == "draft_pr_created"
    assert pr_link.draft_url is not None and pr_link.merged_case is None
    assert not (tmp_path / ".synapse/runtime/qa/trace_links.json").exists()

    # Reviewed merge updates trace_links.json and coverage_summary.json
    merged = record_reviewed_merge(
        tmp_path,
        incident_id=inc.incident_id,
        merged_case="tests/regressions/test_inc_m46.py::test_regression_inc_m46",
        reviewer="qa-lead",
        merge_sha="f" * 40,
        requirement_id="REQ-46",
    )
    assert merged.state == "merged"
    assert merged.merged_case == "tests/regressions/test_inc_m46.py::test_regression_inc_m46"
    trace_rows = json.loads((tmp_path / ".synapse/runtime/qa/trace_links.json").read_text(encoding="utf-8"))
    assert len(trace_rows) == 1 and trace_rows[0]["manual_case_id"] == "INC-M46"
    cov = json.loads((tmp_path / ".synapse/runtime/qa/incidents/coverage_summary.json").read_text(encoding="utf-8"))
    assert cov["merged_count"] == 1

    # Kill switch + revoke_derived removes derived artifacts cleanly
    revoked = quarantine_regression_proposals(tmp_path, incident_id=inc.incident_id, revoke_derived=True)
    assert revoked["revoked"] == 1
    assert not patch_file.exists()
    trace_after = json.loads((tmp_path / ".synapse/runtime/qa/trace_links.json").read_text(encoding="utf-8"))
    assert trace_after == []
    status_after = incident_coverage_status(tmp_path, project="demo")
    assert status_after["revoked"] == 1


def test_m46_cli_incident_routes_read_only_status_invalid_and_controls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    assert qa_platform.main(["incident", "--action", "status", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["incidents"] == 0 and payload["merged_cases"] == 0
    assert not (tmp_path / ".synapse").exists()

    # Denied missing --input
    assert qa_platform.main(["incident", "--action", "ingest", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)

    # Kill switch disable / enable
    assert qa_platform.main(["incident", "--action", "disable", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["intake_enabled"] is False
    assert qa_platform.main(["incident", "--action", "enable", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["intake_enabled"] is True

    # Ingest via JSON file
    raw_file = tmp_path / "incident_input.json"
    raw_file.write_text(
        json.dumps(
            {
                "incident_id": "INC-CLI-1",
                "project": "demo",
                "build": "b1",
                "contract_id": "c1",
                "shape": "api",
                "operation": "checkout.submit",
                "outcome_class": "calculation_mismatch",
                "trace_steps": ["checkout.submit"],
                "customer_inputs": {"user": "canary"},
                "expected_behavior": "total_equals_110",
            }
        ),
        encoding="utf-8",
    )
    assert qa_platform.main(["incident", "--action", "ingest", "--project", "demo", "--input", str(raw_file), "--json"]) == 0
    ingested = json.loads(capsys.readouterr().out)
    assert ingested["accepted"] is True and ingested["incident"]["incident_id"] == "INC-CLI-1"

    assert qa_platform.main(["incident", "--action", "quarantine", "--incident-id", "INC-CLI-1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["quarantined"] == 1
    assert qa_platform.main(["incident", "--action", "revoke", "--incident-id", "INC-CLI-1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["revoked"] == 1


def test_w1_03_env_isolation_crash_classification_and_needs_oracle_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Covers positive, negative, boundary, and resilience guards for W1-03 (RC-043)."""
    # Positive: an incident flagged needs_oracle=True succeeds once given an explicit valid OracleContract
    inc_needs = _make_incident("INC-ORACLE-OK", needs_oracle=True, expected_behavior="")
    oracle = OracleContract(
        expected_behavior="total_equals_110",
        expected_status=200,
        expected_field="result",
        expected_value="110",
    )
    proof_ok = validate_regression_candidate(
        inc_needs,
        oracle,
        red_sha="1" * 40,
        green_sha="2" * 40,
        runner=_pass_fail_runner(),
    )
    assert proof_ok.verified is True
    assert proof_ok.evidence_gap == ""

    # Negative: secret env vars like JIRA_API_TOKEN must never leak into child pytest subprocess
    monkeypatch.setenv("JIRA_API_TOKEN", "secret-jira-token-should-not-leak")
    monkeypatch.setenv("SYNAPSE_CUSTOM_SECRET", "top-secret-value")
    snap_env = tmp_path / "snap_env"
    snap_env.mkdir()
    (snap_env / "sut_app.py").write_text(
        "import os\n"
        "def execute_operation(op, inputs):\n"
        "    leaked = [k for k in ('JIRA_API_TOKEN', 'SYNAPSE_CUSTOM_SECRET') if k in os.environ]\n"
        "    return {'result': ','.join(leaked) or 'clean', 'status': 200}\n",
        encoding="utf-8",
    )
    env_code = (
        "from sut_app import execute_operation\n"
        "def test_env_clean():\n"
        "    assert execute_operation('checkout.submit', {})['result'] == 'clean'\n"
    )
    env_res = run_pytest_snapshot_phase("env", snap_env, env_code, "reg::demo::env", tmp_path / "work_env")
    assert env_res.outcome == TrialOutcome.PASS

    # Boundary: ZeroDivisionError / TypeError crashes in snapshot are INFRA_ERROR, not business FAIL
    snap_crash = tmp_path / "snap_crash"
    snap_crash.mkdir()
    (snap_crash / "sut_app.py").write_text(
        "def execute_operation(op, inputs):\n"
        "    return {'result': str(1 / 0), 'status': 200}\n",
        encoding="utf-8",
    )
    crash_code = (
        "from sut_app import execute_operation\n"
        "def test_crash():\n"
        "    assert execute_operation('checkout.submit', {})['result'] == '110'\n"
    )
    crash_res = run_pytest_snapshot_phase("crash", snap_crash, crash_code, "reg::demo::crash", tmp_path / "work_crash")
    assert crash_res.outcome == TrialOutcome.INFRA_ERROR
    assert "ZeroDivisionError" in crash_res.failure_signature

    # Resilience: fake runner returning FAIL with ZeroDivisionError/TypeError/NameError/AttributeError/RuntimeError is rejected
    for exc_name in ("ZeroDivisionError", "TypeError", "NameError", "AttributeError", "RuntimeError"):
        inc_res = _make_incident(f"INC-{exc_name.upper()}")
        proof_crash = validate_regression_candidate(
            inc_res,
            oracle,
            red_sha="1" * 40,
            green_sha="2" * 40,
            runner=_pass_fail_runner(
                red=TrialExecutionResult(outcome=TrialOutcome.FAIL, failure_signature=f"{exc_name}: boom")
            ),
        )
        assert proof_crash.verified is False
        assert "red_did_not_fail" in proof_crash.reasons


def test_w5_02b_frozen_dtos_defaults_slug_and_oracle_safety_bounds() -> None:
    """W5-02b (RC-045): Kill surviving qa_regression mutants on frozen DTOs, defaults, slug fallback, and oracle bounds."""
    from dataclasses import FrozenInstanceError
    import tools.orchestration.qa_regression as qr

    oracle = OracleContract(expected_behavior="total_equals_110")
    with pytest.raises(FrozenInstanceError):
        oracle.expected_behavior = "mut"  # type: ignore[misc]

    proof = RegressionProof(incident_id="i1", case_id="c1", red_sha="1" * 40, green_sha="2" * 40)
    assert proof.red_failed_expected is False
    assert proof.mutation_caught is False
    assert proof.cleaned_up is True
    assert proof.verified is False
    with pytest.raises(FrozenInstanceError):
        proof.verified = True  # type: ignore[misc]

    assert qr._slug("!!!") == "incident"
    assert qr._slug("INC-42") == "inc_42"

    inc = _make_incident("INC-ORACLE-CHK")
    assert qr.is_valid_independent_oracle(inc, OracleContract(expected_behavior="total_equals_110", fixture_budget_rows=0)) == (False, "unbounded_fixture")
    assert qr.is_valid_independent_oracle(inc, OracleContract(expected_behavior="total_equals_110", fixture_budget_rows=11)) == (False, "unbounded_fixture")
    assert qr.is_valid_independent_oracle(inc, OracleContract(expected_behavior="total_equals_110", fixture_budget_rows=1)) == (True, "")
    assert qr.is_valid_independent_oracle(inc, OracleContract(expected_behavior="ghp_1234567890abcdef123456")) == (False, "unsafe_oracle")
    assert qr.is_valid_independent_oracle(inc, OracleContract(expected_behavior="<script>alert(1)</script>")) == (False, "unsafe_oracle")


def _m26_pairs(qr, *, count: int = 20, missed_critical: bool = False, empty_truth: bool = False, saving_ratio: float = 0.30, oracle_ok: bool = True, receipt_ok: bool = True):
    pairs = []
    full_ms = 1000
    sel_ms = int(round(full_ms * (1.0 - saving_ratio)))
    for i in range(count):
        proj = "proj-a" if i < count // 2 else "proj-b"
        if empty_truth:
            full_defects = ()
            sel_defects = ()
            crit = ()
        elif i < 10:
            did = f"DEF-{i + 1:02d}"
            full_defects = (did, "", "FLK-1") if i == 1 else (did,)
            crit = (did, "", "FLK-1") if i == 0 else ()
            sel_defects = () if (missed_critical and i == 0) else ((did, "", "FLK-1") if i == 1 else (did,))
        elif i == 10:
            # Duplicate defect ID across pairs must be deduplicated
            full_defects = ("DEF-02",)
            sel_defects = ("DEF-02",)
            crit = ()
        else:
            full_defects = ()
            sel_defects = ()
            crit = ()
        pairs.append(
            qr.SelectionPairRecord(
                pair_id=f"pair-{i + 1:02d}",
                project=proj,
                build_sha=f"sha-{i + 1:02d}",
                full_wall_ms=full_ms,
                selected_wall_ms=sel_ms,
                full_confirmed_defects=full_defects,
                selected_confirmed_defects=sel_defects,
                critical_defects=crit,
                flaky_ids=("FLK-1",) if i == 2 else (),
                fallback_used=(i == 15),
                independent_oracle=oracle_ok,
                full_receipt_digest=f"{i + 1:064x}" if receipt_ok else "",
                change_kind=("test_only" if i == 16 else "deleted_path" if i == 17 else "unknown_dependency" if i == 18 else "code"),
            )
        )
    return tuple(pairs)


def test_m26_positive_selection_trial_and_r95_pilot_allow(tmp_path: Path) -> None:
    from dataclasses import FrozenInstanceError
    import json
    import tools.orchestration.qa_regression as qr
    from tools.report import qa_learning_pilot as qlp

    pairs = _m26_pairs(qr, count=20, saving_ratio=0.30)
    trial = qr.evaluate_selection_trial(pairs, candidate_sha="cand-m26")
    assert trial.candidate_sha == "cand-m26"
    assert trial.decision == "ALLOW"
    assert trial.status == "eligible_opt_in"
    assert trial.reduction_enabled is True
    assert trial.pair_count == 20
    assert trial.project_count == 2
    assert trial.confirmed_defect_count == 10
    assert trial.missed_critical == 0
    assert trial.critical_recall == 1.0
    assert trial.overall_recall == 1.0
    assert trial.median_time_saving == 0.3
    assert trial.fallback_count == 1
    assert trial.flaky_resolved_count == 1
    assert len(trial.full_receipt_digests) == 20
    assert len(trial.evidence_digest) == 64
    with pytest.raises(FrozenInstanceError):
        trial.reduction_enabled = False  # type: ignore[misc]

    manifest = {
        "revision": "rev-r95",
        "data_origin": "real_project",
        "synthetic": False,
        "independent_oracle": True,
        "pair_count": 20,
        "project_count": 2,
        "confirmed_defects": 10,
        "critical_permission_defect_included": True,
        "missed_critical": 0,
        "overall_recall": 0.95,
        "median_time_saving": 0.25,
        "full_receipts_retained": 20,
        "includes_test_only": True,
        "includes_deleted_path": True,
        "includes_unknown_dependency": True,
    }
    verdict = qlp.evaluate_r95_regression_pilot(manifest)
    assert verdict.accepted is True
    assert verdict.decision == "ALLOW"
    assert verdict.mode == "opt_in_eligible"
    assert verdict.reasons == ()
    assert len(verdict.evidence_digest) == 64
    with pytest.raises(FrozenInstanceError):
        verdict.accepted = False  # type: ignore[misc]

    mf = tmp_path / "r95_ok.json"
    mf.write_text(json.dumps(manifest), encoding="utf-8")
    assert qlp.main(["--r95", "--manifest", str(mf), "--json", "--require-accepted"]) == 0


def test_m26_negative_critical_miss_disables_reduction_and_synthetic_holds(tmp_path: Path) -> None:
    from dataclasses import FrozenInstanceError
    import json
    import tools.orchestration.qa_regression as qr
    from tools.report import qa_learning_pilot as qlp

    # One missed critical defect switches reduction OFF immediately
    bad_pairs = _m26_pairs(qr, count=20, missed_critical=True)
    trial_miss = qr.evaluate_selection_trial(bad_pairs, candidate_sha="miss-1")
    assert trial_miss.missed_critical == 1
    assert trial_miss.critical_recall == 0.0
    assert trial_miss.overall_recall == 0.9
    assert trial_miss.status == "critical_miss"
    assert trial_miss.decision == "DENY"
    assert trial_miss.reduction_enabled is False
    assert "critical_defect_missed" in trial_miss.reasons

    # Default flags & frozen dataclass guard on SelectionPairRecord
    raw_pair = qr.SelectionPairRecord(pair_id="p0", project="a", build_sha="b", full_wall_ms=0, selected_wall_ms=0)
    assert raw_pair.fallback_used is False
    assert raw_pair.independent_oracle is False
    with pytest.raises(FrozenInstanceError):
        raw_pair.pair_id = "mut"  # type: ignore[misc]
    zero_wall = qr.evaluate_selection_trial((raw_pair,), candidate_sha="zw")
    assert zero_wall.median_time_saving is None

    # Missing independent oracle or missing full receipt -> HOLD
    no_oracle = qr.evaluate_selection_trial(_m26_pairs(qr, oracle_ok=False), candidate_sha="no-or")
    assert no_oracle.decision == "HOLD"
    assert no_oracle.reduction_enabled is False
    assert "missing_independent_oracle" in no_oracle.reasons

    no_receipt = qr.evaluate_selection_trial(_m26_pairs(qr, receipt_ok=False), candidate_sha="no-rec")
    assert no_receipt.decision == "HOLD"
    assert no_receipt.reduction_enabled is False
    assert "missing_full_receipt" in no_receipt.reasons

    # Synthetic R95 manifest ALWAYS stays HOLD
    synth = {
        "revision": "rev-syn",
        "data_origin": "synthetic",
        "synthetic": True,
        "independent_oracle": True,
        "pair_count": 20,
        "project_count": 2,
        "confirmed_defects": 10,
        "critical_permission_defect_included": True,
        "missed_critical": 0,
        "overall_recall": 1.0,
        "median_time_saving": 0.4,
        "full_receipts_retained": 20,
        "includes_test_only": True,
        "includes_deleted_path": True,
        "includes_unknown_dependency": True,
    }
    v_syn = qlp.evaluate_r95_regression_pilot(synth)
    assert v_syn.accepted is False
    assert v_syn.decision == "HOLD"
    assert v_syn.mode == "shadow"
    assert "synthetic_or_unverified_origin" in v_syn.reasons

    # Missing edge-case change coverage holds R95
    missing_cov = {**synth, "data_origin": "real_project", "synthetic": False, "includes_deleted_path": False}
    v_cov = qlp.evaluate_r95_regression_pilot(missing_cov)
    assert v_cov.decision == "HOLD"
    assert "missing_deleted_path_case" in v_cov.reasons

    # Kill remaining pilot validation branches: missing revision, synthetic=True w/ real_project, missing oracle, insufficient pairs
    v_rev = qlp.evaluate_r95_regression_pilot({**missing_cov, "revision": ""})
    assert "missing_revision" in v_rev.reasons
    v_mix = qlp.evaluate_r95_regression_pilot({**missing_cov, "synthetic": True, "data_origin": "real_project"})
    assert "synthetic_or_unverified_origin" in v_mix.reasons
    v_or = qlp.evaluate_r95_regression_pilot({**missing_cov, "independent_oracle": False})
    assert "missing_independent_oracle" in v_or.reasons
    v_pr = qlp.evaluate_r95_regression_pilot({**missing_cov, "pair_count": 19})
    assert "insufficient_pairs" in v_pr.reasons

    mf_syn = tmp_path / "r95_syn.json"
    mf_syn.write_text(json.dumps(synth), encoding="utf-8")
    assert qlp.main(["--r95", "--manifest", str(mf_syn), "--require-accepted"]) == 1


def test_m26_boundary_empty_truth_insufficient_pairs_and_low_saving() -> None:
    import tools.orchestration.qa_regression as qr

    # Empty truth set -> inconclusive, HOLD, reduction disabled
    empty = qr.evaluate_selection_trial(_m26_pairs(qr, count=20, empty_truth=True), candidate_sha="empty")
    assert empty.status == "inconclusive"
    assert empty.decision == "HOLD"
    assert empty.reduction_enabled is False
    assert empty.confirmed_defect_count == 0
    assert empty.overall_recall is None

    # Low saving (0.20 < 0.25) -> HOLD
    low_sav = qr.evaluate_selection_trial(_m26_pairs(qr, count=20, saving_ratio=0.20), candidate_sha="sav")
    assert low_sav.decision == "HOLD"
    assert low_sav.reduction_enabled is False
    assert "time_saving_below_target" in low_sav.reasons

    # Exact 25% saving boundary passes
    exact_sav = qr.evaluate_selection_trial(_m26_pairs(qr, count=20, saving_ratio=0.25), candidate_sha="exact")
    assert exact_sav.decision == "ALLOW"
    assert exact_sav.reduction_enabled is True

    # Too few pairs & defects -> HOLD
    short = qr.evaluate_selection_trial(_m26_pairs(qr, count=9), candidate_sha="short")
    assert short.decision == "HOLD"
    assert "insufficient_pairs" in short.reasons
    assert "insufficient_defects" in short.reasons


def test_m26_resilience_digest_sensitivity_and_cli_corrupt_manifest(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import json
    import tools.orchestration.qa_regression as qr
    from tools.report import qa_learning_pilot as qlp

    t1 = qr.evaluate_selection_trial(_m26_pairs(qr, count=20), candidate_sha="c1")
    t2 = qr.evaluate_selection_trial(_m26_pairs(qr, count=20), candidate_sha="c2")
    assert t1.evidence_digest != t2.evidence_digest

    bad_mf = tmp_path / "bad.json"
    bad_mf.write_text("{bad-json", encoding="utf-8")
    assert qlp.main(["--r95", "--manifest", str(bad_mf), "--json"]) == 2
    out = json.loads(capsys.readouterr().out)
    assert out["decision"] == "HOLD"
    assert out["accepted"] is False
    assert any(r.startswith("invalid_manifest:") for r in out["reasons"])
