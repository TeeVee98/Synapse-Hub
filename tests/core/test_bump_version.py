#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_bump_version.py — Unit Tests for Atomic Universal Version Bumper
"""

import io
import os
import sys
import json
import unittest
import tempfile
from contextlib import redirect_stdout
from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest.mock import patch, MagicMock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

import bump_version


class TestBumpVersion(unittest.TestCase):
    """Tests semantic versioning and atomic rollback in bump_version."""

    def test_parse_semver_valid(self):
        self.assertEqual(bump_version.parse_semver("1.2.3"), (1, 2, 3, ""))
        self.assertEqual(bump_version.parse_semver("3.4.0-rc1"), (3, 4, 0, "-rc1"))

    def test_parse_semver_invalid(self):
        with self.assertRaises(ValueError):
            bump_version.parse_semver("invalid-version")
        with self.assertRaises(ValueError):
            bump_version.parse_semver("1.2")

    def test_calculate_next_version(self):
        self.assertEqual(bump_version.calculate_next_version("3.4.0", "patch"), "3.4.1")
        self.assertEqual(bump_version.calculate_next_version("3.4.0", "minor"), "3.5.0")
        self.assertEqual(bump_version.calculate_next_version("3.4.0", "major"), "4.0.0")
        self.assertEqual(bump_version.calculate_next_version("3.4.0", "3.4.5"), "3.4.5")

    def test_rollback_mechanism(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_file = os.path.join(tmpdir, "test.txt")
            with open(test_file, "w", encoding="utf-8") as f:
                f.write("ORIGINAL_CONTENT")

            # Setup snapshot
            bump_version.ORIGINAL_SNAPSHOTS[test_file] = "ORIGINAL_CONTENT"

            # Mutate file
            with open(test_file, "w", encoding="utf-8") as f:
                f.write("MUTATED_CONTENT")
            self.assertEqual(open(test_file, "r", encoding="utf-8").read(), "MUTATED_CONTENT")

            # Rollback
            bump_version.rollback_all_files()
            self.assertEqual(open(test_file, "r", encoding="utf-8").read(), "ORIGINAL_CONTENT")

            # Clean snapshot dict
            bump_version.ORIGINAL_SNAPSHOTS.clear()

    @patch("subprocess.run")
    def test_run_tests_success(self, mock_run):
        mock_res = MagicMock()
        mock_res.returncode = 0
        mock_run.return_value = mock_res
        self.assertTrue(bump_version.run_tests())

    @patch("subprocess.run")
    def test_run_tests_failure(self, mock_run):
        mock_res = MagicMock()
        mock_res.returncode = 1
        mock_run.return_value = mock_res
        self.assertFalse(bump_version.run_tests())

    @patch("subprocess.run")
    def test_git_commit_and_tag_tag_exists_reuses_cleanly(self, mock_run):
        # 1. git status (clean)
        res_status = MagicMock(returncode=0, stdout="")
        # 2. git add -u
        res_add = MagicMock(returncode=0)
        # 3. git commit
        res_commit = MagicMock(returncode=0)
        # 4. git tag -l returning existing tag
        res_tag_l = MagicMock(returncode=0, stdout="v3.5.0\n")

        mock_run.side_effect = [res_status, res_add, res_commit, res_tag_l]

        bump_version.git_commit_and_tag("3.5.0", push=False)
        # Verify git tag creation was NOT called (4 calls total)
        self.assertEqual(mock_run.call_count, 4)

    def _create_temp_bump_repo(self, root: Path, create_vsix: bool = False) -> None:
        (root / "package.json").write_text(json.dumps({"name": "synapse-hub", "version": "4.8.1"}), encoding="utf-8")
        (root / "editors" / "vscode").mkdir(parents=True, exist_ok=True)
        (root / "editors" / "vscode" / "README.md").write_text(
            "Install [VSIX](dist/synapse-hub-vscode-4.7.2.vsix).\n",
            encoding="utf-8",
        )
        badges_dir = root / "docs" / "badges"
        badges_dir.mkdir(parents=True, exist_ok=True)
        (badges_dir / "npm-version.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="88" height="20" role="img" aria-label="npm: v4.8.1">'
            '<title>npm: v4.8.1</title><g shape-rendering="crispEdges"><rect width="35" height="20" fill="#555"/>'
            '<rect x="35" width="53" height="20" fill="#007ec6"/></g>'
            '<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" '
            'text-rendering="geometricPrecision" font-size="110">'
            '<text x="185" y="140" textLength="250" transform="scale(.1)">npm</text>'
            '<text x="605" y="140" textLength="430" transform="scale(.1)">v4.8.1</text></g></svg>\n',
            encoding="utf-8",
        )
        (badges_dir / "pypi-version.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="87" height="20" role="img" aria-label="pypi: v4.8.1">'
            '<title>pypi: v4.8.1</title><g shape-rendering="crispEdges"><rect width="34" height="20" fill="#555"/>'
            '<rect x="34" width="53" height="20" fill="#007ec6"/></g>'
            '<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" '
            'text-rendering="geometricPrecision" font-size="110">'
            '<text x="180" y="140" textLength="240" transform="scale(.1)">pypi</text>'
            '<text x="595" y="140" textLength="430" transform="scale(.1)">v4.8.1</text></g></svg>\n',
            encoding="utf-8",
        )
        (badges_dir / "vscode-marketplace.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="180" height="20" role="img" aria-label="VS Code Marketplace: v4.8.1">'
            '<title>VS Code Marketplace: v4.8.1</title><g shape-rendering="crispEdges"><rect width="127" height="20" fill="#555"/>'
            '<rect x="127" width="53" height="20" fill="#007ec6"/></g>'
            '<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" '
            'text-rendering="geometricPrecision" font-size="110">'
            '<text x="645" y="140" textLength="1170" transform="scale(.1)">VS Code Marketplace</text>'
            '<text x="1525" y="140" textLength="430" transform="scale(.1)">v4.8.1</text></g></svg>\n',
            encoding="utf-8",
        )
        (root / "README.md").write_text(
            "[![npm version](docs/badges/npm-version.svg)](https://www.npmjs.com/package/@teevee98/synapse-hub)\n"
            "[![VS Code Marketplace](docs/badges/vscode-marketplace.svg)](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode)\n"
            "> **Phiên bản:** `v4.8.1`\n"
            "VSIX: editors/vscode/dist/synapse-hub-vscode-4.7.2.vsix\n"
            "  uses: TeeVee98/Synapse-Hub@v4.8.1\n"
            "    rev: v4.8.1\n",
            encoding="utf-8",
        )
        (root / "README.en.md").write_text(
            "[![npm version](docs/badges/npm-version.svg)](https://www.npmjs.com/package/@teevee98/synapse-hub)\n"
            "[![VS Code Marketplace](docs/badges/vscode-marketplace.svg)](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode)\n"
            "> **Version:** `v4.8.1`\n"
            "VSIX: editors/vscode/dist/synapse-hub-vscode-4.7.2.vsix\n"
            "  uses: TeeVee98/Synapse-Hub@v4.8.1\n"
            "    rev: v4.8.1\n",
            encoding="utf-8",
        )
        if create_vsix:
            dist_dir = root / "editors" / "vscode" / "dist"
            dist_dir.mkdir(parents=True)
            (dist_dir / "synapse-hub-vscode-4.8.2.vsix").write_bytes(b"VSIX")

    def test_vsix_guard_skips_rewrite_when_artifact_absent(self):
        update_vsix = getattr(bump_version, "update_vsix_links", None)
        dto_cls = getattr(bump_version, "VsixBumpDecisionDTO", None)
        self.assertIsNotNone(update_vsix, "update_vsix_links must exist in bump_version")
        self.assertIsNotNone(dto_cls, "VsixBumpDecisionDTO must exist in bump_version")

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._create_temp_bump_repo(root, create_vsix=False)
            orig_root = bump_version.REPO_ROOT
            bump_version.REPO_ROOT = tmpdir
            bump_version.ORIGINAL_SNAPSHOTS.clear()
            try:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    decision = update_vsix("4.8.2", dry_run=False)

                self.assertIsInstance(decision, dto_cls)
                self.assertEqual(decision.target_version, "4.8.2")
                self.assertEqual(decision.vsix_path, "editors/vscode/dist/synapse-hub-vscode-4.8.2.vsix")
                self.assertFalse(decision.artifact_exists)
                self.assertFalse(decision.rewritten)
                self.assertIn("[WARN]", buf.getvalue())
                with self.assertRaises(FrozenInstanceError):
                    decision.rewritten = True  # type: ignore[misc]

                self.assertIn("4.7.2.vsix", (root / "README.md").read_text(encoding="utf-8"))
                self.assertIn("4.7.2.vsix", (root / "README.en.md").read_text(encoding="utf-8"))
                self.assertIn("4.7.2.vsix", (root / "editors" / "vscode" / "README.md").read_text(encoding="utf-8"))

                with patch.object(sys, "argv", ["bump_version.py", "4.8.2", "--no-test"]):
                    bump_version.main()

                readme_vi = (root / "README.md").read_text(encoding="utf-8")
                readme_en = (root / "README.en.md").read_text(encoding="utf-8")
                self.assertIn("4.7.2.vsix", readme_vi)
                self.assertIn("4.7.2.vsix", readme_en)
                self.assertIn("uses: TeeVee98/Synapse-Hub@v4.8.2", readme_vi)
                self.assertIn("uses: TeeVee98/Synapse-Hub@v4.8.2", readme_en)
            finally:
                bump_version.REPO_ROOT = orig_root
                bump_version.ORIGINAL_SNAPSHOTS.clear()

    def test_vsix_guard_rewrites_when_artifact_present_and_updates_action_pins(self):
        update_vsix = getattr(bump_version, "update_vsix_links", None)
        update_pins = getattr(bump_version, "update_readme_action_pins", None)
        self.assertIsNotNone(update_vsix, "update_vsix_links must exist in bump_version")
        self.assertIsNotNone(update_pins, "update_readme_action_pins must exist in bump_version")

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._create_temp_bump_repo(root, create_vsix=True)
            orig_root = bump_version.REPO_ROOT
            bump_version.REPO_ROOT = tmpdir
            bump_version.ORIGINAL_SNAPSHOTS.clear()
            try:
                dry_decision = update_vsix("4.8.2", dry_run=True)
                self.assertTrue(dry_decision.artifact_exists)
                self.assertTrue(dry_decision.rewritten)
                self.assertIn("4.7.2.vsix", (root / "README.md").read_text(encoding="utf-8"))

                # Default dry_run=False must write to disk
                decision = update_vsix("4.8.2")
                self.assertTrue(decision.artifact_exists)
                self.assertTrue(decision.rewritten)
                self.assertIn("4.8.2.vsix", (root / "README.md").read_text(encoding="utf-8"))
                self.assertIn("4.8.2.vsix", (root / "README.en.md").read_text(encoding="utf-8"))
                self.assertIn("4.8.2.vsix", (root / "editors" / "vscode" / "README.md").read_text(encoding="utf-8"))

                # Default dry_run=False must update action pins even if only one README needs updating
                (root / "README.en.md").write_text(
                    (root / "README.en.md").read_text(encoding="utf-8").replace("@v4.8.1", "@v4.8.2"),
                    encoding="utf-8",
                )
                self.assertTrue(update_pins("4.8.2"))
                self.assertIn("uses: TeeVee98/Synapse-Hub@v4.8.2", (root / "README.md").read_text(encoding="utf-8"))
                self.assertIn("uses: TeeVee98/Synapse-Hub@v4.8.2", (root / "README.en.md").read_text(encoding="utf-8"))
                self.assertFalse(update_pins("4.8.2"))

                # Verify main() invokes update_vsix_links when VSIX artifact exists
                self._create_temp_bump_repo(root, create_vsix=False)
                with patch.object(sys, "argv", ["bump_version.py", "4.8.2", "--no-test"]):
                    bump_version.main()
                self.assertIn("4.8.2.vsix", (root / "README.md").read_text(encoding="utf-8"))
                self.assertIn("4.8.2.vsix", (root / "README.en.md").read_text(encoding="utf-8"))
            finally:
                bump_version.REPO_ROOT = orig_root
                bump_version.ORIGINAL_SNAPSHOTS.clear()

    def test_readme_version_badges_four_scenarios(self):
        """Positive, Negative, Boundary, and Resilience scenarios for local SVG badges."""
        update_badges = getattr(bump_version, "update_readme_version_badges", None)
        self.assertIsNotNone(update_badges, "update_readme_version_badges must exist in bump_version")

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._create_temp_bump_repo(root, create_vsix=False)
            orig_root = bump_version.REPO_ROOT
            bump_version.REPO_ROOT = tmpdir
            bump_version.ORIGINAL_SNAPSHOTS.clear()
            try:
                npm_svg = root / "docs" / "badges" / "npm-version.svg"
                pypi_svg = root / "docs" / "badges" / "pypi-version.svg"
                vsc_svg = root / "docs" / "badges" / "vscode-marketplace.svg"

                # Boundary: dry_run=True detects change without writing to disk
                self.assertTrue(update_badges("4.8.2", dry_run=True))
                self.assertIn("v4.8.1", npm_svg.read_text(encoding="utf-8"))
                self.assertIn("v4.8.1", pypi_svg.read_text(encoding="utf-8"))

                # Negative: invalid or empty version raises ValueError cleanly
                with self.assertRaises(ValueError):
                    update_badges("")
                with self.assertRaises(ValueError):
                    update_badges("invalid-ver")

                # Positive: updates all local SVG badges via main()
                with patch.object(sys, "argv", ["bump_version.py", "4.8.2", "--no-test"]):
                    bump_version.main()

                for svg_path, prefix in (
                    (npm_svg, "npm: v4.8.2"),
                    (pypi_svg, "pypi: v4.8.2"),
                    (vsc_svg, "VS Code Marketplace: v4.8.2"),
                ):
                    txt = svg_path.read_text(encoding="utf-8")
                    self.assertIn(prefix, txt)
                    self.assertIn(">v4.8.2</text>", txt)
                    self.assertNotIn("v4.8.1", txt)

                # Boundary: idempotent re-run returns False & prerelease suffix updates cleanly
                self.assertFalse(update_badges("4.8.2"))
                self.assertTrue(update_badges("4.9.0-rc1"))
                self.assertIn(">v4.9.0-rc1</text>", npm_svg.read_text(encoding="utf-8"))
                self.assertIn("VS Code Marketplace: v4.9.0-rc1", vsc_svg.read_text(encoding="utf-8"))

                # Resilience: missing local badge SVGs return False without crashing
                npm_svg.unlink()
                pypi_svg.unlink()
                vsc_svg.unlink()
                self.assertFalse(update_badges("4.9.1"))
            finally:
                bump_version.REPO_ROOT = orig_root
                bump_version.ORIGINAL_SNAPSHOTS.clear()

    def test_bump_version_dry_run_cli(self):
        """Validates that bump_version dry-run CLI reports planned updates cleanly."""
        from tests.helpers.cli_harness import run_cli_inprocess
        script = os.path.join(REPO_ROOT, "tools", "hub", "bump_version.py")
        res = run_cli_inprocess(
            [sys.executable, script, "patch", "--dry-run"],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
        )
        self.assertEqual(res.returncode, 0)
        self.assertIn("DRY RUN (Preview)", res.stdout)
        self.assertIn("Would update package.json", res.stdout)
        self.assertIn("Would update pyproject.toml (1 occurrence)", res.stdout)

    def test_bump_version_pyproject_toml_isolation(self):
        """Validates that bump_version only mutates root version and leaves ruff/mypy configs untouched."""
        with tempfile.TemporaryDirectory() as td:
            sample_toml = (
                '[project]\n'
                'name = "test-pkg"\n'
                'version = "1.0.0"\n\n'
                '[tool.ruff]\n'
                'target-version = "py39"\n\n'
                '[tool.mypy]\n'
                'python_version = "3.9"\n'
            )
            toml_path = os.path.join(td, "pyproject.toml")
            with open(toml_path, "w", encoding="utf-8") as f:
                f.write(sample_toml)

            pattern = r'(?m)^(\s*version\s*=\s*")[^"]+(")'
            bump_version.update_file(toml_path, pattern, r'\g<1>1.0.1\g<2>', dry_run=False)

            with open(toml_path, "r", encoding="utf-8") as f:
                updated = f.read()

            self.assertIn('version = "1.0.1"', updated)
            self.assertIn('target-version = "py39"', updated)
            self.assertIn('python_version = "3.9"', updated)

    def _seed_multi_ide_manifests(self, root: Path, version: str = "4.8.1") -> None:
        (root / ".agents" / "plugins").mkdir(parents=True, exist_ok=True)
        (root / ".agents" / "plugins" / "marketplace.json").write_text(
            json.dumps({
                "name": "synapse-hub",
                "plugins": [{"name": "synapse-hub", "version": version, "license": "MIT"}],
            }, indent=2) + "\n",
            encoding="utf-8",
        )
        for folder in (".codex-plugin", ".cursor-plugin"):
            (root / folder).mkdir(parents=True, exist_ok=True)
            (root / folder / "plugin.json").write_text(
                json.dumps({"name": "synapse-hub", "version": version, "license": "MIT", "skills": "./skills"}, indent=2) + "\n",
                encoding="utf-8",
            )

    def test_positive_multi_ide_manifests_sync_and_atomic_bump(self):
        """Positive: extract_versions, check_multi_ide_plugin_manifests, and bump_version sync all 3 manifests."""
        from tools.core import check_version_sync

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._create_temp_bump_repo(root, create_vsix=False)
            self._seed_multi_ide_manifests(root, version="4.8.1")

            extracted = check_version_sync.extract_versions(tmpdir)
            self.assertEqual(extracted[".agents/plugins/marketplace.json"], "4.8.1")
            self.assertEqual(extracted[".codex-plugin/plugin.json"], "4.8.1")
            self.assertEqual(extracted[".cursor-plugin/plugin.json"], "4.8.1")

            sync_ok = check_version_sync.check_multi_ide_plugin_manifests(tmpdir, "4.8.1")
            self.assertIsInstance(sync_ok, check_version_sync.PluginManifestSyncResultDTO)
            self.assertTrue(sync_ok.in_sync)
            self.assertEqual(sync_ok.mismatched_files, ())
            with self.assertRaises(FrozenInstanceError):
                sync_ok.in_sync = False  # type: ignore[misc]

            orig_root = bump_version.REPO_ROOT
            bump_version.REPO_ROOT = tmpdir
            bump_version.ORIGINAL_SNAPSHOTS.clear()
            try:
                with patch.object(sys, "argv", ["bump_version.py", "4.8.2", "--no-test"]):
                    bump_version.main()

                bumped = check_version_sync.check_multi_ide_plugin_manifests(tmpdir, "4.8.2")
                self.assertTrue(bumped.in_sync)
                self.assertEqual(bumped.manifest_versions[".agents/plugins/marketplace.json"], "4.8.2")
                self.assertEqual(bumped.manifest_versions[".codex-plugin/plugin.json"], "4.8.2")
                self.assertEqual(bumped.manifest_versions[".cursor-plugin/plugin.json"], "4.8.2")
            finally:
                bump_version.REPO_ROOT = orig_root
                bump_version.ORIGINAL_SNAPSHOTS.clear()

    def test_negative_multi_ide_manifest_drift_and_atomic_rollback(self):
        """Negative: version drift flags mismatched manifest and atomic rollback restores all 3 manifests."""
        from tools.core import check_version_sync

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._create_temp_bump_repo(root, create_vsix=False)
            self._seed_multi_ide_manifests(root, version="4.8.1")
            # Introduce drift in .codex-plugin/plugin.json
            (root / ".codex-plugin" / "plugin.json").write_text(
                json.dumps({"name": "synapse-hub", "version": "4.0.0", "license": "MIT"}, indent=2) + "\n",
                encoding="utf-8",
            )
            drift = check_version_sync.check_multi_ide_plugin_manifests(tmpdir, "4.8.1")
            self.assertFalse(drift.in_sync)
            self.assertIn(".codex-plugin/plugin.json", drift.mismatched_files)

            # Reset to clean 4.8.1, bump to 4.9.0, then rollback and assert all 3 restored to 4.8.1
            self._seed_multi_ide_manifests(root, version="4.8.1")
            orig_root = bump_version.REPO_ROOT
            bump_version.REPO_ROOT = tmpdir
            bump_version.ORIGINAL_SNAPSHOTS.clear()
            try:
                bump_version.update_marketplace_manifest_version(".agents/plugins/marketplace.json", "4.9.0")
                bump_version.update_json_root_version(".codex-plugin/plugin.json", "4.9.0")
                bump_version.update_json_root_version(".cursor-plugin/plugin.json", "4.9.0")
                self.assertTrue(check_version_sync.check_multi_ide_plugin_manifests(tmpdir, "4.9.0").in_sync)

                bump_version.rollback_all_files()
                restored = check_version_sync.check_multi_ide_plugin_manifests(tmpdir, "4.8.1")
                self.assertTrue(restored.in_sync)
                self.assertEqual(restored.manifest_versions[".agents/plugins/marketplace.json"], "4.8.1")
                self.assertEqual(restored.manifest_versions[".codex-plugin/plugin.json"], "4.8.1")
                self.assertEqual(restored.manifest_versions[".cursor-plugin/plugin.json"], "4.8.1")
            finally:
                bump_version.REPO_ROOT = orig_root
                bump_version.ORIGINAL_SNAPSHOTS.clear()

    def test_boundary_multi_ide_manifests_missing_and_idempotent(self):
        """Boundary: missing manifests reported as mismatched; idempotent update returns False."""
        from tools.core import check_version_sync

        with tempfile.TemporaryDirectory() as tmpdir:
            missing = check_version_sync.check_multi_ide_plugin_manifests(tmpdir, "5.2.1")
            self.assertFalse(missing.in_sync)
            self.assertEqual(len(missing.mismatched_files), 3)

            root = Path(tmpdir)
            self._seed_multi_ide_manifests(root, version="5.2.1")
            orig_root = bump_version.REPO_ROOT
            bump_version.REPO_ROOT = tmpdir
            bump_version.ORIGINAL_SNAPSHOTS.clear()
            try:
                self.assertFalse(
                    bump_version.update_marketplace_manifest_version(".agents/plugins/marketplace.json", "5.2.1")
                )
            finally:
                bump_version.REPO_ROOT = orig_root
                bump_version.ORIGINAL_SNAPSHOTS.clear()

    def test_cli_check_version_sync_includes_multi_ide_manifests(self):
        """CLI contract: check_version_sync.py audits all 3 multi-IDE manifests and exits 0."""
        from tests.helpers.cli_harness import run_cli_inprocess
        script = os.path.join(REPO_ROOT, "tools", "hub", "check_version_sync.py")
        res = run_cli_inprocess([sys.executable, script], capture_output=True, text=True, cwd=REPO_ROOT, check=False)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn(".agents/plugins/marketplace.json", res.stdout)
        self.assertIn(".codex-plugin/plugin.json", res.stdout)
        self.assertIn(".cursor-plugin/plugin.json", res.stdout)

    def test_check_version_sync_tracks_tool_core_profile(self):
        """Version sync must track tools/TOOL_CORE_PROFILE.json and catch drift from package.json."""
        from tools.hub import check_version_sync

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "package.json").write_text(json.dumps({"name": "demo", "version": "5.11.0"}), encoding="utf-8")
            profile_dir = root / "tools"
            profile_dir.mkdir(parents=True)
            profile_path = profile_dir / "TOOL_CORE_PROFILE.json"
            profile_path.write_text(json.dumps({"version": "5.10.0"}), encoding="utf-8")

            versions = check_version_sync.extract_versions(tmpdir)
            self.assertEqual(versions.get("tools/TOOL_CORE_PROFILE.json"), "5.10.0")
            self.assertNotEqual(versions["package.json"], versions["tools/TOOL_CORE_PROFILE.json"])

            profile_path.write_text(json.dumps({"version": "5.11.0"}), encoding="utf-8")
            versions_synced = check_version_sync.extract_versions(tmpdir)
            self.assertEqual(versions_synced["tools/TOOL_CORE_PROFILE.json"], "5.11.0")


if __name__ == "__main__":
    unittest.main()
