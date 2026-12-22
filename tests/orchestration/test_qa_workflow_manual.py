# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Acceptance contract for /manual requirement and case traceability via qa_workflow_bridge."""
from __future__ import annotations

from pathlib import Path

import pytest

from tools.orchestration import workflow_cli as wc
from tools.orchestration.qa_case import CaseKey, canonical_project_id
from tools.orchestration import qa_workflow_bridge as br


def _require_m5b() -> None:
    assert hasattr(wc, "reconcile_manual_automation_links"), (
        "workflow_cli.reconcile_manual_automation_links not implemented yet"
    )


def test_positive_manual_links_two_variants_reverse_lookup_and_independent_verdict(tmp_path: Path) -> None:
    _require_m5b()
    proj = canonical_project_id(tmp_path)
    key_v1 = CaseKey(project=proj, case_id="case_tax_var1", env="linux", revision="rev1")
    key_v2 = CaseKey(project=proj, case_id="case_tax_var2", env="linux", revision="rev1")
    linker = br.WorkflowPrincipal(workflow="manual", rights=frozenset({"read", "link"}))

    # Record passing automation evidence for both variants
    ingest_p = br.WorkflowPrincipal(workflow="solo", rights=frozenset({"read", "ingest"}))
    br.ingest_workflow_evidence(
        tmp_path,
        principal=ingest_p,
        project=proj,
        env="linux",
        revision="rev1",
        producer="solo",
        trust="local",
        phase="green",
        purpose="verification",
        receipt_ref="rcpt-m5b",
        results=[{
            "path": "tests/test_tax.py",
            "engine": "pytest",
            "sha256": "1" * 64,
            "status": "passed",
            "exit_code": 0,
            "cases": [{"name": "test_tax", "status": "passed"}, {"name": "test_tax", "status": "passed"}],
            "attempts": [
                {"case_id": "case_tax_var1", "name": "test_tax", "suite": "T", "param_token": "hmac:aaa", "attempt": 1, "outcome": "passed", "duration_ms": 10, "ordinal": 1, "error_kind": ""},
                {"case_id": "case_tax_var2", "name": "test_tax", "suite": "T", "param_token": "hmac:bbb", "attempt": 1, "outcome": "passed", "duration_ms": 12, "ordinal": 2, "error_kind": ""},
            ],
        }],
        started_ns=1700000000000005000,
    )

    mapping = [
        {"requirement_id": "REQ-TAX-01", "manual_case_id": "TC-TAX-01", "case_keys": [key_v1, key_v2]},
        {"requirement_id": "REQ-TAX-01", "manual_case_id": "TC-TAX-02", "case_keys": [key_v2]},
    ]
    res1 = wc.reconcile_manual_automation_links(
        str(tmp_path), mapping=mapping, approved=True, principal=linker, lookup={"case_id": "case_tax_var1"},
    )
    res2 = wc.reconcile_manual_automation_links(
        str(tmp_path), mapping=mapping, approved=True, principal=linker, lookup={"manual_case_id": "TC-TAX-01"},
    )
    assert res1["inserted"] == 3
    assert res2["inserted"] == 0
    assert res1["unmapped"] == []
    assert res1["ambiguous"] == []
    assert res1["rejected"] == []
    assert [(x["manual_case_id"], x["requirement_id"]) for x in res1["lookup"]] == [("TC-TAX-01", "REQ-TAX-01")]
    assert {x["case_id"] for x in res2["lookup"]} == {"case_tax_var1", "case_tax_var2"}
    assert res1["runner_invocations"] == 0

    # Automation PASS must NOT turn a failing manual workflow result into passed
    payload = wc.run_manual_workflow(
        repo_root=str(tmp_path),
        fields_csv="unknown_nonexistent_field_xyz",
        trace_mapping=mapping,
        approve_trace_links=True,
        trace_lookup={"case_id": "case_tax_var2"},
        qa_principal=linker,
    )
    assert payload["passed"] is False
    trace = payload["qa_traceability"]
    assert trace["inserted"] == 0
    assert {x["manual_case_id"] for x in trace["lookup"]} == {"TC-TAX-01", "TC-TAX-02"}


def test_negative_cross_project_raw_param_unapproved_and_permission_denied(tmp_path: Path) -> None:
    _require_m5b()
    proj = canonical_project_id(tmp_path)
    linker = br.WorkflowPrincipal(workflow="manual", rights=frozenset({"read", "link"}))
    reader = br.WorkflowPrincipal(workflow="manual", rights=frozenset({"read"}))

    foreign = CaseKey(project="foreign-proj-999", case_id="case_foreign", env="linux", revision="rev1")
    raw_param = CaseKey(project=proj, case_id="test_tax[secret_canary]", env="linux", revision="rev1")
    bad_mapping = [
        {"requirement_id": "REQ-1", "manual_case_id": "TC-1", "case_keys": [foreign]},
        {"requirement_id": "REQ-2", "manual_case_id": "TC-2", "case_keys": [raw_param]},
    ]
    res = wc.reconcile_manual_automation_links(str(tmp_path), mapping=bad_mapping, approved=True, principal=linker)
    assert res["inserted"] == 0
    assert len(res["rejected"]) == 2
    assert any(r["reason"] == "foreign_project" for r in res["rejected"])
    assert any(r["reason"] == "invalid_case_id" for r in res["rejected"])

    # Unapproved mapping previews without writing anything
    valid_key = CaseKey(project=proj, case_id="case_valid_01", env="linux", revision="rev1")
    preview = wc.reconcile_manual_automation_links(
        str(tmp_path),
        mapping=[{"requirement_id": "REQ-3", "manual_case_id": "TC-3", "case_keys": [valid_key]}],
        approved=False,
        principal=linker,
    )
    assert preview["persisted"] is False
    assert preview["inserted"] == 0
    assert not (tmp_path / ".synapse").exists()

    # Principal without link right raises PermissionError on approved write
    with pytest.raises(PermissionError):
        wc.reconcile_manual_automation_links(
            str(tmp_path),
            mapping=[{"requirement_id": "REQ-3", "manual_case_id": "TC-3", "case_keys": [valid_key]}],
            approved=True,
            principal=reader,
        )


def test_boundary_unmapped_ambiguous_and_empty_mapping(tmp_path: Path) -> None:
    _require_m5b()
    proj = canonical_project_id(tmp_path)
    linker = br.WorkflowPrincipal(workflow="manual", rights=frozenset({"read", "link"}))

    # Empty mapping creates zero files
    empty = wc.reconcile_manual_automation_links(str(tmp_path), mapping=[], approved=True, principal=linker)
    assert empty["inserted"] == 0
    assert not (tmp_path / ".synapse").exists()

    # Missing automation case_id flagged in unmapped; ambiguous candidates flagged separately
    edge_mapping = [
        {"requirement_id": "REQ-U", "manual_case_id": "TC-UNMAPPED", "case_keys": []},
        {"requirement_id": "REQ-A", "manual_case_id": "TC-AMB", "candidates": ["cand_a", "cand_b"]},
        {"requirement_id": "REQ-M", "manual_case_id": "", "case_keys": [CaseKey(proj, "c1", "linux", "rev1")]},
    ]
    res = wc.reconcile_manual_automation_links(str(tmp_path), mapping=edge_mapping, approved=True, principal=linker)
    assert res["inserted"] == 0
    assert "TC-UNMAPPED" in [x["manual_case_id"] for x in res["unmapped"]]
    assert "TC-AMB" in [x["manual_case_id"] for x in res["ambiguous"]]
    assert len(res["rejected"]) == 1
    assert not (tmp_path / ".synapse").exists()


def test_resilience_manual_lookup_path_unchanged_without_trace(tmp_path: Path) -> None:
    _require_m5b()
    payload = wc.run_manual_workflow(repo_root=str(tmp_path), fields_csv="email")
    assert payload["passed"] is True
    assert "qa_traceability" not in payload
    assert not (tmp_path / ".synapse").exists()
