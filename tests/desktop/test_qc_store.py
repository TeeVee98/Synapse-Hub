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


def test_m3_positive_backup_restore_sealed_evidence_retest_and_backups_preserved(tmp_path):
    import hashlib
    from desktop import qc_runs, qc_store

    v1 = tmp_path / "profile-v1"
    v2 = tmp_path / "profile-v2"
    bkp = tmp_path / "bkp-1"
    evidence_bytes = b"screenshot-evidence-payload-v92"
    evidence_sha = hashlib.sha256(evidence_bytes).hexdigest()

    with qc_store.QCStore(v1) as store:
        pid = store.create_project("Payments")
        req = store.save_requirement_version(
            project_id=pid, external_id="REQ-1", doc_id="prd", doc_version="1.0",
            source_anchor="sec:1", title="Tax calculation", body="Apply 8% VAT accurately",
        )
        draft = store.save_case_draft(
            pid, "TC-VAT-1", "Verify VAT",
            (qc_store.StepDraft(1, "Checkout", "VAT equals 8%"),),
            requirement_refs=("REQ-1",),
        )
        qc_store.approve_case(store, draft, expected_revision=1, request_id="m3-app")
        run = qc_runs.start_manual(store, pid, [("TC-VAT-1", 1)], "B1", "qa", request_id="m3-run")
        rid = run["run_id"]
        aid_b1 = run["attempts"][0]["attempt_id"]
        qc_runs.append_step(store, rid, aid_b1, 1, "Wrong VAT", "failed", 1, "m3-s1", reason="Bug")
        qc_runs.finish_attempt(store, rid, aid_b1, 2, "m3-f1", reason="Failed B1")
        staged = store.staging_dir / "proof.bin"
        staged.write_bytes(evidence_bytes)
        ref = qc_runs.attach_evidence(store, pid, aid_b1, "proof.bin", expected_digest=evidence_sha)
        aid_b2 = qc_runs.retest_attempt(store, rid, aid_b1, "B2", request_id="m3-rt").attempt_id
        qc_runs.append_step(store, rid, aid_b2, 1, "VAT 8% shown", "passed", 1, "m3-s2")
        qc_runs.finish_attempt(store, rid, aid_b2, 2, "m3-f2", reason="Fixed B2")

        assert store.read_evidence(pid, aid_b1, ref.access_ref) == evidence_bytes
        req_id = req["content_digest"]

    manifest = qc_store.backup_store(v1, bkp)
    # Seed an existing store with a saved backup snapshot that must survive restore over v2
    with qc_store.QCStore(v2) as existing:
        existing.create_project("OldProject")
        old_bkp_dir = existing.root / "backups" / "keep-me"
        old_bkp_dir.mkdir(parents=True)
        (old_bkp_dir / "note.txt").write_text("keep", encoding="utf-8")

    restored = qc_store.restore_store(bkp, v2)
    assert restored["files"] == manifest["files"]
    assert (qc_store.qc_root(v2) / "backups" / "keep-me" / "note.txt").read_text(encoding="utf-8") == "keep"

    with qc_store.QCStore(v2) as rstore:
        projects = rstore.list_projects()
        assert len(projects) == 1 and projects[0]["project_id"] == pid
        assert rstore.list_requirements(pid)[0]["content_digest"] == req_id
        rev = rstore.get_case_revision(pid, "TC-VAT-1", 1)
        assert rev.status == "approved" and rev.steps[0].expected == "VAT equals 8%"
        r_data = qc_runs.get_run(rstore, rid)
        by_id = {a["attempt_id"]: a for a in r_data["attempts"]}
        assert by_id[aid_b1]["build_id"] == "B1" and by_id[aid_b1]["result"] == "failed"
        assert by_id[aid_b2]["build_id"] == "B2" and by_id[aid_b2]["parent_id"] == aid_b1
        assert rstore.read_evidence(pid, aid_b1, ref.access_ref) == evidence_bytes


def test_m3_negative_corrupt_db_wrong_key_corrupt_evidence_and_interrupted_restore(tmp_path, monkeypatch):
    import hashlib
    import json
    import secrets
    from desktop import qc_runs, qc_store

    def _rewrite_manifest(bkp_dir: Path, rel: str, data: bytes) -> None:
        (bkp_dir / rel).write_bytes(data)
        mp = bkp_dir / "manifest.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        m["files"][rel] = hashlib.sha256(data).hexdigest()
        mp.write_text(json.dumps(m), encoding="utf-8")

    src = tmp_path / "src"
    target = tmp_path / "target"
    with qc_store.QCStore(src) as store:
        pid = store.create_project("Integrity")
        draft = store.save_case_draft(pid, "TC-1", "Check", (qc_store.StepDraft(1, "Act", "Exp"),))
        qc_store.approve_case(store, draft, expected_revision=1, request_id="m3n-app")
        run = qc_runs.start_manual(store, pid, [("TC-1", 1)], "B1", "qa", request_id="m3n-run")
        aid = run["attempts"][0]["attempt_id"]
        staged = store.staging_dir / "ev.bin"
        ev_bytes = b"sealed-proof-bytes"
        staged.write_bytes(ev_bytes)
        ref = qc_runs.attach_evidence(store, pid, aid, "ev.bin", expected_digest=hashlib.sha256(ev_bytes).hexdigest())

    # Seed usable vault in target that must survive every failed restore
    with qc_store.QCStore(target) as tstore:
        good_pid = tstore.create_project("LastUsableVault")

    # (a) Corrupt SQLite bytes with matching manifest SHA-256
    bkp_db = tmp_path / "bkp-corrupt-db"
    qc_store.backup_store(src, bkp_db)
    _rewrite_manifest(bkp_db, "qc.sqlite3", b"NOT-A-VALID-SQLITE-DATABASE")
    with pytest.raises(qc_store.ValidationError, match="database|corrupt|invalid|integrity"):
        qc_store.restore_store(bkp_db, target)
    with qc_store.QCStore(target) as tstore:
        assert tstore.list_projects()[0]["project_id"] == good_pid

    # (b) Wrong-profile 32-byte key with matching manifest SHA-256
    bkp_key = tmp_path / "bkp-wrong-key"
    qc_store.backup_store(src, bkp_key)
    _rewrite_manifest(bkp_key, "qc.key", secrets.token_bytes(32))
    with pytest.raises(qc_store.ValidationError):
        qc_store.restore_store(bkp_key, target)
    with qc_store.QCStore(target) as tstore:
        assert tstore.list_projects()[0]["project_id"] == good_pid

    # (c) Corrupted sealed attachment ciphertext with matching manifest SHA-256
    bkp_ev = tmp_path / "bkp-corrupt-ev"
    qc_store.backup_store(src, bkp_ev)
    _rewrite_manifest(bkp_ev, f"attachments/{ref.access_ref}", b"corrupted-ciphertext")
    with pytest.raises(qc_store.ValidationError):
        qc_store.restore_store(bkp_ev, target)
    with qc_store.QCStore(target) as tstore:
        assert tstore.list_projects()[0]["project_id"] == good_pid

    # (d) Interrupted mid-promotion rename rolls back cleanly to last usable vault
    bkp_ok = tmp_path / "bkp-ok"
    qc_store.backup_store(src, bkp_ok)
    orig_rename = Path.rename
    target_qc = qc_store.qc_root(target)

    def _fail_promote(self, dst):
        if Path(dst) == target_qc and self.name == "store":
            raise OSError("Simulated power loss during promotion")
        return orig_rename(self, dst)

    monkeypatch.setattr(Path, "rename", _fail_promote)
    with pytest.raises(OSError, match="Simulated"):
        qc_store.restore_store(bkp_ok, target)
    monkeypatch.setattr(Path, "rename", orig_rename)
    with qc_store.QCStore(target) as tstore:
        assert tstore.list_projects()[0]["project_id"] == good_pid


def test_m3_boundary_bad_key_length_missing_manifest_and_read_evidence_guards(tmp_path):
    import hashlib
    import json
    from desktop import qc_store

    # 16-byte key rejected on restore
    src = tmp_path / "b-src"
    target = tmp_path / "b-dst"
    with qc_store.QCStore(src) as store:
        pid = store.create_project("Empty")
        assert store.list_projects()[0]["project_id"] == pid
    bkp = tmp_path / "b-bkp"
    qc_store.backup_store(src, bkp)
    short_key = b"k" * 16
    (bkp / "qc.key").write_bytes(short_key)
    m = json.loads((bkp / "manifest.json").read_text(encoding="utf-8"))
    m["files"]["qc.key"] = hashlib.sha256(short_key).hexdigest()
    (bkp / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(qc_store.ValidationError, match="key"):
        qc_store.restore_store(bkp, target)

    # read_evidence rejects missing/legacy/traversal names
    with qc_store.QCStore(src) as store:
        for bad_ref in ("../escape.sealed", "missing.sealed", "legacy.png"):
            with pytest.raises(qc_store.ValidationError):
                store.read_evidence(pid, "att-1", bad_ref)


def test_m3_resilience_restore_legacy_backup_upgrades_additively(tmp_path):
    import hashlib
    import json
    import sqlite3
    from desktop import qc_store

    v1 = tmp_path / "mig-v1"
    v2 = tmp_path / "mig-v2"
    bkp = tmp_path / "mig-bkp"
    with qc_store.QCStore(v1) as store:
        pid = store.create_project("LegacyMig")
        db = store._require_conn()
        db.execute("INSERT INTO runs VALUES ('r1', ?, NULL, 'B1', 'qa', 'finished', 1, 't', 't')", (pid,))
        db.execute(
            "INSERT INTO attempts(attempt_id,run_id,project_id,case_id,case_revision,"
            "parent_id,result,reason,created_at,updated_at) VALUES ('a1','r1',?,'tc',1,NULL,'failed','err','t','t')",
            (pid,),
        )
    qc_store.backup_store(v1, bkp)
    # Strip build_id and build_origin inside backup DB to emulate pre-migration snapshot
    db_file = bkp / "qc.sqlite3"
    conn = sqlite3.connect(db_file)
    conn.execute("ALTER TABLE attempts RENAME TO attempts_new")
    conn.execute(
        "CREATE TABLE attempts AS SELECT attempt_id,run_id,project_id,case_id,case_revision,"
        "parent_id,result,reason,row_version,created_at,updated_at FROM attempts_new"
    )
    conn.execute("DROP TABLE attempts_new")
    conn.commit()
    conn.close()
    mp = bkp / "manifest.json"
    m = json.loads(mp.read_text(encoding="utf-8"))
    m["files"]["qc.sqlite3"] = hashlib.sha256(db_file.read_bytes()).hexdigest()
    mp.write_text(json.dumps(m), encoding="utf-8")

    qc_store.restore_store(bkp, v2)
    with qc_store.QCStore(v2) as rstore:
        row = rstore._require_conn().execute("SELECT build_id, build_origin FROM attempts WHERE attempt_id='a1'").fetchone()
        assert (row["build_id"], row["build_origin"]) == ("B1", "run")


def test_m3_mutation_guards_symlinks_size_and_backup_permissions(tmp_path, monkeypatch):
    import hashlib
    import os
    from desktop import qc_runs, qc_store

    v1 = tmp_path / "mg-v1"
    v2 = tmp_path / "mg-v2"
    bkp = tmp_path / "mg-bkp"
    # 3 MiB attachment produces > 2.5 MiB sealed ciphertext (kills MAX_ATTACHMENT_BYTES // 2 mutant)
    large_bytes = b"A" * (3 * 1024 * 1024)
    large_sha = hashlib.sha256(large_bytes).hexdigest()

    with qc_store.QCStore(v1) as store:
        pid = store.create_project("LargeEv")
        draft = store.save_case_draft(pid, "TC-L", "Large", (qc_store.StepDraft(1, "A", "E"),))
        qc_store.approve_case(store, draft, expected_revision=1, request_id="mg-app")
        run = qc_runs.start_manual(store, pid, [("TC-L", 1)], "B1", "qa", request_id="mg-run")
        aid = run["attempts"][0]["attempt_id"]
        staged = store.staging_dir / "large.bin"
        staged.write_bytes(large_bytes)
        ref = qc_runs.attach_evidence(store, pid, aid, "large.bin", expected_digest=large_sha)
        assert len(store.read_evidence(pid, aid, ref.access_ref)) == len(large_bytes)

        # Symlinked evidence file rejected (kills or -> and mutant)
        ev_file = store.attachments_dir / ref.access_ref
        orig_is_symlink = Path.is_symlink
        monkeypatch.setattr(Path, "is_symlink", lambda self: True if self == ev_file else orig_is_symlink(self))
        with pytest.raises(qc_store.ValidationError, match="Invalid evidence"):
            store.read_evidence(pid, aid, ref.access_ref)
        monkeypatch.setattr(Path, "is_symlink", orig_is_symlink)

    # Seed v2 with empty backups/ dir and verify _promotion_lock uses wait=True & chmod is invoked
    qc_store.backup_store(v1, bkp)
    with qc_store.QCStore(v2) as existing:
        existing.create_project("Old")
        (existing.root / "backups").mkdir(parents=True)
        # Symlinked backups/ must be skipped cleanly without raising
        orig_is_symlink = Path.is_symlink
        bdir = existing.root / "backups"
        monkeypatch.setattr(Path, "is_symlink", lambda self: True if self == bdir else orig_is_symlink(self))
        stage_probe = tmp_path / "stage-probe"
        stage_probe.mkdir()
        qc_store._preserve_backups(existing.root, stage_probe)
        assert not (stage_probe / "backups").exists()
        monkeypatch.setattr(Path, "is_symlink", orig_is_symlink)
        (bdir / "top.txt").write_text("saved", encoding="utf-8")

    seen_wait = []
    orig_locked = qc_store.locked
    def _spy_locked(root, wait=False):
        seen_wait.append(wait)
        return orig_locked(root, wait=wait)

    chmod_calls = []
    orig_chmod = os.chmod
    def _spy_chmod(path, mode):
        chmod_calls.append((str(path), mode))
        return orig_chmod(path, mode)

    monkeypatch.setattr(qc_store, "locked", _spy_locked)
    monkeypatch.setattr(os, "chmod", _spy_chmod)
    qc_store.restore_store(bkp, v2)
    assert seen_wait == [True]
    assert any(p.endswith("top.txt") and m == 0o600 for p, m in chmod_calls)
    assert (qc_store.qc_root(v2) / "backups" / "top.txt").read_text(encoding="utf-8") == "saved"

    # Symlinked qc.key inside staged backup rejected (kills MUT-0018)
    stage_bad = tmp_path / "stage-bad"
    stage_bad.mkdir()
    key_bad = stage_bad / "qc.key"
    key_bad.write_bytes(b"k" * 32)
    orig_is_symlink = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda self: True if self == key_bad else orig_is_symlink(self))
    with pytest.raises(qc_store.ValidationError, match="key"):
        qc_store._verify_staged_backup(stage_bad)
