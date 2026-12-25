# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-56 unit tests for M89 local verification, 24h lease, revocation, and opt-out cleanup."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path
import pytest

from tools.harness import experience_library as el
from tools.orchestration import network_admission as na
from tools.orchestration import network_bundle as nb
from tools.orchestration import network_inbox as ni
from tools.orchestration import network_policy as np_mod


def _card(domain: str = "web_pom") -> nb.LessonCard:
    return nb.LessonCard(1, domain, "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")


def _stage(inbox: ni.QuarantineInbox, card: nb.LessonCard, expires_utc: str = "2027-01-01T00:00:00Z") -> None:
    pack = json.dumps({"schema": 1, "domain": card.domain, "cards": [json.loads(nb.canonical_card_bytes(card).decode("utf-8"))]}).encode("utf-8")
    inbox.stage_pack(card.domain, pack, expected_sha256=hashlib.sha256(pack).hexdigest(), sequence=1, expires_utc=expires_utc)


def test_m89_tc56_local_admission_lease_revocation_and_opt_out_cleanup(tmp_path: Path) -> None:
    card = _card("web_pom")
    dig = nb.card_digest(card)
    inbox = ni.QuarantineInbox(tmp_path / "inbox", project_scope="proj-a")
    _stage(inbox, card)
    pol = np_mod.SharingPolicy("community", True, False, 1, "9001", "github")
    cursor = np_mod.FeedCursor("community", "9001", "web_pom", 1, "chk-1")

    # Missing compatible local fixture stays unverified and unusable
    no_fix = na.admit_locally(
        card, "proof-0", cursor, policy=pol, inbox=inbox,
        recipe_runner=None, now_utc="2026-12-23T04:00:00Z",
    )
    assert isinstance(no_fix, na.LocalLessonStatus)
    assert no_fix.local_verdict == "unverified"
    assert no_fix.usable is False
    assert no_fix.reason == "no_compatible_fixture"
    with pytest.raises(FrozenInstanceError):
        no_fix.usable = True  # type: ignore[misc]

    # Failed local reproduction stays unusable despite popularity ("multiple")
    fail_st = na.admit_locally(
        card, "proof-fail", cursor, policy=pol, inbox=inbox,
        recipe_runner=lambda c: False, now_utc="2026-12-23T04:00:00Z",
    )
    assert fail_st.usable is False
    assert fail_st.local_verdict == "rejected"

    # Passing local verification grants 24-hour lease
    ok_st = na.admit_locally(
        card, "proof-ok", cursor, policy=pol, inbox=inbox,
        recipe_runner=lambda c: True, now_utc="2026-12-23T04:00:00Z",
    )
    assert ok_st.usable is True
    assert ok_st.local_verdict == "verified"
    assert ok_st.lease_expires_utc == "2026-12-24T04:00:00Z"

    # Retrieval rechecks policy, lease, manifest expiry, scope, domain, and revocation
    assert na.is_network_lesson_usable(ok_st, policy=pol, inbox=inbox, now_utc="2026-12-23T12:00:00Z", domain="web_pom") is True
    assert na.is_network_lesson_usable(ok_st, policy=pol, inbox=inbox, now_utc="2026-12-24T04:00:01Z", domain="web_pom") is False
    assert na.is_network_lesson_usable(ok_st, policy=pol, inbox=inbox, now_utc="2026-12-23T12:00:00Z", domain="api_contract") is False
    priv = np_mod.resolve_sharing_policy(None)
    assert na.is_network_lesson_usable(ok_st, policy=priv, inbox=inbox, now_utc="2026-12-23T12:00:00Z", domain="web_pom") is False

    # Revocation invalidates immediately
    inbox.apply_revocations([dig])
    assert na.is_network_lesson_usable(ok_st, policy=pol, inbox=inbox, now_utc="2026-12-23T12:00:00Z", domain="web_pom") is False

    # Cleanup on opt-out clears quarantined data without breaking local offline ExperienceLibrary
    inbox.clear_all()
    assert inbox.list_quarantined() == ()
    local_lib = el.ExperienceLibrary(tmp_path / "offline_lib", loop_mode="agg")
    assert local_lib.network_refs_count() == 0
    assert local_lib.retain(100) == ()
    assert na.is_network_lesson_usable(
        na.LocalLessonStatus(dig, "verified", True, "", "2026-12-24T04:00:00Z", "web_pom"),
        policy=pol, inbox=inbox, now_utc="2026-12-23T12:00:00Z", domain="web_pom",
    ) is False


def test_m89_tc56_clock_drift_and_expired_manifest_rejected(tmp_path: Path) -> None:
    card = _card("flaky_triage")
    inbox = ni.QuarantineInbox(tmp_path / "inbox2", project_scope="proj-b")
    _stage(inbox, card, expires_utc="2026-12-20T00:00:00Z")
    pol = np_mod.SharingPolicy("community", True, False, 1, "9001", "github")
    cursor = np_mod.FeedCursor("community", "9001", "flaky_triage", 1, "chk-2")
    expired = na.admit_locally(
        card, "proof-exp", cursor, policy=pol, inbox=inbox,
        recipe_runner=lambda c: True, now_utc="2026-12-23T04:00:00Z",
    )
    assert expired.usable is False
    assert expired.reason == "manifest_expired"

    # Receive-disabled policy, revoked digest, missing-in-quarantine, and raising runner fail closed
    priv = np_mod.resolve_sharing_policy(None)
    assert na.admit_locally(card, "p", cursor, policy=priv, inbox=inbox, recipe_runner=lambda c: True, now_utc="2026-12-20T00:00:00Z").reason == "policy_receive_disabled"
    inbox2 = ni.QuarantineInbox(tmp_path / "inbox3", project_scope="proj-c")
    assert na.admit_locally(card, "p", cursor, policy=pol, inbox=inbox2, recipe_runner=lambda c: True, now_utc="2026-12-20T00:00:00Z").reason == "not_in_quarantine"
    _stage(inbox2, card, expires_utc="2027-01-01T00:00:00Z")
    def _boom(c):
        raise RuntimeError("fixture crash")
    assert na.admit_locally(card, "p", cursor, policy=pol, inbox=inbox2, recipe_runner=_boom, now_utc="2026-12-23T04:00:00Z").reason == "local_fixture_failed"
    inbox2.apply_revocations([nb.card_digest(card)])
    assert na.admit_locally(card, "p", cursor, policy=pol, inbox=inbox2, recipe_runner=lambda c: True, now_utc="2026-12-23T04:00:00Z").reason == "digest_revoked"
    # Invalid timestamp on usability check returns False
    assert na.is_network_lesson_usable(
        na.LocalLessonStatus(nb.card_digest(card), "verified", True, "", "bad-date", "flaky_triage"),
        policy=pol, inbox=inbox2, now_utc="bad-date", domain="flaky_triage",
    ) is False


def test_w4_11a_positive_negative_boundary_cli_and_resilience_cursor_checks_and_library_ref(tmp_path: Path) -> None:
    """W4-11a (RC-080 part 1): admit_locally enforces FeedCursor fields and optionally records network ref."""
    card = _card("web_pom")
    inbox = ni.QuarantineInbox(tmp_path / "inbox_cur", project_scope="proj-cur")
    _stage(inbox, card)
    pol = np_mod.SharingPolicy("community", True, False, 1, "9001", "github")

    bad_cursors = [
        np_mod.FeedCursor("organization", "9001", "web_pom", 1, "chk-1"),
        np_mod.FeedCursor("community", "wrong-repo", "web_pom", 1, "chk-1"),
        np_mod.FeedCursor("community", "9001", "api_contract", 1, "chk-1"),
        np_mod.FeedCursor("community", "9001", "web_pom", 0, "chk-1"),
        np_mod.FeedCursor("community", "9001", "web_pom", 1, ""),
    ]
    for bad_cur in bad_cursors:
        st = na.admit_locally(
            card, "proof-bad", bad_cur, policy=pol, inbox=inbox,
            recipe_runner=lambda _c: True, now_utc="2026-12-23T04:00:00Z",
        )
        assert st.usable is False and st.reason == "cursor_mismatch"

    # Sequence ahead of staged row also rejected
    ahead_cur = np_mod.FeedCursor("community", "9001", "web_pom", 2, "chk-1")
    assert na.admit_locally(
        card, "proof-ahead", ahead_cur, policy=pol, inbox=inbox,
        recipe_runner=lambda _c: True, now_utc="2026-12-23T04:00:00Z",
    ).reason == "cursor_mismatch"

    # Valid cursor succeeds and records ref in optional library
    good_cur = np_mod.FeedCursor("community", "9001", "web_pom", 1, "chk-1")
    lib = el.ExperienceLibrary(tmp_path / "lib_cur", loop_mode="agg")
    ok = na.admit_locally(
        card, "proof-ok", good_cur, policy=pol, inbox=inbox,
        recipe_runner=lambda _c: True, now_utc="2026-12-23T04:00:00Z",
        library=lib,
    )
    assert ok.usable is True and ok.reason == "locally_verified"
    assert lib.network_refs_count() == 1


def test_m46_positive_reevaluate_admitted_and_preserve_receipts(tmp_path: Path) -> None:
    """M46 positive: fresh policy admits valid lesson, records and preserves historical receipt."""
    card = _card("web_pom")
    dig = nb.card_digest(card)
    inbox = ni.QuarantineInbox(tmp_path / "inbox_m46", project_scope="proj-m46")
    _stage(inbox, card)
    inbox.record_historical_receipt({"receipt_id": "rcpt-1", "lesson_digest": dig, "event": "admitted"})
    pol = np_mod.SharingPolicy("community", True, False, 1, "9001", "github")
    cursor = np_mod.FeedCursor("community", "9001", "web_pom", 1, "chk-1")
    inbox.save_cursor(cursor)

    st = na.admit_locally(
        card, "proof-m46", cursor, policy=pol, inbox=inbox,
        recipe_runner=lambda _c: True, now_utc="2026-12-25T04:00:00Z",
    )
    rep = na.reevaluate_admitted_lessons(
        [st], policy=pol, inbox=inbox, now_utc="2026-12-25T05:00:00Z",
        domain="web_pom", candidate_sha="sha-46", evidence_digest="e" * 64,
        replay_sequence=1, cursor=cursor,
    )
    assert isinstance(rep, na.AdmissionReport)
    with pytest.raises(FrozenInstanceError):
        rep.revoked_used = 1  # type: ignore[misc]
    assert rep.status == "admitted"
    assert rep.revoked_used == 0
    assert rep.usable_digests == (dig,)
    assert rep.dropped_digests == ()
    assert rep.preserved_receipts == 1
    assert rep.candidate_sha == "sha-46"
    assert rep.evidence_digest == "e" * 64
    assert inbox.list_historical_receipts()[0]["receipt_id"] == "rcpt-1"


def test_m46_negative_withdrawal_replay_and_restart_exclude_revoked(tmp_path: Path) -> None:
    """M46 negative: stale replay after withdrawal cannot admit revoked lesson even after restart."""
    card = _card("web_pom")
    dig = nb.card_digest(card)
    root = tmp_path / "inbox_m46_neg"
    inbox = ni.QuarantineInbox(root, project_scope="proj-neg")
    _stage(inbox, card)
    inbox.record_historical_receipt({"receipt_id": "rcpt-w1", "lesson_digest": dig, "event": "admitted"})
    pol = np_mod.SharingPolicy("community", True, False, 1, "9001", "github")
    cursor_v2 = np_mod.FeedCursor("community", "9001", "web_pom", 2, "chk-2")
    inbox.save_cursor(cursor_v2)

    st = na.LocalLessonStatus(dig, "verified", True, "locally_verified", "2026-12-26T04:00:00Z", "web_pom", "p1")
    inbox.apply_revocations([dig])

    # Simulate process restart with brand-new QuarantineInbox pointing to same directory
    restarted = ni.QuarantineInbox(root, project_scope="proj-neg")
    assert restarted.is_stale_replay("community", "9001", "web_pom", 1) is True
    assert restarted.is_stale_replay("community", "9001", "web_pom", 2) is False
    assert restarted.is_stale_replay("community", "9001", "web_pom", True) is True  # type: ignore[arg-type]
    assert restarted.is_stale_replay("community", "9001", "web_pom", 0) is True

    replay_rep = na.reevaluate_admitted_lessons(
        [st], policy=pol, inbox=restarted, now_utc="2026-12-25T05:00:00Z",
        domain="web_pom", candidate_sha="sha-rep", evidence_digest="f" * 64,
        replay_sequence=1, cursor=cursor_v2,
    )
    assert replay_rep.status == "stale_replay_blocked"
    assert replay_rep.revoked_used == 0
    assert replay_rep.usable_digests == ()
    assert replay_rep.dropped_digests == (dig,)
    assert replay_rep.preserved_receipts == 1

    # Even without replay_sequence, revoked card is dropped and historical receipt preserved
    rev_rep = na.reevaluate_admitted_lessons(
        [st], policy=pol, inbox=restarted, now_utc="2026-12-25T05:00:00Z",
        domain="web_pom", candidate_sha="sha-rev", evidence_digest="f" * 64,
    )
    assert rev_rep.status == "none_usable"
    assert rev_rep.revoked_used == 0
    assert rev_rep.usable_digests == ()
    assert rev_rep.dropped_digests == (dig,)
    assert rev_rep.preserved_receipts == 1


def test_m46_boundary_local_only_and_empty_statuses(tmp_path: Path) -> None:
    """M46 boundary: receive-disabled keeps local_only mode; empty status list yields none_usable."""
    card = _card("web_pom")
    dig = nb.card_digest(card)
    inbox = ni.QuarantineInbox(tmp_path / "inbox_m46_bnd", project_scope="proj-bnd")
    _stage(inbox, card)
    pol = np_mod.SharingPolicy("community", True, False, 1, "9001", "github")
    cursor = np_mod.FeedCursor("community", "9001", "web_pom", 1, "chk-1")
    st = na.admit_locally(card, "p", cursor, policy=pol, inbox=inbox, recipe_runner=lambda _c: True, now_utc="2026-12-25T04:00:00Z")

    priv = np_mod.resolve_sharing_policy(None)
    local_rep = na.reevaluate_admitted_lessons(
        [st], policy=priv, inbox=inbox, now_utc="2026-12-25T05:00:00Z",
        domain="web_pom", candidate_sha="s", evidence_digest="a" * 64,
    )
    assert local_rep.status == "local_only"
    assert local_rep.revoked_used == 0
    assert local_rep.usable_digests == ()
    assert local_rep.dropped_digests == (dig,)

    empty_rep = na.reevaluate_admitted_lessons(
        [], policy=pol, inbox=inbox, now_utc="2026-12-25T05:00:00Z",
        domain="web_pom", candidate_sha="s", evidence_digest="a" * 64,
    )
    assert empty_rep.status == "none_usable"
    assert empty_rep.revoked_used == 0
    assert empty_rep.usable_digests == ()
    assert empty_rep.dropped_digests == ()
    assert inbox.list_historical_receipts() == ()
    # Fresh inbox with no stored cursor (sequence=0) still rejects non-positive/bool sequence
    fresh_inbox = ni.QuarantineInbox(tmp_path / "inbox_m46_fresh", project_scope="proj-fresh")
    assert fresh_inbox.is_stale_replay("community", "9001", "web_pom", 0) is True
    assert fresh_inbox.is_stale_replay("community", "9001", "web_pom", True) is True  # type: ignore[arg-type]
    assert fresh_inbox.is_stale_replay("community", "9001", "web_pom", 1) is False


def test_m46_resilience_clear_all_preserves_historical_receipts_and_revocations(tmp_path: Path) -> None:
    """M46 resilience: opt-out clear_all deletes cache/cursors while preserving receipts and revocations."""
    card = _card("web_pom")
    dig = nb.card_digest(card)
    inbox = ni.QuarantineInbox(tmp_path / "inbox_m46_res", project_scope="proj-res")
    _stage(inbox, card)
    inbox.save_cursor(np_mod.FeedCursor("community", "9001", "web_pom", 3, "chk-3"))
    inbox.record_historical_receipt({"receipt_id": "rcpt-keep", "lesson_digest": dig, "event": "withdrawn"})
    inbox.apply_revocations([dig])
    inbox.clear_all()
    assert inbox.list_quarantined() == ()
    assert inbox.load_cursor("community", "9001", "web_pom").sequence == 0
    assert inbox.revoked_digests() == {dig}
    receipts = inbox.list_historical_receipts()
    assert len(receipts) == 1
    assert receipts[0]["receipt_id"] == "rcpt-keep"
