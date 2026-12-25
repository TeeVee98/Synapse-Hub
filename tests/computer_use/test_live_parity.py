# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Tests for M1 reference freeze, manifest verification, and ADR-0092."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType
from typing import Dict

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_PARITY_PATH = REPO_ROOT / "benchmarks" / "computer_use" / "live_parity.py"
ADR_PATH = REPO_ROOT / "docs" / "adr" / "ADR-0092-studio-live-parity.md"


def _load_live_parity() -> ModuleType:
    assert LIVE_PARITY_PATH.is_file(), f"Missing module: {LIVE_PARITY_PATH}"
    return importlib.import_module("benchmarks.computer_use.live_parity")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_synthetic_ref_tree(tmp_path: Path) -> Dict[str, object]:
    flash = tmp_path / "flashcua"
    overlay_relpaths = (
        "live/providers.py",
        "live/local_bridge.py",
        "live/start_local.sh",
        "live/mac/Sources/Live/App.swift",
        "live/mac/Sources/Live/Hands.swift",
    )
    overlay_hashes: Dict[str, str] = {}
    for rel in overlay_relpaths:
        p = flash / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        content = f"# synthetic {rel}\n".encode("utf-8")
        p.write_bytes(content)
        overlay_hashes[rel] = _sha256_bytes(content)

    lib_path = flash / "live" / "net" / "target" / "release" / "liblivenet.dylib"
    lib_path.parent.mkdir(parents=True, exist_ok=True)
    lib_bytes = b"synthetic-livenet-dylib"
    lib_path.write_bytes(lib_bytes)

    app = tmp_path / "Live.app"
    bin_path = app / "Contents" / "MacOS" / "Live"
    bin_path.parent.mkdir(parents=True, exist_ok=True)
    bin_bytes = b"synthetic-live-macho"
    bin_path.write_bytes(bin_bytes)
    plist_path = app / "Contents" / "Info.plist"
    plist_path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0"><dict>'
        "<key>CFBundleIdentifier</key><string>dev.openlive.mac</string>"
        "<key>CFBundleExecutable</key><string>Live</string>"
        "<key>CFBundleShortVersionString</key><string>0.1</string>"
        "</dict></plist>\n",
        encoding="utf-8",
    )
    return {
        "flash_root": flash,
        "app_path": app,
        "bin_path": bin_path,
        "lib_path": lib_path,
        "overlay_hashes": overlay_hashes,
        "bundle_hash": _sha256_bytes(bin_bytes),
        "lib_hash": _sha256_bytes(lib_bytes),
        "hub_sha": "a" * 40,
        "live_sha": "963db43d376a270ca5e14d1bdd87da684d288d15",
        "signature_digest": "b" * 64,
    }


def test_m1_positive_reference_build_manifest_and_adr(tmp_path: Path) -> None:
    """Positive: ADR-0092 exists with required governance and ReferenceBuild verifies cleanly."""
    assert ADR_PATH.is_file(), f"Missing ADR: {ADR_PATH}"
    adr_text = ADR_PATH.read_text(encoding="utf-8")
    assert "ADR-0089" in adr_text
    assert "ADR-0090" in adr_text
    assert "Branch C" in adr_text
    assert "Thế Vị (@TeeVee98)" in adr_text
    assert "Rollback" in adr_text

    lp = _load_live_parity()
    fx = _make_synthetic_ref_tree(tmp_path)
    manifest = lp.build_reference_manifest(
        hub_sha=fx["hub_sha"],
        live_sha=fx["live_sha"],
        flashcua_root=fx["flash_root"],
        live_app_path=fx["app_path"],
        livenet_lib_path=fx["lib_path"],
        signature_digest=fx["signature_digest"],
        profile="local-default",
        provider="codex",
        model="gpt-6.1-terra",
        effort="low",
        service_tier="fast",
        os_grants={"accessibility": True, "screen_recording": True},
        fixture_digests={"live_fixture.html": "c" * 64},
    )

    ref = manifest["reference_build"]
    assert isinstance(ref, dict)
    assert set(("hub_sha", "live_sha", "overlay_hash", "bundle_hash", "profile")).issubset(ref.keys())
    rb_obj = lp.ReferenceBuild(**ref)
    assert rb_obj.hub_sha == fx["hub_sha"]
    assert rb_obj.live_sha == fx["live_sha"]
    assert rb_obj.bundle_hash == fx["bundle_hash"]
    assert rb_obj.profile == "local-default"
    assert len(rb_obj.overlay_hash) == 64
    assert manifest["bundle_identifier"] == "dev.openlive.mac"
    assert manifest["bundle_executable"] == "Live"
    assert manifest["bundle_version"] == "0.1"
    with pytest.raises(FrozenInstanceError):
        rb_obj.hub_sha = "mutated"  # type: ignore[misc]
    reversed_overlay = dict(reversed(list(fx["overlay_hashes"].items())))
    assert lp._compute_overlay_digest(reversed_overlay) == rb_obj.overlay_hash
    assert lp.is_local_path(str(fx["flash_root"])) is True
    assert lp.is_local_path("custom:local-label") is True
    assert lp.is_local_path(123) is False
    assert lp.is_local_path("   ") is False
    assert lp.is_local_path("/tmp/bad\x00path") is False
    assert lp.is_local_path("https://github.com/example/repo") is False
    assert lp.is_local_path("customscheme://remote/path") is False
    assert lp.is_local_path("/tmp/../etc/passwd") is False
    assert manifest["livenet_hash"] == fx["lib_hash"]
    assert manifest["overlay_files"] == fx["overlay_hashes"]
    assert manifest["provider"] == "codex"
    assert manifest["model"] == "gpt-6.1-terra"
    assert set(lp.REQUIRED_OVERLAY_FILES) == set(fx["overlay_hashes"].keys())

    verdict = lp.verify_reference_manifest(
        manifest,
        expected_hub_sha=fx["hub_sha"],
        expected_live_sha=fx["live_sha"],
        expected_provider="codex",
        expected_model="gpt-6.1-terra",
        expected_signature_digest=fx["signature_digest"],
        flashcua_root=fx["flash_root"],
        live_app_path=fx["app_path"],
        livenet_lib_path=fx["lib_path"],
    )
    assert verdict["eligible"] is True
    assert verdict["reasons"] == []
    assert verdict["reference_sha"] == lp.digest_manifest(manifest)


def test_m1_negative_rejects_clean_upstream_stale_sig_and_provider_switch(tmp_path: Path) -> None:
    """Negative: rejects clean upstream clone, drifted overlay, stale signature, provider switch, and remote paths."""
    lp = _load_live_parity()
    fx = _make_synthetic_ref_tree(tmp_path)
    manifest = lp.build_reference_manifest(
        hub_sha=fx["hub_sha"],
        live_sha=fx["live_sha"],
        flashcua_root=fx["flash_root"],
        live_app_path=fx["app_path"],
        livenet_lib_path=fx["lib_path"],
        signature_digest=fx["signature_digest"],
        profile="local-default",
        provider="codex",
        model="gpt-6.1-terra",
        os_grants={"accessibility": True, "screen_recording": True},
    )

    # 1. Clean upstream clone / drifted overlay file
    drifted_file = Path(str(fx["flash_root"])) / "live" / "providers.py"
    drifted_file.write_bytes(b"# upstream unmodified\n")
    v_overlay = lp.verify_reference_manifest(
        manifest,
        expected_hub_sha=fx["hub_sha"],
        expected_live_sha=fx["live_sha"],
        expected_provider="codex",
        expected_model="gpt-6.1-terra",
        expected_signature_digest=fx["signature_digest"],
        flashcua_root=fx["flash_root"],
        live_app_path=fx["app_path"],
        livenet_lib_path=fx["lib_path"],
    )
    assert v_overlay["eligible"] is False
    assert any("overlay" in r for r in v_overlay["reasons"])

    # Restore overlay file for subsequent checks
    drifted_file.write_bytes(b"# synthetic live/providers.py\n")

    # 2. Stale signature
    v_sig = lp.verify_reference_manifest(
        manifest,
        expected_signature_digest="d" * 64,
        flashcua_root=fx["flash_root"],
        live_app_path=fx["app_path"],
        livenet_lib_path=fx["lib_path"],
    )
    assert v_sig["eligible"] is False
    assert any("signature" in r for r in v_sig["reasons"])

    # 3. Unrecorded provider / model switch
    v_prov = lp.verify_reference_manifest(
        manifest,
        expected_provider="antigravity",
        expected_model="gemini-4-hydrogen-low",
        flashcua_root=fx["flash_root"],
        live_app_path=fx["app_path"],
        livenet_lib_path=fx["lib_path"],
    )
    assert v_prov["eligible"] is False
    assert any("provider" in r for r in v_prov["reasons"])
    assert any("model" in r for r in v_prov["reasons"])

    # 4. Tampered Hub SHA / Live SHA
    v_sha = lp.verify_reference_manifest(
        manifest,
        expected_hub_sha="f" * 40,
        expected_live_sha="0" * 40,
    )
    assert v_sha["eligible"] is False
    assert any("hub_sha" in r for r in v_sha["reasons"])
    assert any("live_sha" in r for r in v_sha["reasons"])

    # 5. Tampered binary bundle hash
    Path(str(fx["bin_path"])).write_bytes(b"tampered-binary")
    v_bin = lp.verify_reference_manifest(
        manifest,
        live_app_path=fx["app_path"],
    )
    assert v_bin["eligible"] is False
    assert any("bundle_hash" in r for r in v_bin["reasons"])

    # 6. Non-local / remote URL path rejected
    bad_manifest = dict(manifest)
    bad_manifest["flashcua_root"] = "https://github.com/example/FlashCUA"
    v_remote = lp.verify_reference_manifest(bad_manifest)
    assert v_remote["eligible"] is False
    assert any("non_local_path" in r for r in v_remote["reasons"])

    # 7. Clean upstream clone flag with missing overlay entries
    upstream_manifest = dict(manifest)
    upstream_manifest["overlay_files"] = {}
    v_empty_ov = lp.verify_reference_manifest(upstream_manifest)
    assert v_empty_ov["eligible"] is False
    assert any("overlay" in r for r in v_empty_ov["reasons"])


def test_m1_boundary_missing_grants_empty_fields_and_missing_bundle(tmp_path: Path) -> None:
    """Boundary: missing OS grants, blank fields, and missing Live.app fail closed cleanly."""
    lp = _load_live_parity()
    fx = _make_synthetic_ref_tree(tmp_path)

    # Denied OS grants must fail eligibility without mutating permissions
    m_grants = lp.build_reference_manifest(
        hub_sha=fx["hub_sha"],
        live_sha=fx["live_sha"],
        flashcua_root=fx["flash_root"],
        live_app_path=fx["app_path"],
        livenet_lib_path=fx["lib_path"],
        signature_digest=fx["signature_digest"],
        profile="local-default",
        provider="codex",
        model="gpt-6.1-terra",
        os_grants={"accessibility": False, "screen_recording": True},
    )
    v_grants = lp.verify_reference_manifest(m_grants)
    assert v_grants["eligible"] is False
    assert "os_grant_missing:accessibility" in v_grants["reasons"]

    # Empty required fields fail closed
    empty_verdict = lp.verify_reference_manifest({})
    assert empty_verdict["eligible"] is False
    assert len(empty_verdict["reasons"]) >= 4

    # Missing Live.app path fails closed cleanly without raising
    missing_app = tmp_path / "DoesNotExist.app"
    v_missing_app = lp.verify_reference_manifest(
        m_grants,
        live_app_path=missing_app,
    )
    assert v_missing_app["eligible"] is False
    assert any("bundle" in r for r in v_missing_app["reasons"])

    # Invalid Info.plist CFBundleIdentifier mismatch
    bad_app = tmp_path / "FakeLive.app"
    (bad_app / "Contents" / "MacOS").mkdir(parents=True)
    (bad_app / "Contents" / "MacOS" / "Live").write_bytes(b"synthetic-live-macho")
    (bad_app / "Contents" / "Info.plist").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">'
        '<plist version="1.0"><dict>'
        "<key>CFBundleIdentifier</key><string>com.evil.impostor</string>"
        "<key>CFBundleExecutable</key><string>Live</string>"
        "</dict></plist>",
        encoding="utf-8",
    )
    v_id = lp.verify_reference_manifest(m_grants, live_app_path=bad_app)
    assert v_id["eligible"] is False
    assert any("bundle_identifier" in r for r in v_id["reasons"])

    # Non-dict manifest fails closed cleanly
    v_nondict = lp.verify_reference_manifest("not-a-dict")  # type: ignore[arg-type]
    assert v_nondict["eligible"] is False


def test_m1_cli_resilience_freeze_and_verify_json(tmp_path: Path) -> None:
    """CLI Resilience: freeze and verify emit valid JSON and nonzero exit on drift or missing file."""
    assert LIVE_PARITY_PATH.is_file(), f"Missing script: {LIVE_PARITY_PATH}"
    fx = _make_synthetic_ref_tree(tmp_path)
    out_manifest = tmp_path / "ref.json"

    proc_freeze = subprocess.run(  # nosec B603
        [
            sys.executable,
            str(LIVE_PARITY_PATH),
            "freeze",
            "--output",
            str(out_manifest),
            "--hub-sha",
            str(fx["hub_sha"]),
            "--live-sha",
            str(fx["live_sha"]),
            "--flashcua-root",
            str(fx["flash_root"]),
            "--live-app",
            str(fx["app_path"]),
            "--livenet-lib",
            str(fx["lib_path"]),
            "--signature-digest",
            str(fx["signature_digest"]),
            "--provider",
            "codex",
            "--model",
            "gpt-6.1-terra",
            "--profile",
            "local-default",
            "--grant",
            "accessibility=true",
            "--grant",
            "screen_recording=true",
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        shell=False,
        check=False,
    )
    assert proc_freeze.returncode == 0, proc_freeze.stderr
    frozen = json.loads(proc_freeze.stdout)
    assert frozen["reference_build"]["hub_sha"] == fx["hub_sha"]
    assert out_manifest.is_file()

    proc_ok = subprocess.run(  # nosec B603
        [
            sys.executable,
            str(LIVE_PARITY_PATH),
            "verify",
            "--manifest",
            str(out_manifest),
            "--expected-provider",
            "codex",
            "--expected-model",
            "gpt-6.1-terra",
            "--flashcua-root",
            str(fx["flash_root"]),
            "--live-app",
            str(fx["app_path"]),
            "--livenet-lib",
            str(fx["lib_path"]),
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        shell=False,
        check=False,
    )
    assert proc_ok.returncode == 0, proc_ok.stderr
    ok_payload = json.loads(proc_ok.stdout)
    assert ok_payload["eligible"] is True

    # Mutate provider -> must exit nonzero with explicit reason
    proc_bad = subprocess.run(  # nosec B603
        [
            sys.executable,
            str(LIVE_PARITY_PATH),
            "verify",
            "--manifest",
            str(out_manifest),
            "--expected-provider",
            "antigravity",
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        shell=False,
        check=False,
    )
    assert proc_bad.returncode != 0
    bad_payload = json.loads(proc_bad.stdout)
    assert bad_payload["eligible"] is False
    assert any("provider" in r for r in bad_payload["reasons"])

    # Missing manifest file -> clean nonzero JSON error
    proc_missing = subprocess.run(  # nosec B603
        [
            sys.executable,
            str(LIVE_PARITY_PATH),
            "verify",
            "--manifest",
            str(tmp_path / "missing.json"),
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        shell=False,
        check=False,
    )
    assert proc_missing.returncode != 0
    miss_payload = json.loads(proc_missing.stdout)
    assert miss_payload["eligible"] is False
    assert any("manifest" in r for r in miss_payload["reasons"])
