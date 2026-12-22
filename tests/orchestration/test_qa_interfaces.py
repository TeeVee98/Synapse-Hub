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


def test_integration_mcp_review_supports_schema1_and_schema2_read_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hashlib

    monkeypatch.setenv("SYNAPSE_PROJECT_ROOT", str(tmp_path))
    tool = "synapse_qa_review"

    def request(args: dict[str, Any]) -> dict[str, Any]:
        response = mcp_server.process_message({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                               "params": {"name": tool, "arguments": args}})
        assert response is not None
        return dict(response["result"])

    # Schema 1 legacy report readable without creating SQLite index
    legacy = {
        "schema": 1,
        "started_ns": 1700000000000000005,
        "status": "passed",
        "counts": {"passed": 1, "failed": 0, "skipped": 0},
        "results": [{"path": "tests/test_old.py", "status": "passed", "exit_code": 0, "trend": "first_run",
                     "cases": [{"name": "test_old", "status": "passed"}]}],
    }
    raw_v1 = json.dumps(legacy, ensure_ascii=False, indent=2).encode("utf-8")
    key_v1 = f"{legacy['started_ns']}-{hashlib.sha256(raw_v1).hexdigest()[:20]}"
    store = tmp_path / ".synapse/runtime/qa"
    store.mkdir(parents=True)
    (store / f"{key_v1}.json").write_bytes(raw_v1)

    res_v1 = request({"run_id": key_v1})
    assert res_v1["isError"] is False
    parsed_v1 = json.loads(res_v1["content"][0]["text"])
    assert parsed_v1["schema"] == 1 and parsed_v1["run_id"] == key_v1
    assert not (store / "history.sqlite3").exists()

    # Schema 2 report round-trip read-only (no mutation of SQLite or files)
    (tmp_path / "test_v2.py").write_text("def test_v2() -> None: assert 2 + 2 == 4\n", encoding="utf-8")
    report_v2 = qa.execute(tmp_path, qa.plan(tmp_path, ["test_v2.py"], []), 30)
    db_file = store / "history.sqlite3"
    before_bytes = db_file.read_bytes()
    res_v2 = request({"run_id": report_v2["run_id"]})
    assert res_v2["isError"] is False
    assert json.loads(res_v2["content"][0]["text"]) == report_v2
    assert db_file.read_bytes() == before_bytes
    for forbidden in ({"case": "fake"}, {"cwd": "/tmp"}, {"action": "history"}, {"rebuild": True}):
        assert request(forbidden)["isError"]
