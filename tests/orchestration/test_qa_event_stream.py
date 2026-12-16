# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for tools/qa_event_stream.py (OpenHands EventStream Pattern)."""

import os
import sys
import tempfile
import shutil
import json
import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(ROOT_DIR, "tools")
sys.path.insert(0, TOOLS_DIR)

from qa_event_stream import QaEventStream


@pytest.fixture
def temp_stream_dir():
    tmp_dir = tempfile.mkdtemp()
    yield tmp_dir
    shutil.rmtree(tmp_dir, ignore_errors=True)


def test_init_stream(temp_stream_dir):
    engine = QaEventStream(repo_root=temp_stream_dir)
    stream_file = os.path.join(temp_stream_dir, "timeline.jsonl")
    res = engine.init_stream(session_id="SESS_TEST_01", out_file=stream_file)

    assert res["status"] == "PASS"
    assert os.path.exists(stream_file)

    # Verify genesis line
    with open(stream_file, "r", encoding="utf-8") as f:
        lines = f.readlines()
    assert len(lines) == 1
    data = json.loads(lines[0])
    assert data["event_type"] == "STREAM_INIT"
    assert data["prev_hash"] == "0" * 64


def test_record_event_and_hash_chain(temp_stream_dir):
    engine = QaEventStream(repo_root=temp_stream_dir)
    stream_file = os.path.join(temp_stream_dir, "timeline.jsonl")
    engine.init_stream(session_id="SESS_TEST_02", out_file=stream_file)

    # Record event 1
    ev1 = engine.record_event(
        stream_file=stream_file,
        event_type="ACTION_NAVIGATE",
        actor="live-explorer",
        payload={"url": "/home"}
    )
    assert ev1["status"] == "PASS"
    assert ev1["index"] == 1

    # Record event 2 with checkpoint
    ev2 = engine.record_event(
        stream_file=stream_file,
        event_type="CHECKPOINT",
        actor="test-runner",
        payload={"state": "logged_in"},
        checkpoint_id="CHK_LOGIN"
    )
    assert ev2["status"] == "PASS"
    assert ev2["prev_hash"] == ev1["event_hash"]

    # Verify stream integrity
    v_res = engine.verify_stream(stream_file=stream_file)
    assert v_res["status"] == "PASS"
    assert v_res["verified"] is True
    assert v_res["events_verified"] == 3


def test_verify_stream_tamper_detection(temp_stream_dir):
    engine = QaEventStream(repo_root=temp_stream_dir)
    stream_file = os.path.join(temp_stream_dir, "timeline.jsonl")
    engine.init_stream(session_id="SESS_TEST_03", out_file=stream_file)

    engine.record_event(stream_file, "ACTION_CLICK", "live-explorer", {"btn": "save"})
    engine.record_event(stream_file, "ACTION_CLICK", "live-explorer", {"btn": "submit"})

    # Tamper with the second event payload
    with open(stream_file, "r", encoding="utf-8") as f:
        lines = f.readlines()

    tampered_event = json.loads(lines[1])
    tampered_event["payload"]["btn"] = "TAMPERED_BUTTON"
    lines[1] = json.dumps(tampered_event) + "\n"

    with open(stream_file, "w", encoding="utf-8") as f:
        f.writelines(lines)

    # Verification must catch the hash tamper
    v_res = engine.verify_stream(stream_file=stream_file)
    assert v_res["status"] == "FAIL"
    assert v_res["verified"] is False
    assert "tamper" in v_res["error"].lower()


def test_rollback_to_checkpoint(temp_stream_dir):
    engine = QaEventStream(repo_root=temp_stream_dir)
    stream_file = os.path.join(temp_stream_dir, "timeline.jsonl")
    engine.init_stream(session_id="SESS_TEST_04", out_file=stream_file)

    # Checkpoint
    engine.record_event(stream_file, "CHECKPOINT", "system", {"balance": 1000}, checkpoint_id="CHK_PRE_PAY")
    # Action
    engine.record_event(stream_file, "ACTION_CLICK", "live-explorer", {"btn": "pay"})
    # Error
    engine.record_event(stream_file, "ERROR_OCCURRED", "test-runner", {"code": 500})

    # Rollback to CHK_PRE_PAY
    rb_res = engine.rollback(stream_file=stream_file, to_checkpoint="CHK_PRE_PAY")
    assert rb_res["status"] == "PASS"
    assert rb_res["to_checkpoint"] == "CHK_PRE_PAY"
    assert rb_res["events_rewound"] == 2
    assert rb_res["restored_state"]["balance"] == 1000

    # Verify stream remains cryptographically valid after rollback event append
    v_res = engine.verify_stream(stream_file=stream_file)
    assert v_res["status"] == "PASS"
    assert v_res["verified"] is True


# Certificate journal tests use independent processes and a fresh signing key per fixture.
def _write_phase(args):
    root, label, payload, key = args
    engine = QaEventStream(repo_root=root)
    return engine.append_certificate_event("journal/events.jsonl", "run-a", label, payload, key=key)


def test_positive_concurrent_append_and_idempotent_retry(tmp_path):
    from concurrent.futures import ProcessPoolExecutor
    import secrets

    key = secrets.token_bytes(32)
    args = [(str(tmp_path), "M1:red:1", {"digest": "a" * 64}, key),
            (str(tmp_path), "M2:red:1", {"digest": "b" * 64}, key)]
    with ProcessPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(_write_phase, args))
    assert first["status"] == second["status"] == "PASS"
    again = _write_phase(args[0])
    assert again["event_hash"] == first["event_hash"]
    engine = QaEventStream(repo_root=str(tmp_path))
    result = engine.verify_certificate_stream("journal/events.jsonl", key=key)
    assert result["verified"]
    assert result["events_verified"] == 2


def test_negative_reused_attempt_and_missing_tail(tmp_path):
    import secrets

    key = secrets.token_bytes(32)
    data = (str(tmp_path), "M1:red:1", {"digest": "a" * 64}, key)
    assert _write_phase(data)["status"] == "PASS"
    assert _write_phase((data[0], data[1], {"digest": "b" * 64}, key))["status"] == "FAIL"
    assert _write_phase((data[0], "M1:green:1", data[2], key))["status"] == "PASS"
    log = tmp_path / "journal/events.jsonl"
    log.write_bytes(log.read_bytes().splitlines(keepends=True)[0])
    engine = QaEventStream(repo_root=str(tmp_path))
    assert not engine.verify_certificate_stream(str(log), key=key)["verified"]
    assert _write_phase((data[0], "M1:purple:1", data[2], key))["status"] == "FAIL"


def test_boundary_missing_checkpoint_preserves_bytes(tmp_path):
    import secrets

    engine = QaEventStream(repo_root=str(tmp_path))
    key = secrets.token_bytes(32)
    path = tmp_path / "broken.jsonl"
    path.write_bytes(b'{"incomplete":')
    result = engine.verify_certificate_stream(str(path), key=key)
    assert result["verified"] is False
    assert result["line"] == 1
    assert result["offset"] == 0
    assert engine.append_certificate_event(str(path), "r", "M1:red:1", {}, key=key)["status"] == "FAIL"
    assert path.read_bytes() == b'{"incomplete":'


def test_resilience_recovery_links_original_and_verified_prefix(tmp_path):
    import hashlib
    import secrets

    key = secrets.token_bytes(32)
    engine = QaEventStream(repo_root=str(tmp_path))
    old = tmp_path / "old.jsonl"
    valid = engine.append_certificate_event(str(old), "first", "M1:red:1", {"digest": "d"}, key=key)
    prefix = old.read_bytes()
    old.write_bytes(prefix + b'{')
    original = old.read_bytes()
    recovered = engine.recover_certificate_stream(str(old), "next.jsonl", "second", key=key)
    assert recovered["status"] == "PASS"
    assert recovered["source_sha256"] == hashlib.sha256(original).hexdigest()
    assert recovered["verified_prefix"] == valid["event_hash"]
    assert recovered["offset"] == len(prefix)
    assert old.read_bytes() == original
    fresh = engine.verify_certificate_stream("next.jsonl", key=key)
    assert fresh["verified"]
    assert fresh["historical_gap"]["source_sha256"] == recovered["source_sha256"]



def test_negative_certificate_publication_requires_durable_receipt(tmp_path):
    from tools.orchestration.solo_runner import record_solo_swarm_event

    path = str(tmp_path / "missing.json")
    result = record_solo_swarm_event(
        "RED_CERTIFIED", "red", {}, repo_root=str(tmp_path), certificate_path=path,
    )
    assert result["status"] == "FAIL"
    assert not list(tmp_path.rglob("*.jsonl"))


def test_positive_publication_verifies_receipt_and_deduplicates(tmp_path, monkeypatch):
    import secrets
    from tools.orchestration.solo_runner import record_solo_swarm_event
    from tools.orchestration.solo_contracts import sign_phase_receipt

    secret = secrets.token_hex(32)
    monkeypatch.setenv("SYNAPSE_RECEIPT_HMAC_KEY", secret)
    payload = {"format_version": 3, "target_paths": ["file.py"], "identity": {
        "phase": "red", "attempt": 1, "repo_identity": "r", "run_id": "one",
        "milestone_id": "M2", "base_sha": "1" * 40, "policy_version": "strict",
        "parent_digests": [], "snapshot_digest": "2" * 64, "test_manifest_digest": "3" * 64}}
    path = tmp_path / "signed.json"
    signed = sign_phase_receipt(payload, key=secret.encode())
    path.write_text(json.dumps(signed), encoding="utf-8")
    args = dict(repo_root=str(tmp_path), certificate_path=str(path))
    event = record_solo_swarm_event("RED_CERTIFIED", "red", {}, **args)
    assert event["status"] == "PASS"
    assert record_solo_swarm_event("RED_CERTIFIED", "red", {}, **args)["event_hash"] == event["event_hash"]
    signed["target_paths"] = ["other.py"]
    path.write_text(json.dumps(signed), encoding="utf-8")
    assert record_solo_swarm_event("RED_CERTIFIED", "red", {}, **args)["status"] == "FAIL"



def test_recover_historical_chain_reports_first_bad_line(tmp_path):
    import hashlib
    import secrets

    key = secrets.token_bytes(32)
    engine = QaEventStream(repo_root=str(tmp_path))
    source = tmp_path / "legacy.jsonl"
    engine.init_stream("old", str(source))
    prev = engine.record_event(str(source), "TEST_COMPLETED", "qa", {"count": 1})["event_hash"]
    prefix = source.read_bytes()
    source.write_bytes(prefix + b'bad json\n')
    result = engine.recover_certificate_stream(str(source), "new.jsonl", "run", key=key)
    assert result["status"] == "PASS"
    assert result["line"] == 3
    assert result["verified_prefix"] == prev
    assert result["offset"] == len(prefix)
    assert result["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()

def test_cli_publication_stays_under_requested_root(tmp_path, monkeypatch):
    import hashlib
    import secrets
    from tools.orchestration import solo_runner
    from tools.orchestration.solo_contracts import sign_phase_receipt

    root = tmp_path / "client"
    root.mkdir()
    monkeypatch.setattr(solo_runner, "_REPO_ROOT", str(tmp_path / "hub"))
    secret = secrets.token_hex(32)
    monkeypatch.setenv("SYNAPSE_RECEIPT_HMAC_KEY", secret)
    identity = {"phase": "red", "run_id": "local-client", "attempt": 1, "milestone_id": "M1",
                "base_sha": "1" * 40, "repo_identity": "client", "snapshot_digest": "a" * 64,
                "test_manifest_digest": "c" * 64, "parent_digests": [], "policy_version": "v1"}
    path = root / "receipt.json"
    receipt = sign_phase_receipt({"format_version": 3, "identity": identity, "target_paths": ["a.py"]}, key=secret.encode())
    path.write_text(json.dumps(receipt), encoding="utf-8")
    result = solo_runner.record_solo_swarm_event("RED_CERTIFIED", "red", {}, repo_root=str(root), certificate_path=str(path))
    assert result["status"] == "PASS"
    local_run = hashlib.sha256(identity["run_id"].encode()).hexdigest()
    assert (root / "reports" / "solo_receipts" / local_run / "events.jsonl").is_file()
    assert not (tmp_path / "hub" / "reports").exists()

