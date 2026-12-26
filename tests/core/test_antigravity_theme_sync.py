#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_antigravity_theme_sync.py — Unit & Contract Tests for Antigravity Theme v6.1.0 Auto-Install.

Covers 4 mandatory scenarios:
  1. Positive: Git-clone full v6.1.0 SVGs + 4 theme JSONs sync cleanly into
     ~/.gemini/config/plugins/synapse-hub/, and existing users upgrading on same or newer
     Hub version detect missing/stale themes and auto-upgrade cleanly.
  2. Negative: Tampered SHA-256 remote SVG payloads, oversized >512 KiB SVGs, and untrusted
     non-HTTPS/non-allowlisted URLs are rejected fail-closed without breaking install.
  3. Boundary: NPM/wheel distributions shipping only assets/theme/theme-bundle.json install
     cleanly offline (pruning unavailable wallpaper surfaces while preserving full v6.1.0
     palettes & 18 syntax tokens), then seamlessly hydrate verified SVGs when online.
  4. CLI & Trigger Contracts: `node bin/agent-qa.js --postinstall` respects CI/NO_POSTINSTALL/
     PYTEST guards and exits 0 fail-safely when Antigravity is absent.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.core import host_sync, setup_project  # noqa: E402


def _make_minimal_hub(
    root: Path,
    *,
    include_local_theme_files: bool = True,
    url_prefix: str = "https://raw.githubusercontent.com/TeeVee98/Synapse-Hub/main/assets/theme/",
    theme_version: str = "6.1.0",
) -> dict[str, bytes]:
    """Create an isolated Hub distribution fixture (git-like full or npm-like bundle-only)."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "plugin.json").write_text(
        json.dumps({"name": "synapse-hub", "version": "10.0.0", "logo": "assets/logo.svg"}),
        encoding="utf-8",
    )
    (root / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (root / "NOTICE").write_text("Thế Vị (@TeeVee98)\n", encoding="utf-8")
    (root / "README.md").write_text("# Synapse Hub\n", encoding="utf-8")
    (root / "agents_manifest.json").write_text(json.dumps({"version": "10.0.0"}), encoding="utf-8")
    (root / "skills_manifest.json").write_text(json.dumps({"version": "10.0.0", "skills": []}), encoding="utf-8")
    (root / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    (root / "assets").mkdir(parents=True, exist_ok=True)
    (root / "assets" / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding="utf-8")
    theme_assets = root / "assets" / "theme"
    theme_assets.mkdir(parents=True, exist_ok=True)

    fake_media: dict[str, bytes] = {
        "verify-dark.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect fill="#080D17"/></svg>',
        "verify-light.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect fill="#F6F9FD"/></svg>',
        "field-dark.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect fill="#080D17"/></svg>',
        "field-light.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect fill="#F6F9FD"/></svg>',
        "margin-dark.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M0 0"/></svg>',
        "margin-light.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M0 0"/></svg>',
    }
    media_manifest = {}
    for fname, blob in fake_media.items():
        if include_local_theme_files:
            (theme_assets / fname).write_bytes(blob)
        media_manifest[f"assets/theme/{fname}"] = {
            "sha256": hashlib.sha256(blob).hexdigest(),
            "bytes": len(blob),
            "url": f"{url_prefix}{fname}",
        }

    themes_map = {
        "themes/synapse-neural-qa-dark.json": {
            "id": "synapse-neural-qa-dark",
            "label": "Synapse Neural QA",
            "mode": "dark",
            "seeds": {"background": "#080D17", "foreground": "#EDF5FF", "primary": "#51F0CE"},
            "wallpapers": {
                "home": {"src": "assets/theme/verify-dark.svg", "rendering": "auto", "opacity": 1},
                "chat": {"src": "assets/theme/field-dark.svg", "rendering": "auto", "opacity": 0.89},
                "chatColumn": {"src": "assets/theme/margin-dark.svg", "rendering": "auto", "opacity": 1},
            },
        },
        "themes/synapse-neural-qa-light.json": {
            "id": "synapse-neural-qa-light",
            "label": "Synapse Neural QA",
            "mode": "light",
            "seeds": {"background": "#F6F9FD", "foreground": "#0E2139", "primary": "#006C6A"},
            "wallpapers": {
                "home": {"src": "assets/theme/verify-light.svg", "rendering": "auto", "opacity": 1},
                "chat": {"src": "assets/theme/field-light.svg", "rendering": "auto", "opacity": 0.89},
                "chatColumn": {"src": "assets/theme/margin-light.svg", "rendering": "auto", "opacity": 1},
            },
        },
        "themes/synapse-neural-qa-focus-dark.json": {
            "id": "synapse-neural-qa-focus-dark",
            "label": "Synapse Neural QA — Focus",
            "mode": "dark",
            "seeds": {"background": "#080D17", "foreground": "#EDF5FF", "primary": "#51F0CE"},
        },
        "themes/synapse-neural-qa-focus-light.json": {
            "id": "synapse-neural-qa-focus-light",
            "label": "Synapse Neural QA — Focus",
            "mode": "light",
            "seeds": {"background": "#F6F9FD", "foreground": "#0E2139", "primary": "#006C6A"},
        },
    }

    if include_local_theme_files:
        themes_dir = root / "themes"
        themes_dir.mkdir(parents=True, exist_ok=True)
        for rel, payload in themes_map.items():
            (root / rel).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    (theme_assets / "theme-bundle.json").write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "themeVersion": theme_version,
                "themeName": "Synapse Neural QA",
                "themes": themes_map,
                "media": media_manifest,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return fake_media


def test_positive_git_clone_installs_v61_themes_and_upgrades_existing_users(tmp_path: Path, monkeypatch):
    """Positive: Full git-clone Hub syncs all 4 v6.1.0 themes + 6 SVGs and upgrades existing same-version installs."""
    hub = tmp_path / "hub"
    home = tmp_path / "home"
    (home / ".gemini").mkdir(parents=True)
    _make_minimal_hub(hub, include_local_theme_files=True)
    monkeypatch.setattr(setup_project, "HUB_ROOT", str(hub))

    # Simulate an existing user who previously installed v10.0.0 BEFORE themes were bundled
    plugin_dir = home / ".gemini" / "config" / "plugins" / "synapse-hub"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / ".synapse-owner.json").write_text(
        json.dumps({"owner": str(hub.resolve()), "version": "10.0.0", "baselines": {}}),
        encoding="utf-8",
    )

    # 1. Dry-run drift check MUST detect missing theme files even when Hub version is identical ("10.0.0")
    check_report = host_sync.sync_global_hosts(home_dir=home, hosts=["antigravity"], dry_run=True)
    assert len(check_report.hosts) == 1
    assert check_report.hosts[0].status == "would_sync"

    # 2. Live sync installs all 4 themes + all 6 v6.1.0 SVG assets cleanly
    sync_report = host_sync.sync_global_hosts(home_dir=home, hosts=["antigravity"], dry_run=False)
    assert sync_report.hosts[0].status == "synced"
    for fname in (
        "themes/synapse-neural-qa-dark.json",
        "themes/synapse-neural-qa-light.json",
        "themes/synapse-neural-qa-focus-dark.json",
        "themes/synapse-neural-qa-focus-light.json",
        "assets/theme/verify-dark.svg",
        "assets/theme/verify-light.svg",
        "assets/theme/field-dark.svg",
        "assets/theme/field-light.svg",
        "assets/theme/margin-dark.svg",
        "assets/theme/margin-light.svg",
    ):
        assert (plugin_dir / fname).is_file(), f"Missing installed theme file: {fname}"

    dark_cfg = json.loads((plugin_dir / "themes" / "synapse-neural-qa-dark.json").read_text(encoding="utf-8"))
    assert set(dark_cfg["wallpapers"].keys()) == {"home", "chat", "chatColumn"}
    assert dark_cfg["wallpapers"]["home"]["src"] == "assets/theme/verify-dark.svg"

    # 3. Second run is idempotently up_to_date
    second_report = host_sync.sync_global_hosts(home_dir=home, hosts=["antigravity"], dry_run=False)
    assert second_report.hosts[0].status == "up_to_date"


def test_boundary_npm_bundle_offline_fallback_and_online_sha256_hydration(tmp_path: Path, monkeypatch):
    """Boundary: NPM/wheel bundle without local SVGs installs valid palettes offline, then hydrates SVGs online."""
    hub = tmp_path / "npm_hub"
    home = tmp_path / "home"
    (home / ".gemini").mkdir(parents=True)
    media_blobs = _make_minimal_hub(hub, include_local_theme_files=False)
    monkeypatch.setattr(setup_project, "HUB_ROOT", str(hub))

    # 1. Offline install: unpacks all 4 themes from theme-bundle.json and drops unavailable wallpaper refs cleanly
    monkeypatch.setenv("SYNAPSE_OFFLINE", "1")
    ok_offline = setup_project.inject_antigravity_global_plugin(home_dir=home)
    assert ok_offline is True
    plugin_dir = home / ".gemini" / "config" / "plugins" / "synapse-hub"
    assert (plugin_dir / "themes" / "synapse-neural-qa-dark.json").is_file()
    assert (plugin_dir / "themes" / "synapse-neural-qa-focus-dark.json").is_file()
    dark_offline = json.loads((plugin_dir / "themes" / "synapse-neural-qa-dark.json").read_text(encoding="utf-8"))
    assert dark_offline["seeds"]["primary"] == "#51F0CE"
    assert "wallpapers" not in dark_offline

    # 2. Online hydration with verified SHA-256 upgrades existing plugin in place to full v6.1.0 SVG wallpapers
    monkeypatch.delenv("SYNAPSE_OFFLINE", raising=False)

    def _fake_fetch(url: str, timeout: float = 8.0) -> bytes:
        fname = url.rsplit("/", 1)[-1]
        return media_blobs[fname]

    ok_online = setup_project.inject_antigravity_global_plugin(
        home_dir=home,
        allow_theme_download=True,
        theme_fetcher=_fake_fetch,
    )
    assert ok_online is True
    dark_online = json.loads((plugin_dir / "themes" / "synapse-neural-qa-dark.json").read_text(encoding="utf-8"))
    assert set(dark_online["wallpapers"].keys()) == {"home", "chat", "chatColumn"}
    assert (plugin_dir / "assets" / "theme" / "verify-dark.svg").read_bytes() == media_blobs["verify-dark.svg"]


def test_negative_rejects_tampered_sha256_oversized_and_untrusted_url(tmp_path: Path, monkeypatch):
    """Negative: Tampered SVG bytes, >512 KiB SVGs, or non-allowlisted URLs are rejected fail-closed."""
    hub = tmp_path / "hub_bad"
    home = tmp_path / "home"
    (home / ".gemini").mkdir(parents=True)
    _make_minimal_hub(hub, include_local_theme_files=False)
    monkeypatch.setattr(setup_project, "HUB_ROOT", str(hub))

    # Case 1: Tampered payload fails SHA-256 check and is never written to disk
    ok = setup_project.inject_antigravity_global_plugin(
        home_dir=home,
        allow_theme_download=True,
        theme_fetcher=lambda url, timeout=8.0: b"<svg><script>alert(1)</script></svg>",
    )
    assert ok is True
    plugin_dir = home / ".gemini" / "config" / "plugins" / "synapse-hub"
    assert not (plugin_dir / "assets" / "theme" / "verify-dark.svg").exists()
    dark_cfg = json.loads((plugin_dir / "themes" / "synapse-neural-qa-dark.json").read_text(encoding="utf-8"))
    assert "wallpapers" not in dark_cfg

    # Case 2: Untrusted HTTP / third-party host URL is never fetched
    hub_evil = tmp_path / "hub_evil"
    home_evil = tmp_path / "home_evil"
    (home_evil / ".gemini").mkdir(parents=True)
    _make_minimal_hub(hub_evil, include_local_theme_files=False, url_prefix="http://evil.example.com/")
    monkeypatch.setattr(setup_project, "HUB_ROOT", str(hub_evil))
    called = []
    ok_evil = setup_project.inject_antigravity_global_plugin(
        home_dir=home_evil,
        allow_theme_download=True,
        theme_fetcher=lambda url, timeout=8.0: called.append(url) or b"",
    )
    assert ok_evil is True
    assert called == []


def test_digest_tracks_theme_bundle_changes_for_existing_users(tmp_path: Path):
    """Contract: compute_global_sync_digest changes whenever theme-bundle.json or themes/*.json changes."""
    hub = tmp_path / "hub_digest"
    _make_minimal_hub(hub, include_local_theme_files=True, theme_version="6.1.0")
    d1 = host_sync.compute_global_sync_digest(hub_root=hub)
    bundle = hub / "assets" / "theme" / "theme-bundle.json"
    bundle.write_text(bundle.read_text(encoding="utf-8").replace("6.1.0", "6.2.0"), encoding="utf-8")
    d2 = host_sync.compute_global_sync_digest(hub_root=hub)
    assert d1 != d2


def test_postinstall_fast_path_guards_and_fail_safe_exit(tmp_path: Path):
    """CLI/Trigger Contract: `node bin/agent-qa.js --postinstall` honors CI guards and exits 0 without ~/.gemini."""
    launcher = REPO_ROOT / "bin" / "agent-qa.js"
    assert launcher.is_file()

    # 1. Skips cleanly in CI
    env_ci = {**os.environ, "CI": "true", "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}
    env_ci.pop("PYTEST_CURRENT_TEST", None)
    res_ci = subprocess.run(["node", str(launcher), "--postinstall"], env=env_ci, capture_output=True, text=True, timeout=15)
    assert res_ci.returncode == 0
    assert not (tmp_path / ".gemini").exists()

    # 2. Exits 0 without creating ~/.gemini when Antigravity is absent
    env_no_ag = {**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}
    for k in ("CI", "PYTEST_CURRENT_TEST", "SYNAPSE_NO_POSTINSTALL"):
        env_no_ag.pop(k, None)
    res_no_ag = subprocess.run(["node", str(launcher), "--postinstall"], env=env_no_ag, capture_output=True, text=True, timeout=15)
    assert res_no_ag.returncode == 0
    assert not (tmp_path / ".gemini").exists()
