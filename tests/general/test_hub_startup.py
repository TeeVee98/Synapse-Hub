# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Offline contracts for the versioned Hub startup benchmark."""
import importlib
import io
import json
import sys

import pytest


@pytest.fixture
def bench():
    assert importlib.util.find_spec("scripts.benchmark_hub_startup") is not None
    return importlib.import_module("scripts.benchmark_hub_startup")


def rpc(result, request_id):
    return json.dumps({"id": request_id, "jsonrpc": "2.0", "result": result}) + "\n"


def test_positive_roundtrip(bench):
    init = {"serverInfo": {"version": "1.2.3"}, "protocolVersion": "2025-06-18"}
    replies = rpc(init, 1) + rpc({"tools": [{"name": "lint"}]}, 2)
    sent = io.StringIO()
    bench.handshake(sent, io.StringIO(replies), "1.2.3")
    calls = [json.loads(line) for line in sent.getvalue().splitlines()]
    assert [c["method"] for c in calls] == ["initialize", "notifications/initialized", "tools/list"]
    assert calls[0]["id"] == 1 and calls[2]["id"] == 2 and "id" not in calls[1]


@pytest.mark.parametrize("reply", ["", "null", "{", rpc(None, 1), rpc({}, 2),
                                   rpc({"serverInfo": {"version": "old"}}, 1)])
def test_negative_bad_initialize(bench, reply):
    with pytest.raises(ValueError):
        bench.handshake(io.StringIO(), io.StringIO(reply), "1.2.3")


@pytest.mark.parametrize("tools", [None, [], {}, [None], [{}], [{"name": ""}]])
def test_boundary_empty_catalog(bench, tools):
    init = {"serverInfo": {"version": "1.2.3"}, "protocolVersion": "2025-06-18"}
    with pytest.raises(ValueError, match="tools"):
        bench.handshake(io.StringIO(), io.StringIO(rpc(init, 1) + rpc({"tools": tools}, 2)), "1.2.3")


def test_cli_two_packages(bench, tmp_path, monkeypatch, capsys):
    roots = []
    for version in ("1.0.0", "1.1.0"):
        root = tmp_path / version
        root.mkdir()
        (root / "package.json").write_text(json.dumps({"version": version}), encoding="utf-8")
        roots.append(str(root))
    samples = iter([10, 50, 30, 60, 20, 40] * 2)
    monkeypatch.setattr(bench, "probe", lambda *args: next(samples))
    monkeypatch.setattr(bench, "node_version", lambda: "v22")
    monkeypatch.setattr(sys, "argv", ["bench", "--runs", "3", *roots])
    bench.main()
    rows = json.loads(capsys.readouterr().out)["packages"]
    assert [row["version"] for row in rows] == ["1.0.0", "1.1.0"]
    assert rows[0]["cli"]["p50_ms"] == 20
    assert rows[0]["mcp"]["p90_ms"] == 60
    assert rows[1]["mcp"]["samples_ms"] == [50, 60, 40]


def test_cli_rejects_zero_runs(bench, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["bench", "--runs", "0"])
    with pytest.raises(SystemExit) as error:
        bench.main()
    assert error.value.code == 2


def test_probe_closes_input_and_reaps_worker_before_removing_home(bench, tmp_path, monkeypatch):
    from unittest.mock import MagicMock

    proc = MagicMock()
    proc.__enter__.return_value = proc
    proc.stdin = io.StringIO()
    init = {"serverInfo": {"version": "1.2.3"}, "protocolVersion": "2025-06-18"}
    proc.stdout = io.StringIO(rpc(init, 1) + rpc({"tools": [{"name": "lint"}]}, 2))
    monkeypatch.setattr(bench.subprocess, "Popen", MagicMock(return_value=proc))

    def wait(timeout):
        assert proc.stdin.closed and 0 < timeout <= bench.TIMEOUT
        return 0

    proc.wait.side_effect = wait
    assert bench._probe_mcp(tmp_path, "1.2.3", str(tmp_path), {}) >= 0
    proc.wait.assert_called_once()
    proc.kill.assert_not_called()
