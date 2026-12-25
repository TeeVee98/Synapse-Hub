# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Card-only PR moderation validator and safe GitHub Actions annotation emitter."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import AbstractSet, Any, Mapping, Sequence

from tools.orchestration.network_bundle import card_digest, parse_card_json_bytes
from tools.core.gates.base import GateFindingDTO
from tools.report.github_pr_annotator import format_workflow_command

_CARD_PATH_RE = re.compile(r"^knowledge/([a-z_]+)/([0-9a-f]{64})\.json$")


@dataclass(frozen=True)
class ModerationRecord:
    """Immutable moderation verdict bound to PR head SHA and card digest."""

    head_sha: str
    card_digest: str
    decision: str
    proof_ref: str
    reason_codes: tuple[str, ...] = ()


def validate_card_pr(
    *,
    changed_files: Sequence[tuple[str, str]],
    card_bytes: bytes,
    head_sha: str,
    expected_head_sha: str,
    author: str,
    reviewers: Sequence[str],
    fixture_passed: bool,
    negative_control_failed: bool,
) -> ModerationRecord:
    """Validate a single added LessonCard PR as untrusted data without executing PR code."""
    reasons: list[str] = []
    if not head_sha or head_sha != expected_head_sha:
        reasons.append("stale_head_sha")
    if len(changed_files) != 1:
        reasons.append("single_new_file_required")

    parsed_digest = ""
    path_domain = ""
    path_digest = ""
    if len(changed_files) == 1:
        raw_path, change_kind = changed_files[0]
        posix = str(raw_path).replace("\\", "/")
        match = _CARD_PATH_RE.fullmatch(posix)
        if change_kind != "added" or match is None:
            reasons.append("forbidden_diff_path")
        else:
            path_domain, path_digest = match.group(1), match.group(2)

    try:
        card = parse_card_json_bytes(card_bytes)
        parsed_digest = card_digest(card)
        if path_domain and card.domain != path_domain:
            reasons.append("domain_path_mismatch")
        if path_digest and parsed_digest != path_digest:
            reasons.append("digest_path_mismatch")
    except ValueError:
        reasons.append("invalid_card_payload")

    author_clean = author.strip() if isinstance(author, str) else ""
    if not author_clean:
        reasons.append("missing_author")
    independent = [
        r for r in reviewers
        if isinstance(r, str) and r.strip() and r.strip().casefold() != author_clean.casefold()
    ]
    if not independent:
        reasons.append("independent_review_required")
    if fixture_passed is not True:
        reasons.append("fixture_reproduction_failed")
    if negative_control_failed is not True:
        reasons.append("negative_control_required")

    dedup = tuple(dict.fromkeys(reasons))
    decision = "approved" if not dedup else "rejected"
    proof_seed = f"{head_sha}:{parsed_digest}:{decision}:{','.join(dedup)}"
    proof_ref = "proof-" + hashlib.sha256(proof_seed.encode("utf-8")).hexdigest()[:16]
    return ModerationRecord(
        head_sha=head_sha,
        card_digest=parsed_digest,
        decision=decision,
        proof_ref=proof_ref,
        reason_codes=dedup,
    )


def format_moderation_annotations(record: ModerationRecord) -> str:
    """Emit safe GitHub workflow commands using fixed reason codes only (zero raw echoes)."""
    if record.decision == "approved":
        finding = GateFindingDTO(
            gate_key="knowledge_moderation",
            rule_id="knowledge-card-approved",
            message=f"Approved card {record.card_digest[:12]} ({record.proof_ref})",
            file_path="knowledge",
            line=1,
            level="note",
        )
        return format_workflow_command(finding)
    lines: list[str] = []
    for code in record.reason_codes:
        finding = GateFindingDTO(
            gate_key="knowledge_moderation",
            rule_id=code,
            message=f"Card moderation rejected: {code} ({record.proof_ref})",
            file_path="knowledge",
            line=1,
            level="error",
        )
        lines.append(format_workflow_command(finding))
    return "\n".join(lines)


@dataclass(frozen=True)
class ModeratedBatch:
    """Summary of moderated card submissions or a rehearsed staged release batch."""

    candidate_sha: str
    evidence_digest: str
    status: str
    accepted: int
    rejected: int = 0
    quarantined_digests: tuple[str, ...] = ()
    accepted_digests: tuple[str, ...] = ()
    reason_codes: tuple[str, ...] = ()


def review_moderation_batch(
    submissions: Sequence[Mapping[str, Any]],
    *,
    candidate_sha: str,
    evidence_digest: str,
    existing_digests: AbstractSet[str] | None = None,
) -> ModeratedBatch:
    """Moderate a batch of candidate PR submissions enforcing uniqueness and independent review."""
    seen: set[str] = {str(d).strip().lower() for d in (existing_digests or ()) if str(d).strip()}
    accepted_digests: list[str] = []
    quarantined_digests: list[str] = []
    reasons: list[str] = []
    for sub in submissions:
        record = validate_card_pr(
            changed_files=sub.get("changed_files") or (),
            card_bytes=bytes(sub.get("card_bytes") or b""),
            head_sha=str(sub.get("head_sha") or ""),
            expected_head_sha=str(sub.get("expected_head_sha") or ""),
            author=str(sub.get("author") or ""),
            reviewers=sub.get("reviewers") or (),
            fixture_passed=sub.get("fixture_passed") is True,
            negative_control_failed=sub.get("negative_control_failed") is True,
        )
        dig = record.card_digest.lower()
        if record.decision != "approved":
            quarantined_digests.append(dig or "invalid")
            reasons.extend(record.reason_codes)
            continue
        if dig in seen:
            quarantined_digests.append(dig)
            reasons.append("duplicate_submission")
            continue
        seen.add(dig)
        accepted_digests.append(dig)

    acc_count = len(accepted_digests)
    rej_count = len(quarantined_digests)
    if acc_count == 0 and rej_count == 0:
        status = "empty"
    elif rej_count == 0:
        status = "accepted"
    elif acc_count == 0:
        status = "quarantined"
    else:
        status = "partial"
    return ModeratedBatch(
        candidate_sha=str(candidate_sha),
        evidence_digest=str(evidence_digest),
        status=status,
        accepted=acc_count,
        rejected=rej_count,
        quarantined_digests=tuple(quarantined_digests),
        accepted_digests=tuple(accepted_digests),
        reason_codes=tuple(dict.fromkeys(reasons)),
    )
