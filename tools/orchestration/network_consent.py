# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Offline public-disclosure preview, ContributionGrant binding, and external consent receipts."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from typing import AbstractSet

from tools.core.repair_memory import _SENSITIVE as _SENSITIVE_RE
from tools.orchestration.network_bundle import (
    LessonCard,
    canonical_card_bytes,
    card_digest,
    validate_no_protected_markers,
)
from tools.orchestration.network_policy import SharingPolicy, can_contribute

DEFAULT_GRANT_TTL_SECONDS = 600
_ATTR_MARKER_RE = re.compile(
    r"(?i)(?:CANARY_|CUSTOMER_DEMO_|\bsk-[a-z0-9_-]{3,}|\bgh[pousr]_[a-z0-9_-]{3,}|\bbearer\s+\S+)"
)


@dataclass(frozen=True)
class DisclosurePreview:
    """Offline exact disclosure preview shown before any remote contribution write."""

    digest: str
    canonical_json: str
    audience: str
    endpoint_id: str
    repository_full_name: str
    visibility: str
    account: str
    attribution: str
    branch: str
    pr_title: str
    pr_body: str
    planned_writes: tuple[str, ...]
    visibility_warning: str
    persistence_notice: str
    commit_message: str = ""


@dataclass(frozen=True)
class ContributionGrant:
    """Short-lived digest-bound grant authorizing one exact contribution submission."""

    digest: str
    audience: str
    endpoint_id: str
    project_ref: str
    subject_ref: str
    policy_epoch: int
    expires_utc: str
    visibility: str = ""
    planned_writes: tuple[str, ...] = ()
    account: str = ""
    attribution: str = ""


def _parse_utc(value: str) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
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


def build_disclosure_preview(
    card: LessonCard,
    policy: SharingPolicy,
    *,
    repository_full_name: str,
    visibility: str,
    account: str,
    attribution: str,
    branch: str,
) -> DisclosurePreview:
    """Build an offline disclosure preview checking metadata for protected markers."""
    for label, val in (
        ("repository_full_name", repository_full_name),
        ("visibility", visibility),
        ("account", account),
        ("attribution", attribution),
        ("branch", branch),
    ):
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"Preview field '{label}' must be non-empty")
        if label != "attribution":
            validate_no_protected_markers(val)
        elif _SENSITIVE_RE.search(val) or _ATTR_MARKER_RE.search(val):
            raise ValueError("Content contains protected marker or secret pattern")
    raw_bytes = canonical_card_bytes(card)
    dig = card_digest(card)
    canonical_json = raw_bytes.decode("utf-8")
    rel_path = f"knowledge/{card.domain}/{dig}.json"
    vis = visibility.strip().lower()
    vis_warn = (
        "Pushing to a public fork exposes this card and attribution immediately before review."
        if vis == "public"
        else "Submitting to a private organization branch remains restricted to authorized org members."
    )
    return DisclosurePreview(
        digest=dig,
        canonical_json=canonical_json,
        audience=policy.mode,
        endpoint_id=policy.audience_repo_id or repository_full_name.strip(),
        repository_full_name=repository_full_name.strip(),
        visibility=vis,
        account=account.strip(),
        attribution=attribution.strip(),
        branch=branch.strip(),
        pr_title=f"knowledge({card.domain}): add card {dig[:12]}",
        pr_body=f"Bounded schema-v{card.schema} lesson card ({dig}).",
        planned_writes=(rel_path,),
        visibility_warning=vis_warn,
        persistence_notice="Revocation removes future releases only; it cannot guarantee erasure of forks, clones, or prior downloads.",
        commit_message=f"knowledge({card.domain}): add card {dig[:12]}\n\nDigest: {dig}\nAttribution: {attribution.strip()}",
    )


def issue_contribution_grant(
    preview: DisclosurePreview,
    policy: SharingPolicy,
    *,
    project_ref: str,
    subject_ref: str,
    now_utc: str,
    interactive_confirmed: bool = False,
    ttl_seconds: int = DEFAULT_GRANT_TTL_SECONDS,
) -> ContributionGrant:
    """Issue a short-lived ContributionGrant only after interactive confirmation and policy check."""
    if not can_contribute(policy):
        raise PermissionError("Sharing policy forbids remote contribute operations (disabled or receive-only)")
    if interactive_confirmed is not True:
        raise PermissionError("Contribution grant requires explicit interactive confirmation")
    now_dt = _parse_utc(now_utc)
    if now_dt is None:
        raise ValueError(f"Invalid now_utc timestamp: {now_utc}")
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or not (1 <= ttl_seconds <= 3600):
        raise ValueError("ttl_seconds must be between 1 and 3600")
    expires = _format_utc(now_dt + timedelta(seconds=ttl_seconds))
    return ContributionGrant(
        digest=preview.digest,
        audience=preview.audience,
        endpoint_id=preview.endpoint_id,
        project_ref=project_ref.strip(),
        subject_ref=subject_ref.strip(),
        policy_epoch=policy.policy_epoch,
        expires_utc=expires,
        visibility=preview.visibility,
        planned_writes=preview.planned_writes,
        account=preview.account,
        attribution=preview.attribution,
    )


def authorize_card(
    card: LessonCard,
    grant: ContributionGrant,
    now_utc: str,
    *,
    used_digests: AbstractSet[str] | None = None,
    policy: SharingPolicy | None = None,
    current_account: str | None = None,
    current_visibility: str | None = None,
) -> bool:
    """Verify exact card digest, TTL expiry, replay defense, policy epoch, and destination identity."""
    now_dt = _parse_utc(now_utc)
    exp_dt = _parse_utc(grant.expires_utc)
    if now_dt is None or exp_dt is None or now_dt > exp_dt:
        return False
    dig = card_digest(card)
    if dig != grant.digest:
        return False
    if used_digests and dig in used_digests:
        return False
    if policy is not None:
        if not can_contribute(policy):
            return False
        if policy.policy_epoch != grant.policy_epoch or policy.mode != grant.audience:
            return False
        if policy.audience_repo_id and policy.audience_repo_id != grant.endpoint_id:
            return False
    if current_account is not None and grant.account and current_account != grant.account:
        return False
    if current_visibility is not None and grant.visibility and current_visibility.lower() != grant.visibility.lower():
        return False
    return True


def store_consent_receipt(
    grant: ContributionGrant,
    *,
    receipts_dir: Path,
    repo_root: Path,
) -> Path:
    """Persist a local consent receipt strictly outside the active project repository."""
    ext_dir = Path(receipts_dir).resolve()
    repo_abs = Path(repo_root).resolve()
    try:
        ext_dir.relative_to(repo_abs)
        raise ValueError("Consent receipts must be stored outside the active repository root")
    except ValueError as exc:
        if "outside the active repository" in str(exc):
            raise
    ext_dir.mkdir(parents=True, exist_ok=True)
    target = ext_dir / f"grant-{grant.digest[:16]}.json"
    raw = json.dumps(asdict(grant), sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    target.write_bytes(raw.encode("utf-8"))
    return target


@dataclass(frozen=True)
class GrantCheck:
    """Typed verification outcome binding a candidate LessonCard to an explicit contribution grant."""

    candidate_sha: str
    evidence_digest: str
    status: str
    authorized: bool
    card_digest: str = ""
    destination: str = ""
    reason: str = ""


def verify_contribution_grant(
    card: LessonCard,
    grant: ContributionGrant | None,
    *,
    policy: SharingPolicy,
    now_utc: str,
    candidate_sha: str = "",
    evidence_digest: str = "",
    expected_destination: str = "",
    current_account: str | None = None,
    current_visibility: str | None = None,
    used_digests: AbstractSet[str] | None = None,
    revoked_digests: AbstractSet[str] | None = None,
    expected_path: str | None = None,
) -> GrantCheck:
    """Verify exact redacted card, destination, expiry, revocation, and policy before any send."""
    dig = card_digest(card)
    dest = expected_destination or (grant.endpoint_id if grant is not None else "")
    if grant is None:
        return GrantCheck(candidate_sha, evidence_digest, "local_preview_only", False, dig, dest, "no_explicit_grant")
    if not can_contribute(policy):
        return GrantCheck(candidate_sha, evidence_digest, "policy_denied", False, dig, dest, "policy_contribute_disabled")
    if revoked_digests and dig in revoked_digests:
        return GrantCheck(candidate_sha, evidence_digest, "revoked", False, dig, dest, "digest_revoked")
    if used_digests and dig in used_digests:
        return GrantCheck(candidate_sha, evidence_digest, "replayed", False, dig, dest, "digest_already_used")
    if dig != grant.digest:
        return GrantCheck(candidate_sha, evidence_digest, "digest_mismatch", False, dig, dest, "card_mutated_from_grant")
    now_dt = _parse_utc(now_utc)
    exp_dt = _parse_utc(grant.expires_utc)
    if now_dt is None or exp_dt is None or now_dt > exp_dt:
        return GrantCheck(candidate_sha, evidence_digest, "expired", False, dig, dest, "grant_expired")
    if expected_destination and grant.endpoint_id and expected_destination != grant.endpoint_id:
        return GrantCheck(candidate_sha, evidence_digest, "destination_mismatch", False, dig, dest, "destination_mismatch")
    if expected_path and grant.planned_writes and expected_path not in grant.planned_writes:
        return GrantCheck(candidate_sha, evidence_digest, "planned_write_mismatch", False, dig, dest, "path_outside_planned_writes")
    if not authorize_card(
        card,
        grant,
        now_utc,
        used_digests=used_digests,
        policy=policy,
        current_account=current_account,
        current_visibility=current_visibility,
    ):
        return GrantCheck(candidate_sha, evidence_digest, "policy_denied", False, dig, dest, "grant_authorization_failed")
    return GrantCheck(candidate_sha, evidence_digest, "authorized", True, dig, dest, "authorized")
