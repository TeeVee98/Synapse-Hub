#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
tests/core/test_packaging_parity.py — Package Integrity & Strict Release Workflows Test Suite
-----------------------------------------------------------------------------------------
Validates:
  1. Python wheel artifact builds cleanly and includes skills_manifest.json and agent-skills entry point.
  2. Built wheel executes smoke tests in a clean, isolated environment without repository checkout.
  3. tools/author_integrity.py validates licenses from dist-info metadata in isolated environments.
  4. All GitHub Action workflows pin action references to 40-character commit SHAs.
  5. No indiscriminate continue-on-error statements exist in release publishing workflows.
  6. Documentation installation recipes synchronize with package metadata (pip install synapse-hub).
"""

import json
import os
import sys
import re
import glob
import tarfile
import zipfile
import tempfile
import subprocess
import shutil
from pathlib import Path
import pytest
from tools.core.file_lock import FileLock

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
WORKFLOW_DIR = os.path.join(REPO_ROOT, ".github", "workflows")
with open(os.path.join(REPO_ROOT, "skills_index.json"), encoding="utf-8") as _skill_index:
    CATALOG_SKILLS = json.load(_skill_index)["skills"]
_WHEEL_LOCK = os.path.join(tempfile.gettempdir(), "synapse_wheel_build.lock")
_NPM_LOCK = os.path.join(tempfile.gettempdir(), "synapse_npm_pack_install.lock")


def test_wheel_build_parity_and_entrypoints():
    """Verifies that the wheel builds cleanly and packages skills_manifest.json and all console scripts."""
    with FileLock(_WHEEL_LOCK, timeout=120.0):
        build_dir = os.path.join(REPO_ROOT, "build")
        if os.path.exists(build_dir):
            shutil.rmtree(build_dir, ignore_errors=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            cmd = [sys.executable, "-m", "pip", "wheel", "--no-deps", "-w", tmpdir, REPO_ROOT]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            assert res.returncode == 0, f"pip wheel build failed:\n{res.stderr}\n{res.stdout}"

            wheels = glob.glob(os.path.join(tmpdir, "*.whl"))
            assert len(wheels) == 1, f"Expected 1 wheel, found: {wheels}"
            wheel_path = wheels[0]

            with zipfile.ZipFile(wheel_path, "r") as zf:
                namelist = zf.namelist()

                # Verify skills_manifest.json is packaged
                has_manifest = any("skills_manifest.json" in n for n in namelist)
                assert has_manifest, f"skills_manifest.json missing from wheel namelist: {namelist[:20]}"

                # Verify entry_points.txt declares agent-skills
                ep_entries = [n for n in namelist if n.endswith("entry_points.txt")]
                assert ep_entries, "entry_points.txt not found in wheel dist-info"
                ep_content = zf.read(ep_entries[0]).decode("utf-8")

                expected_scripts = ["agent-qa", "agent-skills", "synapse", "synapse-hub"]
                for script in expected_scripts:
                    assert f"{script} = tools.core.cli:main" in ep_content, (
                        f"Console script '{script}' missing from wheel entry_points.txt:\n{ep_content}"
                    )


def test_wheel_smoke_in_isolated_environment():
    """Verifies that the built wheel executes smoke commands in an isolated directory without repository checkout."""
    with FileLock(_WHEEL_LOCK, timeout=120.0):
        build_dir = os.path.join(REPO_ROOT, "build")
        if os.path.exists(build_dir):
            shutil.rmtree(build_dir, ignore_errors=True)
        # Clean ephemeral lock files that could conflict with wheel build on Windows
        for lock_file in glob.glob(os.path.join(REPO_ROOT, "tools", "*.lock")):
            Path(lock_file).unlink(missing_ok=True)
        with tempfile.TemporaryDirectory() as wheel_dir, tempfile.TemporaryDirectory() as isolated_env:
            # 1. Build the wheel
            cmd = [sys.executable, "-m", "pip", "wheel", "--no-deps", "-w", wheel_dir, REPO_ROOT]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            assert res.returncode == 0, f"pip wheel failed: {res.stderr}"
            wheel_path = glob.glob(os.path.join(wheel_dir, "*.whl"))[0]

            # 2. Extract wheel into an isolated directory (simulating site-packages)
            with zipfile.ZipFile(wheel_path, "r") as zf:
                zf.extractall(isolated_env)

            # 3. Execute `tools.cli:main version` in isolated environment (outside repo checkout)
            runner_code = (
                "import sys; "
                f"sys.path.insert(0, r'{isolated_env}'); "
                "from tools.core.cli import main; "
                "sys.argv = ['agent-qa', 'version']; "
                "main()"
            )
            run_env = os.environ.copy()
            run_env["PYTHONIOENCODING"] = "utf-8"
            # The smoke commands inspect the installed wheel. Online update workers
            # can retain its temporary working directory after the CLI exits.
            run_env["SYNAPSE_OFFLINE"] = "1"
            run_res = subprocess.run(
                [sys.executable, "-c", runner_code],
                cwd=isolated_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=run_env,
                timeout=30,
            )
            assert run_res.returncode == 0, (
                f"Isolated CLI version execution failed (exit code {run_res.returncode}):\n"
                f"stdout: {run_res.stdout}\nstderr: {run_res.stderr}"
            )
            assert "Agent-QA Hub CLI v" in run_res.stdout
            assert f"Catalog: {len(CATALOG_SKILLS)} Standardized Skills" in run_res.stdout
            assert "Thế Vị (@TeeVee98)" in run_res.stdout

            # 4. Execute `tools.cli:main skills --list-profiles`
            runner_skills = (
                "import sys; "
                f"sys.path.insert(0, r'{isolated_env}'); "
                "from tools.core.cli import main; "
                "sys.argv = ['agent-qa', 'skills', '--list-profiles']; "
                "main()"
            )
            skills_res = subprocess.run(
                [sys.executable, "-c", runner_skills],
                cwd=isolated_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=run_env,
                timeout=30,
            )
            assert skills_res.returncode == 0, (
                f"Isolated CLI skills execution failed (exit code {skills_res.returncode}):\n"
                f"stdout: {skills_res.stdout}\nstderr: {skills_res.stderr}"
            )
            assert "core-web-qa" in skills_res.stdout
            assert "perf-and-load" in skills_res.stdout


def test_author_integrity_handles_dist_info_licenses():
    """Verifies that author_integrity.py correctly resolves licenses from dist-info directories when root LICENSE is absent."""
    sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))
    from author_integrity import verify_author_attribution, assert_integrity_or_raise, _resolve_license_content

    # In current repository root, LICENSE exists and passes
    valid, violations = verify_author_attribution(REPO_ROOT)
    assert valid, f"Repository author attribution failed: {violations}"
    assert assert_integrity_or_raise(REPO_ROOT) is True

    # In a simulated isolated site-packages environment (where LICENSE is in dist-info/licenses/)
    with tempfile.TemporaryDirectory() as fake_site_packages:
        dist_info = os.path.join(fake_site_packages, "synapse_hub-4.1.4.dist-info", "licenses")
        os.makedirs(dist_info, exist_ok=True)

        # Copy canonical LICENSE into dist-info
        canonical_lic = os.path.join(REPO_ROOT, "LICENSE")
        with open(canonical_lic, "r", encoding="utf-8") as f:
            lic_body = f.read()
        with open(os.path.join(dist_info, "LICENSE"), "w", encoding="utf-8") as f:
            f.write(lic_body)

        # Ensure no root LICENSE exists in fake_site_packages
        assert not os.path.exists(os.path.join(fake_site_packages, "LICENSE"))

        # Verify that _resolve_license_content finds dist-info/licenses/LICENSE
        content, src = _resolve_license_content(fake_site_packages)
        assert content is not None, "Failed to resolve license from dist-info"
        assert "Thế Vị" in content

        # Verify attribution check passes in simulated site-packages
        valid_iso, viols_iso = verify_author_attribution(fake_site_packages)
        assert valid_iso, f"Expected valid attribution in isolated dist-info: {viols_iso}"

        # Negative test: corrupted license notice raises violation
        with open(os.path.join(dist_info, "LICENSE"), "w", encoding="utf-8") as f:
            f.write("Altered license without author attribution.")
        bad_valid, bad_viols = verify_author_attribution(fake_site_packages)
        assert not bad_valid
        assert any("LICENSE" in v for v in bad_viols)


def test_workflow_actions_pinned_to_full_commit_shas():
    """Verifies that all GitHub Action references across all .github/workflows/*.yml files are pinned to full 40-character SHAs."""
    workflow_files = glob.glob(os.path.join(WORKFLOW_DIR, "*.yml"))
    assert len(workflow_files) >= 5, f"Expected at least 5 workflow files, found: {workflow_files}"

    sha_pattern = re.compile(r"^[a-zA-Z0-9_\-\.\/]+@[0-9a-f]{40}(\s*#.*)?$")
    unpinned = []

    for wf in workflow_files:
        with open(wf, "r", encoding="utf-8") as f:
            lines = f.readlines()
        for idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("uses:"):
                action_ref = stripped.split("uses:", 1)[1].strip()
                # Exclude local composite actions like `./.github/actions/...`
                if action_ref.startswith("./"):
                    continue
                if not sha_pattern.match(action_ref):
                    unpinned.append(f"{os.path.basename(wf)}:{idx}: {action_ref}")

    assert not unpinned, (
        f"Found {len(unpinned)} unpinned GitHub Action reference(s) (must use 40-char SHA):\n"
        + "\n".join(unpinned)
    )


def test_no_indiscriminate_continue_on_error_in_workflows():
    """Verifies that no publish job or step uses indiscriminate continue-on-error: true."""
    publish_wf = os.path.join(WORKFLOW_DIR, "publish_npm.yml")
    assert os.path.exists(publish_wf), f"Workflow file not found: {publish_wf}"

    with open(publish_wf, "r", encoding="utf-8") as f:
        content = f.read()

    # Assert no continue-on-error exists in publish_npm.yml
    assert "continue-on-error: true" not in content, (
        "publish_npm.yml must not contain indiscriminate continue-on-error: true"
    )

    # Verify duplicate version regex catches exact expected patterns
    expected_regex = r"EPUBLISHCONFLICT|previously published|already exists|409 Conflict"
    assert "EPUBLISHCONFLICT|previously published|already exists|409 Conflict" in content, (
        f"Missing exact duplicate conflict pattern '{expected_regex}' in publish_npm.yml"
    )

    # Verify all workflows have no continue-on-error: true
    for wf in glob.glob(os.path.join(WORKFLOW_DIR, "*.yml")):
        with open(wf, "r", encoding="utf-8") as f:
            c = f.read()
        assert "continue-on-error: true" not in c, (
            f"Indiscriminate continue-on-error: true found in {os.path.basename(wf)}"
        )


def test_readme_install_recipe_parity():
    """Verifies that README.md and README.en.md use verified GitHub pip install instead of stale PyPI claims."""
    expected_pip_recipe = "pip install git+https://github.com/TeeVee98/Synapse-Hub.git"
    for filename in ["README.md", "README.en.md"]:
        path = os.path.join(REPO_ROOT, filename)
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
        assert "pip install agent-qa" not in content, (
            f"{filename} contains outdated 'pip install agent-qa' reference"
        )
        assert "pip install synapse-hub" not in content, (
            f"{filename} contains unverified PyPI 'pip install synapse-hub' claim"
        )
        assert expected_pip_recipe in content, (
            f"{filename} missing synchronized '{expected_pip_recipe}' reference"
        )


def test_manifest_fallback_resolution_and_error_handling():
    """Verifies fallback manifest resolution and graceful error handling when manifest is missing."""
    sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))
    import skill_profiles

    # 1. Normal resolution finds root skills_manifest.json
    resolved = skill_profiles.resolve_manifest_path(REPO_ROOT)
    assert resolved is not None and os.path.isfile(resolved)
    mf = skill_profiles.load_manifest(resolved)
    assert mf["totalSkills"] == len(CATALOG_SKILLS)
    assert sorted(skill["id"] for skill in mf["skills"]) == sorted(skill["id"] for skill in CATALOG_SKILLS)

    # 2. In a directory with no manifest, raises FileNotFoundError with clear actionable instructions
    with tempfile.TemporaryDirectory() as empty_dir:
        with pytest.raises(FileNotFoundError) as exc_info:
            skill_profiles.load_manifest(os.path.join(empty_dir, "skills_manifest.json"))
        err_text = str(exc_info.value)
        assert "Skills manifest could not be located" in err_text or "Ensure Synapse Hub" in err_text


def _resolve_npm_bin() -> str:
    """Resolves npm executable cross-platform (preferring npm.cmd on Windows)."""
    npm_bin = (
        shutil.which("npm.cmd") or shutil.which("npm")
        if sys.platform == "win32"
        else shutil.which("npm")
    )
    assert npm_bin, "npm executable not found in PATH"
    return npm_bin


def _resolve_local_cli_bin(client_dir: str) -> str:
    """Resolves locally installed agent-qa wrapper cross-platform (.cmd on Windows)."""
    name = "agent-qa.cmd" if sys.platform == "win32" else "agent-qa"
    return os.path.join(client_dir, "node_modules", ".bin", name)


_CACHED_NPM_TARBALL_DIR = None
_CACHED_NPM_TARBALL_PATH = None


def _pack_npm_tarball(pack_dir: str) -> str:
    """Packs the repository npm tarball once per test worker and copies the .tgz into pack_dir."""
    global _CACHED_NPM_TARBALL_DIR, _CACHED_NPM_TARBALL_PATH
    if _CACHED_NPM_TARBALL_PATH and os.path.isfile(_CACHED_NPM_TARBALL_PATH):
        dest = os.path.join(pack_dir, os.path.basename(_CACHED_NPM_TARBALL_PATH))
        shutil.copy2(_CACHED_NPM_TARBALL_PATH, dest)
        return dest

    import atexit

    npm_bin = _resolve_npm_bin()
    cache_dir = tempfile.mkdtemp(prefix="synapse_npm_tgz_cache_")
    atexit.register(shutil.rmtree, cache_dir, True)
    with FileLock(_NPM_LOCK, timeout=240.0):
        res = subprocess.run(
            [npm_bin, "pack", "--pack-destination", cache_dir],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=180,
        )
    assert res.returncode == 0, f"npm pack failed:\n{res.stderr}\n{res.stdout}"
    tgz_files = glob.glob(os.path.join(cache_dir, "*.tgz"))
    assert len(tgz_files) == 1, f"Expected 1 .tgz tarball, found: {tgz_files}"
    _CACHED_NPM_TARBALL_DIR = cache_dir
    _CACHED_NPM_TARBALL_PATH = tgz_files[0]
    dest = os.path.join(pack_dir, os.path.basename(_CACHED_NPM_TARBALL_PATH))
    shutil.copy2(_CACHED_NPM_TARBALL_PATH, dest)
    return dest


def _install_npm_tarball_locked(tarball: str, client_dir: str) -> None:
    """Installs an offline npm tarball inside client_dir under _NPM_LOCK for Windows xdist stability."""
    npm_bin = _resolve_npm_bin()
    with FileLock(_NPM_LOCK, timeout=240.0):
        inst = subprocess.run(
            [npm_bin, "install", "--offline", "--no-audit", "--no-fund", tarball],
            cwd=client_dir,
            capture_output=True,
            text=True,
            timeout=240,
        )
    assert inst.returncode == 0, f"npm install tarball failed:\n{inst.stderr}\n{inst.stdout}"


def test_npm_tarball_installs_catalog_default_empty_client():
    """The CLI's own dependencies must not select a framework for the client."""
    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as client_dir:
        _install_npm_tarball_locked(_pack_npm_tarball(pack_dir), client_dir)
        cli_bin = _resolve_local_cli_bin(client_dir)
        result = subprocess.run(
            [cli_bin, "setup", client_dir, "--ide", "codex", "--no-git-hook"],
            cwd=client_dir, capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
        manifest = json.loads((Path(REPO_ROOT) / "skills_manifest.json").read_text(encoding="utf-8"))
        core = set(manifest["profiles"]["core"]["skills"])
        assert len(core) == 12
        workflows = {"solo", "review", "super-plan", "debug", "manual", "ship", "teamwork"}
        installed = Path(client_dir) / ".agents" / "skills"
        assert {f.parent.name for f in installed.glob("*/SKILL.md")} == core | workflows


def test_npm_tarball_installs_catalog_and_workflow_skills_clean_client():
    """Positive: Packed npm .tgz ships .agent/skills & .claude/commands and installs all domain and workflow skills."""
    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as client_dir:
        tarball = _pack_npm_tarball(pack_dir)
        with tarfile.open(tarball, "r:gz") as tf:
            names = set(tf.getnames())
            assert "package/commands/synapse-gain.toml" in names
        for wf in ("solo", "review", "super-plan", "debug", "manual", "ship", "teamwork"):
            assert f"package/.agent/skills/{wf}/SKILL.md" in names, f"Missing workflow skill {wf} in tarball"
            assert f"package/.claude/commands/{wf}.md" in names, f"Missing Claude command {wf} in tarball"

        _install_npm_tarball_locked(tarball, client_dir)

        cli_bin = _resolve_local_cli_bin(client_dir)
        setup_res = subprocess.run(
            [cli_bin, "setup", client_dir, "--profile", "full", "--ide", "codex", "--no-git-hook"],
            cwd=client_dir,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert setup_res.returncode == 0, f"agent-qa setup failed:\n{setup_res.stderr}\n{setup_res.stdout}"

        skills_dir = os.path.join(client_dir, ".agents", "skills")
        for wf in ("solo", "review", "super-plan", "debug", "manual", "ship", "teamwork"):
            assert os.path.isfile(os.path.join(skills_dir, wf, "SKILL.md")), f"Workflow {wf} not installed in client"
        with open(os.path.join(REPO_ROOT, "skills_index.json"), "r", encoding="utf-8") as idx_fp:
            catalog_ids = [item["id"] for item in json.load(idx_fp)["skills"]]
        for sid in catalog_ids:
            assert os.path.isfile(os.path.join(skills_dir, sid, "SKILL.md")), f"Catalog skill {sid} missing in client"


def test_npm_tarball_upgrade_preserves_user_owned_skill_bytes():
    """Boundary & Resilience: Repeat setup and upgrade from tarball preserve user-owned skill bytes."""
    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as client_dir:
        tarball = _pack_npm_tarball(pack_dir)
        _install_npm_tarball_locked(tarball, client_dir)
        cli_bin = _resolve_local_cli_bin(client_dir)

        first = subprocess.run(
            [cli_bin, "setup", client_dir, "--ide", "codex", "--no-git-hook"],
            cwd=client_dir,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert first.returncode == 0

        user_skill_dir = os.path.join(client_dir, ".agents", "skills", "user-owned-smoke")
        os.makedirs(user_skill_dir, exist_ok=True)
        user_skill_file = os.path.join(user_skill_dir, "SKILL.md")
        expected_bytes = b"---\nname: user-owned-smoke\n---\n# Custom team workflow bytes v1\n"
        with open(user_skill_file, "wb") as ufp:
            ufp.write(expected_bytes)

        upgrade = subprocess.run(
            [cli_bin, "setup", client_dir, "--ide", "codex", "--no-git-hook"],
            cwd=client_dir,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert upgrade.returncode == 0
        with open(user_skill_file, "rb") as ufp:
            assert ufp.read() == expected_bytes
        for wf in ("solo", "review", "super-plan", "debug", "manual", "ship", "teamwork"):
            assert os.path.isfile(os.path.join(client_dir, ".agents", "skills", wf, "SKILL.md"))


def test_npm_manifest_and_publish_workflow_tarball_contract():
    """Negative & CLI Contract: package.json ships workflow dirs and publish_npm.yml publishes tested tarball."""
    with open(os.path.join(REPO_ROOT, "package.json"), "r", encoding="utf-8") as pkg_fp:
        pkg = json.load(pkg_fp)
    files_list = pkg.get("files", [])
    assert "commands" in files_list
    assert any(p in files_list for p in (".agent", ".agent/skills")), "package.json missing .agent/skills"
    assert any(p in files_list for p in (".claude", ".claude/commands")), "package.json missing .claude/commands"

    with open(os.path.join(WORKFLOW_DIR, "publish_npm.yml"), "r", encoding="utf-8") as wf_fp:
        wf_text = wf_fp.read()
    assert "npm pack" in wf_text, "publish_npm.yml must pack a .tgz tarball before publishing"
    assert ".tgz" in wf_text or "TARBALL_PATH" in wf_text, "publish_npm.yml must verify and publish packed tarball"
    assert "sha256" in wf_text.lower(), "publish_npm.yml must record tested tarball digest"

    # Negative check: stripping one workflow from an unpacked package leaves < 3 workflows installed
    with tempfile.TemporaryDirectory() as pkg_copy, tempfile.TemporaryDirectory() as client_dir:
        shutil.copytree(os.path.join(REPO_ROOT, "skills"), os.path.join(pkg_copy, "skills"))
        shutil.copytree(os.path.join(REPO_ROOT, ".agent"), os.path.join(pkg_copy, ".agent"))
        shutil.rmtree(os.path.join(pkg_copy, ".agent", "skills", "review"))
        sys.path.insert(0, os.path.join(REPO_ROOT, "tools", "core"))
        import setup_project
        orig_hub_root = setup_project.HUB_ROOT
        try:
            setup_project.HUB_ROOT = pkg_copy
            setup_project.install_codex_skills(client_dir)
        finally:
            setup_project.HUB_ROOT = orig_hub_root
        assert not os.path.exists(os.path.join(client_dir, ".agents", "skills", "review", "SKILL.md"))


def test_wheel_packages_workflow_skills_parity():
    """Positive & Boundary: Built Python wheel contains all 7 workflow SKILL.md files."""
    with FileLock(_WHEEL_LOCK, timeout=120.0):
        build_dir = os.path.join(REPO_ROOT, "build")
        if os.path.exists(build_dir):
            shutil.rmtree(build_dir, ignore_errors=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            res = subprocess.run(
                [sys.executable, "-m", "pip", "wheel", "--no-deps", "-w", tmpdir, REPO_ROOT],
                capture_output=True,
                text=True,
                timeout=120,
            )
            assert res.returncode == 0, f"pip wheel failed:\n{res.stderr}\n{res.stdout}"
            wheels = glob.glob(os.path.join(tmpdir, "*.whl"))
            assert len(wheels) == 1
            with zipfile.ZipFile(wheels[0], "r") as zf:
                namelist = zf.namelist()
            for wf in ("solo", "review", "super-plan", "debug", "manual", "ship", "teamwork"):
                assert any(n.endswith(f".agent/skills/{wf}/SKILL.md") for n in namelist), (
                    f"Wheel missing .agent/skills/{wf}/SKILL.md"
                )
                assert any(n.endswith(f".claude/commands/{wf}.md") for n in namelist), (
                    f"Wheel missing .claude/commands/{wf}.md"
                )


def _probe_isolated_registry(import_root: str) -> dict:
    """Loads ModelRegistry in an isolated subprocess rooted at import_root without repo checkout."""
    probe_code = (
        "import json, sys; "
        f"sys.path.insert(0, {import_root!r}); "
        "from tools.core.model_registry import CapabilityTier, ModelRegistry; "
        "reg = ModelRegistry(); "
        "rcpt = reg.get_resolution_receipt(); "
        "models = sorted("
        "[{'id': m.model_id, 'provider': m.provider.value, 'tier': m.capability_tier.value} "
        "for m in reg.specs.values()], key=lambda x: x['id']); "
        "chains = {t.value: list(reg.get_tier_chain(t)) for t in CapabilityTier}; "
        "orch = {k: list(v) if isinstance(v, tuple) else v for k, v in reg.orchestration_policy.items()}; "
        "print(json.dumps({'models': models, 'chains': chains, 'orch': orch, "
        "'used_builtin_fallback': rcpt.used_builtin_fallback}))"
    )
    run_env = os.environ.copy()
    run_env["PYTHONIOENCODING"] = "utf-8"
    run_env.pop("PYTHONPATH", None)
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        cwd=import_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=run_env,
        timeout=30,
    )
    assert proc.returncode == 0, f"Isolated ModelRegistry probe failed:\n{proc.stderr}\n{proc.stdout}"
    return json.loads(proc.stdout)


def test_clean_install_model_registry_parity_across_source_npm_and_wheel():
    """Positive & Parity: Source, npm .tgz, wheel .whl, and MANIFEST.in deliver identical 18-model registry."""
    source_probe = _probe_isolated_registry(REPO_ROOT)
    assert len(source_probe["models"]) == 18
    assert source_probe["used_builtin_fallback"] is False
    assert len({m["provider"] for m in source_probe["models"]}) == 5

    # Verify MANIFEST.in ships both root manifests in Python source distributions
    with open(os.path.join(REPO_ROOT, "MANIFEST.in"), "r", encoding="utf-8") as mfh:
        manifest_in = mfh.read()
    assert "include models_manifest.json" in manifest_in
    assert "include synapse.config.json" in manifest_in

    # Verify npm tarball ships models_manifest.json + synapse.config.json and matches source 1:1
    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as npm_extract:
        tarball = _pack_npm_tarball(pack_dir)
        with tarfile.open(tarball, "r:gz") as tf:
            names = set(tf.getnames())
            assert "package/models_manifest.json" in names
            assert "package/synapse.config.json" in names
            tf.extractall(npm_extract, filter="data")
        npm_probe = _probe_isolated_registry(os.path.join(npm_extract, "package"))
        assert npm_probe == source_probe

    # Verify built Python wheel ships models_manifest.json + synapse.config.json and matches source 1:1
    with FileLock(_WHEEL_LOCK, timeout=120.0):
        build_dir = os.path.join(REPO_ROOT, "build")
        if os.path.exists(build_dir):
            shutil.rmtree(build_dir, ignore_errors=True)
        with tempfile.TemporaryDirectory() as whl_dir, tempfile.TemporaryDirectory() as whl_extract:
            res = subprocess.run(
                [sys.executable, "-m", "pip", "wheel", "--no-deps", "-w", whl_dir, REPO_ROOT],
                capture_output=True,
                text=True,
                timeout=120,
            )
            assert res.returncode == 0, f"pip wheel failed:\n{res.stderr}\n{res.stdout}"
            wheel_path = glob.glob(os.path.join(whl_dir, "*.whl"))[0]
            with zipfile.ZipFile(wheel_path, "r") as zf:
                w_names = set(zf.namelist())
                assert any(n.endswith("models_manifest.json") for n in w_names)
                assert any(n.endswith("synapse.config.json") for n in w_names)
                zf.extractall(whl_extract)
            whl_probe = _probe_isolated_registry(whl_extract)
            assert whl_probe == source_probe


def test_publish_workflow_coverage_floor_parity_and_missing_manifest_negative(tmp_path):
    """Negative & Boundary: Rejects workflow --cov-fail-under below pyproject.toml floor and detects omitted manifest."""
    from tools.core.model_registry import resolve_packaged_resource_path

    with open(os.path.join(REPO_ROOT, "pyproject.toml"), "r", encoding="utf-8") as pfh:
        pyproject_text = pfh.read()
    m_floor = re.search(r"(?ms)^\[tool\.coverage\.report\].*?^fail_under\s*=\s*(\d+)", pyproject_text)
    assert m_floor is not None, "pyproject.toml missing [tool.coverage.report] fail_under"
    canonical_floor = int(m_floor.group(1))
    assert canonical_floor >= 70

    for wf in glob.glob(os.path.join(WORKFLOW_DIR, "*.yml")):
        with open(wf, "r", encoding="utf-8") as wfh:
            wf_text = wfh.read()
        for match in re.finditer(r"--cov-fail-under(?:=|\s+)(\d+)", wf_text):
            wf_floor = int(match.group(1))
            assert wf_floor >= canonical_floor, (
                f"{os.path.basename(wf)} lowers coverage floor to {wf_floor} (< pyproject.toml {canonical_floor})"
            )

    # Boundary & Negative checks on resolve_packaged_resource_path and missing manifest fallback
    assert resolve_packaged_resource_path("") is None
    assert resolve_packaged_resource_path("   ") is None
    assert resolve_packaged_resource_path("models_manifest.json", explicit_path=str(tmp_path / "missing.json")) is None
    custom_file = tmp_path / "custom_manifest.json"
    custom_file.write_text('{"models": []}', encoding="utf-8")
    assert resolve_packaged_resource_path("models_manifest.json", explicit_path=str(custom_file)) == str(custom_file)

    # Strip models_manifest.json in an isolated extracted package copy -> triggers builtin fallback (< 18 models)
    iso_pkg = tmp_path / "stripped_pkg"
    shutil.copytree(os.path.join(REPO_ROOT, "tools"), iso_pkg / "tools")
    stripped_probe = _probe_isolated_registry(str(iso_pkg))
    assert stripped_probe["used_builtin_fallback"] is True
    assert len(stripped_probe["models"]) < 18


def test_wheel_from_plan_resolves_client_git_root_from_subdir_worktree_and_rejects_outside_repo(tmp_path):
    """M2 Red/Green: Installed wheel resolves client git root (root, subdir, linked worktree) without mutating wheel dir."""
    import hashlib

    def _tree_checksums(root_dir: str) -> dict:
        sums = {}
        for dirpath, _, filenames in os.walk(root_dir):
            if "__pycache__" in dirpath:
                continue
            for fn in sorted(filenames):
                if fn.endswith((".pyc", ".pyo")):
                    continue
                fp = os.path.join(dirpath, fn)
                h = hashlib.sha256()
                with open(fp, "rb") as fh:
                    h.update(fh.read())
                sums[os.path.relpath(fp, root_dir)] = h.hexdigest()
        return sums

    with FileLock(_WHEEL_LOCK, timeout=120.0):
        build_dir = os.path.join(REPO_ROOT, "build")
        if os.path.exists(build_dir):
            shutil.rmtree(build_dir, ignore_errors=True)
        wheel_dir = str(tmp_path / "wheels")
        site_dir = str(tmp_path / "site_packages")
        os.makedirs(wheel_dir, exist_ok=True)
        os.makedirs(site_dir, exist_ok=True)
        res = subprocess.run(
            [sys.executable, "-m", "pip", "wheel", "--no-deps", "-w", wheel_dir, REPO_ROOT],
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert res.returncode == 0, f"pip wheel failed:\n{res.stderr}\n{res.stdout}"
        wheel_path = glob.glob(os.path.join(wheel_dir, "*.whl"))[0]
        with zipfile.ZipFile(wheel_path, "r") as zf:
            zf.extractall(site_dir)

    before_pkg_sums = _tree_checksums(site_dir)

    # Create external client git repo with subdirectory and linked worktree
    client_repo = str(tmp_path / "external_client")
    os.makedirs(os.path.join(client_repo, "src"), exist_ok=True)
    os.makedirs(os.path.join(client_repo, "tests"), exist_ok=True)
    subprocess.run(["git", "init"], cwd=client_repo, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "ClientDev"], cwd=client_repo, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "dev@client.local"], cwd=client_repo, capture_output=True, check=True)
    with open(os.path.join(client_repo, "src", "calc.py"), "w", encoding="utf-8") as fh:
        fh.write("def inc(v: int) -> int:\n    return v + 1\n")
    with open(os.path.join(client_repo, "tests", "test_calc.py"), "w", encoding="utf-8") as fh:
        fh.write(
            "from src.calc import inc\n"
            "def test_pos(): assert inc(1) == 2\n"
            "def test_neg(): assert inc(-2) == -1\n"
            "def test_bnd(): assert inc(0) == 1\n"
            "def test_res(): assert inc(10) == 11\n"
        )
    plan_rel = ".synapse/plans/client-m2.md"
    os.makedirs(os.path.join(client_repo, ".synapse", "plans"), exist_ok=True)
    with open(os.path.join(client_repo, plan_rel), "w", encoding="utf-8") as fh:
        fh.write(
            "# Fast-Track Micro-Plan: Client Inc\n\n"
            "## 1. Affected Files & Blast Radius\n"
            "| Action | File | Scope |\n|---|---|---|\n"
            "| `[MODIFY]` | `src/calc.py` (AST: inc) | Increment |\n\n"
            "## 2. Data Flow & Interface Signatures\n"
            "```python\ndef inc(v: int) -> int:\n    ...\n```\n\n"
            "## 3. Atomic Milestones\n"
            "### Milestone 1: Inc\n"
            "- **Node ID:** `M1` | **depends_on:** `[]`\n"
            "- **Compute Tier:** `[Model: Reasoning | Thinking: High]`\n"
            "- **Write Set:** `['src/calc.py', 'tests/test_calc.py']`\n"
            "- **Rollback Hook:** `git diff -- src/calc.py tests/test_calc.py`\n"
            f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_calc.py -q`\n\n"
            "## 4. Verification Matrix\n"
            f"`{sys.executable} -m pytest tests/test_calc.py -q`\n"
        )
    subprocess.run(["git", "add", "."], cwd=client_repo, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=client_repo, capture_output=True, check=True)

    run_env = os.environ.copy()
    run_env["PYTHONIOENCODING"] = "utf-8"
    run_env.pop("PYTHONPATH", None)

    def _invoke_wheel_cli(cli_args: list, cwd_dir: str) -> subprocess.CompletedProcess:
        runner = (
            "import sys; "
            f"sys.path.insert(0, {site_dir!r}); "
            "from tools.core.cli import main; "
            f"sys.argv = ['agent-qa'] + {cli_args!r}; "
            "sys.exit(main())"
        )
        return subprocess.run(
            [sys.executable, "-c", runner],
            cwd=cwd_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=run_env,
            timeout=60,
        )

    # 1. Invoke from client subdirectory using client-root-relative plan path
    subdir = os.path.join(client_repo, "src")
    proc_sub = _invoke_wheel_cli(
        ["solo", "--from-plan", plan_rel, "--allow-replay", "--no-sandbox", "--json"],
        cwd_dir=subdir,
    )
    assert proc_sub.returncode == 0, f"Wheel --from-plan from subdir failed:\n{proc_sub.stdout}\n{proc_sub.stderr}"
    sub_payload = json.loads(proc_sub.stdout)
    assert sub_payload["plan_execution"]["passed"] is True
    assert os.path.realpath(sub_payload["plan_execution"]["decision_log_path"]).startswith(os.path.realpath(client_repo))
    assert os.path.isfile(os.path.join(client_repo, "decisions.tsv"))
    assert os.path.isfile(os.path.join(client_repo, "reports", "code_review_receipt.json"))

    # 2. Invoke from a linked git worktree of client_repo
    wt_dir = str(tmp_path / "client_linked_wt")
    subprocess.run(["git", "worktree", "add", "-b", "wt-m2", wt_dir], cwd=client_repo, capture_output=True, check=True)
    proc_wt = _invoke_wheel_cli(
        ["solo", "--from-plan", plan_rel, "--allow-replay", "--no-sandbox", "--json"],
        cwd_dir=os.path.join(wt_dir, "src"),
    )
    assert proc_wt.returncode == 0, f"Wheel --from-plan from linked worktree failed:\n{proc_wt.stdout}\n{proc_wt.stderr}"
    wt_payload = json.loads(proc_wt.stdout)
    assert os.path.realpath(wt_payload["plan_execution"]["decision_log_path"]).startswith(os.path.realpath(wt_dir))

    # 3. Invoke outside any git repo with ambiguous relative plan -> structured error, exit 1
    outside_dir = str(tmp_path / "outside_non_repo")
    os.makedirs(outside_dir, exist_ok=True)
    proc_out = _invoke_wheel_cli(
        ["solo", "--from-plan", "ambiguous.md", "--json"],
        cwd_dir=outside_dir,
    )
    assert proc_out.returncode != 0
    out_payload = json.loads(proc_out.stdout)
    assert out_payload["plan_execution"]["passed"] is False
    assert out_payload["plan_execution"].get("error")

    # 4. Wheel package directory checksums must remain completely untouched
    assert _tree_checksums(site_dir) == before_pkg_sums


def _build_wheel_locked(wheel_dir: str, no_build_isolation: bool = False) -> str:
    """Builds a wheel under _WHEEL_LOCK so parallel xdist workers do not collide on REPO_ROOT/build."""
    cmd = [sys.executable, "-m", "pip", "wheel", "--no-deps"]
    if no_build_isolation:
        cmd.append("--no-build-isolation")
    cmd.extend(["-w", wheel_dir, REPO_ROOT])
    with FileLock(_WHEEL_LOCK, timeout=120.0):
        build_dir = os.path.join(REPO_ROOT, "build")
        if os.path.exists(build_dir):
            shutil.rmtree(build_dir, ignore_errors=True)
        whl_proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        assert whl_proc.returncode == 0, f"pip wheel failed:\n{whl_proc.stderr}\n{whl_proc.stdout}"
        wheels = glob.glob(os.path.join(wheel_dir, "*.whl"))
        assert len(wheels) == 1, f"Expected 1 wheel, found: {wheels}"
        return wheels[0]


def test_m17_npm_tarball_and_python_wheel_ship_all_ide_workflow_bridges_parity(tmp_path: Path):
    """M17: Both npm tarball and Python wheel ship byte-identical 7 .agent/skills, 7 .claude/commands, and 7 .windsurf/workflows."""
    import hashlib

    workflows = ("solo", "review", "super-plan", "debug", "manual", "ship", "teamwork")
    pack_dir = str(tmp_path / "npm_pack")
    wheel_dir = str(tmp_path / "wheel_build")
    os.makedirs(pack_dir, exist_ok=True)
    os.makedirs(wheel_dir, exist_ok=True)

    # Build npm tarball and Python wheel offline
    tarball = _pack_npm_tarball(pack_dir)
    wheel_path = _build_wheel_locked(wheel_dir, no_build_isolation=True)

    expected_assets = (
        [f".agent/skills/{wf}/SKILL.md" for wf in workflows]
        + [f".claude/commands/{wf}.md" for wf in workflows]
        + [f".windsurf/workflows/{wf}.md" for wf in workflows]
        + ["tools/orchestration/workflow_cli.py", "tools/TOOL_CATALOG.json"]
    )
    source_hashes = {
        rel: hashlib.sha256(open(os.path.join(REPO_ROOT, rel), "rb").read()).hexdigest()
        for rel in expected_assets
    }

    with tarfile.open(tarball, "r:gz") as tf:
        tar_members = {m.name: tf.extractfile(m).read() for m in tf.getmembers() if m.isfile()}
    assert "package/bin/agent-qa.js" in tar_members
    for rel, exp_sha in source_hashes.items():
        arc_key = f"package/{rel}"
        assert arc_key in tar_members, f"Missing '{arc_key}' in npm tarball"
        assert hashlib.sha256(tar_members[arc_key]).hexdigest() == exp_sha, f"Byte mismatch in tarball for {rel}"

    with zipfile.ZipFile(wheel_path, "r") as zf:
        whl_names = set(zf.namelist())
        ep_files = [n for n in whl_names if n.endswith(".dist-info/entry_points.txt")]
        assert ep_files, "Missing entry_points.txt in wheel"
        ep_text = zf.read(ep_files[0]).decode("utf-8", errors="replace")
        for cli_name in ("agent-qa", "synapse", "synapse-hub", "agent-skills"):
            assert cli_name in ep_text, f"Missing CLI entrypoint {cli_name} in wheel"
        for rel, exp_sha in source_hashes.items():
            assert rel in whl_names, f"Missing '{rel}' in Python wheel"
            assert hashlib.sha256(zf.read(rel)).hexdigest() == exp_sha, f"Byte mismatch in wheel for {rel}"


def test_m18_wheel_and_tarball_clean_client_setup_upgrade_and_seven_cli_smoke(tmp_path: Path):
    """M18: Both wheel and tarball deploy full workflows idempotently preserving user skills, and all 7 CLI workflows smoke-pass in client root."""
    workflows = ("super-plan", "solo", "review", "debug", "manual", "ship", "teamwork")

    wheel_dir = str(tmp_path / "wheel_pkg")
    site_dir = str(tmp_path / "wheel_site")
    pack_dir = str(tmp_path / "tar_pkg")
    npm_client = str(tmp_path / "npm_client")
    whl_client = str(tmp_path / "whl_client")
    for d in (wheel_dir, site_dir, pack_dir, npm_client, whl_client):
        os.makedirs(d, exist_ok=True)

    # Build wheel + tarball offline
    wheel_path = _build_wheel_locked(wheel_dir, no_build_isolation=True)
    with zipfile.ZipFile(wheel_path, "r") as zf:
        zf.extractall(site_dir)

    tarball = _pack_npm_tarball(pack_dir)
    _install_npm_tarball_locked(tarball, npm_client)

    # Init clean client git repo for wheel CLI
    for repo in (whl_client, npm_client):
        os.makedirs(os.path.join(repo, "src"), exist_ok=True)
        os.makedirs(os.path.join(repo, "tests"), exist_ok=True)
        if repo == whl_client:
            with open(os.path.join(repo, "src", "app.py"), "w", encoding="utf-8") as fh:
                fh.write("def ok() -> int:\n    return 1\n")
            with open(os.path.join(repo, "tests", "test_app.py"), "w", encoding="utf-8") as fh:
                fh.write("from src.app import ok\ndef test_p(): assert ok() == 1\ndef test_n(): assert ok() != 0\ndef test_b(): assert isinstance(ok(), int)\n")
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "c@example.com"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.name", "Client"], cwd=repo, check=True)

    plan_rel = ".synapse/plans/m18-client.md"
    os.makedirs(os.path.join(whl_client, ".synapse", "plans"), exist_ok=True)
    with open(os.path.join(whl_client, plan_rel), "w", encoding="utf-8") as fh:
        fh.write(
            "# Micro-Plan: Client App\n\n"
            "## 1. Affected Files & Blast Radius\n"
            "| Action | File | Scope |\n|---|---|---|\n"
            "| `[MODIFY]` | `src/app.py` (AST: ok) | App helper |\n\n"
            "## 2. Data Flow & Interface Signatures\n```python\ndef ok() -> int:\n    ...\n```\n\n"
            "## 3. Atomic Milestones\n### Milestone 1: Ok\n"
            "- **Node ID:** `M1` | **depends_on:** `[]`\n"
            "- **Compute Tier:** `[Model: Reasoning | Thinking: High]`\n"
            "- **Write Set:** `['src/app.py', 'tests/test_app.py']`\n"
            "- **Rollback Hook:** `git diff -- src/app.py tests/test_app.py`\n"
            f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_app.py -q`\n\n"
            "## 4. Verification Matrix\n"
            f"`{sys.executable} -m pytest tests/test_app.py -q`\n"
        )
    subprocess.run(["git", "add", "src", "tests", ".synapse"], cwd=whl_client, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=whl_client, check=True)

    env_whl = os.environ.copy()
    env_whl["PYTHONIOENCODING"] = "utf-8"
    env_whl.pop("PYTHONPATH", None)

    def _run_whl(cli_args: list) -> subprocess.CompletedProcess:
        runner = (
            "import sys; "
            f"sys.path.insert(0, {site_dir!r}); "
            "from tools.core.cli import main; "
            f"sys.argv = ['agent-qa'] + {cli_args!r}; "
            "sys.exit(main())"
        )
        return subprocess.run(
            [sys.executable, "-c", runner],
            cwd=whl_client,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env_whl,
            timeout=60,
        )

    # 1. Clean setup via wheel & npm tarball deploys all 7 Claude + Windsurf + Codex workflows
    res_whl_setup = _run_whl(["setup", whl_client, "--ide", "all", "--no-git-hook"])
    assert res_whl_setup.returncode == 0, res_whl_setup.stdout + res_whl_setup.stderr

    npm_bin_cli = _resolve_local_cli_bin(npm_client)
    res_npm_setup = subprocess.run(
        [npm_bin_cli, "setup", npm_client, "--ide", "all", "--no-git-hook"],
        cwd=npm_client,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert res_npm_setup.returncode == 0, res_npm_setup.stdout + res_npm_setup.stderr

    for repo in (whl_client, npm_client):
        for wf in workflows:
            assert os.path.isfile(os.path.join(repo, ".agents", "skills", wf, "SKILL.md")), (repo, wf)
            assert os.path.isfile(os.path.join(repo, ".claude", "commands", f"{wf}.md")), (repo, wf)
            assert os.path.isfile(os.path.join(repo, ".windsurf", "workflows", f"{wf}.md")), (repo, wf)

    # 2. Custom user files survive 2nd idempotent setup on wheel client
    custom_skill = os.path.join(whl_client, ".agents", "skills", "custom-user-skill", "SKILL.md")
    custom_wf = os.path.join(whl_client, ".windsurf", "workflows", "custom-user-wf.md")
    os.makedirs(os.path.dirname(custom_skill), exist_ok=True)
    with open(custom_skill, "w", encoding="utf-8") as fh:
        fh.write("---\nname: custom-user-skill\n---\n# User skill bytes\n")
    with open(custom_wf, "w", encoding="utf-8") as fh:
        fh.write("# User workflow bytes\n")

    res_whl_setup2 = _run_whl(["setup", whl_client, "--ide", "all", "--no-git-hook"])
    assert res_whl_setup2.returncode == 0, res_whl_setup2.stdout + res_whl_setup2.stderr
    assert open(custom_skill, "r", encoding="utf-8").read() == "---\nname: custom-user-skill\n---\n# User skill bytes\n"
    assert open(custom_wf, "r", encoding="utf-8").read() == "# User workflow bytes\n"

    # 3. Smoke --help passes for all 7 workflow CLI commands inside client root
    for wf in workflows:
        h_whl = _run_whl([wf, "--help"])
        assert h_whl.returncode == 0, (wf, h_whl.stderr)
        h_npm = subprocess.run([npm_bin_cli, wf, "--help"], cwd=npm_client, capture_output=True, text=True, timeout=30)
        assert h_npm.returncode == 0, (wf, h_npm.stderr)

    # 4. Client-root functional probes: /manual missing input, /ship bad receipt, /solo --from-plan, /teamwork overlap
    r_man = _run_whl(["manual", "--mode", "full", "--json"])
    assert r_man.returncode != 0

    bad_receipt = os.path.join(whl_client, "reports", "code_review_receipt.json")
    os.makedirs(os.path.dirname(bad_receipt), exist_ok=True)
    with open(bad_receipt, "w", encoding="utf-8") as fh:
        json.dump({"verdict": "APPROVED", "passed": True, "receipt_hmac": "bad"}, fh)
    r_ship = _run_whl(["ship", "--repo-root", whl_client, "--review-receipt", bad_receipt, "--json"])
    assert r_ship.returncode != 0

    r_solo_prep_commit = subprocess.run(["git", "add", "."], cwd=whl_client, check=True)
    _ = r_solo_prep_commit
    subprocess.run(["git", "commit", "-q", "-m", "commit onboarded bridges"], cwd=whl_client, check=True)

    r_solo = _run_whl(["solo", "--from-plan", plan_rel, "--allow-replay", "--no-sandbox", "--json"])
    assert r_solo.returncode == 0, r_solo.stdout + r_solo.stderr
    assert json.loads(r_solo.stdout)["plan_execution"]["passed"] is True

    overlap_file = os.path.join(whl_client, "overlap.json")
    with open(overlap_file, "w", encoding="utf-8") as fh:
        json.dump([{"milestone_id": "M1", "write_set": ["src/app.py"]}, {"milestone_id": "M2", "write_set": ["./src/app.py"]}], fh)
    r_tw = _run_whl(["teamwork", "--repo-root", whl_client, "--shards-json", overlap_file, "--json"])
    assert r_tw.returncode != 0


def _seed_isolated_client_repo(client_dir: Path, home_dir: Path) -> None:
    """Initializes a minimal client git repo for packaging setup smoke tests."""
    client_dir.mkdir(parents=True, exist_ok=True)
    home_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=str(client_dir), check=True)
    subprocess.run(["git", "config", "user.email", "test@synapse.local"], cwd=str(client_dir), check=True)
    subprocess.run(["git", "config", "user.name", "Synapse Tester"], cwd=str(client_dir), check=True)
    (client_dir / "package.json").write_text('{"name": "client-pkg", "version": "1.0.0"}\n', encoding="utf-8")
    subprocess.run(["git", "add", "package.json"], cwd=str(client_dir), check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(client_dir), check=True)


def _run_wheel_cli(site_dir: Path, cwd: Path, home_dir: Path, cli_args: list, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["HOME"] = str(home_dir)
    env["USERPROFILE"] = str(home_dir)
    env.pop("PYTHONPATH", None)
    if extra_env:
        env.update(extra_env)
    runner = (
        "import sys; "
        f"sys.path.insert(0, {str(site_dir)!r}); "
        "from tools.core.cli import main; "
        f"sys.argv = ['agent-qa'] + {cli_args!r}; "
        "sys.exit(main())"
    )
    return subprocess.run(
        [sys.executable, "-c", runner],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=60,
    )


@pytest.fixture(scope="module")
def _m7_shared_archives(tmp_path_factory):
    """Builds wheel & npm tarball once per module for M7 packaging parity checks."""
    base = tmp_path_factory.mktemp("m7_archives")
    whl_build = base / "whl_build"
    npm_build = base / "npm_build"
    whl_build.mkdir(parents=True, exist_ok=True)
    npm_build.mkdir(parents=True, exist_ok=True)
    wheel_path = _build_wheel_locked(str(whl_build), no_build_isolation=True)
    tarball = _pack_npm_tarball(str(npm_build))
    return wheel_path, tarball


def test_m7_packaging_release_notification_positive(tmp_path: Path, _m7_shared_archives):
    """M7 Positive: Built wheel & npm tarball include root plugin assets and wire --global --session-hooks."""
    wheel_path, tarball = _m7_shared_archives

    with zipfile.ZipFile(wheel_path, "r") as zf:
        whl_names = set(zf.namelist())
    for required in (
        "plugin.json",
        "LICENSE",
        "NOTICE",
        "README.md",
        "agents_manifest.json",
        "ai-agents/hooks/hooks.json",
        "ai-agents/hooks/session_start.py",
    ):
        assert required in whl_names, f"Missing '{required}' in built Python wheel"
    assert any(name.startswith("commands/") for name in whl_names), "Missing commands/ in built Python wheel"

    site_dir = tmp_path / "wheel_site"
    site_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(wheel_path, "r") as zf:
        zf.extractall(site_dir)

    whl_client = tmp_path / "whl_client"
    whl_home = tmp_path / "whl_home"
    _seed_isolated_client_repo(whl_client, whl_home)

    res_whl = _run_wheel_cli(
        site_dir,
        whl_client,
        whl_home,
        ["setup", str(whl_client), "--ide", "all", "--global", "--session-hooks", "--no-git-hook"],
    )
    assert res_whl.returncode == 0, res_whl.stdout + res_whl.stderr

    whl_plugin = whl_home / ".gemini" / "config" / "plugins" / "synapse-hub"
    assert (whl_plugin / "plugin.json").is_file()
    whl_owner = json.loads((whl_plugin / ".synapse-owner.json").read_text(encoding="utf-8"))
    expected_ver = json.loads((site_dir / "plugin.json").read_text(encoding="utf-8"))["version"]
    assert os.path.realpath(whl_owner["owner"]) == os.path.realpath(site_dir)
    assert whl_owner["version"] == expected_ver

    whl_hooks = json.loads((whl_plugin / "hooks.json").read_text(encoding="utf-8"))
    whl_entries = whl_hooks.get("synapse-auto-updater", {}).get("SessionStart", [])
    assert whl_entries and "session_start.py" in whl_entries[0]["command"]
    assert str(site_dir.resolve()) in os.path.realpath(whl_entries[0]["command"]) or os.path.realpath(site_dir) in whl_entries[0]["command"]
    assert (whl_client / ".claude" / "settings.local.json").is_file()

    # npm tarball setup --global --session-hooks from unrelated client CWD
    npm_client = tmp_path / "npm_client"
    npm_home = tmp_path / "npm_home"
    _seed_isolated_client_repo(npm_client, npm_home)
    _install_npm_tarball_locked(tarball, str(npm_client))
    npm_env = dict(os.environ)
    npm_env["HOME"] = str(npm_home)
    npm_env["USERPROFILE"] = str(npm_home)
    res_npm = subprocess.run(
        [_resolve_local_cli_bin(str(npm_client)), "setup", str(npm_client), "--ide", "all", "--global", "--session-hooks", "--no-git-hook"],
        cwd=str(npm_client),
        capture_output=True,
        text=True,
        env=npm_env,
        timeout=60,
    )
    assert res_npm.returncode == 0, res_npm.stdout + res_npm.stderr
    npm_plugin = npm_home / ".gemini" / "config" / "plugins" / "synapse-hub"
    npm_owner = json.loads((npm_plugin / ".synapse-owner.json").read_text(encoding="utf-8"))
    npm_pkg_root = npm_client / "node_modules" / "@teevee98" / "synapse-hub"
    assert os.path.realpath(npm_owner["owner"]) == os.path.realpath(npm_pkg_root)


def test_m7_packaging_release_notification_negative(tmp_path: Path, _m7_shared_archives):
    """M7 Negative: Global plugin install refuses to overwrite an existing different owner."""
    wheel_path, _tarball = _m7_shared_archives
    site_dir = tmp_path / "wheel_site_neg"
    site_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(wheel_path, "r") as zf:
        zf.extractall(site_dir)

    client_dir = tmp_path / "client_neg"
    home_dir = tmp_path / "home_neg"
    _seed_isolated_client_repo(client_dir, home_dir)

    plugin_dir = home_dir / ".gemini" / "config" / "plugins" / "synapse-hub"
    plugin_dir.mkdir(parents=True, exist_ok=True)
    foreign_owner = str((tmp_path / "other_hub").resolve())
    (plugin_dir / ".synapse-owner.json").write_text(
        json.dumps({"owner": foreign_owner, "version": "5.0.0", "baselines": {}}),
        encoding="utf-8",
    )

    res = _run_wheel_cli(
        site_dir,
        client_dir,
        home_dir,
        ["setup", str(client_dir), "--ide", "all", "--global", "--no-git-hook"],
    )
    assert res.returncode != 0
    preserved = json.loads((plugin_dir / ".synapse-owner.json").read_text(encoding="utf-8"))
    assert preserved["owner"] == foreign_owner


def test_m7_packaging_release_notification_boundary(tmp_path: Path, _m7_shared_archives):
    """M7 Boundary: Offline update --check --json works from extracted wheel without .git checkout."""
    wheel_path, _tarball = _m7_shared_archives
    site_dir = tmp_path / "wheel_site_bnd"
    site_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(wheel_path, "r") as zf:
        zf.extractall(site_dir)

    unrelated_cwd = tmp_path / "plain_dir"
    home_dir = tmp_path / "home_bnd"
    unrelated_cwd.mkdir(parents=True, exist_ok=True)
    home_dir.mkdir(parents=True, exist_ok=True)

    res = _run_wheel_cli(
        site_dir,
        unrelated_cwd,
        home_dir,
        ["update", "--check", "--json"],
        extra_env={"AGENT_QA_OFFLINE": "1"},
    )
    assert res.returncode == 2, res.stdout + res.stderr
    payload = json.loads(res.stdout)
    assert payload["local_version"] == json.loads((site_dir / "skills_manifest.json").read_text(encoding="utf-8"))["version"]
    assert payload["state"] == "offline"


def test_m7_packaging_release_notification_cli_resilience(tmp_path: Path, _m7_shared_archives):
    """M7 Resilience: Registered SessionStart hook command from wheel executes cleanly from unrelated CWD."""
    import hashlib
    import shlex
    import time

    wheel_path, _tarball = _m7_shared_archives
    site_dir = tmp_path / "wheel_site_res"
    site_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(wheel_path, "r") as zf:
        zf.extractall(site_dir)

    client_dir = tmp_path / "client_res"
    home_dir = tmp_path / "home_res"
    _seed_isolated_client_repo(client_dir, home_dir)

    setup_res = _run_wheel_cli(
        site_dir,
        client_dir,
        home_dir,
        ["setup", str(client_dir), "--ide", "all", "--global", "--session-hooks", "--no-git-hook"],
    )
    assert setup_res.returncode == 0, setup_res.stdout + setup_res.stderr

    hooks_file = home_dir / ".gemini" / "config" / "plugins" / "synapse-hub" / "hooks.json"
    command = json.loads(hooks_file.read_text(encoding="utf-8"))["synapse-auto-updater"]["SessionStart"][0]["command"]
    argv = shlex.split(command, posix=(os.name != "nt"))

    owner_key = os.path.normcase(os.path.realpath(site_dir))
    digest = hashlib.sha256(owner_key.encode("utf-8")).hexdigest()[:24]
    mem_dir = home_dir / ".agent_memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    now = time.time()
    (mem_dir / f"update_cache.{digest}.json").write_text(
        json.dumps(
            {
                "last_attempt": now,
                "last_check_timestamp": now,
                "latest_remote_version": "9.9.9",
                "source": "pypi",
                "observation_ok": True,
                "git_relation": "unknown",
                "git_target": None,
            }
        ),
        encoding="utf-8",
    )

    hook_env = dict(os.environ)
    hook_env["HOME"] = str(home_dir)
    hook_env["USERPROFILE"] = str(home_dir)
    for env_key in ("AGENT_QA_OFFLINE", "SYNAPSE_OFFLINE", "GITHUB_ACTIONS", "CI"):
        hook_env.pop(env_key, None)
    hook_res = subprocess.run(
        argv,
        cwd=str(client_dir),
        input=json.dumps({"cwd": str(client_dir)}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=hook_env,
        timeout=30,
    )
    assert hook_res.returncode == 0, hook_res.stdout + hook_res.stderr
    hook_payload = json.loads(hook_res.stdout)
    assert "9.9.9" in json.dumps(hook_payload)


def test_consumer_hook_manifest_uses_installed_cli():
    manifest = (Path(REPO_ROOT) / ".pre-commit-hooks.yaml").read_text(encoding="utf-8")
    verify, lint = manifest.split("- id: synapse-lint")
    assert "entry: synapse-hub verify . --mode target" in verify
    assert "entry: synapse-hub lint ." in lint
    assert "language: python" in verify and "language: python" in lint
    assert "pass_filenames: false" in verify and "pass_filenames: false" in lint
    types = re.search(r"types_or: \[([^\]]+)\]", lint)
    assert types and {"python", "javascript", "ts", "groovy", "java"} <= set(types[1].split(", "))


def test_npm_tarball_footprint_budget_zero_vendored_leaks_and_clean_scaffold():
    """Positive & Resilience: Packed npm tarball enforces P2 10/10 size/hygiene budget, clean `new`, and graceful extras fallback."""
    with open(os.path.join(WORKFLOW_DIR, "publish_npm.yml"), "r", encoding="utf-8") as wf_fp:
        wf_text = wf_fp.read()
    assert "npm_package_budget_sentinel.py --check --profile p2" in wf_text
    assert "agent-qa new SmokeApp --template playwright" in wf_text

    bench_wf = os.path.join(WORKFLOW_DIR, "npm_footprint_benchmark.yml")
    assert os.path.isfile(bench_wf), "Missing CI latency benchmark workflow npm_footprint_benchmark.yml"
    bench_text = Path(bench_wf).read_text(encoding="utf-8")
    assert "npm_package_budget_sentinel.py --check --profile p2" in bench_text
    assert "scripts/benchmark_npx_latency.py" in bench_text

    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as client_dir, tempfile.TemporaryDirectory() as scaffold_dir:
        tarball = _pack_npm_tarball(pack_dir)
        tarball_size = os.path.getsize(tarball)
        assert tarball_size <= 3_500_000, f"Packed npm tarball exceeded 3.5 MB P2 ceiling: {tarball_size}"

        with tarfile.open(tarball, "r:gz") as tf:
            members = [m for m in tf.getmembers() if m.isfile()]
            names = [m.name for m in members]
            unpacked_size = sum(m.size for m in members)
        assert unpacked_size <= 12_000_000, f"Unpacked npm tarball exceeded 12.0 MB P2 ceiling: {unpacked_size}"
        assert len(names) <= 800, f"Packed npm tarball exceeded 800-file P2 ceiling: {len(names)}"
        profile = json.loads((Path(REPO_ROOT) / "tools/TOOL_CORE_PROFILE.json").read_text(encoding="utf-8"))
        required = {"package/" + cmd.removeprefix("python ") for cmd in profile["categories"]["cli"]}
        required.add("package/tools/contrib/md_to_xlsx.py")
        assert required <= set(names), sorted(required - set(names))
        for skill in CATALOG_SKILLS:
            prefix = f"package/{Path(skill['path']).parent.as_posix()}/examples/"
            assert any(name.startswith(prefix) for name in names), f"No packaged examples for {skill['id']}"
        for forbidden in ("node_modules/", "playwright-report/", "test-results/", "/docs/", "/examples/practices/", "TOOLS_RUNBOOK.md", ".DS_Store", "tools/catalogs/", "tools/hub/"):
            leaks = [n for n in names if forbidden in n]
            assert not leaks, f"Forbidden artifact '{forbidden}' leaked into npm tarball: {leaks[:5]}"

        _install_npm_tarball_locked(tarball, client_dir)
        agent_qa_bin = _resolve_local_cli_bin(client_dir)
        res = subprocess.run(
            [agent_qa_bin, "new", "SmokeApp", "--template", "playwright", "--dir", scaffold_dir],
            cwd=scaffold_dir,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert res.returncode == 0, f"Offline installed agent-qa new failed:\n{res.stdout}\n{res.stderr}"
        smoke_proj = Path(scaffold_dir) / "SmokeApp"
        assert (smoke_proj / "synapse.config.json").is_file()
        assert (smoke_proj / "playwright.config.ts").is_file()
        assert not (smoke_proj / "node_modules").exists()
        assert not (smoke_proj / "playwright-report").exists()

        help_result = subprocess.run(
            [agent_qa_bin, "--help"], cwd=scaffold_dir, capture_output=True, text=True, timeout=30,
        )
        assert help_result.returncode == 0, help_result.stderr
        for example in profile["categories"]["cli"].values():
            assert example in help_result.stdout
        for name in profile["categories"]["integrations"]:
            assert name in help_result.stdout

        distilled = subprocess.run(
            [agent_qa_bin, "distill"], input="ERROR: checkout failed\n",
            cwd=scaffold_dir, capture_output=True, text=True, timeout=30,
        )
        assert distilled.returncode == 0, distilled.stderr
        assert "checkout failed" in distilled.stdout

        workbook = Path(scaffold_dir) / "cases.xlsx"
        exported = subprocess.run(
            [agent_qa_bin, "export-excel", "-o", str(workbook), "--json"],
            cwd=scaffold_dir, capture_output=True, text=True, timeout=30,
        )
        if exported.returncode == 1:
            assert "requires openpyxl" in exported.stderr
            assert not workbook.exists()
        else:
            assert exported.returncode == 0, exported.stderr
            assert json.loads(exported.stdout)["columns"] == 12
            assert zipfile.is_zipfile(workbook)

        # Full-feature user tool (`export-postman`) works directly from npm tarball
        postman_help = subprocess.run(
            [agent_qa_bin, "export-postman", "--help"],
            cwd=scaffold_dir,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert postman_help.returncode == 0, postman_help.stderr

        # Hub-only subcommand exits gracefully with code 2 and actionable hint (no traceback),
        # running without site-packages (-S) so a developer editable install cannot mask tarball isolation.
        installed_cli = Path(client_dir) / "node_modules" / "@teevee98" / "synapse-hub" / "tools" / "core" / "cli.py"
        extras_res = subprocess.run(
            [sys.executable, "-S", str(installed_cli), "flow"],
            cwd=scaffold_dir,
            env={**os.environ, "PYTHONPATH": ""},
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert extras_res.returncode == 2
        assert "OPTIONAL EXTRAS" in extras_res.stderr
        assert "Traceback" not in extras_res.stderr
