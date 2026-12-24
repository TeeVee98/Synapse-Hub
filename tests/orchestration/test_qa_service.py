# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario verification suite for M30 shared evidence service."""
from __future__ import annotations

from importlib.util import find_spec
import json
from pathlib import Path
import threading
from urllib import error as urllib_error, request as urllib_request

import pytest

SERVICE_KEY = bytes.fromhex("11" * 32)
WRITER_KEY = bytes.fromhex("22" * 32)
WRITER_KEY_2 = bytes.fromhex("33" * 32)
READER_KEY = bytes.fromhex("44" * 32)
OTHER_KEY = bytes.fromhex("55" * 32)
ADMIN_KEY = bytes.fromhex("66" * 32)


def _mod():
    assert find_spec("tools.orchestration.qa_service"), "Missing shared evidence service"
    from tools.orchestration import qa_service
    return qa_service


def _new_service(tmp_path: Path, name: str = "svc"):
    qa_service = _mod()
    svc = qa_service.SharedEvidenceService(tmp_path / name, service_key=SERVICE_KEY)
    svc.register_principal("alpha", "writer-a", "writer", "k1", WRITER_KEY)
    svc.register_principal("alpha", "reader-a", "reader", "r1", READER_KEY)
    svc.register_principal("alpha", "admin-a", "admin", "a1", ADMIN_KEY)
    svc.register_principal("beta", "writer-b", "writer", "kb1", OTHER_KEY)
    return svc


def _append_signed(
    svc,
    *,
    project: str = "alpha",
    event_id: str = "evt-1",
    kind: str = "run_summary",
    schema_ver: int = 2,
    producer: str = "writer-a",
    key_id: str = "k1",
    key: bytes = WRITER_KEY,
    payload: dict | None = None,
    recorded_utc: str | None = "2026-12-22T10:00:00Z",
):
    qa_service = _mod()
    body = payload if payload is not None else {"run_id": "100-abc", "status": "passed", "counts": {"passed": 2, "failed": 0}}
    digest = qa_service.canonical_digest(body)
    sig = qa_service.sign_event(key, project, event_id, kind, schema_ver, producer, key_id, digest)
    return svc.append(
        project,
        event_id,
        kind,
        schema_ver,
        producer,
        key_id,
        body,
        sig,
        recorded_utc=recorded_utc,
    )


def _pull_signed(
    svc,
    *,
    project: str = "alpha",
    principal: str = "reader-a",
    key_id: str = "r1",
    key: bytes = READER_KEY,
    cursor: int = 0,
    limit: int = 100,
) -> dict:
    qa_service = _mod()
    sig = qa_service.sign_request(key, "GET", f"/v1/projects/{project}/events?cursor={cursor}&limit={limit}", b"")
    return svc.pull(project, principal=principal, key_id=key_id, signature=sig, cursor=cursor, limit=limit)


# ---------------------------------------------------------------------------
# 1. POSITIVE: Append-only log, auth separation, rotation, snapshot & HTTP
# ---------------------------------------------------------------------------


def test_positive_append_pull_rotation_and_snapshot_restore(tmp_path: Path) -> None:
    from dataclasses import FrozenInstanceError
    import hashlib

    qa_service = _mod()
    svc = _new_service(tmp_path)
    assert {"run_summary", "triage_feedback", "repair_outcome", "model_card", "tombstone"} == qa_service.ALLOWED_EVENT_KINDS
    assert "raw_log" in qa_service.FORBIDDEN_PAYLOAD_KEYS and "password" in qa_service.FORBIDDEN_PAYLOAD_KEYS
    assert svc._conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert svc._conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1

    r1 = _append_signed(svc, event_id="evt-001", payload={"run_id": "r1", "status": "passed", "revision": "abc123"})
    with pytest.raises(FrozenInstanceError):
        r1.accepted = False  # type: ignore[misc]
    quota_obj = qa_service.ProjectQuota()
    with pytest.raises(FrozenInstanceError):
        quota_obj.max_events = 1  # type: ignore[misc]
    ev_obj = qa_service.LogEvent("alpha", 1, "e", "run_summary", 2, "w", "k", "2026-01-01T00:00:00Z", {}, "0" * 64, "sig")
    with pytest.raises(FrozenInstanceError):
        ev_obj.sequence = 2  # type: ignore[misc]
    ascii_expected = hashlib.sha256(b'{"note":"caf\\u00e9"}').hexdigest()
    assert qa_service.canonical_digest({"note": "caf\u00e9"}) == ascii_expected
    with pytest.raises(ValueError):
        qa_service.canonical_digest({"bad": float("nan")})
    with pytest.raises(ValueError):
        qa_service.validate_event_payload("run_summary", {"bad": float("nan")})
    with pytest.raises(ValueError, match="size"):
        qa_service.validate_event_payload("run_summary", {"x": "\u00e9"}, max_bytes=12)
    assert r1.accepted is True
    assert r1.duplicate is False
    assert r1.sequence == 1
    assert r1.project == "alpha"
    assert len(r1.digest) == 64

    # Key rotation: both old and new keys work during grace window
    svc.rotate_key("alpha", "writer-a", "k2", WRITER_KEY_2, grace_revoke_old=False)
    r2 = _append_signed(svc, event_id="evt-002", key_id="k2", key=WRITER_KEY_2, payload={"run_id": "r2", "status": "failed"})
    assert r2.accepted is True and r2.sequence == 2
    r3 = _append_signed(svc, event_id="evt-003", key_id="k1", key=WRITER_KEY, payload={"run_id": "r3", "status": "passed"})
    assert r3.accepted is True and r3.sequence == 3

    # Rotate with immediate revocation of old key
    svc.rotate_key("alpha", "writer-a", "k3", WRITER_KEY, grace_revoke_old=True, old_key_id="k1")
    with pytest.raises(PermissionError, match="revoked"):
        _append_signed(svc, event_id="evt-004", key_id="k1", key=WRITER_KEY)

    # Watermark and cursor pagination
    wm_sig = qa_service.sign_request(READER_KEY, "GET", "/v1/projects/alpha/watermark", b"")
    assert svc.watermark("alpha", principal="reader-a", key_id="r1", signature=wm_sig) == 3

    page1 = _pull_signed(svc, cursor=0, limit=2)
    assert page1["project"] == "alpha"
    assert page1["watermark"] == 3
    assert page1["next_cursor"] == 2
    assert [e["sequence"] for e in page1["events"]] == [1, 2]
    assert page1["events"][0]["producer"] == "writer-a"
    assert page1["events"][0]["payload_digest"] == r1.digest

    page2 = _pull_signed(svc, cursor=page1["next_cursor"], limit=2)
    assert page2["next_cursor"] == 3
    assert [e["sequence"] for e in page2["events"]] == [3]

    # Snapshot + log tail appended after snapshot
    snapshot = svc.create_snapshot("alpha")
    r4 = _append_signed(svc, event_id="evt-004-post", key_id="k2", key=WRITER_KEY_2, payload={"run_id": "r4", "status": "passed"})
    assert r4.sequence == 4
    tail_bytes = (tmp_path / "svc" / "alpha" / "events.jsonl").read_bytes()

    svc.revoke_principal("alpha", "reader-a")
    snap_after_revoke = svc.create_snapshot("alpha")
    svc.close()

    restored = qa_service.SharedEvidenceService.restore_from_backup(
        snapshot, tail_bytes, tmp_path / "restored-1", service_key=SERVICE_KEY
    )
    assert restored.watermark("alpha", principal="reader-a", key_id="r1", signature=wm_sig) == 4
    pulled = _pull_signed(restored, cursor=0, limit=10)
    assert [e["event_id"] for e in pulled["events"]] == ["evt-001", "evt-002", "evt-003", "evt-004-post"]
    restored.close()

    # Revocations survive snapshot restore
    restored2 = qa_service.SharedEvidenceService.restore_from_backup(
        snap_after_revoke, tail_bytes, tmp_path / "restored-2", service_key=SERVICE_KEY
    )
    with pytest.raises(PermissionError, match="revoked"):
        _pull_signed(restored2, cursor=0, limit=10)
    restored2.close()


def test_positive_batch_append_and_loopback_http(tmp_path: Path) -> None:
    qa_service = _mod()
    svc = _new_service(tmp_path)
    items = []
    for idx in range(3):
        payload = {"run_id": f"batch-{idx}", "status": "passed"}
        digest = qa_service.canonical_digest(payload)
        eid = f"b-{idx}"
        items.append({
            "event_id": eid,
            "kind": "run_summary",
            "schema_ver": 2,
            "payload": payload,
            "signature": qa_service.sign_event(WRITER_KEY, "alpha", eid, "run_summary", 2, "writer-a", "k1", digest),
        })
    receipts = svc.append_batch("alpha", items, producer="writer-a", key_id="k1")
    assert [r.sequence for r in receipts] == [1, 2, 3]
    assert all(r.accepted for r in receipts)
    tail_bytes = (svc.storage_dir / "alpha" / "events.jsonl").read_bytes()
    assert b"\r\n" not in tail_bytes and tail_bytes.count(b"\n") == 3

    # Atomic rollback on mid-batch digest conflict leaves DB and tail untouched
    conflict_payload = {"run_id": "batch-0", "status": "failed"}
    conflict_digest = qa_service.canonical_digest(conflict_payload)
    new_payload = {"run_id": "batch-new", "status": "passed"}
    new_digest = qa_service.canonical_digest(new_payload)
    with pytest.raises(ValueError, match="conflict"):
        svc.append_batch(
            "alpha",
            [
                {
                    "event_id": "b-new",
                    "kind": "run_summary",
                    "schema_ver": 2,
                    "payload": new_payload,
                    "signature": qa_service.sign_event(WRITER_KEY, "alpha", "b-new", "run_summary", 2, "writer-a", "k1", new_digest),
                },
                {
                    "event_id": "b-0",
                    "kind": "run_summary",
                    "schema_ver": 2,
                    "payload": conflict_payload,
                    "signature": qa_service.sign_event(WRITER_KEY, "alpha", "b-0", "run_summary", 2, "writer-a", "k1", conflict_digest),
                },
            ],
            producer="writer-a",
            key_id="k1",
        )
    after_tail = (svc.storage_dir / "alpha" / "events.jsonl").read_bytes()
    assert after_tail == tail_bytes
    assert svc._conn.execute("SELECT COUNT(*) FROM events WHERE project='alpha'").fetchone()[0] == 3

    server = qa_service.create_http_server(svc, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        event_payload = {"run_id": "http-1", "status": "passed"}
        digest = qa_service.canonical_digest(event_payload)
        sig = qa_service.sign_event(WRITER_KEY, "alpha", "http-evt-1", "run_summary", 2, "writer-a", "k1", digest)
        req_body = json.dumps({
            "event_id": "http-evt-1",
            "kind": "run_summary",
            "schema_ver": 2,
            "payload": event_payload,
            "signature": sig,
        }).encode("utf-8")
        req = urllib_request.Request(
            f"{base}/v1/projects/alpha/events",
            data=req_body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Synapse-Principal": "writer-a",
                "X-Synapse-Key-Id": "k1",
            },
        )
        with urllib_request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            posted = json.loads(resp.read().decode("utf-8"))
        assert posted["accepted"] is True and posted["sequence"] == 4

        path = "/v1/projects/alpha/events?cursor=0&limit=10"
        get_sig = qa_service.sign_request(READER_KEY, "GET", path, b"")
        get_req = urllib_request.Request(
            f"{base}{path}",
            method="GET",
            headers={
                "X-Synapse-Principal": "reader-a",
                "X-Synapse-Key-Id": "r1",
                "X-Synapse-Signature": get_sig,
            },
        )
        with urllib_request.urlopen(get_req, timeout=5) as resp:
            assert resp.status == 200
            fetched = json.loads(resp.read().decode("utf-8"))
        assert len(fetched["events"]) == 4

        # Unauthorized cross-project HTTP call returns 403
        bad_path = "/v1/projects/beta/events?cursor=0&limit=10"
        bad_sig = qa_service.sign_request(READER_KEY, "GET", bad_path, b"")
        bad_req = urllib_request.Request(
            f"{base}{bad_path}",
            method="GET",
            headers={
                "X-Synapse-Principal": "reader-a",
                "X-Synapse-Key-Id": "r1",
                "X-Synapse-Signature": bad_sig,
            },
        )
        with pytest.raises(urllib_error.HTTPError) as exc_info:
            urllib_request.urlopen(bad_req, timeout=5)
        assert exc_info.value.code == 403
    finally:
        server.shutdown()
        server.server_close()
        svc.close()


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Auth forgery, tenant isolation, revocation, conflicts & secrets
# ---------------------------------------------------------------------------


def test_negative_auth_isolation_revocation_and_conflicts(tmp_path: Path) -> None:
    qa_service = _mod()
    svc = _new_service(tmp_path)
    _append_signed(svc, event_id="evt-1", payload={"run_id": "r1", "status": "passed"})

    # Forged signature rejected
    with pytest.raises(PermissionError, match="signature"):
        _append_signed(svc, event_id="evt-bad-sig", key=OTHER_KEY)

    # Producer identity mismatch (valid key for writer-a, claimed producer admin-a)
    body = {"run_id": "r2", "status": "passed"}
    bad_sig = qa_service.sign_event(WRITER_KEY, "alpha", "evt-spoof", "run_summary", 2, "admin-a", "k1", qa_service.canonical_digest(body))
    with pytest.raises(PermissionError):
        svc.append("alpha", "evt-spoof", "run_summary", 2, "admin-a", "k1", body, bad_sig)

    # Reader cannot write
    with pytest.raises(PermissionError, match="role"):
        _append_signed(svc, event_id="evt-reader", producer="reader-a", key_id="r1", key=READER_KEY)

    # Cross-project write and read denied
    with pytest.raises(PermissionError):
        _append_signed(svc, project="beta", event_id="evt-x", producer="writer-a", key_id="k1", key=WRITER_KEY)
    with pytest.raises(PermissionError):
        _pull_signed(svc, project="beta", principal="reader-a", key_id="r1", key=READER_KEY)

    # Conflicting digest for existing event_id rejected
    with pytest.raises(ValueError, match="conflict"):
        _append_signed(svc, event_id="evt-1", payload={"run_id": "r1", "status": "failed"})

    # Invalid event kind & schema version rejected
    with pytest.raises(ValueError, match="kind"):
        _append_signed(svc, event_id="evt-bad-kind", kind="raw_dump")
    with pytest.raises(ValueError, match="schema"):
        _append_signed(svc, event_id="evt-bad-schema", schema_ver=99)

    # Forbidden payload keys and credential patterns rejected
    for forbidden_key in ("raw_log", "stdout", "stderr", "customer_data", "password", "token", "secret", "patch_source"):
        with pytest.raises(ValueError, match="forbidden"):
            qa_service.validate_event_payload("run_summary", {forbidden_key: "x"})
    with pytest.raises(ValueError, match="sensitive"):
        qa_service.validate_event_payload("triage_feedback", {"note": "Bearer sk-1234567890abcdef"})

    # Revoke key immediately blocks writes
    svc.revoke_key("alpha", "writer-a", "k1")
    with pytest.raises(PermissionError, match="revoked"):
        _append_signed(svc, event_id="evt-revoked")

    # Non-loopback HTTP bind rejected
    with pytest.raises(ValueError, match="loopback"):
        qa_service.create_http_server(svc, host="0.0.0.0", port=0)

    # Short service key rejected
    with pytest.raises(ValueError, match="32 bytes"):
        qa_service.SharedEvidenceService(tmp_path / "bad-svc", service_key=b"short")
    svc.close()


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Empty pull, duplicate idempotency, quotas, retention & size caps
# ---------------------------------------------------------------------------


def test_boundary_empty_duplicate_quota_retention_and_size(tmp_path: Path) -> None:
    qa_service = _mod()
    svc = _new_service(tmp_path)
    empty = _pull_signed(svc, cursor=0, limit=10)
    assert empty == {"project": "alpha", "events": [], "next_cursor": 0, "watermark": 0}

    with pytest.raises(ValueError, match="cursor"):
        _pull_signed(svc, cursor=-1, limit=10)
    with pytest.raises(ValueError, match="limit"):
        _pull_signed(svc, cursor=0, limit=0)

    # Exact duplicate replay returns original sequence and duplicate=True
    payload = {"run_id": "dup-1", "status": "passed"}
    first = _append_signed(svc, event_id="dup-evt", payload=payload, recorded_utc="2026-01-01T00:00:00Z")
    second = _append_signed(svc, event_id="dup-evt", payload=payload, recorded_utc="2026-01-02T00:00:00Z")
    assert first.sequence == 1 and first.duplicate is False
    assert second.sequence == 1 and second.duplicate is True and second.digest == first.digest

    # Quota cap blocks new non-tombstone events but permits tombstones
    svc.set_quota("alpha", qa_service.ProjectQuota(max_events=1, max_event_bytes=2048, retention_days=30))
    with pytest.raises(ValueError, match="quota"):
        _append_signed(svc, event_id="over-quota", payload={"run_id": "r2", "status": "passed"})
    tomb = _append_signed(
        svc,
        event_id="tomb-1",
        kind="tombstone",
        payload={"target_event_id": "dup-evt", "reason": "gdpr"},
        recorded_utc="2026-12-22T00:00:00Z",
    )
    assert tomb.accepted is True and tomb.sequence == 2

    # Oversized payload rejected
    with pytest.raises(ValueError, match="size"):
        _append_signed(svc, event_id="big", kind="tombstone", payload={"target_event_id": "x", "pad": "a" * 3000})

    # Retention prunes only events older than retention_days
    pruned = svc.apply_retention("alpha", now_utc="2026-12-22T12:00:00Z")
    assert pruned == 1
    remaining = _pull_signed(svc, cursor=0, limit=10)
    assert [e["event_id"] for e in remaining["events"]] == ["tomb-1"]
    svc.close()


# ---------------------------------------------------------------------------
# 4. RESILIENCE: Restart persistence, tampered snapshot & corrupt manifest
# ---------------------------------------------------------------------------


def test_resilience_restart_and_tampered_backup(tmp_path: Path) -> None:
    qa_service = _mod()
    svc = _new_service(tmp_path)
    _append_signed(svc, event_id="persist-1", payload={"run_id": "p1", "status": "passed"})
    snap = svc.create_snapshot("alpha")
    svc.close()

    reopened = qa_service.SharedEvidenceService(tmp_path / "svc", service_key=SERVICE_KEY)
    pulled = _pull_signed(reopened, cursor=0, limit=10)
    assert len(pulled["events"]) == 1 and pulled["events"][0]["event_id"] == "persist-1"
    reopened.close()

    # Tampered snapshot bytes rejected before writing target directory
    doc = json.loads(snap.decode("utf-8"))
    doc["body"]["watermark"] = 999
    tampered = json.dumps(doc).encode("utf-8")
    with pytest.raises(ValueError, match="snapshot"):
        qa_service.SharedEvidenceService.restore_from_backup(
            tampered, b"", tmp_path / "bad-restore", service_key=SERVICE_KEY
        )

    # Wrong service key cannot restore snapshot
    with pytest.raises(ValueError, match="snapshot"):
        qa_service.SharedEvidenceService.restore_from_backup(
            snap, b"", tmp_path / "wrong-key-restore", service_key=OTHER_KEY
        )

    # Corrupted log tail line rejected cleanly
    with pytest.raises(ValueError, match="tail"):
        qa_service.SharedEvidenceService.restore_from_backup(
            snap, b"{not-json}\n", tmp_path / "bad-tail-restore", service_key=SERVICE_KEY
        )


def test_w1_01_forged_tail_signature_and_monotonic_revocation_restore(tmp_path: Path) -> None:
    qa_service = _mod()
    svc_dir = tmp_path / "svc_w1"
    svc = qa_service.SharedEvidenceService(svc_dir, service_key=SERVICE_KEY)
    svc.register_principal("alpha", "writer-a", "writer", "k1", WRITER_KEY)
    svc.register_principal("alpha", "reader-a", "reader", "r1", READER_KEY)
    _append_signed(svc, event_id="real-1", payload={"run_id": "r1", "status": "passed"})
    pre_revoke_snap = svc.create_snapshot("alpha")

    # 1. Forged tail event signature must be rejected during restore_from_backup
    forged_payload = {"run_id": "forged-1", "status": "passed"}
    forged_event = {
        "project": "alpha",
        "sequence": 2,
        "event_id": "forged-1",
        "kind": "run_summary",
        "schema_ver": 2,
        "producer": "writer-a",
        "key_id": "k1",
        "recorded_utc": "2026-12-22T10:01:00Z",
        "payload": forged_payload,
        "payload_digest": qa_service.canonical_digest(forged_payload),
        "signature": "0" * 64,
    }
    forged_tail = (json.dumps(forged_event, sort_keys=True) + "\n").encode("utf-8")
    with pytest.raises(PermissionError, match="signature"):
        qa_service.SharedEvidenceService.restore_from_backup(
            pre_revoke_snap, forged_tail, tmp_path / "forged-restore", service_key=SERVICE_KEY
        )

    # 2. Missing producer key in tail must also be rejected
    missing_key_event = dict(forged_event, event_id="forged-missing-key", key_id="unknown-k")
    missing_tail = (json.dumps(missing_key_event, sort_keys=True) + "\n").encode("utf-8")
    with pytest.raises(PermissionError, match="signature|key"):
        qa_service.SharedEvidenceService.restore_from_backup(
            pre_revoke_snap, missing_tail, tmp_path / "missing-key-restore", service_key=SERVICE_KEY
        )

    # 3. Forbidden payload key in tail must be rejected
    bad_payload = {"run_id": "r2", "password": "leak"}
    bad_digest = qa_service.canonical_digest(bad_payload)
    bad_sig = qa_service.sign_event(WRITER_KEY, "alpha", "bad-tail", "run_summary", 2, "writer-a", "k1", bad_digest)
    bad_tail_event = dict(forged_event, event_id="bad-tail", payload=bad_payload, payload_digest=bad_digest, signature=bad_sig)
    with pytest.raises(ValueError, match="forbidden"):
        qa_service.SharedEvidenceService.restore_from_backup(
            pre_revoke_snap,
            (json.dumps(bad_tail_event, sort_keys=True) + "\n").encode("utf-8"),
            tmp_path / "bad-payload-restore",
            service_key=SERVICE_KEY,
        )

    # 4. Pre-revocation snapshot restored into directory with revocation ledger MUST NOT un-revoke reader-a or key k1
    svc.register_principal("alpha", "z-reader", "reader", "zr1", READER_KEY)
    svc.register_principal("alpha", "writer-a", "writer", "k9", WRITER_KEY)
    assert svc._load_revocation_ledger()["epoch"] == 0
    # Signed ledger missing epoch defaults to 0 before incrementing to 1
    svc._save_revocation_ledger({"projects": {}})
    svc.revoke_principal("alpha", "z-reader")
    svc.revoke_principal("alpha", "reader-a")
    svc.revoke_key("alpha", "writer-a", "k9")
    svc.revoke_key("alpha", "writer-a", "k1")
    svc.revoke_key("alpha", "writer-a", "k1")
    rev_ledger_bytes = (svc_dir / "revocations.json").read_bytes()
    rev_doc = json.loads(rev_ledger_bytes.decode("utf-8"))
    assert list(rev_doc.keys()) == ["body", "signature"]
    assert list(rev_doc["body"].keys()) == ["epoch", "projects"]
    assert rev_doc["body"]["epoch"] == 5
    alpha_rev = rev_doc["body"]["projects"]["alpha"]
    assert alpha_rev["principals"] == ["reader-a", "z-reader"]
    assert alpha_rev["keys"] == ["writer-a:k1", "writer-a:k9"]
    svc.close()

    # Restoring into same directory with revocations.json deleted still preserves DB-only revocation
    (svc_dir / "revocations.json").unlink()
    restored_same = qa_service.SharedEvidenceService.restore_from_backup(
        pre_revoke_snap, b"", svc_dir, service_key=SERVICE_KEY
    )
    with pytest.raises(PermissionError, match="revoked"):
        _pull_signed(restored_same, cursor=0, limit=10)
    with pytest.raises(PermissionError, match="revoked"):
        _append_signed(restored_same, event_id="evt-after-rollback", key_id="k1", key=WRITER_KEY)
    rebuilt_alpha = json.loads((svc_dir / "revocations.json").read_text(encoding="utf-8"))["body"]["projects"]["alpha"]
    assert "reader-a" in rebuilt_alpha["principals"]
    assert "writer-a:k1" in rebuilt_alpha["keys"]
    restored_same.close()

    # Also works when restoring into a fresh target_dir given only revocations.json
    fresh_dir = tmp_path / "fresh-with-ledger"
    fresh_dir.mkdir()
    (fresh_dir / "revocations.json").write_bytes(rev_ledger_bytes)
    restored_fresh = qa_service.SharedEvidenceService.restore_from_backup(
        pre_revoke_snap, b"", fresh_dir, service_key=SERVICE_KEY
    )
    with pytest.raises(PermissionError, match="revoked"):
        _pull_signed(restored_fresh, cursor=0, limit=10)
    with pytest.raises(PermissionError, match="revoked"):
        _append_signed(restored_fresh, event_id="evt-fresh-revoked-key", key_id="k1", key=WRITER_KEY)
    restored_fresh.close()

    # Tampered revocation ledger signature is rejected cleanly
    tampered_dir = tmp_path / "tampered-ledger"
    tampered_dir.mkdir()
    bad_rev = json.loads(rev_ledger_bytes.decode("utf-8"))
    bad_rev["body"]["epoch"] = 0
    (tampered_dir / "revocations.json").write_text(json.dumps(bad_rev), encoding="utf-8")
    with pytest.raises(ValueError, match="revocation ledger signature"):
        qa_service.SharedEvidenceService.restore_from_backup(
            pre_revoke_snap, b"", tampered_dir, service_key=SERVICE_KEY
        )
