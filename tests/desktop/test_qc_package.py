# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Distribution readiness, offline isolation, catalog parity, and BOM tests (M28)."""
import hashlib
import json
from pathlib import Path

import pytest


def test_isolated_profile_paths_with_spaces_and_zero_network(tmp_path, monkeypatch):
    from desktop import qc_store, service

    spaced_home = tmp_path / "Synapse QA Workbench Profile"
    spaced_vault = spaced_home / ".local/share/m23s-collector"
    spaced_vault.mkdir(mode=0o700, parents=True)
    monkeypatch.setenv("HOME", str(spaced_home))
    monkeypatch.setenv("LOCALAPPDATA", str(spaced_home))
    monkeypatch.setattr(service, "home", lambda: spaced_vault)

    # Full offline manual loop with zero AI CLI and zero network sockets
    caps = service.request(spaced_vault, {"op": "qc_capabilities"})
    assert caps["offline_only"] is True
    assert "qc_report_summary" in caps["enabled_ops"]
    assert "qc_report_export" in caps["enabled_ops"]

    prj = service.request(spaced_vault, {"op": "qc_project_save", "name": "Offline Pilot"})
    pid = prj["project_id"]
    case = service.request(
        spaced_vault,
        {
            "op": "qc_case_save",
            "project_id": pid,
            "case_id": "TC-OFF-1",
            "title": "Works offline",
            "steps": [{"ordinal": 1, "action": "Open screen", "expected": "Visible"}],
        },
    )
    assert case["status"] == "draft"
    qc_dir = qc_store.qc_root(spaced_vault)
    assert " " in str(qc_dir) and (qc_dir / "qc.sqlite3").is_file()
    assert not (spaced_vault / "qc.sqlite3").exists()

    with pytest.raises(PermissionError):
        service.offline("socket.connect", ())


def test_catalog_parity_and_utf8_no_bom_across_desktop_files():
    repo_root = Path(__file__).resolve().parent.parent.parent
    skills_index = json.loads((repo_root / "skills_index.json").read_text(encoding="utf-8"))
    skills_list = skills_index.get("skills", skills_index) if isinstance(skills_index, dict) else skills_index
    workflows = list((repo_root / ".agent/skills").glob("*/SKILL.md"))
    assert len(skills_list) >= 52
    assert len(workflows) >= 8

    # Check EN -> VI parity via deterministic package helper
    from desktop import package
    missing = package.validate_locale_parity(repo_root / "desktop/ui/en.js", repo_root / "desktop/strings.vi.md")
    assert missing == []

    # Check zero UTF-8 BOM across desktop source files
    for pattern in ("desktop/*.py", "desktop/ui/*.js", "desktop/ui/*.css", "desktop/ui/*.html", "desktop/src-tauri/src/*.rs"):
        for path in repo_root.glob(pattern):
            raw = path.read_bytes()
            assert not raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path}"


def test_backup_restore_preserves_upgrade_store_digest(tmp_path):
    from desktop import qc_store

    v1 = tmp_path / "install-v1"
    v2 = tmp_path / "install-v2"
    backup = tmp_path / "upgrade-backup"
    with qc_store.QCStore(v1) as store:
        pid = store.create_project("UpgradeCheck")
        c = store.save_case_draft(pid, "TC-U1", "Survives upgrade", (qc_store.StepDraft(1, "Step", "Exp"),))
        qc_store.approve_case(store, c, expected_revision=1, request_id="u-app-1")
    manifest = qc_store.backup_store(v1, backup)
    restored = qc_store.restore_store(backup, v2)
    assert manifest["files"] == restored["files"]
    with qc_store.QCStore(v2) as rstore:
        assert rstore.list_projects()[0]["name"] == "UpgradeCheck"
        db_sha = hashlib.sha256((qc_store.qc_root(v2) / "qc.sqlite3").read_bytes()).hexdigest()
        assert db_sha == manifest["files"]["qc.sqlite3"]


def test_release_smoke_roundtrip_validates_real_cells(tmp_path):
    from desktop import package, service
    vault = tmp_path / "QA profile"
    def call(payload):
        return service.request(vault, payload)

    pid = call({"op": "qc_project_save", "name": "QA"})["project_id"]
    assert package.check_retest_export(call, pid) == {"B1": "0/1", "B2": "1/1"}
