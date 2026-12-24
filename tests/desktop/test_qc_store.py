# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Behavioral and boundary tests for desktop/qc_store.py."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3

import pytest


def _seed_vault_sentinel(root: Path) -> tuple[Path, bytes]:
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    private = root / "private"
    private.mkdir(mode=0o700, exist_ok=True)
    db = private / "observations.sqlite3"
    content = b"M23S_SENTINEL_UNTOUCHED_BYTES_0123456789"
    db.write_bytes(content)
    os.chmod(db, 0o600)
    return db, hashlib.sha256(content).hexdigest().encode()


def test_store_isolation_versioning_immutability_and_idempotency(tmp_path):
    from dataclasses import FrozenInstanceError
    from desktop import qc_store

    vault = tmp_path / "vault"
    sentinel_db, sentinel_sha = _seed_vault_sentinel(vault)

    qc_dir = qc_store.qc_root(vault)
    assert qc_dir == tmp_path / "vault-qc"
    assert qc_dir != vault

    scope_obj = qc_store.WorkScope("p", "b1", "local", 1)
    step_obj = qc_store.StepDraft(1, "act", "exp")
    with pytest.raises(FrozenInstanceError):
        scope_obj.project_id = "other"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        step_obj.action = "other"  # type: ignore[misc]

    with qc_store.QCStore(vault) as store:
        assert store.conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert store.conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert (qc_dir / "qc.key").stat().st_size == 32
        p1 = store.create_project("Checkout")
        p2 = store.create_project("Checkout")
        assert p1 != p2
        assert len(store.list_projects()) == 2

        req = store.save_requirement_version(
            project_id=p1,
            external_id="AC-01",
            doc_id="spec-v1",
            doc_version="1.0",
            source_anchor="p:1",
            title="Valid coupon",
            body="Coupon SAVE10 applies 10% discount",
        )
        assert req["content_digest"]

        draft_v1 = store.save_case_draft(
            project_id=p1,
            case_id="TC-01",
            title="Apply valid coupon",
            steps=(
                qc_store.StepDraft(1, "Enter SAVE10", "Input shows SAVE10", "coupon_valid"),
                qc_store.StepDraft(2, "Submit order", "Discount 10% applied", None),
            ),
            requirement_refs=("AC-01",),
            preconditions="Cart has 1 item",
            test_data="SAVE10",
            priority="P0",
            author="qa",
        )
        assert draft_v1.status == "draft"
        assert draft_v1.revision == 1
        assert isinstance(draft_v1, qc_store.CaseRevision)
        with pytest.raises(FrozenInstanceError):
            draft_v1.status = "approved"  # type: ignore[misc]

        approved_v1 = qc_store.approve_case(store, draft_v1, expected_revision=1, request_id="req-approve-1")
        assert approved_v1.status == "approved"
        assert approved_v1.revision == 1

        # Idempotent replay returns same result without bumping version
        replay = qc_store.approve_case(store, draft_v1, expected_revision=1, request_id="req-approve-1")
        assert replay == approved_v1

        # Editing an approved case creates a NEW draft revision; revision 1 remains immutable
        draft_v2 = store.save_case_draft(
            project_id=p1,
            case_id="TC-01",
            title="Apply valid coupon updated",
            steps=(qc_store.StepDraft(1, "Enter SAVE10 and apply", "Total reduced by 10%", None),),
            requirement_refs=("AC-01",),
        )
        assert draft_v2.revision == 2
        assert draft_v2.status == "draft"
        persisted_v1 = store.get_case_revision(p1, "TC-01", 1)
        assert persisted_v1.status == "approved"
        assert len(persisted_v1.steps) == 2

        # Archive sets tombstone without deleting row
        store.archive_case(p1, "TC-01", 2, expected_row_version=1, request_id="req-arch-2")
        archived_v2 = store.get_case_revision(p1, "TC-01", 2)
        assert archived_v2.status == "archived"

        # Suites and links
        store.save_suite(p1, "suite-smoke", "Smoke", [("TC-01", 1)])
        suites = store.list_suites(p1)
        assert len(suites) == 1 and suites[0]["cases"] == [{"case_id": "TC-01", "case_revision": 1, "position": 0}]
        store.save_requirement_link(p1, "AC-01", "1.0", "p:1", req["content_digest"], "TC-01", 1, build_id="B1")
        assert len(store.list_links(p1)) == 1

        # Encrypted fields do not appear as plaintext inside qc.sqlite3
        raw_db_bytes = (qc_dir / "qc.sqlite3").read_bytes()
        assert b"Coupon SAVE10 applies 10% discount" not in raw_db_bytes
        assert b"Enter SAVE10" not in raw_db_bytes

        # Cross-record AAD isolation
        key = (qc_dir / "qc.key").read_bytes()
        row = store.conn.execute("SELECT body_enc FROM requirement_versions WHERE project_id = ?", (p1,)).fetchone()
        assert qc_store.decrypt(key, f"{p2}:requirement_versions:AC-01:1.0:p:1:body", row[0]) is None

    # Vault sentinel untouched byte-for-byte
    assert store.conn is None
    assert hashlib.sha256(sentinel_db.read_bytes()).hexdigest().encode() == sentinel_sha
    assert not (vault / "qc.sqlite3").exists()


def test_store_validation_conflicts_and_schema_guard(tmp_path):
    from desktop import qc_store

    vault = tmp_path / "vault"
    _seed_vault_sentinel(vault)
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Shop")
        empty_steps = store.save_case_draft(pid, "TC-EMPTY", "No steps", ())
        with pytest.raises(qc_store.ValidationError, match="steps"):
            qc_store.approve_case(store, empty_steps, expected_revision=1, request_id="r-empty")

        missing_expected = store.save_case_draft(
            pid,
            "TC-NO-EXP",
            "Missing expected",
            (qc_store.StepDraft(1, "Click button", "   ", None),),
        )
        with pytest.raises(qc_store.ValidationError, match="expected"):
            qc_store.approve_case(store, missing_expected, expected_revision=1, request_id="r-noexp")

        valid = store.save_case_draft(
            pid,
            "TC-OK",
            "Valid",
            (qc_store.StepDraft(1, "Click button", "Banner appears", None),),
        )
        with pytest.raises(qc_store.ConflictError):
            qc_store.approve_case(store, valid, expected_revision=99, request_id="r-stale")

        qc_store.approve_case(store, valid, expected_revision=1, request_id="r-ok")
        with pytest.raises(qc_store.ConflictError):
            qc_store.approve_case(store, valid, expected_revision=1, request_id="r-dup-approve")

        with pytest.raises(qc_store.ValidationError, match="request_id"):
            qc_store.approve_case(store, valid, expected_revision=2, request_id="")

        with pytest.raises(qc_store.ConflictError):
            store.archive_case(pid, "TC-OK", 1, expected_row_version=99, request_id="r-arch-stale")

        with pytest.raises(qc_store.ValidationError, match="project"):
            store.save_case_draft("missing-project", "TC-X", "Bad", ())

        with pytest.raises(qc_store.ValidationError, match="priority"):
            store.save_case_draft(pid, "TC-P", "Bad prio", (), priority="P9")

    # Simulate unsupported newer schema version -> fails closed without altering DB
    qc_db = qc_store.qc_root(vault) / "qc.sqlite3"
    conn = sqlite3.connect(qc_db)
    conn.execute("UPDATE meta SET value = '99' WHERE key = 'schema_version'")
    conn.commit()
    conn.close()
    before = hashlib.sha256(qc_db.read_bytes()).hexdigest()
    bad_store = qc_store.QCStore(vault)
    with pytest.raises(qc_store.ValidationError, match="schema.*99"):
        with bad_store:
            pass
    assert bad_store.conn is None
    assert hashlib.sha256(qc_db.read_bytes()).hexdigest() == before


def test_store_backup_restore_and_tamper_rejection(tmp_path):
    from desktop import qc_store

    vault = tmp_path / "vault"
    sentinel_db, sentinel_sha = _seed_vault_sentinel(vault)
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Billing")
        att_dir = qc_store.qc_root(vault) / "attachments"
        (att_dir / "proof.txt").write_bytes(b"evidence-bytes")
        os.chmod(att_dir / "proof.txt", 0o600)
        draft = store.save_case_draft(
            pid,
            "TC-B1",
            "Invoice total",
            (qc_store.StepDraft(1, "Open invoice", "Total equals 100", None),),
        )
        qc_store.approve_case(store, draft, expected_revision=1, request_id="b1")
        # Staging files must NOT be included in backup
        (qc_store.qc_root(vault) / "staging" / "temp.xlsx").write_bytes(b"transient")

    backup_dir = tmp_path / "backup"
    manifest = qc_store.backup_store(vault, backup_dir)
    assert manifest["schema_version"] == 1
    assert "attachments/proof.txt" in manifest["files"]
    assert not any("staging" in k for k in manifest["files"])

    fresh_vault = tmp_path / "fresh-vault"
    _seed_vault_sentinel(fresh_vault)
    restored = qc_store.restore_store(backup_dir, fresh_vault)
    assert restored["schema_version"] == 1
    with qc_store.QCStore(fresh_vault) as rstore:
        projects = rstore.list_projects()
        assert len(projects) == 1 and projects[0]["name"] == "Billing"
        rev = rstore.get_case_revision(projects[0]["project_id"], "TC-B1", 1)
        assert rev.status == "approved"
        assert (qc_store.qc_root(fresh_vault) / "attachments" / "proof.txt").read_bytes() == b"evidence-bytes"

    # Tampered backup must be rejected before overwriting target
    tampered_target = tmp_path / "tampered-vault"
    _seed_vault_sentinel(tampered_target)
    (backup_dir / "attachments" / "proof.txt").write_bytes(b"corrupted")
    with pytest.raises(qc_store.ValidationError, match="digest|checksum"):
        qc_store.restore_store(backup_dir, tampered_target)
    assert not (qc_store.qc_root(tampered_target) / "qc.sqlite3").exists()

    # Path traversal in manifest rejected
    bad_backup = tmp_path / "bad-backup"
    bad_backup.mkdir(mode=0o700)
    (bad_backup / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "files": {"../escape": "0" * 64}}),
        encoding="utf-8",
    )
    with pytest.raises(qc_store.ValidationError, match="path|invalid"):
        qc_store.restore_store(bad_backup, tampered_target)

    # Original vault sentinel untouched
    assert hashlib.sha256(sentinel_db.read_bytes()).hexdigest().encode() == sentinel_sha


def test_store_lock_and_symlink_protection(tmp_path, filesystem_alias):
    from desktop import qc_store

    vault = tmp_path / "vault"
    _seed_vault_sentinel(vault)
    with qc_store.QCStore(vault):
        with pytest.raises(BlockingIOError):
            with qc_store.QCStore(vault):
                pass

    # Symlink qc_root rejected
    evil_vault = tmp_path / "evil"
    _seed_vault_sentinel(evil_vault)
    real_dir = tmp_path / "real-target"
    real_dir.mkdir(mode=0o700)
    filesystem_alias((tmp_path / "evil-qc"), real_dir)
    with pytest.raises(Exception):
        with qc_store.QCStore(evil_vault):
            pass

    # Empty store listing boundary
    empty_vault = tmp_path / "empty"
    _seed_vault_sentinel(empty_vault)
    with qc_store.QCStore(empty_vault) as estore:
        assert estore.list_projects() == []
        assert estore.list_cases("none") == []
        assert estore.list_requirements("none") == []
        assert estore.list_suites("none") == []
        assert estore.list_links("none") == []


def test_boundary_legacy_attempt_build_migration(tmp_path):
    from desktop import qc_store
    vault = tmp_path / "legacy"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Legacy")
        db = store._require_conn()
        # Simulate an older writer that only knows the original attempt fields.
        db.execute("INSERT INTO runs VALUES ('r', ?, NULL, 'B1', 'qa', 'finished', 1, 't', 't')", (pid,))
        for aid, parent, note in [("a", None, "retest:B9"), ("b", "a", "Fixed in B2")]:
            db.execute("INSERT INTO attempts(attempt_id,run_id,project_id,case_id,case_revision,"
                       "parent_id,result,reason,created_at,updated_at) VALUES (?, 'r', ?, 'tc', 1, ?, 'failed', ?, 't','t')",
                       (aid, pid, parent, note))
    for _iteration in range(2):
        with qc_store.QCStore(vault) as store:
            rows = store._require_conn().execute(
                "SELECT build_id, build_origin, reason FROM attempts ORDER BY attempt_id")
            assert [tuple(row) for row in rows] == [
                ("B1", "run", "retest:B9"), (None, "unresolved", "Fixed in B2")]


def test_positive_existing_legacy_attempt_columns_added_atomically(tmp_path):
    import sqlite3
    from desktop import qc_store
    vault = tmp_path / "old"
    with qc_store.QCStore(vault) as store:
        path = store.db_path
    db = sqlite3.connect(path)
    try:
        db.execute("ALTER TABLE attempts RENAME TO archived_empty_attempts")
        db.execute("CREATE TABLE attempts AS SELECT attempt_id, run_id, parent_id, reason FROM archived_empty_attempts")
        db.commit()
    finally:
        db.close()
    with qc_store.QCStore(vault) as store:
        names = {row["name"] for row in store._require_conn().execute("PRAGMA table_info(attempts)")}
        assert {"build_id", "build_origin"} <= names
