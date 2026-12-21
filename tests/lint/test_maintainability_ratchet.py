# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
"""Enforce incremental and cumulative complexity budgets independently."""

import json
import subprocess
from pathlib import Path

from tools.lint import maintainability_metrics as metrics


def _function(name, length):
    return f"def {name}():\n" + "    value = 1\n" * (length - 2) + "    return value\n"


def _violations(base, candidate):
    result = metrics.compare_snapshots(base=base, candidate=candidate)
    assert isinstance(result.violations, tuple)
    return list(result.violations)


def test_editorial_council_stays_within_function_budget():
    path = Path(__file__).resolve().parents[2] / "tools/hub/knowledge_editorial_council.py"
    module = metrics.measure_source(path.read_text(encoding="utf-8"), str(path))
    lengths = {item["name"]: item["lines"] for item in module["functions"]}
    assert {"review_and_upgrade_delta", "run_editorial_council_batch"} <= lengths.keys()
    assert {name: size for name, size in lengths.items() if size > 100} == {}


def test_positive_equal_or_smaller():
    baseline = metrics.snapshot({"old": _function("a", 101), "small": _function("b", 100)})
    assert _violations(baseline, baseline) == []
    assert _violations(baseline, metrics.snapshot({"old": _function("a", 99)})) == []
    assert _violations(metrics.snapshot({}), metrics.snapshot({"x": "#\n" * 1000})) == []
    assert _violations(metrics.snapshot({}), metrics.snapshot({"x": _function("a", 100)})) == []


def test_negative_growth_rename_and_duplicate():
    before = metrics.snapshot({"old": _function("a", 101)})
    for path, name, lines in [("old", "a", 102), ("new", "a", 101), ("old", "renamed", 101)]:
        problems = _violations(before, metrics.snapshot({path: _function(name, lines)}))
        assert problems == [f"oversized function: {path}:{name} ({lines})"]
    big = metrics.snapshot({"large": "#\n" * 1001})
    assert _violations(before, big) == ["oversized file: large"]
    assert _violations(big, big) == []
    copies = {name: _function(name, 15) for name in ("one", "two")}
    cloned = metrics.snapshot(copies)
    assert _violations(before, cloned) == ["duplicate: one:one, two:two"]
    assert _violations(cloned, cloned) == []
    assert _violations(cloned, metrics.snapshot({**copies, "three": _function("three", 15)})) == [
        "duplicate: one:one, three:three, two:two",
    ]


def test_boundary_exact_quarter_and_limits():
    def fixture(decisions):
        source = "def run():\n" + "    if flag: return 1\n" * decisions + "    return 0\n"
        return metrics.snapshot({path: source for path in metrics.HOTSPOTS})

    assert len(metrics.HOTSPOTS) == 7
    original = fixture(4)
    at_limit = fixture(3)
    at_limit.update(large_functions=200, large_files=47)
    assert metrics.goal_violations(original, at_limit) == []
    above = fixture(4)
    above.update(large_functions=201, large_files=48)
    failures = metrics.goal_violations(original, above)
    assert len(failures) == 9
    assert "large functions: 201 > 200" in failures and "large files: 48 > 47" in failures
    assert len(metrics.goal_violations(original, metrics.snapshot({}))) == 7
    at_limit["modules"]["tools/orchestration/solo_handlers.py"] = original["modules"]["tools/orchestration/solo_cli.py"]
    assert metrics.goal_violations(original, at_limit) == ["branch budget: tools/orchestration/solo_cli.py (4 to 4)"]


def test_cli_resilience_merge_base_and_missing_ref(tmp_path, capsys):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "tools").mkdir()
    sample = tmp_path / "tools" / "new.py"
    sample.write_text(_function("a", 100), encoding="utf8")
    git("add", "tools")
    git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "initial")
    args = ["--root", str(tmp_path), "--json", "--merge-base", "HEAD"]
    assert metrics.main(args) == 0
    assert json.loads(capsys.readouterr().out)["violations"] == []
    (tmp_path / "tools" / "untracked.py").write_text(_function("b", 101), encoding="utf8")
    assert metrics.main(args) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["violations"] == ["oversized function: tools/untracked.py:b (101)"]
    assert report["merge_base"]["files"] == 1 and report["current"]["files"] == 2
    assert metrics.main(args + ["--baseline-ref", "missing"]) == 2
    assert "missing" in json.loads(capsys.readouterr().err)["error"]


def test_ratchet_cli_check_requires_reference(capsys):
    assert metrics.main(["--check", "--json"]) == 2
    assert "--baseline-ref" in json.loads(capsys.readouterr().err)["error"]


def test_core_workflow_budget():
    """Keep core orchestration within the pre-release function budgets."""
    root = Path(__file__).resolve().parents[2] / "tools/core"
    for filename, name, budget in (
        ("fsm_enforcer.py", "FsmEnforcer.advance_stage", 205),
        ("verify_all.py", "run_all_gates_detailed", 278),
    ):
        module = metrics.measure_source((root / filename).read_text(encoding="utf-8"), filename)
        lengths = {item["name"]: item["lines"] for item in module["functions"]}
        assert lengths[name] <= budget
