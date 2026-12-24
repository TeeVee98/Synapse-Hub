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


@pytest.fixture
def single_run(tmp_path):
    from desktop import qc_runs, qc_store
    with qc_store.QCStore(tmp_path / "vault") as store:
        pid, _draft = _seed_approved_cases(store)
        run = qc_runs.start_manual(store, pid, [("TC-02", 1)], "B1", "qa", request_id="new")
        yield store, run["run_id"], run["attempts"][0]["attempt_id"]


def test_negative_paused_attempt_is_read_only(single_run):
    from desktop import qc_runs as runs, qc_store
    store, rid, aid = single_run
    paused = runs.pause_run(store, rid)
    with pytest.raises(qc_store.ConflictError, match="active"):
        runs.append_step(store, rid, aid, 1, "accepted", "passed", expected_revision=1, request_id="s")
    assert runs.get_run(store, rid) == paused
    runs.resume_run(store, rid)
    runs.append_step(store, rid, aid, 1, "accepted", "passed", expected_revision=1, request_id="s")
    paused = runs.pause_run(store, rid)
    with pytest.raises(qc_store.ConflictError, match="active"):
        runs.finish_attempt(store, rid, aid, expected_revision=2, request_id="f")
    assert runs.get_run(store, rid) == paused


def test_positive_replay_and_terminal_immutability(single_run):
    from desktop import qc_runs as runs, qc_store
    store, rid, aid = single_run
    runs.append_step(store, rid, aid, 1, "accepted", "passed", expected_revision=1, request_id="s")
    result = runs.finish_attempt(store, rid, aid, expected_revision=2, request_id="f")
    assert runs.finish_attempt(store, rid, aid, expected_revision=2, request_id="f") == result
    with pytest.raises(qc_store.ConflictError):
        runs.finish_attempt(store, rid, aid, expected_revision=3, request_id="f2", reason="overwrite")
    assert runs.get_run(store, rid)["attempts"][0]["reason"] == ""


def test_resilience_reject_changed_request(single_run):
    from desktop import qc_runs as runs, qc_store
    store, rid, aid = single_run
    runs.append_step(store, rid, aid, 1, "accepted", "passed", expected_revision=1, request_id="s")
    with pytest.raises(qc_store.ConflictError):
        runs.append_step(store, rid, aid, 1, "changed", "failed", expected_revision=1, request_id="s")
    assert runs.get_run(store, rid)["attempts"][0]["steps"][0]["actual"] == "accepted"


def test_boundary_paused_retest(single_run):
    from desktop import qc_runs as runs, qc_store
    store, rid, aid = single_run
    runs.append_step(store, rid, aid, 1, "500", "failed", expected_revision=1, request_id="s")
    runs.finish_attempt(store, rid, aid, expected_revision=2, request_id="f")
    runs.retest_attempt(store, rid, aid, "B2", request_id="retry")
    paused = runs.pause_run(store, rid)
    with pytest.raises(qc_store.ConflictError):
        runs.retest_attempt(store, rid, aid, "B3", request_id="second")
    assert runs.get_run(store, rid) == paused


@pytest.mark.parametrize("verdict", ["passed", "failed", "blocked", "skipped"])
@pytest.mark.parametrize("actual", ["", "   ", None])
def test_boundary_missing_observation(single_run, verdict, actual):
    from desktop import qc_runs as runs, qc_store
    store, rid, aid = single_run
    with pytest.raises(qc_store.ValidationError):
        runs.append_step(store, rid, aid, 1, actual, verdict, expected_revision=1, request_id="s")
    assert runs.get_run(store, rid)["attempts"][0]["result"] == "pending"
    if verdict == "passed":
        with pytest.raises(qc_store.ValidationError):
            runs.append_step(store, rid, aid, 1, actual, verdict, reason="not evidence",
                             expected_revision=1, request_id="s")
    else:
        assert runs.append_step(store, rid, aid, 1, "", verdict, reason="Environment down",
                                expected_revision=1, request_id="s").result == "running"


@pytest.mark.parametrize("note", ["", "Fixed in B2", "retest:B3"])
def test_positive_build_is_independent_of_reason(single_run, note):
    from desktop import qc_runs as runs, qc_store
    store, rid, aid = single_run
    pid = runs.get_run(store, rid)["project_id"]
    runs.append_step(store, rid, aid, 1, "500", "failed", expected_revision=1, request_id="s")
    runs.finish_attempt(store, rid, aid, expected_revision=2, request_id="f", reason="retest:B3")
    with pytest.raises(qc_store.ValidationError):
        runs.retest_attempt(store, rid, aid, "  ", request_id="blank")
    child = runs.retest_attempt(store, rid, aid, " B2 ", request_id="rt")
    runs.append_step(store, rid, child.attempt_id, 1, "200", "passed", expected_revision=1, request_id="s2")
    runs.finish_attempt(store, rid, child.attempt_id, expected_revision=2, request_id="f2", reason=note)
    assert [runs.manual_progress_summary(store, pid, build_id=b)["pass_ratio"]
            for b in ("B1", "B2", "B3", None)] == ["0/1", "1/1", "unknown", "1/2"]
    record = runs.get_run(store, rid)["attempts"][1]
    assert record["reason"] == note and record["build_id"] == "B2"
    assert "| B2 |" in runs.render_manual_markdown(store, rid)
    store._require_conn().execute("UPDATE attempts SET build_id=NULL,build_origin='unresolved' WHERE parent_id IS NOT NULL")
    unresolved = runs.manual_progress_summary(store, pid, build_id="B1")
    assert unresolved["unresolved"] == 1 and unresolved["pass_ratio"] == "0/1"


def test_positive_evidence_recovery_and_tamper_detection(tmp_path):
    import hashlib
    from desktop import qc_runs as runs, qc_store
    vault = tmp_path / "data"
    marker = b"PRIVATE-SYNTHETIC-ATTACHMENT"
    digest = hashlib.sha256(marker).hexdigest()
    with qc_store.QCStore(vault) as store:
        pid, _draft = _seed_approved_cases(store)
        run = runs.start_manual(store, pid, "smoke", "B1", "qa", request_id="new")
        aid = run["attempts"][0]["attempt_id"]
        path = store.staging_dir / "sample.png"
        path.write_bytes(marker)
        with pytest.raises(qc_store.ValidationError):
            runs.attach_evidence(store, pid, aid, path.name, "wrong")
        shared = store.staging_dir / "shared.png"
        shared.hardlink_to(path)
        with pytest.raises(qc_store.ValidationError, match="shared"):
            runs.attach_evidence(store, pid, aid, shared.name, digest)
        private = store.staging_dir / "private.png"
        private.write_bytes(marker)
        ref = runs.attach_evidence(store, pid, aid, private.name, digest)
        assert marker not in (store.attachments_dir / ref.access_ref).read_bytes()
        assert runs.read_evidence(store, pid, aid, ref.access_ref) == marker
        with pytest.raises(qc_store.ValidationError):
            runs.read_evidence(store, pid, run["attempts"][1]["attempt_id"], ref.access_ref)
    qc_store.backup_store(vault, tmp_path / "backup")
    qc_store.restore_store(tmp_path / "backup", tmp_path / "restored")
    with qc_store.QCStore(tmp_path / "restored") as store:
        assert runs.read_evidence(store, pid, aid, ref.access_ref) == marker
        dest = store.attachments_dir / ref.access_ref
        dest.write_bytes(dest.read_bytes()[:-8])
        with pytest.raises(qc_store.ValidationError):
            runs.read_evidence(store, pid, aid, ref.access_ref)


def test_negative_start_request_bound_to_build_and_case(single_run):
    from desktop import qc_runs, qc_store
    store, rid, _aid = single_run
    pid = qc_runs.get_run(store, rid)["project_id"]
    with pytest.raises(qc_store.ConflictError):
        qc_runs.start_manual(store, pid, [("TC-02", 1)], "B9", "qa", request_id="new")
    with pytest.raises(qc_store.ValidationError):
        qc_runs.start_manual(store, pid, [("TC-02", 1), ("TC-02", 1)], "B9", "qa", request_id="dupe")
    assert len(qc_runs.list_runs(store, pid)) == 1


@pytest.mark.parametrize("value", [None, False, True, ["fake"], {"x": "passed"}])
def test_negative_reject_non_text_step_at_service(tmp_path, value):
    from desktop import qc_api, qc_store, qc_runs
    root = tmp_path / "vault"
    with qc_store.QCStore(root) as store:
        pid, _draft = _seed_approved_cases(store)
        run = qc_runs.start_manual(store, pid, "smoke", "B1", "qa", request_id="api-run")
        rid, aid = run["run_id"], run["attempts"][0]["attempt_id"]
    with pytest.raises(qc_store.ValidationError):
        qc_api.handle(root, {"op": "qc_run_step", "actual": value, "ordinal": 1,
                      "expected_revision": 1, "run_id": rid, "attempt_id": aid,
                      "verdict": "passed", "request_id": "invalid-text"})
    assert qc_api.handle(root, {"op":"qc_run_get", "run_id":rid})["attempts"][0]["result"] == "pending"


def test_step_decision_strict_identity_and_sqlite_integer_bounds():
    from dataclasses import FrozenInstanceError, replace
    from desktop import qc_runs, qc_store

    decision = qc_runs.StepDecision("attempt", 1, "passed", "visible", "", 1, "write")
    with pytest.raises(FrozenInstanceError):
        decision.ordinal = 2
    qc_runs.validate_step(decision)
    for key in ("ordinal", "expected_revision"):
        qc_runs.validate_step(replace(decision, **{key: (1 << 63) - 1}))
        for value in (0, -1, True, 1.5, None, 1 << 63):
            with pytest.raises(qc_store.ValidationError, match=key):
                qc_runs.validate_step(replace(decision, **{key: value}))
    for key in ("attempt_id", "request_id"):
        for value in ("", "  ", None, 1):
            with pytest.raises(qc_store.ValidationError, match=key):
                qc_runs.validate_step(replace(decision, **{key: value}))


def test_finished_run_does_not_admit_an_ordinary_step(single_run):
    from desktop import qc_runs, qc_store

    store, rid, aid = single_run
    db = store._require_conn()
    db.execute("UPDATE runs SET status='finished' WHERE run_id=?", (rid,))
    db.commit()
    with pytest.raises(qc_store.ConflictError, match="active"):
        qc_runs.append_step(store, rid, aid, 1, "visible", "passed", 1, "late-step")
    assert qc_runs.get_run(store, rid)["attempts"][0]["result"] == "pending"
