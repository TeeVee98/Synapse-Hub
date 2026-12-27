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


def _seed_fake_engine(engine_dir: Path, payload: bytes = b"fake-worker-bytes") -> Path:
    import os

    engine_dir.mkdir(parents=True, exist_ok=True)
    worker_name = "qa-engine.exe" if os.name == "nt" else "qa-engine"
    worker = engine_dir / worker_name
    worker.write_bytes(payload)
    (engine_dir / "helper.txt").write_text("asset", encoding="utf-8")
    return worker


def test_m1_positive_identity_double_move_unicode_and_portable_launcher(tmp_path):
    import shutil
    from desktop import package

    engine = tmp_path / "stage" / "engine"
    _seed_fake_engine(engine)
    identity = package.write_identity(engine)

    for key in (
        "commit", "source_delta", "studio", "rust", "frontend", "hub",
        "platform", "arch", "python", "pyinstaller", "dependencies",
        "ui", "worker_sha256", "helpers", "files",
    ):
        assert key in identity, f"Missing identity key: {key}"
    assert len(identity["commit"]) == 40
    assert len(identity["source_delta"]) == 64
    assert len(identity["worker_sha256"]) == 64
    assert (engine / "bundle-identity.json").is_file()
    raw_manifest = (engine / "bundle-identity.json").read_bytes()
    assert not raw_manifest.startswith(b"\xef\xbb\xbf")
    assert "bundle-identity.json" not in identity["files"]
    assert "helper.txt" in identity["files"]
    for lock_key in (
        "package-lock.json", "src-tauri/Cargo.lock",
        "requirements.txt", "watchdog-requirements.txt", "pyinstaller.lock",
    ):
        assert lock_key in identity["dependencies"]
        assert len(identity["dependencies"][lock_key]) == 64

    # Move engine twice including Vietnamese Unicode and spaced paths
    move1 = tmp_path / "Ki\u1ec3m th\u1eed QA 9.2" / "engine"
    move2 = tmp_path / "Di chuy\u1ec3n G\u00f3i 9.2" / "engine"
    move1.parent.mkdir(parents=True)
    shutil.move(str(engine), str(move1))
    verified1 = package.verify_identity(move1)
    assert verified1["worker_sha256"] == identity["worker_sha256"]

    move2.parent.mkdir(parents=True)
    shutil.move(str(move1), str(move2))
    verified2 = package.verify_identity(move2)
    assert verified2["files"] == identity["files"]

    # Portable relative launchers without developer drive paths or hardcoded bindings
    for plat, marker in (
        ("win32", "%~dp0"),
        ("darwin", 'dirname "$0"'),
        ("linux", 'dirname "$0"'),
    ):
        launcher = package.trial_launcher(plat)
        assert marker in launcher
        assert "SYNAPSE_HUB_" not in launcher
        assert "D:\\" not in launcher and "C:\\" not in launcher and "/Users/" not in launcher
        assert "Synapse-Studio" not in launcher


def test_m1_negative_tamper_mismatch_and_smoke_refuses_bad_worker(tmp_path, monkeypatch):
    import subprocess
    from desktop import package

    engine = tmp_path / "engine"
    worker = _seed_fake_engine(engine, b"trusted-worker")
    package.write_identity(engine)

    # Extra unexpected file detected
    extra = engine / "extra.dll"
    extra.write_bytes(b"sneaky")
    with pytest.raises(ValueError, match="mismatch"):
        package.verify_identity(engine)
    extra.unlink()

    # Deleted dependency file detected
    helper = engine / "helper.txt"
    helper.unlink()
    with pytest.raises(ValueError, match="mismatch"):
        package.verify_identity(engine)
    helper.write_text("asset", encoding="utf-8")

    # Tampered worker detected
    worker.write_bytes(b"tampered-worker")
    with pytest.raises(ValueError, match="mismatch"):
        package.verify_identity(engine)

    # smoke_test_frozen_worker refuses mismatched worker BEFORE spawning
    spawned = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: spawned.append(a))
    with pytest.raises(ValueError, match="mismatch"):
        package.smoke_test_frozen_worker(worker)
    assert spawned == []

    # Corrupt JSON manifest rejected
    (engine / "bundle-identity.json").write_text("{corrupt", encoding="utf-8")
    with pytest.raises(ValueError):
        package.verify_identity(engine)


def test_m1_boundary_empty_and_symlink_worker_rejected(tmp_path, monkeypatch):
    from desktop import package

    empty_engine = tmp_path / "empty-engine"
    _seed_fake_engine(empty_engine, b"")
    with pytest.raises(ValueError, match="empty|Missing"):
        package.write_identity(empty_engine)

    missing_engine = tmp_path / "missing-engine"
    missing_engine.mkdir()
    with pytest.raises(ValueError, match="empty|Missing"):
        package.write_identity(missing_engine)

    sym_engine = tmp_path / "sym-engine"
    sym_worker = _seed_fake_engine(sym_engine, b"data")
    orig_is_symlink = Path.is_symlink

    def fake_symlink(self):
        if self == sym_worker:
            return True
        return orig_is_symlink(self)

    monkeypatch.setattr(Path, "is_symlink", fake_symlink)
    with pytest.raises(ValueError, match="symlink|Missing|empty"):
        package.write_identity(sym_engine)

    monkeypatch.setattr(Path, "is_symlink", orig_is_symlink)
    package.write_identity(sym_engine)
    monkeypatch.setattr(Path, "is_symlink", fake_symlink)
    with pytest.raises(ValueError, match="mismatch|symlink"):
        package.verify_identity(sym_engine)


def test_m1_cli_verify_engine_and_distribution_manifest(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys
    from desktop import package

    engine = tmp_path / "cli-engine"
    worker = _seed_fake_engine(engine, b"cli-worker")
    expected = package.write_identity(engine)

    pkg_py = Path(package.__file__)
    ok = subprocess.run(
        [sys.executable, str(pkg_py), "--verify-engine", str(engine)],
        capture_output=True, text=True, check=False,
    )
    assert ok.returncode == 0, ok.stderr
    parsed = json.loads(ok.stdout)
    assert parsed["worker_sha256"] == expected["worker_sha256"]

    worker.write_bytes(b"corrupted")
    bad = subprocess.run(
        [sys.executable, str(pkg_py), "--verify-engine", str(engine)],
        capture_output=True, text=True, check=False,
    )
    assert bad.returncode != 0

    # write_distribution emits distribution.json and relative launcher
    host = tmp_path / "host"
    rel_engine = host / "engine"
    _seed_fake_engine(rel_engine, b"dist-worker")
    dist_id = package.write_identity(rel_engine)
    target = host / "target"
    bundle_dir = target / "release" / "bundle"
    bundle_dir.mkdir(parents=True)
    if sys.platform == "darwin":
        mac_engine = bundle_dir / "macos" / "Synapse Studio.app" / "Contents" / "Resources" / "engine"
        mac_engine.mkdir(parents=True)
        for item in rel_engine.iterdir():
            (mac_engine / item.name).write_bytes(item.read_bytes())
    (bundle_dir / "artifact.bin").write_bytes(b"installer-bytes")
    monkeypatch.setattr(package, "HOST", host)
    monkeypatch.setenv("CARGO_TARGET_DIR", str(target))

    dist = package.write_distribution("nsis" if os.name == "nt" else "app")
    assert dist["identity"]["worker_sha256"] == dist_id["worker_sha256"]
    assert "Windows x64" in dist["supported_matrix"]
    assert "macOS" in dist["supported_matrix"]
    assert "Linux" in dist["supported_matrix"]
    assert "HOLD" in dist["qualification"]
    assert "artifact.bin" in dist["artifacts"]
    assert (bundle_dir / "distribution.json").is_file()
    launcher_dir = (bundle_dir / "macos") if sys.platform == "darwin" else (target / "release")
    launcher_file = launcher_dir / ("Start-Studio-Release.cmd" if os.name == "nt" else "Start-Studio-Release")
    assert launcher_file.is_file()
    assert "SYNAPSE_HUB_" not in launcher_file.read_text(encoding="utf-8")


def test_studio_m3_phase_a_vocabulary_placeholders_duplicates_and_diacritics():
    """Studio Phase A M3: verify EN/VI key parity, matching placeholders, zero duplicate VI keys, and UTF-8 No BOM."""
    import re
    from desktop import package

    repo_root = Path(__file__).resolve().parent.parent.parent
    en_path = repo_root / "desktop/ui/en.js"
    vi_path = repo_root / "desktop/strings.vi.md"
    assert not en_path.read_bytes().startswith(b"\xef\xbb\xbf")
    assert not vi_path.read_bytes().startswith(b"\xef\xbb\xbf")

    en_text = en_path.read_text(encoding="utf-8")
    vi_text = vi_path.read_text(encoding="utf-8")

    # Parse EN object literals conservatively via regex for quoted key/value pairs
    en_entries = dict(re.findall(r'^\s*"([A-Za-z0-9_]+)"\s*:\s*"((?:\\.|[^"\\])*)"', en_text, re.MULTILINE))
    vi_rows = re.findall(r"^\|\s*([A-Za-z0-9_]+)\s*\|\s*(.+?)\s*\|\s*$", vi_text, re.MULTILINE)
    vi_keys = [k for k, _ in vi_rows if k != "Key"]
    assert len(vi_keys) == len(set(vi_keys)), f"Duplicate VI keys found: {[k for k in vi_keys if vi_keys.count(k) > 1]}"
    vi_entries = {k: v for k, v in vi_rows if k != "Key"}

    required_m3 = (
        "coverageUntested",
        "coverageProposed",
        "coverageReviewed",
        "coverageStale",
        "coveragePassedUnconfirmed",
        "oraclePresent",
        "noLinkedCases",
        "requirementSaved",
        "suiteSaved",
        "caseName",
        "addStep",
        "priorityLabel",
        "finishAttempt",
        "clearSearch",
        "skillLimitReached",
        "backToList",
        "splitReset",
        "evidenceUnconfirmed",
        "discardEditsTitle",
        "buildLabel",
        "stepListLabel",
    )
    for key in required_m3:
        assert key in en_entries and en_entries[key].strip(), f"Missing EN key: {key}"
        assert key in vi_entries and vi_entries[key].strip(), f"Missing VI key: {key}"
        assert any(ord(ch) > 127 for ch in vi_entries[key]), f"VI key lacks diacritics: {key}={vi_entries[key]!r}"

    # Verify placeholder parity across every shared key
    ph_re = re.compile(r"\{[a-zA-Z0-9_]+\}")
    for key, en_val in en_entries.items():
        if key in vi_entries:
            assert set(ph_re.findall(en_val)) == set(ph_re.findall(vi_entries[key])), f"Placeholder mismatch for {key}"
    assert "{id}" in en_entries["requirementSaved"] and "{id}" in vi_entries["requirementSaved"]
    assert "{name}" in en_entries["suiteSaved"] and "{name}" in vi_entries["suiteSaved"]
    assert package.validate_locale_parity(en_path, vi_path) == []


def test_m54_positive_distribution_rehearsal_verified_tamper_upgrade_downgrade(tmp_path):
    """M54 positive: clean engine passes verify_identity, tampered rejected, vault preserved on upgrade/downgrade."""
    from dataclasses import FrozenInstanceError
    from desktop import package

    clean_eng = tmp_path / "clean_eng"
    _seed_fake_engine(clean_eng, b"release-worker")
    package.write_identity(clean_eng)

    tampered_eng = tmp_path / "tampered_eng"
    t_worker = _seed_fake_engine(tampered_eng, b"release-worker")
    package.write_identity(tampered_eng)
    t_worker.write_bytes(b"corrupted-worker")

    proof = package.rehearse_distribution_install(
        clean_eng,
        candidate_sha="sha-54",
        evidence_digest="e" * 64,
        host_signatures={"windows_x64": "signed", "macos_arm64": "notarized"},
        tampered_engine_dir=tampered_eng,
        vault_history=("case-1", "attempt-1"),
        restored_after_upgrade=("case-1", "attempt-1", "attempt-2"),
        restored_after_downgrade=("case-1", "attempt-1"),
    )
    assert isinstance(proof, package.InstallProof)
    dflt_ip = package.InstallProof("c", "e", "hold", 0)
    assert dflt_ip.tampered_rejected is False
    assert dflt_ip.upgrade_ok is False
    assert dflt_ip.downgrade_ok is False
    assert dflt_ip.unsigned_labeled is True
    with pytest.raises(FrozenInstanceError):
        proof.verified_hosts = 9  # type: ignore[misc]
    assert proof.status == "verified"
    assert proof.verified_hosts == 2
    assert proof.tampered_rejected is True
    assert proof.upgrade_ok is True
    assert proof.downgrade_ok is True
    assert proof.unsigned_labeled is True
    assert proof.signature_states == {"windows_x64": "signed", "macos_arm64": "notarized"}
    assert proof.hold_reasons == ()


def test_m54_negative_unapproved_publish_tamper_accepted_and_lost_history(tmp_path):
    """M54 negative: unapproved publish blocked; unrejected tamper, lost history, and invalid engine hold."""
    from desktop import package

    clean_eng = tmp_path / "clean_neg"
    _seed_fake_engine(clean_eng, b"ok-worker")
    package.write_identity(clean_eng)

    blocked = package.rehearse_distribution_install(
        clean_eng,
        candidate_sha="s",
        evidence_digest="f" * 64,
        allow_unapproved_publish=True,
    )
    assert blocked.status == "blocked_publish"
    assert blocked.verified_hosts == 0
    assert "unapproved_publish_blocked" in blocked.hold_reasons

    bad_tamper = tmp_path / "actually_clean"
    _seed_fake_engine(bad_tamper, b"ok-worker")
    package.write_identity(bad_tamper)

    lost = package.rehearse_distribution_install(
        clean_eng,
        candidate_sha="s",
        evidence_digest="f" * 64,
        host_signatures={"windows_x64": "unsigned"},
        tampered_engine_dir=bad_tamper,
        vault_history=("case-1", "case-2"),
        restored_after_upgrade=("case-1",),
        restored_after_downgrade=(),
    )
    assert lost.status == "hold"
    assert lost.verified_hosts == 0
    assert lost.tampered_rejected is False
    assert lost.upgrade_ok is False
    assert lost.downgrade_ok is False
    assert lost.unsigned_labeled is True
    assert "tampered_package_not_rejected" in lost.hold_reasons
    assert "upgrade_history_lost" in lost.hold_reasons
    assert "downgrade_history_lost" in lost.hold_reasons
    assert "unsigned_candidate" in lost.hold_reasons


def test_m54_boundary_corrupt_engine_and_empty_vault_history(tmp_path):
    """M54 boundary: corrupt engine fails closed; empty vault history marks upgrade/downgrade False."""
    from desktop import package

    broken = tmp_path / "broken_eng"
    broken.mkdir()
    proof = package.rehearse_distribution_install(
        broken,
        candidate_sha="s",
        evidence_digest="0" * 64,
        host_signatures={"windows_x64": "signed"},
        vault_history=("c1",),
        restored_after_upgrade=("c1",),
        restored_after_downgrade=("c1",),
    )
    assert proof.status == "hold"
    assert proof.verified_hosts == 0
    assert proof.upgrade_ok is True
    assert proof.downgrade_ok is True
    assert "engine_identity_invalid" in proof.hold_reasons

    empty_hist = package.rehearse_distribution_install(
        broken,
        candidate_sha="s",
        evidence_digest="0" * 64,
        host_signatures={"windows_x64": "signed"},
    )
    assert empty_hist.upgrade_ok is False
    assert empty_hist.downgrade_ok is False


def test_m54_resilience_default_signature_label_and_blank_signature_flagged(tmp_path):
    """M54 resilience: default unsigned host stays explicitly labeled; blank signature sets unsigned_labeled=False."""
    from desktop import package

    eng = tmp_path / "res_eng"
    _seed_fake_engine(eng, b"res-worker")
    package.write_identity(eng)

    dflt = package.rehearse_distribution_install(eng, candidate_sha="s", evidence_digest="1" * 64)
    assert dflt.status == "hold"
    assert dflt.unsigned_labeled is True
    assert dflt.signature_states == {"windows_x64": "unsigned"}
    assert "unsigned_candidate" in dflt.hold_reasons

    blank = package.rehearse_distribution_install(
        eng,
        candidate_sha="s",
        evidence_digest="1" * 64,
        host_signatures={"windows_x64": "   "},
        vault_history=("c1",),
        restored_after_upgrade=("c1",),
        restored_after_downgrade=("c1",),
    )
    assert blank.status == "hold"
    assert blank.unsigned_labeled is False
    assert "unsigned_candidate" in blank.hold_reasons


def test_phase_b_locale_parity_and_staging(tmp_path):
    """Phase B M13-M32: verify EN/VI parity, required keys, no null literals, and BOM-free staging."""
    from desktop import package

    ui_dir = Path(package.__file__).resolve().parent / "ui"
    vi_md = Path(package.__file__).resolve().parent / "strings.vi.md"
    en_js = ui_dir / "en.js"

    mismatches = package.validate_locale_parity(en_js, vi_md)
    assert mismatches == [], f"Locale mismatches: {mismatches}"

    en_keys = package.parse_en_keys(en_js)
    vi_labels = package.parse_vi_labels(vi_md)
    assert len(en_keys) >= 595

    required = [
        "caseName",
        "priorityLabel",
        "copySuffix",
        "businessReviewTitle",
        "cuModeGuideTitle",
        "suiteNamePlaceholder",
        "cycleStagePlan",
        "cycleStatusOfflineReady",
        "retainedEvidence",
        "settingsStorageSection",
        "requirementId",
        "sourceAnchor",
        "checklistModalTitle",
        "savedBugDrafts",
        "createBugDraft",
        "advancedGovernance",
        "projectsAndSources",
        "saveStorageLimit",
        "filterFailedOnly",
        "skillsCoreTab",
    ]
    for key in required:
        assert key in en_keys, f"Missing EN key: {key}"
        assert key in vi_labels, f"Missing VI key: {key}"
        assert vi_labels[key].strip().lower() not in ("", "null", "undefined")

    staged = tmp_path / "staged-ui"
    package.stage_ui_fixture(staged)
    for rel in ("index.html", "vi.js", "en.js", "app.js", "studio.js", "cases.js", "runs.js"):
        raw = (staged / rel).read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), f"BOM detected in {rel}"
        raw.decode("utf-8")


def test_admin_renderer_handles_rejected_requests_and_sorted_ids():
    import subprocess

    subprocess.run(
        ["node", str(Path(__file__).with_name("studio_admin_contract.mjs"))],
        check=True, timeout=15,
    )
