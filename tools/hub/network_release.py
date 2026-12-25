# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Deterministic signed GitHub knowledge snapshot builder with cumulative revocation checks."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import AbstractSet, Mapping, Sequence

from tools.hub.network_moderation import ModeratedBatch
from tools.orchestration.network_bundle import canonical_card_bytes, card_digest, parse_card_json_bytes
from tools.orchestration.network_trust import (
    canonical_manifest_bytes,
    sign_bytes_with_node,
    verify_signed_manifest,
)

_TAG_RE = re.compile(r"^knowledge-\d{8}\.\d+$")


@dataclass(frozen=True)
class KnowledgeRelease:
    """Immutable staged snapshot containing manifest, Ed25519 signature, revocations, and domain packs."""

    repository_id: str
    tag: str
    sequence: int
    manifest_digest: str
    audience: str = "community"
    manifest_bytes: bytes = b""
    signature_b64: str = ""
    revoked_bytes: bytes = b"[]"
    revoked_digests: tuple[str, ...] = ()
    assets: dict[str, bytes] | None = None
    draft: bool = True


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


def append_revocation(existing_revoked: Sequence[str], card_digest_hex: str) -> tuple[str, ...]:
    """Append a revoked card digest cumulatively without losing prior revocations."""
    dig = str(card_digest_hex or "").strip().lower()
    if len(dig) != 64 or any(c not in "0123456789abcdef" for c in dig):
        raise ValueError("Invalid SHA-256 card digest for revocation")
    return tuple(sorted(set(str(x).strip().lower() for x in existing_revoked if str(x).strip()) | {dig}))


def build_knowledge_release(
    cards_dir: Path,
    revoked_digests: Sequence[str],
    *,
    repository_id: str,
    audience: str,
    tag: str,
    sequence: int,
    source_commit: str,
    key_id: str,
    expires_utc: str,
    now_utc: str,
    previous_sequence: int = 0,
    existing_tags: AbstractSet[str] | None = None,
    private_key_pem: str = "",
    node_bin: str | None = None,
) -> KnowledgeRelease:
    """Build and sign a deterministic draft snapshot filtering out cumulatively revoked cards."""
    if not _TAG_RE.fullmatch(str(tag)):
        raise ValueError(f"Invalid knowledge release tag format: {tag}")
    if existing_tags and tag in existing_tags:
        raise ValueError(f"Refusing duplicate release tag: {tag}")
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence <= int(previous_sequence):
        raise ValueError(f"Release sequence must strictly increase ({sequence} <= {previous_sequence})")
    now_dt = _parse_utc(now_utc)
    exp_dt = _parse_utc(expires_utc)
    if now_dt is None or exp_dt is None or exp_dt <= now_dt:
        raise ValueError("Release manifest expiry is already expired or invalid")
    if not isinstance(source_commit, str) or not source_commit.strip():
        raise ValueError("source_commit must be non-empty")
    if not isinstance(private_key_pem, str) or not private_key_pem.strip():
        raise ValueError("private_key_pem is required for signed release")

    norm_revoked: set[str] = set()
    for item in revoked_digests:
        dig = str(item).strip().lower()
        if not dig:
            continue
        if len(dig) != 64 or any(c not in "0123456789abcdef" for c in dig):
            raise ValueError("Invalid SHA-256 card digest for revocation")
        norm_revoked.add(dig)
    rev_tuple = tuple(sorted(norm_revoked))
    rev_set = set(rev_tuple)
    revoked_bytes = json.dumps(list(rev_tuple), separators=(",", ":"), ensure_ascii=True).encode("utf-8")

    by_domain: dict[str, list[dict[str, object]]] = {}
    root = Path(cards_dir)
    if root.is_dir():
        for card_file in sorted(root.rglob("*.json")):
            card = parse_card_json_bytes(card_file.read_bytes())
            dig = card_digest(card)
            rel_parts = card_file.relative_to(root).parts
            if rel_parts != (card.domain, f"{dig}.json"):
                raise ValueError(f"Card path mismatch: expected {card.domain}/{dig}.json, got {'/'.join(rel_parts)}")
            if dig in rev_set:
                continue
            row = json.loads(canonical_card_bytes(card).decode("utf-8"))
            by_domain.setdefault(card.domain, []).append(row)

    assets: dict[str, bytes] = {}
    asset_meta: list[dict[str, object]] = []
    for dom in sorted(by_domain):
        cards_sorted = sorted(by_domain[dom], key=lambda c: json.dumps(c, sort_keys=True, separators=(",", ":")))
        pack_bytes = json.dumps({"schema": 1, "domain": dom, "cards": cards_sorted}, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        name = f"{dom}.json"
        assets[name] = pack_bytes
        asset_meta.append({"name": name, "size": len(pack_bytes), "sha256": hashlib.sha256(pack_bytes).hexdigest()})

    manifest = {
        "schema": 1,
        "repository_id": repository_id,
        "audience": audience,
        "tag": tag,
        "source_commit": source_commit,
        "sequence": sequence,
        "key_id": key_id,
        "expires_utc": expires_utc,
        "revocation_digest": hashlib.sha256(revoked_bytes).hexdigest(),
        "assets": asset_meta,
    }
    manifest_bytes = canonical_manifest_bytes(manifest)
    sig = sign_bytes_with_node(manifest_bytes, private_key_pem, node_bin=node_bin)
    return KnowledgeRelease(
        repository_id=repository_id,
        tag=tag,
        sequence=sequence,
        manifest_digest=hashlib.sha256(manifest_bytes).hexdigest(),
        audience=audience,
        manifest_bytes=manifest_bytes,
        signature_b64=sig,
        revoked_bytes=revoked_bytes,
        revoked_digests=rev_tuple,
        assets=assets,
        draft=True,
    )


def verify_staged_release(
    release: KnowledgeRelease,
    *,
    pinned_keys: Mapping[str, str],
    min_sequence: int,
    now_utc: str,
    node_bin: str | None = None,
) -> bool:
    """Verify staged release manifest signature, digest, and every domain pack asset hash."""
    if not release.signature_b64 or not release.manifest_bytes:
        return False
    if hashlib.sha256(release.manifest_bytes).hexdigest() != release.manifest_digest:
        return False
    try:
        verified = verify_signed_manifest(
            release.manifest_bytes,
            release.signature_b64,
            pinned_keys=pinned_keys,
            expected_repo_id=release.repository_id,
            expected_audience=release.audience,
            min_sequence=min_sequence,
            now_utc=now_utc,
            revoked_bytes=release.revoked_bytes,
            node_bin=node_bin,
        )
    except (ValueError, PermissionError):
        return False
    assets = release.assets or {}
    expected_names = {str(meta.get("name", "")) for meta in verified.assets}
    if set(assets.keys()) != expected_names:
        return False
    for meta in verified.assets:
        name = str(meta.get("name", ""))
        data = assets[name]
        if len(data) != int(meta.get("size", -1)):
            return False
        if hashlib.sha256(data).hexdigest() != str(meta.get("sha256", "")):
            return False
    return True


def rehearse_staged_release(
    release: KnowledgeRelease,
    *,
    pinned_keys: Mapping[str, str],
    min_sequence: int,
    now_utc: str,
    candidate_sha: str,
    evidence_digest: str,
    expected_manifest_digest: str = "",
    allow_production_publish: bool = False,
    pilot_only: bool = True,
    node_bin: str | None = None,
) -> ModeratedBatch:
    """Rehearse staged release verification while blocking production publication in pilot mode."""
    if pilot_only and allow_production_publish:
        return ModeratedBatch(
            candidate_sha=str(candidate_sha),
            evidence_digest=str(evidence_digest),
            status="blocked_production_publish",
            accepted=0,
            rejected=1,
            reason_codes=("production_publish_forbidden_in_pilot",),
        )
    if pilot_only and release.draft is not True:
        return ModeratedBatch(
            candidate_sha=str(candidate_sha),
            evidence_digest=str(evidence_digest),
            status="quarantined",
            accepted=0,
            rejected=1,
            reason_codes=("draft_required_in_pilot",),
        )
    if expected_manifest_digest and release.manifest_digest != expected_manifest_digest:
        return ModeratedBatch(
            candidate_sha=str(candidate_sha),
            evidence_digest=str(evidence_digest),
            status="quarantined",
            accepted=0,
            rejected=1,
            reason_codes=("manifest_digest_mismatch",),
        )
    if not verify_staged_release(
        release,
        pinned_keys=pinned_keys,
        min_sequence=min_sequence,
        now_utc=now_utc,
        node_bin=node_bin,
    ):
        return ModeratedBatch(
            candidate_sha=str(candidate_sha),
            evidence_digest=str(evidence_digest),
            status="quarantined",
            accepted=0,
            rejected=1,
            reason_codes=("staged_verification_failed",),
        )
    digests: list[str] = []
    for data in (release.assets or {}).values():
        pack = json.loads(data.decode("utf-8"))
        for raw_card in pack.get("cards", []):
            encoded = json.dumps(raw_card, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
            digests.append(card_digest(parse_card_json_bytes(encoded)))
    ordered = tuple(sorted(set(digests)))
    return ModeratedBatch(
        candidate_sha=str(candidate_sha),
        evidence_digest=str(evidence_digest),
        status="accepted" if ordered else "empty",
        accepted=len(ordered),
        rejected=0,
        accepted_digests=ordered,
    )
