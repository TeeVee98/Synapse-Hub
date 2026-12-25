# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Contract tests for automatic desktop app rebuild on git pull / Hub update."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from tools.hub import sync_desktop_app as sda


def _make_fake_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "desktop" / "ui").mkdir(parents=True)
    (repo / "desktop" / "src-tauri" / "src").mkdir(parents=True)
    (repo / ".github" / "release-tools").mkdir(parents=True)
    (repo / "desktop" / "package.py").write_text("# package\n", encoding="utf-8")
    (repo / "desktop" / "package.json").write_text('{"name":"desktop","version":"0.1.0"}\n', encoding="utf-8")
    (repo / "desktop" / "requirements.txt").write_text("# reqs\n", encoding="utf-8")
    (repo / "desktop" / "strings.vi.md").write_text("| hello | Xin chao |\n", encoding="utf-8")
    (repo / "desktop" / "ui" / "app.js").write_text("console.log('v1');\n", encoding="utf-8")
    (repo / "desktop" / "ui" / "vi.js").write_text("const VI = {};\n", encoding="utf-8")
    (repo / "desktop" / "src-tauri" / "src" / "main.rs").write_text("fn main() {}\n", encoding="utf-8")
    (repo / "skills_index.json").write_text('{"skills":[]}\n', encoding="utf-8")
    (repo / ".github" / "release-tools" / "pyinstaller.lock").write_text("# lock\n", encoding="utf-8")
    return repo


def _fake_toolchain() -> sda.ToolchainInfo:
    return sda.ToolchainInfo(
        python314="/opt/homebrew/bin/python3.14",
        cargo="/opt/homebrew/bin/cargo",
        rustc="/opt/homebrew/bin/rustc",
        npm="/opt/homebrew/bin/npm",
        missing=(),
    )


def _create_built_mac_app(repo: Path, marker: str = "new") -> Path:
    app = repo / "desktop" / "src-tauri" / "target" / "release" / "bundle" / "macos" / "Synapse Studio.app"
    eng = app / "Contents" / "Resources" / "engine"
    eng.mkdir(parents=True, exist_ok=True)
    (eng / "marker.txt").write_text(marker, encoding="utf-8")
    return app


def _is_desktop_package_build(cmd: list[str]) -> bool:
    return (
        any(str(part).replace("\\", "/").endswith("desktop/package.py") for part in cmd)
        and "--verify-engine" not in cmd
    )


def test_fingerprint_deterministic_and_ignores_generated_dirs(tmp_path: Path) -> None:
    repo = _make_fake_repo(tmp_path)
    fp1 = sda.compute_desktop_fingerprint(repo)
    fp2 = sda.compute_desktop_fingerprint(repo)
    assert fp1 == fp2
    assert len(fp1) == 64

    # Generated/ignored files must NOT alter fingerprint.
    (repo / "desktop" / "ui" / "vi.js").write_text("const VI = {a:'b'};\n", encoding="utf-8")
    (repo / "desktop" / "src-tauri" / "target" / "junk.bin").parent.mkdir(parents=True, exist_ok=True)
    (repo / "desktop" / "src-tauri" / "target" / "junk.bin").write_bytes(b"1234")
    (repo / "desktop" / "node_modules" / "pkg").mkdir(parents=True, exist_ok=True)
    (repo / "desktop" / "node_modules" / "pkg" / "index.js").write_text("x", encoding="utf-8")
    (repo / "desktop" / "__pycache__").mkdir(parents=True, exist_ok=True)
    (repo / "desktop" / "__pycache__" / "a.pyc").write_bytes(b"pyc")
    assert sda.compute_desktop_fingerprint(repo) == fp1

    # Relevant source changes MUST alter fingerprint.
    (repo / "desktop" / "ui" / "app.js").write_text("console.log('v2');\n", encoding="utf-8")
    fp3 = sda.compute_desktop_fingerprint(repo)
    assert fp3 != fp1

    (repo / "skills_index.json").write_text('{"skills":[{"id":"x"}]}\n', encoding="utf-8")
    fp4 = sda.compute_desktop_fingerprint(repo)
    assert fp4 != fp3


def test_evaluate_sync_need_branches(tmp_path: Path) -> None:
    repo = _make_fake_repo(tmp_path)
    install_dir = tmp_path / "Applications" / "Synapse Studio"
    bundle_path = install_dir / "Synapse Studio.app"

    # Opt-out env skips cleanly.
    d_disabled = sda.evaluate_sync_need(
        repo,
        install_dir=install_dir,
        post_merge=True,
        force=False,
        env={"SYNAPSE_AUTO_BUILD_DESKTOP": "0"},
        toolchain=_fake_toolchain(),
        platform_name="darwin",
    )
    assert d_disabled.status == "skipped_disabled"

    # Missing desktop/package.py skips cleanly.
    empty_repo = tmp_path / "empty"
    empty_repo.mkdir()
    d_no_desktop = sda.evaluate_sync_need(
        empty_repo,
        install_dir=install_dir,
        post_merge=False,
        force=False,
        env={},
        toolchain=_fake_toolchain(),
        platform_name="darwin",
    )
    assert d_no_desktop.status == "skipped_no_desktop"

    # Post-merge with only README.md changed -> up_to_date without building.
    d_unrelated = sda.evaluate_sync_need(
        repo,
        install_dir=install_dir,
        post_merge=True,
        force=False,
        env={},
        toolchain=_fake_toolchain(),
        changed_files=["README.md", "docs/notes.md"],
        platform_name="darwin",
    )
    assert d_unrelated.status == "up_to_date"
    assert d_unrelated.reason == "no_desktop_changes_in_merge"

    # Post-merge touching desktop/ui/app.js -> needs_build.
    d_changed = sda.evaluate_sync_need(
        repo,
        install_dir=install_dir,
        post_merge=True,
        force=False,
        env={},
        toolchain=_fake_toolchain(),
        changed_files=["README.md", "desktop/ui/app.js"],
        platform_name="darwin",
    )
    assert d_changed.status == "needs_build"

    # Missing state in manual mode -> needs_build.
    d_manual = sda.evaluate_sync_need(
        repo,
        install_dir=install_dir,
        post_merge=False,
        force=False,
        env={},
        toolchain=_fake_toolchain(),
        platform_name="darwin",
    )
    assert d_manual.status == "needs_build"

    # Matching fingerprint + existing bundle -> up_to_date.
    bundle_path.mkdir(parents=True)
    state_file = repo / sda.STATE_REL_PATH
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps({"fingerprint": d_manual.fingerprint, "installed_path": str(bundle_path)}),
        encoding="utf-8",
    )
    d_current = sda.evaluate_sync_need(
        repo,
        install_dir=install_dir,
        post_merge=False,
        force=False,
        env={},
        toolchain=_fake_toolchain(),
        platform_name="darwin",
    )
    assert d_current.status == "up_to_date"

    # Force rebuild overrides matching fingerprint.
    d_force = sda.evaluate_sync_need(
        repo,
        install_dir=install_dir,
        post_merge=False,
        force=True,
        env={},
        toolchain=_fake_toolchain(),
        platform_name="darwin",
    )
    assert d_force.status == "needs_build"
    assert d_force.reason == "forced"

    # Corrupt state file must not crash.
    state_file.write_text("{corrupt-json", encoding="utf-8")
    d_corrupt = sda.evaluate_sync_need(
        repo,
        install_dir=install_dir,
        post_merge=False,
        force=False,
        env={},
        toolchain=_fake_toolchain(),
        platform_name="darwin",
    )
    assert d_corrupt.status == "needs_build"

    # Missing toolchain returns skipped_missing_toolchain.
    missing_tc = sda.ToolchainInfo(python314="", cargo="", rustc="", npm="/bin/npm", missing=("python3.14", "cargo", "rustc"))
    d_missing = sda.evaluate_sync_need(
        repo,
        install_dir=install_dir,
        post_merge=True,
        force=False,
        env={},
        toolchain=missing_tc,
        changed_files=["desktop/ui/app.js"],
        platform_name="darwin",
    )
    assert d_missing.status == "skipped_missing_toolchain"


def test_run_sync_builds_verifies_cleans_target_and_records_state(tmp_path: Path) -> None:
    repo = _make_fake_repo(tmp_path)
    install_dir = tmp_path / "Applications" / "Synapse Studio"
    commands: list[list[str]] = []

    def fake_runner(cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        commands.append(cmd)
        if _is_desktop_package_build(cmd):
            _create_built_mac_app(repo, marker="fresh-build")
        if cmd and cmd[0] == "ditto":
            src, dst = Path(cmd[1]), Path(cmd[2])
            dst.mkdir(parents=True, exist_ok=True)
            (dst / "Contents" / "Resources" / "engine").mkdir(parents=True, exist_ok=True)
            (dst / "Contents" / "Resources" / "engine" / "marker.txt").write_text(
                (src / "Contents" / "Resources" / "engine" / "marker.txt").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    rc, report = sda.run_sync(
        repo,
        install_dir=install_dir,
        clean_target=True,
        platform_name="darwin",
        toolchain=_fake_toolchain(),
        runner=fake_runner,
    )
    assert rc == 0
    assert report["status"] == "built"
    assert report["cleaned_target"] is True
    assert not (repo / "desktop" / "src-tauri" / "target").exists()
    installed_marker = install_dir / "Synapse Studio.app" / "Contents" / "Resources" / "engine" / "marker.txt"
    assert installed_marker.read_text(encoding="utf-8") == "fresh-build"
    assert (repo / sda.STATE_REL_PATH).is_file()
    state = json.loads((repo / sda.STATE_REL_PATH).read_text(encoding="utf-8"))
    assert state["fingerprint"] == sda.compute_desktop_fingerprint(repo)
    assert any("npm" in cmd[0] for cmd in commands)
    assert any("codesign" in cmd[0] for cmd in commands)
    assert any("--verify-engine" in cmd for cmd in commands)


def test_run_sync_preserves_target_and_existing_app_on_verify_failure(tmp_path: Path) -> None:
    repo = _make_fake_repo(tmp_path)
    install_dir = tmp_path / "Applications" / "Synapse Studio"
    existing_marker = install_dir / "Synapse Studio.app" / "Contents" / "Resources" / "engine" / "marker.txt"
    existing_marker.parent.mkdir(parents=True)
    existing_marker.write_text("old-good", encoding="utf-8")

    def failing_verify_runner(cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        if _is_desktop_package_build(cmd):
            _create_built_mac_app(repo, marker="broken-new")
        if cmd and cmd[0] == "ditto":
            dst = Path(cmd[2])
            (dst / "Contents" / "Resources" / "engine").mkdir(parents=True, exist_ok=True)
        if cmd and "codesign" in cmd[0]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="invalid signature")
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    rc, report = sda.run_sync(
        repo,
        install_dir=install_dir,
        clean_target=True,
        force=True,
        platform_name="darwin",
        toolchain=_fake_toolchain(),
        runner=failing_verify_runner,
    )
    assert rc == 1
    assert report["status"] == "failed"
    assert report["cleaned_target"] is False
    assert (repo / "desktop" / "src-tauri" / "target").exists()
    assert existing_marker.read_text(encoding="utf-8") == "old-good"


def test_run_sync_keep_target_option(tmp_path: Path) -> None:
    repo = _make_fake_repo(tmp_path)
    install_dir = tmp_path / "Applications" / "Synapse Studio"

    def fake_runner(cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        if _is_desktop_package_build(cmd):
            _create_built_mac_app(repo, marker="kept")
        if cmd and cmd[0] == "ditto":
            Path(cmd[2]).mkdir(parents=True, exist_ok=True)
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    rc, report = sda.run_sync(
        repo,
        install_dir=install_dir,
        clean_target=False,
        platform_name="darwin",
        toolchain=_fake_toolchain(),
        runner=fake_runner,
    )
    assert rc == 0
    assert report["cleaned_target"] is False
    assert (repo / "desktop" / "src-tauri" / "target").exists()


def test_cli_flags_and_missing_toolchain_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _make_fake_repo(tmp_path)
    install_dir = tmp_path / "Applications" / "Synapse Studio"
    missing_tc = sda.ToolchainInfo(python314="", cargo="", rustc="", npm="", missing=("python3.14", "cargo", "rustc", "npm"))
    monkeypatch.setattr(sda, "detect_toolchain", lambda *a, **kw: missing_tc)

    rc_pm = sda.main(["--repo-root", str(repo), "--install-dir", str(install_dir), "--post-merge", "--json"])
    out_pm = json.loads(capsys.readouterr().out)
    assert rc_pm == 0
    assert out_pm["status"] == "skipped_missing_toolchain"

    rc_manual = sda.main(["--repo-root", str(repo), "--install-dir", str(install_dir), "--json"])
    out_manual = json.loads(capsys.readouterr().out)
    assert rc_manual == 2
    assert out_manual["status"] == "skipped_missing_toolchain"

    monkeypatch.setattr(sda, "detect_toolchain", lambda *a, **kw: _fake_toolchain())
    rc_check = sda.main(["--repo-root", str(repo), "--install-dir", str(install_dir), "--check", "--json"])
    out_check = json.loads(capsys.readouterr().out)
    assert rc_check == 0
    assert out_check["status"] == "needs_build"

    rc_dry = sda.main(["--repo-root", str(repo), "--install-dir", str(install_dir), "--keep-target", "--dry-run", "--json"])
    out_dry = json.loads(capsys.readouterr().out)
    assert rc_dry == 0
    assert out_dry["dry_run"] is True
    assert out_dry["clean_target"] is False
    assert not (repo / sda.STATE_REL_PATH).exists()


def test_dtos_are_frozen_and_platform_paths_exact(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import FrozenInstanceError

    tc = _fake_toolchain()
    with pytest.raises(FrozenInstanceError):
        tc.cargo = "/other/cargo"  # type: ignore[misc]
    decision = sda.SyncDecision("up_to_date", "ok", "fp", "fp", "/app", (), tc)
    with pytest.raises(FrozenInstanceError):
        decision.status = "forced"  # type: ignore[misc]

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LocalApp"))
    assert sda.default_install_dir("darwin") == Path.home() / "Applications" / "Synapse Studio"
    assert sda.default_install_dir("win32") == tmp_path / "LocalApp" / "Synapse Studio" / "bundle"
    assert sda.default_install_dir("linux") == Path.home() / ".local" / "share" / "Synapse Studio" / "bundle"
    assert sda.default_install_dir() == sda.default_install_dir(sys.platform)

    base = tmp_path / "inst"
    assert sda.installed_artifact_path(base, "darwin") == base / "Synapse Studio.app"
    assert sda.installed_artifact_path(base, "linux") == base
    assert sda.installed_artifact_path(base) == sda.installed_artifact_path(base, sys.platform)

    repo = tmp_path / "repo"
    assert sda._venv_python_path(repo, "win32") == repo / ".venv" / "Scripts" / "python.exe"
    assert sda._venv_python_path(repo, "darwin") == repo / ".venv" / "bin" / "python"
    assert sda._venv_python_path(repo) == sda._venv_python_path(repo, sys.platform)


def test_ignored_and_watched_path_boundaries() -> None:
    assert sda._is_ignored_desktop_path("desktop/ui/vi.js") is True
    assert sda._is_ignored_desktop_path("desktop/src-tauri/target/debug/x") is True
    assert sda._is_ignored_desktop_path("desktop/ui/app.js") is False
    assert sda._is_ignored_desktop_path("README.md") is False
    assert sda._is_ignored_desktop_path("") is False

    assert sda._is_watched_path("skills_index.json") is True
    assert sda._is_watched_path(".github/release-tools/pyinstaller.lock") is True
    assert sda._is_watched_path("desktop/ui/app.js") is True
    assert sda._is_watched_path("desktop/ui/vi.js") is False
    assert sda._is_watched_path("README.md") is False
