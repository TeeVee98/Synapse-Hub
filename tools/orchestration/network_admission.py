# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Local Tier-1 verification, 24-hour lease, and live policy/revocation checks for quarantined cards."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from tools.orchestration.network_bundle import LessonCard, card_digest
from tools.orchestration.network_inbox import QuarantineInbox
from tools.orchestration.network_policy import FeedCursor, SharingPolicy, can_receive

LOCAL_LEASE_HOURS = 24


@dataclass(frozen=True)
class LocalLessonStatus:
    """Bounded local verification outcome for one quarantined network LessonCard."""

    lesson_digest: str
    local_verdict: str
    usable: bool
    reason: str = ""
    lease_expires_utc: str = ""
    domain: str = ""
    proof_ref: str = ""


def _parse_utc(value: str) -> datetime | None:
    raw = str(value or "").strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def admit_locally(
    card: LessonCard,
    proof_ref: str,
    cursor: FeedCursor,
    *,
    policy: SharingPolicy,
    inbox: QuarantineInbox,
    recipe_runner: Callable[[LessonCard], bool] | None,
    now_utc: str,
    library: Any = None,
) -> LocalLessonStatus:
    """Verify one quarantined card locally against a trusted recipe before bounded admission."""
    dig = card_digest(card)
    if not can_receive(policy):
        return LocalLessonStatus(dig, "unverified", False, "policy_receive_disabled", "", card.domain, proof_ref)
    if (
        cursor.audience != policy.mode
        or (policy.audience_repo_id and cursor.repository_id != policy.audience_repo_id)
        or cursor.domain != card.domain
        or isinstance(cursor.sequence, bool)
        or cursor.sequence < 1
        or not str(cursor.checkpoint_digest or "").strip()
    ):
        return LocalLessonStatus(dig, "unverified", False, "cursor_mismatch", "", card.domain, proof_ref)
    if dig in inbox.revoked_digests():
        return LocalLessonStatus(dig, "revoked", False, "digest_revoked", "", card.domain, proof_ref)
    rows = [r for r in inbox.list_quarantined(card.domain) if r.get("digest") == dig]
    if not rows:
        return LocalLessonStatus(dig, "unverified", False, "not_in_quarantine", "", card.domain, proof_ref)
    row_seq = rows[0].get("sequence", 0)
    if isinstance(row_seq, bool) or not isinstance(row_seq, int) or row_seq < 1 or cursor.sequence > row_seq:
        return LocalLessonStatus(dig, "unverified", False, "cursor_mismatch", "", card.domain, proof_ref)
    now_dt = _parse_utc(now_utc)
    man_exp = _parse_utc(str(rows[0].get("manifest_expires_utc", "")))
    if now_dt is None or man_exp is None or now_dt > man_exp:
        return LocalLessonStatus(dig, "unverified", False, "manifest_expired", "", card.domain, proof_ref)
    if recipe_runner is None:
        return LocalLessonStatus(dig, "unverified", False, "no_compatible_fixture", "", card.domain, proof_ref)
    try:
        passed = recipe_runner(card) is True
    except Exception:
        passed = False
    if not passed:
        return LocalLessonStatus(dig, "rejected", False, "local_fixture_failed", "", card.domain, proof_ref)
    lease_end = min(man_exp, now_dt + timedelta(hours=LOCAL_LEASE_HOURS))
    status = LocalLessonStatus(
        lesson_digest=dig,
        local_verdict="verified",
        usable=True,
        reason="locally_verified",
        lease_expires_utc=_format_utc(lease_end),
        domain=card.domain,
        proof_ref=proof_ref,
    )
    if library is not None:
        library.record_network_ref({
            "lesson_digest": dig,
            "domain": card.domain,
            "proof_ref": proof_ref,
            "lease_expires_utc": status.lease_expires_utc,
        })
    return status


def is_network_lesson_usable(
    status: LocalLessonStatus,
    *,
    policy: SharingPolicy,
    inbox: QuarantineInbox,
    now_utc: str,
    domain: str,
) -> bool:
    """Recheck policy, domain, revocation tombstone, quarantine presence, and 24h lease on every read."""
    if status.usable is not True or status.local_verdict != "verified":
        return False
    if not can_receive(policy):
        return False
    if status.domain != domain:
        return False
    if status.lesson_digest in inbox.revoked_digests():
        return False
    if not any(r.get("digest") == status.lesson_digest for r in inbox.list_quarantined(domain)):
        return False
    now_dt = _parse_utc(now_utc)
    lease_dt = _parse_utc(status.lease_expires_utc)
    if now_dt is None or lease_dt is None or now_dt > lease_dt:
        return False
    return True
