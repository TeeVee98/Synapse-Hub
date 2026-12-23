# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Behavioral, immutability, concurrency, and summary tests for desktop/qc_runs.py."""
from dataclasses import FrozenInstanceError
import os

import pytest


def _seed_approved_cases(store):
    pid = store.create_project("Checkout")
    c1 = store.save_case_draft(
        pid,
        "TC-01",
        "Valid coupon",
        (
            qc_step(1, "Enter SAVE10", "Coupon accepted"),
            qc_step(2, "Submit checkout", "Discount applied"),
        ),
        priority="P0",
    )
    c2 = store.save_case_draft(
        pid,
        "TC-02",
        "Expired coupon",
        (qc_step(1, "Enter OLD10", "Expired error shown"),),
        priority="P0",
    )
    draft_only = store.save_case_draft(
        pid,
        "TC-03",
        "Draft case",
        (qc_step(1, "Open empty cart", "Checkout disabled"),),
    )
    from desktop import qc_store
    qc_store.approve_case(store, c1, expected_revision=1, request_id="app-c1")
    qc_store.approve_case(store, c2, expected_revision=1, request_id="app-c2")
    store.save_suite(pid, "smoke", "Smoke", [("TC-01", 1), ("TC-02", 1)])
    return pid, draft_only


def qc_step(ordinal, action, expected):
    from desktop import qc_store
    return qc_store.StepDraft(ordinal, action, expected)


def test_runs_lifecycle_immutability_retest_and_summary(tmp_path):
    from desktop import qc_runs, qc_store

    vault = tmp_path / "vault"
    with qc_store.QCStore(vault) as store:
        pid, draft_only = _seed_approved_cases(store)

        # Frozen dataclasses check
        scope = qc_store.WorkScope(pid, "B1", "staging", 1)
        eref = qc_runs.EvidenceRef(scope, "manual", "tester", "att_1", "a" * 64, "ref1")
        with pytest.raises(FrozenInstanceError):
            eref.origin = "hub"  # type: ignore[misc]
        ma = qc_runs.ManualAttempt("r1", 1, "TC-01", "a1", None, "pending", ())
        with pytest.raises(FrozenInstanceError):
            ma.result = "passed"  # type: ignore[misc]

        # Non-approved case cannot start a run
        with pytest.raises(qc_store.ValidationError, match="approved"):
            qc_runs.start_manual(store, pid, [("TC-03", draft_only.revision)], "B1", "staging", request_id="bad-start")

        # Start run from suite snapshot (idempotent on request_id)
        run = qc_runs.start_manual(store, pid, "smoke", "B1", "staging", request_id="start-1")
        replay = qc_runs.start_manual(store, pid, "smoke", "B1", "staging", request_id="start-1")
        assert run["run_id"] == replay["run_id"]
        assert len(run["attempts"]) == 2

        att1 = run["attempts"][0]
        att2 = run["attempts"][1]

        # Step execution + pause + resume persistence
        s1 = qc_runs.append_step(
            store, run["run_id"], att1["attempt_id"], 1, "Accepted SAVE10", "passed",
            expected_revision=1, request_id="step-1-1",
        )
        assert s1.result == "running"
        paused = qc_runs.pause_run(store, run["run_id"])
        assert paused["status"] == "paused"
        resumed = qc_runs.resume_run(store, run["run_id"])
        assert resumed["status"] == "active"

        # Cannot finish passing when required step 2 is still pending
        with pytest.raises(qc_store.ValidationError, match="unresolved|pending"):
            qc_runs.finish_attempt(store, run["run_id"], att1["attempt_id"], expected_revision=2, request_id="fin-early")

        qc_runs.append_step(
            store, run["run_id"], att1["attempt_id"], 2, "Discount 10% shown", "passed",
            expected_revision=2, request_id="step-1-2",
        )
        fin1 = qc_runs.finish_attempt(store, run["run_id"], att1["attempt_id"], expected_revision=3, request_id="fin-1")
        assert fin1.result == "passed"
        # Duplicate finish idempotency (loss of response after commit)
        fin1_dup = qc_runs.finish_attempt(store, run["run_id"], att1["attempt_id"], expected_revision=3, request_id="fin-1")
        assert fin1_dup == fin1

        # Fail TC-02 on B1
        qc_runs.append_step(
            store, run["run_id"], att2["attempt_id"], 1, "500 error page", "failed",
            expected_revision=1, request_id="step-2-1", reason="Coupon API 500",
        )
        fin2 = qc_runs.finish_attempt(store, run["run_id"], att2["attempt_id"], expected_revision=2, request_id="fin-2")
        assert fin2.result == "failed"

        # Retest TC-02 on B2 -> creates NEW attempt linked via parent_id, leaving B1 failure immutable
        retest = qc_runs.retest_attempt(store, run["run_id"], att2["attempt_id"], "B2", request_id="retest-1")
        assert retest.parent_id == att2["attempt_id"]
        assert retest.attempt_id != att2["attempt_id"]
        orig_att2 = qc_runs.get_run(store, run["run_id"])["attempts"][1]
        assert orig_att2["result"] == "failed"

        # Pass retest on B2
        qc_runs.append_step(
            store, run["run_id"], retest.attempt_id, 1, "Expired error shown", "passed",
            expected_revision=1, request_id="rt-step-1",
        )
        rt_fin = qc_runs.finish_attempt(store, run["run_id"], retest.attempt_id, expected_revision=2, request_id="rt-fin-1")
        assert rt_fin.result == "passed"

        # Progress summary separates passed/(passed+failed) and disclosures
        b1_sum = qc_runs.manual_progress_summary(store, pid, build_id="B1")
        assert b1_sum["passed"] == 1 and b1_sum["failed"] == 1
        assert b1_sum["pass_ratio"] == "1/2"
        md = qc_runs.render_manual_markdown(store, run["run_id"])
        assert "TC-01" in md and "TC-02" in md and "failed" in md.lower()

        # Verify encrypted actual results are NOT plaintext in sqlite
        raw_db = (store.root / "qc.sqlite3").read_bytes()
        assert b"500 error page" not in raw_db


def test_runs_verdict_dominance_conflicts_attachments_and_api(tmp_path):
    from desktop import qc_runs, qc_store, service

    vault = tmp_path.resolve() / "qa"
    with qc_store.QCStore(vault) as store:
        pid, _ = _seed_approved_cases(store)
        other_pid = store.create_project("Other")
        run = qc_runs.start_manual(store, pid, [("TC-01", 1)], "B1", "local", request_id="s-dom")
        att = run["attempts"][0]

        # Stale expected_revision raises ConflictError
        with pytest.raises(qc_store.ConflictError):
            qc_runs.append_step(
                store, run["run_id"], att["attempt_id"], 1, "x", "passed",
                expected_revision=99, request_id="stale-1",
            )

        # Blocked dominates passed
        qc_runs.append_step(store, run["run_id"], att["attempt_id"], 1, "ok", "passed", expected_revision=1, request_id="d1")
        qc_runs.append_step(store, run["run_id"], att["attempt_id"], 2, "env down", "blocked", expected_revision=2, request_id="d2", reason="DB down")
        fin_blk = qc_runs.finish_attempt(store, run["run_id"], att["attempt_id"], expected_revision=3, request_id="d-fin")
        assert fin_blk.result == "blocked"

        # Skipped required step cannot produce passed
        run_s = qc_runs.start_manual(store, pid, [("TC-01", 1)], "B1", "local", request_id="s-skip")
        att_s = run_s["attempts"][0]
        qc_runs.append_step(store, run_s["run_id"], att_s["attempt_id"], 1, "ok", "passed", expected_revision=1, request_id="sk1")
        qc_runs.append_step(store, run_s["run_id"], att_s["attempt_id"], 2, "skip", "skipped", expected_revision=2, request_id="sk2")
        fin_sk = qc_runs.finish_attempt(store, run_s["run_id"], att_s["attempt_id"], expected_revision=3, request_id="sk-fin")
        assert fin_sk.result != "passed"

        # Attachment isolation: cross-project attempt rejected, valid attachment persisted 0600
        staged = store.staging_dir / "shot.txt"
        staged.write_bytes(b"screenshot-bytes")
        os.chmod(staged, 0o600)
        import hashlib
        dig = hashlib.sha256(b"screenshot-bytes").hexdigest()
        with pytest.raises(qc_store.ValidationError, match="project|attempt"):
            qc_runs.attach_evidence(store, other_pid, att["attempt_id"], "shot.txt", dig)
        eref = qc_runs.attach_evidence(store, pid, att["attempt_id"], "shot.txt", dig)
        assert eref.origin == "manual" and eref.digest == dig

        # Zero denominator summary boundary
        empty_sum = qc_runs.manual_progress_summary(store, other_pid, build_id="B9")
        assert empty_sum["pass_ratio"] == "unknown"

    # API route check: qc_run_list and qc_run_summary active via service.request
    runs_res = service.request(vault, {"op": "qc_run_list", "project_id": pid})
    assert len(runs_res["runs"]) == 2
    sum_res = service.request(vault, {"op": "qc_run_summary", "project_id": pid, "build_id": "B1"})
    assert "pass_ratio" in sum_res
