#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Consolidated memory bus and adapter tests."""

from __future__ import annotations

import os
import sys
import tempfile
import shutil
import pytest
from tools.hub.memory_bus import UnifiedMemoryBus, GENESIS_HASH
from autogen_qa_broker import ActorQaBroker
from qa_event_stream import QaEventStream
from test_memory_os import TestMemoryOS
from tools.core.adapters import (
    BrokerMemoryBusAdapter,
    EventStreamMemoryBusAdapter,
    TestMemoryOSAdapter
)


# === Consolidated from tests/core/test_memory_bus.py ===

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT_DIR)



@pytest.fixture
def temp_db():
    tmp_dir = tempfile.mkdtemp()
    db_file = os.path.join(tmp_dir, "test_memory.db")
    bus = UnifiedMemoryBus(db_path=db_file)
    yield bus
    bus.close()
    shutil.rmtree(tmp_dir, ignore_errors=True)


@pytest.fixture
def mem_bus():
    bus = UnifiedMemoryBus(db_path=":memory:")
    yield bus
    bus.close()


# ---------------------------------------------------------------------------
# 1. Initialization & Schema Integrity
# ---------------------------------------------------------------------------

def test_memory_bus_initialization_and_stats(temp_db):
    stats = temp_db.get_stats()
    assert stats["memory_blocks"] == 0
    assert stats["actor_mailbox"] == 0
    assert stats["skill_vault"] == 0
    assert stats["healing_cache"] == 0
    assert stats["event_stream"] == 0


def test_memory_bus_wal_mode_on_disk(temp_db):
    cur = temp_db._conn.cursor()
    cur.execute("PRAGMA journal_mode;")
    mode = cur.fetchone()[0]
    cur.close()
    assert mode.lower() == "wal"


# ---------------------------------------------------------------------------
# 2. Blocks Partition
# ---------------------------------------------------------------------------

def test_blocks_set_get_and_update(mem_bus):
    # Insert new block
    res = mem_bus.set_block(
        label="auth_session",
        content={"token": "abc123xyz", "expires_in": 3600},
        scope="auth",
        tags="jwt,login"
    )
    assert res["label"] == "auth_session"
    assert res["scope"] == "auth"

    # Get block
    block = mem_bus.get_block("auth_session", scope="auth")
    assert block is not None
    assert block["content"]["token"] == "abc123xyz"
    assert block["tags"] == "jwt,login"

    # Update existing block
    mem_bus.set_block(
        label="auth_session",
        content={"token": "refreshed_token", "expires_in": 7200},
        scope="auth",
        tags="jwt,refreshed"
    )
    updated = mem_bus.get_block("auth_session", scope="auth")
    assert updated["content"]["token"] == "refreshed_token"
    assert updated["tags"] == "jwt,refreshed"


def test_blocks_scope_isolation_and_delete(mem_bus):
    mem_bus.set_block("config", "scope_a_val", scope="project_a")
    mem_bus.set_block("config", "scope_b_val", scope="project_b")

    a = mem_bus.get_block("config", scope="project_a")
    b = mem_bus.get_block("config", scope="project_b")
    assert a["content"] == "scope_a_val"
    assert b["content"] == "scope_b_val"

    # List by scope
    list_a = mem_bus.list_blocks(scope="project_a")
    assert len(list_a) == 1
    assert list_a[0]["label"] == "config"

    # Delete
    deleted = mem_bus.delete_block("config", scope="project_a")
    assert deleted is True
    assert mem_bus.get_block("config", scope="project_a") is None
    assert mem_bus.get_block("config", scope="project_b") is not None


# ---------------------------------------------------------------------------
# 3. Actor Mailbox Partition
# ---------------------------------------------------------------------------

def test_actor_mailbox_flow(mem_bus):
    # live-explorer sends discovery data to pom-crafter
    msg_id = mem_bus.send_message(
        sender="live-explorer",
        recipient="pom-crafter",
        stage="DISCOVERY",
        payload={"url": "https://example.com/login", "inputs": ["#user", "#pass"]}
    )
    assert msg_id.startswith("msg_")

    # Peek message does not change status
    peeked = mem_bus.peek_messages(recipient="pom-crafter")
    assert len(peeked) == 1
    assert peeked[0]["status"] == "PENDING"
    assert peeked[0]["payload"]["url"] == "https://example.com/login"

    # Receive message marks as PROCESSED
    received = mem_bus.receive_messages(recipient="pom-crafter", mark_read=True)
    assert len(received) == 1
    assert received[0]["message_id"] == msg_id

    # Subsequent receive has no pending messages
    none_pending = mem_bus.receive_messages(recipient="pom-crafter")
    assert len(none_pending) == 0


def test_actor_mailbox_filtering_and_custom_status(mem_bus):
    mem_bus.send_message("orchestrator", "test-runner", "HEADLESS_EXEC", {"run": 1})
    mem_bus.send_message("orchestrator", "failure-analyst", "AUTOPSY_HEAL", {"err": "timeout"})

    runner_msgs = mem_bus.receive_messages("test-runner", stage="HEADLESS_EXEC", mark_read=False)
    assert len(runner_msgs) == 1

    msg_id = runner_msgs[0]["message_id"]
    mem_bus.mark_message_status(msg_id, "ARCHIVED")

    archived = mem_bus.receive_messages("test-runner", status="ARCHIVED", mark_read=False)
    assert len(archived) == 1
    assert archived[0]["status"] == "ARCHIVED"


def test_actor_mailbox_multi_connection_atomic_claim(tmp_path):
    """Verifies that two independent connections to the same database claim messages atomically without duplication."""
    import concurrent.futures
    db_file = str(tmp_path / "atomic_mailbox.db")
    bus_admin = UnifiedMemoryBus(db_path=db_file)

    # Seed 10 messages for a single recipient
    for i in range(10):
        bus_admin.send_message("orchestrator", "worker-agent", "TASK", {"task_num": i})

    # Spin up two separate bus connections to simulate multi-process / multi-agent access
    bus_conn1 = UnifiedMemoryBus(db_path=db_file)
    bus_conn2 = UnifiedMemoryBus(db_path=db_file)

    claimed_by_1 = []
    claimed_by_2 = []

    def reader(bus, collector):
        msgs = bus.receive_messages("worker-agent", mark_read=True)
        collector.extend(m["message_id"] for m in msgs)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(reader, bus_conn1, claimed_by_1)
        f2 = executor.submit(reader, bus_conn2, claimed_by_2)
        f1.result()
        f2.result()

    # Total claimed must be 10, and zero intersection (atomic claim)
    total_claimed = len(claimed_by_1) + len(claimed_by_2)
    assert total_claimed == 10
    overlap = set(claimed_by_1).intersection(set(claimed_by_2))
    assert len(overlap) == 0


# ---------------------------------------------------------------------------
# 4. Skill Vault Partition
# ---------------------------------------------------------------------------

def test_skill_vault_store_and_search(mem_bus):
    sk_id = mem_bus.store_skill(
        name="LoginPage.submitCredentials",
        framework="Playwright_TS",
        content="async submitCredentials(u: string, p: string) { ... }",
        signature="submitCredentials(username: string, password: string): Promise<void>",
        metadata={"role": "auth", "tier": 1},
        verified=True
    )
    assert sk_id.startswith("sk_")

    # Exact lookup
    skill = mem_bus.get_skill("LoginPage.submitCredentials", "Playwright_TS")
    assert skill is not None
    assert skill["verified"] is True
    assert skill["metadata"]["role"] == "auth"

    # Search by keyword
    results = mem_bus.find_skills(query="submitCredentials", framework="Playwright_TS")
    assert len(results) == 1

    # Delete
    deleted = mem_bus.delete_skill(skill["skill_id"])
    assert deleted is True
    assert mem_bus.get_skill("LoginPage.submitCredentials", "Playwright_TS") is None


# ---------------------------------------------------------------------------
# 5. Healing Cache Partition
# ---------------------------------------------------------------------------

def test_healing_cache_record_and_hit_counting(mem_bus):
    sig = "ERR_ELEMENT_CLICK_INTERCEPTED_#checkout-btn"
    cache_id = mem_bus.record_healing(
        error_signature=sig,
        failed_code="page.click('#checkout-btn');",
        patch_code="await page.waitForSelector('.overlay', { state: 'detached' }); await page.click('#checkout-btn');",
        rca_verdict="Overlay backdrop blocking pointer events",
        verified=False
    )
    assert cache_id.startswith("heal_")

    item = mem_bus.lookup_healing(sig)
    assert item is not None
    assert item["hit_count"] == 1
    assert item["verified"] is False

    # Second hit increments count
    mem_bus.record_healing(
        error_signature=sig,
        failed_code="page.click('#checkout-btn');",
        patch_code="await page.locator('#checkout-btn').click({ force: true });",
        rca_verdict="Forced click fallback"
    )
    hit_item = mem_bus.lookup_healing(sig)
    assert hit_item["hit_count"] == 2
    assert "force" in hit_item["patch_code"]

    # Verify healing
    mem_bus.verify_healing(hit_item["cache_id"], verified=True)
    verified_item = mem_bus.lookup_healing(sig, verified_only=True)
    assert verified_item is not None
    assert verified_item["verified"] is True


# ---------------------------------------------------------------------------
# 6. Event Stream Partition & Hash Chaining
# ---------------------------------------------------------------------------

def test_event_stream_hash_chain_and_integrity(mem_bus):
    sess = "SESS_TEST_STREAM"

    ev1 = mem_bus.record_event(sess, "ACTION_NAVIGATE", "live-explorer", "DISCOVERY", {"url": "/login"})
    assert ev1["sequence"] == 1
    assert ev1["prev_hash"] == GENESIS_HASH

    ev2 = mem_bus.record_event(sess, "ACTION_CLICK", "live-explorer", "DISCOVERY", {"target": "#submit"})
    assert ev2["sequence"] == 2
    assert ev2["prev_hash"] == ev1["event_hash"]

    ev3 = mem_bus.record_event(sess, "ASSERTION_PASSED", "quality-gatekeeper", "ACCEPTANCE_DOD", {"gates": 10})
    assert ev3["sequence"] == 3
    assert ev3["prev_hash"] == ev2["event_hash"]

    valid, err = mem_bus.verify_stream_integrity(sess)
    assert valid is True
    assert err is None


def test_event_stream_detects_tampering(mem_bus):
    sess = "SESS_TAMPER"
    mem_bus.record_event(sess, "EVT_1", "actor", "DISCOVERY", {"v": 1})
    mem_bus.record_event(sess, "EVT_2", "actor", "DISCOVERY", {"v": 2})

    # Tamper with event 1 in database
    mem_bus._conn.execute(
        "UPDATE event_stream SET payload = '{\"malicious\": true}' WHERE session_id = ? AND sequence = 1;",
        (sess,)
    )

    valid, err = mem_bus.verify_stream_integrity(sess)
    assert valid is False
    assert "tampered" in err.lower() or "mismatch" in err.lower()


# ---------------------------------------------------------------------------
# 7. Checkpoints & Reversible Rollback
# ---------------------------------------------------------------------------

def test_event_stream_checkpoint_and_rollback(mem_bus):
    sess = "SESS_REVERSIBLE"

    mem_bus.record_event(sess, "INIT", "system", "DISCOVERY", {"status": "ok"})
    mem_bus.create_checkpoint(sess, "system", "DISCOVERY", "CP_BEFORE_DANGEROUS_ACTION")

    # Flaky or destructive operations occur
    mem_bus.record_event(sess, "DELETE_DATA", "test-runner", "HEADLESS_EXEC", {"dropped": True})
    mem_bus.record_event(sess, "FAIL_EXCEPTION", "test-runner", "HEADLESS_EXEC", {"error": "crash"})

    events_before = mem_bus.get_events(sess)
    assert len(events_before) == 4

    # Roll back to checkpoint
    rb = mem_bus.rollback_to_checkpoint(sess, "CP_BEFORE_DANGEROUS_ACTION")
    assert rb["event_type"] == "ROLLBACK_EXECUTED"

    events_after = mem_bus.get_events(sess)
    # Checkpoint preserved, delete & fail pruned, rollback event appended
    types = [e["event_type"] for e in events_after]
    assert "DELETE_DATA" not in types
    assert "FAIL_EXCEPTION" not in types
    assert "ROLLBACK_EXECUTED" in types


def test_event_stream_rollback_failure_atomicity(mem_bus, monkeypatch):
    sess = "SESS_ATOMIC_ROLLBACK"
    mem_bus.record_event(sess, "INIT", "system", "DISCOVERY", {"status": "ok"})
    mem_bus.create_checkpoint(sess, "system", "DISCOVERY", "CP_TARGET")
    mem_bus.record_event(sess, "ACTION_1", "runner", "EXEC", {"val": 1})
    mem_bus.record_event(sess, "ACTION_2", "runner", "EXEC", {"val": 2})

    events_before = mem_bus.get_events(sess)
    assert len(events_before) == 4

    # Inject failure into record_event during rollback audit append
    original_record = mem_bus.record_event

    def failing_record(*args, **kwargs):
        if kwargs.get("event_type") == "ROLLBACK_EXECUTED":
            raise RuntimeError("Injected audit failure")
        return original_record(*args, **kwargs)

    monkeypatch.setattr(mem_bus, "record_event", failing_record)

    import pytest
    with pytest.raises(RuntimeError, match="Injected audit failure"):
        mem_bus.rollback_to_checkpoint(sess, "CP_TARGET")

    # Verify atomicity: NO events were deleted because transaction rolled back
    events_after = mem_bus.get_events(sess)
    assert len(events_after) == 4
    types = [e["event_type"] for e in events_after]
    assert "ACTION_1" in types
    assert "ACTION_2" in types


# ---------------------------------------------------------------------------
# 8. ACID Transactions & Rollback
# ---------------------------------------------------------------------------

def test_transaction_commit_on_success(mem_bus):
    with mem_bus.transaction():
        mem_bus.set_block("txn_key", "txn_val")
        mem_bus.send_message("a", "b", "STAGE", {"data": 123})

    # Both committed
    assert mem_bus.get_block("txn_key")["content"] == "txn_val"
    assert len(mem_bus.peek_messages("b")) == 1


def test_transaction_rollback_on_exception(mem_bus):
    with pytest.raises(RuntimeError, match="Intentional test abort"):
        with mem_bus.transaction():
            mem_bus.set_block("rollback_key", "doomed_val")
            mem_bus.send_message("a", "b", "STAGE", {"doomed": True})
            raise RuntimeError("Intentional test abort within transaction")

    # Uncommitted mutations rolled back cleanly
    assert mem_bus.get_block("rollback_key") is None
    assert len(mem_bus.peek_messages("b")) == 0


# ---------------------------------------------------------------------------
# 9. Nested Savepoints
# ---------------------------------------------------------------------------

def test_nested_savepoint_rollback(mem_bus):
    with mem_bus.transaction():
        mem_bus.set_block("outer_key", "outer_val")

        with pytest.raises(ValueError, match="Nested step failed"):
            with mem_bus.savepoint("nested_trial"):
                mem_bus.set_block("nested_key", "nested_val")
                raise ValueError("Nested step failed")

        # Outer key preserved
        mem_bus.set_block("after_nested", "survived")

    assert mem_bus.get_block("outer_key")["content"] == "outer_val"
    assert mem_bus.get_block("nested_key") is None
    assert mem_bus.get_block("after_nested")["content"] == "survived"


# ---------------------------------------------------------------------------
# 10. Synchronous Test Abort
# ---------------------------------------------------------------------------

def test_abort_test_cleans_up_and_records_audit(mem_bus):
    sess = "SESS_ABORT"
    # Pre-existing pending message in mailbox
    mem_bus.send_message("live-explorer", "pom-crafter", "DISCOVERY", {"msg": "pending"})

    # Uncommitted transaction during test execution
    mem_bus.begin()
    mem_bus.set_block("uncommitted_block", "temporary")

    # Abort test triggered
    mem_bus.abort_test(session_id=sess, reason="Timeout waiting for DOM selector")

    # Uncommitted block rolled back
    assert mem_bus.get_block("uncommitted_block") is None

    # Pending mailbox messages updated to ABORTED
    aborted_msgs = mem_bus.receive_messages("pom-crafter", status="ABORTED", mark_read=False)
    assert len(aborted_msgs) == 1
    assert aborted_msgs[0]["status"] == "ABORTED"

    # Audit event logged
    events = mem_bus.get_events(sess)
    assert len(events) == 1
    assert events[0]["event_type"] == "TEST_ABORTED"
    assert "Timeout" in events[0]["payload"]["reason"]


# ---------------------------------------------------------------------------
# 11. Concurrency, String Payloads & Session Scoping Edge Cases
# ---------------------------------------------------------------------------

def test_event_stream_compact_and_arbitrary_string_payloads(mem_bus):
    """Verifies that compact JSON strings, raw strings, and primitives maintain hash integrity."""
    import json
    sess = "SESS_STRING_PAYLOADS"
    compact_json = json.dumps({"key": 1, "arr": [1, 2, 3]}, separators=(",", ":"))
    mem_bus.record_event(sess, "EVT_COMPACT", "actor", "STAGE", compact_json)
    mem_bus.record_event(sess, "EVT_RAW_STR", "actor", "STAGE", "Plain text message without JSON")
    mem_bus.record_event(sess, "EVT_DICT", "actor", "STAGE", {"nested": {"a": True, "b": None}})
    mem_bus.record_event(sess, "EVT_INT", "actor", "STAGE", 42)

    valid, err = mem_bus.verify_stream_integrity(sess)
    assert valid is True, f"Integrity check failed: {err}"
    assert err is None


def test_event_stream_multi_threaded_barrier_concurrency():
    """Verifies that multiple concurrent processes/threads recording events with barrier serialize without collisions."""
    import threading
    import tempfile
    import shutil

    tmp_dir = tempfile.mkdtemp()
    db_file = os.path.join(tmp_dir, "concurrent_bus.db")
    sess = "SESS_BARRIER_CONCURRENCY"

    # Pre-initialize schema in main thread to eliminate DD/pragma race on initial connect
    init_bus = UnifiedMemoryBus(db_path=db_file)
    init_bus.close()

    num_workers = 8
    barrier = threading.Barrier(num_workers)
    errors = []

    def worker(worker_id):
        worker_bus = None
        try:
            worker_bus = UnifiedMemoryBus(db_path=db_file)
            barrier.wait(timeout=10.0)
            for j in range(10):
                worker_bus.record_event(sess, f"EVT_{worker_id}_{j}", f"actor_{worker_id}", "EXEC", {"j": j})
        except Exception as e:
            errors.append((worker_id, type(e).__name__, str(e)))
        finally:
            if worker_bus:
                worker_bus.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(num_workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15.0)

    assert len(errors) == 0, f"Concurrent workers encountered errors: {errors}"

    verifier_bus = UnifiedMemoryBus(db_path=db_file)
    events = verifier_bus.get_events(sess)
    assert len(events) == 80
    valid, err = verifier_bus.verify_stream_integrity(sess)
    verifier_bus.close()
    shutil.rmtree(tmp_dir, ignore_errors=True)

    assert valid is True, f"Concurrent stream integrity failed: {err}"
    assert err is None


def test_rollback_to_checkpoint_selects_latest_duplicate_name(mem_bus):
    """Verifies that rollback selects the latest checkpoint when identical checkpoint names exist."""
    sess = "SESS_DUP_CHECKPOINTS"
    mem_bus.record_event(sess, "INIT", "sys", "DISCOVERY", {"step": 1})
    mem_bus.create_checkpoint(sess, "sys", "DISCOVERY", "CP_SAVE")  # sequence 2
    mem_bus.record_event(sess, "WORK_A", "sys", "DISCOVERY", {"step": 2})
    mem_bus.create_checkpoint(sess, "sys", "DISCOVERY", "CP_SAVE")  # sequence 4 (latest)
    mem_bus.record_event(sess, "WORK_B", "sys", "DISCOVERY", {"step": 3})  # sequence 5

    events_before = mem_bus.get_events(sess)
    assert len(events_before) == 5

    # Roll back to CP_SAVE should revert to sequence 4, removing sequence 5 only
    rb = mem_bus.rollback_to_checkpoint(sess, "CP_SAVE")
    assert rb["event_type"] == "ROLLBACK_EXECUTED"
    assert rb["payload"]["reverted_to_sequence"] == 4

    events_after = mem_bus.get_events(sess)
    types = [e["event_type"] for e in events_after]
    assert "WORK_B" not in types
    assert "WORK_A" in types
    assert types == ["INIT", "CHECKPOINT", "WORK_A", "CHECKPOINT", "ROLLBACK_EXECUTED"]


def test_actor_mailbox_session_isolation_and_abort(mem_bus):
    """Verifies that messages with session_id are isolated and only aborted for matching session."""
    # S1 message
    mem_bus.send_message("live-explorer", "pom-crafter", "DISCOVERY", {"task": "S1"}, session_id="SESS_01")
    # S2 message
    mem_bus.send_message("live-explorer", "pom-crafter", "DISCOVERY", {"task": "S2"}, session_id="SESS_02")

    # Both are pending
    s1_msgs = mem_bus.peek_messages("pom-crafter", session_id="SESS_01")
    s2_msgs = mem_bus.peek_messages("pom-crafter", session_id="SESS_02")
    assert len(s1_msgs) == 1
    assert len(s2_msgs) == 1

    # Abort only SESS_01
    mem_bus.abort_test(session_id="SESS_01", reason="S1 abort")

    # SESS_01 message is ABORTED
    aborted_s1 = mem_bus.receive_messages("pom-crafter", status="ABORTED", mark_read=False, session_id="SESS_01")
    assert len(aborted_s1) == 1

    # SESS_02 message is still PENDING
    pending_s2 = mem_bus.peek_messages("pom-crafter", session_id="SESS_02")
    assert len(pending_s2) == 1
    assert pending_s2[0]["payload"]["task"] == "S2"


def test_m4_positive_two_phase_ack_and_savepoint_depth(mem_bus):
    """M4 Positive: two_phase claims PENDING->IN_FLIGHT->PROCESSED via ack_message; nested savepoints track depth."""
    from tools.hub.memory_bus import MailboxMessageStatus

    assert MailboxMessageStatus.IN_FLIGHT == "IN_FLIGHT"
    assert MailboxMessageStatus.DEAD_LETTER == "DEAD_LETTER"

    msg_id = mem_bus.send_message("planner", "worker-1", "EXEC", {"step": 1}, session_id="SESS_M4")
    claimed = mem_bus.receive_messages("worker-1", ack_mode="two_phase", lease_seconds=0.5)
    assert len(claimed) == 1
    assert claimed[0]["message_id"] == msg_id
    assert claimed[0]["session_id"] == "SESS_M4"
    assert claimed[0]["status"] == "IN_FLIGHT"
    assert claimed[0]["delivery_attempts"] == 1
    assert claimed[0]["lease_expires_at"] is not None

    # Peek IN_FLIGHT preserves persisted lease_expires_at column
    in_flight_rows = mem_bus.receive_messages("worker-1", status="IN_FLIGHT", mark_read=False)
    assert len(in_flight_rows) == 1
    assert in_flight_rows[0]["lease_expires_at"] is not None

    # Second consumer cannot steal IN_FLIGHT message
    assert mem_bus.receive_messages("worker-1", ack_mode="two_phase") == []

    mb_in_flight = mem_bus.get_mailbox_state_envelope("worker-1")
    assert mb_in_flight["counts"]["IN_FLIGHT"] == 1
    assert mb_in_flight["state_envelope"]["machine"] == "actor_mailbox"
    assert mb_in_flight["state_envelope"]["current_state"] == "IN_FLIGHT"
    assert "PROCESSED" in mb_in_flight["state_envelope"]["allowed_next"]

    assert mem_bus.ack_message(msg_id) is True
    assert mem_bus.ack_message(msg_id) is False
    mb_done = mem_bus.get_mailbox_state_envelope("worker-1")
    assert mb_done["counts"]["PROCESSED"] == 1
    assert mb_done["state_envelope"]["current_state"] == "PROCESSED"
    assert mb_done["state_envelope"]["terminal"] is True

    # Verify standalone savepoint and nested transaction savepoint_depth tracking
    assert mem_bus.savepoint_depth == 0
    with mem_bus.savepoint("standalone_sp"):
        assert mem_bus.savepoint_depth == 1
    assert mem_bus.savepoint_depth == 0
    with mem_bus.transaction():
        assert mem_bus.savepoint_depth == 0
        with mem_bus.transaction():
            assert mem_bus.savepoint_depth == 1
            with mem_bus.savepoint("inner_sp"):
                assert mem_bus.savepoint_depth == 2
            assert mem_bus.savepoint_depth == 1
        assert mem_bus.savepoint_depth == 0
    assert mem_bus.savepoint_depth == 0


def test_m4_negative_nack_dead_letter_and_invalid_ack_mode(mem_bus):
    """M4 Negative: Repeated nack moves message to DEAD_LETTER; invalid ack_mode and lease raise ValueError."""
    with pytest.raises(ValueError, match="Unsupported ack_mode"):
        mem_bus.receive_messages("worker-neg", ack_mode="bogus")

    msg_id = mem_bus.send_message("planner", "worker-neg", "EXEC", {"job": "bad"})
    with pytest.raises(ValueError, match="lease_seconds"):
        mem_bus.receive_messages("worker-neg", ack_mode="two_phase", lease_seconds=0.0)

    # Attempt 1 -> nack requeues to PENDING (max_attempts=2)
    claimed1 = mem_bus.receive_messages("worker-neg", ack_mode="two_phase", lease_seconds=30.0)
    assert len(claimed1) == 1
    nack1 = mem_bus.nack_message(msg_id, error="transient timeout", max_attempts=2)
    assert nack1["updated"] is True
    assert nack1["status"] == "PENDING"
    assert nack1["dead_lettered"] is False
    assert nack1["delivery_attempts"] == 1

    # Attempt 2 -> nack exhausts max_attempts -> DEAD_LETTER
    claimed2 = mem_bus.receive_messages("worker-neg", ack_mode="two_phase", lease_seconds=30.0)
    assert len(claimed2) == 1
    assert claimed2[0]["delivery_attempts"] == 2
    nack2 = mem_bus.nack_message(msg_id, error="permanent failure", max_attempts=2)
    assert nack2["updated"] is True
    assert nack2["status"] == "DEAD_LETTER"
    assert nack2["dead_lettered"] is True

    # Nacking non-IN_FLIGHT or missing message returns updated=False
    assert mem_bus.nack_message(msg_id)["updated"] is False
    assert mem_bus.nack_message("msg_missing")["updated"] is False
    assert mem_bus.ack_message("msg_missing") is False

    mb_dlq = mem_bus.get_mailbox_state_envelope("worker-neg")
    assert mb_dlq["counts"]["DEAD_LETTER"] == 1
    assert mb_dlq["state_envelope"]["current_state"] == "DEAD_LETTER"
    assert mb_dlq["state_envelope"]["terminal"] is True
    assert "dead-letter" in (mb_dlq["state_envelope"]["blocked_reason"] or "").lower()


def test_m4_boundary_reclaim_expired_leases_and_exception_depth_reset(mem_bus):
    """M4 Boundary: Expired IN_FLIGHT leases reclaim to PENDING then DEAD_LETTER; failed savepoint decrements depth."""
    m1 = mem_bus.send_message("planner", "worker-lease", "EXEC", {"k": 1})
    claimed = mem_bus.receive_messages("worker-lease", ack_mode="two_phase", lease_seconds=10.0)
    lease_exp = claimed[0]["lease_expires_at"]

    # Before expiration: nothing reclaimed
    before = mem_bus.reclaim_expired_leases(max_attempts=2, now_epoch=lease_exp - 1.0)
    assert before == {"requeued": 0, "dead_lettered": 0}

    # At/after expiration (attempt 1 < 2): requeued to PENDING
    reclaimed1 = mem_bus.reclaim_expired_leases(max_attempts=2, now_epoch=lease_exp + 1.0)
    assert reclaimed1 == {"requeued": 1, "dead_lettered": 0}

    # Re-claim (attempt 2 == max_attempts) and expire -> DEAD_LETTER
    claimed2 = mem_bus.receive_messages("worker-lease", ack_mode="two_phase", lease_seconds=10.0)
    assert claimed2[0]["message_id"] == m1
    assert claimed2[0]["delivery_attempts"] == 2
    reclaimed2 = mem_bus.reclaim_expired_leases(max_attempts=2, now_epoch=claimed2[0]["lease_expires_at"] + 1.0)
    assert reclaimed2 == {"requeued": 0, "dead_lettered": 1}

    # Exception inside nested savepoint cleanly restores savepoint_depth to 0
    with pytest.raises(RuntimeError, match="inner fail"):
        with mem_bus.transaction():
            with mem_bus.savepoint("sp_fail"):
                assert mem_bus.savepoint_depth == 1
                raise RuntimeError("inner fail")
    assert mem_bus.savepoint_depth == 0


def test_m4_resilience_default_auto_ack_and_empty_mailbox_envelope(mem_bus, tmp_path, caplog):
    """M4 Resilience: Default ack_mode='auto' preserves legacy behavior, migrates legacy DBs, and logs skipped ALTERs."""
    import logging
    import sqlite3

    empty_env = mem_bus.get_mailbox_state_envelope()
    assert empty_env["counts"]["PENDING"] == 0
    assert empty_env["state_envelope"]["current_state"] == "PROCESSED"
    assert empty_env["state_envelope"]["terminal"] is True

    mem_bus.send_message("a", "b", "STAGE", {"legacy": True})
    mb_pending = mem_bus.get_mailbox_state_envelope("b")
    assert mb_pending["state_envelope"]["current_state"] == "PENDING"
    assert mb_pending["state_envelope"]["terminal"] is False

    msgs = mem_bus.receive_messages("b")
    assert len(msgs) == 1
    assert mem_bus.peek_messages("b") == []
    processed = mem_bus.receive_messages("b", status="PROCESSED", mark_read=False)
    assert len(processed) == 1

    # Legacy SQLite DB missing lease_expires_at/delivery_attempts/last_error migrates cleanly
    legacy_db = str(tmp_path / "legacy_mailbox.db")
    conn = sqlite3.connect(legacy_db)
    conn.execute(
        "CREATE TABLE actor_mailbox (message_id TEXT PRIMARY KEY, sender TEXT NOT NULL, "
        "recipient TEXT NOT NULL, stage TEXT NOT NULL, payload TEXT NOT NULL, "
        "status TEXT NOT NULL DEFAULT 'PENDING', created_at TEXT NOT NULL, read_at TEXT);"
    )
    conn.commit()
    conn.close()
    migrated = UnifiedMemoryBus(db_path=legacy_db)
    try:
        mid = migrated.send_message("s", "r", "ST", {"v": 1})
        claimed = migrated.receive_messages("r", ack_mode="two_phase", lease_seconds=5.0)
        assert len(claimed) == 1 and claimed[0]["message_id"] == mid
        assert migrated.ack_message(mid) is True
    finally:
        migrated.close()

    with caplog.at_level(logging.DEBUG, logger="memory_bus"):
        reopened = UnifiedMemoryBus(db_path=legacy_db)
        reopened.close()
    assert any("Mailbox column migration skipped" in r.message for r in caplog.records)


# === Consolidated from tests/core/test_memory_bus_adapters.py ===

M1_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(M1_ROOT_DIR, "tools")
CORE_DIR = os.path.join(TOOLS_DIR, "core")
for p in (TOOLS_DIR, CORE_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)



@pytest.fixture
def bus():
    """In-memory UnifiedMemoryBus for isolated testing."""
    mb = UnifiedMemoryBus(db_path=":memory:")
    yield mb
    mb.close()


def test_broker_memory_bus_adapter_messaging(bus):
    adapter = BrokerMemoryBusAdapter(bus=bus)
    r = adapter.send_message(
        from_actor="test-runner",
        to_actor="failure-analyst",
        topic="TEST_FAILED",
        payload={"test": "login.spec.ts", "error": "timeout"}
    )
    assert r["status"] == "PASS"
    assert "message_id" in r

    msgs = adapter.fetch_messages("failure-analyst", mark_read=True)
    assert len(msgs) == 1
    assert msgs[0]["from_actor"] == "test-runner"
    assert msgs[0]["topic"] == "TEST_FAILED"
    assert msgs[0]["payload"]["test"] == "login.spec.ts"
    assert msgs[0]["read"] is True


def test_broker_memory_bus_adapter_pubsub(bus):
    adapter = BrokerMemoryBusAdapter(bus=bus)
    adapter.subscribe("failure-analyst", "MUTATION_ALERT")
    adapter.subscribe("pom-crafter", "MUTATION_ALERT")

    pub_res = adapter.publish("MUTATION_ALERT", {"mutant_id": "MUT-0001", "survived": True})
    assert pub_res["status"] == "PASS"
    assert pub_res["delivered_count"] == 2

    fa_msgs = adapter.fetch_messages("failure-analyst")
    pom_msgs = adapter.fetch_messages("pom-crafter")
    assert len(fa_msgs) == 1
    assert len(pom_msgs) == 1


def test_actor_qa_broker_delegation_to_bus(bus):
    broker = ActorQaBroker(use_memory_bus=True, memory_bus=bus)
    assert broker._bus_adapter is not None

    broker.send_message("lead-qa", "live-explorer", "PROBE_PAGE", {"url": "https://example.com"})
    msgs = broker.fetch_messages("live-explorer")
    assert len(msgs) == 1
    assert msgs[0]["topic"] == "PROBE_PAGE"

    health = broker.check_health()
    assert health["status"] == "PASS"
    assert health["backend"] == "UnifiedMemoryBus"

    # Verify state property delegation to UnifiedMemoryBus
    state = broker.state
    assert "live-explorer" in state["mailboxes"]
    assert len(state["mailboxes"]["live-explorer"]) == 1
    assert state["mailboxes"]["live-explorer"][0]["topic"] == "PROBE_PAGE"


def test_event_stream_memory_bus_adapter(bus):
    adapter = EventStreamMemoryBusAdapter(bus=bus)
    init_res = adapter.init_stream("TEST_SESSION_01")
    assert init_res["status"] == "PASS"
    assert "genesis_hash" in init_res

    adapter.record_event("stream_01", "ACTION_CLICK", "live-explorer", {"target": "#btn"})
    adapter.record_event("stream_01", "CHECKPOINT", "system", {"checkpoint_id": "CP1"}, checkpoint_id="CP1")
    adapter.record_event("stream_01", "ACTION_TYPE", "live-explorer", {"text": "hello"})

    ver_res = adapter.verify_stream("stream_01")
    assert ver_res["status"] == "PASS"
    assert ver_res["valid"] is True
    assert ver_res["events_verified"] >= 3

    # Rollback to CP1
    rb = adapter.rollback("stream_01", "CP1")
    assert rb["status"] == "PASS"
    assert rb["rolled_back_to"] == "CP1"


def test_qa_event_stream_delegation_to_bus(bus):
    engine = QaEventStream(use_memory_bus=True, memory_bus=bus)
    assert engine._bus_adapter is not None

    init = engine.init_stream("SESS_DELEGATE", "out.jsonl")
    assert init["status"] == "PASS"

    rec = engine.record_event("SESS_DELEGATE", "ACTION_NAVIGATE", "live-explorer", {"url": "/home"})
    assert rec["status"] == "PASS"

    ver = engine.verify_stream("SESS_DELEGATE")
    assert ver["status"] == "PASS"
    assert ver["valid"] is True


def test_test_memory_os_adapter_core_recall_archival(bus):
    adapter = TestMemoryOSAdapter(bus=bus)

    # Core
    adapter.update_core("auth_token", {"token": "secret_jwt", "expires": 3600})
    core = adapter.get_core("auth_token")
    assert core is not None
    assert core["data"]["token"] == "secret_jwt"

    # Recall
    adapter.record_recall_step("SESS_RECALL", "CLICK", "live-explorer", {"elem": "#submit"})
    history = adapter.get_recall_history("SESS_RECALL")
    assert len(history) == 1
    assert history[0]["actor"] == "live-explorer"

    # Archival
    adapter.archival_insert("LOCATOR_FIX", {"page": "LoginPage", "locator": "getByRole('button')"}, aut_version="v2.1")
    search_res = adapter.archival_search("LoginPage", aut_version="v2.1")
    assert len(search_res) >= 1
    assert search_res[0]["payload"]["page"] == "LoginPage"


def test_test_memory_os_delegation_to_bus(bus):
    mem = TestMemoryOS(use_memory_bus=True, memory_bus=bus)
    assert mem._bus_adapter is not None

    mem.update_core("env_config", {"base_url": "http://localhost:3000"})
    res = mem.get_core("env_config")
    assert res is not None
    assert res["data"]["base_url"] == "http://localhost:3000"

    seq = mem.recall_insert("SESS_TEST", "TYPE", "live-explorer", {"text": "admin"})
    assert seq >= 1
    rec_log = mem.recall_log("SESS_TEST")
    assert len(rec_log) == 1

    mem.archival_insert("FLAKY_PATTERN", {"test": "Checkout", "fix": "smart_wait"}, aut_version="v3.0")
    results = mem.archival_search("Checkout", aut_version="v3.0")
    assert len(results["matches"]) >= 1

    # Verify list_core and gc delegation
    core_list = mem.list_core()
    assert len(core_list) >= 1
    assert any(b["block_key"] == "env_config" for b in core_list)

    gc_res = mem.gc()
    assert gc_res["status"] == "PASS"
    assert gc_res["backend"] == "UnifiedMemoryBus"
