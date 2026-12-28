# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Regression tests for whole-body budgets and restart-safe stdio sessions."""
import importlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

from tools.core import rules_router as router
from tools.core.token_estimator import calculate_hydration_payload

ROOT = Path(__file__).resolve().parents[2]


def test_positive_exact_fit_and_one_short(tmp_path):
    rules = sorted(router.CORE_BASE_RULES)
    body = calculate_hydration_payload(str(tmp_path), rules, ["virtual"])
    for delta, selected in [(0, ["virtual"]), (-1, []), (-200, []), (-201, [])]:
        limit = body["total_hydrated_tokens"] + delta
        kept, skills, removed, result = router.prune_payload_to_cap(str(tmp_path), rules, ["virtual"], limit)
        assert skills == selected
        assert removed == ([] if selected else ["virtual"])
        expected = calculate_hydration_payload(str(tmp_path), kept, skills)
        for key in ("total_hydrated_tokens", "total_summary_tokens", "total_hydrated_bytes",
                    "skill_full_body_tokens", "skill_full_bytes", "input_hash"):
            assert result[key] == expected[key]
        assert result["total_hydrated_tokens"] <= limit


def test_negative_no_fractional_primary_even_with_partial_option(tmp_path):
    rules = sorted(router.CORE_BASE_RULES)
    floor = calculate_hydration_payload(str(tmp_path), rules, [])["total_hydrated_tokens"]
    _, kept, removed, report = router.prune_payload_to_cap(
        str(tmp_path), rules, ["one", "two"], floor + 1100, primary_skills=["one", "two"], allow_partial=True,
    )
    assert kept == [] and removed == ["two", "one"]
    assert report["total_hydrated_tokens"] == floor
    assert report["skill_full_body_tokens"] == 0


def test_boundary_protect_mandatory(tmp_path):
    rules = sorted(router.CORE_BASE_RULES)
    cost = calculate_hydration_payload(str(tmp_path), rules, ["required"])["total_hydrated_tokens"]
    with pytest.raises(router.TokenCapExceededError) as error:
        router.prune_payload_to_cap(str(tmp_path), rules, ["required"], cost - 1, mandatory_skills=["required"])
    assert error.value.required_tokens == cost
    _, selected, removed, payload = router.prune_payload_to_cap(
        str(tmp_path), rules, ["required"], cost - 1, mandatory_skills=["required"], allow_partial=True,
    )
    assert selected == ["required"] and removed == []
    assert payload["total_hydrated_tokens"] == cost


def test_cli_whole_body_json(tmp_path, monkeypatch, capsys):
    (tmp_path / "playwright.config.ts").touch()
    monkeypatch.setattr(router, "_find_repo_root", lambda: str(tmp_path))
    floor = calculate_hydration_payload(str(tmp_path), sorted(router.CORE_BASE_RULES), [])["rule_tokens"]
    monkeypatch.setattr(sys, "argv", ["router", str(tmp_path), "--json", "--token-cap", str(floor + 1000)])
    router.main()
    report = json.loads(capsys.readouterr().out)
    assert report["recommended_skills"] == []
    assert report["skill_context"]["e2e-testing-patterns"]["decision"] == "total_cap"
    assert report["hydration_contracts"]["full_hydration"]["routed_tokens"] == floor


def test_windows_latency_suites_run_once_outside_parallel_workers():
    jobs = yaml.safe_load((ROOT / ".github/workflows/validate_skills.yml").read_text(encoding="utf8"))["jobs"]
    step = next(s for s in jobs["skills-matrix"]["steps"] if "SHARD_TOTAL" in s.get("env", {}))
    script = step["run"]
    assert '"$RUNNER_OS" == "Windows"' in script
    windows = script.split('"$RUNNER_OS" == "Windows"', 1)[1].split("\nfi\n", 1)[0]
    assert windows.split("serial_suites=(", 1)[1].split(")", 1)[0].count("tests/core/test_gate_11_all_15_tiers.py") == 1
    assert '[[ "$SHARD_INDEX" != "1" ]] || python -m pytest -n 0 -q "${serial_suites[@]}"' in windows
    for suite in ("core/test_cli_execution_speed", "core/test_cli_startup_latency", "general/test_benchmark_npx_latency"):
        assert script.count(f"tests/{suite}.py") == 1
    assert 'python -m pytest -n 0 -q "${serial_suites[@]}"' in script
    assert '--ignore=$suite' in script and '--shard-total "$SHARD_TOTAL"' in script


def test_worker_crash_does_not_replay_tool_call():
    module = "tools.mcp.stdio_supervisor"
    assert importlib.util.find_spec(module) is not None
    supervisor = importlib.import_module(module)
    calls = []

    class Worker:
        def __init__(self):
            self.stopped = False

        def alive(self):
            return not self.stopped

        def close(self):
            self.stopped = True

        def exchange(self, msg):
            calls.append(msg["method"])
            if msg["method"] == "tools/call":
                raise BrokenPipeError("lost worker")
            if "id" in msg:
                return {"jsonrpc": "2.0", "id": msg["id"], "result": {}}
            return None

    session = supervisor.Session(Worker)
    assert session.request({"id": 1, "method": "initialize"})["result"] == {}
    assert session.request({"method": "notifications/initialized"}) is None
    error = session.request({"id": 0, "method": "tools/call"})
    assert error["id"] == 0 and error["error"]["code"] == -32603
    assert session.request({"id": 3, "method": "ping"})["result"] == {}
    assert calls == ["initialize", "notifications/initialized", "tools/call",
                     "initialize", "notifications/initialized", "ping"]
    session.close()
