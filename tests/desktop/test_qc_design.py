# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Behavioral and boundary tests for desktop/qc_design.py."""
import sys

import pytest


def test_design_coverage_states_many_to_many_stale_and_build_separation(tmp_path):
    from desktop import qc_design, qc_store

    vault = tmp_path / "vault"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Checkout")
        r1 = store.save_requirement_version(pid, "AC-01", "spec", "1.0", "p:1", "Valid coupon", "Apply SAVE10")
        r2 = store.save_requirement_version(pid, "AC-02", "spec", "1.0", "p:2", "Expired coupon", "Reject OLD10")
        r3 = store.save_requirement_version(pid, "AC-03", "spec", "1.0", "p:3", "Empty cart", "Disable checkout")

        # TC-01 approved, covers AC-01 and AC-02 (1:N from TC to REQ, N:1 on AC-01)
        tc1 = store.save_case_draft(
            pid,
            "TC-01",
            "Coupon valid",
            (qc_store.StepDraft(1, "Apply SAVE10", "Discount 10% applied"),),
            requirement_refs=("AC-01", "AC-02"),
            preconditions="Cart has 1 item",
            test_data="SAVE10",
            priority="P0",
        )
        qc_store.approve_case(store, tc1, expected_revision=1, request_id="a1")

        # TC-02 approved, also links AC-01
        tc2 = store.save_case_draft(
            pid,
            "TC-02",
            "Coupon expired",
            (qc_store.StepDraft(1, "Apply OLD10", "Error banner displayed"),),
            requirement_refs=("AC-01",),
            preconditions="Cart has 1 item",
            test_data="OLD10",
            priority="P0",
        )
        qc_store.approve_case(store, tc2, expected_revision=1, request_id="a2")

        # TC-03 stays draft, links AC-03 (should be 'proposed', NOT approved/designed)
        store.save_case_draft(
            pid,
            "TC-03",
            "Empty cart checkout",
            (qc_store.StepDraft(1, "Open empty cart", "Checkout button disabled"),),
            requirement_refs=("AC-03",),
        )

        store.save_requirement_link(pid, "AC-01", "1.0", "p:1", r1["content_digest"], "TC-01", 1, build_id="B1")
        store.save_requirement_link(pid, "AC-01", "1.0", "p:1", r1["content_digest"], "TC-02", 1, build_id="B1")
        store.save_requirement_link(pid, "AC-02", "1.0", "p:2", r2["content_digest"], "TC-01", 1, build_id="B1")
        store.save_requirement_link(pid, "AC-03", "1.0", "p:3", r3["content_digest"], "TC-03", 1, build_id="B1")

        # Without JUnit results: 2/3 designed (approved), 0/3 verified on B1
        cov = qc_design.compute_coverage(store, pid, candidate_build="B1", junit_results={})
        assert cov.designed == 2
        assert cov.total == 3
        assert cov.verified_passed == 0
        assert cov.design_ratio == "2/3"
        assert cov.verified_ratio == "0/3"
        by_id = {row["requirement_id"]: row for row in cov.rows}
        assert by_id["AC-01"]["state"] == "reviewed"
        assert set(by_id["AC-01"]["linked_cases"]) == {"TC-01", "TC-02"}
        assert by_id["AC-02"]["state"] == "reviewed"
        assert by_id["AC-03"]["state"] == "proposed"

        # With candidate build B1 passing TC-01 only: AC-02 covered, AC-01 reviewed (TC-02 unexecuted on B1)
        cov_b1 = qc_design.compute_coverage(
            store, pid, candidate_build="B1", junit_results={("TC-01", "B1"): "passed"}
        )
        by_id_b1 = {row["requirement_id"]: row for row in cov_b1.rows}
        assert by_id_b1["AC-02"]["state"] == "covered"
        assert by_id_b1["AC-01"]["state"] == "reviewed"
        assert cov_b1.verified_passed == 1

        # Old build results must NOT mark candidate B2 as covered
        cov_b2 = qc_design.compute_coverage(
            store, pid, candidate_build="B2", junit_results={("TC-01", "B1"): "passed"}
        )
        assert cov_b2.verified_passed == 0

        # Requirement body changes with SAME ID -> existing link becomes 'stale'
        store.save_requirement_version(pid, "AC-02", "spec", "1.0", "p:2", "Expired coupon", "Reject OLD10 and log audit")
        cov_stale = qc_design.compute_coverage(store, pid, candidate_build="B1", junit_results={})
        by_id_stale = {row["requirement_id"]: row for row in cov_stale.rows}
        assert by_id_stale["AC-02"]["state"] == "stale"

        # Unlinked requirement -> 'untested' and missing_oracle False
        store.save_requirement_version(pid, "AC-04", "spec", "1.0", "p:4", "Guest flow", "Allow guest checkout")
        cov_u = qc_design.compute_coverage(store, pid, candidate_build="B1", junit_results={})
        by_id_u = {r["requirement_id"]: r for r in cov_u.rows}
        assert by_id_u["AC-04"]["state"] == "untested"
        assert by_id_u["AC-04"]["missing_oracle"] is False
        assert by_id_u["AC-01"]["missing_oracle"] is False

        # Linked draft case with blank expected result -> missing_oracle True
        no_exp = store.save_case_draft(
            pid,
            "TC-BLANK",
            "Blank oracle",
            (qc_store.StepDraft(1, "Do action", "   "),),
            requirement_refs=("AC-04",),
        )
        store.save_requirement_link(pid, "AC-04", "1.0", "p:4", by_id_u["AC-04"]["content_digest"], no_exp.case_id, no_exp.revision, build_id="B1")
        cov_blank = qc_design.compute_coverage(store, pid, candidate_build="B1", junit_results={})
        assert {r["requirement_id"]: r for r in cov_blank.rows}["AC-04"]["missing_oracle"] is True


def test_design_iso_projection_lint_and_missing_oracle(tmp_path):
    from desktop import qc_design, qc_store

    vault = tmp_path / "vault"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("LintDemo")
        store.save_case_draft(
            pid,
            "TC-L1",
            "Submit valid login",
            (qc_store.StepDraft(1, "Enter credentials and click Sign In", "Redirects to dashboard with HTTP 200"),),
            requirement_refs=("REQ-01",),
            preconditions="",
            test_data="",
            priority="P0",
        )
        store.save_case_draft(
            pid,
            "TC-L2",
            "Apply promo code",
            (qc_store.StepDraft(1, "Enter SAVE20 and submit", "Total drops by 20 percent"),),
            requirement_refs=("REQ-02",),
            preconditions="User signed in",
            test_data="SAVE20",
            priority="P2",
        )
        cases = store.list_cases(pid)
        md, missing = qc_design.project_cases_to_iso_markdown(cases)
        assert "TC ID | REQ ID | Module | Risk Level | Test Title" in md
        assert "TC-L1" in md and "REQ-01" in md and "Submit valid login" in md
        assert "Enter credentials and click Sign In" in md
        assert "Redirects to dashboard with HTTP 200" in md
        assert "User signed in" in md and "SAVE20" in md and "P2" in md
        # Missing metadata must be surfaced honestly, never guessed
        assert any("TC-L1: preconditions" == m for m in missing)
        assert any("TC-L1: test_data" == m for m in missing)
        assert not any(m.startswith("TC-L2:") for m in missing)

        report = qc_design.lint_cases(cases)
        assert "lint_result" in report
        assert report["missing_fields"] == missing
        assert "TC-L1" not in report["missing_oracles"]
        assert "TC-L2" not in report["missing_oracles"]

        # Missing oracle detection
        store.save_case_draft(
            pid,
            "TC-NO-ORACLE",
            "No expected check",
            (qc_store.StepDraft(1, "Click submit", "   "),),
        )
        oracle_report = qc_design.lint_cases(store.list_cases(pid))
        assert "TC-NO-ORACLE" in oracle_report["missing_oracles"]
        assert "TC-L1" not in oracle_report["missing_oracles"]


def test_design_checklist_meipass_resolution_and_zero_denominator(tmp_path, monkeypatch):
    from dataclasses import FrozenInstanceError
    from desktop import qc_design, qc_store

    # Checklist lookup works directly in repo checkout
    res = qc_design.lookup_field_checklist(fields=["email"])
    assert isinstance(res, dict) and res

    # Frozen _MEIPASS path resolution honored
    fake_meipass = tmp_path / "bundle"
    target = fake_meipass / "skills" / "02-test-design" / "rbt-manual-testing" / "references" / "field_validation_checklist.md"
    target.parent.mkdir(parents=True)
    real_path = qc_design.resolve_checklist_path()
    target.write_bytes(real_path.read_bytes())
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    assert qc_design.resolve_checklist_path() == target
    frozen_res = qc_design.lookup_field_checklist(fields=["email"])
    assert isinstance(frozen_res, dict) and frozen_res

    # Zero denominator boundary
    vault = tmp_path / "empty-vault"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Empty")
        cov = qc_design.compute_coverage(store, pid, candidate_build="B1")
        assert cov.total == 0
        assert cov.designed == 0
        assert cov.design_ratio == "unknown"
        assert cov.verified_ratio == "unknown"
        with pytest.raises(FrozenInstanceError):
            cov.total = 5  # type: ignore[misc]


def test_studio_m2_evidence_fixture_matrix_and_superseded_attempt(tmp_path):
    """Studio Phase A M2: freeze every coverage state, summary count, and B1/B2 retest separation for UI fixtures & Hub H18."""
    from desktop import qc_design, qc_runs, qc_store

    vault = tmp_path / "m2-vault"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("EvidenceMatrix")
        # Zero denominator before any requirement exists
        empty_cov = qc_design.compute_coverage(store, pid, candidate_build="B1")
        assert (empty_cov.total, empty_cov.designed, empty_cov.verified_passed) == (0, 0, 0)
        assert empty_cov.design_ratio == "unknown" and empty_cov.verified_ratio == "unknown"

        reqs = {}
        for rid, title, body in (
            ("AC-UNLINKED", "Unlinked req", "No case attached"),
            ("AC-DRAFT", "Draft only", "Only draft case"),
            ("AC-NO-ORACLE", "Missing oracle", "Draft with blank expected"),
            ("AC-REVIEWED", "Approved never run", "Approved but no run"),
            ("AC-FAILED", "Failed on B1", "Approved and failed on B1"),
            ("AC-B1-ONLY", "Passed on B1 only", "Approved, passed B1, unrun B2"),
            ("AC-MIXED", "Mixed approved cases", "One passed, one unrun"),
            ("AC-STALE", "Changed body", "Body changed after link"),
            ("AC-RETEST", "Failed B1 retested B2", "B1 fail retained, B2 pass"),
        ):
            reqs[rid] = store.save_requirement_version(pid, rid, "spec", "1.0", f"p:{rid}", title, body)

        def _make_approved(cid, title, req_ids, expected="Expected outcome visible"):
            c = store.save_case_draft(
                pid, cid, title,
                (qc_store.StepDraft(1, "Execute action", expected),),
                requirement_refs=tuple(req_ids), preconditions="Pre", test_data="Data", priority="P1",
            )
            return qc_store.approve_case(store, c, expected_revision=1, request_id=f"app-{cid}")

        def _link(rid, case_rec):
            r = reqs[rid]
            store.save_requirement_link(
                pid, rid, "1.0", f"p:{rid}", r["content_digest"],
                case_rec.case_id, case_rec.revision, build_id="B1",
            )

        c_draft = store.save_case_draft(pid, "TC-DRAFT", "Draft", (qc_store.StepDraft(1, "Do", "Check"),), requirement_refs=("AC-DRAFT",))
        c_blank = store.save_case_draft(pid, "TC-BLANK", "Blank", (qc_store.StepDraft(1, "Do", "   "),), requirement_refs=("AC-NO-ORACLE",))
        _link("AC-DRAFT", c_draft)
        _link("AC-NO-ORACLE", c_blank)

        c_rev = _make_approved("TC-REV", "Never run", ["AC-REVIEWED"])
        c_fail = _make_approved("TC-FAIL", "Fails B1", ["AC-FAILED"])
        c_b1 = _make_approved("TC-B1", "Passes B1", ["AC-B1-ONLY"])
        c_mix1 = _make_approved("TC-MIX1", "Mix pass", ["AC-MIXED"])
        c_mix2 = _make_approved("TC-MIX2", "Mix unrun", ["AC-MIXED"])
        c_stale = _make_approved("TC-STALE", "Stale", ["AC-STALE"])
        c_ret = _make_approved("TC-RET", "Retested", ["AC-RETEST"])

        _link("AC-REVIEWED", c_rev)
        _link("AC-FAILED", c_fail)
        _link("AC-B1-ONLY", c_b1)
        _link("AC-MIXED", c_mix1)
        _link("AC-MIXED", c_mix2)
        _link("AC-STALE", c_stale)
        _link("AC-RETEST", c_ret)

        # Mutate AC-STALE body after linking
        store.save_requirement_version(pid, "AC-STALE", "spec", "1.0", "p:AC-STALE", "Changed body", "Updated rule")

        # Real manual run: B1 fails TC-RET, B2 retest passes TC-RET (B1 failure stays intact)
        run = qc_runs.start_manual(store, pid, [(c_ret.case_id, c_ret.revision)], "B1", "staging", request_id="m2-start")
        att_b1 = run["attempts"][0]
        qc_runs.append_step(store, run["run_id"], att_b1["attempt_id"], 1, "Saw 500", "failed", 1, "m2-s1", reason="Server error")
        qc_runs.finish_attempt(store, run["run_id"], att_b1["attempt_id"], 2, "m2-f1")
        att_b2 = qc_runs.retest_attempt(store, run["run_id"], att_b1["attempt_id"], "B2", request_id="m2-ret")
        qc_runs.append_step(store, run["run_id"], att_b2.attempt_id, 1, "Saw 200", "passed", 1, "m2-s2")
        qc_runs.finish_attempt(store, run["run_id"], att_b2.attempt_id, 2, "m2-f2")

        junit_map = {
            ("TC-FAIL", "B1"): "failed",
            ("TC-B1", "B1"): "passed",
            ("TC-MIX1", "B1"): "passed",
            ("TC-STALE", "B1"): "passed",
            ("TC-RET", "B1"): "failed",
            ("TC-RET", "B2"): "passed",
        }
        cov_b1 = qc_design.compute_coverage(store, pid, candidate_build="B1", junit_results=junit_map)
        by_b1 = {r["requirement_id"]: r for r in cov_b1.rows}
        assert by_b1["AC-UNLINKED"]["state"] == "untested" and by_b1["AC-UNLINKED"]["missing_oracle"] is False
        assert by_b1["AC-UNLINKED"]["linked_cases"] == []
        assert by_b1["AC-DRAFT"]["state"] == "proposed" and by_b1["AC-DRAFT"]["missing_oracle"] is False
        assert by_b1["AC-NO-ORACLE"]["state"] == "proposed" and by_b1["AC-NO-ORACLE"]["missing_oracle"] is True
        assert by_b1["AC-REVIEWED"]["state"] == "reviewed"
        assert by_b1["AC-FAILED"]["state"] == "reviewed"
        assert by_b1["AC-B1-ONLY"]["state"] == "covered"
        assert by_b1["AC-MIXED"]["state"] == "reviewed"
        assert by_b1["AC-STALE"]["state"] == "stale"
        assert by_b1["AC-RETEST"]["state"] == "reviewed"
        # Designed: REVIEWED, FAILED, B1-ONLY, MIXED, RETEST = 5/9 (stale/unlinked/draft excluded)
        assert cov_b1.total == 9
        assert cov_b1.designed == 5 and cov_b1.design_ratio == "5/9"
        assert cov_b1.verified_passed == 1 and cov_b1.verified_ratio == "1/9"

        cov_b2 = qc_design.compute_coverage(store, pid, candidate_build="B2", junit_results=junit_map)
        by_b2 = {r["requirement_id"]: r for r in cov_b2.rows}
        assert by_b2["AC-B1-ONLY"]["state"] == "reviewed"
        assert by_b2["AC-RETEST"]["state"] == "covered"
        assert cov_b2.verified_passed == 1 and cov_b2.verified_ratio == "1/9"
        # B1 attempt remains failed even after B2 passed
        persisted = qc_runs.list_runs(store, pid)[0]
        assert {a["build_id"]: a["result"] for a in persisted["attempts"]} == {"B1": "failed", "B2": "passed"}


def test_m18_positive_dedup_five_stages_and_role_gaps(tmp_path):
    from desktop import qc_design, qc_store

    vault = tmp_path / "m18-pos"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("RBAC")
        r1 = store.save_requirement_version(pid, "AC-10", "spec", "1.0", "p:1", "Delete rule", "Only owner deletes", module="Core", role="owner")
        store.save_requirement_version(pid, "AC-11", "spec", "1.0", "p:2", "Audit export", "Missing cases", module="Core", role="owner")
        c1 = store.save_case_draft(
            pid, "TC-1", "Owner delete", (qc_store.StepDraft(1, "Delete", "Deleted"),),
            requirement_refs=("AC-10",), module="Core", role="owner",
        )
        c2 = store.save_case_draft(
            pid, "TC-2", "Owner delete duplicate", (qc_store.StepDraft(1, "Delete", "Deleted"),),
            requirement_refs=("AC-10",), module="Core", role="owner",
        )
        qc_store.approve_case(store, c1, expected_revision=1, request_id="m18-a1")
        qc_store.approve_case(store, c2, expected_revision=1, request_id="m18-a2")
        store.save_requirement_link(pid, "AC-10", "1.0", "p:1", r1["content_digest"], "TC-1", 1, build_id="B1")
        store.save_requirement_link(pid, "AC-10", "1.0", "p:1", r1["content_digest"], "TC-2", 1, build_id="B1")

        cov = qc_design.compute_coverage(
            store, pid, candidate_build="B1",
            junit_results={("TC-1", "B1"): "passed", ("TC-2", "B1"): "passed"},
            verified_evidence_refs={"AC-10": "ev_123"},
            expected_roles=("owner", "shared_editor", "viewer"),
        )
        # Deduplicated: AC-10 counted once despite 2 approved passing cases
        assert cov.total == 2
        assert cov.designed == 1
        assert cov.verified_passed == 1
        by_id = {row["requirement_id"]: row for row in cov.rows}
        ac10 = by_id["AC-10"]
        assert ac10["has_case"] is True
        assert ac10["has_approved_case"] is True
        assert ac10["executed_on_build"] is True
        assert ac10["passed_on_build"] is True
        assert ac10["verified_evidence_ref"] == "ev_123"
        ac11 = by_id["AC-11"]
        assert ac11["has_case"] is False
        assert ac11["verified_evidence_ref"] == ""
        assert any(g["kind"] == "missing_case" and g["requirement_id"] == "AC-11" for g in cov.gaps)
        role_gap = next(g for g in cov.gaps if g["kind"] == "missing_role" and g["requirement_id"] == "AC-10")
        assert set(role_gap["missing_roles"]) == {"shared_editor", "viewer"}
        assert cov.unresolved_count == len(cov.gaps) + len(cov.contradictions)


def test_m18_negative_unknown_requirement_and_revoked_role_contradictions(tmp_path):
    from desktop import qc_design, qc_store

    vault = tmp_path / "m18-neg"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Revoke")
        r1 = store.save_requirement_version(pid, "AC-1", "spec", "1.0", "p:1", "Edit", "Shared editor edits")
        store.save_requirement_version(pid, "AC-1", "spec", "2.0", "p:1", "Edit", "Only owner edits")
        c_unk = store.save_case_draft(
            pid, "TC-UNK", "Orphan ref", (qc_store.StepDraft(1, "Act", "Exp"),),
            requirement_refs=("AC-GHOST",), role="viewer",
        )
        qc_store.approve_case(store, c_unk, expected_revision=1, request_id="m18-u1")
        observations = [
            {"role": "owner", "stage": "before_revoke", "ui_visible": True, "allowed_op": True, "persisted_effect": True},
            {"role": "shared_editor", "stage": "after_revoke_pre_refresh", "ui_visible": True, "allowed_op": False, "persisted_effect": False},
            {"role": "shared_editor", "stage": "after_refresh", "ui_visible": False, "allowed_op": False, "persisted_effect": True},
            {"role": "viewer", "stage": "after_relogin", "ui_visible": False, "allowed_op": True, "persisted_effect": False},
        ]
        cov = qc_design.compute_coverage(
            store, pid, candidate_build="B1",
            role_observations=observations,
        )
        assert cov.verified_passed == 0
        assert any(g["kind"] == "unknown_requirement" and g["requirement_id"] == "AC-GHOST" for g in cov.gaps)
        kinds = {c["kind"] for c in cov.contradictions}
        assert "requirement_conflict" in kinds
        assert "revoked_role_effect" in kinds
        assert "visibility_effect_mismatch" in kinds
        assert len(cov.role_matrix) == 4
        # Never fabricate verified_evidence_ref when none passed
        assert all(row["verified_evidence_ref"] == "" for row in cov.rows)
        assert r1["external_id"] == "AC-1"


def test_m18_boundary_and_api_coverage_view_fields(tmp_path):
    from desktop import service

    vault = tmp_path.resolve() / "m18-api"
    prj = service.request(vault, {"op": "qc_project_save", "name": "ApiCov"})
    pid = prj["project_id"]
    empty = service.request(vault, {"op": "qc_coverage_view", "project_id": pid, "candidate_build": "B1"})
    assert empty["design_ratio"] == "unknown"
    assert empty["gaps"] == []
    assert empty["contradictions"] == []
    assert empty["unresolved_count"] == 0
    assert empty["role_matrix"] == []

    service.request(vault, {
        "op": "qc_requirement_save", "project_id": pid, "external_id": "AC-9",
        "doc_id": "s", "doc_version": "1.0", "source_anchor": "p:9", "title": "T", "body": "B",
    })
    with_obs = service.request(vault, {
        "op": "qc_coverage_view", "project_id": pid, "candidate_build": "B1",
        "expected_roles": ["owner", "viewer"],
        "role_observations": [{"role": "viewer", "stage": "after_relogin", "ui_visible": False, "allowed_op": False, "persisted_effect": False}],
    })
    assert with_obs["unresolved_count"] >= 1
    assert len(with_obs["role_matrix"]) == 1
    assert with_obs["role_matrix"][0]["stage"] == "after_relogin"
    assert with_obs["role_matrix"][0]["ui_visible"] is False


def test_m18_resilience_invalid_role_observations_rejected_cleanly(tmp_path):
    from desktop import qc_design, qc_store

    vault = tmp_path / "m18-res"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Res")
        store.save_requirement_version(pid, "AC-1", "s", "1.0", "p:1", "T", "B")
        res = qc_design.analyze_coverage_gaps(
            store, pid, candidate_build="B1",
            expected_roles=("owner",),
            role_observations=({"role": "", "stage": "after_refresh"}, {"role": "owner", "stage": ""}, "bad"),  # type: ignore[arg-type]
        )
        assert res["role_matrix"] == []
        assert any(g["kind"] == "missing_case" for g in res["gaps"])


def test_m18_evidence_outcome_conflict_and_before_revoke_clean(tmp_path):
    from desktop import qc_design, qc_store

    vault = tmp_path / "m18-conf"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Conf")
        r1 = store.save_requirement_version(pid, "AC-10", "s", "1.0", "p:1", "Pay", "Pay flow", role="buyer")
        c1 = store.save_case_draft(
            pid, "TC-10", "Pay case", (qc_store.StepDraft(1, "Pay", "Receipt"),),
            requirement_refs=("AC-10",), role="buyer",
        )
        qc_store.approve_case(store, c1, expected_revision=1, request_id="m18c-a1")
        store.save_requirement_link(pid, "AC-10", "1.0", "p:1", r1["content_digest"], "TC-10", 1, build_id="B1")

        # Claimed evidence ref while candidate failed -> evidence_outcome_conflict + verified_evidence_ref withheld
        cov_fail = qc_design.compute_coverage(
            store, pid, candidate_build="B1",
            junit_results={("TC-10", "B1"): "failed"},
            verified_evidence_refs={"AC-10": "ev_stale"},
            expected_roles=("buyer",),
            role_observations=(
                {"role": "owner", "stage": "before_revoke", "ui_visible": True, "allowed_op": True, "persisted_effect": True},
                {"role": "viewer", "stage": "after_refresh", "ui_visible": True, "allowed_op": False, "persisted_effect": False},
            ),
        )
        assert cov_fail.gaps == ()
        assert {c["kind"] for c in cov_fail.contradictions} == {"evidence_outcome_conflict"}
        assert cov_fail.rows[0]["verified_evidence_ref"] == ""
        assert cov_fail.rows[0]["executed_on_build"] is True
        assert cov_fail.rows[0]["passed_on_build"] is False

        # Verify CoverageView default unresolved_count==0, omitted role_observation flags default False,
        # and duplicate requirement versions deduplicate missing_case while recording requirement_conflict.
        bare = qc_design.CoverageView(0, 0, 0, "unknown", "unknown", "B1", (), {})
        assert bare.unresolved_count == 0
        store.save_requirement_version(pid, "AC-DUP", "s", "1.0", "p:d", "Dup", "Rule A")
        store.save_requirement_version(pid, "AC-DUP", "s", "2.0", "p:d", "Dup", "Rule B")
        res_dup = qc_design.analyze_coverage_gaps(
            store, pid, candidate_build="B1",
            role_observations=({"role": "viewer", "stage": "after_refresh"},),
        )
        assert res_dup["role_matrix"] == [{
            "role": "viewer", "stage": "after_refresh",
            "ui_visible": False, "allowed_op": False, "persisted_effect": False,
        }]
        assert len([g for g in res_dup["gaps"] if g["kind"] == "missing_case" and g["requirement_id"] == "AC-DUP"]) == 1
        assert len([c for c in res_dup["contradictions"] if c["kind"] == "requirement_conflict" and c["requirement_id"] == "AC-DUP"]) >= 1
