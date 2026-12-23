# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-52 tests for M82 Ed25519 signed release manifests and revocation checks."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path
import shutil
import pytest

from tools.orchestration import network_trust as nt


def _manifest_dict(
    *,
    repo_id: str = "repo-101",
    audience: str = "community",
    sequence: int = 2,
    key_id: str = "k1",
    expires_utc: str = "2027-01-01T00:00:00Z",
    revoked_bytes: bytes = b"[]",
) -> dict[str, object]:
    return {
        "schema": 1,
        "repository_id": repo_id,
        "audience": audience,
        "tag": f"knowledge-20261223.{sequence}",
        "source_commit": "abc123def456",
        "sequence": sequence,
        "key_id": key_id,
        "expires_utc": expires_utc,
        "revocation_digest": hashlib.sha256(revoked_bytes).hexdigest(),
        "assets": [{"name": "web_pom.json", "size": 12, "sha256": hashlib.sha256(b'{"cards":[]}').hexdigest()}],
    }


def test_m82_tc52_ed25519_keygen_sign_verify_rotation_and_rejections(tmp_path: Path) -> None:
    node_bin = shutil.which("node")
    assert node_bin, "Node runtime required for Ed25519 signature tests"
    k1 = nt.generate_ed25519_keypair(node_bin=node_bin)
    k2 = nt.generate_ed25519_keypair(node_bin=node_bin)
    assert "BEGIN PUBLIC KEY" in k1["public_key_pem"]
    assert "BEGIN PRIVATE KEY" in k1["private_key_pem"]

    pinned = {"k1": k1["public_key_pem"], "k2": k2["public_key_pem"]}
    revoked = b'["deadbeef"]'
    man_bytes = nt.canonical_manifest_bytes(_manifest_dict(key_id="k2", sequence=5, revoked_bytes=revoked))
    sig = nt.sign_bytes_with_node(man_bytes, k2["private_key_pem"], node_bin=node_bin)

    verified = nt.verify_signed_manifest(
        man_bytes,
        sig,
        pinned_keys=pinned,
        expected_repo_id="repo-101",
        expected_audience="community",
        min_sequence=5,
        now_utc="2026-12-23T04:00:00Z",
        revoked_bytes=revoked,
        node_bin=node_bin,
    )
    assert isinstance(verified, nt.VerifiedManifest)
    assert verified.sequence == 5
    assert verified.key_id == "k2"
    assert verified.audience == "community"
    assert verified.repository_id == "repo-101"
    with pytest.raises(FrozenInstanceError):
        verified.sequence = 1  # type: ignore[misc]

    # Wrong key fails closed
    sig_k1 = nt.sign_bytes_with_node(man_bytes, k1["private_key_pem"], node_bin=node_bin)
    with pytest.raises(ValueError, match="signature"):
        nt.verify_signed_manifest(
            man_bytes, sig_k1, pinned_keys=pinned, expected_repo_id="repo-101",
            expected_audience="community", min_sequence=1, now_utc="2026-12-23T04:00:00Z",
            revoked_bytes=revoked, node_bin=node_bin,
        )

    # Cross-repository substitution rejected
    with pytest.raises(ValueError, match="repository_id"):
        nt.verify_signed_manifest(
            man_bytes, sig, pinned_keys=pinned, expected_repo_id="other-repo",
            expected_audience="community", min_sequence=1, now_utc="2026-12-23T04:00:00Z",
            revoked_bytes=revoked, node_bin=node_bin,
        )

    # Audience substitution rejected
    with pytest.raises(ValueError, match="audience"):
        nt.verify_signed_manifest(
            man_bytes, sig, pinned_keys=pinned, expected_repo_id="repo-101",
            expected_audience="organization", min_sequence=1, now_utc="2026-12-23T04:00:00Z",
            revoked_bytes=revoked, node_bin=node_bin,
        )

    # Sequence rollback rejected
    with pytest.raises(ValueError, match="sequence"):
        nt.verify_signed_manifest(
            man_bytes, sig, pinned_keys=pinned, expected_repo_id="repo-101",
            expected_audience="community", min_sequence=6, now_utc="2026-12-23T04:00:00Z",
            revoked_bytes=revoked, node_bin=node_bin,
        )

    # Expired manifest rejected
    with pytest.raises(ValueError, match="expired"):
        nt.verify_signed_manifest(
            man_bytes, sig, pinned_keys=pinned, expected_repo_id="repo-101",
            expected_audience="community", min_sequence=1, now_utc="2027-01-02T00:00:00Z",
            revoked_bytes=revoked, node_bin=node_bin,
        )

    # Altered revocation digest rejected
    with pytest.raises(ValueError, match="revocation"):
        nt.verify_signed_manifest(
            man_bytes, sig, pinned_keys=pinned, expected_repo_id="repo-101",
            expected_audience="community", min_sequence=1, now_utc="2026-12-23T04:00:00Z",
            revoked_bytes=b"[]", node_bin=node_bin,
        )

    # Missing Node runtime fails closed cleanly
    with pytest.raises(RuntimeError, match="Node"):
        nt.verify_signed_manifest(
            man_bytes, sig, pinned_keys=pinned, expected_repo_id="repo-101",
            expected_audience="community", min_sequence=1, now_utc="2026-12-23T04:00:00Z",
            revoked_bytes=revoked, node_bin=str(tmp_path / "missing-node"),
        )

    # Unknown key_id and malformed JSON rejected
    with pytest.raises(ValueError, match="key_id"):
        nt.verify_signed_manifest(
            man_bytes, sig, pinned_keys={"only-k1": k1["public_key_pem"]}, expected_repo_id="repo-101",
            expected_audience="community", min_sequence=1, now_utc="2026-12-23T04:00:00Z",
            revoked_bytes=revoked, node_bin=node_bin,
        )
    with pytest.raises(ValueError, match="Invalid manifest"):
        nt.verify_signed_manifest(
            b"{bad-json", sig, pinned_keys=pinned, expected_repo_id="repo-101",
            expected_audience="community", min_sequence=1, now_utc="2026-12-23T04:00:00Z",
            node_bin=node_bin,
        )
    assert json.loads(man_bytes.decode("utf-8"))["sequence"] == 5
    # Verify canonical_manifest_bytes enforces sorted keys and ensure_ascii
    assert nt.canonical_manifest_bytes({"b": "café", "a": 1}) == b'{"a":1,"b":"caf\\u00e9"}'
    # Verify blank timestamp fails closed and bare "node" works via shutil.which
    with pytest.raises(ValueError, match="timestamp"):
        nt.verify_signed_manifest(
            man_bytes, sig, pinned_keys=pinned, expected_repo_id="repo-101",
            expected_audience="community", min_sequence=1, now_utc="  ", node_bin="node",
        )
