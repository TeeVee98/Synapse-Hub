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


def test_negative_npm_import_refuses_invalid_payload(tmp_path, monkeypatch):
    """A second Python installation must never mask a corrupt npm runtime."""
    import json
    import pytest
    import tools

    monkeypatch.setattr(tools, "_TOOLS_DIR", str(tmp_path / "tools"))
    monkeypatch.setattr(tools, "_CU_MATERIALIZED_ROOT", None)
    finder = tools._ToolsDomainRedirectFinder()
    assert finder.find_spec("tools.computer_use", None) is None
    archive = tmp_path / "tools/core/cu_runtime.tar.xz"
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b"invalid")
    manifest = tmp_path / "package.json"
    with pytest.raises(ImportError, match="Computer Use"):
        finder.find_spec("tools.computer_use", None)
    archive.unlink()
    for payload in (None, {}, {"file": "tools/core/cu_runtime.tar.xz", "sha256": "0" * 64}):
        manifest.write_text(json.dumps({"synapseCuPayload": payload}), encoding="utf-8")
        with pytest.raises(ImportError, match="Computer Use"):
            finder.find_spec("tools.computer_use", None)
    archive.write_bytes(b"invalid")
    with pytest.raises(ImportError, match="integrity verification failed"):
        finder.find_spec("tools.computer_use", None)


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


def test_m56_positive_negative_boundary_resilience_resolved_assets(tmp_path: Path) -> None:
    """M56: ensure_cu_runtime_materialized verifies digests, rejects traversal/symlinks/tamper, and resolves CU lazily."""
    from dataclasses import FrozenInstanceError
    import json
    import pytest
    import tarfile
    import io
    from tools.core import cu_payload

    # Build a synthetic package root holding the real deterministic archive
    pkg = tmp_path / "pkg"
    (pkg / "tools" / "core").mkdir(parents=True)
    archive = pkg / cu_payload.PAYLOAD_REL
    info = cu_payload.build_cu_payload_archive(REPO_ROOT, archive)
    (pkg / "package.json").write_text(
        json.dumps({"name": "test", "synapseCuPayload": {"file": cu_payload.PAYLOAD_REL, "sha256": info.integrity, "files": info.files}}),
        encoding="utf-8",
    )
    cache_root = tmp_path / "cache"
    res1 = cu_payload.ensure_cu_runtime_materialized(pkg, cache_root=cache_root)
    assert isinstance(res1, cu_payload.ResolvedAssets)
    assert res1.origin == "materialized"
    assert res1.digest == info.integrity
    assert (Path(res1.cache_dir) / "tools" / "computer_use" / "__init__.py").is_file()
    assert (Path(res1.cache_dir) / "tools" / "computer_use" / "drivers" / "playwright_bridge.mjs").is_file()
    assert (Path(res1.cache_dir) / "desktop" / "mac" / "LiveHelper.swift").is_file()
    res2 = cu_payload.ensure_cu_runtime_materialized(pkg, cache_root=cache_root)
    assert res2.origin == "cache"
    assert res2.cache_dir == res1.cache_dir
    with pytest.raises(FrozenInstanceError):
        res1.origin = "fake"  # type: ignore[misc]

    # Negative: tampered archive rejected
    tampered_pkg = tmp_path / "tampered"
    (tampered_pkg / "tools" / "core").mkdir(parents=True)
    (tampered_pkg / cu_payload.PAYLOAD_REL).write_bytes(b"corrupt")
    (tampered_pkg / "package.json").write_text(
        json.dumps({"name": "t", "synapseCuPayload": {"file": cu_payload.PAYLOAD_REL, "sha256": info.integrity, "files": info.files}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        cu_payload.ensure_cu_runtime_materialized(tampered_pkg, cache_root=tmp_path / "c2")

    # Boundary: archive containing traversal or symlink member rejected
    evil_tar = tmp_path / "evil.tar.xz"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as tf:
        ti = tarfile.TarInfo(name="../escape.py")
        ti.size = 1
        tf.addfile(ti, io.BytesIO(b"x"))
    evil_tar.write_bytes(buf.getvalue())
    import hashlib
    evil_sha = hashlib.sha256(evil_tar.read_bytes()).hexdigest()
    assert cu_payload.verify_cu_payload_archive(evil_tar, expected_sha256=evil_sha) is False

    # Resilience: tools/__init__.py exposes lazy CU materialization helper without affecting non-CU imports
    import tools as tools_pkg
    assert hasattr(tools_pkg, "_resolve_materialized_cu_root")
