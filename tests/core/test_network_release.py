# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-53 unit tests for M85 signed GitHub knowledge release packaging."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import shutil
import pytest

from tools.hub import network_release as nr
from tools.orchestration import network_bundle as nb
from tools.orchestration import network_trust as nt


def test_m85_tc53_deterministic_release_snapshot_and_guards(tmp_path: Path) -> None:
    node_bin = shutil.which("node")
    assert node_bin, "Node runtime required"
    kp = nt.generate_ed25519_keypair(node_bin=node_bin)
    c1 = nb.LessonCard(1, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")
    c2 = nb.LessonCard(1, "api_contract", "on_schema_update", "validate_error_envelope", "schema_contract_preserved", "single")
    d1, d2 = nb.card_digest(c1), nb.card_digest(c2)

    cards_dir = tmp_path / "cards"
    (cards_dir / "web_pom").mkdir(parents=True)
    (cards_dir / "api_contract").mkdir(parents=True)
    (cards_dir / "web_pom" / f"{d1}.json").write_bytes(nb.canonical_card_bytes(c1))
    (cards_dir / "api_contract" / f"{d2}.json").write_bytes(nb.canonical_card_bytes(c2))

    # Build snapshot revoking c2 — only c1 remains active
    rel = nr.build_knowledge_release(
        cards_dir,
        revoked_digests=(d2,),
        repository_id="repo-101",
        audience="community",
        tag="knowledge-20261223.1",
        sequence=1,
        source_commit="deadbeef",
        key_id="k1",
        expires_utc="2027-01-01T00:00:00Z",
        now_utc="2026-12-23T04:00:00Z",
        private_key_pem=kp["private_key_pem"],
        node_bin=node_bin,
    )
    assert isinstance(rel, nr.KnowledgeRelease)
    assert rel.tag == "knowledge-20261223.1"
    assert rel.sequence == 1
    assert rel.draft is True
    assert set(rel.assets.keys()) == {"web_pom.json"}
    assert rel.revoked_digests == (d2,)
    verified = nt.verify_signed_manifest(
        rel.manifest_bytes,
        rel.signature_b64,
        pinned_keys={"k1": kp["public_key_pem"]},
        expected_repo_id="repo-101",
        expected_audience="community",
        min_sequence=1,
        now_utc="2026-12-23T04:00:00Z",
        revoked_bytes=rel.revoked_bytes,
        node_bin=node_bin,
    )
    assert verified.sequence == 1
    with pytest.raises(FrozenInstanceError):
        rel.sequence = 2  # type: ignore[misc]

    # Duplicate tag, sequence rollback, invalid tag format, and already-expired release fail closed
    with pytest.raises(ValueError, match="duplicate"):
        nr.build_knowledge_release(
            cards_dir, revoked_digests=(), repository_id="repo-101", audience="community",
            tag="knowledge-20261223.1", sequence=2, source_commit="abc", key_id="k1",
            expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
            existing_tags={"knowledge-20261223.1"}, private_key_pem=kp["private_key_pem"], node_bin=node_bin,
        )
    with pytest.raises(ValueError, match="sequence"):
        nr.build_knowledge_release(
            cards_dir, revoked_digests=(), repository_id="repo-101", audience="community",
            tag="knowledge-20261223.2", sequence=1, source_commit="abc", key_id="k1",
            expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
            previous_sequence=1, private_key_pem=kp["private_key_pem"], node_bin=node_bin,
        )
    with pytest.raises(ValueError, match="expired"):
        nr.build_knowledge_release(
            cards_dir, revoked_digests=(), repository_id="repo-101", audience="community",
            tag="knowledge-20261223.2", sequence=2, source_commit="abc", key_id="k1",
            expires_utc="2026-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
            private_key_pem=kp["private_key_pem"], node_bin=node_bin,
        )
    with pytest.raises(ValueError, match="tag"):
        nr.build_knowledge_release(
            cards_dir, revoked_digests=(), repository_id="repo-101", audience="community",
            tag="v9.1.0", sequence=2, source_commit="abc", key_id="k1",
            expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
            private_key_pem=kp["private_key_pem"], node_bin=node_bin,
        )

    # Release template is isolated from Hub npm publish
    tpl = Path("templates/knowledge_repo/release.yml").read_text(encoding="utf-8")
    assert "npm publish" not in tpl
    assert "knowledge-release-approval" in tpl
    assert "persist-credentials: false" in tpl

    # KnowledgeRelease default draft=True, append_revocation guards, and bool sequence/bad now_utc
    assert nr.KnowledgeRelease("r", "knowledge-20261223.1", 1, "d").draft is True
    assert nr.append_revocation(("a" * 64,), "B" * 64) == ("a" * 64, "b" * 64)
    with pytest.raises(ValueError, match="SHA-256"):
        nr.append_revocation((), "short")
    with pytest.raises(ValueError, match="SHA-256"):
        nr.append_revocation((), "z" * 64)
    with pytest.raises(ValueError, match="sequence"):
        nr.build_knowledge_release(
            cards_dir, revoked_digests=(), repository_id="repo-101", audience="community",
            tag="knowledge-20261223.2", sequence=True, source_commit="abc", key_id="k1",  # type: ignore[arg-type]
            expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
        )
    with pytest.raises(ValueError, match="expired|invalid"):
        nr.build_knowledge_release(
            cards_dir, revoked_digests=(), repository_id="repo-101", audience="community",
            tag="knowledge-20261223.2", sequence=2, source_commit="abc", key_id="k1",
            expires_utc="2027-01-01T00:00:00Z", now_utc="not-a-date",
        )
    # Deterministic pack JSON uses sort_keys=True
    assert rel.assets is not None
    assert rel.assets["web_pom.json"].startswith(b'{"cards":[')
