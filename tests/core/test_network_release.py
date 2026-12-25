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


def test_w1_09_moderation_and_release_hardening(tmp_path: Path) -> None:
    """Positive, negative, boundary, and resilience checks for W1-09 (RC-078 code)."""
    from tools.hub import network_moderation as nm

    node_bin = shutil.which("node")
    assert node_bin, "Node runtime required"
    kp = nt.generate_ed25519_keypair(node_bin=node_bin)
    c1 = nb.LessonCard(1, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")
    d1 = nb.card_digest(c1)
    raw1 = nb.canonical_card_bytes(c1)
    path1 = f"knowledge/web_pom/{d1}.json"

    # Empty author rejected
    r_empty = nm.validate_card_pr(
        changed_files=[(path1, "added")], card_bytes=raw1, head_sha="h1", expected_head_sha="h1",
        author="   ", reviewers=("bob",), fixture_passed=True, negative_control_failed=True,
    )
    assert r_empty.decision == "rejected" and "missing_author" in r_empty.reason_codes

    # Case-variant self-approval rejected
    r_case = nm.validate_card_pr(
        changed_files=[(path1, "added")], card_bytes=raw1, head_sha="h1", expected_head_sha="h1",
        author="alice", reviewers=("Alice",), fixture_passed=True, negative_control_failed=True,
    )
    assert r_case.decision == "rejected" and "independent_review_required" in r_case.reason_codes

    cards_dir = tmp_path / "cards_w109"
    (cards_dir / "web_pom").mkdir(parents=True)
    (cards_dir / "web_pom" / f"{d1}.json").write_bytes(raw1)

    # Empty private_key_pem, empty source_commit, non-SHA revoked_digests rejected
    with pytest.raises(ValueError, match="private_key|signing"):
        nr.build_knowledge_release(
            cards_dir, revoked_digests=(), repository_id="repo-101", audience="community",
            tag="knowledge-20261223.9", sequence=2, source_commit="deadbeef", key_id="k1",
            expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
            private_key_pem="", node_bin=node_bin,
        )
    with pytest.raises(ValueError, match="source_commit"):
        nr.build_knowledge_release(
            cards_dir, revoked_digests=(), repository_id="repo-101", audience="community",
            tag="knowledge-20261223.9", sequence=2, source_commit="   ", key_id="k1",
            expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
            private_key_pem=kp["private_key_pem"], node_bin=node_bin,
        )
    with pytest.raises(ValueError, match="SHA-256"):
        nr.build_knowledge_release(
            cards_dir, revoked_digests=("not-a-sha",), repository_id="repo-101", audience="community",
            tag="knowledge-20261223.9", sequence=2, source_commit="deadbeef", key_id="k1",
            expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
            private_key_pem=kp["private_key_pem"], node_bin=node_bin,
        )
    with pytest.raises(ValueError, match="SHA-256"):
        nr.build_knowledge_release(
            cards_dir, revoked_digests=("z" * 64,), repository_id="repo-101", audience="community",
            tag="knowledge-20261223.9", sequence=2, source_commit="deadbeef", key_id="k1",
            expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
            private_key_pem=kp["private_key_pem"], node_bin=node_bin,
        )

    # Arbitrary filename without <domain>/<digest>.json parity rejected
    bad_dir = tmp_path / "cards_bad_path"
    bad_dir.mkdir()
    (bad_dir / "weird_name.json").write_bytes(raw1)
    with pytest.raises(ValueError, match="path"):
        nr.build_knowledge_release(
            bad_dir, revoked_digests=(), repository_id="repo-101", audience="community",
            tag="knowledge-20261223.9", sequence=2, source_commit="deadbeef", key_id="k1",
            expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
            private_key_pem=kp["private_key_pem"], node_bin=node_bin,
        )

    # verify_staged_release verifies valid release and rejects tampered asset bytes / signature
    rel = nr.build_knowledge_release(
        cards_dir, revoked_digests=(), repository_id="repo-101", audience="community",
        tag="knowledge-20261223.9", sequence=2, source_commit="deadbeef", key_id="k1",
        expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
        private_key_pem=kp["private_key_pem"], node_bin=node_bin,
    )
    pinned = {"k1": kp["public_key_pem"]}
    assert nr.verify_staged_release(rel, pinned_keys=pinned, min_sequence=2, now_utc="2026-12-23T04:00:00Z", node_bin=node_bin) is True
    assert rel.assets is not None
    # Empty signature, mismatched manifest_digest, bad signature, missing asset, size mismatch, same-length hash mismatch
    for bad_rel in (
        nr.KnowledgeRelease(rel.repository_id, rel.tag, rel.sequence, rel.manifest_digest, rel.audience, rel.manifest_bytes, "", rel.revoked_bytes, rel.revoked_digests, rel.assets, True),
        nr.KnowledgeRelease(rel.repository_id, rel.tag, rel.sequence, "0" * 64, rel.audience, rel.manifest_bytes, rel.signature_b64, rel.revoked_bytes, rel.revoked_digests, rel.assets, True),
        nr.KnowledgeRelease(rel.repository_id, rel.tag, rel.sequence, rel.manifest_digest, rel.audience, rel.manifest_bytes, "invalid-sig", rel.revoked_bytes, rel.revoked_digests, rel.assets, True),
        nr.KnowledgeRelease(rel.repository_id, rel.tag, rel.sequence, rel.manifest_digest, rel.audience, rel.manifest_bytes, rel.signature_b64, rel.revoked_bytes, rel.revoked_digests, {}, True),
        nr.KnowledgeRelease(rel.repository_id, rel.tag, rel.sequence, rel.manifest_digest, rel.audience, rel.manifest_bytes, rel.signature_b64, rel.revoked_bytes, rel.revoked_digests, {"web_pom.json": b'{"cards":[]}'}, True),
        nr.KnowledgeRelease(rel.repository_id, rel.tag, rel.sequence, rel.manifest_digest, rel.audience, rel.manifest_bytes, rel.signature_b64, rel.revoked_bytes, rel.revoked_digests, {"web_pom.json": b"X" * len(rel.assets["web_pom.json"])}, True),
    ):
        assert nr.verify_staged_release(bad_rel, pinned_keys=pinned, min_sequence=2, now_utc="2026-12-23T04:00:00Z", node_bin=node_bin) is False


def test_m45_positive_moderation_batch_and_staged_release_rehearsal(tmp_path: Path) -> None:
    """M45 positive: independent review approves unique card and staged release verifies authorized digest."""
    from tools.hub import network_moderation as nm

    node_bin = shutil.which("node")
    assert node_bin, "Node runtime required"
    kp = nt.generate_ed25519_keypair(node_bin=node_bin)
    c1 = nb.LessonCard(1, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")
    d1 = nb.card_digest(c1)
    raw1 = nb.canonical_card_bytes(c1)

    batch = nm.review_moderation_batch(
        [
            {
                "changed_files": [(f"knowledge/web_pom/{d1}.json", "added")],
                "card_bytes": raw1,
                "head_sha": "h-45",
                "expected_head_sha": "h-45",
                "author": "alice",
                "reviewers": ("bob",),
                "fixture_passed": True,
                "negative_control_failed": True,
            }
        ],
        candidate_sha="sha-45",
        evidence_digest="e" * 64,
    )
    assert isinstance(batch, nm.ModeratedBatch)
    with pytest.raises(FrozenInstanceError):
        batch.accepted = 9  # type: ignore[misc]
    assert batch.status == "accepted"
    assert batch.accepted == 1
    assert batch.rejected == 0
    assert batch.accepted_digests == (d1,)
    assert batch.quarantined_digests == ()
    assert batch.reason_codes == ()

    cards_dir = tmp_path / "cards_m45"
    (cards_dir / "web_pom").mkdir(parents=True)
    (cards_dir / "web_pom" / f"{d1}.json").write_bytes(raw1)
    rel = nr.build_knowledge_release(
        cards_dir, revoked_digests=(), repository_id="repo-101", audience="community",
        tag="knowledge-20261225.1", sequence=1, source_commit="deadbeef", key_id="k1",
        expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-25T04:00:00Z",
        private_key_pem=kp["private_key_pem"], node_bin=node_bin,
    )
    staged = nr.rehearse_staged_release(
        rel,
        pinned_keys={"k1": kp["public_key_pem"]},
        min_sequence=1,
        now_utc="2026-12-25T04:00:00Z",
        candidate_sha="sha-45",
        evidence_digest="e" * 64,
        expected_manifest_digest=rel.manifest_digest,
        allow_production_publish=False,
        pilot_only=True,
        node_bin=node_bin,
    )
    assert staged.status == "accepted"
    assert staged.accepted == 1
    assert staged.rejected == 0
    assert staged.accepted_digests == (d1,)


def test_m45_negative_altered_duplicate_stale_missing_approval_and_prod_publish(tmp_path: Path) -> None:
    """M45 negative: altered card, duplicate, stale manifest, missing approval, and pilot prod publish blocked."""
    from tools.hub import network_moderation as nm

    node_bin = shutil.which("node")
    assert node_bin, "Node runtime required"
    kp = nt.generate_ed25519_keypair(node_bin=node_bin)
    c1 = nb.LessonCard(1, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")
    c2 = nb.LessonCard(1, "api_contract", "on_schema_update", "validate_error_envelope", "schema_contract_preserved", "single")
    d1 = nb.card_digest(c1)
    raw1 = nb.canonical_card_bytes(c1)
    raw2 = nb.canonical_card_bytes(c2)

    valid_sub = {
        "changed_files": [(f"knowledge/web_pom/{d1}.json", "added")],
        "card_bytes": raw1,
        "head_sha": "h-45",
        "expected_head_sha": "h-45",
        "author": "alice",
        "reviewers": ("bob",),
        "fixture_passed": True,
        "negative_control_failed": True,
    }
    res = nm.review_moderation_batch(
        [
            valid_sub,
            dict(valid_sub),  # duplicate inside same batch
            {**valid_sub, "card_bytes": raw2},  # altered card bytes
            {**valid_sub, "reviewers": ("alice",)},  # self-approval
            {**valid_sub, "head_sha": "stale"},  # stale head sha
        ],
        candidate_sha="sha-neg",
        evidence_digest="f" * 64,
    )
    assert res.status == "partial"
    assert res.accepted == 1
    assert res.rejected == 4
    assert "duplicate_submission" in res.reason_codes
    assert "digest_path_mismatch" in res.reason_codes
    assert "independent_review_required" in res.reason_codes
    assert "stale_head_sha" in res.reason_codes

    dup_existing = nm.review_moderation_batch(
        [valid_sub], candidate_sha="sha-dup", evidence_digest="a" * 64, existing_digests={d1},
    )
    assert dup_existing.status == "quarantined"
    assert dup_existing.accepted == 0
    assert dup_existing.rejected == 1
    assert "duplicate_submission" in dup_existing.reason_codes
    assert dup_existing.quarantined_digests == (d1,)

    cards_dir = tmp_path / "cards_m45_neg"
    (cards_dir / "web_pom").mkdir(parents=True)
    (cards_dir / "web_pom" / f"{d1}.json").write_bytes(raw1)
    rel = nr.build_knowledge_release(
        cards_dir, revoked_digests=(), repository_id="repo-101", audience="community",
        tag="knowledge-20261225.2", sequence=2, source_commit="deadbeef", key_id="k1",
        expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-25T04:00:00Z",
        private_key_pem=kp["private_key_pem"], node_bin=node_bin,
    )
    pinned = {"k1": kp["public_key_pem"]}
    prod = nr.rehearse_staged_release(
        rel, pinned_keys=pinned, min_sequence=2, now_utc="2026-12-25T04:00:00Z",
        candidate_sha="s", evidence_digest="e" * 64, allow_production_publish=True, node_bin=node_bin,
    )
    assert prod.status == "blocked_production_publish"
    assert prod.accepted == 0 and prod.rejected == 1
    assert "production_publish_forbidden_in_pilot" in prod.reason_codes

    non_draft = nr.KnowledgeRelease(**{**rel.__dict__, "draft": False})
    nd_res = nr.rehearse_staged_release(
        non_draft, pinned_keys=pinned, min_sequence=2, now_utc="2026-12-25T04:00:00Z",
        candidate_sha="s", evidence_digest="e" * 64, node_bin=node_bin,
    )
    assert nd_res.status == "quarantined"
    assert nd_res.accepted == 0 and nd_res.rejected == 1
    assert "draft_required_in_pilot" in nd_res.reason_codes

    bad_dig = nr.rehearse_staged_release(
        rel, pinned_keys=pinned, min_sequence=2, now_utc="2026-12-25T04:00:00Z",
        candidate_sha="s", evidence_digest="e" * 64, expected_manifest_digest="0" * 64, node_bin=node_bin,
    )
    assert bad_dig.status == "quarantined"
    assert bad_dig.accepted == 0 and bad_dig.rejected == 1
    assert "manifest_digest_mismatch" in bad_dig.reason_codes

    stale_seq = nr.rehearse_staged_release(
        rel, pinned_keys=pinned, min_sequence=3, now_utc="2026-12-25T04:00:00Z",
        candidate_sha="s", evidence_digest="e" * 64, node_bin=node_bin,
    )
    assert stale_seq.status == "quarantined"
    assert "staged_verification_failed" in stale_seq.reason_codes


def test_m45_boundary_empty_batch_and_empty_release(tmp_path: Path) -> None:
    """M45 boundary: empty moderation batch and empty staged release yield status=empty."""
    from tools.hub import network_moderation as nm

    empty_batch = nm.review_moderation_batch([], candidate_sha="s", evidence_digest="e" * 64)
    assert empty_batch.status == "empty"
    assert empty_batch.accepted == 0 and empty_batch.rejected == 0

    node_bin = shutil.which("node")
    assert node_bin, "Node runtime required"
    kp = nt.generate_ed25519_keypair(node_bin=node_bin)
    empty_dir = tmp_path / "empty_cards"
    empty_dir.mkdir()
    rel = nr.build_knowledge_release(
        empty_dir, revoked_digests=(), repository_id="repo-101", audience="community",
        tag="knowledge-20261225.3", sequence=3, source_commit="deadbeef", key_id="k1",
        expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-25T04:00:00Z",
        private_key_pem=kp["private_key_pem"], node_bin=node_bin,
    )
    res = nr.rehearse_staged_release(
        rel, pinned_keys={"k1": kp["public_key_pem"]}, min_sequence=3,
        now_utc="2026-12-25T04:00:00Z", candidate_sha="s", evidence_digest="e" * 64,
        node_bin=node_bin,
    )
    assert res.status == "empty"
    assert res.accepted == 0 and res.rejected == 0


def test_m45_resilience_tampered_staged_bytes_quarantined(tmp_path: Path) -> None:
    """M45 resilience: altered asset bytes after signing remain quarantined with zero accepted cards."""
    node_bin = shutil.which("node")
    assert node_bin, "Node runtime required"
    kp = nt.generate_ed25519_keypair(node_bin=node_bin)
    c1 = nb.LessonCard(1, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")
    d1 = nb.card_digest(c1)
    cards_dir = tmp_path / "cards_m45_tamper"
    (cards_dir / "web_pom").mkdir(parents=True)
    (cards_dir / "web_pom" / f"{d1}.json").write_bytes(nb.canonical_card_bytes(c1))
    rel = nr.build_knowledge_release(
        cards_dir, revoked_digests=(), repository_id="repo-101", audience="community",
        tag="knowledge-20261225.4", sequence=4, source_commit="deadbeef", key_id="k1",
        expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-25T04:00:00Z",
        private_key_pem=kp["private_key_pem"], node_bin=node_bin,
    )
    tampered = nr.KnowledgeRelease(**{**rel.__dict__, "assets": {"web_pom.json": b"X" * len(rel.assets["web_pom.json"])}})
    res = nr.rehearse_staged_release(
        tampered, pinned_keys={"k1": kp["public_key_pem"]}, min_sequence=4,
        now_utc="2026-12-25T04:00:00Z", candidate_sha="s", evidence_digest="e" * 64,
        node_bin=node_bin,
    )
    assert res.status == "quarantined"
    assert res.accepted == 0 and res.rejected == 1
    assert "staged_verification_failed" in res.reason_codes
