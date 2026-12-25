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


# ---------------------------------------------------------------------------
# M5: Case history, case-level feedback, BaselineRisk roll-up, and qa_routes
# ---------------------------------------------------------------------------


def _qa_routes_mod() -> Any:
    import importlib
    routes_file = Path(__file__).resolve().parents[2] / "tools" / "orchestration" / "qa_routes.py"
    assert routes_file.is_file(), "tools/orchestration/qa_routes.py is not implemented yet"
    return importlib.import_module("tools.orchestration.qa_routes")


def test_positive_m5_case_history_feedback_and_baseline_risk(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from dataclasses import FrozenInstanceError
    from tools.orchestration import qa_execution

    assert hasattr(qa, "BaselineRisk"), "qa_platform.BaselineRisk not implemented yet"
    assert hasattr(qa, "history"), "qa_platform.history not implemented yet"
    routes = _qa_routes_mod()
    sample(tmp_path, "test_a.py", "def test_a() -> None: assert True")
    sample(tmp_path, "test_b.py", "def test_b() -> None: assert True")

    def fake_invoke(argv: list[str], cwd: Path, env: dict[str, str], timeout: int) -> int:
        junit = Path(next(a for a in argv if a.startswith("--junitxml=")).split("=", 1)[1])
        target = Path(argv[-1]).name
        if target == "test_b.py":
            junit.write_text(
                '<testsuite tests="2" failures="1">'
                '<testcase classname="test_b" name="test_tax[p1]" time="0.1"/>'
                '<testcase classname="test_b" name="test_tax[p2]" time="0.2"><failure type="AssertionError">secret</failure></testcase>'
                '</testsuite>',
                encoding="utf-8",
            )
            return 1
        junit.write_text('<testsuite tests="1"><testcase classname="test_a" name="test_a" time="0.05"/></testsuite>', encoding="utf-8")
        return 0

    monkeypatch.setattr(qa_execution, "invoke", fake_invoke)
    monkeypatch.chdir(tmp_path)
    assert qa.main(["run", "tests", "--env", "linux-ci", "--json"]) == 1
    run_data = json.loads(capsys.readouterr().out)
    run_id = run_data["run_id"]
    row_b = next(r for r in run_data["results"] if r["path"] == "tests/test_b.py")
    failed_case_id = next(a["case_id"] for a in row_b["attempts"] if a["outcome"] == "failed")
    passed_case_id = next(a["case_id"] for a in row_b["attempts"] if a["outcome"] == "passed")

    # Case-level feedback does not rewrite run verdict and raises case priority rolled up to file
    assert qa.main(["feedback", run_id, "--test", "tests/test_b.py", "--case", failed_case_id, "--label", "defect", "--json"]) == 0
    fb_out = json.loads(capsys.readouterr().out)
    assert fb_out["status"] == "failed"
    assert fb_out["case_feedback"] == {failed_case_id: "defect"}
    assert qa.review(tmp_path, run_id)["case_feedback"] == {failed_case_id: "defect"}

    # Re-applying identical case feedback is idempotent
    assert qa.feedback(tmp_path, run_id, "tests/test_b.py", "defect", case_id=failed_case_id)["case_feedback"] == {failed_case_id: "defect"}

    # qa plan exposes per-case BaselineRisk and aggregates by max to file without dropping unknown files
    sample(tmp_path, "test_new.py", "def test_new() -> None: assert True")
    planned = qa.plan(tmp_path, ["tests"], [], env="linux-ci")
    assert [p["path"] for p in planned] == ["tests/test_b.py", "tests/test_a.py", "tests/test_new.py"]
    assert planned[0]["priority"] >= 140
    case_entries = planned[0]["cases"]
    failed_entry = next(c for c in case_entries if c["case_id"] == failed_case_id)
    passed_entry = next(c for c in case_entries if c["case_id"] == passed_case_id)
    assert failed_entry["priority"] > passed_entry["priority"]
    assert "defect" in failed_entry["reasons"]
    assert failed_entry["p50_ms"] == 200
    assert failed_entry["p95_ms"] == 200
    assert failed_entry["impact_source"] == "file_baseline"
    risk_obj = qa.BaselineRisk(case_id=failed_case_id, priority=140.0, reasons=("defect", "failed"))
    with pytest.raises(FrozenInstanceError):
        risk_obj.priority = 0.0  # type: ignore[misc]

    # qa history --json returns runs and case stability metrics, supports --case, --env, --limit, --rebuild
    assert qa.main(["history", "--case", failed_case_id, "--env", "linux-ci", "--limit", "5", "--json"]) == 0
    hist = json.loads(capsys.readouterr().out)
    assert len(hist["runs"]) == 1
    assert len(hist["cases"]) == 1
    assert hist["cases"][0]["case_id"] == failed_case_id
    assert hist["cases"][0]["support"] == 1
    assert hist["cases"][0]["state"] == "insufficient"

    # Text rendering for history
    assert qa.main(["history", "--env", "linux-ci"]) == 0
    hist_txt = capsys.readouterr().out
    assert "runs=" in hist_txt

    # Rebuild via CLI
    assert qa.main(["history", "--rebuild", "--json"]) == 0
    rebuilt_out = json.loads(capsys.readouterr().out)
    assert rebuilt_out["rebuilt"]["runs_indexed"] == 1

    # Passing case feedback is rejected
    with pytest.raises(ValueError):
        qa.feedback(tmp_path, run_id, "tests/test_b.py", "defect", case_id=passed_case_id)
    # Conflicting case feedback is rejected
    with pytest.raises(ValueError):
        qa.feedback(tmp_path, run_id, "tests/test_b.py", "flaky", case_id=failed_case_id)
    assert "dispatch" in dir(routes) and "ROUTES" in dir(routes)


def test_negative_m5_fabricated_case_invalid_env_and_limit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sample(tmp_path, "test_neg.py", "def test_neg() -> None: assert 1 == 2")
    monkeypatch.chdir(tmp_path)
    assert qa.main(["run", "tests", "--json"]) == 1
    run_data = json.loads(capsys.readouterr().out)
    assert qa.main(["feedback", run_data["run_id"], "--test", "tests/test_neg.py", "--case", "fake_case_123", "--label", "defect", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)
    assert qa.main(["history", "--limit", "0", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)
    assert qa.main(["plan", "--env", "bad\nenv", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)
    assert qa.main(["run", "--env", "bad env!", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)


def test_boundary_m5_empty_history_read_only_and_mixed_schemas(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    assert qa.main(["history", "--json"]) == 0
    empty_hist = json.loads(capsys.readouterr().out)
    assert empty_hist["runs"] == [] and empty_hist["cases"] == []
    assert not (tmp_path / ".synapse").exists()

    # Mixed schema 1 + schema 2 + changed file preserves 100% file selection
    sample(tmp_path, "test_old.py", "def test_old() -> None: assert True")
    sample(tmp_path, "test_new.py", "def test_new() -> None: assert True")
    legacy = {
        "schema": 1, "started_ns": 1700000000000000010, "status": "passed",
        "counts": {"passed": 1, "failed": 0, "skipped": 0},
        "results": [{"path": "tests/test_old.py", "status": "passed", "exit_code": 0, "trend": "first_run",
                     "cases": [{"name": "test_old", "status": "passed"}]}],
    }
    raw = json.dumps(legacy).encode("utf-8")
    store = tmp_path / ".synapse/runtime/qa"
    store.mkdir(parents=True)
    key = f"{legacy['started_ns']}-{hashlib.sha256(raw).hexdigest()[:20]}"
    (store / f"{key}.json").write_bytes(raw)
    planned = qa.plan(tmp_path, ["tests"], ["tests/test_new.py"])
    assert {p["path"] for p in planned} == {"tests/test_old.py", "tests/test_new.py"}
    assert planned[0]["path"] == "tests/test_new.py"


def test_resilience_m5_routes_dispatcher_contract(tmp_path: Path) -> None:
    import argparse
    routes = _qa_routes_mod()
    assert set(("plan", "run", "review", "feedback", "history")).issubset(routes.ROUTES.keys())
    with pytest.raises(ValueError, match="Unknown QA action"):
        routes.dispatch("nonexistent", argparse.Namespace(), tmp_path)
    with pytest.raises(ValueError, match="Route name"):
        routes.register_route("", lambda a, r: ({}, 0))
    with pytest.raises(ValueError, match="Route name"):
        routes.register_route("   ", lambda a, r: ({}, 0))
    # History route default omits rebuild key when not explicitly requested
    hist_out, hist_code = routes.dispatch("history", argparse.Namespace(), tmp_path)
    assert hist_code == 0 and "rebuilt" not in hist_out
    # Internal payload digest and revision helpers stay deterministic and ignore payload_digest
    assert qa._payload_digest({"b": 1, "a": 2, "payload_digest": "ignored"}) == qa._payload_digest({"a": 2, "b": 1})
    assert qa._payload_digest({"k": "\u00e9"}) == hashlib.sha256(b'{"k":"\\u00e9"}').hexdigest()
    assert qa._resolve_revision(tmp_path) == "untracked"
    from types import SimpleNamespace
    seen_kwargs: dict[str, Any] = {}
    def fake_run_ok(cmd: Any, **kwargs: Any) -> Any:
        seen_kwargs.update(kwargs)
        return SimpleNamespace(returncode=0, stdout="deadbee\n")
    orig_run = qa.subprocess.run
    qa.subprocess.run = fake_run_ok  # type: ignore[assignment]
    try:
        assert qa._resolve_revision(tmp_path) == "deadbee"
        assert seen_kwargs.get("text") is True and seen_kwargs.get("check") is False
        qa.subprocess.run = lambda *a, **kw: SimpleNamespace(returncode=1, stdout="badrev\n")  # type: ignore[assignment]
        assert qa._resolve_revision(tmp_path) == "untracked"
    finally:
        qa.subprocess.run = orig_run  # type: ignore[assignment]
    # Invalid report schema and mismatched started_ns are rejected cleanly
    store = tmp_path / ".synapse/runtime/qa"
    store.mkdir(parents=True, exist_ok=True)
    bad_schema = json.dumps({"schema": 99, "started_ns": 1700000000000000099, "status": "passed", "counts": {"passed": 0, "failed": 0, "skipped": 0}, "results": []}).encode("utf-8")
    bad_key = f"1700000000000000099-{hashlib.sha256(bad_schema).hexdigest()[:20]}"
    (store / f"{bad_key}.json").write_bytes(bad_schema)
    with pytest.raises(ValueError, match="Invalid QA report"):
        qa.review(tmp_path, bad_key)
    bad_ts = json.dumps({"schema": 2, "started_ns": 1700000000000000000, "status": "passed", "counts": {"passed": 0, "failed": 0, "skipped": 0}, "results": []}).encode("utf-8")
    bad_ts_key = f"1700000000000000098-{hashlib.sha256(bad_ts).hexdigest()[:20]}"
    (store / f"{bad_ts_key}.json").write_bytes(bad_ts)
    with pytest.raises(ValueError, match="Invalid QA report"):
        qa.review(tmp_path, bad_ts_key)
    # Register custom test route cleanly and verify exit code mapping
    seen: list[str] = []
    def _dummy(args: Any, root: Path) -> tuple[dict[str, Any], int]:
        seen.append(str(root))
        return {"ok": True}, 0
    routes.register_route("_test_probe", _dummy)
    try:
        payload, code = routes.dispatch("_test_probe", argparse.Namespace(), tmp_path)
        assert payload == {"ok": True} and code == 0 and seen == [str(tmp_path)]
    finally:
        routes.ROUTES.pop("_test_probe", None)


def test_m6_v710_exit_conditions_two_runners_canaries_idempotency_and_flaky_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Full v7.1.0 exit condition: pytest + Playwright fixtures, canary redaction, schema 1+2, 9 vs 10."""
    from tools.orchestration import qa_execution, qa_history, qa_stability

    canary_py_1 = "CANARY_SECRET_PY_ALPHA_901"
    canary_py_2 = "CANARY_SECRET_PY_BETA_902"
    canary_pw_1 = "CANARY_SECRET_PW_ALPHA_903"
    canary_pw_2 = "CANARY_SECRET_PW_BETA_904"
    msg_canary = "CANARY_FAIL_TRACE_905"

    # Seed schema 1 legacy report alongside schema 2 runs
    store = tmp_path / ".synapse/runtime/qa"
    store.mkdir(parents=True)
    legacy = {
        "schema": 1, "started_ns": 1700000000000000002, "status": "passed",
        "counts": {"passed": 1, "failed": 0, "skipped": 0},
        "results": [{"path": "tests/test_legacy.py", "status": "passed", "exit_code": 0, "trend": "first_run",
                     "cases": [{"name": "test_legacy", "status": "passed"}]}],
    }
    raw_legacy = json.dumps(legacy).encode("utf-8")
    legacy_id = f"{legacy['started_ns']}-{hashlib.sha256(raw_legacy).hexdigest()[:20]}"
    (store / f"{legacy_id}.json").write_bytes(raw_legacy)

    # Create pytest and Playwright fixture files
    sample(tmp_path, "test_suite.py", "def test_tax() -> None: assert True")
    sample(tmp_path, "checkout.spec.ts", "test('checkout', async () => {});")
    cli = tmp_path / "node_modules/@playwright/test/cli.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("// Local CLI stub", encoding="utf-8")

    def fake_invoke(argv: list[str], cwd: Path, env: dict[str, str], timeout: int) -> int:
        if "PLAYWRIGHT_JUNIT_OUTPUT_FILE" in env:
            pw_xml = (
                '<testsuites tests="4"><testsuite name="chromium" tests="4">'
                '<testsuite name="Checkout" tests="3">'
                f'<testcase name="pays[{canary_pw_1}]" time="0.2"/>'
                f'<testcase name="pays[{canary_pw_2}]"/>'
                f'<testcase name="same label" time="0.3"><flakyFailure type="TimeoutError">{msg_canary}</flakyFailure></testcase>'
                '</testsuite>'
                '<testsuite name="Billing" tests="1">'
                '<testcase name="same label" time="0.1"/>'
                '</testsuite></testsuite></testsuites>'
            )
            Path(env["PLAYWRIGHT_JUNIT_OUTPUT_FILE"]).write_text(pw_xml, encoding="utf-8")
            return 0
        junit_arg = next(a for a in argv if a.startswith("--junitxml="))
        py_xml = (
            '<testsuite tests="5" failures="1">'
            f'<testcase classname="T.Tax" name="test_tax[{canary_py_1}]" time="0.12"/>'
            f'<testcase classname="T.Tax" name="test_tax[{canary_py_2}]"/>'
            '<testcase classname="T.Bill" name="test_same" time="0.05"/>'
            f'<testcase classname="T.Tax" name="test_same" time="0.08"><failure type="AssertionError">{msg_canary}</failure></testcase>'
            '<testcase classname="T.Tax" name="test_same" time="0.04"/>'
            '</testsuite>'
        )
        Path(junit_arg.split("=", 1)[1]).write_text(py_xml, encoding="utf-8")
        return 1

    monkeypatch.setattr(qa_execution, "invoke", fake_invoke)
    res = qa.execute(tmp_path, qa.plan(tmp_path, ["tests"], []), 30, env="ci-linux", revision="sha-exit")
    assert res["status"] == "failed"
    assert qa.review(tmp_path, legacy_id)["schema"] == 1

    # Zero canary leaks across JSON report and SQLite index bytes
    report_bytes = (store / f"{res['run_id']}.json").read_bytes()
    db_bytes = qa_history.index_path(tmp_path).read_bytes()
    for canary in (canary_py_1, canary_py_2, canary_pw_1, canary_pw_2, msg_canary):
        assert canary.encode("utf-8") not in report_bytes
        assert canary.encode("utf-8") not in db_bytes

    # Every unambiguous case maps once; retries share case_id; missing time stays None; runner_duration_ms separated
    py_row = next(r for r in res["results"] if r["engine"] == "pytest")
    pw_row = next(r for r in res["results"] if r["engine"] == "playwright")
    assert len({a["case_id"] for a in py_row["attempts"]}) == 4
    assert len({a["case_id"] for a in pw_row["attempts"]}) == 4
    assert any(a["duration_ms"] is None for a in py_row["attempts"])
    assert any(a["duration_ms"] is None for a in pw_row["attempts"])
    assert isinstance(py_row["runner_duration_ms"], int)
    assert isinstance(pw_row["runner_duration_ms"], int)

    # Double import yields identical attempt counts
    before_count = len(qa_history.load_attempts(tmp_path))
    qa_history.record_run(tmp_path, res, res["run_id"], hashlib.sha256(report_bytes).hexdigest())
    assert len(qa_history.load_attempts(tmp_path)) == before_count

    # 9 vs 10 comparable first runs and 10 consecutive failures boundary
    seq = ["passed", "failed", "passed", "failed", "passed", "passed", "passed", "passed", "passed", "passed"]
    obs10 = [
        {"case_id": "c_bnd", "env": "ci-linux", "revision": "sha-exit", "trust": "local",
         "run_id": f"{1700000000000009000 + i}-{'b' * 20}", "started_ns": 1700000000000009000 + i,
         "attempt": 1, "outcome": o, "duration_ms": 100}
        for i, o in enumerate(seq)
    ]
    assert qa_stability.evaluate_case_stability("c_bnd", obs10[:9]).state == "insufficient"
    st10 = qa_stability.evaluate_case_stability("c_bnd", obs10)
    assert st10.state == "suspected_flaky" and st10.support == 10 and st10.failures == 2 and st10.flips >= 2
    assert 0.0 < st10.wilson_low < 0.2 < st10.wilson_high < 1.0
    obs_fail = [{**r, "outcome": "failed"} for r in obs10]
    assert qa_stability.evaluate_case_stability("c_bnd", obs_fail).state == "persistent_failure"

    # Forbidden paths and fabricated case IDs rejected
    with pytest.raises(ValueError):
        qa.plan(tmp_path, ["../outside.py"], [])
    with pytest.raises(ValueError):
        qa.feedback(tmp_path, res["run_id"], "tests/test_suite.py", "defect", case_id="fabricated_999")


def test_tc19_m23c_keep_comparable_trials_together(tmp_path: Path) -> None:
    """TC-19 (M23C): Mixing dev failures with staging passes or revisions stays insufficient; 10 comparable follows M4."""
    from tools.orchestration import qa_history, qa_stability
    from tools.orchestration.qa_case import canonical_project_id

    proj = canonical_project_id(tmp_path)
    sample(tmp_path, "test_cmp.py", "def test_cmp() -> None: assert True")
    base_ns = 1767225600_000_000_000
    cid = "case_cohort_1"

    def _seed(idx: int, env: str, rev: str, outcome: str) -> None:
        ts = base_ns + idx * 1000
        rep = {
            "schema": 2, "project": proj, "started_ns": ts, "started_utc": "2026-01-01T00:00:00Z",
            "env": env, "revision": rev, "producer": "local", "trust": "local", "phase": "run",
            "purpose": "verification", "receipt_ref": "", "binding_digest": "",
            "exclude_from_product_stats": False,
            "status": "failed" if outcome == "failed" else "passed",
            "counts": {"passed": int(outcome == "passed"), "failed": int(outcome == "failed"), "skipped": 0},
            "results": [{
                "path": "tests/test_cmp.py", "engine": "pytest", "sha256": "a" * 64,
                "status": "failed" if outcome == "failed" else "passed",
                "exit_code": 1 if outcome == "failed" else 0, "trend": "first_run",
                "cases": [{"name": "test_cmp", "status": outcome}],
                "attempts": [{
                    "case_id": cid, "name": "test_cmp", "suite": "S", "param_token": "",
                    "attempt": 1, "outcome": outcome, "duration_ms": 50, "ordinal": 1,
                    "error_kind": "AssertionError" if outcome == "failed" else "",
                }],
            }],
        }
        raw = json.dumps(rep).encode("utf-8")
        rid = f"{ts}-{hashlib.sha256(raw).hexdigest()[:20]}"
        store = tmp_path / ".synapse/runtime/qa"
        store.mkdir(parents=True, exist_ok=True)
        (store / f"{rid}.json").write_bytes(raw)
        qa_history.record_run(tmp_path, rep, rid, hashlib.sha256(raw).hexdigest())

    # 5 dev failures + 5 staging passes => must stay insufficient in BOTH plan and history views
    for i in range(5):
        _seed(i, "dev", "rev-1", "failed")
        _seed(10 + i, "staging", "rev-1", "passed")
    plan_mixed = qa.plan(tmp_path, ["tests/test_cmp.py"], [])
    hist_mixed = qa.history(tmp_path)
    assert plan_mixed[0]["cases"][0]["stability"] == "insufficient"
    assert all(c["state"] == "insufficient" for c in hist_mixed["cases"])

    # Unbound / dirty revisions are rejected as incomparable
    dirty_cohort = qa_stability.select_comparable_cohort(
        [{"case_id": cid, "project": proj, "env": "dev", "revision": "abc123-dirty", "trust": "local", "outcome": "failed"}],
        case_id=cid, project=proj,
    )
    assert dirty_cohort.accepted is False and dirty_cohort.reason == "unbound_or_dirty_revision"

    # 10 comparable trials in one (env="ci", rev="rev-2") cohort follow M4 exactly
    seq = ["passed", "failed", "passed", "failed", "passed", "passed", "passed", "passed", "passed", "passed"]
    for i, outcome in enumerate(seq):
        _seed(100 + i, "ci", "rev-2", outcome)
    plan_ci = qa.plan(tmp_path, ["tests/test_cmp.py"], [], env="ci")
    hist_ci = qa.history(tmp_path, env="ci")
    assert plan_ci[0]["cases"][0]["stability"] == "suspected_flaky"
    assert hist_ci["cases"][0]["state"] == "suspected_flaky"


def test_m22_positive_mandatory_floor_and_full_default(tmp_path: Path) -> None:
    from dataclasses import FrozenInstanceError
    from tools.orchestration import qa_policy

    for name in ("test_smoke.py", "test_recovery.py", "test_contract.py", "test_perm.py", "test_sev.py", "test_opt_hit.py", "test_opt_skip.py"):
        sample(tmp_path, name, f"def {name[:-3]}() -> None: assert True")
    all_files = [
        "tests/test_smoke.py",
        "tests/test_recovery.py",
        "tests/test_contract.py",
        "tests/test_perm.py",
        "tests/test_sev.py",
        "tests/test_opt_hit.py",
        "tests/test_opt_skip.py",
    ]
    pol = qa_policy.RegressionFloorPolicy(
        project="proj-a",
        env="staging",
        role="qa",
        candidate_sha="sha22",
        budget_ms=1000,
        smoke_tests=("tests/test_smoke.py",),
        recovery_tests=("tests/test_recovery.py",),
        contract_consumers=("tests/test_contract.py",),
        permission_tests=("tests/test_perm.py",),
        high_severity_failures=("tests/test_sev.py",),
        changed_permissions=True,
    )
    with pytest.raises(FrozenInstanceError):
        pol.role = "mut"  # type: ignore[misc]

    # Default keeps full run even when all floor metadata is present
    dec_default = qa_policy.evaluate_regression_floor(
        pol,
        all_files,
        durations_ms={f: 100 for f in all_files},
        impact_set={"fallback_full_suite": False, "selected_tests": ["tests/test_opt_hit.py"]},
    )
    assert dec_default.full_suite_enforced is True
    assert dec_default.excluded_files == ()
    assert dec_default.required == 5
    assert dec_default.candidate_sha == "sha22"
    assert len(dec_default.evidence_digest) == 64
    with pytest.raises(FrozenInstanceError):
        dec_default.status = "mut"  # type: ignore[misc]

    # Explicit opt-in reduction retains all 5 mandatory + impacted optional, excludes untouched optional
    dec_red = qa_policy.evaluate_regression_floor(
        pol,
        all_files,
        durations_ms={f: 100 for f in all_files},
        impact_set={"fallback_full_suite": False, "selected_tests": ["tests/test_opt_hit.py"]},
        allow_reduction=True,
    )
    assert dec_red.full_suite_enforced is False
    assert dec_red.reduction_blocked is False
    assert dec_red.mandatory_files == tuple(sorted([
        "tests/test_smoke.py", "tests/test_recovery.py", "tests/test_contract.py",
        "tests/test_perm.py", "tests/test_sev.py",
    ]))
    assert dec_red.optional_files == ("tests/test_opt_hit.py",)
    assert dec_red.excluded_files == ("tests/test_opt_skip.py",)
    assert dec_red.pinned_reasons["tests/test_perm.py"] == ("changed_permission",)
    assert dec_red.pinned_reasons["tests/test_smoke.py"] == ("smoke",)
    assert dec_red.pinned_reasons["tests/test_recovery.py"] == ("recovery",)
    assert dec_red.pinned_reasons["tests/test_contract.py"] == ("contract_consumer",)
    assert dec_red.pinned_reasons["tests/test_sev.py"] == ("high_severity_failure",)
    assert dec_red.status == "scoped"

    # changed_permissions=False does not pin permission_tests automatically
    pol_no_perm = qa_policy.RegressionFloorPolicy(
        project="proj-a", env="staging", role="qa", candidate_sha="sha22",
        permission_tests=("tests/test_perm.py",), changed_permissions=False,
    )
    dec_np = qa_policy.evaluate_regression_floor(pol_no_perm, ["tests/test_perm.py"], impact_set={"fallback_full_suite": False, "selected_tests": []}, allow_reduction=True)
    assert dec_np.mandatory_files == ()
    assert dec_np.excluded_files == ("tests/test_perm.py",)

    # qa_platform.plan_regression_scope defaults to full suite and changed_permissions=False
    scoped = qa.plan_regression_scope(
        tmp_path, ["tests"], ["tests/test_opt_hit.py"],
        env="staging", role="qa", candidate_sha="sha22", budget_ms=1000,
        floor_inputs={"smoke_tests": ["tests/test_smoke.py"], "high_severity_failures": ["tests/test_sev.py"], "permission_tests": ["tests/test_perm.py"]},
        durations_ms={f: 100 for f in all_files},
    )
    assert scoped["floor"]["full_suite_enforced"] is True
    assert scoped["floor"]["required"] == 2
    assert "tests/test_perm.py" not in scoped["floor"]["mandatory_files"]
    assert len(scoped["ordered_plan"]) == 7
    assert scoped["candidate_sha"] == "sha22"
    assert len(scoped["evidence_digest"]) == 64


def test_m22_negative_missing_role_env_or_fallback_blocks_reduction() -> None:
    from tools.orchestration import qa_policy

    files = ["tests/test_a.py", "tests/test_b.py"]
    no_role = qa_policy.RegressionFloorPolicy(project="p", env="staging", role="", candidate_sha="s1", smoke_tests=("tests/test_a.py",))
    dec_role = qa_policy.evaluate_regression_floor(no_role, files, impact_set={"fallback_full_suite": False, "selected_tests": []}, allow_reduction=True)
    assert dec_role.reduction_blocked is True
    assert dec_role.full_suite_enforced is True
    assert "missing_role" in dec_role.block_reasons
    assert dec_role.excluded_files == ()

    no_env = qa_policy.RegressionFloorPolicy(project="p", env="", role="qa", candidate_sha="s1", smoke_tests=("tests/test_a.py",))
    dec_env = qa_policy.evaluate_regression_floor(no_env, files, impact_set={"fallback_full_suite": False, "selected_tests": []}, allow_reduction=True)
    assert dec_env.reduction_blocked is True
    assert "missing_env" in dec_env.block_reasons

    full_ok = qa_policy.RegressionFloorPolicy(project="p", env="ci", role="qa", candidate_sha="s1", smoke_tests=("tests/test_a.py",))
    dec_fb = qa_policy.evaluate_regression_floor(full_ok, files, impact_set={"fallback_full_suite": True, "fallback_reason": "missing_graph"}, allow_reduction=True)
    assert dec_fb.reduction_blocked is True
    assert dec_fb.full_suite_enforced is True
    assert "impact_fallback:missing_graph" in dec_fb.block_reasons


def test_m22_boundary_overbudget_and_zero_budget_keep_mandatory_floor() -> None:
    from tools.orchestration import qa_policy

    files = ["tests/test_m1.py", "tests/test_m2.py", "tests/test_opt.py"]
    pol_over = qa_policy.RegressionFloorPolicy(
        project="p", env="ci", role="qa", candidate_sha="b1", budget_ms=250,
        smoke_tests=("tests/test_m1.py",), recovery_tests=("tests/test_m2.py",),
    )
    dec_over = qa_policy.evaluate_regression_floor(
        pol_over, files,
        durations_ms={"tests/test_m1.py": 200, "tests/test_m2.py": 150, "tests/test_opt.py": 50},
        impact_set={"fallback_full_suite": False, "selected_tests": ["tests/test_opt.py"]},
        allow_reduction=True,
    )
    assert dec_over.mandatory_files == ("tests/test_m1.py", "tests/test_m2.py")
    assert dec_over.budget_overrun is True
    assert dec_over.mandatory_duration_ms == 350
    assert dec_over.overrun_ms == 100
    assert dec_over.status == "overrun"
    assert dec_over.optional_files == ()

    pol_zero = qa_policy.RegressionFloorPolicy(
        project="p", env="ci", role="qa", candidate_sha="b1", budget_ms=0,
        smoke_tests=("tests/test_m1.py",),
    )
    dec_zero = qa_policy.evaluate_regression_floor(
        pol_zero, files,
        durations_ms={"tests/test_m1.py": 100, "tests/test_m2.py": 100, "tests/test_opt.py": 100},
        impact_set={"fallback_full_suite": False, "selected_tests": []},
        allow_reduction=True,
    )
    assert dec_zero.status == "blocked_zero_budget"
    assert dec_zero.reduction_blocked is True
    assert dec_zero.budget_overrun is True
    assert "zero_budget" in dec_zero.block_reasons
    assert dec_zero.mandatory_files == ("tests/test_m1.py",)

    # Empty candidate set keeps zero required and valid digest
    dec_empty = qa_policy.evaluate_regression_floor(pol_over, [], allow_reduction=False)
    assert dec_empty.required == 0
    assert dec_empty.mandatory_files == ()
    assert len(dec_empty.evidence_digest) == 64


def test_m22_resilience_digest_binding_and_negative_budget(tmp_path: Path) -> None:
    from tools.orchestration import qa_policy

    files = ["tests/test_a.py"]
    p1 = qa_policy.RegressionFloorPolicy(project="p", env="ci", role="qa", candidate_sha="c1", budget_ms=500, smoke_tests=("tests/test_a.py",))
    p2 = qa_policy.RegressionFloorPolicy(project="p", env="ci", role="qa", candidate_sha="c2", budget_ms=500, smoke_tests=("tests/test_a.py",))
    p3 = qa_policy.RegressionFloorPolicy(project="p", env="staging", role="qa", candidate_sha="c1", budget_ms=500, smoke_tests=("tests/test_a.py",))
    d1 = qa_policy.evaluate_regression_floor(p1, files)
    d2 = qa_policy.evaluate_regression_floor(p2, files)
    d3 = qa_policy.evaluate_regression_floor(p3, files)
    assert len({d1.evidence_digest, d2.evidence_digest, d3.evidence_digest}) == 3

    p_neg = qa_policy.RegressionFloorPolicy(project="p", env="ci", role="qa", candidate_sha="c1", budget_ms=-10, smoke_tests=("tests/test_a.py",))
    d_neg = qa_policy.evaluate_regression_floor(p_neg, files, allow_reduction=True)
    assert d_neg.status == "blocked_zero_budget"
    assert d_neg.reduction_blocked is True

    sample(tmp_path, "test_a.py", "def test_a() -> None: assert True")
    res = qa.plan_regression_scope(tmp_path, ["tests"], [], env="ci", role="qa", candidate_sha="c1", allow_reduction=True)
    assert res["impact"]["status"] == "no_changes"
    assert res["floor"]["full_suite_enforced"] is False
    assert res["selected_files"] == []
    assert res["ordered_plan"] == []

