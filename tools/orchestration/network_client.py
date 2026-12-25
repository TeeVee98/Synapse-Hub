# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Contribution PR submission/reconciliation, withdrawal requests, and signed release pulls."""
from __future__ import annotations

import base64
from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
from typing import AbstractSet, Any, Mapping, Sequence

from tools.orchestration.network_bundle import LessonCard, canonical_card_bytes, card_digest
from tools.orchestration.network_consent import (
    ContributionGrant,
    GrantCheck,
    authorize_card,
    verify_contribution_grant,
)
from tools.orchestration.network_github import GitHubProvider
from tools.orchestration.network_inbox import QuarantineBatch, QuarantineInbox
from tools.orchestration.network_policy import FeedCursor, SharingPolicy, can_contribute, can_receive
from tools.orchestration.network_trust import verify_signed_manifest


@dataclass(frozen=True)
class DeliveryStatus:
    """Reconciled status of one approved contribution PR submission."""

    request_id: str
    state: str
    pr_number: int
    head_sha: str
    branch: str = ""
    card_digest: str = ""
    reconciled: bool = False


@dataclass(frozen=True)
class WithdrawalReceipt:
    """Separate tracking for withdrawal requests and recall sequences (never claims erasure)."""

    card_digest: str
    sequence: int
    state: str
    pr_number: int = 0
    reason: str = ""


def _write_receipt(path: Path, data: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(dict(data), sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode("utf-8"))


def _find_matching_pr(provider: GitHubProvider, branch: str) -> dict[str, Any] | None:
    url = f"https://api.github.com/repos/{provider.expected_owner}/{provider.expected_repo}/pulls?state=all"
    raw = provider.request_bytes(url, send_auth=True)
    items = json.loads(raw.decode("utf-8"))
    if not isinstance(items, list):
        return None
    for pr in items:
        if isinstance(pr, Mapping) and (pr.get("head") or {}).get("ref") == branch:
            return dict(pr)
    return None


def _push_card_to_fork_branch(
    provider: GitHubProvider,
    card: LessonCard,
    *,
    dig: str,
    rel_path: str,
    branch: str,
) -> str:
    """Create fork, branch from main, and commit canonical card blob via GitHub REST."""
    fork_url = f"https://api.github.com/repos/{provider.expected_owner}/{provider.expected_repo}/forks"
    fork_raw = provider.request_bytes(fork_url, method="POST", body=b"{}", send_auth=True)
    fork_data = json.loads(fork_raw.decode("utf-8")) if fork_raw else {}
    fork_owner = str(((fork_data.get("owner") or {}).get("login")) or "") if isinstance(fork_data, dict) else ""
    target_owner = fork_owner or provider.expected_owner
    pr_head = f"{fork_owner}:{branch}" if fork_owner and fork_owner != provider.expected_owner else branch

    ref_url = f"https://api.github.com/repos/{target_owner}/{provider.expected_repo}/git/ref/heads/main"
    ref_raw = provider.request_bytes(ref_url, send_auth=True)
    ref_data = json.loads(ref_raw.decode("utf-8")) if ref_raw else {}
    base_sha = str(((ref_data.get("object") or {}).get("sha")) or "") if isinstance(ref_data, dict) else ""

    create_ref_url = f"https://api.github.com/repos/{target_owner}/{provider.expected_repo}/git/refs"
    provider.request_bytes(
        create_ref_url,
        method="POST",
        body=json.dumps({"ref": f"refs/heads/{branch}", "sha": base_sha}).encode("utf-8"),
        send_auth=True,
    )
    content_b64 = base64.b64encode(canonical_card_bytes(card)).decode("ascii")
    put_url = f"https://api.github.com/repos/{target_owner}/{provider.expected_repo}/contents/{rel_path}"
    provider.request_bytes(
        put_url,
        method="PUT",
        body=json.dumps({
            "message": f"knowledge({card.domain}): add card {dig[:12]}",
            "content": content_b64,
            "branch": branch,
        }).encode("utf-8"),
        send_auth=True,
    )
    return pr_head


def submit_approved_contribution(
    card: LessonCard,
    grant: ContributionGrant,
    *,
    policy: SharingPolicy,
    provider: GitHubProvider,
    receipt_dir: Path,
    now_utc: str,
    branch: str,
    used_digests: AbstractSet[str] | None = None,
) -> DeliveryStatus:
    """Submit exactly one approved LessonCard PR with durable receipt and timeout reconciliation."""
    if not can_contribute(policy):
        raise PermissionError("Sharing policy forbids contribute operations")
    binding = provider.resolve_binding()
    auth_account = provider.resolve_authenticated_account()
    dig = card_digest(card)
    expected_path = f"knowledge/{card.domain}/{dig}.json"
    if not authorize_card(
        card,
        grant,
        now_utc,
        used_digests=used_digests,
        policy=policy,
        current_account=auth_account or binding.account,
        current_visibility=binding.visibility,
    ):
        raise PermissionError("Contribution grant expired, replayed, mismatched, or unauthorized")
    if grant.endpoint_id and grant.endpoint_id != binding.repository_id:
        raise PermissionError("Grant endpoint_id does not match resolved repository_id")
    if grant.planned_writes and expected_path not in grant.planned_writes:
        raise PermissionError("Card path is outside grant planned_writes")
    req_seed = f"{binding.repository_id}:{binding.account}:{dig}:{branch}"
    request_id = "sub-" + hashlib.sha256(req_seed.encode("utf-8")).hexdigest()[:16]
    rcpt_path = Path(receipt_dir) / f"submit-{request_id}.json"

    # Durable local receipt persisted BEFORE any remote write
    _write_receipt(rcpt_path, {"request_id": request_id, "state": "pending", "card_digest": dig, "branch": branch})

    existing = _find_matching_pr(provider, branch)
    if existing is not None:
        pr_state = str(existing.get("state", "open"))
        status = DeliveryStatus(
            request_id=request_id,
            state=pr_state,
            pr_number=int(existing.get("number", 0)),
            head_sha=str((existing.get("head") or {}).get("sha", "")),
            branch=branch,
            card_digest=dig,
            reconciled=(pr_state.lower() != "closed"),
        )
        _write_receipt(rcpt_path, asdict(status))
        return status

    url = f"https://api.github.com/repos/{provider.expected_owner}/{provider.expected_repo}/pulls"
    try:
        pr_head = _push_card_to_fork_branch(provider, card, dig=dig, rel_path=expected_path, branch=branch)
        payload = {
            "title": f"knowledge({card.domain}): add card {dig[:12]}",
            "head": pr_head,
            "base": "main",
            "body": f"Bounded schema-v{card.schema} lesson card ({dig}).",
        }
        raw = provider.request_bytes(url, method="POST", body=json.dumps(payload).encode("utf-8"), send_auth=True)
        pr = json.loads(raw.decode("utf-8"))
        status = DeliveryStatus(
            request_id=request_id,
            state=str(pr.get("state", "open")),
            pr_number=int(pr.get("number", 0)),
            head_sha=str((pr.get("head") or {}).get("sha", "")),
            branch=branch,
            card_digest=dig,
            reconciled=False,
        )
    except (TimeoutError, OSError):
        reconciled_pr = _find_matching_pr(provider, branch)
        if reconciled_pr is None:
            _write_receipt(rcpt_path, {"request_id": request_id, "state": "uncertain_timeout", "card_digest": dig, "branch": branch})
            raise
        pr_state = str(reconciled_pr.get("state", "open"))
        status = DeliveryStatus(
            request_id=request_id,
            state=pr_state,
            pr_number=int(reconciled_pr.get("number", 0)),
            head_sha=str((reconciled_pr.get("head") or {}).get("sha", "")),
            branch=branch,
            card_digest=dig,
            reconciled=(pr_state.lower() != "closed"),
        )
    _write_receipt(rcpt_path, asdict(status))
    return status


def request_withdrawal(
    card_digest_hex: str,
    *,
    policy: SharingPolicy,
    owner_authorized: bool,
    sequence: int,
    pr_number: int = 0,
    remote_pr_state: str = "",
) -> WithdrawalReceipt:
    """Handle withdrawal requests separately from effective signed recall (never claims erasure)."""
    dig = str(card_digest_hex or "").strip().lower()
    if len(dig) != 64 or any(c not in "0123456789abcdef" for c in dig):
        raise ValueError("Invalid SHA-256 card digest for withdrawal")
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
        raise ValueError("Withdrawal sequence must be a positive integer")
    if policy.mode == "private" or policy.managed_disabled:
        return WithdrawalReceipt(
            card_digest=dig,
            sequence=sequence,
            state="offline_instructions",
            pr_number=int(pr_number),
            reason="Private mode active; contact maintainer privately for manual recall instructions.",
        )
    if owner_authorized is not True:
        raise PermissionError("Withdrawal requires explicit owner authorization")
    state_low = remote_pr_state.strip().lower()
    if state_low == "merged":
        return WithdrawalReceipt(
            card_digest=dig,
            sequence=sequence,
            state="merged_recall_required",
            pr_number=int(pr_number),
            reason="PR already merged; maintainer must publish a higher signed revocation sequence (cannot erase prior copies).",
        )
    if state_low in ("open", "closed"):
        return WithdrawalReceipt(
            card_digest=dig,
            sequence=sequence,
            state="closed",
            pr_number=int(pr_number),
            reason="Unmerged PR closed or already closed; prior public fork commits cannot be guaranteed erased.",
        )
    return WithdrawalReceipt(
        card_digest=dig,
        sequence=sequence,
        state="requested",
        pr_number=int(pr_number),
        reason="Withdrawal request recorded; await maintainer review and signed recall release.",
    )


def pull_signed_release(
    *,
    manifest_bytes: bytes,
    signature_b64: str,
    revoked_bytes: bytes,
    domain_assets: Mapping[str, bytes],
    subscribed_domains: Sequence[str],
    pinned_keys: Mapping[str, str],
    cursor: FeedCursor,
    inbox: QuarantineInbox,
    now_utc: str,
    node_bin: str | None = None,
) -> QuarantineBatch:
    """Verify signed manifest and cumulative revocations BEFORE decoding subscribed domain packs."""
    verified = verify_signed_manifest(
        manifest_bytes,
        signature_b64,
        pinned_keys=pinned_keys,
        expected_repo_id=cursor.repository_id,
        expected_audience=cursor.audience,
        min_sequence=cursor.sequence,
        now_utc=now_utc,
        revoked_bytes=revoked_bytes,
        node_bin=node_bin,
    )
    if verified.sequence == cursor.sequence and cursor.checkpoint_digest and verified.digest != cursor.checkpoint_digest:
        raise ValueError("Conflicting signed manifest digest for existing cursor sequence")
    revoked_list = json.loads(revoked_bytes.decode("utf-8"))
    if not isinstance(revoked_list, list):
        raise ValueError("Invalid revoked.json payload: expected JSON array")
    # Apply verified revocations FIRST even if pack downloads fail
    revoked_added = inbox.apply_revocations(revoked_list)

    asset_index = {str(a.get("name", "")): a for a in verified.assets}
    accepted_total = 0
    rejected_total = 0
    all_packs_ok = True
    for dom in sorted(set(subscribed_domains)):
        asset_name = f"{dom}.json"
        meta = asset_index.get(asset_name)
        pack_bytes = domain_assets.get(asset_name)
        if meta is None or pack_bytes is None:
            rejected_total += 1
            all_packs_ok = False
            continue
        acc, rej = inbox.stage_pack(
            dom,
            pack_bytes,
            expected_sha256=str(meta.get("sha256", "")),
            sequence=verified.sequence,
            expires_utc=verified.expires_utc,
        )
        accepted_total += acc
        rejected_total += rej

    if all_packs_ok:
        for dom in sorted(set(subscribed_domains) | {cursor.domain}):
            inbox.save_cursor(
                FeedCursor(
                    audience=verified.audience,
                    repository_id=verified.repository_id,
                    domain=dom,
                    sequence=verified.sequence,
                    checkpoint_digest=verified.digest,
                )
            )
        c_digest = verified.digest
    else:
        c_digest = cursor.checkpoint_digest

    return QuarantineBatch(
        audience=verified.audience,
        accepted=accepted_total,
        rejected=rejected_total,
        sequence=verified.sequence,
        revoked_applied=revoked_added,
        cursor_digest=c_digest,
    )


def guarded_submit_contribution(
    card: LessonCard,
    grant: ContributionGrant | None,
    *,
    policy: SharingPolicy,
    provider: GitHubProvider,
    receipt_dir: Path,
    now_utc: str,
    branch: str,
    candidate_sha: str = "",
    evidence_digest: str = "",
    expected_destination: str = "",
    current_account: str | None = None,
    current_visibility: str | None = None,
    used_digests: AbstractSet[str] | None = None,
    revoked_digests: AbstractSet[str] | None = None,
) -> tuple[GrantCheck, DeliveryStatus | None]:
    """Validate grant completely before touching provider so denied sends emit zero bytes."""
    expected_path = f"knowledge/{card.domain}/{card_digest(card)}.json"
    check = verify_contribution_grant(
        card,
        grant,
        policy=policy,
        now_utc=now_utc,
        candidate_sha=candidate_sha,
        evidence_digest=evidence_digest,
        expected_destination=expected_destination,
        current_account=current_account,
        current_visibility=current_visibility,
        used_digests=used_digests,
        revoked_digests=revoked_digests,
        expected_path=expected_path,
    )
    if not check.authorized or grant is None:
        return check, None
    status = submit_approved_contribution(
        card,
        grant,
        policy=policy,
        provider=provider,
        receipt_dir=receipt_dir,
        now_utc=now_utc,
        branch=branch,
        used_digests=used_digests,
    )
    return check, status


_SENSITIVE_META_KEYS: frozenset[str] = frozenset({
    "token", "api_token", "api_key", "password", "secret", "pat",
    "authorization", "raw_payload", "cookie",
})


@dataclass(frozen=True)
class NetworkScope:
    """Sanitized project-scoped network status projection safe for UI display."""

    candidate_sha: str
    evidence_digest: str
    status: str
    opt_in: bool
    receive_enabled: bool = False
    contribute_enabled: bool = False
    disabled: bool = False
    reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


def _scrub_network_metadata(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {}
    clean: dict[str, Any] = {}
    for key, val in raw.items():
        key_str = str(key)
        if key_str.strip().lower() in _SENSITIVE_META_KEYS:
            continue
        if isinstance(val, Mapping):
            clean[key_str] = _scrub_network_metadata(val)
        else:
            clean[key_str] = val
    return clean


def project_network_status(
    *,
    candidate_sha: str,
    evidence_digest: str,
    policy: SharingPolicy,
    trial_verdict: str = "HOLD",
    disabled: bool = False,
    metadata: Mapping[str, Any] | None = None,
) -> NetworkScope:
    """Project safe non-sensitive network state gating opt-in on trial ALLOW and active policy."""
    clean_meta = _scrub_network_metadata(metadata)
    if disabled or policy.managed_disabled:
        return NetworkScope(
            candidate_sha=str(candidate_sha),
            evidence_digest=str(evidence_digest),
            status="disabled",
            opt_in=False,
            receive_enabled=False,
            contribute_enabled=False,
            disabled=True,
            reason="network_disabled",
            metadata=clean_meta,
        )
    if str(trial_verdict or "HOLD").strip().upper() != "ALLOW":
        return NetworkScope(
            candidate_sha=str(candidate_sha),
            evidence_digest=str(evidence_digest),
            status="hold_offline_only",
            opt_in=False,
            receive_enabled=False,
            contribute_enabled=False,
            disabled=False,
            reason="trial_hold_offline_only",
            metadata=clean_meta,
        )
    recv = can_receive(policy)
    contrib = can_contribute(policy)
    opt_in = recv or contrib
    return NetworkScope(
        candidate_sha=str(candidate_sha),
        evidence_digest=str(evidence_digest),
        status="ready" if opt_in else "disabled",
        opt_in=opt_in,
        receive_enabled=recv,
        contribute_enabled=contrib,
        disabled=not opt_in,
        reason="projected" if opt_in else "network_disabled",
        metadata=clean_meta,
    )
