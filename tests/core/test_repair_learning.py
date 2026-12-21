# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Exercise project repair feedback through the real resolver, verifier, CLI and MCP."""

import json
import sqlite3
import sys

import pytest

from tools.core import cache_resolver as cache
from tools.heal import auto_heal_reflexion
from tools.mcp import mcp_server

ERROR = "ReceiptGridError stale total on line 45 after 2000ms"
PATCH = "refresh_receipt_total()"
ALT = "wait_for_balance()"


@pytest.fixture(autouse=True)
def local(tmp_path, monkeypatch):
    db = tmp_path / ".synapse" / "cache.db"
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SYNAPSE_GLOBAL_CACHE", raising=False)
    monkeypatch.delenv("SYNAPSE_REPAIR_LEARNING", raising=False)
    monkeypatch.setattr(cache, "LOCAL_DB", str(db))
    monkeypatch.setattr(cache, "DB_FILE", str(db))
    monkeypatch.setattr(cache, "GLOBAL_DB", str(tmp_path / "global.db"))
    return db


def vote(run, patch=PATCH, outcome="pass", module="Grid", error=ERROR):
    return cache.record_outcome(error, module, patch, outcome, run)


def read(error=ERROR, module="Grid"):
    return cache.query_solution(error, module, threshold=1.0)


def test_positive_learning_ranking_and_recovery(local):
    assert vote("run-1") is True
    assert vote("run-1") is False
    assert vote("run-2") and vote("run-3", ALT)
    for _ in range(3):
        hit = read("ReceiptGridError stale total on line 61 after 1.5s")
        assert hit["code_patch"] == PATCH and hit["match_type"] == "OUTCOME_MEMORY"
        assert hit["evidence"]["passes"] == 2 and hit["evidence"]["failures"] == 0
        assert hit["confidence"] == pytest.approx(3 / 4)
    assert vote("run-4", outcome="fail")
    assert read()["code_patch"] == ALT
    assert vote("run-5", ALT, "fail")
    blocked = read()
    assert blocked["match_type"] == "NEGATIVE_MEMORY_ONLY"
    assert blocked["code_patch"] is None and blocked["confidence"] == 0
    assert {r["attempted_patch"] for r in blocked["failed_fixes"]} == {PATCH, ALT}
    assert vote("run-6")
    hit = read()
    assert hit["code_patch"] == PATCH
    assert hit["evidence"]["failures"] == 1 and hit["confidence"] == pytest.approx(4 / 6)
    assert [r["attempted_patch"] for r in hit["failed_fixes"]] == [ALT]
    assert not (local.parents[1] / "global.db").exists()


def test_negative_failed_patch_is_not_a_cache_hit():
    cache.learn_solution(ERROR, "Grid", "stale", "unsettled", PATCH)
    assert read()["code_patch"] == PATCH
    cache.record_failed_fix(ERROR, PATCH, "stale again")
    assert read()["match_type"] == "NEGATIVE_MEMORY_ONLY"
    assert read()["code_patch"] is None
    assert read("ReceiptGridError")["code_patch"] is None


def test_boundary_deduplication_and_isolation(local, tmp_path):
    assert vote("same")
    with pytest.raises(ValueError):
        vote("same", outcome="fail")
    assert vote("same", ALT, "fail")
    assert read(module="Cart") is None and read(module="GLOBAL") is None
    assert read(ERROR + " another fault") is None
    assert cache.query_solution(ERROR, "Grid", target_db=str(tmp_path / "other.db"), threshold=1.0) is None
    assert read()["evidence"]["passes"] == 1
    cache.purge_cache(keep_seeds=True, target_db=str(local))
    assert read() is None


@pytest.mark.parametrize("index,value", [
    (0, None), (0, " "), (1, ""), (2, ""), (2, "x" * 4097), (2, "bad\0data"),
    (3, True), (3, "unknown"), (4, None), (4, " "),
])
def test_negative_invalid_inputs(index, value):
    values = [ERROR, "Grid", PATCH, "pass", "run"]
    values[index] = value
    with pytest.raises(ValueError):
        cache.record_outcome(*values)
    assert read() is None


def test_boundaries_expiry_capacity_and_privacy(local, monkeypatch):
    from tools.core import repair_memory

    clock = [2_000_000_000]
    monkeypatch.setattr(repair_memory, "_now", lambda: clock[0])
    monkeypatch.setattr(repair_memory, "MAX_EVENTS", 3)
    with pytest.raises(ValueError):
        vote("bad", "token=" + "X" * 18)
    assert vote("private-run-label")
    clock[0] += 90 * 86400 - 1
    assert read()["code_patch"] == PATCH
    clock[0] += 1
    assert read() is None
    for i in range(4):
        assert vote(str(i), "choice_" + str(i))
    assert read()["code_patch"] == "choice_3"
    with sqlite3.connect(local) as con:
        rows = con.execute("SELECT * FROM repair_outcomes").fetchall()
    assert len(rows) == 3 and "choice_0" not in str(rows)
    assert ERROR not in str(rows) and "private-run-label" not in str(rows) and "X" * 18 not in str(rows)


def test_cli_and_mcp_lookup(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["heal", "feedback", "--module", "Grid", "--error", ERROR,
                                      "--patch", PATCH, "--outcome", "pass", "--run-id", "run-1"])
    cache.main()
    assert json.loads(capsys.readouterr().out)["recorded"] is True
    monkeypatch.setattr(sys, "argv", ["heal", "query", "--error", ERROR, "--module", "Grid", "--json"])
    cache.main()
    cli = json.loads(capsys.readouterr().out)
    schema = next(t for t in mcp_server.MCP_TOOLS if t["name"] == "query_memory_cache")
    assert "module_name" in schema["inputSchema"]["properties"]
    res = mcp_server.process_message({
        "jsonrpc": "2.0", "id": 0, "method": "tools/call",
        "params": {"name": "query_memory_cache", "arguments": {"error_signature": ERROR, "module_name": "Grid"}},
    })
    via_mcp = json.loads(res["result"]["content"][0]["text"])
    assert via_mcp["code_patch"] == cli["code_patch"] == PATCH
    assert via_mcp["evidence"] == cli["evidence"]
    assert via_mcp["evidence"]["verified_passes"] == 0


def test_integration_verified_trials_survive_and_are_revoked():
    healer = auto_heal_reflexion.ClosedLoopHealer(max_trials=2)
    winner = healer.execute_healing_loop(
        "receipt", ERROR, lambda _, __, history: PATCH if history else ALT,
        lambda _, patch: (patch == PATCH, "stale"), page_context="Grid",
    )
    assert winner[0] and winner[1] == PATCH
    hit = read()
    assert hit["code_patch"] == PATCH and hit["evidence"]["verified_passes"] == 1
    assert hit["failed_fixes"][0]["attempted_patch"] == ALT
    failed = auto_heal_reflexion.ClosedLoopHealer(max_trials=1)
    assert not failed.execute_healing_loop(
        "receipt", ERROR, lambda *_: PATCH, lambda *_: (False, "still stale"), page_context="Grid",
    )[0]
    assert read()["code_patch"] is None


def test_negative_verifier_errors_are_not_evidence():
    def offline(*args):
        raise OSError("service unavailable")

    healer = auto_heal_reflexion.ClosedLoopHealer(max_trials=1)
    assert not healer.execute_healing_loop("receipt", ERROR, lambda *_: PATCH, offline, page_context="Grid")[0]
    assert read() is None
    assert not healer.execute_healing_loop("receipt", ERROR, offline, lambda *_: (True, ""), page_context="Grid")[0]
    assert read() is None
    assert not healer.execute_healing_loop(
        "receipt", ERROR, lambda *_: PATCH, lambda *_: ("false", "malformed"), page_context="Grid",
    )[0]
    assert read() is None


def test_boundary_disabled_learning_does_not_persist(monkeypatch, local):
    monkeypatch.setenv("SYNAPSE_REPAIR_LEARNING", "0")
    healer = auto_heal_reflexion.ClosedLoopHealer(max_trials=1)
    assert healer.execute_healing_loop("receipt", ERROR, lambda *_: PATCH, lambda *_: (True, ""))[0]
    assert not local.exists()
