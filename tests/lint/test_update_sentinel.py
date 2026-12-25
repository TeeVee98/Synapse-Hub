#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Consolidated unit and release-integrity tests for tools/lint/update_sentinel.py."""

from __future__ import annotations

import os
import json
import time
import shutil
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import tools.lint.update_sentinel as us
import hashlib
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path
import pytest

pytestmark = pytest.mark.usefixtures("isolated_update_home")


# === Consolidated from tests/lint/test_update_sentinel_deep.py ===

class TestUpdateSentinelDeep(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="sentinel_test_")
        plugin_patch = patch.object(us, "GLOBAL_PLUGIN_DIR", os.path.join(self.temp_dir, "absent-plugin"))
        plugin_patch.start()
        self.addCleanup(plugin_patch.stop)
        self.orig_cache = us.CACHE_FILE
        self.test_cache = os.path.join(self.temp_dir, "test_cache.json")
        us.CACHE_FILE = self.test_cache

    def tearDown(self):
        us.CACHE_FILE = self.orig_cache
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_parse_semver_edge_cases(self):
        self.assertEqual(us.parse_semver("v3.2.1"), (3, 2, 1))
        self.assertEqual(us.parse_semver("3.0"), (3, 0, 0))
        self.assertEqual(us.parse_semver("4"), (4, 0, 0))
        self.assertEqual(us.parse_semver("invalid.text.here"), (0, 0, 0))

    def test_get_local_version_fallbacks(self):
        with patch("os.path.exists", return_value=False):
            ver = us.get_local_version()
            self.assertTrue(isinstance(ver, str) and len(ver.split(".")) >= 3)

    @patch("urllib.request.urlopen")
    def test_fetch_remote_version_npm_success(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({"version": "4.0.0"}).encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        ver, src = us.fetch_remote_version()
        self.assertEqual(ver, "4.0.0")
        self.assertEqual(src, "npm")

    @patch("urllib.request.urlopen")
    def test_fetch_remote_version_github_fallback(self, mock_urlopen):
        # First call (npm) fails, second call (github) succeeds
        import urllib.error
        mock_enter = MagicMock()
        mock_enter.read.return_value = json.dumps({"version": "3.5.0"}).encode("utf-8")
        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_enter

        mock_urlopen.side_effect = [urllib.error.URLError("NPM down"), mock_cm]

        ver, src = us.fetch_remote_version()
        self.assertEqual(ver, "3.5.0")
        self.assertEqual(src, "github")

    def test_fetch_remote_version_offline(self):
        import urllib.error
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("Total network failure")):
            ver, src = us.fetch_remote_version()
            self.assertIsNone(ver)
            self.assertIsNone(src)

    def test_check_for_updates_offline_env_guards(self):
        with patch.dict(os.environ, {"AGENT_QA_OFFLINE": "1"}):
            has_up, local, remote = us.check_for_updates()
            self.assertFalse(has_up)
            self.assertIsNone(remote)

        with patch.dict(os.environ, {"CI": "true"}):
            has_up, local, remote = us.check_for_updates()
            self.assertFalse(has_up)
            self.assertIsNone(remote)

    def test_check_for_updates_cache_fresh(self):
        # Pre-seed cache with a recent check
        now = time.time()
        us.write_update_cache({
            "latest_remote_version": "3.2.0",
            "last_check_timestamp": now - 100,  # 100s ago < 24h
        })
        env_clean = {k: v for k, v in os.environ.items() if k not in ("CI", "GITHUB_ACTIONS", "AGENT_QA_OFFLINE", "SYNAPSE_OFFLINE")}
        with patch.dict(os.environ, env_clean, clear=True):
            with patch("tools.update_sentinel.fetch_remote_version") as mock_fetch:
                has_up, local, remote = us.check_for_updates(force=False, notify=False)
                self.assertFalse(has_up)
                mock_fetch.assert_not_called()

    def test_check_for_updates_newer_version(self):
        now = time.time()
        major, minor, patch_num = (int(p) for p in us.get_local_version().split(".")[:3])
        future_version = f"{major + 1}.{minor}.{patch_num + 1}"
        us.write_update_cache({
            "latest_remote_version": future_version,
            "last_check_timestamp": now - 100,
        })
        env_clean = {k: v for k, v in os.environ.items() if k not in ("CI", "GITHUB_ACTIONS", "AGENT_QA_OFFLINE", "SYNAPSE_OFFLINE")}
        with patch.dict(os.environ, env_clean, clear=True):
            with patch("tools.update_sentinel.print_update_banner") as mock_banner:
                has_up, local, remote = us.check_for_updates(force=False, notify=True)
                self.assertTrue(has_up)
                self.assertEqual(remote, future_version)
                mock_banner.assert_called_once()

    def test_print_update_banner_output(self):
        import io
        from contextlib import redirect_stderr, redirect_stdout
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with patch.dict(os.environ, {"NO_COLOR": "1"}):
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                us.print_update_banner("3.2.0", "4.0.0")
        self.assertEqual(out_buf.getvalue(), "")
        rendered = err_buf.getvalue()
        self.assertIn("3.2.0", rendered)
        self.assertIn("4.0.0", rendered)
        self.assertIn("synapse-hub update", rendered)
        self.assertNotIn("\033[", rendered)

        # Same semver behind upstream main should not print '5.10.0 -> v5.10.0'
        err_behind = io.StringIO()
        with redirect_stderr(err_behind):
            us.print_update_banner("5.10.0", "upstream main")
        self.assertIn("behind upstream main", err_behind.getvalue())
        self.assertNotIn("v5.10.0 -> v5.10.0", err_behind.getvalue())

    def test_trusted_remote_verification(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="https://github.com/teevee98/synapse-hub.git\n")
            self.assertTrue(us._is_trusted_remote(self.temp_dir))

            mock_run.return_value = MagicMock(returncode=0, stdout="https://github.com/evil/fork.git\n")
            self.assertFalse(us._is_trusted_remote(self.temp_dir))

    def test_verify_git_provenance(self):
        with patch("tools.update_sentinel._is_trusted_remote", return_value=False):
            ok, msg = us.verify_git_provenance(self.temp_dir)
            self.assertTrue(ok)
            self.assertIn("bypassed", msg)

        with patch("tools.update_sentinel._is_trusted_remote", return_value=True):
            with patch("subprocess.run") as mock_run:
                # Good commit
                mock_run.return_value = MagicMock(returncode=0, stdout="abcdef12 G TeeVee98\n")
                ok, msg = us.verify_git_provenance(self.temp_dir)
                self.assertTrue(ok)
                self.assertIn("Verified", msg)

                # Bad signature
                mock_run.return_value = MagicMock(returncode=0, stdout="bad12345 B BadActor\n")
                ok, msg = us.verify_git_provenance(self.temp_dir)
                self.assertFalse(ok)
                self.assertIn("Bad/forged", msg)

    def test_perform_update_git_flow(self):
        """Exercise the public git path with a previously fetched, signed candidate."""
        sha = "a" * 40
        def git(args, **kwargs):
            outputs = {"status": "", "symbolic-ref": "main", "verify-commit": "",
                       "merge": "", "rev-parse": sha, "remote": "https://github.com/TeeVee98/Synapse-Hub.git",
                       "merge-base": "", "log": "G", "diff-index": ""}
            return MagicMock(returncode=0, stdout=outputs[args[1]], stderr="")
        with patch.object(us, "offline", return_value=False), patch.object(us, "_git_observation", return_value={"git_relation": "behind", "git_target": sha}), patch("subprocess.run", side_effect=git) as runner:
            with patch.object(us, "_refresh_global_antigravity_plugin", return_value=False):
                self.assertTrue(us.perform_update(silent=True))
            commands = [call.args[0][1] for call in runner.call_args_list]
            self.assertLess(commands.index("verify-commit"), commands.index("merge"))

    def test_perform_update_silent_mode(self):
        import io
        from contextlib import redirect_stdout
        with patch.object(us, "_git_observation", return_value={"git_relation": "equal", "git_target": "a" * 40}), patch.object(us, "offline", return_value=False):
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertTrue(us.perform_update(silent=True))
            self.assertEqual(buf.getvalue(), "")

    def test_run_auto_update_hook_no_update(self):
        with patch("tools.update_sentinel.check_for_updates", return_value=(False, "4.3.0", None)):
            import io
            from contextlib import redirect_stdout
            f = io.StringIO()
            with redirect_stdout(f):
                us.run_auto_update_hook()
            data = json.loads(f.getvalue().strip())
            self.assertEqual(data.get("injectSteps"), [])

    def test_run_auto_update_hook_with_update(self):
        with patch("tools.update_sentinel.check_for_updates", return_value=(True, "4.2.0", "4.3.0")):
            import io
            from contextlib import redirect_stdout
            f = io.StringIO()
            with redirect_stdout(f):
                us.run_auto_update_hook()
            data = json.loads(f.getvalue().strip())
            self.assertEqual(len(data.get("injectSteps", [])), 1)
            step = data["injectSteps"][0]
            self.assertIn("Synapse-Hub update v4.3.0 available", step["systemMessage"]["systemMessage"])
            self.assertIn("4.2.0", step["systemMessage"]["metadata"]["user_markdown"])
            self.assertIn("4.3.0", step["systemMessage"]["metadata"]["user_markdown"])

    def test_run_auto_update_hook_with_auto_apply(self):
        with patch("tools.update_sentinel.check_for_updates", return_value=(True, "4.2.0", "4.3.0")):
            with patch("tools.update_sentinel.perform_update", return_value=True):
                with patch("tools.update_sentinel.get_local_version", return_value="4.3.0"):
                    import io
                    from contextlib import redirect_stdout
                    f = io.StringIO()
                    with redirect_stdout(f):
                        us.run_auto_update_hook(auto_apply=True)
                    data = json.loads(f.getvalue().strip())
                    self.assertEqual(len(data.get("injectSteps", [])), 1)
                    step = data["injectSteps"][0]
                    self.assertIn("Synapse-Hub auto-updated", step["systemMessage"]["systemMessage"])
                    self.assertIn("4.2.0", step["systemMessage"]["metadata"]["user_markdown"])
                    self.assertIn("4.3.0", step["systemMessage"]["metadata"]["user_markdown"])

    def test_m1_detect_install_channel_and_prerelease_semver_positive(self):
        """Positive: Detects git_clone, npm_global, npx_cache, pip channels and orders prereleases accurately."""
        git_dir = os.path.join(self.temp_dir, "hub_git")
        os.makedirs(os.path.join(git_dir, ".git"), exist_ok=True)
        ch_git = us.detect_install_channel(git_dir)
        self.assertEqual(ch_git.channel, "git_clone")
        self.assertTrue(ch_git.is_git_repo)
        self.assertTrue(ch_git.supports_self_upgrade)

        ch_npm = us.detect_install_channel("/usr/local/lib/node_modules/@teevee98/synapse-hub")
        self.assertEqual(ch_npm.channel, "npm_global")
        self.assertFalse(ch_npm.is_git_repo)

        ch_npx = us.detect_install_channel("/opt/dev/.npm/_npx/ab12/node_modules/@teevee98/synapse-hub")
        self.assertEqual(ch_npx.channel, "npx_cache")

        ch_pip = us.detect_install_channel("/opt/venv/lib/python3.12/site-packages/synapse_hub")
        self.assertEqual(ch_pip.channel, "pip")

        self.assertEqual(us.parse_semver("5.2.0-rc1"), (5, 2, 0))
        self.assertTrue(us.is_newer_version("5.2.0", "5.2.0-rc1"))
        self.assertTrue(us.is_newer_version("5.2.0-rc2", "5.2.0-rc1"))
        self.assertFalse(us.is_newer_version("5.2.0-rc1", "5.2.0"))
        self.assertFalse(us.is_newer_version("5.2.0-rc1+build1", "5.2.0-rc1"))

        from dataclasses import FrozenInstanceError
        with self.assertRaises(FrozenInstanceError):
            ch_git.channel = "mutated"

    def test_m1_git_remote_drift_and_global_plugin_full_refresh_positive(self):
        """Positive: Detects upstream main SHA drift and refreshes full Global Antigravity Plugin assets."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = [
                MagicMock(returncode=0, stdout="aaa1111\n"),
                MagicMock(returncode=0, stdout="bbb2222\trefs/heads/main\n"),
            ]
            drifted, local_sha, remote_sha = us.check_git_upstream_drift(self.temp_dir)
            self.assertTrue(drifted)
            self.assertEqual(local_sha, "aaa1111")
            self.assertEqual(remote_sha, "bbb2222")

        fake_plugin_dir = os.path.join(self.temp_dir, "global_plugin")
        os.makedirs(fake_plugin_dir, exist_ok=True)
        with (
            patch.object(us, "offline", return_value=False),
            patch.object(us, "GLOBAL_PLUGIN_DIR", fake_plugin_dir),
            patch.object(us, "HUB_ROOT", os.path.join(self.temp_dir, "hub_pkg")),
            patch("tools.lint.update_sentinel.check_for_updates", return_value=(True, "5.1.1", "5.1.2")),
            patch.object(us, "_manager_owns_install", return_value=True, create=True),
            patch.object(us, "_active_installed_version", side_effect=["5.1.1", "5.1.2"], create=True),
            patch.object(us, "_upgrade_package_channel", return_value=(True, None, None)),
            patch.object(us, "_enrolled_workspace", return_value=self.temp_dir, create=True),
            patch.object(us, "detect_install_channel", return_value=us.InstallChannelDTO("npm_global", self.temp_dir, False, "npm", True)),
            patch("tools.core.setup_project.inject_antigravity_global_plugin", return_value=True) as mock_inject,
            patch("tools.core.setup_project.refresh_installed_assets", create=True) as mock_refresh,
        ):
            ok = us.perform_update(silent=True, channel_override="npm_global")
            self.assertTrue(ok)
            mock_inject.assert_called_once()
            mock_refresh.assert_called_once()

    def test_m1_perform_update_fails_closed_negative(self):
        """Negative: perform_update returns False and skips self-update cache on npm/provenance/channel failure."""
        with self.assertRaises(ValueError):
            us.perform_update(silent=True, channel_override="bogus_channel")

        # Non-git npm failure must fail closed and NOT poison cache
        with (
            patch.object(us, "offline", return_value=False),
            patch("tools.lint.update_sentinel.check_for_updates", return_value=(True, "5.1.1", "5.1.2")),
            patch("subprocess.run", return_value=MagicMock(returncode=1, stdout="", stderr="EACCES permission denied")),
        ):
            res = us.perform_update(silent=True, channel_override="npm_global")
            self.assertFalse(res)
            self.assertEqual(us.read_update_cache(), {})

        # Git bad signature provenance must fail closed
        with (
            patch.object(us, "offline", return_value=False),
            patch("tools.lint.update_sentinel.check_for_updates", return_value=(True, "5.1.1", "5.1.2")),
            patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="Updating...", stderr="")),
            patch("tools.lint.update_sentinel.verify_git_provenance", return_value=(False, "Cryptographic integrity alert: Bad signature")),
        ):
            res_git = us.perform_update(silent=True, channel_override="git_clone")
            self.assertFalse(res_git)
            self.assertEqual(us.read_update_cache(), {})

    def test_m1_detect_install_channel_boundary(self):
        """Boundary: Rejects empty hub_root, classifies pipx/uv, and safely handles empty semver."""
        with self.assertRaises(ValueError):
            us.detect_install_channel("")

        self.assertEqual(us.parse_semver(""), (0, 0, 0))
        with patch("sys.executable", "/opt/dev/.local/pipx/venvs/synapse-hub/bin/python"):
            ch_pipx = us.detect_install_channel("/opt/dev/.local/pipx/venvs/synapse-hub/lib/python3.12/site-packages/synapse")
            self.assertEqual(ch_pipx.channel, "pipx")

        with patch("sys.executable", "/opt/dev/.local/share/uv/tools/synapse-hub/bin/python"):
            ch_uv = us.detect_install_channel("/opt/dev/.local/share/uv/tools/synapse-hub/lib/python3.12/site-packages/synapse")
            self.assertEqual(ch_uv.channel, "uv")

    def test_m1_execute_update_dto_and_hook_resilience_cli(self):
        """Resilience: execute_update returns UpdateExecutionResultDTO and auto-hook avoids false auto-updated notice on failure."""
        from dataclasses import FrozenInstanceError
        default_dto = us.UpdateExecutionResultDTO(
            success=True, channel="pip", previous_version="5.1.1", new_version="5.1.2"
        )
        self.assertFalse(default_dto.global_plugin_refreshed)
        self.assertFalse(default_dto.client_assets_synced)
        with self.assertRaises(FrozenInstanceError):
            default_dto.success = False

        with (
            patch.object(us, "offline", return_value=False),
            patch("tools.lint.update_sentinel.check_for_updates", return_value=(True, "5.1.1", "5.1.2")),
            patch.object(us, "_manager_owns_install", return_value=True, create=True),
            patch.object(us, "_active_installed_version", return_value="5.1.1", create=True),
            patch.object(us, "detect_install_channel", return_value=us.InstallChannelDTO("pip", self.temp_dir, False, "python", True)),
            patch("subprocess.run", return_value=MagicMock(returncode=1, stdout="", stderr="pip error")),
        ):
            dto = us.execute_update(silent=True, channel_override="pip")
            self.assertFalse(dto.success)
            self.assertFalse(dto.global_plugin_refreshed)
            self.assertFalse(dto.client_assets_synced)
            self.assertEqual(dto.channel, "pip")
            self.assertEqual(dto.error_code, "PACKAGE_UPGRADE_FAILED")

        import io
        from contextlib import redirect_stdout
        with (
            patch.object(us, "offline", return_value=False),
            patch("tools.lint.update_sentinel.check_for_updates", return_value=(True, "5.1.1", "5.1.2")),
            patch("tools.lint.update_sentinel.perform_update", return_value=False),
        ):
            buf = io.StringIO()
            with redirect_stdout(buf):
                us.run_auto_update_hook(auto_apply=True)
            payload = json.loads(buf.getvalue().strip())
            msg = payload["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertNotIn("auto-updated", msg)




def test_channel_update_positive(tmp_path, monkeypatch):
    """Positive: a Python installation observes the Python release channel."""
    monkeypatch.setattr(us, "HUB_ROOT", str(tmp_path / "site-packages"))
    monkeypatch.setattr(us, "CACHE_FILE", str(tmp_path / "cache.json"))
    for key in ("CI", "GITHUB_ACTIONS", "AGENT_QA_OFFLINE", "SYNAPSE_OFFLINE"):
        monkeypatch.delenv(key, raising=False)
    from io import BytesIO
    next_ver = f"{us.parse_semver(us.get_local_version())[0] + 1}.0.0"
    payload = json.dumps({"info": {"version": next_ver}}).encode("utf-8")
    with patch("urllib.request.urlopen", return_value=BytesIO(payload)) as fetch:
        available, _, remote = us.check_for_updates(force=True, notify=False)
    assert available and remote == next_ver
    assert fetch.call_args.args[0].full_url.startswith("https://pypi.org/")


def test_channel_update_boundary(tmp_path, monkeypatch):
    """Boundary: malformed cache is recoverable, including valid non-object JSON."""
    cache = tmp_path / "cache.json"
    monkeypatch.setattr(us, "CACHE_FILE", str(cache))
    for payload in ([], None, "old"):
        cache.write_text(json.dumps(payload))
        assert us.read_update_cache() == {}


def test_channel_update_negative(tmp_path, monkeypatch):
    """Negative: one owner's last observation cannot make another install current."""
    monkeypatch.setattr(us, "CACHE_FILE", str(tmp_path / "legacy.json"))
    monkeypatch.setattr(us, "HUB_ROOT", str(tmp_path / "install-a"))
    us.write_update_cache({"latest_remote_version": "9.0.0", "last_check_timestamp": time.time()})
    monkeypatch.setattr(us, "HUB_ROOT", str(tmp_path / "install-b"))
    assert us.read_update_cache() == {}


def test_channel_update_resilience(tmp_path, monkeypatch):
    """CLI/resilience: cold passive checks never fetch a release on the caller thread."""
    monkeypatch.setattr(us, "CACHE_FILE", str(tmp_path / "cache.json"))
    for key in ("CI", "GITHUB_ACTIONS", "AGENT_QA_OFFLINE", "SYNAPSE_OFFLINE"):
        monkeypatch.delenv(key, raising=False)
    with patch.object(us, "fetch_remote_version") as fetch, patch("subprocess.Popen") as spawn:
        fetch.return_value = ("9.0.0", "npm")
        assert us.check_for_updates(notify=False)[2] is None
        fetch.assert_not_called()
        assert spawn.call_count == 1
        assert spawn.call_args.kwargs["stdout"] == us.subprocess.DEVNULL


def test_channel_update_atomic_failure(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(us, "CACHE_FILE", str(tmp_path / "status.json"))
    us.write_update_cache({"latest_remote_version": "6.0.0"})
    us.write_update_cache({"last_check_timestamp": float("nan")})
    assert us.read_update_cache()["latest_remote_version"] == "6.0.0"
    assert "Could not save status" in capsys.readouterr().err
    assert list(tmp_path.glob(".synapse-update-*")) == []


def test_channel_update_ci_guard(monkeypatch):
    with patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}, clear=True):
        with patch.object(us, "fetch_remote_version") as fetch, patch("subprocess.Popen") as spawn:
            assert us.check_for_updates(force=True)[2] is None
            assert us.check_for_updates()[2] is None
            fetch.assert_not_called()
            spawn.assert_not_called()


def test_channel_update_legacy_hint(tmp_path, monkeypatch):
    legacy = tmp_path / "update_cache.json"
    monkeypatch.setattr(us, "CACHE_FILE", str(legacy))
    legacy.write_text(json.dumps({"latest_remote_version": "6.0.1", "last_check_timestamp": time.time()}))
    record = us.read_update_cache()
    assert record["source"] == "legacy"
    assert record["last_check_timestamp"] == 0
    assert record["latest_remote_version"] == "6.0.1"


def test_owner_update_negative(tmp_path, monkeypatch):
    package = tmp_path / "_npx" / "abc" / "node_modules" / "@teevee98" / "synapse-hub"
    package.mkdir(parents=True)
    monkeypatch.setattr(us, "HUB_ROOT", str(package))
    monkeypatch.setattr(us, "CACHE_FILE", str(tmp_path / "status.json"))
    with patch.dict(os.environ, {}, clear=True), patch.object(us, "check_for_updates", return_value=(True, "5.1.1", "6.0.0")), patch("subprocess.run") as manager:
        result = us.execute_update(silent=True)
    assert result.success is False
    assert "npx" in result.error_message
    manager.assert_not_called()


def test_owner_update_boundary(tmp_path, monkeypatch):
    monkeypatch.setattr(us, "CACHE_FILE", str(tmp_path / "status.json"))
    with patch.dict(os.environ, {"SYNAPSE_OFFLINE": "1"}), patch("subprocess.run") as manager:
        result = us.execute_update(silent=True)
    assert result.error_code == "OFFLINE"
    manager.assert_not_called()


def test_owner_update_resilience(tmp_path, monkeypatch):
    monkeypatch.setattr(us, "CACHE_FILE", str(tmp_path / "status.json"))
    with patch.dict(os.environ, {}, clear=True), patch.object(us, "detect_install_channel", return_value=us.InstallChannelDTO("pip", str(tmp_path), False, "python", True)), patch.object(us, "_manager_owns_install", return_value=True, create=True), patch.object(us, "check_for_updates", return_value=(True, "5.1.1", "6.0.0")), patch.object(us, "_active_installed_version", return_value="5.1.1", create=True), patch.object(us, "_upgrade_package_channel", return_value=(True, None, None)), patch.object(us, "_refresh_global_antigravity_plugin") as refresh:
        result = us.execute_update(silent=True)
    assert result.error_code == "VERSION_UNVERIFIED"
    assert result.success is False
    refresh.assert_not_called()


def test_plugin_and_local_install_are_manual(tmp_path, monkeypatch):
    root = tmp_path / "plugin"
    monkeypatch.setattr(us, "GLOBAL_PLUGIN_DIR", str(root))
    for path, channel in ((root, "plugin"), (tmp_path / "local", "local")):
        found = us.detect_install_channel(str(path))
        assert found.channel == channel
        assert found.is_git_repo is False
        assert found.supports_self_upgrade is False


def test_manager_environment_detection(tmp_path, monkeypatch):
    for channel, folder in (("uv", "uv/tools"), ("pipx", "pipx/venvs")):
        monkeypatch.setattr(us.sys, "executable", f"/opt/{folder}/tool/bin/python")
        assert us.detect_install_channel(str(tmp_path / "site-packages")).channel == channel


def test_plugin_git_checkout_already_current(tmp_path, monkeypatch):
    plugin = tmp_path / "plugin"
    (plugin / ".git").mkdir(parents=True)
    monkeypatch.setattr(us, "GLOBAL_PLUGIN_DIR", str(plugin))
    with patch.object(us, "_git_observation", return_value={"git_relation": "equal"}, create=True) as observe, patch("subprocess.run") as command:
        assert us._refresh_global_antigravity_plugin(silent=True) is True
        observe.assert_called_once_with(str(plugin))
        command.assert_not_called()


def test_git_update_refuses_diverged_branch(tmp_path):
    with patch("subprocess.run") as git:
        result = us._fast_forward_clean(tmp_path, {"git_relation": "diverged", "git_target": "f" * 40})
        assert result[0] is False
        git.assert_not_called()


def test_m7_positive_canonical_computed_state_in_cache_and_release_status(tmp_path, monkeypatch):
    """M7 Positive: write_update_cache emits canonical computed_state, computed_for_local_version, and state_envelope."""
    monkeypatch.setattr(us, "CACHE_FILE", str(tmp_path / "m7_cache.json"))
    monkeypatch.setattr(us, "get_local_version", lambda: "5.3.0")

    assert us.UpdateReleaseState.AVAILABLE == "available"
    assert us.UpdateReleaseState.CURRENT == "current"
    assert us.UpdateReleaseState.OFFLINE == "offline"
    assert us.UpdateReleaseState.UNKNOWN == "unknown"

    us.write_update_cache({
        "latest_remote_version": "6.0.0",
        "last_check_timestamp": time.time(),
        "observation_ok": True,
    })
    persisted = us.read_update_cache()
    assert persisted["computed_state"] == "available"
    assert persisted["computed_for_local_version"] == "5.3.0"
    assert persisted["state_envelope"]["machine"] == "update_release"
    assert persisted["state_envelope"]["current_state"] == "available"
    assert "agent-qa update" in (persisted["state_envelope"]["recommended_action"] or "")
    assert "v6.0.0" in (persisted["state_envelope"]["recommended_action"] or "")

    with patch.dict(os.environ, {}, clear=True):
        st = us.read_status(us.HUB_ROOT)
    assert st.state == "available"
    st_dict = st.to_dict()
    assert st_dict["state"] == "available"
    assert st_dict["local_version"] == "5.3.0"
    assert st_dict["observed_version"] == "6.0.0"
    assert st_dict["state_envelope"]["current_state"] == "available"

    us.write_update_cache({
        "latest_remote_version": "5.3.0",
        "last_check_timestamp": time.time(),
        "observation_ok": True,
    })
    persisted_cur = us.read_update_cache()
    assert persisted_cur["computed_state"] == "current"
    assert persisted_cur["state_envelope"]["recommended_action"] is None


def test_m7_negative_offline_override_and_corrupt_or_failed_observation(tmp_path, monkeypatch):
    """M7 Negative: Offline env overrides cached 'available' at read time; observation_ok=False resolves 'unknown'."""
    monkeypatch.setattr(us, "CACHE_FILE", str(tmp_path / "m7_neg.json"))
    monkeypatch.setattr(us, "get_local_version", lambda: "5.3.0")

    # Even if written while offline, persisted computed_state reflects version comparison, not transient offline
    with patch.dict(os.environ, {"SYNAPSE_OFFLINE": "1"}, clear=True):
        us.write_update_cache({
            "latest_remote_version": "7.0.0",
            "last_check_timestamp": time.time(),
            "observation_ok": True,
        })
        persisted = us.read_update_cache()
        assert persisted["computed_state"] == "available"
        st_off = us.read_status(us.HUB_ROOT)
        assert st_off.state == "offline"
        off_dict = st_off.to_dict()
        assert off_dict["state_envelope"]["current_state"] == "offline"
        assert "offline" in (off_dict["state_envelope"]["blocked_reason"] or "").lower()
        assert off_dict["state_envelope"]["recommended_action"] is not None

    assert us.compute_release_state("5.3.0", {"latest_remote_version": "5.3.0", "observation_ok": False}) == "unknown"
    assert us.compute_release_state("5.3.0", {"latest_remote_version": "not-semver"}) == "unknown"
    unk_env = us.build_update_state_envelope("unknown", "5.3.0")
    assert unk_env["current_state"] == "unknown"
    assert "update --check" in (unk_env["recommended_action"] or "")


def test_m7_boundary_git_behind_same_semver_and_prerelease(tmp_path, monkeypatch):
    """M7 Boundary: Equal semver with git_relation='behind' resolves 'available'; stable > prerelease."""
    assert us.compute_release_state("5.3.0", {"latest_remote_version": "5.3.0", "git_relation": "behind"}) == "available"
    env_git = us.build_update_state_envelope("available", "5.3.0", "5.3.0", git_relation="behind")
    assert "upstream main" in (env_git["recommended_action"] or "")

    assert us.compute_release_state("5.3.0-rc.1", {"latest_remote_version": "5.3.0", "observation_ok": True}) == "available"
    assert us.compute_release_state("5.3.0", {"latest_remote_version": "5.3.0-rc.1", "observation_ok": True}) == "current"


def test_m7_resilience_write_cache_does_not_mutate_caller_dict(tmp_path, monkeypatch):
    """M7 Resilience: write_update_cache enriches persisted JSON without mutating caller's input dictionary."""
    monkeypatch.setattr(us, "CACHE_FILE", str(tmp_path / "m7_res.json"))
    monkeypatch.setattr(us, "get_local_version", lambda: "5.3.0")

    caller_data = {"latest_remote_version": "5.4.0", "last_check_timestamp": time.time()}
    us.write_update_cache(caller_data)
    assert "computed_state" not in caller_data
    on_disk = us.read_update_cache()
    assert on_disk["computed_state"] == "available"
    assert on_disk["computed_for_local_version"] == "5.3.0"


# === Consolidated from tests/lint/test_update_sentinel_integrity.py ===

def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# 1. POSITIVE (Valid SHA256SUMS.txt + First-Seen & Matching Tag Commit Pin)
# ---------------------------------------------------------------------------


def test_m7_positive_verifies_valid_sha256sums_and_pins_tag_commit(tmp_path: Path) -> None:
    artifact_a = tmp_path / "dist" / "runner.py"
    artifact_a.parent.mkdir(parents=True)
    payload_a = b"print('hello')\n"
    payload_b = b"# Agents\n"
    artifact_a.write_bytes(payload_a)
    artifact_b = tmp_path / "AGENTS.md"
    artifact_b.write_bytes(payload_b)

    checksums = (
        "# Synapse Hub Release Checksums\n"
        f"{_sha256_bytes(payload_a)}  dist/runner.py\n"
        f"{_sha256_bytes(payload_b)} *AGENTS.md\n"
    )
    known: dict[str, str] = {}
    sha = "a" * 40

    v1 = us.verify_tag_pin_and_checksums("v5.3.0", sha, checksums, str(tmp_path), known, require_checksums=True)
    assert isinstance(v1, us.ReleaseIntegrityVerdictDTO)
    assert v1.passed is True
    assert v1.checksums_verified == 2
    assert v1.error_code is None
    assert known["v5.3.0"] == sha

    # Second run with identical SHA passes against existing pin
    v2 = us.verify_tag_pin_and_checksums("v5.3.0", sha, checksums, str(tmp_path), known, require_checksums=True)
    assert v2.passed is True
    assert v2.pinned_commit_sha == sha


# ---------------------------------------------------------------------------
# 2. NEGATIVE (Force Re-Tagged Commit Hijack, Tampered Digest, Traversal Path)
# ---------------------------------------------------------------------------


def test_m7_negative_refuses_force_retagged_commit_hijack(tmp_path: Path) -> None:
    sha_orig = "1" * 40
    sha_evil = "2" * 40
    known = {"v5.3.0": sha_orig}
    verdict = us.verify_tag_pin_and_checksums("v5.3.0", sha_evil, None, str(tmp_path), known)
    assert verdict.passed is False
    assert verdict.error_code == "TAG_COMMIT_MISMATCH"
    assert known["v5.3.0"] == sha_orig  # Pin must NOT be overwritten


def test_m7_negative_rejects_tampered_file_and_path_traversal_in_checksums(tmp_path: Path) -> None:
    f = tmp_path / "tool.py"
    f.write_bytes(b"tampered\n")
    orig_bytes = b"original\n"
    bad_sums = f"{_sha256_bytes(orig_bytes)}  tool.py\n"
    verdict = us.verify_tag_pin_and_checksums("v5.3.1", "b" * 40, bad_sums, str(tmp_path), {})
    assert verdict.passed is False
    assert verdict.error_code == "CHECKSUM_MISMATCH"

    trav_sums = f"{_sha256_bytes(b'x')}  ../outside.txt\n"
    v_trav = us.verify_tag_pin_and_checksums("v5.3.2", "c" * 40, trav_sums, str(tmp_path), {})
    assert v_trav.passed is False
    assert v_trav.error_code == "INVALID_CHECKSUM_PATH"


# ---------------------------------------------------------------------------
# 3. BOUNDARY (Require Checksums Fail-Closed vs Optional Absent Checksums, Invalid SHA)
# ---------------------------------------------------------------------------


def test_m7_boundary_require_checksums_fail_closed_vs_optional_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sha = "d" * 40
    v_opt = us.verify_tag_pin_and_checksums("v5.3.3", sha, None, str(tmp_path), {}, require_checksums=False)
    assert v_opt.passed is True
    assert v_opt.checksums_verified == 0

    v_req = us.verify_tag_pin_and_checksums("v5.3.3", sha, None, str(tmp_path), {}, require_checksums=True)
    assert v_req.passed is False
    assert v_req.error_code == "CHECKSUMS_REQUIRED_MISSING"

    monkeypatch.setenv("SYNAPSE_REQUIRE_CHECKSUMS", "1")
    v_env = us.verify_tag_pin_and_checksums("v5.3.4", sha, None, str(tmp_path), {})
    assert v_env.passed is False
    assert v_env.error_code == "CHECKSUMS_REQUIRED_MISSING"

    v_bad_sha = us.verify_tag_pin_and_checksums("v5.3.5", "not-a-40-char-sha", None, str(tmp_path), {})
    assert v_bad_sha.passed is False
    assert v_bad_sha.error_code == "INVALID_COMMIT_SHA"


# ---------------------------------------------------------------------------
# 4. RESILIENCE / CLI CONTRACT (--verify-integrity CLI Flag & JSON Output)
# ---------------------------------------------------------------------------


def test_m7_cli_contract_verify_integrity_json_flag(tmp_path: Path, isolated_update_home: Path) -> None:
    f = tmp_path / "payload.txt"
    ok_bytes = b"synapse-ok\n"
    f.write_bytes(ok_bytes)
    sums_file = tmp_path / "SHA256SUMS.txt"
    sums_file.write_text(f"{_sha256_bytes(ok_bytes)}  payload.txt\n", encoding="utf-8")

    proc = run_cli_inprocess(
        [
            sys.executable,
            "tools/lint/update_sentinel.py",
            "--verify-integrity",
            "--tag",
            "v5.3.9",
            "--commit-sha",
            "e" * 40,
            "--checksums-file",
            str(sums_file),
            "--target-dir",
            str(tmp_path),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["passed"] is True
    assert data["checksums_verified"] == 1
    assert us._cache_path().parent == isolated_update_home / ".agent_memory"
    record = us.read_update_cache()
    assert record["known_tag_commits"] == {"v5.3.9": "e" * 40}
    assert "latest_remote_version" not in record
