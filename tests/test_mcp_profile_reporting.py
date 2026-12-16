# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98).
# SPDX-License-Identifier: MIT
"""Verify public MCP aliases against an isolated client project."""
import json

import pytest

from tools.core.init_config import build_default_config
from tools.mcp.mcp_server import process_message


def invoke(name, params):
    response = process_message({"jsonrpc": "2.0", "id": 11, "method": "tools/call",
                                "params": {"name": name, "arguments": params}})
    assert response["id"] == 11
    return response["result"]


@pytest.mark.parametrize("name", ["verify_all_gates", "synapse_verify"])
def test_positive_cli_and_rpc_share_profile(name, tmp_path, capsys):
    tmp_path = tmp_path / "sample-\u03b1"
    tmp_path.mkdir()
    profile = build_default_config(profile="starter")
    (tmp_path / ".synapse.json").write_text(json.dumps(profile), encoding="utf-8")
    result = invoke(name, {"repo_path": str(tmp_path)})
    assert not result["isError"]
    text = result["content"][0]["text"]
    assert "100%" not in text and "PARTIAL_VERIFICATION" in text
    assert tmp_path.name in text
    report = json.loads(text)
    assert len(report["gates"]) == 11
    assert report["summary"]["passed"] == 2 and report["summary"]["skipped"] == 9
    assert report["gates"][6]["status"] == "SKIPPED"
    assert report == json.loads((tmp_path / "reports/verify_all_report.json").read_text(encoding="utf-8"))
    assert capsys.readouterr().out == ""


def test_negative_invalid_config(tmp_path):
    (tmp_path / ".synapse.json").write_text("null")
    result = invoke("synapse_verify", {"repo_path": str(tmp_path)})
    assert result["isError"] and "configuration" in result["content"][0]["text"].lower()


def test_boundary_missing_repo(tmp_path):
    missing = tmp_path / "missing"
    result = invoke("synapse_verify", {"repo_path": str(missing)})
    assert result["isError"] and not missing.exists()


def test_cli_empty_and_populated_directories(tmp_path):
    for target in (tmp_path, tmp_path / "missing"):
        assert invoke("synapse_lint", {"target_path": str(target)})["isError"]
    (tmp_path / "test_valid.py").write_text("def test_valid():\n    assert len('x') == 1\n")
    result = invoke("synapse_lint", {"target_path": str(tmp_path)})
    assert not result["isError"]
    data = json.loads(result["content"][0]["text"])
    assert data["total_scripts"] == 1 and data["total_findings"] == 0


def test_negative_mcp_single_file_and_filtered_tree(tmp_path):
    project = tmp_path / "sample-\u03b1"
    project.mkdir()
    for name in ("node_modules", "dist", "build", "venv", ".git", "tests"):
        folder = project / name
        folder.mkdir()
        (folder / "test_slow.py").write_text("import time\ntime.sleep(3)\n")
    (project / "notes.md").write_text("no scripts")
    for target in (project, project / "tests/test_slow.py"):
        result = invoke("synapse_lint", {"target_path": str(target)})
        assert not result["isError"]
        text = result["content"][0]["text"]
        assert project.name in text
        data = json.loads(text)
        assert data["total_scripts"] == 1 and data["total_findings"] == 1
        assert "EXCESSIVE_HARD_DELAY" in text
