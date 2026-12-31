#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_release_engineering_and_packaging.py
-----------------------------------------------
Acceptance verification for Task 7: Release Engineering, Distribution Parity,
and Clean Onboarding:
  1. Build wheel & npm tarball, install into isolated temp envs outside checkout.
  2. Prove zero imports from source checkout when installed via pip wheel.
  3. Verify resource parity across Python wheel and NPM tarball (domain skills, 15 rules, 9 subagents).
  4. Verify dynamic CLI command list generated from subparsers registry.
  5. Verify elimination of brittle static test/gate/command numbers.
  6. Verify CHANGELOG clearly separates [Unreleased] from published [4.1.4].
"""

import json
import os
from pathlib import Path
import pytest
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

pytestmark = pytest.mark.xdist_group("npm_pack")

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools import cli
from tools.core import i18n
from tools.core.file_lock import FileLock

_WHEEL_LOCK = os.path.join(tempfile.gettempdir(), "synapse_wheel_build.lock")

with open(os.path.join(REPO_ROOT, "package.json"), "r", encoding="utf-8") as f:
    CURRENT_VERSION = json.load(f).get("version", "10.6.0")
with open(os.path.join(REPO_ROOT, "skills_index.json"), encoding="utf-8") as f:
    CATALOG_SKILLS = json.load(f)["skills"]


class TestReleaseEngineeringAndPackaging(unittest.TestCase):
    """Rigorous acceptance test suite for Release Engineering and Packaging Parity."""

    @classmethod
    def setUpClass(cls):
        """Builds Python wheel and sdist distributions once for test class."""
        with FileLock(_WHEEL_LOCK, timeout=120.0):
            output = tempfile.TemporaryDirectory()
            cls.addClassCleanup(output.cleanup)
            build_dir = Path(REPO_ROOT, "build")
            if build_dir.exists():
                shutil.rmtree(build_dir)
            cmd = [
                sys.executable, "-m", "build", "--wheel", "--sdist",
                "--no-isolation", "--outdir", output.name,
            ]
            metadata = Path(REPO_ROOT, "synapse_hub.egg-info")
            existed = metadata.exists()
            try:
                res = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)
            finally:
                if not existed and metadata.is_dir():
                    shutil.rmtree(metadata)
            if res.returncode:
                raise RuntimeError(f"Distribution build failed:\n{res.stdout}\n{res.stderr}")
            (cls.wheel_path,) = Path(output.name).glob(f"synapse_hub-{CURRENT_VERSION}-*.whl")
            (cls.sdist_path,) = Path(output.name).glob(f"synapse_hub-{CURRENT_VERSION}.tar.gz")

    def test_wheel_contains_all_capabilities_and_zero_teamwork(self):
        """Verifies wheel packages domain skills, 15 rules, 9 subagents, and excludes teamwork scratch."""
        with zipfile.ZipFile(self.wheel_path, "r") as z:
            names = z.namelist()

            # 1. Manifest and AGENTS.md present
            self.assertIn("skills_manifest.json", names, "skills_manifest.json missing from wheel")
            self.assertIn("AGENTS.md", names, "AGENTS.md missing from wheel")

            # 2. Domain Skills + 8 Workflow Skills (.agent/skills/) with SKILL.md
            skills = [n for n in names if n.endswith("/SKILL.md") and "claude-ecosystem-repos" not in n]
            domain_skills = [n for n in skills if not n.startswith(".agent/skills/")]
            workflow_skills = [n for n in skills if n.startswith(".agent/skills/")]
            self.assertCountEqual(domain_skills, [row["path"] for row in CATALOG_SKILLS])
            self.assertEqual(len(workflow_skills), 9, f"Expected 9 workflow skills in wheel, found {len(workflow_skills)}")

            # 3. 15 Core Rules
            rules = [n for n in names if (n.startswith(".agents/rules/") or any(n.startswith(p) for p in ("playbooks/standards/", "playbooks/automation/", "playbooks/testing/", "standards/", "automation/", "testing/"))) and n.endswith(".md") and not n.endswith("/SKILL.md") and "/examples/" not in n and ("_rules.md" in n or any(r in n for r in ("author-integrity", "communication-style", "git-push", "context-engineering", "graphify", "lessons-learned", "skill-precedence", "stack-auto-router", "systematic-debugging", "mandatory-playwright")))]
            self.assertEqual(len(rules), 15, f"Expected 15 rules in wheel, found {len(rules)}")

            # 4. 9 Subagent profiles
            agents = [n for n in names if (n.startswith(".agents/agents/") or n.startswith("ai-agents/personas/")) and n.endswith(".md")]
            self.assertEqual(len(agents), 9, f"Expected 9 subagents in wheel, found {len(agents)}")

            # 5. Strict zero-leakage: No teamwork scratch files in wheel
            teamwork = [n for n in names if ".agents/teamwork" in n]
            self.assertEqual(len(teamwork), 0, f"Found prohibited teamwork files in wheel: {teamwork}")

    def test_wheel_isolated_install_and_zero_source_checkout_import(self):
        """Installs wheel in clean isolated venv outside repo checkout, verifying zero source imports."""
        with tempfile.TemporaryDirectory() as td:
            venv_dir = os.path.join(td, "isolated_venv")
            subprocess.run([sys.executable, "-m", "venv", venv_dir], check=True, capture_output=True)

            bin_dir = os.path.join(venv_dir, "Scripts") if sys.platform == "win32" else os.path.join(venv_dir, "bin")
            pip_bin = os.path.join(bin_dir, "pip.exe" if sys.platform == "win32" else "pip")
            py_bin = os.path.join(bin_dir, "python.exe" if sys.platform == "win32" else "python")
            agent_qa_bin = os.path.join(bin_dir, "agent-qa.exe" if sys.platform == "win32" else "agent-qa")

            # Install wheel into isolated venv
            install_res = subprocess.run([pip_bin, "install", self.wheel_path], capture_output=True, text=True)
            self.assertEqual(install_res.returncode, 0, f"pip install failed:\n{install_res.stderr}")

            # Run in a clean external workspace directory with NO synapse-hub files
            external_workdir = os.path.join(td, "user_project")
            os.makedirs(external_workdir)

            # 1. Test CLI entrypoint --version
            v_res = subprocess.run([agent_qa_bin, "--version"], cwd=external_workdir, capture_output=True, text=True)
            self.assertEqual(v_res.returncode, 0)
            self.assertIn(CURRENT_VERSION, v_res.stdout)

            # 2. Test CLI entrypoint skills list
            s_res = subprocess.run([agent_qa_bin, "skills"], cwd=external_workdir, capture_output=True, text=True)
            self.assertEqual(s_res.returncode, 0)
            self.assertRegex(s_res.stdout, rf"(?m)^full\s+Complete Enterprise Hub\s+{len(CATALOG_SKILLS)}\s")

            # 3. Test Python import in external process with strict source isolation check
            probe_script = f"""
import os, sys
import tools
from tools import rules_router, cli
from tools.core import token_estimator

# Verify tools does NOT import from repository checkout
source_repo = {repr(REPO_ROOT)}
assert not os.path.normcase(tools.__file__).startswith(os.path.normcase(source_repo)), f"Leak: imported from source checkout {{tools.__file__}}"
assert venv_site_packages in tools.__file__.lower(), f"Expected venv site-packages, got {{tools.__file__}}"

# Verify repo_root resolves to site-packages directory
repo_root = rules_router._find_repo_root()
assert os.path.isdir(os.path.join(repo_root, ".agents", "skills")) or os.path.isfile(os.path.join(repo_root, "skills_manifest.json")), f"Skills/manifest missing in {{repo_root}}"
assert os.path.isfile(os.path.join(repo_root, "skills_manifest.json")), f"Manifest missing in {{repo_root}}"

# Verify manifest discovery
manifest = token_estimator._get_skills_manifest(repo_root)
assert sorted(manifest) == {sorted(skill["id"] for skill in CATALOG_SKILLS)!r}, "Installed manifest differs from catalog"

# Verify full routing & hydration in isolated venv
route_result = rules_router.route_rules(os.getcwd(), task_type="api")
assert len(route_result["recommended_rules"]) > 0, "No recommended rules routed"
assert len(route_result["recommended_skills"]) > 0, "No recommended skills routed"
assert "token_metrics" in route_result, "token_metrics missing in route_result"
metrics = route_result["token_metrics"]
assert "estimated_hydration_tokens" in metrics, "Hydration tokens missing"
assert metrics["estimated_hydration_tokens"] > 0, "Hydration tokens must be positive"

print("ISOLATED_INSTALL_VERIFIED_SUCCESS")
"""
            sp_dir = os.path.join(venv_dir, "lib")
            site_packages_hint = "site-packages"

            env = os.environ.copy()
            # Clear PYTHONPATH so it cannot inherit parent repo
            env.pop("PYTHONPATH", None)

            probe_runner = f"""
venv_site_packages = {repr(site_packages_hint)}
{probe_script}
"""
            probe_res = subprocess.run(
                [py_bin, "-c", probe_runner],
                cwd=external_workdir,
                env=env,
                capture_output=True,
                text=True
            )
            self.assertEqual(probe_res.returncode, 0, f"Probe failed:\n{probe_res.stderr}\n{probe_res.stdout}")
            self.assertIn("ISOLATED_INSTALL_VERIFIED_SUCCESS", probe_res.stdout)

    def test_sdist_contains_all_capabilities_and_zero_teamwork(self):
        """Verifies sdist tarball packages domain skills, 15 rules, 9 subagents, and excludes teamwork scratch and pycache."""
        import tarfile
        with tarfile.open(self.sdist_path, "r:gz") as t:
            names = t.getnames()

            # Strip root dir (e.g. synapse_hub-4.2.0/)
            stripped = [n.split("/", 1)[1] if "/" in n else n for n in names]

            # 1. Manifest and AGENTS.md present
            self.assertIn("skills_manifest.json", stripped, "skills_manifest.json missing from sdist")
            self.assertIn("AGENTS.md", stripped, "AGENTS.md missing from sdist")

            # 2. Domain Skills + 8 Workflow Skills (.agent/skills/) with SKILL.md
            skills = [n for n in stripped if n.endswith("/SKILL.md") and not any(x in n for x in ("claude-ecosystem-repos", "examples/"))]
            domain_skills = [n for n in skills if not n.startswith(".agent/skills/")]
            workflow_skills = [n for n in skills if n.startswith(".agent/skills/")]
            self.assertCountEqual(domain_skills, [row["path"] for row in CATALOG_SKILLS])
            self.assertEqual(len(workflow_skills), 9, f"Expected 9 workflow skills in sdist, found {len(workflow_skills)}")

            # 3. 15 Core Rules
            rules = [n for n in stripped if (n.startswith(".agents/rules/") or any(n.startswith(p) for p in ("playbooks/standards/", "playbooks/automation/", "playbooks/testing/", "standards/", "automation/", "testing/"))) and n.endswith(".md") and not n.endswith("/SKILL.md") and "/examples/" not in n and ("_rules.md" in n or any(r in n for r in ("author-integrity", "communication-style", "git-push", "context-engineering", "graphify", "lessons-learned", "skill-precedence", "stack-auto-router", "systematic-debugging", "mandatory-playwright")))]
            self.assertEqual(len(rules), 15, f"Expected 15 rules in sdist, found {len(rules)}")

            # 4. 9 Subagent profiles
            agents = [n for n in stripped if (n.startswith(".agents/agents/") or n.startswith("ai-agents/personas/")) and n.endswith(".md")]
            self.assertEqual(len(agents), 9, f"Expected 9 subagents in sdist, found {len(agents)}")

            # 5. Strict zero-leakage: No teamwork scratch files or bytecode in sdist
            teamwork = [n for n in stripped if ".agents/teamwork" in n]
            self.assertEqual(len(teamwork), 0, f"Found prohibited teamwork files in sdist: {teamwork}")
            pycache = [n for n in stripped if "__pycache__" in n or n.endswith(".pyc") or ".pyc." in n]
            self.assertEqual(len(pycache), 0, f"Found prohibited pycache in sdist: {pycache}")

    def test_sdist_excludes_transient_pytest_pyc_pid_files(self):
        """Verifies MANIFEST.in excludes transient pytest bytecode files like *.pyc.<pid> during parallel builds."""
        import tarfile

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            pycache_dir = td_path / "tools" / "core" / "__pycache__"
            pycache_dir.mkdir(parents=True)
            (td_path / "tools" / "__init__.py").write_text("", encoding="utf-8")
            (td_path / "tools" / "core" / "__init__.py").write_text("", encoding="utf-8")
            (pycache_dir / "test_memory_os.cpython-311-pytest-9.2.0.pyc.1412").write_bytes(b"transient")
            (pycache_dir / "test_memory_os.cpython-311.pyc").write_bytes(b"compiled")
            for fname in ("MANIFEST.in", "pyproject.toml", "README.md"):
                shutil.copy2(Path(REPO_ROOT) / fname, td_path / fname)

            out_dir = td_path / "dist_out"
            res = subprocess.run(
                [sys.executable, "-m", "build", "--sdist", "--no-isolation", "--outdir", str(out_dir)],
                cwd=td_path,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, f"Isolated sdist build failed:\n{res.stdout}\n{res.stderr}")
            (sdist_file,) = out_dir.glob("*.tar.gz")
            with tarfile.open(sdist_file, "r:gz") as t:
                leaked = [n for n in t.getnames() if "__pycache__" in n or ".pyc" in n]
            self.assertEqual(leaked, [], f"Found prohibited pycache entries in sdist: {leaked}")

    def test_sdist_isolated_install_and_zero_source_checkout_import(self):
        """Installs sdist in clean isolated venv outside repo checkout, verifying zero source imports."""
        with tempfile.TemporaryDirectory() as td:
            venv_dir = os.path.join(td, "isolated_sdist_venv")
            subprocess.run([sys.executable, "-m", "venv", venv_dir], check=True, capture_output=True)

            bin_dir = os.path.join(venv_dir, "Scripts") if sys.platform == "win32" else os.path.join(venv_dir, "bin")
            pip_bin = os.path.join(bin_dir, "pip.exe" if sys.platform == "win32" else "pip")
            py_bin = os.path.join(bin_dir, "python.exe" if sys.platform == "win32" else "python")
            agent_qa_bin = os.path.join(bin_dir, "agent-qa.exe" if sys.platform == "win32" else "agent-qa")

            # Install sdist into isolated venv
            install_res = subprocess.run([pip_bin, "install", self.sdist_path], capture_output=True, text=True)
            self.assertEqual(install_res.returncode, 0, f"pip install sdist failed:\n{install_res.stderr}")

            # Run in a clean external workspace directory with NO synapse-hub files
            external_workdir = os.path.join(td, "user_project_sdist")
            os.makedirs(external_workdir)

            # 1. Test CLI entrypoint --version
            v_res = subprocess.run([agent_qa_bin, "--version"], cwd=external_workdir, capture_output=True, text=True)
            self.assertEqual(v_res.returncode, 0)
            self.assertIn(CURRENT_VERSION, v_res.stdout)

            # 2. Test CLI entrypoint skills list
            s_res = subprocess.run([agent_qa_bin, "skills"], cwd=external_workdir, capture_output=True, text=True)
            self.assertEqual(s_res.returncode, 0)
            self.assertRegex(s_res.stdout, rf"(?m)^full\s+Complete Enterprise Hub\s+{len(CATALOG_SKILLS)}\s")

            # 3. Test Python import in external process with strict source isolation check
            probe_script = f"""
import os, sys
import tools
from tools import rules_router, cli
from tools.core import token_estimator

# Verify tools does NOT import from repository checkout
source_repo = {repr(REPO_ROOT)}
assert not os.path.normcase(tools.__file__).startswith(os.path.normcase(source_repo)), f"Leak: imported from source checkout {{tools.__file__}}"
assert venv_site_packages in tools.__file__.lower(), f"Expected venv site-packages, got {{tools.__file__}}"

# Verify repo_root resolves to site-packages directory
repo_root = rules_router._find_repo_root()
assert os.path.isdir(os.path.join(repo_root, ".agents", "skills")) or os.path.isfile(os.path.join(repo_root, "skills_manifest.json")), f"Skills/manifest missing in {{repo_root}}"
assert os.path.isfile(os.path.join(repo_root, "skills_manifest.json")), f"Manifest missing in {{repo_root}}"

# Verify manifest discovery
manifest = token_estimator._get_skills_manifest(repo_root)
assert sorted(manifest) == {sorted(skill["id"] for skill in CATALOG_SKILLS)!r}, "Installed manifest differs from catalog"

# Verify full routing & hydration in isolated venv
route_result = rules_router.route_rules(os.getcwd(), task_type="api")
assert len(route_result["recommended_rules"]) > 0, "No recommended rules routed"
assert len(route_result["recommended_skills"]) > 0, "No recommended skills routed"
assert "token_metrics" in route_result, "token_metrics missing in route_result"
metrics = route_result["token_metrics"]
assert "estimated_hydration_tokens" in metrics, "Hydration tokens missing"
assert metrics["estimated_hydration_tokens"] > 0, "Hydration tokens must be positive"

print("SDIST_ISOLATED_INSTALL_VERIFIED_SUCCESS")
"""
            site_packages_hint = "site-packages"

            env = os.environ.copy()
            env.pop("PYTHONPATH", None)

            probe_runner = f"""
venv_site_packages = {repr(site_packages_hint)}
{probe_script}
"""
            probe_res = subprocess.run(
                [py_bin, "-c", probe_runner],
                cwd=external_workdir,
                env=env,
                capture_output=True,
                text=True
            )
            self.assertEqual(probe_res.returncode, 0, f"Sdist probe failed:\n{probe_res.stderr}\n{probe_res.stdout}")
            self.assertIn("SDIST_ISOLATED_INSTALL_VERIFIED_SUCCESS", probe_res.stdout)

    def test_npm_tarball_packaging_and_resource_parity(self):
        """Packs npm tarball and verifies parity of resources (.agents, skills, rules) and bin entrypoint."""
        npm_bin = (shutil.which("npm.cmd") or shutil.which("npm")) if sys.platform == "win32" else shutil.which("npm")
        node_bin = shutil.which("node")
        if not npm_bin or not node_bin:
            self.skipTest("npm or node not installed on host")

        with tempfile.TemporaryDirectory() as td:
            pack_res = subprocess.run([npm_bin, "pack", "--pack-destination", td], cwd=REPO_ROOT, capture_output=True, text=True)
            self.assertEqual(pack_res.returncode, 0, f"npm pack failed: {pack_res.stderr}")

            tgz_files = [f for f in os.listdir(td) if f.endswith(".tgz")]
            self.assertTrue(len(tgz_files) > 0, "No npm tarball generated")
            tarball_path = os.path.join(td, tgz_files[0])

            # Unpack tarball in clean directory
            unpack_dir = os.path.join(td, "unpacked")
            os.makedirs(unpack_dir)
            shutil.unpack_archive(tarball_path, unpack_dir)

            pkg_root = os.path.join(unpack_dir, "package")
            self.assertTrue(os.path.isdir(pkg_root), "Unpacked package root not found")

            # 1. Verify bin/agent-qa.js execution
            version_res = subprocess.run([node_bin, "bin/agent-qa.js", "version"], cwd=pkg_root, capture_output=True, text=True)
            self.assertEqual(version_res.returncode, 0, f"agent-qa.js version failed: {version_res.stderr}")
            self.assertIn(CURRENT_VERSION, version_res.stdout)
            self.assertIn(f"{len(CATALOG_SKILLS)} Standardized Skills", version_res.stdout)

            # 2. Verify skills & rules present
            has_legacy = os.path.isdir(os.path.join(pkg_root, ".agents", "skills"))
            has_lifecycle = (
                (os.path.isdir(os.path.join(pkg_root, "playbooks", "testing")) and os.path.isdir(os.path.join(pkg_root, "playbooks", "standards")))
                or (os.path.isdir(os.path.join(pkg_root, "testing")) and os.path.isdir(os.path.join(pkg_root, "standards")))
            )
            self.assertTrue(has_legacy or has_lifecycle, "skills/rules dirs missing from npm package")

            # 3. Verify zero teamwork scratch
            teamwork_dir = os.path.join(pkg_root, ".agents", "teamwork")
            self.assertFalse(os.path.exists(teamwork_dir), "teamwork scratch files must not be in npm tarball")

    def test_dynamic_cli_command_list_generation(self):
        """Verifies get_registered_commands dynamically introspects subparsers and powers --json / --markdown."""
        parser = cli.build_parser("en")
        commands = cli.get_registered_commands(parser, "en")

        self.assertGreaterEqual(len(commands), 50, "Expected at least 50 commands registered")
        names = {c["name"] for c in commands}
        self.assertIn("verify", names)
        self.assertIn("mutate", names)
        self.assertIn("rules-router", names)
        self.assertIn("doctor", names)
        self.assertIn("help", names)

        for cmd in commands:
            self.assertTrue(cmd["name"], "Command name must be non-empty")
            self.assertTrue(cmd["prog"].startswith("synapse-hub "), f"Invalid prog: {cmd['prog']}")

        # Test CLI help --json
        res_json = subprocess.run([sys.executable, "tools/core/cli.py", "help", "--json"], cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertEqual(res_json.returncode, 0, res_json.stderr)
        parsed_json = json.loads(res_json.stdout)
        self.assertEqual(len(parsed_json), len(commands))

        # Test CLI help --markdown
        res_md = subprocess.run([sys.executable, "tools/core/cli.py", "help", "--markdown"], cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertEqual(res_md.returncode, 0, res_md.stderr)
        self.assertIn("| Command | Aliases | Description |", res_md.stdout)
        self.assertIn("`verify`", res_md.stdout)

    def test_zero_stale_static_numbers(self):
        """Ensures i18n, welcome_page, and README have no stale static test or command counts."""
        # 1. i18n should not contain hardcoded "58+" commands
        self.assertNotIn("58+", i18n.MESSAGES["en"]["opt_all"])
        self.assertNotIn("58+", i18n.MESSAGES["vi"]["opt_all"])
        self.assertNotIn("58+", i18n.MESSAGES["en"]["tip_all"])
        self.assertNotIn("58+", i18n.MESSAGES["vi"]["tip_all"])

        # 2. welcome_page totalSkills must match the current catalog size
        from tools.contrib import welcome_page
        meta = welcome_page.get_hub_metadata()
        self.assertEqual(meta["totalSkills"], len(CATALOG_SKILLS))

        # 3. README.md & README.en.md badges should not contain hardcoded 1001+ tests
        for fname in ("README.md", "README.en.md"):
            with open(os.path.join(REPO_ROOT, fname), "r", encoding="utf-8") as f:
                content = f.read()
            self.assertNotIn("tests-1001%2B", content, f"{fname} has stale 1001+ test badge")

    def test_changelog_separates_unreleased_from_published_v414(self):
        """Verifies CHANGELOG.md strictly distinguishes [Unreleased] from published [4.1.4]."""
        changelog_path = os.path.join(REPO_ROOT, "CHANGELOG.md")
        self.assertTrue(os.path.isfile(changelog_path))
        with open(changelog_path, "r", encoding="utf-8") as f:
            content = f.read()

        # Both sections must exist
        self.assertIn("## [Unreleased]", content)
        self.assertIn("## [4.1.4] - 2026-11-14", content)

        # Unreleased section must come before [4.1.4]
        unreleased_idx = content.index("## [Unreleased]")
        v414_idx = content.index("## [4.1.4] - 2026-11-14")
        self.assertLess(unreleased_idx, v414_idx, "[Unreleased] must precede [4.1.4]")

        # Post-4.1.4 features must reside in [Unreleased]
        unreleased_text = content[unreleased_idx:v414_idx]
        self.assertIn("Release Packaging Parity", unreleased_text)
        self.assertIn("Direct CLI & API Consent Boundaries", unreleased_text)
        self.assertIn("Canonical Skill Folder Content Digest", unreleased_text)
        self.assertIn("Quality Metrics & CI Semantics", unreleased_text)

        # Published 4.1.4 must retain historical release scope
        published_text = content[v414_idx:content.index("## [4.1.3]")]
        self.assertIn("Attribution & License Integrity Guard", published_text)
        self.assertIn("Enterprise Audit Report", published_text)


class TestCheckVersionSyncMovedEntrypoints(unittest.TestCase):
    """Focused 4-scenario regression tests for check_version_sync moved entrypoint auditing."""

    def test_m3_check_version_sync_audits_moved_entrypoints_positive(self):
        """Positive: extract_versions audits tools/core/cli.py, tools/mcp/*, and tools/contrib/ui_server.py."""
        import tools.hub.check_version_sync as cvs
        versions = cvs.extract_versions(REPO_ROOT)
        for expected_key in (
            "tools/core/cli.py",
            "tools/mcp/mcp_server.py",
            "tools/mcp/mcp_excel_server.py",
            "tools/mcp/mcp_docx_server.py",
            "tools/contrib/ui_server.py",
        ):
            self.assertIn(expected_key, versions, f"Missing moved entrypoint in version sync: {expected_key}")
            self.assertEqual(versions[expected_key], CURRENT_VERSION)

    def test_m3_check_version_sync_detects_drift_in_moved_cli_negative(self):
        """Negative: Version drift in tools/core/cli.py is caught by check_sync."""
        import tools.hub.check_version_sync as cvs
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "package.json").write_text(json.dumps({"version": "5.1.1"}), encoding="utf-8")
            (Path(td) / "tools" / "core").mkdir(parents=True, exist_ok=True)
            (Path(td) / "tools" / "core" / "cli.py").write_text('version = "0.0.1"\n', encoding="utf-8")
            synced, versions, _ = cvs.check_sync(td)
            self.assertFalse(synced)
            self.assertEqual(versions.get("tools/core/cli.py"), "0.0.1")

    def test_checks_documented_action_pin_without_hook_release_tag(self):
        from tools.hub.check_version_sync import extract_versions

        for name, heading in (("README.md", "Phiên bản"), ("README.en.md", "Version")):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as workspace:
                (Path(workspace) / name).write_text(
                    f"> **{heading}:** `v5.2.2`\n"
                    "  uses: TeeVee98/Synapse-Hub@v5.0.0\n"
                    "    rev: <tag-or-commit-containing-these-hooks>\n",
                    encoding="utf-8",
                )
                versions = extract_versions(workspace)
                self.assertEqual(versions[name], "5.2.2")
                self.assertEqual(versions[f"{name} (GitHub Action pin)"], "5.0.0")

    def test_m3_check_version_sync_boundary_missing_and_empty(self):
        """Boundary: Empty repo returns False without crash; legacy paths remain supported."""
        import tools.hub.check_version_sync as cvs
        with tempfile.TemporaryDirectory() as td:
            synced, versions, msg = cvs.check_sync(td)
            self.assertFalse(synced)
            self.assertEqual(versions, {})
            self.assertTrue(msg)

    def test_m3_check_version_sync_cli_resilience(self):
        """Resilience: check_version_sync CLI exits 0 on synced repo."""
        res = subprocess.run(
            [sys.executable, os.path.join(REPO_ROOT, "tools", "hub", "check_version_sync.py")],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("32 targets", res.stdout)


if __name__ == "__main__":
    unittest.main()


def test_ui_version_positive_runtime_binding(tmp_path):
    from tools.hub.check_version_sync import extract_versions
    ui = tmp_path / "tools/contrib/ui_server.py"
    ui.parent.mkdir(parents=True)
    ui.parent.parent.joinpath("__init__.py").write_text('__version__ = "1.2.3"', encoding="utf-8")
    ui.write_text('import tools\nreply = {"version": tools.__version__}', encoding="utf-8")
    assert extract_versions(str(tmp_path))["tools/contrib/ui_server.py"] == "1.2.3"


def test_ui_version_negative_unrelated_bindings(tmp_path):
    from tools.hub.check_version_sync import extract_versions
    ui = tmp_path / "tools/contrib/ui_server.py"
    ui.parent.mkdir(parents=True)
    ui.parent.parent.joinpath("__init__.py").write_text('__version__ = "1.2.3"', encoding="utf-8")
    for source in ('# "version": tools.__version__', 'x = {"version": other.__version__}',
                   'x = {"version": tools.__version__ + "-local"}', 'broken = {'):
        ui.write_text(source, encoding="utf-8")
        assert "tools/contrib/ui_server.py" not in extract_versions(str(tmp_path))


def test_ui_version_boundary_missing_provider(tmp_path):
    from tools.hub.check_version_sync import extract_versions
    ui = tmp_path / "tools/contrib/ui_server.py"
    ui.parent.mkdir(parents=True)
    ui.write_text('import tools\nx = {"version": tools.__version__}', encoding="utf-8")
    assert "tools/contrib/ui_server.py" not in extract_versions(str(tmp_path))


def test_ui_version_cli_resilience_preserves_literal_drift(tmp_path):
    from tools.hub.check_version_sync import extract_versions
    ui = tmp_path / "tools/contrib/ui_server.py"
    ui.parent.mkdir(parents=True)
    ui.write_text('reply = {"version": "0.9.0"}', encoding="utf-8")
    assert extract_versions(str(tmp_path))["tools/contrib/ui_server.py"] == "0.9.0"
