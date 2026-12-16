# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "editors/vscode/scripts/stageRuntime.js"


def test_positive_runtime_and_negative_missing_files(tmp_path):
    assert STAGE.exists(), "The VSIX needs a reproducible runtime build"
    subprocess.run(["node", STAGE, tmp_path / "hub"], check=True)
    runtime = tmp_path / "hub"
    manifest = json.loads((runtime / "runtime.json").read_text())
    assert manifest["version"] == json.loads((ROOT / "package.json").read_text())["version"]
    assert {"tools/core/policy_pack.py", "tools/lint/lint_rules.py"} <= manifest["hashes"].keys()
    for path, digest in manifest["hashes"].items():
        assert hashlib.sha256((runtime / path).read_bytes()).hexdigest() == digest
    assert not (runtime / "tools/mcp/mcp_server.py").exists()
    (runtime / "extra.txt").write_text("unowned")
    result = subprocess.run(["node", STAGE, runtime], capture_output=True)
    assert result.returncode != 0
    assert (runtime / "extra.txt").read_text() == "unowned"


def test_boundary_empty_project_and_cli_resilience(tmp_path):
    assert STAGE.exists(), "Missing offline Python distribution"
    runtime = tmp_path / "hub"
    subprocess.run(["node", STAGE, runtime], check=True)
    root = tmp_path / "test project"
    root.mkdir()

    def invoke(script, *args, code=0):
        proc = subprocess.run([sys.executable, "-I", "-B", runtime / "tools" / script, *args],
                              cwd=root, capture_output=True, text=True, timeout=20)
        assert proc.returncode == code, proc.stderr
        return json.loads(proc.stdout)

    assert invoke("mcp/qa_lsp_server.py", "--check-health", "--json")["status"] == "HEALTHY"
    assert not invoke("contrib/roi_history_analyzer.py", ".", "--json", code=1)["is_git_repo"]
    assert invoke("core/init_config.py", ".", "--non-interactive", "--dry-run", "--json")["dry_run"]
    empty = invoke("lint/infer_linter.py", "--repo", ".", "--format", "json", code=2)
    assert empty["total_scripts"] == 0 and empty["error"] == "NO_ELIGIBLE_FILES"
    assert not list(root.iterdir())


def test_staged_init_version_and_nested_rebuild(tmp_path):
    out = tmp_path / "nested" / "runtime"
    for _ in range(2):
        subprocess.run(["node", STAGE, out], check=True)
    manifest = json.loads((out / "runtime.json").read_text())
    assert set(manifest["hashes"]) == {p.relative_to(out).as_posix() for p in out.rglob("*")
                                      if p.is_file() and p.name != "runtime.json"}
    assert (out / "package.json").is_file(), "Init needs the installed Hub version"
    assert json.loads((out / "package.json").read_text())["version"] == manifest["version"]
    (out / "unowned").mkdir()
    result = subprocess.run(["node", STAGE, out], capture_output=True)
    assert result.returncode != 0 and b"Unexpected runtime path" in result.stderr
