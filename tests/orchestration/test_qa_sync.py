# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario verification suite for M31 offline sync, outbox, and projections."""
from __future__ import annotations

from importlib.util import find_spec
import json
from pathlib import Path
import time

import pytest

from tools.orchestration.qa_service import SharedEvidenceService

SVC_KEY = bytes.fromhex("a1" * 32)
ALICE_KEY = bytes.fromhex("b2" * 32)
BOB_KEY = bytes.fromhex("c3" * 32)
CAROL_KEY = bytes.fromhex("d4" * 32)


def _sync():
    assert find_spec("tools.orchestration.qa_sync"), "Missing offline QA sync module"
    from tools.orchestration import qa_sync
    return qa_sync


def _setup_team(tmp_path: Path):
    svc = SharedEvidenceService(tmp_path / "svc", service_key=SVC_KEY)
    svc.register_principal("alpha", "alice", "writer", "ak1", ALICE_KEY)
    svc.register_principal("alpha", "bob", "writer", "bk1", BOB_KEY)
    svc.register_principal("beta", "carol", "writer", "ck1", CAROL_KEY)
    alice_ws = tmp_path / "alice"
    bob_ws = tmp_path / "bob"
    carol_ws = tmp_path / "carol"
    for ws in (alice_ws, bob_ws, carol_ws):
        ws.mkdir(parents=True, exist_ok=True)
    return svc, alice_ws, bob_ws, carol_ws


# ---------------------------------------------------------------------------
# 1. POSITIVE: Order-independent merge, 10k replay & backup restore
# ---------------------------------------------------------------------------


def test_positive_two_offline_members_converge_in_both_orders(tmp_path: Path) -> None:
    qa_sync = _sync()

    def run_order(name: str, first_is_alice: bool) -> tuple[dict, dict]:
        base = tmp_path / name
        svc, alice_ws, bob_ws, _ = _setup_team(base)
        qa_sync.bind_project(alice_ws, "alpha", svc.storage_dir, "alice", "ak1")
        qa_sync.bind_project(bob_ws, "alpha", svc.storage_dir, "bob", "bk1")

        qa_sync.enqueue_event(
            alice_ws,
            "run_summary",
            {"run_id": "100-aaa", "status": "failed", "revision": "rev1", "counts": {"passed": 1, "failed": 1}},
            event_id="alice-run-1",
        )
        qa_sync.enqueue_event(
            alice_ws,
            "triage_feedback",
            {"triage_id": "t1", "run_id": "100-aaa", "target_type": "case", "target_id": "c1", "label": "product"},
            event_id="alice-tri-1",
        )
        qa_sync.enqueue_event(
            bob_ws,
            "run_summary",
            {"run_id": "200-bbb", "status": "passed", "revision": "rev2", "counts": {"passed": 2, "failed": 0}},
            event_id="bob-run-1",
        )
        # Concurrent correction from bob referencing t1 -> environment
        qa_sync.enqueue_event(
            bob_ws,
            "triage_feedback",
            {
                "triage_id": "t2",
                "run_id": "100-aaa",
                "target_type": "case",
                "target_id": "c1",
                "label": "environment",
                "supersedes": "t1",
            },
            event_id="bob-tri-1",
        )

        if first_is_alice:
            qa_sync.sync_replica(alice_ws, svc, key=ALICE_KEY, now=1700000100.0)
            qa_sync.sync_replica(bob_ws, svc, key=BOB_KEY, now=1700000100.0)
        else:
            qa_sync.sync_replica(bob_ws, svc, key=BOB_KEY, now=1700000100.0)
            qa_sync.sync_replica(alice_ws, svc, key=ALICE_KEY, now=1700000100.0)

        sa = qa_sync.sync_replica(alice_ws, svc, key=ALICE_KEY, now=1700000101.0)
        sb = qa_sync.sync_replica(bob_ws, svc, key=BOB_KEY, now=1700000101.0)
        assert sa.pending == 0 and sb.pending == 0 and not sa.stale and not sb.stale
        assert qa_sync.can_attest_release(sa) == (True, "fresh")

        pa = qa_sync.rebuild_projection(alice_ws)
        pb = qa_sync.rebuild_projection(bob_ws)
        svc.close()
        return pa, pb

    pa1, pb1 = run_order("order-ab", True)
    pa2, pb2 = run_order("order-ba", False)
    assert pa1 == pb1 == pa2 == pb2
    assert pa1["triage"]["100-aaa:case:c1"]["effective_label"] == "environment"
    assert pa1["runs"]["100-aaa"]["status"] == "failed"


def test_positive_replay_10000_events_with_dups_conflicts_tombstones_and_restore(tmp_path: Path) -> None:
    qa_sync = _sync()
    svc, alice_ws, bob_ws, _ = _setup_team(tmp_path)
    qa_sync.bind_project(alice_ws, "alpha", svc.storage_dir, "alice", "ak1")
    qa_sync.bind_project(bob_ws, "alpha", svc.storage_dir, "bob", "bk1")

    start = time.monotonic()
    for i in range(9990):
        qa_sync.enqueue_event(
            alice_ws,
            "run_summary",
            {"run_id": f"r-{i}", "status": "passed", "counts": {"passed": 1, "failed": 0}},
            event_id=f"ev-{i}",
        )
    # 5 duplicates re-enqueued, 2 conflicting triage heads, 3 tombstones
    for i in range(5):
        qa_sync.enqueue_event(
            alice_ws,
            "run_summary",
            {"run_id": f"r-{i}", "status": "passed", "counts": {"passed": 1, "failed": 0}},
            event_id=f"ev-{i}",
        )
    qa_sync.enqueue_event(
        alice_ws,
        "triage_feedback",
        {"triage_id": "cx-1", "run_id": "r-10", "target_type": "case", "target_id": "c1", "label": "product"},
        event_id="ev-cx-1",
    )
    qa_sync.enqueue_event(
        bob_ws,
        "triage_feedback",
        {"triage_id": "cx-2", "run_id": "r-10", "target_type": "case", "target_id": "c1", "label": "automation"},
        event_id="ev-cx-2",
    )
    for j in range(3):
        qa_sync.enqueue_event(
            alice_ws,
            "tombstone",
            {"target_event_id": f"ev-{j}", "reason": "cleanup"},
            event_id=f"ev-tomb-{j}",
        )

    # Simulate interrupted mid-batch upload (fails after 2 batches) then resume
    with pytest.raises(RuntimeError, match="interrupted"):
        qa_sync.flush_outbox(alice_ws, svc, key=ALICE_KEY, batch_size=2000, fail_after_batches=2)
    mid_state = qa_sync.replica_status(alice_ws, svc, key=ALICE_KEY, now=1700000200.0)
    assert 0 < mid_state.pending < 9990 and mid_state.stale is True
    assert mid_state.watermark == 4000
    assert qa_sync.can_attest_release(mid_state)[0] is False

    qa_sync.sync_replica(alice_ws, svc, key=ALICE_KEY, now=1700000201.0, batch_size=2000)
    qa_sync.sync_replica(bob_ws, svc, key=BOB_KEY, now=1700000201.0, batch_size=2000)
    qa_sync.sync_replica(alice_ws, svc, key=ALICE_KEY, now=1700000202.0, batch_size=2000)
    elapsed = time.monotonic() - start
    assert elapsed < 60.0

    snap = svc.create_snapshot("alpha")
    tail = (svc.storage_dir / "alpha" / "events.jsonl").read_bytes()
    svc.close()

    restored = SharedEvidenceService.restore_from_backup(
        snap, tail, tmp_path / "svc-restored", service_key=SVC_KEY
    )
    fresh_ws = tmp_path / "fresh"
    fresh_ws.mkdir()
    qa_sync.bind_project(fresh_ws, "alpha", restored.storage_dir, "bob", "bk1")
    qa_sync.sync_replica(fresh_ws, restored, key=BOB_KEY, now=1700000203.0, batch_size=2000)
    restored.close()

    proj_a = qa_sync.rebuild_projection(alice_ws)
    proj_b = qa_sync.rebuild_projection(bob_ws)
    proj_f = qa_sync.rebuild_projection(fresh_ws)
    assert proj_a == proj_b == proj_f
    assert len(proj_a["runs"]) == 9990
    assert proj_a["triage"]["r-10:case:c1"]["effective_label"] == "unknown"
    assert proj_a["triage"]["r-10:case:c1"]["conflict"] is True
    assert len(proj_a["tombstones"]) == 3


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Tenant isolation, secrets, conflicts, revocation & staleness
# ---------------------------------------------------------------------------


def test_negative_isolation_forbidden_data_conflicts_and_stale_refusal(tmp_path: Path) -> None:
    qa_sync = _sync()
    svc, alice_ws, _, carol_ws = _setup_team(tmp_path)
    qa_sync.bind_project(alice_ws, "alpha", svc.storage_dir, "alice", "ak1")
    qa_sync.bind_project(carol_ws, "beta", svc.storage_dir, "carol", "ck1")

    qa_sync.enqueue_event(alice_ws, "run_summary", {"run_id": "r-a1", "status": "passed"}, event_id="shared-id")
    qa_sync.sync_replica(alice_ws, svc, key=ALICE_KEY, now=1700000000.0)

    # Carol cannot see alpha's events or write to alpha
    qa_sync.sync_replica(carol_ws, svc, key=CAROL_KEY, now=1700000000.0)
    assert qa_sync.rebuild_projection(carol_ws)["runs"] == {}

    carol_bad = tmp_path / "carol-bad"
    carol_bad.mkdir()
    qa_sync.bind_project(carol_bad, "alpha", svc.storage_dir, "carol", "ck1")
    qa_sync.enqueue_event(carol_bad, "run_summary", {"run_id": "r-x", "status": "passed"}, event_id="x-1")
    with pytest.raises(PermissionError):
        qa_sync.flush_outbox(carol_bad, svc, key=CAROL_KEY)

    # Forbidden data refused before entering outbox
    for payload in (
        {"run_id": "r1", "raw_log": "traceback"},
        {"run_id": "r1", "customer_data": "alice@corp.test"},
        {"run_id": "r1", "patch_source": "btn.click()"},
        {"run_id": "r1", "note": "api key sk-1234567890abcdef"},
    ):
        with pytest.raises(ValueError):
            qa_sync.enqueue_event(alice_ws, "run_summary", payload)

    # Conflicting local digest for existing event_id is preserved as a conflict
    qa_sync.enqueue_event(alice_ws, "run_summary", {"run_id": "r-a1", "status": "failed"}, event_id="shared-id")
    res = qa_sync.flush_outbox(alice_ws, svc, key=ALICE_KEY)
    assert res["conflicts"] == 1
    assert res["pushed"] == 0

    # Stale replica by lag exceeds max_staleness_s
    stale_state = qa_sync.replica_status(alice_ws, svc, key=ALICE_KEY, now=1700001000.0)
    assert stale_state.stale is True
    ok, reason = qa_sync.can_attest_release(stale_state)
    assert ok is False and "stale" in reason or "conflict" in reason

    # Revoked member rejected on reconnect
    svc.revoke_principal("alpha", "alice")
    with pytest.raises(PermissionError):
        qa_sync.pull_updates(alice_ws, svc, key=ALICE_KEY)
    svc.close()


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Unbound read-only, empty flush & retry exhaustion
# ---------------------------------------------------------------------------


def test_boundary_unbound_readonly_empty_flush_and_retry_exhaustion(tmp_path: Path) -> None:
    from dataclasses import FrozenInstanceError

    qa_sync = _sync()
    default_state = qa_sync.ReplicaState(cursor="0", pending=0, conflicts=0, lag_ms=0)
    assert default_state.stale is False
    with pytest.raises(FrozenInstanceError):
        default_state.pending = 1  # type: ignore[misc]
    state = qa_sync.replica_status(tmp_path)
    assert state.cursor == "0" and state.pending == 0 and state.conflicts == 0
    assert not (tmp_path / ".synapse").exists()
    assert qa_sync.can_attest_release(state)[0] is False

    # Atomic JSON and JSONL helpers keep sorted ASCII-escaped canonical output
    json_out = tmp_path / "canon.json"
    qa_sync._atomic_write_json(json_out, {"z": "caf\u00e9", "a": 1})
    assert json_out.read_bytes() == b'{"a":1,"z":"caf\\u00e9"}'
    jsonl_out = tmp_path / "canon.jsonl"
    qa_sync._append_jsonl(jsonl_out, {"z": "caf\u00e9", "a": 1})
    assert jsonl_out.read_bytes() == b'{"a":1,"z":"caf\\u00e9"}\n'

    svc, alice_ws, _, _ = _setup_team(tmp_path)
    with pytest.raises(ValueError, match="max_staleness_s"):
        qa_sync.bind_project(alice_ws, "alpha", svc.storage_dir, "alice", "ak1", max_staleness_s=0)
    qa_sync.bind_project(alice_ws, "alpha", svc.storage_dir, "alice", "ak1")
    assert qa_sync.enqueue_local_evidence(alice_ws) == 0
    with pytest.raises(ValueError, match="batch_size"):
        qa_sync.flush_outbox(alice_ws, svc, key=ALICE_KEY, batch_size=0)
    assert qa_sync.flush_outbox(alice_ws, svc, key=ALICE_KEY) == {
        "pushed": 0,
        "duplicates": 0,
        "conflicts": 0,
        "pending": 0,
    }

    # Bounded retry exhaustion on persistent failure
    qa_sync.enqueue_event(alice_ws, "run_summary", {"run_id": "r-fail", "status": "passed"}, event_id="fail-1")
    svc.revoke_key("alpha", "alice", "ak1")
    for _ in range(2):
        with pytest.raises(PermissionError):
            qa_sync.flush_outbox(alice_ws, svc, key=ALICE_KEY, max_retries=2)
    exhausted = qa_sync.flush_outbox(alice_ws, svc, key=ALICE_KEY, max_retries=2)
    assert exhausted["exhausted"] == 1
    svc.close()


# ---------------------------------------------------------------------------
# 4. CLI & LOCAL INGESTION: enqueue_local_evidence + qa sync subcommand
# ---------------------------------------------------------------------------


def test_cli_sync_subcommand_and_local_ingestion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    qa_sync = _sync()
    from tools.orchestration import qa_platform

    # Unbound status returns 0 without creating files
    monkeypatch.chdir(tmp_path)
    assert qa_platform.main(["sync", "--action", "status", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["cursor"] == "0" and not (tmp_path / ".synapse").exists()

    # Invalid action returns exit code 2
    with pytest.raises(SystemExit) as exc_info:
        qa_platform.main(["sync", "--action", "bogus"])
    assert exc_info.value.code == 2

    # Local evidence ingestion strips forbidden fields cleanly
    qa_dir = tmp_path / ".synapse" / "runtime" / "qa"
    qa_dir.mkdir(parents=True)
    report = {
        "schema": 2,
        "started_ns": 1700000000000000000,
        "status": "passed",
        "counts": {"passed": 1, "failed": 0, "skipped": 0},
        "env": "ci",
        "revision": "deadbeef",
        "raw_log": "should-not-replicate",
        "results": [{"path": "tests/test_a.py", "status": "passed", "cases": [{"name": "test_a", "status": "passed"}]}],
    }
    (qa_dir / "1700000000000000000-aaaaaaaaaaaaaaaaaaaa.json").write_text(json.dumps(report), encoding="utf-8")
    (qa_dir / "1700000000000000001-bbbbbbbbbbbbbbbbbbbb.json").write_text(json.dumps({"not_a_report": True}), encoding="utf-8")
    (qa_dir / "triage_ledger.jsonl").write_text(
        json.dumps({"triage_id": "t-loc", "run_id": "1700000000000000000-aaaaaaaaaaaaaaaaaaaa", "target_type": "file", "target_id": "tests/test_a.py", "label": "flaky"}) + "\n",
        encoding="utf-8",
    )

    svc = SharedEvidenceService(tmp_path / "svc", service_key=SVC_KEY)
    svc.register_principal("alpha", "alice", "writer", "ak1", ALICE_KEY)
    svc.close()

    monkeypatch.setenv("SYNAPSE_QA_SYNC_KEY", ALICE_KEY.hex())
    monkeypatch.setenv("SYNAPSE_QA_SERVICE_KEY", SVC_KEY.hex())
    assert qa_platform.main([
        "sync", "--action", "bind", "--project", "alpha",
        "--service-dir", str(tmp_path / "svc"), "--principal", "alice", "--key-id", "ak1", "--json",
    ]) == 0
    capsys.readouterr()

    assert qa_sync.enqueue_local_evidence(tmp_path) == 2
    assert qa_platform.main(["sync", "--action", "sync", "--json"]) == 0
    synced = json.loads(capsys.readouterr().out)
    assert synced["pending"] == 0 and synced["watermark"] == 2

    # Missing key returns exit code 2
    monkeypatch.delenv("SYNAPSE_QA_SYNC_KEY", raising=False)
    monkeypatch.delenv("SYNAPSE_QA_KEY", raising=False)
    assert qa_platform.main(["sync", "--action", "push", "--json"]) == 2
    capsys.readouterr()

    # Rebuild via CLI
    assert qa_platform.main(["sync", "--action", "rebuild", "--json"]) == 0
    rebuilt = json.loads(capsys.readouterr().out)
    run_entry = rebuilt["runs"]["1700000000000000000-aaaaaaaaaaaaaaaaaaaa"]
    assert run_entry["counts"]["passed"] == 1 and run_entry["file_count"] == 1


def test_w3_02a_auto_enqueue_local_evidence_on_sync_and_push(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """W3-02a (RC-032): Positive, Negative, Boundary, and CLI read-only checks for run_sync auto-enqueue."""
    from tools.orchestration import qa_platform

    monkeypatch.chdir(tmp_path)
    # CLI read-only: status on unbound workspace creates no .synapse files
    assert qa_platform.main(["sync", "--action", "status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["cursor"] == "0"
    assert not (tmp_path / ".synapse").exists()

    # Negative: unbound sync fails closed with exit 2
    assert qa_platform.main(["sync", "--action", "sync", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)

    # Bind project and write a local QA report WITHOUT calling enqueue_local_evidence manually
    svc = SharedEvidenceService(tmp_path / "svc", service_key=SVC_KEY)
    svc.register_principal("alpha", "alice", "writer", "ak1", ALICE_KEY)
    svc.close()

    qa_dir = tmp_path / ".synapse" / "runtime" / "qa"
    qa_dir.mkdir(parents=True)
    report1 = {
        "schema": 2,
        "started_ns": 1700000000000000010,
        "status": "passed",
        "counts": {"passed": 1, "failed": 0, "skipped": 0},
        "env": "ci",
        "revision": "rev1",
        "results": [{"path": "tests/test_1.py", "status": "passed", "cases": [{"name": "test_1", "status": "passed"}]}],
    }
    (qa_dir / "1700000000000000010-11111111111111111111.json").write_text(json.dumps(report1), encoding="utf-8")

    assert qa_platform.main([
        "sync", "--action", "bind", "--project", "alpha",
        "--service-dir", str(tmp_path / "svc"), "--principal", "alice", "--key-id", "ak1", "--json",
    ]) == 0
    capsys.readouterr()

    # Negative: missing sync key fails closed without auto-enqueuing to outbox
    monkeypatch.delenv("SYNAPSE_QA_SYNC_KEY", raising=False)
    monkeypatch.delenv("SYNAPSE_QA_KEY", raising=False)
    assert qa_platform.main(["sync", "--action", "sync", "--json"]) == 2
    capsys.readouterr()
    assert not (qa_dir / "sync" / "outbox.jsonl").exists()

    # Positive: sync auto-enqueues local report and pushes it cleanly
    monkeypatch.setenv("SYNAPSE_QA_SYNC_KEY", ALICE_KEY.hex())
    monkeypatch.setenv("SYNAPSE_QA_SERVICE_KEY", SVC_KEY.hex())
    assert qa_platform.main(["sync", "--action", "sync", "--json"]) == 0
    synced = json.loads(capsys.readouterr().out)
    assert synced["enqueued_local"] == 1
    assert synced["pending"] == 0
    assert synced["watermark"] == 1

    # Boundary: repeating sync is idempotent (enqueued_local == 0, watermark unchanged)
    assert qa_platform.main(["sync", "--action", "sync", "--json"]) == 0
    synced_again = json.loads(capsys.readouterr().out)
    assert synced_again["enqueued_local"] == 0
    assert synced_again["watermark"] == 1

    # Positive: push also auto-enqueues a newly added local report
    report2 = {
        "schema": 2,
        "started_ns": 1700000000000000020,
        "status": "passed",
        "counts": {"passed": 2, "failed": 0, "skipped": 0},
        "env": "ci",
        "revision": "rev2",
        "results": [{"path": "tests/test_2.py", "status": "passed", "cases": [{"name": "test_2", "status": "passed"}]}],
    }
    (qa_dir / "1700000000000000020-22222222222222222222.json").write_text(json.dumps(report2), encoding="utf-8")
    assert qa_platform.main(["sync", "--action", "push", "--json"]) == 0
    pushed = json.loads(capsys.readouterr().out)
    assert pushed["enqueued_local"] == 1
    assert pushed["pushed"] == 1
    assert pushed["pending"] == 0

    # Boundary: empty local report dir yields enqueued_local == 0
    empty_ws = tmp_path / "empty_ws"
    empty_ws.mkdir()
    monkeypatch.chdir(empty_ws)
    assert qa_platform.main([
        "sync", "--action", "bind", "--project", "alpha",
        "--service-dir", str(tmp_path / "svc"), "--principal", "alice", "--key-id", "ak1", "--json",
    ]) == 0
    capsys.readouterr()
    assert qa_platform.main(["sync", "--action", "status", "--json"]) == 0
    st = json.loads(capsys.readouterr().out)
    assert not (empty_ws / ".synapse" / "runtime" / "qa" / "sync" / "outbox.jsonl").exists()
    assert st["pending"] == 0
    assert qa_platform.main(["sync", "--action", "sync", "--json"]) == 0
    empty_sync = json.loads(capsys.readouterr().out)
    assert empty_sync["enqueued_local"] == 0


def test_m53_positive_real_http_recovery_trial_concurrent_dedup_and_privacy(tmp_path: Path) -> None:
    """M53 positive: real loopback HTTP service absorbs duplicates/out-of-order updates with zero leaks or loss."""
    from dataclasses import FrozenInstanceError
    from tools.orchestration import qa_service as qs

    qa_sync = _sync()
    assert qs.enforce_backlog_cap(5, max_backlog=10) is True
    assert qs.enforce_backlog_cap(10, max_backlog=10) is True
    assert qs.enforce_backlog_cap(11, max_backlog=10) is False

    events = [
        {"client": "alice", "event_id": "ev-2", "kind": "run_summary", "payload": {"run_id": "r2", "status": "passed"}},
        {"client": "bob", "event_id": "ev-1", "kind": "run_summary", "payload": {"run_id": "r1", "status": "passed"}},
        {"client": "alice", "event_id": "ev-1", "kind": "run_summary", "payload": {"run_id": "r1", "status": "passed"}},  # duplicate
        {"client": "bob", "event_id": "ev-3", "kind": "run_summary", "payload": {"run_id": "r3", "status": "failed"}},
    ]
    trial = qa_sync.run_http_recovery_trial(
        tmp_path / "svc_m53_pos",
        candidate_sha="sha-53",
        evidence_digest="e" * 64,
        client_events=events,
        max_backlog=20,
        simulate_disconnect=True,
    )
    assert isinstance(trial, qa_sync.RecoveryTrial)
    dflt = qa_sync.RecoveryTrial("c", "e", "passed", 0)
    assert dflt.accepted_events == 0
    assert dflt.duplicates_absorbed == 0
    assert dflt.cross_project_leaks == 0
    assert dflt.secret_leaks == 0
    assert dflt.error_count == 0
    assert dflt.throughput_eps == 0.0
    with pytest.raises(FrozenInstanceError):
        trial.lost_events = 1  # type: ignore[misc]
    assert trial.status == "passed"
    assert trial.lost_events == 0
    assert trial.accepted_events == 3
    assert trial.duplicates_absorbed == 1
    assert trial.cross_project_leaks == 0
    assert trial.secret_leaks == 0
    assert trial.throughput_eps > 0.0
    assert trial.hold_reasons == ()


def test_m53_negative_backlog_cap_and_midstream_revocation(tmp_path: Path) -> None:
    """M53 negative: exceeding backlog cap holds cleanly; mid-stream revocation blocks subsequent writes."""
    qa_sync = _sync()
    events = [
        {"client": "alice", "event_id": "rv-1", "kind": "run_summary", "payload": {"run_id": "r1", "status": "passed"}},
        {"client": "alice", "event_id": "rv-2", "kind": "run_summary", "payload": {"run_id": "r2", "status": "passed"}},
    ]
    rev_trial = qa_sync.run_http_recovery_trial(
        tmp_path / "svc_m53_rev",
        candidate_sha="sha-rev",
        evidence_digest="f" * 64,
        client_events=events,
        max_backlog=10,
        revoke_after=1,
    )
    assert rev_trial.status == "passed"
    assert rev_trial.accepted_events == 1
    assert rev_trial.error_count >= 1
    assert rev_trial.cross_project_leaks == 0
    assert rev_trial.secret_leaks == 0

    cap_trial = qa_sync.run_http_recovery_trial(
        tmp_path / "svc_m53_cap",
        candidate_sha="sha-cap",
        evidence_digest="a" * 64,
        client_events=events,
        max_backlog=1,
    )
    assert cap_trial.status == "hold"
    assert "backlog_cap_exceeded" in cap_trial.hold_reasons


def test_m53_boundary_invalid_backlog_and_empty_events(tmp_path: Path) -> None:
    """M53 boundary: bool/negative backlog counts raise ValueError; empty events pass cleanly with 0 loss."""
    from tools.orchestration import qa_service as qs

    qa_sync = _sync()
    for bad_p, bad_m in ((-1, 10), (1, 0), (True, 10), (1, True)):
        with pytest.raises(ValueError):
            qs.enforce_backlog_cap(bad_p, max_backlog=bad_m)

    empty = qa_sync.run_http_recovery_trial(
        tmp_path / "svc_m53_empty",
        candidate_sha="s",
        evidence_digest="0" * 64,
        client_events=[],
        max_backlog=5,
    )
    assert empty.status == "passed"
    assert empty.lost_events == 0
    assert empty.accepted_events == 0
    assert empty.duplicates_absorbed == 0


def test_m53_resilience_service_backlog_status_and_server_shutdown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M53 resilience: SharedEvidenceService.backlog_status reports live counts; secret payloads rejected."""
    svc, _, _, _ = _setup_team(tmp_path / "res")
    st0 = svc.backlog_status("alpha")
    assert st0["project"] == "alpha" and st0["events"] == 0 and st0["within_cap"] is True
    svc.close()

    qa_sync = _sync()
    observed_ports: list[int] = []
    observed_daemons: list[bool] = []
    registered: list[tuple[str, str]] = []
    posted_ids: list[str] = []

    orig_server = qa_sync.create_http_server
    orig_thread = qa_sync.threading.Thread
    orig_post = qa_sync._http_post_event
    orig_svc = qa_sync.SharedEvidenceService

    def _spy_server(service, host="127.0.0.1", port=0):
        observed_ports.append(port)
        return orig_server(service, host, port)

    def _spy_thread(*args, **kwargs):
        observed_daemons.append(bool(kwargs.get("daemon")))
        return orig_thread(*args, **kwargs)

    def _spy_post(*args, **kwargs):
        posted_ids.append(str(kwargs.get("event_id") or ""))
        return orig_post(*args, **kwargs)

    class _SpySvc(orig_svc):
        def register_principal(self, project, principal, role, key_id, key, expires_utc=None):
            registered.append((project, principal))
            return super().register_principal(project, principal, role, key_id, key, expires_utc=expires_utc)

    monkeypatch.setattr(qa_sync, "create_http_server", _spy_server)
    monkeypatch.setattr(qa_sync.threading, "Thread", _spy_thread)
    monkeypatch.setattr(qa_sync, "_http_post_event", _spy_post)
    monkeypatch.setattr(qa_sync, "SharedEvidenceService", _SpySvc)

    sec_events = [
        {"client": "alice", "event_id": "ok-1", "kind": "run_summary", "payload": {"run_id": "r1", "status": "passed"}},
        {"client": "bob", "event_id": "bad-secret", "kind": "run_summary", "payload": {"run_id": "r2", "token": "sk-secretsecret1234"}},
    ]
    res = qa_sync.run_http_recovery_trial(
        tmp_path / "svc_m53_sec",
        candidate_sha="s",
        evidence_digest="1" * 64,
        client_events=sec_events,
        max_backlog=10,
    )
    assert res.status == "passed"
    assert res.accepted_events == 1
    assert res.secret_leaks == 0
    assert res.cross_project_leaks == 0
    assert observed_ports == [0]
    assert observed_daemons[0] is True
    assert posted_ids == ["ok-1", "bad-secret"]
    assert ("beta", "carol") in registered
