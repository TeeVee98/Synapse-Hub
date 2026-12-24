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
