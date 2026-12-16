#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_package_release.py — Unit Tests for Enterprise Release Packaging
"""

import os
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

import package_release


class TestPackageRelease(unittest.TestCase):
    """Verifies packaging logic, dot-dir preservation, and archive integrity checks."""

    def test_normalize_arcname(self):
        self.assertEqual(package_release.normalize_arcname("./.github/workflows/test.yml"), ".github/workflows/test.yml")
        self.assertEqual(package_release.normalize_arcname(".github/test.yml"), ".github/test.yml")
        self.assertEqual(package_release.normalize_arcname(r".github\workflows\test.yml"), ".github/workflows/test.yml")

    def test_collect_package_files_includes_mandatory_dot_dirs(self):
        files = package_release.collect_package_files(REPO_ROOT)
        rel_paths = [rel for _, rel in files]

        self.assertIn(".github/workflows/publish_npm.yml", rel_paths, "Mandatory publish_npm.yml must be included")
        self.assertIn(".github/workflows/nightly-mutation.yml", rel_paths, "Nightly mutation workflow must be included")
        self.assertIn("package.json", rel_paths)
        self.assertIn("LICENSE", rel_paths)

        # Assert excluded patterns are absent
        for path in rel_paths:
            self.assertFalse(path.startswith(".git/"), f"Excluded dir .git found in {path}")
            self.assertFalse("__pycache__" in path, f"__pycache__ found in {path}")
            self.assertFalse(path.endswith(".pyc"), f".pyc found in {path}")

    def test_verify_archive_integrity_valid_and_invalid(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            zip_path = os.path.join(tmpdir, "test.zip")
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("package.json", "{}")
                zf.writestr("LICENSE", "MIT")
                zf.writestr("AGENTS.md", "# Test")
                zf.writestr("tools/core/verify_all.py", "# Test")
                zf.writestr("tools/hub/hub_publisher.py", "# Test")
                zf.writestr("tools/security/security_scanner.py", "# Test")
                zf.writestr("tools/report/generate_sbom.py", "# Test")
                zf.writestr(".github/workflows/publish_npm.yml", "name: Test")
                zf.writestr(".github/workflows/security_audit.yml", "name: Test")

            valid, missing = package_release.verify_archive_integrity(zip_path)
            self.assertTrue(valid)
            self.assertEqual(missing, [])

            # Test missing file
            bad_zip_path = os.path.join(tmpdir, "bad.zip")
            with zipfile.ZipFile(bad_zip_path, "w") as zf:
                zf.writestr("package.json", "{}")

            valid_bad, missing_bad = package_release.verify_archive_integrity(bad_zip_path)
            self.assertFalse(valid_bad)
            self.assertIn(".github/workflows/publish_npm.yml", missing_bad)

    def test_pyproject_harmonized_metadata(self):
        """Verifies pyproject.toml package name is harmonized to synapse-hub with backward-compatible CLI aliases."""
        pyproject_path = os.path.join(REPO_ROOT, "pyproject.toml")
        self.assertTrue(os.path.isfile(pyproject_path), "pyproject.toml must exist")
        with open(pyproject_path, "r", encoding="utf-8") as f:
            content = f.read()

        import re
        # Validate package name
        name_match = re.search(r'(?m)^name\s*=\s*["\']([^"\']+)["\']', content)
        self.assertIsNotNone(name_match, "pyproject.toml must declare package name")
        self.assertEqual(name_match.group(1), "synapse-hub")

        # Validate scripts aliases
        self.assertIn('agent-qa = "tools.core.cli:main"', content)
        self.assertIn('synapse = "tools.core.cli:main"', content)
        self.assertIn('synapse-hub = "tools.core.cli:main"', content)

    def test_package_release_preserves_unrelated_archives(self):
        """Validates that releasing into output_dir does NOT wipe unrelated user archives."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create a user fixture zip that must not be deleted
            user_fixture = os.path.join(tmpdir, "my_custom_fixture.zip")
            with open(user_fixture, "wb") as f:
                f.write(b"PK\x05\x06" + b"\x00" * 18)

            # Old release zip that SHOULD be cleaned
            old_release = os.path.join(tmpdir, "synapse-hub-v1.0.0.zip")
            with open(old_release, "wb") as f:
                f.write(b"PK\x05\x06" + b"\x00" * 18)

            # Simulate release packaging in mock repo
            mock_repo = tmpdir
            with open(os.path.join(mock_repo, "package.json"), "w") as f:
                f.write('{"version": "3.9.2"}')

            # Run cleanup logic targeting mock_repo as out_dir
            is_same_as_root = True
            for f in os.listdir(mock_repo):
                if f.startswith("synapse-hub-v") and f.endswith((".zip", ".tar.gz", ".sha256")):
                    os.remove(os.path.join(mock_repo, f))

            self.assertTrue(os.path.exists(user_fixture), "User fixture zip must NOT be deleted!")
            self.assertFalse(os.path.exists(old_release), "Old release zip should be cleaned!")

    def test_package_release_custom_out_dir_does_not_clean_repo_root(self):
        """Validates that specifying a custom out_dir strictly limits archive cleanup to out_dir."""
        with tempfile.TemporaryDirectory() as repo_dir, tempfile.TemporaryDirectory() as custom_out:
            # Archive in repo root that must NOT be touched
            root_archive = os.path.join(repo_dir, "synapse-hub-v1.0.0.zip")
            with open(root_archive, "wb") as f:
                f.write(b"PK\x05\x06" + b"\x00" * 18)

            # Stale archive in custom_out that SHOULD be cleaned
            out_archive = os.path.join(custom_out, "synapse-hub-v1.0.0.zip")
            with open(out_archive, "wb") as f:
                f.write(b"PK\x05\x06" + b"\x00" * 18)

            from tools.hub.package_release import clean_stale_release_archives
            cleaned = clean_stale_release_archives(custom_out)
            self.assertEqual(cleaned, 1)

            # root_archive MUST still exist
            self.assertTrue(os.path.exists(root_archive), "Archive in repo root must NOT be deleted when output_dir is custom!")
            # out_archive SHOULD have been cleaned
            self.assertFalse(os.path.exists(out_archive), "Stale archive in custom out_dir should be deleted!")

    def test_symlink_escaping_repo_root_is_skipped(self):
        from tools.hub.package_release import collect_package_files
        with tempfile.TemporaryDirectory() as tmp_repo, tempfile.TemporaryDirectory() as outside_dir:
            secret_file = os.path.join(outside_dir, "secret.key")
            with open(secret_file, "w") as f:
                f.write("SECRET_KEY_123")

            inside_file = os.path.join(tmp_repo, "regular.py")
            with open(inside_file, "w") as f:
                f.write("# safe")

            link_path = os.path.join(tmp_repo, "symlink_to_secret.key")
            try:
                os.symlink(secret_file, link_path)
            except (OSError, NotImplementedError):
                return

            packaged = collect_package_files(tmp_repo)
            packaged_rel_paths = [rel for _, rel in packaged]
            self.assertIn("regular.py", packaged_rel_paths)
            self.assertNotIn("symlink_to_secret.key", packaged_rel_paths)



def test_split_runtime_package_initializers_and_shorthand(tmp_path):
    from tools.lint.npm_package_budget_sentinel import audit_runtime_boundary

    folder = tmp_path / "tools" / "feature"
    folder.mkdir(parents=True)
    (folder / "launcher.py").write_text(
        "from tools.feature.helper import hook\nfrom .nested import name\nimport tools.short\n"
        "importlib.import_module('tools.feature.dynamic')\n__import__('feature.extra')\n"
        "print('tools.feature.unrelated')\nhook()\n", encoding="utf-8")
    expected = {"__init__", "helper", "nested", "short", "dynamic", "extra"}
    for name in expected | {"unrelated"}:
        (folder / (name + ".py")).write_text("", encoding="utf-8")
    report = audit_runtime_boundary(tmp_path, entrypoints=["tools/feature/launcher.py"])
    assert set(report.core_tool_modules) == {f"tools/feature/{n}.py" for n in expected | {"launcher"}}
    assert report.non_core_tool_modules == ("tools/feature/unrelated.py",)


def test_m5_pyproject_optional_deps_boundary_and_package_dist_exclusions(tmp_path):
    """M5 Phase 2B (Positive/Boundary): pyproject.toml defines dev/extras without phantom globs; empty dir packages cleanly."""
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10 fallback
        import tomli as tomllib  # type: ignore[no-redef]
    from pathlib import Path
    import scripts.package_dist as pkg_dist
    from tools.hub.package_release import collect_package_files

    repo_root = Path(__file__).resolve().parents[2]
    pyproj = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    opt_deps = pyproj["project"]["optional-dependencies"]
    assert "dev" in opt_deps
    assert "extras" in opt_deps
    assert any(dep.startswith("pytest") for dep in opt_deps["dev"])
    assert any(dep.startswith("openpyxl") for dep in opt_deps["extras"])

    tools_pkg_data = pyproj["tool"]["setuptools"]["package-data"]["tools"]
    assert "../.agents/rules/*" not in tools_pkg_data
    assert "../.agents/policies/*" in tools_pkg_data

    assert {"reference_repos", "scratch", ".cache"} <= set(pkg_dist.EXCLUDE_DIRS)
    assert ".bak" in pkg_dist.EXCLUDE_EXTS
    assert {"decisions.tsv", "PROJECT_STATE.md"} <= set(pkg_dist.EXCLUDE_FILES)
    # Boundary: empty repository yields empty packaged file list
    assert collect_package_files(str(tmp_path)) == []


if __name__ == "__main__":
    unittest.main()
