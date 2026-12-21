# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Contract checks for primary and recovery release workflows."""

import json
import re
from pathlib import Path

import yaml


WORKFLOWS = Path(__file__).resolve().parents[2] / ".github/workflows"
VERSION = r"\d+\.\d+\.\d+"


def _steps(workflow, job):
    data = yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))
    return data["jobs"][job]["steps"]


def _node_version(steps):
    setup, = [step for step in steps if step.get("uses", "").startswith("actions/setup-node@")]
    version = setup["with"]["node-version"]
    assert re.fullmatch(VERSION, version)
    return version


def _script(steps):
    return "\n".join(step.get("run", "") for step in steps)


def test_npm_publish_uses_bundled_cli_across_registries_and_recovery():
    versions = set()
    for job in ("publish-npm", "publish-github-packages"):
        steps = _steps("release.yml", job)
        versions.add(_node_version(steps))
        script = _script(steps)
        assert "npm publish" in script
        assert "npx " not in script
        if job == "publish-npm":
            assert "NPM_TOKEN" not in str(steps) and "NODE_AUTH_TOKEN" not in str(steps)
            assert script.count("npm publish") == 1
            assert 'npm publish "$TARBALL_PATH" --provenance' in script
    assert len(versions) == 1


def test_marketplace_tool_matches_recovery_and_release_action_is_immutable():
    pairs = set()
    for job in ("verify-vscode", "publish-vscode"):
        steps = _steps("release.yml", job)
        version = _node_version(steps)
        assert int(version.split(".")[0]) >= 22
        script = _script(steps)
        assert "npm ci --prefix .github/release-tools/vsce --ignore-scripts" in script
        if job == "publish-vscode":
            assert ".github/release-tools/vsce/node_modules/.bin/vsce publish --oidc" in script
            assert '--packagePath "$RUNNER_TEMP/synapse.vsix"' in script
        else:
            assert 'vsce package' in script and '--out "$RUNNER_TEMP/synapse.vsix"' in script
        pairs.add(version)
    assert len(pairs) == 1
    action, = [s["uses"] for s in _steps("release.yml", "release-please") if "uses" in s]
    assert re.fullmatch(r"googleapis/release-please-action@[a-f0-9]{40}", action)


def test_python_build_tools_are_pinned_in_release_and_recovery():
    for job in ("publish-pypi", "verify-and-build-sdist-wheel"):
        script = _script(_steps("release.yml", job))
        assert "pip install --upgrade pip" not in script
        assert "--require-hashes -r requirements.lock" in script
        assert re.search(r"python -m build [^\n]*--no-isolation\b", script)
    binary_script = _script(_steps("build_binaries.yml", "build-binaries"))
    assert "pip install --upgrade pip" not in binary_script
    assert "pip install --require-hashes --only-binary=:all: -r .github/release-tools/pyinstaller.lock" in binary_script


def test_vsce_lock_covers_registry_dependencies():
    directory = WORKFLOWS.parent / "release-tools" / "vsce"
    manifest = json.loads((directory / "package.json").read_text())
    lock = json.loads((directory / "package-lock.json").read_text())
    assert lock["packages"][""]["dependencies"] == manifest["dependencies"]
    version = manifest["dependencies"]["@vscode/vsce"]
    assert re.fullmatch(VERSION, version)
    assert lock["packages"]["node_modules/@vscode/vsce"]["version"] == version
    for name, package in lock["packages"].items():
        if name:
            assert package["resolved"].startswith("https://registry.npmjs.org/")
            assert re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", package["integrity"])


def test_pyinstaller_lock_includes_platform_dependencies_and_hashes():
    lock = (WORKFLOWS.parent / "release-tools" / "pyinstaller.lock").read_text()
    packages = [s for s in lock.splitlines() if s and not s[0].isspace() and not s.startswith("#")]
    assert all("==" in s for s in packages)
    pin = (WORKFLOWS.parent / "release-tools" / "pyinstaller.in").read_text().strip().splitlines()[-1]
    assert re.fullmatch(r"pyinstaller==" + VERSION, pin)
    for package in (pin, "macholib==", "pefile==", "pywin32-ctypes==", "pyinstaller-hooks-contrib=="):
        assert package in lock
    for block in re.split(r"\n(?=[a-zA-Z])", lock):
        assert re.search(r"--hash=sha256:[a-f0-9]{64}\b", block)


def test_standalone_binaries_and_release_archives_require_slsa_attestation():
    pinned_attest = re.compile(r"^actions/attest@[a-f0-9]{40}$")

    bin_wf = yaml.safe_load((WORKFLOWS / "build_binaries.yml").read_text(encoding="utf-8"))
    assert bin_wf["permissions"] == {"contents": "read"}
    bin_job = bin_wf["jobs"]["build-binaries"]
    assert bin_job["permissions"]["id-token"] == "write"
    assert bin_job["permissions"]["attestations"] == "write"
    attest_steps = [s for s in bin_job["steps"] if str(s.get("uses", "")).startswith("actions/attest@")]
    assert len(attest_steps) == 1
    assert pinned_attest.fullmatch(attest_steps[0]["uses"])
    assert "refs/tags/v" in str(attest_steps[0].get("if", ""))
    assert attest_steps[0]["with"]["subject-path"] == "dist/bin/${{ matrix.artifact_name }}"
    upload_steps = [s for s in bin_job["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
    assert len(upload_steps) == 1
    assert upload_steps[0]["with"]["path"] == "dist/bin/${{ matrix.artifact_name }}"

    rel_wf = yaml.safe_load((WORKFLOWS / "release.yml").read_text(encoding="utf-8"))
    call_bin = rel_wf["jobs"]["build-binaries"]
    assert call_bin["permissions"]["id-token"] == "write"
    assert call_bin["permissions"]["attestations"] == "write"

    create_rel = rel_wf["jobs"]["create-release"]
    assert create_rel["permissions"]["id-token"] == "write"
    assert create_rel["permissions"]["attestations"] == "write"
    rel_attest = [s for s in create_rel["steps"] if str(s.get("uses", "")).startswith("actions/attest@")]
    assert len(rel_attest) == 1
    assert pinned_attest.fullmatch(rel_attest[0]["uses"])
    subject_path = str(rel_attest[0]["with"]["subject-path"])
    for expected in ("dist/*.zip", "dist/*.tar.gz", "reports/synapse_hub_sbom.spdx.json"):
        assert expected in subject_path
    rel_script = _script(create_rel["steps"])
    assert "gh attestation verify" in rel_script
    assert "build_binaries.yml" in rel_script
    assert "release.yml" in rel_script


def test_security_audit_uses_require_hashes_without_pip_self_upgrade():
    steps = _steps("security_audit.yml", "security-audit")
    script = _script(steps)
    assert "pip install --upgrade pip" not in script
    assert "lockfile_hash_auditor.py --check --dockerfile Dockerfile" in script
    assert "pip install --require-hashes -r requirements.lock" in script
    checkout_steps = [s for s in steps if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout_steps and checkout_steps[0].get("with", {}).get("persist-credentials") is False


def test_uv_lock_covers_pinned_version_and_platform_hashes_and_dependabot_deconflicted():
    uv_in = (WORKFLOWS.parent / "release-tools" / "uv.in").read_text(encoding="utf-8")
    pin = [line.strip() for line in uv_in.splitlines() if line.strip() and not line.strip().startswith("#")][-1]
    assert re.fullmatch(r"uv==" + VERSION, pin)
    uv_lock = (WORKFLOWS.parent / "release-tools" / "uv.lock").read_text(encoding="utf-8")
    assert pin in uv_lock
    hashes = re.findall(r"--hash=sha256:[a-f0-9]{64}\b", uv_lock)
    assert len(hashes) >= 4
    gitignore = (WORKFLOWS.parent.parent / ".gitignore").read_text(encoding="utf-8")
    assert "!/.github/release-tools/uv.lock" in gitignore

    dependabot = yaml.safe_load((WORKFLOWS.parent / "dependabot.yml").read_text(encoding="utf-8"))
    ecosystems = {(u["package-ecosystem"], u["directory"]) for u in dependabot["updates"]}
    assert ("pip", "/") not in ecosystems
    assert ("npm", "/") in ecosystems
    assert ("npm", "/.github/release-tools/vsce") in ecosystems
    assert ("github-actions", "/") in ecosystems


def test_lockfile_cve_refresh_enforces_privilege_separation_and_path_allowlist():
    wf = yaml.safe_load((WORKFLOWS / "lockfile_cve_refresh.yml").read_text(encoding="utf-8"))
    top_perms = wf.get("permissions") or {}
    assert top_perms == {"contents": "read"}
    assert "concurrency" in wf

    jobs = wf["jobs"]
    refresh_job = jobs["refresh-and-verify"]
    publish_job = jobs["publish-refresh-pr"]
    assert _node_version(refresh_job["steps"]) == _node_version(_steps("release.yml", "publish-npm"))

    refresh_perms = refresh_job.get("permissions") or top_perms
    assert "write" not in set(refresh_perms.values())
    checkout_steps = [s for s in refresh_job["steps"] if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout_steps and checkout_steps[0].get("with", {}).get("persist-credentials") is False

    pin_re = re.compile(r"^[^@]+@[0-9a-f]{40}$")
    untrusted_expr = re.compile(r"\$\{\{\s*(?:github\.event\.|inputs\.|needs\.|steps\.)")
    for job in jobs.values():
        for step in job.get("steps") or []:
            uses = step.get("uses")
            if uses:
                assert pin_re.fullmatch(uses), f"Action must be pinned to 40-hex SHA: {uses}"
            run_body = str(step.get("run", ""))
            assert not untrusted_expr.search(run_body), f"Untrusted interpolation in run block: {step.get('name')}"

    refresh_script = _script(refresh_job["steps"])
    assert "pip install --require-hashes --only-binary=:all: -r .github/release-tools/uv.lock" in refresh_script
    assert "lockfile_hash_auditor.py --refresh" in refresh_script
    assert "pip-audit" in refresh_script
    assert "requirements.lock" in refresh_script
    assert ".github/release-tools/pyinstaller.lock" in refresh_script
    assert "pytest tests --ignore=tests/aut_api" in refresh_script
    assert "source /tmp/verify-after-venv/bin/activate" in refresh_script
    assert "--dist loadgroup" in refresh_script
    assert "--dist loadfile" not in refresh_script
    req_dev = (WORKFLOWS.parent.parent / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "openpyxl>=" in req_dev
    assert "Pillow>=" in req_dev

    pub_if = str(publish_job.get("if", ""))
    assert "dry_run" in pub_if
    assert "has_changes" in pub_if
    assert publish_job["permissions"]["contents"] == "write"
    assert publish_job["permissions"]["pull-requests"] == "write"
    pub_script = _script(publish_job["steps"])
    assert "ALLOWED_PATHS" in pub_script
    assert "sha256" in pub_script.lower()
    assert "gh pr " in pub_script
