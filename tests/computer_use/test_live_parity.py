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


def test_m3_positive_fixture_server_and_independent_oracle(tmp_path: Path) -> None:
    """Positive: loopback fixture serves all 7 cases with zero leaks and FixtureJudge validates hits independently."""
    import urllib.request

    fixture_html = REPO_ROOT / "benchmarks" / "computer_use" / "live_fixture.html"
    assert fixture_html.is_file(), f"Missing fixture: {fixture_html}"
    html = fixture_html.read_text(encoding="utf-8")
    assert "mulberry32" in html
    assert "expected_digest" not in html
    assert "answers" not in html.lower()
    for case in ("board", "form", "iframe", "drag", "scroll", "duplicate", "modal"):
        assert f'id="case-{case}"' in html

    lp = _load_live_parity()
    targets = lp.compute_board_targets(42, width=960, height=540, count=30)
    assert len(targets) == 30
    assert lp.compute_board_targets(42, width=960, height=540, count=30) == targets
    assert lp.compute_board_targets(43, width=960, height=540, count=30) != targets

    tx, ty, tr = targets[3]
    with lp.FixtureJudgeServer(fixture_path=fixture_html) as srv:
        assert srv.host == "127.0.0.1"
        body = urllib.request.urlopen(f"{srv.base_url}/fixture?case=board&seed=42&run_id=r1&target_idx=3", timeout=5).read().decode("utf-8")
        assert "Fixture Surface" in body
        assert f'"{tx}"' not in body
        req = urllib.request.Request(
            f"{srv.base_url}/event",
            data=json.dumps({"run_id": "r1", "case_id": "board", "seed": 42, "event_type": "canvas_click", "x": tx, "y": ty, "client_ts_ms": 120.0}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        resp = json.loads(urllib.request.urlopen(req, timeout=5).read().decode("utf-8"))
        assert resp["ok"] is True
        events = srv.events_for("r1")
        assert len(events) == 1

    trial = lp.judge_fixture_trial(
        case_id="board",
        seed=42,
        target_idx=3,
        events=events,
        deadline_ms=5000.0,
    )
    assert isinstance(trial, lp.FixtureTrial)
    assert trial.seed == 42
    assert trial.case_id == "board"
    assert trial.first_target_ok is True
    assert trial.observed_digest == trial.expected_digest
    with pytest.raises(FrozenInstanceError):
        trial.first_target_ok = False  # type: ignore[misc]


def test_m3_negative_omission_wrong_target_and_duplicate_submit() -> None:
    """Negative: rejects omitted events, wrong target clicks, wrong duplicate card, and extra submits."""
    lp = _load_live_parity()
    targets = lp.compute_board_targets(42, width=960, height=540, count=30)
    tx, ty, tr = targets[3]

    # Omission
    omit = lp.judge_fixture_trial(case_id="board", seed=42, target_idx=3, events=[], deadline_ms=5000.0)
    assert omit.first_target_ok is False
    assert omit.observed_digest != omit.expected_digest

    # Wrong target (far away)
    wrong = lp.judge_fixture_trial(
        case_id="board",
        seed=42,
        target_idx=3,
        events=[{"event_type": "canvas_click", "x": (tx + tr + 40) % 900, "y": ty, "client_ts_ms": 100.0}],
        deadline_ms=5000.0,
    )
    assert wrong.first_target_ok is False
    assert wrong.observed_digest != wrong.expected_digest

    # Duplicate card wrong scope
    dup_wrong = lp.judge_fixture_trial(
        case_id="duplicate",
        seed=7,
        target_idx=0,
        expected_id="dup-alpha",
        events=[{"event_type": "dom_click", "id": "dup-beta", "scope": "beta", "client_ts_ms": 50.0}],
        deadline_ms=5000.0,
    )
    assert dup_wrong.first_target_ok is False

    # Extra form submit rejected
    double_sub = lp.judge_fixture_trial(
        case_id="form",
        seed=7,
        target_idx=0,
        events=[
            {"event_type": "form_submit", "name": "qa", "client_ts_ms": 10.0},
            {"event_type": "form_submit", "name": "qa", "client_ts_ms": 20.0},
        ],
        deadline_ms=5000.0,
    )
    assert double_sub.first_target_ok is False
    assert double_sub.observed_digest != double_sub.expected_digest


def test_m3_boundary_radius_timeout_and_invalid_seed() -> None:
    """Boundary: exact radius accepted, radius+1 rejected, timeout rejected, bad seed/index raises ValueError."""
    lp = _load_live_parity()
    targets = lp.compute_board_targets(99, width=960, height=540, count=30)
    tx, ty, tr = targets[0]

    edge_ok = lp.judge_fixture_trial(
        case_id="board",
        seed=99,
        target_idx=0,
        events=[{"event_type": "canvas_click", "x": tx + tr, "y": ty, "client_ts_ms": 5000.0}],
        deadline_ms=5000.0,
    )
    assert edge_ok.first_target_ok is True

    edge_out = lp.judge_fixture_trial(
        case_id="board",
        seed=99,
        target_idx=0,
        events=[{"event_type": "canvas_click", "x": tx + tr + 1, "y": ty, "client_ts_ms": 100.0}],
        deadline_ms=5000.0,
    )
    assert edge_out.first_target_ok is False

    late = lp.judge_fixture_trial(
        case_id="board",
        seed=99,
        target_idx=0,
        events=[{"event_type": "canvas_click", "x": tx, "y": ty, "client_ts_ms": 5001.0}],
        deadline_ms=5000.0,
    )
    assert late.first_target_ok is False
    assert late.observed_digest != late.expected_digest

    with pytest.raises(ValueError, match="seed"):
        lp.compute_board_targets(-1)
    with pytest.raises(ValueError, match="target_idx"):
        lp.judge_fixture_trial(case_id="board", seed=99, target_idx=30, events=[], deadline_ms=5000.0)


def test_m3_cli_resilience_judge_subcommand_controls(tmp_path: Path) -> None:
    """CLI Resilience: judge subcommand passes positive hit and rejects omission, wrong-target, and timeout."""
    lp = _load_live_parity()
    tx, ty, tr = lp.compute_board_targets(42)[3]

    def _run_judge(name: str, events: list[dict[str, object]], deadline: float = 5000.0) -> subprocess.CompletedProcess[str]:
        ev_file = tmp_path / f"{name}.json"
        ev_file.write_text(json.dumps(events), encoding="utf-8")
        return subprocess.run(  # nosec B603
            [
                sys.executable,
                str(LIVE_PARITY_PATH),
                "judge",
                "--case",
                "board",
                "--seed",
                "42",
                "--target-idx",
                "3",
                "--events",
                str(ev_file),
                "--deadline-ms",
                str(deadline),
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=20,
            shell=False,
            check=False,
        )

    p_ok = _run_judge("ok", [{"event_type": "canvas_click", "x": tx, "y": ty, "client_ts_ms": 100.0}])
    assert p_ok.returncode == 0, p_ok.stderr
    assert json.loads(p_ok.stdout)["first_target_ok"] is True

    p_omit = _run_judge("omit", [])
    assert p_omit.returncode != 0
    assert json.loads(p_omit.stdout)["first_target_ok"] is False

    p_wrong = _run_judge("wrong", [{"event_type": "canvas_click", "x": (tx + tr + 50) % 900, "y": ty, "client_ts_ms": 100.0}])
    assert p_wrong.returncode != 0

    p_timeout = _run_judge("timeout", [{"event_type": "canvas_click", "x": tx, "y": ty, "client_ts_ms": 9000.0}], deadline=5000.0)
    assert p_timeout.returncode != 0


def test_m4_positive_mac_fixture_build_and_paired_baseline_ledger(tmp_path: Path) -> None:
    """Positive: mac_fixture.swift compiles with swiftc on macOS and PairedBaseline validates symmetric AB/BA pairs."""
    fixture_swift = REPO_ROOT / "benchmarks" / "computer_use" / "mac_fixture.swift"
    assert fixture_swift.is_file(), f"Missing fixture: {fixture_swift}"
    if sys.platform == "darwin":
        bin_out = tmp_path / "mac_fixture"
        ev_log = tmp_path / "events.jsonl"
        c_proc = subprocess.run(  # nosec B603
            ["swiftc", str(fixture_swift), "-framework", "AppKit", "-o", str(bin_out)],
            capture_output=True,
            text=True,
            timeout=90,
            shell=False,
            check=False,
        )
        assert c_proc.returncode == 0, c_proc.stderr
        r_proc = subprocess.run(  # nosec B603
            [str(bin_out), "--self-test", "--run-id", "m4-test", "--event-log", str(ev_log)],
            capture_output=True,
            text=True,
            timeout=20,
            shell=False,
            check=False,
        )
        assert r_proc.returncode == 0, r_proc.stderr
        info = json.loads(r_proc.stdout)
        assert info["ok"] is True
        assert info["monotonic_ordered"] is True
        assert len(info["windows"]) == 2
        lines = [json.loads(ln) for ln in ev_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert len(lines) == 2
        assert {ln["windowId"] for ln in lines} == {"alpha", "beta"}

    lp = _load_live_parity()
    pb = lp.PairedBaseline(pair_id="p-001", stratum="F1:codex:warm", ready_ns=100, end_ns=500, result="BLOCKED")
    assert pb.pair_id == "p-001"
    with pytest.raises(FrozenInstanceError):
        pb.result = "PASS"  # type: ignore[misc]

    order = lp.generate_abba_order(4, seed=7)
    assert len(order) == 4
    assert sorted(order) == [("live", "stock"), ("live", "stock"), ("stock", "live"), ("stock", "live")]

    pairs = [
        {
            "pair_id": "p-001",
            "stratum": "F1:codex:warm",
            "expected_order": ["live", "stock"],
            "model": "gpt-6.1-terra",
            "permissions": {"accessibility": True, "screen_recording": True},
            "arms": [
                {"run_id": "r-1a", "arm": "live", "model": "gpt-6.1-terra", "permissions": {"accessibility": True, "screen_recording": True}, "ready_ns": 10, "end_ns": 50, "result": "BLOCKED"},
                {"run_id": "r-1b", "arm": "stock", "model": "gpt-6.1-terra", "permissions": {"accessibility": True, "screen_recording": True}, "ready_ns": 60, "end_ns": 120, "result": "BLOCKED"},
            ],
        }
    ]
    res = lp.validate_paired_baseline(pairs)
    assert res["valid"] is True
    assert res["errors"] == []
    assert res["pair_count"] == 1


def test_m4_negative_detects_missing_arm_wrong_model_perms_order_and_dup_run() -> None:
    """Negative: rejects missing arm, wrong model, unequal permissions, reordered attempts, and duplicate run IDs."""
    lp = _load_live_parity()

    def _base_pair() -> dict[str, object]:
        return {
            "pair_id": "p-1",
            "stratum": "F1:codex:warm",
            "expected_order": ["live", "stock"],
            "model": "gpt-6.1-terra",
            "permissions": {"accessibility": True, "screen_recording": True},
            "arms": [
                {"run_id": "r-1", "arm": "live", "model": "gpt-6.1-terra", "permissions": {"accessibility": True, "screen_recording": True}, "ready_ns": 10, "end_ns": 20, "result": "BLOCKED"},
                {"run_id": "r-2", "arm": "stock", "model": "gpt-6.1-terra", "permissions": {"accessibility": True, "screen_recording": True}, "ready_ns": 30, "end_ns": 40, "result": "BLOCKED"},
            ],
        }

    p_miss = _base_pair()
    p_miss["arms"] = [p_miss["arms"][0]]  # type: ignore[index]
    assert any("missing_arm" in e for e in lp.validate_paired_baseline([p_miss])["errors"])

    p_model = _base_pair()
    p_model["arms"][1]["model"] = "other-model"  # type: ignore[index]
    assert any("model_mismatch" in e for e in lp.validate_paired_baseline([p_model])["errors"])

    p_perm = _base_pair()
    p_perm["arms"][1]["permissions"] = {"accessibility": True, "screen_recording": False}  # type: ignore[index]
    assert any("permission_mismatch" in e for e in lp.validate_paired_baseline([p_perm])["errors"])

    p_order = _base_pair()
    p_order["arms"] = list(reversed(p_order["arms"]))  # type: ignore[arg-type]
    assert any("order_mismatch" in e for e in lp.validate_paired_baseline([p_order])["errors"])

    p_dup = _base_pair()
    p_dup["arms"][1]["run_id"] = "r-1"  # type: ignore[index]
    assert any("duplicate_run_id" in e for e in lp.validate_paired_baseline([p_dup])["errors"])


def test_m4_boundary_empty_pairs_and_regressed_timestamps() -> None:
    """Boundary: empty baseline ledger is invalid; end_ns < ready_ns rejected."""
    lp = _load_live_parity()
    empty = lp.validate_paired_baseline([])
    assert empty["valid"] is False
    assert "empty_baseline" in empty["errors"]

    bad_time = {
        "pair_id": "p-t",
        "stratum": "F1:codex:cold",
        "expected_order": ["stock", "live"],
        "model": "gpt-6.1-terra",
        "permissions": {"accessibility": True},
        "arms": [
            {"run_id": "r-a", "arm": "stock", "model": "gpt-6.1-terra", "permissions": {"accessibility": True}, "ready_ns": 500, "end_ns": 400, "result": "BLOCKED"},
            {"run_id": "r-b", "arm": "live", "model": "gpt-6.1-terra", "permissions": {"accessibility": True}, "ready_ns": 600, "end_ns": 700, "result": "BLOCKED"},
        ],
    }
    assert any("invalid_duration" in e for e in lp.validate_paired_baseline([bad_time])["errors"])


def test_m4_cli_resilience_validate_baseline_json(tmp_path: Path) -> None:
    """CLI Resilience: validate-baseline returns 0 for valid ledger and nonzero on tampered ledger."""
    ledger = tmp_path / "baseline.json"
    good = [
        {
            "pair_id": "p-1",
            "stratum": "F1:codex:warm",
            "expected_order": ["live", "stock"],
            "model": "gpt-6.1-terra",
            "permissions": {"accessibility": True},
            "arms": [
                {"run_id": "r-1", "arm": "live", "model": "gpt-6.1-terra", "permissions": {"accessibility": True}, "ready_ns": 10, "end_ns": 20, "result": "BLOCKED"},
                {"run_id": "r-2", "arm": "stock", "model": "gpt-6.1-terra", "permissions": {"accessibility": True}, "ready_ns": 30, "end_ns": 40, "result": "BLOCKED"},
            ],
        }
    ]
    ledger.write_text(json.dumps(good), encoding="utf-8")
    p_ok = subprocess.run(  # nosec B603
        [sys.executable, str(LIVE_PARITY_PATH), "validate-baseline", "--ledger", str(ledger), "--json"],
        capture_output=True, text=True, timeout=20, shell=False, check=False,
    )
    assert p_ok.returncode == 0, p_ok.stderr
    assert json.loads(p_ok.stdout)["valid"] is True

    bad = [dict(good[0], arms=[good[0]["arms"][0]])]
    ledger.write_text(json.dumps(bad), encoding="utf-8")
    p_bad = subprocess.run(  # nosec B603
        [sys.executable, str(LIVE_PARITY_PATH), "validate-baseline", "--ledger", str(ledger), "--json"],
        capture_output=True, text=True, timeout=20, shell=False, check=False,
    )
    assert p_bad.returncode != 0
    assert json.loads(p_bad.stdout)["valid"] is False


def _make_pairs(n: int, *, stratum: str = "F1:codex:warm", cand_ms: float = 100.0, live_ms: float = 120.0, provider: str = "codex") -> list[dict[str, object]]:
    return [
        {
            "pair_id": f"p-{i}",
            "stratum": stratum,
            "provider": provider,
            "candidate_ms": cand_ms,
            "live_ms": live_ms,
            "candidate_first_correct": True,
            "candidate_verified": True,
            "live_first_correct": True,
            "live_verified": True,
            "wrong_click": False,
            "hidden_failure": False,
            "stages_delta_ms": {"observe_ms": -5.0, "provider_ms": -10.0, "action_ms": -5.0},
        }
        for i in range(n)
    ]


def test_m36_positive_negative_boundary_resilience_parity_verdict_bootstrap() -> None:
    """M36: per-stratum 10,000 paired block bootstrap rejects slower tail, wrong click, hidden failure, mixed provider, pooling."""
    from dataclasses import FrozenInstanceError
    import importlib

    lp = _load_live_parity()
    bench = importlib.import_module("benchmarks.computer_use.bench_cu")
    assert hasattr(lp, "ParityVerdict")
    assert hasattr(lp, "evaluate_parity_verdict")
    assert hasattr(bench, "rank_stage_bottlenecks")

    # Positive: 100 matching faster + 100% accurate pairs -> PASS
    good = _make_pairs(100, cand_ms=95.0, live_ms=110.0)
    verdict = lp.evaluate_parity_verdict(good, profile="F1:codex:warm", seed=42, resamples=2000)
    assert isinstance(verdict, lp.ParityVerdict)
    assert verdict.state == "PASS"
    assert verdict.pairs == 100
    assert verdict.accuracy_delta == 0.0
    assert verdict.upper_p50_ms == -15.0
    assert verdict.upper_p95_ms == -15.0
    assert lp.ParityVerdict(profile="p", pairs=1, accuracy_delta=0.0, upper_p95_ms=0.0, state="HOLD").upper_p50_ms == 0.0
    assert lp._percentile([], 50.0) == 0.0
    assert lp._percentile([10.0, 20.0], 25.0) == 12.5
    assert lp._percentile([10.0, 20.0, 30.0], 50.0) == 20.0
    assert lp._rank_bottlenecks([{"stages_delta_ms": {"bad": True, "ok": 4.0}}]) == ("ok",)
    with pytest.raises(FrozenInstanceError):
        verdict.state = "FAIL"  # type: ignore[misc]

    # Single-stratum named POOLED still rejected; duplicate pair_id rejected
    with pytest.raises(ValueError, match="pooled|stratum"):
        lp.evaluate_parity_verdict(_make_pairs(10, stratum="F1:codex:warm"), profile="POOLED", seed=42, resamples=100)
    dup_pairs = _make_pairs(2)
    dup_pairs[1]["pair_id"] = "p-0"
    with pytest.raises(ValueError, match="Duplicate"):
        lp.evaluate_parity_verdict(dup_pairs, profile="F1:codex:warm", seed=42, resamples=100)

    # Negative 1: faster median, slower tail -> FAIL
    tail_slow = _make_pairs(100, cand_ms=80.0, live_ms=120.0)
    for idx in range(10):
        tail_slow[idx]["candidate_ms"] = 250.0
        tail_slow[idx]["stages_delta_ms"] = {"observe_ms": 120.0, "provider_ms": 10.0, "action_ms": 0.0}
    v_tail = lp.evaluate_parity_verdict(tail_slow, profile="F1:codex:warm", seed=42, resamples=2000)
    assert v_tail.state == "FAIL"
    assert v_tail.upper_p95_ms > 0.0
    assert v_tail.bottlenecks[0] == "observe_ms"

    # Negative 2: single wrong click -> FAIL
    one_wrong = _make_pairs(100, cand_ms=80.0, live_ms=120.0)
    one_wrong[0]["wrong_click"] = True
    assert lp.evaluate_parity_verdict(one_wrong, profile="F1:codex:warm", seed=42, resamples=500).state == "FAIL"

    # Negative 3: hidden failure -> FAIL
    one_hidden = _make_pairs(100, cand_ms=80.0, live_ms=120.0)
    one_hidden[0]["hidden_failure"] = True
    assert lp.evaluate_parity_verdict(one_hidden, profile="F1:codex:warm", seed=42, resamples=500).state == "FAIL"

    # Negative 4: mixed provider -> HOLD
    mixed = _make_pairs(100, cand_ms=80.0, live_ms=120.0)
    mixed[5]["provider"] = "agy"
    assert lp.evaluate_parity_verdict(mixed, profile="F1:codex:warm", seed=42, resamples=500).state == "HOLD"

    # Negative 5: pooled strata rejected
    pooled = _make_pairs(50, stratum="F1:codex:warm") + _make_pairs(50, stratum="F2:codex:warm")
    with pytest.raises(ValueError, match="pooled|stratum"):
        lp.evaluate_parity_verdict(pooled, profile="POOLED", seed=42, resamples=500)

    # Boundary: insufficient pairs (<100) -> HOLD
    short = _make_pairs(20, cand_ms=80.0, live_ms=120.0)
    assert lp.evaluate_parity_verdict(short, profile="F1:codex:warm", seed=42, resamples=500).state == "HOLD"

    # Resilience: bench_cu stage bottleneck ranker sorts descending by mean delta ms (tie-break alphabetically) and ignores bool/non-num
    ranked = bench.rank_stage_bottlenecks([
        {"action_ms": 10.0, "observe_ms": 50.0, "provider_ms": 10.0, "bad": True, "skip": "x"},
        {"action_ms": 10.0, "observe_ms": 70.0, "provider_ms": 20.0},
    ])
    assert ranked == [("observe_ms", 60.0), ("provider_ms", 15.0), ("action_ms", 10.0)]
    ranked_tie = bench.rank_stage_bottlenecks([{"z_ms": 5.0, "a_ms": 5.0}])
    assert ranked_tie == [("a_ms", 5.0), ("z_ms", 5.0)]


def test_m38_positive_negative_boundary_resilience_acceptance_record_gate(tmp_path: Path) -> None:
    """M38: AcceptanceRecord requires valid Swift/Rust/JS/bundle receipts and all F1-F7 PASS cells; preserves HOLD honestly."""
    from dataclasses import FrozenInstanceError

    lp = _load_live_parity()
    assert hasattr(lp, "AcceptanceRecord")
    assert hasattr(lp, "build_acceptance_manifest")
    assert hasattr(lp, "verify_acceptance_manifest")

    ok_receipts = {
        "M15": {"passed": True, "score": 100.0},
        "M17": {"passed": True, "score": 100.0},
        "M19": {"passed": True, "score": 100.0},
        "M30": {"passed": True, "score": 100.0},
        "M31_rust": {"passed": True},
        "M32_js": {"passed": True},
        "M34_bundle": {"usage_keys": True, "smoke_ok": True},
    }
    all_pass_cells = [
        {"profile": f"F{i}:codex:warm", "pairs": 100, "accuracy_delta": 0.0, "upper_p50_ms": -5.0, "upper_p95_ms": -2.0, "state": "PASS"}
        for i in range(1, 8)
    ]

    # Positive: complete receipts + all mandatory cells PASS -> PASS
    acc_pass = lp.build_acceptance_manifest(
        candidate_sha="a" * 40,
        reference_sha="b" * 40,
        native_receipts=ok_receipts,
        cell_verdicts=all_pass_cells,
        unsupported_capabilities=(),
    )
    assert acc_pass["acceptance_record"]["decision"] == "PASS"
    rec = lp.AcceptanceRecord(**acc_pass["acceptance_record"])
    with pytest.raises(FrozenInstanceError):
        rec.decision = "FAIL"  # type: ignore[misc]
    v_pass = lp.verify_acceptance_manifest(acc_pass, require_parity=True)
    assert v_pass["eligible"] is True and v_pass["decision"] == "PASS"

    # Negative: missing live holdout cells -> HOLD (nonzero under --require-parity!)
    acc_hold = lp.build_acceptance_manifest(
        candidate_sha="a" * 40,
        reference_sha="b" * 40,
        native_receipts=ok_receipts,
        cell_verdicts=[],
        hold_reasons=("live_2800_pair_holdout_not_executed",),
    )
    assert acc_hold["acceptance_record"]["decision"] == "HOLD"
    v_hold = lp.verify_acceptance_manifest(acc_hold, require_parity=True)
    assert v_hold["eligible"] is False and v_hold["decision"] == "HOLD"

    # Negative: any FAIL cell forces FAIL
    fail_cells = [*all_pass_cells[:-1], {**all_pass_cells[-1], "state": "FAIL"}]
    acc_fail = lp.build_acceptance_manifest(
        candidate_sha="a" * 40,
        reference_sha="b" * 40,
        native_receipts=ok_receipts,
        cell_verdicts=fail_cells,
    )
    assert acc_fail["acceptance_record"]["decision"] == "FAIL"

    # Boundary: missing/failing Swift, Rust, JS, bundle receipts or missing SHA prevent PASS
    for bad_key, bad_val in (
        ("M30", {"passed": False, "score": 60.0}),
        ("M31_rust", {"passed": False}),
        ("M32_js", "not-a-dict"),
        ("M34_bundle", {"usage_keys": False, "smoke_ok": True}),
    ):
        acc_bad_r = lp.build_acceptance_manifest(
            candidate_sha="a" * 40,
            reference_sha="b" * 40,
            native_receipts={**ok_receipts, bad_key: bad_val},
            cell_verdicts=all_pass_cells,
        )
        assert acc_bad_r["acceptance_record"]["decision"] == "HOLD", bad_key
        assert any(bad_key in r for r in acc_bad_r["reasons"]), bad_key

    no_sha = lp.build_acceptance_manifest(
        candidate_sha="",
        reference_sha="b" * 40,
        native_receipts=ok_receipts,
        cell_verdicts=all_pass_cells,
    )
    assert "missing_build_sha" in no_sha["reasons"]
    assert no_sha["acceptance_record"]["decision"] == "HOLD"

    # Resilience: CLI verify --manifest acceptance.json --require-parity --json returns nonzero on HOLD and 0 on PASS
    p_hold = tmp_path / "hold.json"
    p_hold.write_text(json.dumps(acc_hold), encoding="utf-8")
    r_hold = subprocess.run(  # nosec B603
        [sys.executable, str(LIVE_PARITY_PATH), "verify", "--manifest", str(p_hold), "--require-parity", "--json"],
        capture_output=True, text=True, timeout=20, shell=False, check=False,
    )
    assert r_hold.returncode != 0
    assert json.loads(r_hold.stdout)["decision"] == "HOLD"

    p_pass = tmp_path / "pass.json"
    p_pass.write_text(json.dumps(acc_pass), encoding="utf-8")
    r_pass = subprocess.run(  # nosec B603
        [sys.executable, str(LIVE_PARITY_PATH), "verify", "--manifest", str(p_pass), "--require-parity", "--json"],
        capture_output=True, text=True, timeout=20, shell=False, check=False,
    )
    assert r_pass.returncode == 0, r_pass.stdout
    assert json.loads(r_pass.stdout)["decision"] == "PASS"


def test_m59_positive_negative_boundary_resilience_surface_parity() -> None:
    """M59: SurfaceParity enforces per-entry parity and rejects reference-only, stale hash, mixed route, or slower tail."""
    lp = _load_live_parity()
    assert hasattr(lp, "SurfaceParity")
    assert hasattr(lp, "evaluate_surface_parity")

    # Positive: clean matching entry with >= 100 pairs and p50/p95 <= 0 passes
    good = [
        {"pair_id": f"p{i}", "stratum": "F1:codex:warm", "provider": "codex", "entry": "cli",
         "candidate_ms": 180.0, "live_ms": 200.0, "candidate_first_correct": True, "candidate_verified": True,
         "live_first_correct": True, "live_verified": True, "wrong_click": False, "hidden_failure": False}
        for i in range(100)
    ]
    sp = lp.evaluate_surface_parity(
        entry="cli", pairs=good, expected_candidate_sha="a" * 40, actual_candidate_sha="a" * 40,
        expected_tarball_sha="b" * 64, actual_tarball_sha="b" * 64,
    )
    assert isinstance(sp, lp.SurfaceParity)
    assert sp.entry == "cli"
    assert sp.coverage == 100
    assert sp.verdict == "PASS"
    with pytest.raises(FrozenInstanceError):
        sp.verdict = "FAIL"  # type: ignore[misc]

    # Negative: faster median but slower p95 tail MUST FAIL
    slower_tail = [
        {**r, "candidate_ms": (120.0 if i < 90 else 450.0)} for i, r in enumerate(good)
    ]
    sp_tail = lp.evaluate_surface_parity(
        entry="cli", pairs=slower_tail, expected_candidate_sha="a" * 40, actual_candidate_sha="a" * 40,
        expected_tarball_sha="b" * 64, actual_tarball_sha="b" * 64,
    )
    assert sp_tail.verdict == "FAIL"

    # Negative: stale candidate SHA or stale tarball SHA fails closed
    stale_sha = lp.evaluate_surface_parity(
        entry="cli", pairs=good, expected_candidate_sha="a" * 40, actual_candidate_sha="c" * 40,
        expected_tarball_sha="b" * 64, actual_tarball_sha="b" * 64,
    )
    assert stale_sha.verdict == "FAIL"
    stale_tgz = lp.evaluate_surface_parity(
        entry="cli", pairs=good, expected_candidate_sha="a" * 40, actual_candidate_sha="a" * 40,
        expected_tarball_sha="b" * 64, actual_tarball_sha="d" * 64,
    )
    assert stale_tgz.verdict == "FAIL"

    # Boundary: zero samples HOLDs; mixed entry routes FAIL
    empty = lp.evaluate_surface_parity(
        entry="mcp", pairs=[], expected_candidate_sha="a" * 40, actual_candidate_sha="a" * 40,
        expected_tarball_sha="b" * 64, actual_tarball_sha="b" * 64,
    )
    assert empty.coverage == 0 and empty.verdict == "HOLD"

    mixed = [{**good[0], "entry": "mcp"}, *good[1:]]
    with pytest.raises(ValueError, match="mixed|entry"):
        lp.evaluate_surface_parity(
            entry="cli", pairs=mixed, expected_candidate_sha="a" * 40, actual_candidate_sha="a" * 40,
            expected_tarball_sha="b" * 64, actual_tarball_sha="b" * 64,
        )

    # Resilience: invalid entry name rejected
    with pytest.raises(ValueError, match="entry"):
        lp.evaluate_surface_parity(
            entry="unknown", pairs=good, expected_candidate_sha="a" * 40, actual_candidate_sha="a" * 40,
            expected_tarball_sha="b" * 64, actual_tarball_sha="b" * 64,
        )


def test_m61_positive_negative_boundary_resilience_joint_verdict(tmp_path: Path) -> None:
    """M61: JointVerdict combines M38, offline tarball, and per-entry verdicts; fails closed on HOLD/FAIL."""
    lp = _load_live_parity()
    assert hasattr(lp, "JointVerdict")
    assert hasattr(lp, "build_joint_acceptance_manifest")

    ok_surfaces = [lp.SurfaceParity(entry=e, coverage=100, verdict="PASS") for e in ("studio", "cli", "mcp", "solo")]
    ok_native = {
        **{k: {"passed": True, "score": 100.0} for k in ("M15", "M17", "M19", "M30")},
        "M31_rust": {"passed": True},
        "M32_js": {"passed": True},
        "M34_bundle": {"usage_keys": True, "smoke_ok": True},
    }
    # Positive: full valid joint manifest passes verify --require-parity
    m_pass = lp.build_joint_acceptance_manifest(
        candidate_sha="a" * 40, reference_sha="b" * 40, m38_decision="PASS",
        tarball_sha256="c" * 64, p2_budget_passed=True, empty_client_verified=True,
        surface_verdicts=ok_surfaces, native_receipts=ok_native,
    )
    assert m_pass["joint_verdict"]["verdict"] == "PASS"
    assert m_pass["joint_verdict"]["coverage"] == 400
    assert lp.verify_acceptance_manifest(m_pass, require_parity=True)["eligible"] is True

    # Negative: M38 HOLD or missing entry forces HOLD and exit 1 on CLI
    m_hold = lp.build_joint_acceptance_manifest(
        candidate_sha="a" * 40, reference_sha="b" * 40, m38_decision="HOLD",
        tarball_sha256="c" * 64, p2_budget_passed=True, empty_client_verified=True,
        surface_verdicts=ok_surfaces[:3], native_receipts=ok_native,
        hold_reasons=("live_11200_pair_holdout_not_executed",),
    )
    assert m_hold["acceptance_record"]["decision"] == "HOLD"
    assert "missing_entry:solo" in m_hold["reasons"]
    p_hold = tmp_path / "joint_hold.json"
    p_hold.write_text(json.dumps(m_hold), encoding="utf-8")
    r_hold = subprocess.run(  # nosec B603
        [sys.executable, str(LIVE_PARITY_PATH), "verify", "--manifest", str(p_hold), "--require-parity", "--json"],
        capture_output=True, text=True, timeout=20, shell=False, check=False,
    )
    assert r_hold.returncode != 0
    assert json.loads(r_hold.stdout)["decision"] == "HOLD"

    # Boundary & Resilience: one FAIL entry overrides everything to FAIL; missing sha/budget/client/entry HOLDs
    fail_surfaces = [*ok_surfaces[:3], lp.SurfaceParity(entry="solo", coverage=100, verdict="FAIL")]
    m_fail = lp.build_joint_acceptance_manifest(
        candidate_sha="a" * 40, reference_sha="b" * 40, m38_decision="PASS",
        tarball_sha256="c" * 64, p2_budget_passed=True, empty_client_verified=True,
        surface_verdicts=fail_surfaces, native_receipts=ok_native,
    )
    assert m_fail["acceptance_record"]["decision"] == "FAIL"
    assert "entry_parity_failed" in m_fail["reasons"]
    assert lp.verify_acceptance_manifest(m_fail, require_parity=True)["eligible"] is False

    m_bad_meta = lp.build_joint_acceptance_manifest(
        candidate_sha="", reference_sha="b" * 40, m38_decision="PASS",
        tarball_sha256="short", p2_budget_passed=False, empty_client_verified=False,
        surface_verdicts=[lp.SurfaceParity(entry="studio", coverage=0, verdict="HOLD")],
        native_receipts=ok_native,
    )
    assert m_bad_meta["acceptance_record"]["decision"] == "HOLD"
    for r in ("missing_build_sha", "missing_tarball_sha256", "p2_budget_not_passed", "empty_client_not_verified", "entry_hold:studio", "missing_entry:cli", "missing_entry:mcp", "missing_entry:solo"):
        assert r in m_bad_meta["reasons"], r
    m_no_ref = lp.build_joint_acceptance_manifest(
        candidate_sha="a" * 40, reference_sha="", m38_decision="PASS",
        tarball_sha256="c" * 64, p2_budget_passed=True, empty_client_verified=True,
        surface_verdicts=ok_surfaces, native_receipts=ok_native,
    )
    assert "missing_build_sha" in m_no_ref["reasons"]
    assert m_no_ref["acceptance_record"]["decision"] == "HOLD"
    m_no_m38 = lp.build_joint_acceptance_manifest(
        candidate_sha="a" * 40, reference_sha="b" * 40, m38_decision="",
        tarball_sha256="c" * 64, p2_budget_passed=True, empty_client_verified=True,
        surface_verdicts=ok_surfaces, native_receipts=ok_native,
    )
    assert "m38_status_missing" in m_no_m38["reasons"]
    assert m_no_m38["p2_budget_passed"] is True
    assert m_no_m38["empty_client_verified"] is True
    assert m_bad_meta["p2_budget_passed"] is False
    assert m_bad_meta["empty_client_verified"] is False
    assert m_fail["joint_verdict"]["verdict"] == "FAIL"
    assert m_hold["joint_verdict"]["verdict"] == "HOLD"
    assert m_hold["m38_decision"] == "HOLD"
    assert m_pass["m38_decision"] == "PASS"
    assert m_pass["tarball_sha256"] == "c" * 64
    assert m_pass["schema_version"] == 2
    assert m_pass["reasons"] == []
