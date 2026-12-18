#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_homebrew_formula.py — 4-Scenario Verification Suite for Homebrew Formula & Multi-Arch Binaries
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest.mock import patch

import pytest

from tools.hub.generate_homebrew_formula import (
    HomebrewFormulaInputDTO,
    collect_checksums_from_bin_dir,
    compute_sha256_file,
    parse_checksums_file,
    render_homebrew_formula,
    verify_ruby_syntax,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BUILD_BINARIES_YML = REPO_ROOT / ".github" / "workflows" / "build_binaries.yml"
RELEASE_YML = REPO_ROOT / ".github" / "workflows" / "release.yml"


def _create_fake_bin_dir(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "dist" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for name in (
        "synapse-macos-arm64",
        "synapse-macos-x64",
        "synapse-linux-arm64",
        "synapse-linux-x64",
        "synapse-windows-x64.exe",
    ):
        (bin_dir / name).write_bytes(f"binary-payload-{name}".encode("utf-8"))
    return bin_dir


# ---------------------------------------------------------------------------
# 1. POSITIVE: Multi-Arch Formula Generation, Symlinks, Ruby Syntax & Workflow Parity
# ---------------------------------------------------------------------------


def test_positive_generates_verified_multi_arch_homebrew_formula(tmp_path: Path) -> None:
    bin_dir = _create_fake_bin_dir(tmp_path)
    # Distractor artifacts that must be ignored by collect_checksums_from_bin_dir
    (bin_dir / "synapse-subdir").mkdir()
    (bin_dir / "README.txt").write_text("ignore me", encoding="utf-8")
    (bin_dir / "synapse-macos-arm64.sha256").write_text("deadbeef", encoding="utf-8")

    sums_path = bin_dir / "SHA256SUMS.txt"
    checksums = collect_checksums_from_bin_dir(bin_dir, write_sums_path=sums_path)
    assert set(checksums.keys()) == {
        "synapse-macos-arm64",
        "synapse-macos-x64",
        "synapse-linux-arm64",
        "synapse-linux-x64",
        "synapse-windows-x64.exe",
    }
    expected_arm_sha = hashlib.sha256(b"binary-payload-synapse-macos-arm64").hexdigest()
    assert compute_sha256_file(bin_dir / "synapse-macos-arm64") == expected_arm_sha
    assert checksums["synapse-macos-arm64"] == expected_arm_sha

    # Add comment and blank lines to verify parser resilience
    sums_path.write_text("# Header comment\n\n" + sums_path.read_text(encoding="utf-8"), encoding="utf-8")
    assert sums_path.is_file()
    parsed = parse_checksums_file(sums_path)
    assert parsed == checksums

    formula_out = tmp_path / "Formula" / "synapse-hub.rb"
    inp = HomebrewFormulaInputDTO(version="v5.6.0", repo_slug="TeeVee98/Synapse-Hub", checksums_by_asset=parsed)
    with pytest.raises(FrozenInstanceError):
        inp.version = "0.0.0"  # type: ignore[misc]

    result = render_homebrew_formula(inp, str(formula_out), verify=True)
    with pytest.raises(FrozenInstanceError):
        result.version = "0.0.0"  # type: ignore[misc]
    if shutil.which("ruby"):
        assert result.ruby_syntax_verified is True
    assert result.version == "5.6.0"
    assert result.platforms_included == ("macos-arm64", "macos-x64", "linux-arm64", "linux-x64")
    content = formula_out.read_text(encoding="utf-8")
    assert 'class SynapseHub < Formula' in content
    assert 'license "MIT"' in content
    assert 'bin.install binary_name => "synapse"' in content
    assert 'bin.install_symlink "synapse" => "synapse-hub"' in content
    assert 'bin.install_symlink "synapse" => "agent-qa"' in content
    assert 'https://github.com/TeeVee98/Synapse-Hub/releases/download/v5.6.0/synapse-macos-arm64' in content
    assert 'https://github.com/TeeVee98/Synapse-Hub/releases/download/v5.6.0/synapse-macos-x64' in content
    assert 'https://github.com/TeeVee98/Synapse-Hub/releases/download/v5.6.0/synapse-linux-arm64' in content
    assert 'https://github.com/TeeVee98/Synapse-Hub/releases/download/v5.6.0/synapse-linux-x64' in content

    # Verify build_binaries.yml covers all 5 targets
    bb_text = BUILD_BINARIES_YML.read_text(encoding="utf-8")
    for asset in ("synapse-linux-x64", "synapse-linux-arm64", "synapse-macos-arm64", "synapse-macos-x64", "synapse-windows-x64.exe"):
        assert asset in bb_text, f"Missing binary target in build_binaries.yml: {asset}"


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Malformed SHA-256, Missing Platform Binary & Bad SemVer Fail Closed
# ---------------------------------------------------------------------------


def test_negative_invalid_sha_missing_platform_and_bad_semver_raise(tmp_path: Path) -> None:
    good_sha = "a" * 64
    out = str(tmp_path / "synapse-hub.rb")

    # Malformed 32-char SHA-256
    with pytest.raises(ValueError, match="SHA-256"):
        render_homebrew_formula(
            HomebrewFormulaInputDTO(
                version="5.6.0",
                repo_slug="TeeVee98/Synapse-Hub",
                checksums_by_asset={
                    "synapse-macos-arm64": "deadbeef" * 4,
                    "synapse-macos-x64": good_sha,
                    "synapse-linux-arm64": good_sha,
                    "synapse-linux-x64": good_sha,
                },
            ),
            out,
        )

    # Missing required platform asset
    with pytest.raises(ValueError, match="synapse-linux-arm64"):
        render_homebrew_formula(
            HomebrewFormulaInputDTO(
                version="5.6.0",
                repo_slug="TeeVee98/Synapse-Hub",
                checksums_by_asset={
                    "synapse-macos-arm64": good_sha,
                    "synapse-macos-x64": good_sha,
                    "synapse-linux-x64": good_sha,
                },
            ),
            out,
        )

    # Invalid SemVer & traversal repo slug
    with pytest.raises(ValueError, match="SemVer"):
        render_homebrew_formula(
            HomebrewFormulaInputDTO(version="not-a-ver", repo_slug="TeeVee98/Synapse-Hub", checksums_by_asset={}),
            out,
        )
    with pytest.raises(ValueError, match="slug"):
        render_homebrew_formula(
            HomebrewFormulaInputDTO(version="5.6.0", repo_slug="../bad", checksums_by_asset={}),
            out,
        )
    with pytest.raises(ValueError, match="slug"):
        render_homebrew_formula(
            HomebrewFormulaInputDTO(version="5.6.0", repo_slug="no-slash-slug", checksums_by_asset={}),
            out,
        )
    with pytest.raises(ValueError, match="slug"):
        render_homebrew_formula(
            HomebrewFormulaInputDTO(version="5.6.0", repo_slug="owner/re..po", checksums_by_asset={}),
            out,
        )

    # verify_ruby_syntax: missing ruby returns False; invalid ruby raises ValueError; subprocess flags checked
    dummy_rb = tmp_path / "bad.rb"
    dummy_rb.write_text("class Broken <\n", encoding="utf-8")
    with patch("tools.hub.generate_homebrew_formula.shutil.which", return_value=None):
        assert verify_ruby_syntax(dummy_rb) is False

    seen_kwargs: dict = {}

    def fake_run(cmd, **kwargs):
        seen_kwargs.update(kwargs)
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="syntax error")

    with patch("tools.hub.generate_homebrew_formula.shutil.which", return_value="/usr/bin/ruby"):
        with patch("tools.hub.generate_homebrew_formula.subprocess.run", side_effect=fake_run):
            with pytest.raises(ValueError, match="syntax error"):
                verify_ruby_syntax(dummy_rb)
    assert seen_kwargs.get("capture_output") is True
    assert seen_kwargs.get("text") is True
    assert seen_kwargs.get("check") is False

    def ok_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout="Syntax OK", stderr="")

    with patch("tools.hub.generate_homebrew_formula.shutil.which", return_value="/usr/bin/ruby"):
        with patch("tools.hub.generate_homebrew_formula.subprocess.run", side_effect=ok_run):
            assert verify_ruby_syntax(dummy_rb) is True


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Prerelease SemVer & Empty Output Path Handling
# ---------------------------------------------------------------------------


def test_boundary_prerelease_version_and_empty_output_path(tmp_path: Path) -> None:
    sha = "b" * 64
    dto = HomebrewFormulaInputDTO(
        version="v5.7.0-rc.1",
        repo_slug="TeeVee98/Synapse-Hub",
        checksums_by_asset={
            "synapse-macos-arm64": sha,
            "synapse-macos-x64": sha,
            "synapse-linux-arm64": sha,
            "synapse-linux-x64": sha,
        },
    )
    out_file = tmp_path / "rc.rb"
    res = render_homebrew_formula(dto, str(out_file), verify=False)
    assert res.version == "5.7.0-rc.1"
    assert 'version "5.7.0-rc.1"' in out_file.read_text(encoding="utf-8")

    with pytest.raises(ValueError):
        render_homebrew_formula(dto, "")


# ---------------------------------------------------------------------------
# 4. RESILIENCE & CLI CONTRACT: CLI --bin-dir --write-checksums --verify --json
# ---------------------------------------------------------------------------


def test_resilience_cli_json_and_release_workflow_integration(tmp_path: Path) -> None:
    bin_dir = _create_fake_bin_dir(tmp_path)
    sums_out = tmp_path / "SHA256SUMS.txt"
    formula_out = tmp_path / "Formula" / "synapse-hub.rb"

    proc = run_cli_inprocess(
        [
            sys.executable,
            "tools/hub/generate_homebrew_formula.py",
            "--version",
            "v5.6.0",
            "--bin-dir",
            str(bin_dir),
            "--write-checksums",
            str(sums_out),
            "--output",
            str(formula_out),
            "--verify",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["version"] == "5.6.0"
    assert len(payload["platforms_included"]) == 4
    assert sums_out.is_file()
    assert formula_out.is_file()

    # Verify release.yml integrates SHA256SUMS.txt and fail-safe publish-homebrew job
    rel_text = RELEASE_YML.read_text(encoding="utf-8")
    assert "SHA256SUMS.txt" in rel_text
    assert "publish-homebrew:" in rel_text
    assert "HOMEBREW_TAP_TOKEN" in rel_text


def test_macos_binaries_require_native_architecture_before_attestation():
    import yaml

    job = yaml.safe_load((REPO_ROOT / ".github/workflows/build_binaries.yml").read_text())["jobs"]["build-binaries"]
    assert len(job["strategy"]["matrix"]["include"]) == 5
    for clause in ("matrix.os == 'macos-latest'", "github.event_name == 'push'",
                   "startsWith(github.ref, 'refs/tags/v')", "vars.MACOS_ARM_XLARGE == 'true'",
                   "&& 'macos-latest-xlarge' || matrix.os"):
        assert clause in job["runs-on"]
    steps = job["steps"]
    index = next(i for i, step in enumerate(steps) if step["name"] == "Check native macOS binary")
    assert index < next(i for i, step in enumerate(steps) if "Attest Standalone" in step["name"])
    check = steps[index]
    assert check["if"] == "runner.os == 'macOS'"
    for term in ("RUNNER_ARCH", "uname -m", "lipo -archs", "arm64", "x86_64"):
        assert term in check["run"]
