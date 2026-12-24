# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Ed25519 manifest signing and verification bound to pinned operator keys and sequences."""
from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any, Mapping

_HELPER_JS = Path(__file__).resolve().parent.parent / "network_signature.js"


@dataclass(frozen=True)
class VerifiedManifest:
    """Immutable verified knowledge release manifest bound to repo, audience, key, and sequence."""

    audience: str
    sequence: int
    key_id: str
    digest: str
    expires_utc: str
    repository_id: str = ""
    tag: str = ""
    source_commit: str = ""
    revocation_digest: str = ""
    assets: tuple[dict[str, Any], ...] = ()


def canonical_manifest_bytes(manifest: Mapping[str, Any]) -> bytes:
    """Encode manifest dict deterministically as UTF-8 canonical JSON."""
    return json.dumps(dict(manifest), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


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


def _resolve_node(node_bin: str | None) -> str:
    if node_bin is not None:
        if Path(node_bin).is_file() or shutil.which(node_bin):
            return node_bin
        raise RuntimeError(f"Node runtime unavailable for Ed25519 verification: {node_bin}")
    found = shutil.which("node")
    if not found:
        raise RuntimeError("Node runtime unavailable for Ed25519 verification")
    return found


def _invoke_helper(mode: str, payload: Mapping[str, Any] | None, *, node_bin: str | None) -> dict[str, Any]:
    node = _resolve_node(node_bin)
    if not _HELPER_JS.is_file():
        raise RuntimeError(f"Missing signature helper: {_HELPER_JS}")
    raw_in = json.dumps(dict(payload or {}), ensure_ascii=True)
    proc = subprocess.run(
        [node, str(_HELPER_JS), mode],
        input=raw_in,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    if proc.returncode != 0:
        raise ValueError(f"Ed25519 helper failed ({mode}): {(proc.stderr or proc.stdout).strip()}")
    return json.loads(proc.stdout)


def generate_ed25519_keypair(*, node_bin: str | None = None) -> dict[str, str]:
    """Generate an Ed25519 PEM keypair via Node built-in crypto (for offline fixtures)."""
    out = _invoke_helper("keygen", None, node_bin=node_bin)
    return {"public_key_pem": str(out["public_key_pem"]), "private_key_pem": str(out["private_key_pem"])}


def sign_bytes_with_node(data: bytes, private_key_pem: str, *, node_bin: str | None = None) -> str:
    """Sign raw bytes using Ed25519 private key via Node crypto and return base64 signature."""
    out = _invoke_helper(
        "sign",
        {"data_b64": base64.b64encode(data).decode("ascii"), "private_key_pem": private_key_pem},
        node_bin=node_bin,
    )
    return str(out["signature_b64"])


def verify_signature_with_node(
    data: bytes,
    sig_b64: str,
    public_key_pem: str,
    *,
    node_bin: str | None = None,
) -> bool:
    """Verify Ed25519 signature over raw bytes via Node crypto."""
    out = _invoke_helper(
        "verify",
        {
            "data_b64": base64.b64encode(data).decode("ascii"),
            "signature_b64": str(sig_b64),
            "public_key_pem": public_key_pem,
        },
        node_bin=node_bin,
    )
    return out.get("valid") is True


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"JSON contains duplicate key: {k}")
        obj[k] = v
    return obj


def _is_sha256_hex(val: str) -> bool:
    return len(val) == 64 and all(c in "0123456789abcdef" for c in val.lower())


def verify_signed_manifest(
    manifest_bytes: bytes,
    sig_b64: str,
    *,
    pinned_keys: Mapping[str, str],
    expected_repo_id: str,
    expected_audience: str,
    min_sequence: int,
    now_utc: str,
    revoked_bytes: bytes | None = None,
    node_bin: str | None = None,
) -> VerifiedManifest:
    """Authenticate manifest signature, pinned key_id, repo/audience binding, sequence, expiry, and revocation digest."""
    try:
        parsed = json.loads(manifest_bytes.decode("utf-8"), object_pairs_hook=_reject_duplicate_pairs)
    except (UnicodeDecodeError, ValueError) as exc:
        if "duplicate key" in str(exc):
            raise
        raise ValueError(f"Invalid manifest JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Invalid manifest: expected JSON object")
    key_id = str(parsed.get("key_id", "") or "")
    if not key_id or key_id not in pinned_keys:
        raise ValueError(f"Untrusted or missing manifest key_id: {key_id}")
    if not verify_signature_with_node(manifest_bytes, sig_b64, pinned_keys[key_id], node_bin=node_bin):
        raise ValueError("Invalid Ed25519 manifest signature")

    repo_id = str(parsed.get("repository_id", "") or "")
    if repo_id != expected_repo_id:
        raise ValueError(f"Manifest repository_id mismatch: {repo_id}")
    audience = str(parsed.get("audience", "") or "")
    if audience != expected_audience:
        raise ValueError(f"Manifest audience mismatch: {audience}")
    seq = parsed.get("sequence")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < int(min_sequence):
        raise ValueError(f"Manifest sequence rollback rejected: {seq} < {min_sequence}")
    now_dt = _parse_utc(now_utc)
    exp_str = str(parsed.get("expires_utc", "") or "")
    exp_dt = _parse_utc(exp_str)
    if now_dt is None or exp_dt is None or now_dt > exp_dt:
        raise ValueError("Manifest signature expired or invalid timestamp")
    source_commit = str(parsed.get("source_commit", "") or "").strip()
    if not source_commit:
        raise ValueError("Manifest missing required source_commit")
    rev_digest = str(parsed.get("revocation_digest", "") or "").strip()
    if not _is_sha256_hex(rev_digest):
        raise ValueError("Manifest missing or invalid revocation_digest")
    if revoked_bytes is not None:
        actual_rev = hashlib.sha256(revoked_bytes).hexdigest()
        if rev_digest != actual_rev:
            raise ValueError("Manifest revocation digest mismatch")

    raw_assets = parsed.get("assets", [])
    assets = tuple(dict(a) for a in raw_assets if isinstance(a, Mapping)) if isinstance(raw_assets, list) else ()
    return VerifiedManifest(
        audience=audience,
        sequence=seq,
        key_id=key_id,
        digest=hashlib.sha256(manifest_bytes).hexdigest(),
        expires_utc=exp_str,
        repository_id=repo_id,
        tag=str(parsed.get("tag", "") or ""),
        source_commit=source_commit,
        revocation_digest=rev_digest,
        assets=assets,
    )
