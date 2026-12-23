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
from typing import AbstractSet, Sequence

from tools.orchestration.network_bundle import canonical_card_bytes, card_digest, parse_card_json_bytes
from tools.orchestration.network_trust import canonical_manifest_bytes, sign_bytes_with_node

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

    rev_tuple = tuple(sorted(set(str(x).strip().lower() for x in revoked_digests if str(x).strip())))
    rev_set = set(rev_tuple)
    revoked_bytes = json.dumps(list(rev_tuple), separators=(",", ":"), ensure_ascii=True).encode("utf-8")

    by_domain: dict[str, list[dict[str, object]]] = {}
    root = Path(cards_dir)
    if root.is_dir():
        for card_file in sorted(root.rglob("*.json")):
            card = parse_card_json_bytes(card_file.read_bytes())
            dig = card_digest(card)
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
    sig = sign_bytes_with_node(manifest_bytes, private_key_pem, node_bin=node_bin) if private_key_pem else ""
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
