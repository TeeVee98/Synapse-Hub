# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Project-local QA workflow exercises real runners and durable feedback."""
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, NoReturn

import pytest

from tools.orchestration import qa_platform as qa


def sample(root: Path, name: str = "test_cart.py", body: str = "def test_total() -> None: assert 2 + 3 == 5") -> Path:
    target = root / "tests" / name
    target.parent.mkdir(exist_ok=True)
    target.write_text(body + "\n", encoding="utf-8")
    return target


def test_positive_read_only_plan_uses_impact_without_dropping_suites(tmp_path: Path) -> None:
    sample(tmp_path, "test_a.py")
    sample(tmp_path, "test_z.py", "from src import CartPage\ndef test_cart() -> None: assert CartPage")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/CartPage.py").write_text("class CartPage: ...", encoding="utf-8")
    items = qa.plan(tmp_path, ["tests", "tests/test_a.py"], ["src/CartPage.py"])
    assert [x["path"] for x in items] == ["tests/test_z.py", "tests/test_a.py"]
    assert items[0]["reasons"] == ["changed"]
    assert not (tmp_path / ".synapse").exists()


@pytest.mark.parametrize("paths", [[], [""], [".."], ["/"], ["tests/no.py"], ["tests/../../test_x.py"]])
def test_boundary_rejects_invalid_targets(tmp_path: Path, paths: list[str]) -> None:
    with pytest.raises(ValueError):
        qa.plan(tmp_path, paths, [])


def test_boundary_unrecognized_suite_and_missing_history(tmp_path: Path) -> None:
    sample(tmp_path, "helper.py")
    with pytest.raises(ValueError, match="No supported"):
        qa.plan(tmp_path, ["tests"], [])
    for run_id in (None, "", "../escape", "latest/../../other"):
        with pytest.raises(ValueError):
            qa.review(tmp_path, run_id)
    assert not (tmp_path / ".synapse").exists()


def test_integration_runs_real_pytest_and_keeps_feedback_separate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    sample(tmp_path, "test_a.py")
    failed = sample(tmp_path, "test_z.py", "def test_checkout() -> None: assert 3 * 5 == 14, 'private message'")
    before = qa.plan(tmp_path, ["tests"], [])
    result = qa.execute(tmp_path, before, 30)
    assert result["status"] == "failed"
    assert result["results"][1]["trend"] == "first_run"
    assert result["results"][1]["next_action"] == "classify_failure"
    assert result["counts"] == {"passed": 1, "failed": 1, "skipped": 0}
    assert result["results"][1]["cases"] == [{"name": "test_checkout", "status": "failed"}]
    assert "private message" not in json.dumps(result)
    assert qa.review(tmp_path) == result
    path = "tests/test_z.py"
    assert qa.plan(tmp_path, ["tests"], [])[0]["reasons"] == ["failed"]
    key = result["run_id"]
    qa.feedback(tmp_path, key, path, "defect")
    qa.feedback(tmp_path, key, path, "defect")
    with pytest.raises(ValueError):
        qa.feedback(tmp_path, key, path, "flaky")
    with pytest.raises(ValueError):
        qa.feedback(tmp_path, key, "tests/test_a.py", "defect")
    with pytest.raises(ValueError):
        qa.feedback(tmp_path, key, path, "passed")
    reviewed = qa.review(tmp_path, key)
    assert reviewed["feedback"] == {path: "defect"}
    assert reviewed["results"][1]["next_action"] == "fix_and_retest"
    assert reviewed["status"] == "failed"
    after = qa.plan(tmp_path, ["tests"], ["tests/test_a.py"])
    assert after[0]["path"] == path and "defect" in after[0]["reasons"]
    failed.write_text("def test_checkout() -> None: assert 3 * 5 == 15\n", encoding="utf-8")
    fixed = qa.execute(tmp_path, qa.plan(tmp_path, [path], []), 30)
    assert fixed["status"] == "passed" and fixed["run_id"] != key
    assert fixed["results"][0]["trend"] == "recovered"
    assert fixed["results"][0]["previous_run"] == key
    assert qa.review(tmp_path)["run_id"] == fixed["run_id"]
    assert qa.plan(tmp_path, ["tests"], [])[0]["path"] == "tests/test_a.py"
    assert qa.review(tmp_path, key)["status"] == "failed"
    failed.write_text("def test_checkout(): assert 3 * 5 == 16\n", encoding="utf-8")
    regression = qa.execute(tmp_path, qa.plan(tmp_path, [path], []), 30)
    assert regression["results"][0]["trend"] == "regression"
    assert regression["results"][0]["next_action"] == "compare_last_pass"
    assert regression["results"][0]["previous_run"] == fixed["run_id"]


def test_negative_evidence_tampering_and_no_run_on_stale_selection(tmp_path: Path) -> None:
    path = sample(tmp_path)
    items = qa.plan(tmp_path, ["tests"], [])
    path.write_text("def test_cart() -> None: assert 10 > 0", encoding="utf-8")
    result = qa.execute(tmp_path, items, 10)
    assert result["status"] == "blocked"
    assert result["results"][0]["reason"] == "source_changed"
    report = tmp_path / ".synapse/runtime/qa" / (result["run_id"] + ".json")
    report.write_text(report.read_text(encoding="utf-8").replace("blocked", "passed"), encoding="utf-8")
    with pytest.raises(ValueError, match="integrity"):
        qa.review(tmp_path)


def test_boundary_invalid_selection_and_duplicate_paths(tmp_path: Path) -> None:
    sample(tmp_path)
    with pytest.raises(ValueError):
        qa.execute(tmp_path, [], 10)
    plan = qa.plan(tmp_path, ["tests", "tests/test_cart.py"], [])
    assert len(plan) == 1
    with pytest.raises(ValueError):
        qa.plan(tmp_path, ["tests"], ["../outside.py"])


def test_negative_inconsistent_saved_verdict_cannot_pass_review(tmp_path: Path) -> None:
    report = {
        "schema": 1, "started_ns": 1700000000000000000, "status": "passed",
        "counts": {"passed": 1, "failed": 0, "skipped": 0},
        "results": [{"path": "tests/test_cart.py", "status": "failed", "trend": "first_run",
                     "cases": [{"name": "test_cart", "status": "failed"}]}],
    }
    raw = json.dumps(report).encode()
    target = tmp_path / ".synapse/runtime/qa"
    target.mkdir(parents=True)
    key = f"{report['started_ns']}-{hashlib.sha256(raw).hexdigest()[:20]}"
    (target / f"{key}.json").write_bytes(raw)
    with pytest.raises(ValueError, match="Inconsistent"):
        qa.review(tmp_path)


def test_negative_invalid_impact_data_is_not_accepted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    sample(tmp_path)
    graph = tmp_path / "graphify-out"
    graph.mkdir()
    (graph / "graph.json").write_text("[]", encoding="utf-8")
    assert qa.main(["plan", "--changed", "src/x.py", "--json"]) == 2
    assert "impact" in json.loads(capsys.readouterr().out)["error"].lower()


def test_negative_runner_timeout_and_missing_playwright(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tools.orchestration import qa_execution
    sample(tmp_path)
    sample(tmp_path, "orders.spec.ts", "test('orders', async () => {});")
    def timeout(*args: Any, **kwargs: Any) -> NoReturn:
        raise subprocess.TimeoutExpired("pytest", 1)
    monkeypatch.setattr(qa_execution, "invoke", timeout)
    result = qa.execute(tmp_path, qa.plan(tmp_path, ["tests"], []), 1)
    assert result["status"] == "blocked"
    assert {x["reason"] for x in result["results"]} == {"timeout", "playwright_missing"}
    assert result["counts"]["passed"] == 0


def test_integration_playwright_fixed_arguments_and_ephemeral_xml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tools.orchestration import qa_execution
    cli = tmp_path / "node_modules/@playwright/test/cli.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("// Local CLI fixture", encoding="utf-8")
    sample(tmp_path, "cart.spec.ts", "test('cart', async () => {});")
    reports: list[Path] = []
    def run(argv: list[str], cwd: Path, env: dict[str, str], timeout: int) -> int:
        assert argv[1:3] == [str(cli), "test"] and "--reporter=junit" in argv
        assert argv[-1].endswith(r"cart\.spec\.ts$")
        assert cwd == tmp_path and timeout == 45
        report = Path(env["PLAYWRIGHT_JUNIT_OUTPUT_FILE"])
        reports.append(report)
        report.write_text('<testsuites><testsuite><testcase name="Cart"/></testsuite></testsuites>', encoding="utf-8")
        return 0
    monkeypatch.setattr(qa_execution, "invoke", run)
    result = qa.execute(tmp_path, qa.plan(tmp_path, ["tests"], []), 45)
    assert result["status"] == "passed"
    assert result["results"][0]["engine"] == "playwright"
    assert not reports[0].exists()


def test_cli_json_full_flow_and_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    assert qa.main(["plan", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)
    sample(tmp_path, "test_skip.py", "import pytest\n@pytest.mark.skip(reason='disabled')\ndef test_skip() -> None: assert 1 + 1 == 2")
    assert qa.main(["plan", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["plan"][0]["engine"] == "pytest"
    assert qa.main(["run", "--json"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "blocked" and result["counts"]["skipped"] == 1
    assert qa.main(["review", result["run_id"], "--json"]) == 2
    assert json.loads(capsys.readouterr().out) == result
    assert qa.main(["feedback", result["run_id"], "--test", "tests/test_skip.py", "--label", "environment", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["feedback"] == {"tests/test_skip.py": "environment"}
    assert qa.main(["run", "--timeout", "0", "--json"]) == 2
    assert "timeout" in json.loads(capsys.readouterr().out)["error"].lower()
