# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Replay the same incidents with and without project-local repair evidence."""

import json
import sqlite3
import sys

import pytest

from tools.core import cache_resolver as cache, repair_memory
from tools.heal import auto_heal, auto_heal_reflexion

ERROR = "InvoiceGridError on line 81 after 200ms"
LATER = "InvoiceGridError on line 279 after 1s"
PATCH = "wait_for_invoice()"


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    path = tmp_path / ".synapse" / "cache.db"
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SYNAPSE_GLOBAL_CACHE", raising=False)
    monkeypatch.delenv("SYNAPSE_REPAIR_LEARNING", raising=False)
    monkeypatch.setattr(cache, "LOCAL_DB", str(path))
    monkeypatch.setattr(cache, "DB_FILE", str(path))
    return path


def trial(passed):
    healer = auto_heal_reflexion.ClosedLoopHealer(max_trials=1)
    result = healer.execute_healing_loop(
        "invoice", ERROR, lambda *_: PATCH, lambda *_: (passed, "" if passed else "stale"), page_context="Grid",
    )
    assert result[0] is passed


@pytest.mark.parametrize("enabled", [False, True])
def test_paired_replay(enabled, monkeypatch):
    monkeypatch.setenv("SYNAPSE_REPAIR_LEARNING", str(int(enabled)))

    def advice(signature=LATER, module="Grid"):
        return (cache.query_solution(signature, module) or {}).get("code_patch")

    observed = [advice()]
    trial(True)
    observed.extend([advice(), advice(module="Details"), advice("OtherInvoiceError")])
    trial(False)
    observed.append(advice())
    trial(True)
    observed.append(advice())
    assert observed == ([None, PATCH, None, None, None, PATCH] if enabled else [None] * 6)


def test_plan_respects_page_and_rejection(tmp_path, monkeypatch):
    monkeypatch.setattr(auto_heal.project_state, "update_state", lambda **kwargs: None)
    info = {"error_signature": LATER, "page_context": "Grid", "test_name": "invoice"}
    trial(True)
    plan = auto_heal.diagnose_and_plan_heal(str(tmp_path), failure_info=info)
    assert plan["cache_match"] and plan["recommended_patch"] == PATCH
    assert plan["repair_evidence"]["verified_passes"] == 1
    trial(False)
    plan = auto_heal.diagnose_and_plan_heal(str(tmp_path), failure_info=info)
    assert not plan["cache_match"] and plan["recommended_patch"] != PATCH
    assert plan["failed_fixes"][0]["attempted_patch"] == PATCH


def test_legacy_denial_overrides_verified_and_fuzzy_hits():
    cache.learn_solution(ERROR, "Grid", "invoice", "stale", PATCH)
    trial(True)
    cache.record_failed_fix(ERROR, PATCH, "unsafe")
    for query in (ERROR, LATER):
        result = cache.query_solution(query, "Grid")
        assert result["code_patch"] is None
        assert result["failed_fixes"][0]["failure_reason"] == "unsafe"


def test_expiry_frees_run_id_and_removes_row(workspace, monkeypatch):
    monkeypatch.setattr(repair_memory, "_now", lambda: 100)
    assert cache.record_outcome(ERROR, "Grid", PATCH, "pass", "run")
    monkeypatch.setattr(repair_memory, "_now", lambda: 100 + repair_memory.MAX_AGE)
    assert cache.record_outcome(ERROR, "Grid", PATCH, "fail", "run")
    with sqlite3.connect(workspace) as db:
        assert db.execute("SELECT outcome FROM repair_outcomes").fetchall() == [("fail",)]


def test_verified_tie_break_and_non_ascii_key():
    trial(True)
    assert cache.record_outcome(ERROR, "Grid", "manual()", "pass", "later")
    assert cache.query_solution(ERROR, "Grid")["code_patch"] == PATCH
    assert cache.record_outcome(ERROR, "Grid", "manual()", "pass", "again")
    assert cache.query_solution(ERROR, "Grid")["code_patch"] == "manual()"
    assert cache.record_outcome(ERROR, "Grid", PATCH, "pass", "run-\u03bb")
    with pytest.raises(ValueError):
        cache.record_outcome(ERROR, "Grid", PATCH, "fail", "run-\u03bb")


def test_context_does_not_collapse_selector_text():
    assert cache.record_outcome("Missing '#item-3s'", "Grid", PATCH, "pass", "one")
    assert cache.query_solution("Missing '#item-4s'", "Grid", threshold=1.0) is None


def test_failure_output_limit_does_not_unblock_older_attempts():
    cache.learn_solution(ERROR, "Grid", "invoice", "stale", PATCH)
    for number in range(15):
        candidate = f"attempt_{number}()" if number else PATCH
        assert cache.record_outcome(ERROR, "Grid", candidate, "fail", str(number))
    result = cache.query_solution(ERROR, "Grid")
    assert result["code_patch"] is None
    assert len(result["failed_fixes"]) == 10
    assert result["failed_fixes"][0]["attempted_patch"] == "attempt_14()"


def test_explicit_workspace_is_a_boundary_inside_monorepo(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    for name in ("frontend", "backend"):
        project = tmp_path / name
        project.mkdir()
        monkeypatch.setenv("SYNAPSE_PROJECT_ROOT", str(project))
        assert cache._find_project_root() == str(project)
    monkeypatch.delenv("SYNAPSE_PROJECT_ROOT")
    monkeypatch.chdir(project)
    assert cache._find_project_root() == str(tmp_path)


def test_cache_override_does_not_hide_local_feedback(monkeypatch, tmp_path, capsys):
    external = tmp_path / "external.db"
    monkeypatch.setenv("SYNAPSE_CACHE_DB", str(external))
    trial(True)
    monkeypatch.setattr(sys, "argv", ["heal", "--local", "query", "--error", LATER, "--module", "Grid", "--json"])
    capsys.readouterr()
    cache.main()
    assert json.loads(capsys.readouterr().out)["code_patch"] == PATCH
    assert not external.exists()


def test_unavailable_project_cache_keeps_diagnosis_local(tmp_path, monkeypatch):
    monkeypatch.setattr(auto_heal.project_state, "update_state", lambda **kwargs: None)
    trial(True)
    target = tmp_path / "locked"
    target.mkdir()
    (target / ".synapse").write_text("unavailable", encoding="utf-8")
    plan = auto_heal.diagnose_and_plan_heal(
        str(target), failure_info={"error_signature": ERROR, "page_context": "Grid"},
    )
    assert plan["status"] == "HEALING_PLAN_READY" and not plan["cache_match"]
    assert plan["recommended_patch"] != PATCH and plan["repair_evidence"] is None
