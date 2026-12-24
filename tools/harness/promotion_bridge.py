# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""HMAC-signed draft-only harness promotion bundle builder and verifier."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
from typing import Mapping

from tools.harness.surface import SurfaceViolationError, _CORE_LOCKED_FILES, _normalize_rel_path
from tools.heal import heal_pr_automator

MIN_HMAC_KEY_BYTES = 16
_HOOK_EXACT_NAMES: frozenset[str] = frozenset({"hooks.json", ".codex/hooks.json"})


@dataclass(frozen=True)
class PromotionDraft:
    """Immutable HMAC-bound draft PR promotion bundle (never auto-merged)."""

    draft_id: str
    candidate_digest: str
    policy_hash: str
    receipt_hmac: str
    changed_files: tuple[str, ...] = ()
    contains_executable_plugin_or_hook: bool = False
    source_sha: str = ""
    solo_receipt_digest: str = ""
    pr_title: str = ""
    pr_body: str = ""
    draft_only: bool = True


def is_plugin_or_hook_path(path: str) -> bool:
    """Return True when a normalized relative path targets an auto-enabled plugin or hook."""
    posix = _normalize_rel_path(path).lower()
    if posix in _HOOK_EXACT_NAMES or posix.endswith("/hooks.json"):
        return True
    if posix.startswith("plugins/") and posix.endswith((".ts", ".js", ".mjs", ".py", ".sh")):
        return True
    return posix.endswith(".plugin.ts") or posix.endswith(".plugin.js")


def is_ci_workflow_path(path: str) -> bool:
    """Return True when a normalized relative path modifies CI workflow definitions."""
    posix = _normalize_rel_path(path).lower()
    return posix.startswith(".github/workflows/")


def compute_candidate_digest(diff_tree: Mapping[str, str]) -> str:
    """Compute a canonical SHA-256 digest over a candidate diff mapping."""
    normalized = {_normalize_rel_path(k): str(v) for k, v in sorted(diff_tree.items())}
    raw = json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _signing_payload(
    draft_id: str,
    candidate_digest: str,
    policy_hash: str,
    changed_files: tuple[str, ...],
    contains_exec: bool,
    source_sha: str,
    solo_receipt_digest: str,
    draft_only: bool,
) -> bytes:
    payload = {
        "draft_id": draft_id,
        "candidate_digest": candidate_digest,
        "policy_hash": policy_hash,
        "changed_files": list(changed_files),
        "contains_executable_plugin_or_hook": contains_exec,
        "source_sha": source_sha,
        "solo_receipt_digest": solo_receipt_digest,
        "draft_only": draft_only,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def sign_promotion_draft(
    *,
    draft_id: str,
    candidate_digest: str,
    policy_hash: str,
    changed_files: tuple[str, ...],
    contains_executable_plugin_or_hook: bool,
    source_sha: str,
    solo_receipt_digest: str,
    draft_only: bool,
    hmac_key: bytes,
) -> str:
    """Compute HMAC-SHA256 signature binding candidate, policy, and receipt fields."""
    if not isinstance(hmac_key, (bytes, bytearray)) or len(hmac_key) < MIN_HMAC_KEY_BYTES:
        raise ValueError(f"hmac_key must contain at least {MIN_HMAC_KEY_BYTES} bytes")
    body = _signing_payload(
        draft_id,
        candidate_digest,
        policy_hash,
        changed_files,
        contains_executable_plugin_or_hook,
        source_sha,
        solo_receipt_digest,
        draft_only,
    )
    return hmac.new(bytes(hmac_key), body, hashlib.sha256).hexdigest()


def _validate_target_paths(diff_tree: Mapping[str, str]) -> tuple[str, ...]:
    if not diff_tree:
        raise ValueError("diff_tree must not be empty")
    changed: list[str] = []
    for raw_path in sorted(diff_tree):
        norm = _normalize_rel_path(raw_path)
        if is_ci_workflow_path(norm):
            raise ValueError(f"Promotion draft cannot modify CI workflow: {norm}")
        if norm in _CORE_LOCKED_FILES or norm == "AGENTS.md":
            raise ValueError(f"Promotion draft cannot modify immutable core path: {norm}")
        if is_plugin_or_hook_path(norm):
            raise ValueError(f"Promotion draft cannot enable executable plugin or hook: {norm}")
        changed.append(norm)
    return tuple(changed)


def _format_draft_pr(changed_files: tuple[str, ...], candidate_digest: str, policy_hash: str, solo_digest: str) -> tuple[str, str]:
    conf = heal_pr_automator.calculate_healing_confidence(1.0, 1.0, 1.0)
    primary = changed_files[0]
    title = f"chore(harness): DRAFT ONLY promote {primary} [{candidate_digest[:12]}]"
    lines = [
        "### DRAFT ONLY — Human Release-Owner Approval Required",
        "",
        f"- **Candidate Digest:** `{candidate_digest}`",
        f"- **Policy Hash:** `{policy_hash}`",
        f"- **Solo Receipt Digest:** `{solo_digest}`",
        f"- **Format Baseline Score:** `{conf['confidence_percentage']}%` (draft metadata only; never auto-merges)",
        "",
        "#### Changed Files",
        *[f"- `{path}`" for path in changed_files],
    ]
    return title, "\n".join(lines)


def create_promotion_draft(
    diff_tree: Mapping[str, str],
    *,
    policy_hash: str,
    source_sha: str,
    current_source_sha: str,
    solo_receipt_digest: str,
    hmac_key: bytes,
    target_branch: str = "draft/harness-evolve",
) -> PromotionDraft:
    """Create a deterministic, idempotent, HMAC-signed draft-only promotion bundle."""
    if not isinstance(hmac_key, (bytes, bytearray)) or len(hmac_key) < MIN_HMAC_KEY_BYTES:
        raise ValueError(f"hmac_key must contain at least {MIN_HMAC_KEY_BYTES} bytes")
    if not isinstance(policy_hash, str) or not policy_hash.strip():
        raise ValueError("policy_hash must be a non-empty string")
    if target_branch.strip().lower() in ("main", "refs/heads/main"):
        raise ValueError("Promotion drafts cannot target main directly")
    if not source_sha or source_sha != current_source_sha:
        raise ValueError("Refusing stale source_sha that does not match current_source_sha")
    changed_files = _validate_target_paths(diff_tree)
    cand_digest = compute_candidate_digest(diff_tree)
    draft_seed = f"{cand_digest}:{policy_hash.strip()}:{source_sha}:{solo_receipt_digest.strip()}"
    draft_id = "promo-" + hashlib.sha256(draft_seed.encode("utf-8")).hexdigest()[:16]
    sig = sign_promotion_draft(
        draft_id=draft_id,
        candidate_digest=cand_digest,
        policy_hash=policy_hash.strip(),
        changed_files=changed_files,
        contains_executable_plugin_or_hook=False,
        source_sha=source_sha,
        solo_receipt_digest=solo_receipt_digest.strip(),
        draft_only=True,
        hmac_key=hmac_key,
    )
    pr_title, pr_body = _format_draft_pr(changed_files, cand_digest, policy_hash.strip(), solo_receipt_digest.strip())
    return PromotionDraft(
        draft_id=draft_id,
        candidate_digest=cand_digest,
        policy_hash=policy_hash.strip(),
        receipt_hmac=sig,
        changed_files=changed_files,
        contains_executable_plugin_or_hook=False,
        source_sha=source_sha,
        solo_receipt_digest=solo_receipt_digest.strip(),
        pr_title=pr_title,
        pr_body=pr_body,
        draft_only=True,
    )


def verify_promotion_draft(
    draft: PromotionDraft,
    *,
    hmac_key: bytes,
    expected_candidate_digest: str | None = None,
    expected_policy_hash: str | None = None,
) -> tuple[bool, tuple[str, ...]]:
    """Verify HMAC integrity, candidate/policy binding, draft-only flag, and path exclusions."""
    reasons: list[str] = []
    if not isinstance(hmac_key, (bytes, bytearray)) or len(hmac_key) < MIN_HMAC_KEY_BYTES:
        reasons.append("invalid_hmac_key")
    else:
        expected_sig = sign_promotion_draft(
            draft_id=draft.draft_id,
            candidate_digest=draft.candidate_digest,
            policy_hash=draft.policy_hash,
            changed_files=draft.changed_files,
            contains_executable_plugin_or_hook=draft.contains_executable_plugin_or_hook,
            source_sha=draft.source_sha,
            solo_receipt_digest=draft.solo_receipt_digest,
            draft_only=draft.draft_only,
            hmac_key=hmac_key,
        )
        if not hmac.compare_digest(draft.receipt_hmac, expected_sig):
            reasons.append("hmac_mismatch")
    if expected_candidate_digest and draft.candidate_digest != expected_candidate_digest:
        reasons.append("candidate_digest_mismatch")
    if expected_policy_hash and draft.policy_hash != expected_policy_hash:
        reasons.append("policy_hash_mismatch")
    if draft.draft_only is not True:
        reasons.append("not_draft_only")
    if not isinstance(draft.contains_executable_plugin_or_hook, bool) or draft.contains_executable_plugin_or_hook:
        reasons.append("executable_plugin_or_hook")
    for raw_path in draft.changed_files:
        try:
            norm = _normalize_rel_path(raw_path)
        except SurfaceViolationError:
            reasons.append("invalid_path_traversal")
            continue
        if is_plugin_or_hook_path(norm):
            reasons.append("executable_plugin_or_hook")
        elif is_ci_workflow_path(norm):
            reasons.append("ci_workflow_forbidden")
        elif norm in _CORE_LOCKED_FILES or norm.lower() == "agents.md":
            reasons.append("immutable_core_forbidden")
    dedup = tuple(dict.fromkeys(reasons))
    return (not dedup), dedup
