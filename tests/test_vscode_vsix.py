# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Release checks. Run this file as a script for the separate native editor gate."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "editors/vscode"


def test_positive_installed_driver_and_negative_unsafe_docs():
    assert (EXT / "tests/extensionHost.js").is_file(), "Missing installed-extension driver"
    readme = (EXT / "README.md").read_text(encoding="utf-8")
    assert "networkidle" not in readme
    assert "Executive ROI" in readme and "Local checks" in readme


def test_boundary_empty_and_cli_isolation(tmp_path):
    runtime = tmp_path / "runtime"
    subprocess.run(["node", EXT / "scripts/stageRuntime.js", runtime], check=True)
    report = subprocess.run([sys.executable, "-I", "-B", runtime / "tools/mcp/qa_lsp_server.py",
                             "--check-health", "--json"], cwd=tmp_path, check=True, text=True, capture_output=True)
    assert json.loads(report.stdout)["server_version"] == json.loads((EXT / "package.json").read_text())["version"]
    assert len(list(tmp_path.iterdir())) == 1


def installed_smoke(temp: Path) -> None:
    editor = os.environ.get("SYNAPSE_EDITOR") or shutil.which("code")
    vsce = os.environ.get("SYNAPSE_VSCE") or shutil.which("vsce")
    if not editor or not vsce:
        raise RuntimeError("Native gate blocked. Set SYNAPSE_EDITOR and SYNAPSE_VSCE.")
    archive = Path(os.environ.get("SYNAPSE_VSIX", str(temp / "qa.vsix")))
    subprocess.run([vsce, "package", "--no-dependencies", "--out", archive], cwd=EXT, check=True)
    target = temp / "extensions/teevee98.synapse-hub-vscode"
    with zipfile.ZipFile(archive) as package:
        for file in package.namelist():
            if not file.startswith("extension/") or file.endswith("/"):
                continue
            destination = target / file[len("extension/"):]
            assert destination.resolve().is_relative_to(target)
            destination.parent.mkdir(exist_ok=True, parents=True)
            destination.write_bytes(package.read(file))
        runtime = target / "dist/runtime"
        for name, digest in json.loads((runtime / "runtime.json").read_text())["hashes"].items():
            assert hashlib.sha256((runtime / name).read_bytes()).hexdigest() == digest
    project = temp / "project"
    project.mkdir()
    (project / "tests").mkdir()
    (project / "tests/payment.spec.ts").write_text("")
    (project / "requirements.md").write_text("# REQ-014 Payment")
    other = temp / "second"
    other.mkdir()
    workspace = temp / "qa.code-workspace"
    workspace.write_text(json.dumps({"folders": [{"path": str(project)}, {"path": str(other)}]}))
    driver = temp / "driver"
    driver.mkdir()
    (driver / "package.json").write_text(json.dumps({"name": "qa-driver", "version": "1.0.0",
        "publisher": "synapse-tests", "engines": {"vscode": "^1.80.0"}}))
    shutil.copyfile(EXT / "tests/extensionHost.js", driver / "run.js")
    for mode in ("restricted", "missing-python", "trusted"):
        profile = temp / mode
        (profile / "User").mkdir(parents=True)
        settings = {"security.workspace.trust.startupPrompt": "never", "synapse.enableLspBridge": True}
        if mode == "missing-python":
            settings["synapse.pythonPath"] = str(temp / "nonexistent-interpreter")
        (profile / "User/settings.json").write_text(json.dumps(settings))
        (temp / "mode").write_text(mode)
        evidence = temp / (mode + ".json")
        args = [editor, "--user-data-dir=" + str(profile), "--extensions-dir=" + str(temp / "extensions"),
                "--extensionDevelopmentPath=" + str(driver), "--extensionTestsPath=" + str(driver / "run.js"),
                "--skip-welcome", "--skip-release-notes", "--disable-telemetry", "--disable-updates"]
        if mode != "restricted":
            # Only the fixture profile and synthetic project are trusted.
            args.append("--disable-workspace-trust")
        result = subprocess.run([*args, str(workspace)], env={**os.environ, "SYNAPSE_OFFLINE": "1"}, timeout=100)
        assert result.returncode == 0 and evidence.exists(), f"Editor assertions failed in {mode}"
        observation = json.loads(evidence.read_text())
        validate_observation(mode, observation)
        print(mode, observation, flush=True)
    print("VSIX SHA256", hashlib.sha256(archive.read_bytes()).hexdigest())


def validate_observation(mode, observation):
    if mode == "trusted":
        assert observation["edits"] == 100 and 0 < observation["p95"] <= 350
        assert observation["undo"] and observation["rtm"] and observation["overview"]
    else:
        assert observation["source"] == "Synapse Hub" and observation["count"] == 3
        assert observation["trusted"] == (mode != "restricted")


def test_native_gate_requires_real_local_fallback_and_server_evidence():
    import pytest
    normal = {"edits": 100, "p95": 250, "undo": True, "rtm": True, "overview": True}
    with pytest.raises(AssertionError):
        validate_observation("trusted", {**normal, "p95": 351})
    for mode in ("restricted", "missing-python"):
        with pytest.raises(AssertionError):
            validate_observation(mode, {"source": "synapse-qa-lsp", "trusted": mode != "restricted"})
        validate_observation(mode, {"source": "Synapse Hub", "trusted": mode != "restricted", "count": 3})
    validate_observation("trusted", normal)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="synapse-host-") as folder:
        installed_smoke(Path(folder).resolve())

def test_document_isolated_trust_and_missing_python_profiles():
    guide = (EXT / "README.md").read_text(encoding="utf-8")
    for term in ("--disable-workspace-trust", "restricted", "missing-python", "SYNAPSE_VSIX"):
        assert term in guide, f"Missing native verification prerequisite: {term}"

def test_driver_exercises_page_edits_and_disposes_deadlines():
    driver = (EXT / "tests/extensionHost.js").read_text(encoding="utf-8")
    assert "cartPage.save();" in driver and "cartPage.checkTotal();" in driver
    assert "AbortSignal.timeout(" in driver and "removeEventListener(" in driver

def test_distribution_excludes_tests_build_scripts_and_bytecode():
    patterns = (EXT / ".vscodeignore").read_text(encoding="utf-8").splitlines()
    assert {"tests/**", "scripts/**", "**/__pycache__/**", "**/*.pyc"}.issubset(patterns)

def test_native_driver_requires_both_regressions_in_every_profile():
    driver = (EXT / "tests/extensionHost.js").read_text(encoding="utf-8")
    assert "page.waitForTimeout(getDelay())" in driver
    assert "await cartPage.save();" in driver
    assert "verifyRegressionPair" in driver
    assert driver.index("await verifyRegressionPair(") < driver.index("if (mode!=='trusted')")
