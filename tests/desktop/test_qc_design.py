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
