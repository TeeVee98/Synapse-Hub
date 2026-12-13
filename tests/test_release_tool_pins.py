# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Contract checks for primary and recovery release workflows."""

import json
import re
from pathlib import Path

import yaml


WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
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
    for workflow in ("release.yml", "publish_npm.yml"):
        for job in ("publish-npm", "publish-github-packages"):
            steps = _steps(workflow, job)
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
    for file in ("release.yml", "publish_vscode.yml"):
        steps = _steps(file, "publish-vscode")
        version = _node_version(steps)
        assert int(version.split(".")[0]) >= 22
        script = _script(steps)
        assert "npm ci --prefix .github/release-tools/vsce --ignore-scripts" in script
        assert ".github/release-tools/vsce/node_modules/.bin/vsce publish --oidc" in script
        pairs.add(version)
    assert len(pairs) == 1
    action, = [s["uses"] for s in _steps("release_please.yml", "release-please") if "uses" in s]
    assert re.fullmatch(r"googleapis/release-please-action@[a-f0-9]{40}", action)


def test_python_build_tools_are_pinned_in_release_and_recovery():
    for file, job in (("release.yml", "publish-pypi"), ("publish_pypi.yml", "verify-and-build-sdist-wheel")):
        script = _script(_steps(file, job))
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
