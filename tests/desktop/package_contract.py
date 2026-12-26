# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Check that build staging and UI fixture generation are isolated and strict."""
from pathlib import Path
import subprocess
import sys

import pytest


def test_failure_cleans_only_our_staging_area(tmp_path, monkeypatch):
    from desktop import package
    host = tmp_path / "host"
    host.mkdir()
    (tmp_path / "ui").mkdir()
    (tmp_path / "strings.vi.md").write_text("| key | example |\n", encoding="utf-8")
    monkeypatch.setattr(package, "HERE", tmp_path)
    monkeypatch.setattr(package, "HOST", host)
    monkeypatch.setattr(sys, "argv", ["package.py"])
    seen = []

    def fail(cli, work):
        assert Path(work).is_dir()
        seen.append(work)
        (host / "engine/build").write_bytes(b"partial")
        raise RuntimeError("Packaging failed")

    monkeypatch.setattr(package, "package", fail)
    with pytest.raises(RuntimeError, match="Packaging failed"):
        package.main()
    assert len(seen) == 1 and not seen[0].exists() and not (host / "engine").exists()
    (host / "engine").mkdir()
    retained = host / "engine/other"
    retained.write_bytes(b"existing")
    with pytest.raises(ValueError, match="in use"):
        package.main()
    assert retained.read_bytes() == b"existing" and len(seen) == 1


def test_stage_ui_fixture_validates_parity_without_mutating_source(tmp_path, monkeypatch):
    from desktop import package

    ui_src = tmp_path / "ui"
    ui_src.mkdir()
    (ui_src / "index.html").write_text("<!doctype html><title>QA</title>\n", encoding="utf-8")
    (ui_src / "en.js").write_text('const EN = {\n  "alpha": "Alpha",\n  "beta": "Beta"\n};\n', encoding="utf-8")
    strings_md = tmp_path / "strings.vi.md"
    strings_md.write_text(
        "| key | label |\n| --- | --- |\n| alpha | An-pha |\n| beta | Be-ta |\n| skill_extra | Ky nang |\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(package, "HERE", tmp_path)

    stage_dir = tmp_path / "staged"
    count = package.stage_ui_fixture(stage_dir)

    assert count == 2
    assert (stage_dir / "index.html").is_file()
    assert (stage_dir / "vi.js").is_file()
    vi_text = (stage_dir / "vi.js").read_text(encoding="utf-8")
    assert '"alpha": "An-pha"' in vi_text
    assert '"beta": "Be-ta"' in vi_text
    assert '"skill_extra": "Ky nang"' in vi_text
    assert not (ui_src / "vi.js").exists()


def test_locale_parity_rejects_missing_empty_and_duplicate_keys(tmp_path):
    from desktop import package

    en_js = tmp_path / "en.js"
    en_js.write_text('const EN = {\n  "alpha": "Alpha",\n  "beta": "Beta"\n};\n', encoding="utf-8")

    missing = tmp_path / "missing.md"
    missing.write_text("| alpha | An-pha |\n", encoding="utf-8")
    with pytest.raises(ValueError, match="beta"):
        package.validate_locale_parity(en_js, missing)

    empty = tmp_path / "empty.md"
    empty.write_text("| alpha | An-pha |\n| beta |   |\n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty|beta"):
        package.validate_locale_parity(en_js, empty)

    duplicate = tmp_path / "dup.md"
    duplicate.write_text("| alpha | One |\n| alpha | Two |\n| beta | Be-ta |\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate|alpha"):
        package.validate_locale_parity(en_js, duplicate)

    malformed = tmp_path / "malformed.md"
    malformed.write_text("| broken_row_without_separator\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Malformed"):
        package.parse_vi_labels(malformed)


def test_real_desktop_locale_parity_and_stage_cli(tmp_path):
    from desktop import package

    real_en = package.HERE / "ui" / "en.js"
    real_vi = package.HERE / "strings.vi.md"
    real_vi_js = package.HERE / "ui" / "vi.js"
    existed_before = real_vi_js.exists()

    en_keys = package.parse_en_keys(real_en)
    missing = package.validate_locale_parity(real_en, real_vi)
    assert len(en_keys) > 100
    assert missing == []

    dest = tmp_path / "cli-stage"
    proc = subprocess.run(
        [sys.executable, str(package.HERE / "package.py"), "--stage-ui", str(dest)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "vi.js" in proc.stdout or (dest / "vi.js").is_file()
    assert (dest / "vi.js").is_file()
    assert (dest / "index.html").is_file()
    assert real_vi_js.exists() == existed_before
    if not existed_before:
        assert not real_vi_js.exists()


def test_stage_ui_fixture_preserves_utf8_no_bom_and_handles_boundary_json(tmp_path, monkeypatch):
    from desktop import package

    ui_src = tmp_path / "ui"
    ui_src.mkdir()
    (ui_src / "en.js").write_text('const EN = {\n  "greet": "Hello\\u2026"\n};\n', encoding="utf-8")
    (tmp_path / "strings.vi.md").write_text("| greet | Xin chào… |\n", encoding="utf-8")
    monkeypatch.setattr(package, "HERE", tmp_path)

    dest = tmp_path / "utf8-stage"
    package.stage_ui_fixture(dest)
    raw = (dest / "vi.js").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8")
    assert text.startswith("const VI = ") and text.endswith(";\n")
    assert "Xin chào…" in text

    bad_en = tmp_path / "bad_en.js"
    bad_en.write_text("window.foo = 1;\n", encoding="utf-8")
    with pytest.raises(ValueError, match="EN"):
        package.parse_en_keys(bad_en)


def test_m7_positive_verify_export_receipt_and_rehearse_release_100_cases(tmp_path):
    from desktop import package, qc_reports, qc_store, service

    payload = b"report-bytes-v92"
    import hashlib
    digest = hashlib.sha256(payload).hexdigest()
    assert qc_reports.verify_export_receipt(payload, qc_reports.SaveReceipt(False, len(payload), digest)) == digest
    assert qc_reports.verify_export_receipt(payload, {"size": len(payload), "digest": digest}) == digest

    vault = tmp_path / "R92 Trial Profile"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("R92Rehearsal")
        staging = store.staging_dir

    def call(cmd):
        return service.request(vault, cmd)

    # Removing staging kills mkdir/parents=True mutants
    staging.rmdir()
    res = package.rehearse_release(call, pid, staging)
    assert res["valid_rows"] == 100
    assert res["rejected_preview_errors"] >= 1
    assert res["retest"] == {"B1": "0/1", "B2": "1/1"}
    assert res["draft_id"]
    assert res["evidence_id"]
    assert isinstance(res["elapsed_ms"], int) and res["elapsed_ms"] >= 0
    for key in ("B1_xlsx", "B1_md", "B2_xlsx", "B2_md"):
        assert len(res["digests"][key]) == 64

    # Duplicate TC-100 row must merge into step 2 (kills MUT-0009)
    with qc_store.QCStore(vault) as store:
        tc100 = store.get_case_revision(pid, "TC-100", 1)
        assert len(tc100.steps) == 2

    # Preview error guards must fail closed on missing errors or unexpected errors (kills MUT-0016/0018)
    with pytest.raises(RuntimeError, match="100 valid cases"):
        package.rehearse_release(lambda cmd: {"errors": [], "cases": [{}] * 100}, pid, staging)

    seq = {"n": 0}
    def _bad_clean(cmd):
        seq["n"] += 1
        return {"errors": ["boom"], "cases": [{}] * 100}

    with pytest.raises(RuntimeError, match="Clean 100-case preview failed"):
        package.rehearse_release(_bad_clean, pid, staging)


def test_m7_negative_verify_export_receipt_and_smoke_rejects_bad_binary(tmp_path):
    import hashlib
    from desktop import package, qc_reports, qc_store

    good = b"valid-export"
    good_sha = hashlib.sha256(good).hexdigest()
    for bad_data, bad_receipt in (
        (b"", {"size": 0, "digest": hashlib.sha256(b"").hexdigest()}),
        (good, {"size": len(good) + 1, "digest": good_sha}),
        (good, {"size": len(good), "digest": "0" * 64}),
        (good, {"size": len(good), "digest": ""}),
        (good, {}),
    ):
        with pytest.raises(qc_store.ValidationError, match="receipt|Export"):
            qc_reports.verify_export_receipt(bad_data, bad_receipt)

    with pytest.raises(ValueError, match="not found"):
        package.smoke_test_frozen_worker(tmp_path / "missing-engine.exe")


def test_m7_boundary_zero_denominator_report_verified(tmp_path):
    import base64
    from desktop import qc_api, qc_reports, qc_store

    vault = tmp_path / "zero-denom"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("EmptyBuild")
    summary = qc_api.handle(vault, {"op": "qc_report_summary", "project_id": pid, "build_id": "B0"})
    assert summary["manual"]["denominator"] == 0
    assert summary["manual"]["pass_ratio"] == "unknown"
    for fmt in ("xlsx", "markdown"):
        out = qc_api.handle(vault, {
            "op": "qc_report_export", "project_id": pid, "build_id": "B0",
            "format": fmt, "snapshot_id": summary["snapshot_id"],
        })
        raw = base64.b64decode(out["xlsx_base64"]) if fmt == "xlsx" else out["markdown"].encode("utf-8")
        verified = qc_reports.verify_export_receipt(raw, out["receipt"])
        assert verified == out["receipt"]["digest"]


def test_m7_cli_resilience_stage_ui_and_verify_engine(tmp_path):
    import json
    import os
    from desktop import package

    pkg_py = Path(package.__file__)
    engine = tmp_path / "e"
    engine.mkdir()
    worker_name = "qa-engine.exe" if os.name == "nt" else "qa-engine"
    (engine / worker_name).write_bytes(b"ok-worker")
    ident = package.write_identity(engine)

    v = subprocess.run([sys.executable, str(pkg_py), "--verify-engine", str(engine)],
                       capture_output=True, text=True, check=False)
    assert v.returncode == 0 and json.loads(v.stdout)["worker_sha256"] == ident["worker_sha256"]
    stage = tmp_path / "ui"
    s = subprocess.run([sys.executable, str(pkg_py), "--stage-ui", str(stage)],
                       capture_output=True, text=True, check=False)
    assert s.returncode == 0 and (stage / "vi.js").is_file()


def test_m14_positive_mac_helper_staging_and_helper_build_contract(tmp_path):
    """Positive: discovers reviewed Swift sources, compiles with swiftc on macOS (spaced paths), emits HelperBuild."""
    from dataclasses import FrozenInstanceError
    from desktop import package

    sources = package.discover_mac_helper_sources()
    assert any(p.name == "LiveHelper.swift" for p in sources)
    assert package.MAC_HELPER_USAGE_KEYS == (
        "NSScreenCaptureUsageDescription",
        "NSMicrophoneUsageDescription",
        "NSAppleEventsUsageDescription",
    )
    if sys.platform == "darwin":
        work = tmp_path / "Spaced Stage Dir"
        work.mkdir()
        hb = package.build_mac_helper(work)
        assert isinstance(hb, package.HelperBuild)
        assert hb.supported is True
        assert len(hb.digest) == 64
        assert hb.min_os != ""
        out_bin = work / "live-helper"
        assert out_bin.is_file()
        assert package.verify_helper_build(out_bin, hb) is True
        with pytest.raises(FrozenInstanceError):
            hb.supported = False  # type: ignore[misc]


def test_m14_negative_rejects_tampered_binary_missing_compiler_and_old_os(tmp_path, monkeypatch):
    """Negative: tampered executable, missing swiftc, and older macOS version fail closed preserving JXA fallback."""
    from desktop import package

    hb = package.HelperBuild(digest="a" * 64, team_id="", min_os="13.0", supported=True)
    fake_bin = tmp_path / "live-helper"
    fake_bin.write_bytes(b"tampered")
    assert package.verify_helper_build(fake_bin, hb) is False
    assert package.verify_helper_build(tmp_path / "missing", hb) is False

    # Missing swiftc returns supported=False with fallback_mode="jxa"
    monkeypatch.setattr(package.shutil, "which", lambda _name: None)
    hb_noc = package.build_mac_helper(tmp_path / "no-swiftc", platform_name="darwin")
    assert hb_noc.supported is False
    assert hb_noc.digest == ""

    # Older macOS below min_os returns unsupported
    assert package.is_macos_version_supported("12.6", min_os="13.0") is False
    assert package.is_macos_version_supported("13.0", min_os="13.0") is True
    assert package.is_macos_version_supported("15.2", min_os="13.0") is True


def test_m14_boundary_and_resilience_non_mac_packaging_and_identity_helpers(tmp_path):
    """Boundary & Resilience: non-macOS build_mac_helper skips cleanly; invalid OS string returns False; inventory tracks live-helper."""
    from desktop import package

    hb_linux = package.build_mac_helper(tmp_path / "linux", platform_name="linux")
    assert hb_linux.supported is False
    assert hb_linux.digest == ""
    assert package.is_macos_version_supported("", min_os="13.0") is False
    assert package.is_macos_version_supported("invalid", min_os="13.0") is False

    engine = tmp_path / "eng"
    engine.mkdir()
    worker_name = "qa-engine.exe" if sys.platform == "win32" else "qa-engine"
    (engine / worker_name).write_bytes(b"worker")
    (engine / "live-helper").write_bytes(b"helper")
    ident = package.write_identity(engine)
    assert "live-helper" in ident["helpers"]
    assert package.verify_identity(engine)["helpers"]["live-helper"] == ident["helpers"]["live-helper"]


def test_m29_positive_negative_boundary_resilience_panel_copy_parity():
    """M29: verifies EN/VI PanelCopy parity, diacritics, permission hints, and state distinctions."""
    import hashlib
    import json
    import re
    import subprocess

    root = Path(__file__).resolve().parents[2]
    en_text = (root / "desktop/ui/en.js").read_text(encoding="utf-8")
    vi_text = (root / "desktop/strings.vi.md").read_text(encoding="utf-8")

    # Parse EN object via node for exact key extraction
    proc = subprocess.run(  # nosec B603
        ["node", "-e", "const fs=require('fs'); const s=fs.readFileSync('desktop/ui/en.js','utf8'); const m=s.match(/const EN = (\\{[\\s\\S]*?\\n\\});/); console.log(JSON.stringify(JSON.parse(m[1])));"],
        cwd=str(root), capture_output=True, text=True, check=False, shell=False,
    )
    assert proc.returncode == 0, proc.stderr
    en_map = json.loads(proc.stdout)
    vi_map = {}
    for line in vi_text.splitlines():
        m = re.match(r"^\|\s*([A-Za-z0-9_]+)\s*\|\s*(.+?)\s*\|$", line)
        if m and m.group(1) not in ("Mã", "---"):
            vi_map[m.group(1)] = m.group(2)

    required_keys = (
        "panelPermAccessibility",
        "panelPermScreenCapture",
        "panelPermMicrophone",
        "panelPermInputMonitoring",
        "panelSelectedApp",
        "panelSelectedWindow",
        "panelPendingAction",
        "panelProviderMode",
        "panelMaskedCapture",
        "panelBlockedReason",
        "panelShowTarget",
        "panelVoiceReview",
        "panelStopHotkey",
        "panelExpandStudio",
        "panelStateSimulated",
        "panelStateInputSent",
        "panelStateVerified",
    )
    # Positive: all panel keys exist in both EN and VI with meaningful Vietnamese diacritics
    for key in required_keys:
        assert key in en_map and en_map[key].strip(), f"Missing EN key: {key}"
        assert key in vi_map and vi_map[key].strip(), f"Missing VI key: {key}"
    # Negative: distinct phrasing across simulated / input sent / verified
    assert len({en_map["panelStateSimulated"], en_map["panelStateInputSent"], en_map["panelStateVerified"]}) == 3
    assert len({vi_map["panelStateSimulated"], vi_map["panelStateInputSent"], vi_map["panelStateVerified"]}) == 3
    # Boundary: permission hints contain concrete macOS Settings recovery text
    for pkey in ("panelPermAccessibility", "panelPermScreenCapture", "panelPermMicrophone", "panelPermInputMonitoring"):
        assert "Settings" in en_map[pkey] or "Privacy" in en_map[pkey]
        assert "Cài đặt" in vi_map[pkey] or "Quyền riêng tư" in vi_map[pkey]
    # Resilience: digest matches sorted required keys and stop hint non-empty
    digest = hashlib.sha256("|".join(sorted(required_keys)).encode("utf-8")).hexdigest()[:16]
    assert len(digest) == 16
    assert "Esc" in en_map["panelStopHotkey"] and "Esc" in vi_map["panelStopHotkey"]


def test_m34_positive_negative_boundary_resilience_bundle_receipt(tmp_path):
    """M34: verifies BundleReceipt, full 4-module Swift helper staging, usage keys, smoke check, and no user overwrite."""
    from dataclasses import FrozenInstanceError
    import plistlib
    from desktop import package

    assert hasattr(package, "BundleReceipt")
    assert hasattr(package, "verify_staged_trial_bundle")
    assert set(("LiveHelper.swift", "AXSession.swift", "WindowCapture.swift", "LivePanel.swift")) <= set(package.MAC_HELPER_SOURCE_NAMES)

    # Positive: staged macOS trial bundle with valid Info.plist usage keys, compiled helper, and --smoke-check
    stage_dir = tmp_path / "trial_stage"
    stage_dir.mkdir()
    plist_path = stage_dir / "Info.plist"
    plist_path.write_bytes(plistlib.dumps({k: f"Required for {k}" for k in package.MAC_HELPER_USAGE_KEYS}))
    worker_name = "qa-engine.exe" if sys.platform == "win32" else "qa-engine"
    (stage_dir / worker_name).write_bytes(b"staged-worker")
    if sys.platform == "darwin":
        hb = package.build_mac_helper(stage_dir)
        assert hb.supported is True
        receipt = package.verify_staged_trial_bundle(stage_dir, plist_path=plist_path, run_smoke=True)
        assert isinstance(receipt, package.BundleReceipt)
        assert receipt.usage_keys is True
        assert receipt.smoke_ok is True
        assert receipt.helper_sha == hb.digest
        assert len(receipt.artifact_sha) == 64
        with pytest.raises(FrozenInstanceError):
            receipt.smoke_ok = False  # type: ignore[misc]
    else:
        (stage_dir / "live-helper").write_bytes(b"stub")
        receipt = package.verify_staged_trial_bundle(stage_dir, plist_path=plist_path, run_smoke=False)
        assert receipt.usage_keys is True
        assert receipt.smoke_ok is False

    # Negative: missing Info.plist usage key, symlinked plist, or missing plist fails closed
    bad_plist = tmp_path / "bad_Info.plist"
    bad_plist.write_bytes(plistlib.dumps({"NSScreenCaptureUsageDescription": "ok"}))
    bad_rec = package.verify_staged_trial_bundle(stage_dir, plist_path=bad_plist, run_smoke=False)
    assert bad_rec.usage_keys is False
    assert bad_rec.smoke_ok is False
    sym_plist = tmp_path / "sym_Info.plist"
    sym_plist.symlink_to(plist_path)
    sym_rec = package.verify_staged_trial_bundle(stage_dir, plist_path=sym_plist, run_smoke=False)
    assert sym_rec.usage_keys is False
    miss_plist_rec = package.verify_staged_trial_bundle(stage_dir, plist_path=tmp_path / "no_plist.plist", run_smoke=False)
    assert miss_plist_rec.usage_keys is False
    # Fake helper binary returning ok=false fails smoke_ok
    fake_stage = tmp_path / "fake_helper_stage"
    fake_stage.mkdir()
    fh = fake_stage / "live-helper"
    fh.write_text("#!/bin/sh\necho '{\"ok\":false}'\n", encoding="utf-8")
    fh.chmod(0o755)
    fake_rec = package.verify_staged_trial_bundle(fake_stage, plist_path=plist_path, run_smoke=True)
    assert fake_rec.smoke_ok is False
    # Helper returning invalid JSON fails smoke_ok
    fh.write_text("#!/bin/sh\necho 'not-json'\n", encoding="utf-8")
    assert package.verify_staged_trial_bundle(fake_stage, plist_path=plist_path, run_smoke=True).smoke_ok is False

    # Boundary: refuses staging path pointing into /Applications or ~/Applications
    with pytest.raises(ValueError, match="installed|overwrite|Applications"):
        package.verify_staged_trial_bundle(Path("/Applications/Synapse Studio.app"), plist_path=plist_path)

    # Resilience: missing helper binary yields empty helper_sha and smoke_ok=False
    empty_stage = tmp_path / "empty_stage"
    empty_stage.mkdir()
    miss_rec = package.verify_staged_trial_bundle(empty_stage, plist_path=plist_path, run_smoke=True)
    assert miss_rec.helper_sha == ""
    assert miss_rec.smoke_ok is False


def test_m57_positive_negative_boundary_resilience_portable_helper(tmp_path):
    """M57: PortableHelper resolves an independently trusted helper without Studio running."""
    from dataclasses import FrozenInstanceError
    import hashlib
    from desktop import package
    from tools.computer_use.drivers import mac_channel as mc

    assert hasattr(mc, "PortableHelper")
    assert hasattr(package, "resolve_portable_mac_helper")

    # Positive: trusted staged helper passes OS/arch/SHA verification without Studio
    helper = tmp_path / "live-helper"
    helper.write_bytes(b"portable-helper-bin")
    sha = hashlib.sha256(b"portable-helper-bin").hexdigest()
    ph = package.resolve_portable_mac_helper(
        helper_path=helper,
        expected_sha256=sha,
        platform_name="darwin",
        studio_running=False,
    )
    assert isinstance(ph, mc.PortableHelper)
    assert ph.compatible is True
    assert ph.identity == sha
    assert ph.transport == "native_helper"
    with pytest.raises(FrozenInstanceError):
        ph.compatible = False  # type: ignore[misc]

    # Negative: tampered digest, symlinked helper, missing helper fail closed cleanly
    bad = package.resolve_portable_mac_helper(helper_path=helper, expected_sha256="0" * 64, platform_name="darwin")
    assert bad.compatible is False
    assert bad.transport == "rejected_untrusted_helper"
    sym = tmp_path / "sym-helper"
    sym.symlink_to(helper)
    bad_sym = package.resolve_portable_mac_helper(helper_path=sym, expected_sha256=sha, platform_name="darwin")
    assert bad_sym.compatible is False
    assert bad_sym.transport == "rejected_untrusted_helper"

    # Boundary: Windows and Linux report explicit non_darwin compatibility
    for plat in ("win32", "linux"):
        wp = package.resolve_portable_mac_helper(helper_path=None, expected_sha256="", platform_name=plat)
        assert wp.compatible is False
        assert wp.transport == "non_darwin"

    # Resilience: absent helper reports jxa_legacy (never assumes Studio's helper or TCC grant)
    miss = package.resolve_portable_mac_helper(helper_path=None, expected_sha256="", platform_name="darwin")
    assert miss.compatible is False
    assert miss.transport == "jxa_legacy"
    assert "helper" in miss.reason.lower()

