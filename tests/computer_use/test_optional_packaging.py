# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Tests for M2 optional packaging extras and MIT attribution in NOTICE."""

from __future__ import annotations

from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 fallback (tomli pinned in requirements.lock)
    import tomli as tomllib  # type: ignore[import-not-found,no-redef]

REPO_ROOT = Path(__file__).resolve().parents[2]
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"
NOTICE_PATH = REPO_ROOT / "NOTICE"


def _load_pyproject() -> dict[str, object]:
    data = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_optional_packaging_positive_extras_defined() -> None:
    """Positive: computer-use and voice optional extras are declared cleanly."""
    data = _load_pyproject()
    project = data["project"]
    assert isinstance(project, dict)
    extras = project["optional-dependencies"]
    assert isinstance(extras, dict)
    assert "computer-use" in extras
    assert "voice" in extras
    assert any(str(dep).startswith("Pillow") for dep in extras["computer-use"])
    assert any(str(dep).startswith("sounddevice") for dep in extras["voice"])


def test_optional_packaging_negative_core_deps_and_no_websockets() -> None:
    """Negative: core dependencies stay empty and websockets is not mandatory."""
    data = _load_pyproject()
    project = data["project"]
    assert isinstance(project, dict)
    assert project["dependencies"] == []
    extras = project["optional-dependencies"]
    assert isinstance(extras, dict)
    cu_deps = [str(dep).lower() for dep in extras.get("computer-use", [])]
    assert not any("websockets" in dep for dep in cu_deps)


def test_optional_packaging_boundary_notice_attributions() -> None:
    """Boundary: NOTICE keeps original author and adds Freefall/Voice-control-agent MIT."""
    notice_bytes = NOTICE_PATH.read_bytes()
    assert not notice_bytes.startswith(b"\xef\xbb\xbf")
    notice_text = notice_bytes.decode("utf-8")
    assert "Thế Vị (@TeeVee98)" in notice_text
    assert "walidboulanouar/freefall" in notice_text
    assert "aievolutionpl/Voice-control-agent" in notice_text
    assert "MIT License" in notice_text


def test_optional_packaging_cli_resilience_pyproject_utf8_no_bom() -> None:
    """Resilience & Contract: pyproject.toml stays UTF-8 No BOM with valid metadata."""
    raw = PYPROJECT_PATH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    data = _load_pyproject()
    project = data["project"]
    assert isinstance(project, dict)
    assert project["name"] == "synapse-hub"
    assert project["requires-python"] == ">=3.10"


def test_m54_optional_packaging_js_and_swift_closure_inventory() -> None:
    """M54: Verify JS bridge helpers and macOS Swift sources exist for compact offline closure."""
    for rel in (
        "tools/computer_use/drivers/playwright_bridge.mjs",
        "tools/browser_helpers.js",
        "tools/network_signature.js",
        "desktop/mac/LiveHelper.swift",
        "desktop/mac/AXSession.swift",
        "desktop/mac/WindowCapture.swift",
        "desktop/mac/LivePanel.swift",
    ):
        assert (REPO_ROOT / rel).is_file(), f"Missing closure asset: {rel}"
