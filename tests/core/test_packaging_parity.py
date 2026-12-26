#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Cross-format packaging, release workflow and installed CLI contracts."""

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

pytestmark = pytest.mark.xdist_group("npm_pack")

from packaging_support import (
    REPO_ROOT, WORKFLOW_DIR, CATALOG_SKILLS, _WHEEL_LOCK, _resolve_local_cli_bin, _pack_npm_tarball, _install_npm_tarball_locked,
)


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
    publish_wf = os.path.join(WORKFLOW_DIR, "release.yml")
    assert os.path.exists(publish_wf), f"Workflow file not found: {publish_wf}"

    with open(publish_wf, "r", encoding="utf-8") as f:
        content = f.read()

    # Assert no continue-on-error exists in release.yml
    assert "continue-on-error: true" not in content, (
        "release.yml must not contain indiscriminate continue-on-error: true"
    )

    # Verify duplicate version regex catches exact expected patterns
    expected_regex = r"EPUBLISHCONFLICT|previously published|already exists|409 Conflict"
    assert "EPUBLISHCONFLICT|previously published|already exists|409 Conflict" in content, (
        f"Missing exact duplicate conflict pattern '{expected_regex}' in release.yml"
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
                encoding="utf-8", text=True,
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


@pytest.fixture(scope="module")
def parity_wheel(tmp_path_factory) -> str:
    """Builds a wheel under _WHEEL_LOCK so parallel xdist workers do not collide on REPO_ROOT/build."""
    wheel_dir = str(tmp_path_factory.mktemp("parity_wheel"))
    cmd = [sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-w", wheel_dir, REPO_ROOT]
    with FileLock(_WHEEL_LOCK, timeout=120.0):
        build_dir = os.path.join(REPO_ROOT, "build")
        if os.path.exists(build_dir):
            shutil.rmtree(build_dir, ignore_errors=True)
        whl_proc = subprocess.run(cmd, capture_output=True, encoding="utf-8", text=True, timeout=120)
        assert whl_proc.returncode == 0, f"pip wheel failed:\n{whl_proc.stderr}\n{whl_proc.stdout}"
        wheels = glob.glob(os.path.join(wheel_dir, "*.whl"))
        assert len(wheels) == 1, f"Expected 1 wheel, found: {wheels}"
        return wheels[0]


def test_m17_npm_tarball_and_python_wheel_ship_all_ide_workflow_bridges_parity(tmp_path: Path, parity_wheel):
    """M17: Both npm tarball and Python wheel ship byte-identical 7 .agent/skills, 7 .claude/commands, and 7 .windsurf/workflows."""
    import hashlib

    workflows = ("solo", "review", "super-plan", "debug", "manual", "ship", "teamwork")
    pack_dir = str(tmp_path / "npm_pack")
    os.makedirs(pack_dir, exist_ok=True)

    # Build npm tarball and Python wheel offline
    tarball = _pack_npm_tarball(pack_dir)
    wheel_path = parity_wheel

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


def test_m18_wheel_and_tarball_clean_client_setup_upgrade_and_seven_cli_smoke(tmp_path: Path, parity_wheel):
    """M18: Both wheel and tarball deploy full workflows idempotently preserving user skills, and all 7 CLI workflows smoke-pass in client root."""
    workflows = ("super-plan", "solo", "review", "debug", "manual", "ship", "teamwork")

    site_dir = str(tmp_path / "wheel_site")
    pack_dir = str(tmp_path / "tar_pkg")
    npm_client = str(tmp_path / "npm_client")
    whl_client = str(tmp_path / "whl_client")
    for d in (site_dir, pack_dir, npm_client, whl_client):
        os.makedirs(d, exist_ok=True)

    # Build wheel + tarball offline
    wheel_path = parity_wheel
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
        encoding="utf-8", text=True,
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
        h_npm = subprocess.run([npm_bin_cli, wf, "--help"], cwd=npm_client, capture_output=True, encoding="utf-8", text=True, timeout=30)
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
def _m7_shared_archives(tmp_path_factory, parity_wheel):
    """Builds wheel & npm tarball once per module for M7 packaging parity checks."""
    base = tmp_path_factory.mktemp("m7_archives")
    npm_build = base / "npm_build"
    npm_build.mkdir(parents=True, exist_ok=True)
    wheel_path = parity_wheel
    tarball = _pack_npm_tarball(str(npm_build))
    return wheel_path, tarball


def test_m7_packaging_release_notification_positive(tmp_path: Path, _m7_shared_archives):
    """M7 Positive: Built wheel & npm tarball include root plugin assets and wire --global --session-hooks."""
    wheel_path, tarball = _m7_shared_archives

    with zipfile.ZipFile(wheel_path, "r") as zf:
        whl_names = set(zf.namelist())
    for required in (
        "plugin.json",
        "assets/logo.svg",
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
    assert (whl_plugin / "assets" / "logo.svg").is_file()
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
        encoding="utf-8", text=True,
        env=npm_env,
        timeout=60,
    )
    assert res_npm.returncode == 0, res_npm.stdout + res_npm.stderr
    npm_plugin = npm_home / ".gemini" / "config" / "plugins" / "synapse-hub"
    assert (npm_plugin / "assets" / "logo.svg").is_file()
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
                "latest_remote_version": "99.9.9",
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
    assert "99.9.9" in json.dumps(hook_payload)


def test_consumer_hook_manifest_uses_installed_cli():
    manifest = (Path(REPO_ROOT) / ".pre-commit-hooks.yaml").read_text(encoding="utf-8")
    verify, lint = manifest.split("- id: synapse-lint")
    assert "entry: synapse-hub verify . --mode target" in verify
    assert "entry: synapse-hub lint ." in lint
    assert "language: python" in verify and "language: python" in lint
    assert "pass_filenames: false" in verify and "pass_filenames: false" in lint
    types = re.search(r"types_or: \[([^\]]+)\]", lint)
    assert types and {"python", "javascript", "ts", "groovy", "java"} <= set(types[1].split(", "))
