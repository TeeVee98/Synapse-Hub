# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-55 & TC-56 tests for M88 signed domain asset pull and QuarantineInbox."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path
import shutil
import pytest

from tools.hub import network_release as nr
from tools.orchestration import network_bundle as nb
from tools.orchestration import network_client as nc
from tools.orchestration import network_inbox as ni
from tools.orchestration import network_policy as np_mod


def _signed_release(tmp_path: Path, seq: int = 2, revoked: tuple[str, ...] = ()) -> tuple[nr.KnowledgeRelease, dict[str, str], str]:
    from tools.orchestration import network_trust as nt
    node_bin = shutil.which("node")
    assert node_bin
    kp = nt.generate_ed25519_keypair(node_bin=node_bin)
    c1 = nb.LessonCard(1, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")
    c2 = nb.LessonCard(1, "api_contract", "on_schema_update", "validate_error_envelope", "schema_contract_preserved", "single")
    cards_dir = tmp_path / f"cards_{seq}"
    (cards_dir / "web_pom").mkdir(parents=True, exist_ok=True)
    (cards_dir / "api_contract").mkdir(parents=True, exist_ok=True)
    (cards_dir / "web_pom" / f"{nb.card_digest(c1)}.json").write_bytes(nb.canonical_card_bytes(c1))
    (cards_dir / "api_contract" / f"{nb.card_digest(c2)}.json").write_bytes(nb.canonical_card_bytes(c2))
    rel = nr.build_knowledge_release(
        cards_dir, revoked_digests=revoked, repository_id="9001", audience="community",
        tag=f"knowledge-20261223.{seq}", sequence=seq, source_commit="deadbeef", key_id="k1",
        expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z",
        private_key_pem=kp["private_key_pem"], node_bin=node_bin,
    )
    return rel, {"k1": kp["public_key_pem"]}, node_bin


def test_m88_tc55_tc56_pull_quarantine_revocation_before_decode_and_304_guard(tmp_path: Path) -> None:
    c_rev = nb.LessonCard(1, "api_contract", "on_schema_update", "validate_error_envelope", "schema_contract_preserved", "single")
    rev_dig = nb.card_digest(c_rev)
    rel, pinned, node_bin = _signed_release(tmp_path, seq=2, revoked=(rev_dig,))
    assert rel.assets is not None

    inbox = ni.QuarantineInbox(tmp_path / "inbox", project_scope="proj-a")
    cursor = np_mod.FeedCursor("community", "9001", "web_pom", 0, "")
    batch = nc.pull_signed_release(
        manifest_bytes=rel.manifest_bytes,
        signature_b64=rel.signature_b64,
        revoked_bytes=rel.revoked_bytes,
        domain_assets={"web_pom.json": rel.assets["web_pom.json"]},
        subscribed_domains=("web_pom",),
        pinned_keys=pinned,
        cursor=cursor,
        inbox=inbox,
        now_utc="2026-12-23T04:00:00Z",
        node_bin=node_bin,
    )
    assert isinstance(batch, ni.QuarantineBatch)
    assert batch.sequence == 2
    assert batch.accepted == 1
    assert batch.rejected == 0
    assert batch.revoked_applied == 1
    assert rev_dig in inbox.revoked_digests()
    assert inbox.load_cursor("community", "9001", "web_pom").sequence == 2
    assert inbox.list_quarantined("api_contract") == ()
    with pytest.raises(FrozenInstanceError):
        batch.accepted = 9  # type: ignore[misc]

    # Revocations still apply even when a subscribed domain pack fails / is missing
    batch_partial = nc.pull_signed_release(
        manifest_bytes=rel.manifest_bytes,
        signature_b64=rel.signature_b64,
        revoked_bytes=rel.revoked_bytes,
        domain_assets={},
        subscribed_domains=("web_pom",),
        pinned_keys=pinned,
        cursor=np_mod.FeedCursor("community", "9001", "web_pom", 2, batch.cursor_digest),
        inbox=inbox,
        now_utc="2026-12-23T04:00:00Z",
        node_bin=node_bin,
    )
    assert batch_partial.accepted == 0
    assert batch_partial.rejected == 1
    assert batch_partial.revoked_applied == 0
    assert rev_dig in inbox.revoked_digests()

    # Revoking a previously quarantined card removes it immediately
    wp_card = nb.LessonCard(1, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")
    wp_dig = nb.card_digest(wp_card)
    assert len(inbox.list_quarantined("web_pom")) == 1
    assert inbox.apply_revocations([wp_dig]) == 1
    assert inbox.list_quarantined("web_pom") == ()

    # Blank project_scope rejected and invalid cached expiry rejected on 304
    with pytest.raises(ValueError, match="project_scope"):
        ni.QuarantineInbox(tmp_path / "bad_scope", project_scope="   ")
    with pytest.raises(ValueError, match="expired|invalid"):
        ni.handle_not_modified(cached_expires_utc="not-a-date", now_utc="2026-12-23T04:00:00Z")

    # 304 Not Modified cannot renew an expired manifest
    with pytest.raises(ValueError, match="expired"):
        ni.handle_not_modified(
            cached_expires_utc="2026-12-01T00:00:00Z",
            now_utc="2026-12-23T04:00:00Z",
        )
    assert ni.handle_not_modified(cached_expires_utc="2027-01-01T00:00:00Z", now_utc="2026-12-23T04:00:00Z") is True

    # Oversized domain pack (> 1 MiB) rejected before decode
    huge = b"{" + b"a" * (ni.MAX_PACK_BYTES + 10)
    with pytest.raises(ValueError, match="size|1048576"):
        inbox.stage_pack("web_pom", huge, expected_sha256=hashlib.sha256(huge).hexdigest(), sequence=3, expires_utc="2027-01-01T00:00:00Z")

    # Tampered pack hash (cache substitution) rejected
    bad_pack = json.dumps({"schema": 1, "domain": "web_pom", "cards": []}).encode("utf-8")
    with pytest.raises(ValueError, match="digest|sha256"):
        inbox.stage_pack("web_pom", bad_pack, expected_sha256="0" * 64, sequence=3, expires_utc="2027-01-01T00:00:00Z")

    # Cross-repo cursor/sequence rollback rejected
    with pytest.raises(ValueError, match="sequence"):
        nc.pull_signed_release(
            manifest_bytes=rel.manifest_bytes,
            signature_b64=rel.signature_b64,
            revoked_bytes=rel.revoked_bytes,
            domain_assets={"web_pom.json": rel.assets["web_pom.json"]},
            subscribed_domains=("web_pom",),
            pinned_keys=pinned,
            cursor=np_mod.FeedCursor("community", "9001", "web_pom", 5, ""),
            inbox=inbox,
            now_utc="2026-12-23T04:00:00Z",
            node_bin=node_bin,
        )


def test_w1_11_withdrawal_validation_cursor_conflict_multidomain_and_dup_json_keys(tmp_path: Path) -> None:
    """Positive, negative, boundary, and resilience checks for W1-11 (RC-079)."""
    pol = np_mod.SharingPolicy("community", True, True, 1, "9001", "github")
    with pytest.raises(ValueError, match="digest|SHA-256"):
        nc.request_withdrawal("not-a-digest", policy=pol, owner_authorized=True, sequence=1, remote_pr_state="open")
    with pytest.raises(ValueError, match="sequence"):
        nc.request_withdrawal("a" * 64, policy=pol, owner_authorized=True, sequence=0, remote_pr_state="open")
    with pytest.raises(ValueError, match="sequence"):
        nc.request_withdrawal("a" * 64, policy=pol, owner_authorized=True, sequence=True, remote_pr_state="open")  # type: ignore[arg-type]

    # Conflicting manifest with same sequence and different digest must be rejected
    rel, pinned, node_bin = _signed_release(tmp_path, seq=2)
    assert rel.assets is not None
    inbox = ni.QuarantineInbox(tmp_path / "inbox_w111", project_scope="proj-b")
    conflicting_cursor = np_mod.FeedCursor("community", "9001", "web_pom", 2, "f" * 64)
    with pytest.raises(ValueError, match="conflict|digest"):
        nc.pull_signed_release(
            manifest_bytes=rel.manifest_bytes,
            signature_b64=rel.signature_b64,
            revoked_bytes=rel.revoked_bytes,
            domain_assets=rel.assets,
            subscribed_domains=("web_pom", "api_contract"),
            pinned_keys=pinned,
            cursor=conflicting_cursor,
            inbox=inbox,
            now_utc="2026-12-23T04:00:00Z",
            node_bin=node_bin,
        )

    # Multi-domain pull updates cursors for ALL subscribed domains
    fresh_cursor = np_mod.FeedCursor("community", "9001", "web_pom", 0, "")
    batch = nc.pull_signed_release(
        manifest_bytes=rel.manifest_bytes,
        signature_b64=rel.signature_b64,
        revoked_bytes=rel.revoked_bytes,
        domain_assets=rel.assets,
        subscribed_domains=("web_pom", "api_contract"),
        pinned_keys=pinned,
        cursor=fresh_cursor,
        inbox=inbox,
        now_utc="2026-12-23T04:00:00Z",
        node_bin=node_bin,
    )
    assert batch.accepted == 2
    assert inbox.load_cursor("community", "9001", "web_pom").sequence == 2
    assert inbox.load_cursor("community", "9001", "api_contract").sequence == 2

    # Duplicate JSON keys in domain pack rejected before staging
    dup_pack = b'{"schema":1,"domain":"web_pom","cards":[],"cards":[]}'
    with pytest.raises(ValueError, match="duplicate"):
        inbox.stage_pack(
            "web_pom", dup_pack, expected_sha256=hashlib.sha256(dup_pack).hexdigest(),
            sequence=3, expires_utc="2027-01-01T00:00:00Z",
        )
