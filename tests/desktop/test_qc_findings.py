# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Behavioral, redaction, provenance, and boundary tests for desktop/qc_findings.py."""
from dataclasses import FrozenInstanceError

import pytest


def test_findings_redaction_provenance_and_retest_resolution(tmp_path):
    from desktop import qc_findings, qc_runs, qc_store, service

    vault = tmp_path.resolve() / "qa"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Checkout")
        c = store.save_case_draft(
            pid,
            "TC-02",
            "Expired coupon secret-title",
            (qc_store.StepDraft(1, "Apply OLD10 with Bearer eyJhbGciOiJIUzI1NiJ9.aaa.bbb", "Show expired message"),),
            priority="P0",
        )
        qc_store.approve_case(store, c, expected_revision=1, request_id="f-app")
        run = qc_runs.start_manual(store, pid, [("TC-02", 1)], "B1", "staging", request_id="f-run")
        att = run["attempts"][0]
        qc_runs.append_step(
            store,
            run["run_id"],
            att["attempt_id"],
            1,
            "Error at C:\\" + "Users\\alice\\secret.py or /" + "Users/alice/app/token.txt password=SuperSecret123 api_key=sk-1234567890abcdef",
            "failed",
            expected_revision=1,
            request_id="f-s1",
            reason="API 500 with token=ghp_1234567890abcdefghij",
        )
        qc_runs.finish_attempt(store, run["run_id"], att["attempt_id"], expected_revision=2, request_id="f-fin")

        # Separate provenance check via review_evidence
        scope = qc_store.WorkScope(pid, "B1", "staging", 1)
        m_ref = qc_runs.EvidenceRef(scope, "manual", "qa-1", att["attempt_id"], "a" * 64, "att.png")
        v_ref = qc_runs.EvidenceRef(scope, "vault", "m23s", "obs-9", "b" * 64, "obs-9")
        m_lines = qc_findings.review_evidence(scope, m_ref)
        v_lines = qc_findings.review_evidence(scope, v_ref)
        assert any("manual" in ln.lower() for ln in m_lines)
        assert any("vault" in ln.lower() for ln in v_lines)
        assert m_lines != v_lines

        # Cross-project evidence ref rejected
        wrong_scope = qc_store.WorkScope("other_prj", "B1", "staging", 1)
        with pytest.raises(qc_store.ValidationError, match="project|scope"):
            qc_findings.review_evidence(wrong_scope, m_ref)

        # Create sanitized local bug draft
        draft = qc_findings.create_finding_draft(
            store,
            pid,
            run["run_id"],
            att["attempt_id"],
            request_id="f-draft-1",
            include_private_title=False,
        )
        assert isinstance(draft, qc_findings.FindingDraft)
        assert draft.origin == "manual"
        assert draft.status == "draft"
        assert "SuperSecret123" not in draft.preview_markdown
        assert "sk-1234567890abcdef" not in draft.preview_markdown
        assert "ghp_1234567890abcdefghij" not in draft.preview_markdown
        assert "eyJhbGciOiJIUzI1NiJ9" not in draft.preview_markdown
        assert ("/" + "Users/alice") not in draft.preview_markdown
        assert ("C:\\" + "Users\\alice") not in draft.preview_markdown
        assert "secret-title" not in draft.preview_markdown
        assert "missing evidence" in draft.preview_markdown.lower() or "no attachment" in draft.preview_markdown.lower()
        assert "B1" in draft.preview_markdown and "staging" in draft.preview_markdown

        # Frozen immutability
        with pytest.raises(FrozenInstanceError):
            draft.status = "resolved"  # type: ignore[misc]

        # Default include_private_title=False must hide private title
        default_draft = qc_findings.create_finding_draft(
            store, pid, run["run_id"], att["attempt_id"], request_id="f-draft-default"
        )
        assert "secret-title" not in default_draft.preview_markdown

        # Passed step actual must NOT pollute error message; empty reason/actual uses fallback
        c_pass = store.save_case_draft(
            pid, "TC-PASS-ERR", "Two steps",
            (qc_store.StepDraft(1, "Step one", "OK"), qc_store.StepDraft(2, "Step two", "OK")),
        )
        qc_store.approve_case(store, c_pass, expected_revision=1, request_id="fp-app")
        r_pass = qc_runs.start_manual(store, pid, [("TC-PASS-ERR", 1)], "B1", "staging", request_id="fp-run")
        ap = r_pass["attempts"][0]
        qc_runs.append_step(store, r_pass["run_id"], ap["attempt_id"], 1, "PASSED_NOTE_SHOULD_HIDE", "passed", expected_revision=1, request_id="fp-s1")
        qc_runs.append_step(store, r_pass["run_id"], ap["attempt_id"], 2, "", "failed", expected_revision=2, request_id="fp-s2", reason="Expected dialog absent")
        qc_runs.finish_attempt(store, r_pass["run_id"], ap["attempt_id"], expected_revision=3, request_id="fp-fin")
        empty_err_draft = qc_findings.create_finding_draft(store, pid, r_pass["run_id"], ap["attempt_id"], request_id="fp-draft")
        assert "PASSED_NOTE_SHOULD_HIDE" not in empty_err_draft.preview_markdown.split("Error", 1)[-1].split("Steps", 1)[0]
        assert "Manual assertion failure" in empty_err_draft.preview_markdown

        # Idempotent replay returns same draft
        replay = qc_findings.create_finding_draft(
            store, pid, run["run_id"], att["attempt_id"], request_id="f-draft-1"
        )
        assert replay.draft_id == draft.draft_id

        # Non-passing retest cannot resolve draft
        rt = qc_runs.retest_attempt(store, run["run_id"], att["attempt_id"], "B2", request_id="f-rt")
        with pytest.raises(qc_store.ValidationError, match="pass"):
            qc_findings.link_retest_resolution(
                store, pid, draft.draft_id, rt.attempt_id, tester_confirmed=True, expected_row_version=1
            )

        # Pass retest -> tester-confirmed resolution succeeds
        qc_runs.append_step(store, run["run_id"], rt.attempt_id, 1, "Expired error shown", "passed", expected_revision=1, request_id="f-rt-s1")
        qc_runs.finish_attempt(store, run["run_id"], rt.attempt_id, expected_revision=2, request_id="f-rt-fin")

        # Unconfirmed resolution rejected (AI/auto cannot close!)
        with pytest.raises(qc_store.ValidationError, match="confirm|human|tester"):
            qc_findings.link_retest_resolution(
                store, pid, draft.draft_id, rt.attempt_id, tester_confirmed=False, expected_row_version=1
            )

        resolved = qc_findings.link_retest_resolution(
            store, pid, draft.draft_id, rt.attempt_id, tester_confirmed=True, expected_row_version=1
        )
        assert resolved.status == "resolved"
        assert resolved.linked_retest_id == rt.attempt_id

        # Encrypted body inside sqlite (no plaintext error leaked)
        raw_db = (store.root / "qc.sqlite3").read_bytes()
        assert b"SuperSecret123" not in raw_db

        # Clustering helper reuses qa_diagnosis.cluster_failures safely
        clusters = qc_findings.group_compatible_failures([
            {"case_id": "TC-02", "error": "Timeout waiting for button", "origin": "manual"},
            {"case_id": "TC-03", "error": "Timeout waiting for button", "origin": "manual"},
            {"case_id": "TC-09", "error": "Timeout waiting for button", "origin": "vault"},
        ])
        assert isinstance(clusters, dict) and "manual" in clusters and "vault" in clusters
        # Never merge different origins into a single cluster!
        assert len(clusters["manual"]) >= 1 and len(clusters["vault"]) >= 1

    # API route check
    listed = service.request(vault, {"op": "qc_finding_list", "project_id": pid})
    assert len(listed["findings"]) == 3
    preview = service.request(vault, {"op": "qc_finding_preview", "project_id": pid, "draft_id": draft.draft_id})
    assert "SuperSecret123" not in preview["preview_markdown"]


# ---------------------------------------------------------------------------
# M30: From failure to retest lineage, diagnostic reruns, and idempotent restart
# ---------------------------------------------------------------------------


def _m30_seed_failure(store, qc_runs, qc_store, pid: str, case_id: str, build_id: str, req_prefix: str):
    c = store.save_case_draft(
        pid, case_id, f"Case {case_id}",
        (qc_store.StepDraft(1, "Execute action", "Expected result"),),
    )
    qc_store.approve_case(store, c, expected_revision=1, request_id=f"{req_prefix}-app")
    run = qc_runs.start_manual(store, pid, [(case_id, 1)], build_id, "staging", request_id=f"{req_prefix}-run")
    att = run["attempts"][0]
    qc_runs.append_step(
        store, run["run_id"], att["attempt_id"], 1, "Failed assertion", "failed",
        expected_revision=1, request_id=f"{req_prefix}-s1", reason="mismatch",
    )
    qc_runs.finish_attempt(store, run["run_id"], att["attempt_id"], expected_revision=2, request_id=f"{req_prefix}-fin")
    draft = qc_findings_mod().create_finding_draft(
        store, pid, run["run_id"], att["attempt_id"], request_id=f"{req_prefix}-draft",
    )
    return run, att, draft


def qc_findings_mod():
    from desktop import qc_findings
    return qc_findings


def test_m30_positive_newer_build_pass_resolves_once_across_restart(tmp_path):
    from dataclasses import FrozenInstanceError
    from desktop import qc_findings, qc_runs, qc_store

    vault = tmp_path.resolve() / "qa-m30-pos"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Billing")
        run, orig, draft = _m30_seed_failure(store, qc_runs, qc_store, pid, "TC-30A", "B1", "p30")
        rt = qc_runs.retest_attempt(store, run["run_id"], orig["attempt_id"], "B2", request_id="p30-rt")
        qc_runs.append_step(store, run["run_id"], rt.attempt_id, 1, "Fixed", "passed", expected_revision=1, request_id="p30-rt-s1")
        qc_runs.finish_attempt(store, run["run_id"], rt.attempt_id, expected_revision=2, request_id="p30-rt-fin")

        lineage = qc_runs.validate_retest_lineage(store, pid, orig["attempt_id"], rt.attempt_id)
        assert lineage["valid"] is True
        assert lineage["can_resolve"] is True
        assert lineage["mode"] == "verified_retest"
        assert lineage["reason"] == "eligible"
        assert lineage["original_build_id"] == "B1"
        assert lineage["retest_build_id"] == "B2"

        link1 = qc_findings.bind_retest_to_finding(
            store, pid, draft.draft_id, rt.attempt_id,
            candidate_sha="a" * 40, tester_confirmed=True, expected_row_version=1,
        )
        assert isinstance(link1, qc_findings.RetestLink)
        assert link1.status == "resolved"
        assert link1.unresolved == 0
        assert link1.mode == "verified_retest"
        assert link1.reason == "linked"
        assert link1.idempotent_replay is False
        assert link1.original_attempt_id == orig["attempt_id"]
        assert link1.retest_attempt_id == rt.attempt_id
        import hashlib
        import json
        expected_dig = hashlib.sha256(
            json.dumps(
                {
                    "candidate_sha": "caf\u00e9",
                    "project_id": pid,
                    "draft_id": draft.draft_id,
                    "original_attempt_id": orig["attempt_id"],
                    "retest_attempt_id": rt.attempt_id,
                    "original_build_id": "B1",
                    "retest_build_id": "B2",
                    "evidence_digests": [],
                },
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=True,
            ).encode("utf-8")
        ).hexdigest()
        assert qc_findings._retest_link_digest("caf\u00e9", pid, draft.draft_id, orig["attempt_id"], rt.attempt_id, "B1", "B2", []) == expected_dig
        assert len(link1.evidence_digest) == 64
        with pytest.raises(FrozenInstanceError):
            link1.status = "blocked"  # type: ignore[misc]

    # Reopen store (simulating app restart): original failure retained, replay links exactly once
    with qc_store.QCStore(vault) as reopened:
        after_orig = next(a for a in qc_runs.get_run(reopened, run["run_id"])["attempts"] if a["attempt_id"] == orig["attempt_id"])
        assert after_orig["result"] == "failed"
        saved = qc_findings.preview_finding(reopened, pid, draft.draft_id)
        assert saved.status == "resolved"
        assert saved.linked_retest_id == rt.attempt_id
        assert saved.row_version == 2

        link2 = qc_findings.bind_retest_to_finding(
            reopened, pid, draft.draft_id, rt.attempt_id,
            candidate_sha="a" * 40, tester_confirmed=True, expected_row_version=1,
        )
        assert link2.status == "resolved"
        assert link2.unresolved == 0
        assert link2.reason == "already_linked"
        assert link2.idempotent_replay is True
        assert link2.evidence_digest == link1.evidence_digest
        assert qc_findings.preview_finding(reopened, pid, draft.draft_id).row_version == 2


def test_m30_negative_failed_blocked_pending_and_same_build_cannot_resolve(tmp_path):
    from desktop import qc_findings, qc_runs, qc_store

    vault = tmp_path.resolve() / "qa-m30-neg"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Orders")
        run, orig, draft = _m30_seed_failure(store, qc_runs, qc_store, pid, "TC-30B", "B1", "n30")

        # Pending rerun cannot resolve
        rt_pend = qc_runs.retest_attempt(store, run["run_id"], orig["attempt_id"], "B2", request_id="n30-rt1")
        r_pend = qc_findings.bind_retest_to_finding(
            store, pid, draft.draft_id, rt_pend.attempt_id,
            candidate_sha="b" * 40, tester_confirmed=True, expected_row_version=1,
        )
        assert r_pend.status == "rejected" and r_pend.unresolved == 1 and r_pend.reason == "retest_pending"

        # Blocked rerun cannot resolve
        qc_runs.append_step(store, run["run_id"], rt_pend.attempt_id, 1, "Env down", "blocked", expected_revision=1, request_id="n30-rt1-s1")
        qc_runs.finish_attempt(store, run["run_id"], rt_pend.attempt_id, expected_revision=2, request_id="n30-rt1-fin")
        r_blk = qc_findings.bind_retest_to_finding(
            store, pid, draft.draft_id, rt_pend.attempt_id,
            candidate_sha="b" * 40, tester_confirmed=True, expected_row_version=1,
        )
        assert r_blk.status == "rejected" and r_blk.unresolved == 1 and r_blk.reason == "retest_blocked"

        # Failed rerun cannot resolve
        rt_fail = qc_runs.retest_attempt(store, run["run_id"], orig["attempt_id"], "B3", request_id="n30-rt2")
        qc_runs.append_step(store, run["run_id"], rt_fail.attempt_id, 1, "Still bad", "failed", expected_revision=1, request_id="n30-rt2-s1")
        qc_runs.finish_attempt(store, run["run_id"], rt_fail.attempt_id, expected_revision=2, request_id="n30-rt2-fin")
        r_fail = qc_findings.bind_retest_to_finding(
            store, pid, draft.draft_id, rt_fail.attempt_id,
            candidate_sha="b" * 40, tester_confirmed=True, expected_row_version=1,
        )
        assert r_fail.status == "rejected" and r_fail.unresolved == 1 and r_fail.reason == "retest_failed"

        # Same-build passing rerun requires newer build unless diagnostic_rerun=True
        rt_same = qc_runs.retest_attempt(store, run["run_id"], orig["attempt_id"], "B1", request_id="n30-rt3")
        qc_runs.append_step(store, run["run_id"], rt_same.attempt_id, 1, "Passed locally", "passed", expected_revision=1, request_id="n30-rt3-s1")
        qc_runs.finish_attempt(store, run["run_id"], rt_same.attempt_id, expected_revision=2, request_id="n30-rt3-fin")
        r_same = qc_findings.bind_retest_to_finding(
            store, pid, draft.draft_id, rt_same.attempt_id,
            candidate_sha="b" * 40, tester_confirmed=True, expected_row_version=1,
        )
        assert r_same.status == "rejected" and r_same.unresolved == 1 and r_same.reason == "requires_newer_build"

        # Explicit diagnostic rerun records linkage WITHOUT resolving draft
        r_diag = qc_findings.bind_retest_to_finding(
            store, pid, draft.draft_id, rt_same.attempt_id,
            candidate_sha="b" * 40, tester_confirmed=True, expected_row_version=1,
            diagnostic_rerun=True,
        )
        assert r_diag.status == "diagnostic_recorded" and r_diag.unresolved == 1
        assert r_diag.mode == "diagnostic_rerun" and r_diag.reason == "diagnostic_rerun_cannot_resolve"
        assert r_diag.idempotent_replay is False
        assert qc_findings.preview_finding(store, pid, draft.draft_id).status == "draft"
        assert next(a for a in qc_runs.get_run(store, run["run_id"])["attempts"] if a["attempt_id"] == orig["attempt_id"])["result"] == "failed"


def test_m30_boundary_stale_mismatch_cross_project_and_confirmation_gate(tmp_path):
    from desktop import qc_findings, qc_runs, qc_store

    vault = tmp_path.resolve() / "qa-m30-bnd"
    with qc_store.QCStore(vault) as store:
        pid_a = store.create_project("ProjA")
        pid_b = store.create_project("ProjB")

        # Create an earlier passing run (stale rerun created before failure!)
        c_old = store.save_case_draft(pid_a, "TC-30C", "Case C", (qc_store.StepDraft(1, "Do", "Ok"),))
        qc_store.approve_case(store, c_old, expected_revision=1, request_id="b30-old-app")
        r_old = qc_runs.start_manual(store, pid_a, [("TC-30C", 1)], "B0", "staging", request_id="b30-old-run")
        att_old = r_old["attempts"][0]
        qc_runs.append_step(store, r_old["run_id"], att_old["attempt_id"], 1, "Ok", "passed", expected_revision=1, request_id="b30-old-s1")
        qc_runs.finish_attempt(store, r_old["run_id"], att_old["attempt_id"], expected_revision=2, request_id="b30-old-fin")

        # Failure happens after r_old
        r_fail = qc_runs.start_manual(store, pid_a, [("TC-30C", 1)], "B1", "staging", request_id="b30-fail-run")
        att_fail = r_fail["attempts"][0]
        qc_runs.append_step(store, r_fail["run_id"], att_fail["attempt_id"], 1, "Broken", "failed", expected_revision=1, request_id="b30-fail-s1")
        qc_runs.finish_attempt(store, r_fail["run_id"], att_fail["attempt_id"], expected_revision=2, request_id="b30-fail-fin")
        draft = qc_findings.create_finding_draft(store, pid_a, r_fail["run_id"], att_fail["attempt_id"], request_id="b30-draft")

        # Stale earlier passing attempt rejected
        lin_stale = qc_runs.validate_retest_lineage(store, pid_a, att_fail["attempt_id"], att_old["attempt_id"])
        assert lin_stale["valid"] is False and lin_stale["reason"] == "stale_rerun"

        # Same attempt rejected
        lin_same = qc_runs.validate_retest_lineage(store, pid_a, att_fail["attempt_id"], att_fail["attempt_id"])
        assert lin_same["valid"] is False and lin_same["reason"] == "same_attempt"

        # Missing / cross-project attempts rejected and never leak other project metadata
        r_b, att_b, _ = _m30_seed_failure(store, qc_runs, qc_store, pid_b, "TC-30C", "B2", "b30-other")
        miss_orig = qc_runs.validate_retest_lineage(store, pid_a, "att_missing", att_old["attempt_id"])
        assert miss_orig["valid"] is False and miss_orig["can_resolve"] is False and miss_orig["reason"] == "original_attempt_missing"
        miss_rt = qc_runs.validate_retest_lineage(store, pid_a, att_fail["attempt_id"], att_b["attempt_id"])
        assert miss_rt["valid"] is False and miss_rt["can_resolve"] is False and miss_rt["reason"] == "retest_attempt_missing"
        assert miss_rt["retest_result"] == "" and miss_rt["retest_build_id"] == ""

        # Unrelated case_id rejected
        r_other, att_other, _ = _m30_seed_failure(store, qc_runs, qc_store, pid_a, "TC-OTHER", "B2", "b30-oth")
        assert qc_runs.validate_retest_lineage(store, pid_a, att_fail["attempt_id"], att_other["attempt_id"])["reason"] == "case_mismatch"

        # Non-failing original rejected
        assert qc_runs.validate_retest_lineage(store, pid_a, att_old["attempt_id"], att_fail["attempt_id"])["reason"] == "original_not_failing"

        # Valid newer-build pass with tester_confirmed=False is blocked (not resolved)
        rt_ok = qc_runs.retest_attempt(store, r_fail["run_id"], att_fail["attempt_id"], "B2", request_id="b30-ok")
        qc_runs.append_step(store, r_fail["run_id"], rt_ok.attempt_id, 1, "Pass", "passed", expected_revision=1, request_id="b30-ok-s1")
        qc_runs.finish_attempt(store, r_fail["run_id"], rt_ok.attempt_id, expected_revision=2, request_id="b30-ok-fin")
        blocked = qc_findings.bind_retest_to_finding(
            store, pid_a, draft.draft_id, rt_ok.attempt_id,
            candidate_sha="c" * 40, tester_confirmed=False, expected_row_version=1,
        )
        assert blocked.status == "blocked" and blocked.unresolved == 1
        assert blocked.reason == "tester_confirmation_required"
        assert blocked.idempotent_replay is False
        assert qc_findings.preview_finding(store, pid_a, draft.draft_id).status == "draft"


def test_m30_resilience_conflicting_second_retest_and_lineage_mismatch(tmp_path):
    from desktop import qc_findings, qc_runs, qc_store

    vault = tmp_path.resolve() / "qa-m30-res"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Support")
        run1, orig1, draft1 = _m30_seed_failure(store, qc_runs, qc_store, pid, "TC-30R", "B1", "r30-1")
        run2, orig2, _ = _m30_seed_failure(store, qc_runs, qc_store, pid, "TC-30R", "B1", "r30-2")
        # Retest linked to orig2 cannot resolve draft1 (lineage mismatch)
        rt_for_2 = qc_runs.retest_attempt(store, run2["run_id"], orig2["attempt_id"], "B2", request_id="r30-rt2")
        qc_runs.append_step(store, run2["run_id"], rt_for_2.attempt_id, 1, "Ok", "passed", expected_revision=1, request_id="r30-rt2-s1")
        qc_runs.finish_attempt(store, run2["run_id"], rt_for_2.attempt_id, expected_revision=2, request_id="r30-rt2-fin")
        mis = qc_findings.bind_retest_to_finding(
            store, pid, draft1.draft_id, rt_for_2.attempt_id,
            candidate_sha="d" * 40, tester_confirmed=True, expected_row_version=1,
        )
        assert mis.status == "rejected" and mis.reason == "lineage_mismatch"

        # Resolve draft1 with its own passing rerun on B2, then reject a different rerun on B3
        rt1 = qc_runs.retest_attempt(store, run1["run_id"], orig1["attempt_id"], "B2", request_id="r30-rt1")
        qc_runs.append_step(store, run1["run_id"], rt1.attempt_id, 1, "Ok", "passed", expected_revision=1, request_id="r30-rt1-s1")
        qc_runs.finish_attempt(store, run1["run_id"], rt1.attempt_id, expected_revision=2, request_id="r30-rt1-fin")
        ok = qc_findings.bind_retest_to_finding(
            store, pid, draft1.draft_id, rt1.attempt_id,
            candidate_sha="d" * 40, tester_confirmed=True, expected_row_version=1,
        )
        assert ok.status == "resolved" and ok.unresolved == 0 and ok.idempotent_replay is False

        rt_extra = qc_runs.retest_attempt(store, run1["run_id"], orig1["attempt_id"], "B3", request_id="r30-rt3")
        qc_runs.append_step(store, run1["run_id"], rt_extra.attempt_id, 1, "Ok", "passed", expected_revision=1, request_id="r30-rt3-s1")
        qc_runs.finish_attempt(store, run1["run_id"], rt_extra.attempt_id, expected_revision=2, request_id="r30-rt3-fin")
        other = qc_findings.bind_retest_to_finding(
            store, pid, draft1.draft_id, rt_extra.attempt_id,
            candidate_sha="d" * 40, tester_confirmed=True, expected_row_version=2,
        )
        assert other.status == "rejected" and other.unresolved == 0 and other.idempotent_replay is False and other.reason == "already_resolved_by_other_retest"
