# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Verify the read-only MCP boundary."""
import json
from pathlib import Path
from typing import Any

import pytest

from tools.mcp import mcp_server
from tools.orchestration import qa_platform as qa


def test_integration_mcp_review_is_read_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYNAPSE_PROJECT_ROOT", str(tmp_path))
    tool = "synapse_qa_review"
    registry = mcp_server.process_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert registry is not None
    specs = [s for s in registry["result"]["tools"] if s["name"] == tool]
    assert len(specs) == 1 and specs[0]["annotations"]["readOnlyHint"]

    def request(args: dict[str, Any]) -> dict[str, Any]:
        response = mcp_server.process_message({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                               "params": {"name": tool, "arguments": args}})
        assert response is not None
        return dict(response["result"])

    assert request({})["isError"]
    assert not (tmp_path / ".synapse").exists()
    path = tmp_path / "test_a.py"
    path.write_text("def test_a() -> None: assert 'qa'.upper() == 'QA'\n", encoding="utf-8")
    items = qa.plan(tmp_path, [path.name], [])
    path.write_text("def test_b() -> None: assert 2 + 2 == 4\n", encoding="utf-8")
    report = qa.execute(tmp_path, items, 30)
    response = request({"run_id": report["run_id"]})
    assert response["isError"] is False
    assert json.loads(response["content"][0]["text"]) == report
    for invalid in ({"action": "run"}, {"cwd": str(tmp_path.parent)}, {"run_id": None}, {"run_id": "../bad"}):
        assert request(invalid)["isError"]
