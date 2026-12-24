# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Acceptance contract for zero-duplicate /solo evidence ingestion into shared QA history."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from tools.orchestration import solo_phase_certifier as spc
from tools.orchestration import qa_history, qa_stability, qa_workflow_bridge as br


def _require_m5c() -> None:
    assert hasattr(spc, "SoloObservation"), "solo_phase_certifier.SoloObservation not implemented yet"
    assert hasattr(spc, "SOLO_EXCLUDED_PHASES"), "solo_phase_certifier.SOLO_EXCLUDED_PHASES not implemented yet"
    assert hasattr(spc, "ingest_solo_observation"), "solo_phase_certifier.ingest_solo_observation not implemented yet"


def test_positive_ingest_pytest_and_playwright_once_and_replay_idempotent(tmp_path: Path) -> None:
    _require_m5c()
    pytest_xml = (
        '<testsuite tests="2">'
        '<testcase classname="tests.test_calc.TestCalc" name="test_add[v1]" time="0.05"/>'
        '<testcase classname="tests.test_calc.TestCalc" name="test_add[v2]" time="0.08"/>'
        '</testsuite>'
    ).encode("utf-8")
    pw_xml = (
        '<testsuites><testsuite name="chromium" tests="1">'
        '<testcase name="checkout flow" time="0.25"/>'
        '</testsuite></testsuites>'
    ).encode("utf-8")
    pw_file = tmp_path / "pw.xml"
    pw_file.write_bytes(pw_xml)

    obs1, info1 = spc.ingest_solo_observation(
        str(tmp_path), milestone="M5C", phase="green", receipt_digest="rcpt_py_001",
        test_cmd="python -m pytest -q tests/test_calc.py", junit_bytes=pytest_xml,
        engine="pytest", file_path="tests/test_calc.py", exit_code=0,
        env="linux", revision="rev1", started_ns=1700000000000006000,
    )
    obs2, info2 = spc.ingest_solo_observation(
        str(tmp_path), milestone="M5C", phase="green", receipt_digest="rcpt_py_001",
        test_cmd="python -m pytest -q tests/test_calc.py", junit_bytes=pytest_xml,
        engine="pytest", file_path="tests/test_calc.py", exit_code=0,
        env="linux", revision="rev1", started_ns=1700000000000006000,
    )
    assert isinstance(obs1, spc.SoloObservation)
    assert obs1.imported is True and obs1.milestone == "M5C" and obs1.phase == "green"
    assert obs1.receipt_digest == "rcpt_py_001"
    assert obs1.run_id == obs2.run_id
    assert info1["duplicate"] is False and info2["duplicate"] is True
    assert info1["runner_invocations"] == 0 and br.get_runner_invocations() == 0
    with pytest.raises(FrozenInstanceError):
        obs1.imported = False  # type: ignore[misc]

    obs_pw, info_pw = spc.ingest_solo_observation(
        str(tmp_path), milestone="M5C", phase="green", receipt_digest="rcpt_pw_001",
        test_cmd="npx playwright test tests/checkout.spec.ts", junit_xml_path=str(pw_file),
        engine="playwright", file_path="tests/checkout.spec.ts", exit_code=0,
        env="linux", revision="rev1", started_ns=1700000000000006001,
    )
    assert obs_pw.imported is True and info_pw["runner_invocations"] == 0

    rows = qa_history.load_attempts(tmp_path)
    assert len(rows) == 3
    assert len({r["case_id"] for r in rows}) == 3


def test_negative_excluded_phases_and_corrupt_or_missing_artifacts(tmp_path: Path) -> None:
    _require_m5c()
    assert {"red", "mutation", "control", "diagnostic"}.issubset(spc.SOLO_EXCLUDED_PHASES)
    fail_xml = (
        '<testsuite tests="1" failures="1">'
        '<testcase classname="T" name="test_expected_fail" time="0.01"><failure type="AssertionError">expected</failure></testcase>'
        '</testsuite>'
    ).encode("utf-8")

    # Excluded phases (red, mutation, control, diagnostic) never pollute product stats
    for idx, phase in enumerate(("red", "mutation", "control", "diagnostic")):
        obs, info = spc.ingest_solo_observation(
            str(tmp_path), milestone="M5C", phase=phase, receipt_digest=f"rcpt_{phase}",
            test_cmd="python -m pytest -q tests/test_x.py", junit_bytes=fail_xml,
            engine="pytest", file_path="tests/test_x.py", exit_code=1,
            env="linux", revision="rev1", started_ns=1700000000000006100 + idx,
        )
        assert obs.imported is True and info["excluded_from_product_stats"] is True

    assert qa_history.load_attempts(tmp_path, include_excluded=False) == []
    assert qa_stability.summarize_stability(qa_history.load_attempts(tmp_path, include_excluded=True)) == {}
    assert len(qa_history.load_attempts(tmp_path, include_excluded=True)) == 4

    # Missing artifact records explicit evidence gap and never turns into pass
    obs_miss, info_miss = spc.ingest_solo_observation(
        str(tmp_path), milestone="M5C", phase="green", receipt_digest="rcpt_miss",
        test_cmd="python -m pytest -q tests/test_x.py", junit_xml_path=str(tmp_path / "nope.xml"),
    )
    assert obs_miss.imported is False and obs_miss.run_id == ""
    assert info_miss["evidence_gap"] == "missing_structured_junit_artifact"
    assert info_miss["runner_invocations"] == 0

    # Corrupt XML records explicit evidence gap and never imports as passed
    obs_bad, info_bad = spc.ingest_solo_observation(
        str(tmp_path), milestone="M5C", phase="green", receipt_digest="rcpt_bad",
        test_cmd="python -m pytest -q tests/test_x.py", junit_bytes=b"<testsuite><broken",
    )
    assert obs_bad.imported is False and obs_bad.run_id == ""
    assert info_bad["evidence_gap"] == "incomplete_evidence"


def test_boundary_certify_green_records_once_and_handles_missing_junit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _require_m5c()

    app_file = tmp_path / "calc.py"
    app_file.write_text("def add(a: int, b: int) -> int:\n    return 0\n", encoding="utf-8")
    test_file = tmp_path / "tests" / "test_demo.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text(
        "import calc\n\ndef test_demo() -> None:\n    assert calc.add(2, 3) == 5\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(spc, "_resolve_git_head", lambda _wd: "a" * 40)

    real_adapter = spc.resolve_test_adapter("python -m pytest -q tests/test_demo.py")

    class FakeRedAdapter:
        name = "pytest"
        def execute(self, cmd: str, cwd: str | None = None, timeout: float = 120.0) -> tuple[int, str]:
            return 1, "FAILED tests/test_demo.py::test_demo - AssertionError: assert 0 == 5"
        def check_tautology(self, output: str, test_cmd: str = "") -> tuple[bool, str]:
            return real_adapter.check_tautology(output, test_cmd=test_cmd)

    monkeypatch.setattr(spc, "resolve_test_adapter", lambda *a, **kw: FakeRedAdapter())
    receipt_file = tmp_path / "reports/solo_receipts/M1_red.json"
    red_res = spc.certify_red_phase(
        test_cmd="python -m pytest -q tests/test_demo.py",
        receipt_path=str(receipt_file),
        cwd=str(tmp_path),
        milestone_id="M1",
    )
    assert red_res["status"] == "CERTIFIED_RED"

    junit_path = tmp_path / "green.xml"
    invocations: list[str] = []

    class FakeAdapter:
        name = "pytest"
        def execute(self, cmd: str, cwd: str | None = None, timeout: float = 120.0) -> tuple[int, str]:
            invocations.append(cmd)
            junit_path.write_text('<testsuite tests="1"><testcase classname="test_demo" name="test_demo" time="0.02"/></testsuite>', encoding="utf-8")
            return 0, "1 passed"

    monkeypatch.setattr(spc, "resolve_test_adapter", lambda *a, **kw: FakeAdapter())
    # With JUnit artifact: exactly ONE runner invocation and ONE imported history entry
    green_res = spc.certify_green_phase(
        test_cmd="python -m pytest -q tests/test_demo.py",
        receipt_path=str(receipt_file),
        cwd=str(tmp_path),
        sandbox_mode="host",
        milestone_id="M1",
        junit_xml_path=str(junit_path),
    )
    assert green_res["status"] == "CERTIFIED_GREEN"
    assert len(invocations) == 1
    assert green_res["qa_observation"]["imported"] is True
    assert green_res["qa_observation"]["milestone"] == "M1"
    assert green_res["qa_observation"]["phase"] == "green"
    assert len(qa_history.load_attempts(tmp_path)) == 1

    # Without JUnit artifact: still certifies green, records explicit gap, ZERO extra run
    green_no_xml = spc.certify_green_phase(
        test_cmd="python -m pytest -q tests/test_demo.py",
        receipt_path=str(receipt_file),
        cwd=str(tmp_path),
        sandbox_mode="host",
        milestone_id="M1",
    )
    assert green_no_xml["status"] == "CERTIFIED_GREEN"
    assert len(invocations) == 2
    assert green_no_xml["qa_observation"]["imported"] is False
    assert green_no_xml["qa_observation"]["evidence_gap"] == "missing_structured_junit_artifact"


def test_resilience_detects_junit_path_in_command_and_env(tmp_path: Path) -> None:
    _require_m5c()
    assert spc._detect_junit_xml_path("pytest -q --junitxml=out.xml tests/a.py", str(tmp_path), None) == str(tmp_path / "out.xml")
    assert spc._detect_junit_xml_path("pytest -q tests/a.py", str(tmp_path), str(tmp_path / "explicit.xml")) == str(tmp_path / "explicit.xml")
    assert spc._detect_junit_xml_path("pytest -q tests/a.py", str(tmp_path), None) is None

    # Infer test file helper ignores flags and nodeids with :: and falls back by engine
    assert spc._infer_solo_test_file("pytest -q tests/test_calc.py::test_one tests/test_real.py", "pytest") == "tests/test_real.py"
    assert spc._infer_solo_test_file("pytest -q", "pytest") == "tests/solo_suite.py"
    assert spc._infer_solo_test_file("npx playwright test", "playwright") == "tests/solo_suite.spec.ts"

    # Skipped test produces status='blocked' WITH attempts -> still imported (NOT dropped as corrupt), and persists .identity.key (Wave W2-01 parity)
    skip_xml = b'<testsuite tests="1" skipped="1"><testcase classname="T" name="test_skip"><skipped/></testcase></testsuite>'
    obs_sk, info_sk = spc.ingest_solo_observation(
        str(tmp_path), milestone="M5C", phase="green", receipt_digest="rcpt_sk",
        test_cmd="python -m pytest -q tests/test_skip.py", junit_bytes=skip_xml,
        engine="pytest", file_path="tests/test_skip.py", exit_code=0,
        env="linux", revision="rev1", started_ns=1700000000000006900,
    )
    assert obs_sk.imported is True
    assert info_sk["evidence_gap"] == ""
    assert (tmp_path / ".synapse/runtime/qa/.identity.key").is_file()

    # Ingesting passing XML preserves exit_code=0 in report (kills exit_code=0 -> 1 mutant)
    pass_xml = b'<testsuite tests="1"><testcase classname="T" name="test_ok" time="0.01"/></testsuite>'
    obs_ok, _ = spc.ingest_solo_observation(
        str(tmp_path), milestone="M5C", phase="green", receipt_digest="rcpt_ok_code",
        test_cmd="python -m pytest -q tests/test_ok.py", junit_bytes=pass_xml,
        engine="pytest", file_path="tests/test_ok.py", started_ns=1700000000000006950,
    )
    assert obs_ok.imported is True
    from tools.orchestration import qa_platform
    assert qa_platform.review(tmp_path, obs_ok.run_id)["status"] == "passed"
    assert qa_platform.review(tmp_path, obs_ok.run_id)["results"][0]["exit_code"] == 0


def test_tc30_m23n_certify_green_phase_simplified_parity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """TC-30 (M23N): certify_green_phase stays <= 100 lines with unchanged receipt/exit/idempotency parity."""
    import inspect

    _require_m5c()
    assert len(inspect.getsourcelines(spc.certify_green_phase)[0]) <= 100

    # 1. Missing red receipt
    miss = spc.certify_green_phase(
        test_cmd="python -m pytest -q tests/test_demo.py",
        receipt_path=str(tmp_path / "missing_red.json"),
        cwd=str(tmp_path),
        sandbox_mode="host",
    )
    assert miss["status"] == "MISSING_RED_RECEIPT" and miss["passed"] is False

    # Seed valid red receipt
    app_file = tmp_path / "calc.py"
    app_file.write_text("def add(a: int, b: int) -> int:\n    return 0\n", encoding="utf-8")
    test_file = tmp_path / "tests" / "test_demo.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("import calc\n\ndef test_demo() -> None:\n    assert calc.add(2, 3) == 5\n", encoding="utf-8")
    monkeypatch.setattr(spc, "_resolve_git_head", lambda _wd: "b" * 40)
    real_adapter = spc.resolve_test_adapter("python -m pytest -q tests/test_demo.py")

    class _RedAdapter:
        name = "pytest"
        def execute(self, cmd: str, cwd: str | None = None, timeout: float = 120.0) -> tuple[int, str]:
            return 1, "FAILED tests/test_demo.py::test_demo - AssertionError: assert 0 == 5"
        def check_tautology(self, output: str, test_cmd: str = "") -> tuple[bool, str]:
            return real_adapter.check_tautology(output, test_cmd=test_cmd)

    monkeypatch.setattr(spc, "resolve_test_adapter", lambda *a, **kw: _RedAdapter())
    rcpt = tmp_path / "reports/solo_receipts/M23N_red.json"
    assert spc.certify_red_phase(
        test_cmd="python -m pytest -q tests/test_demo.py", receipt_path=str(rcpt), cwd=str(tmp_path), milestone_id="M23N"
    )["status"] == "CERTIFIED_RED"

    # 2. Mismatched command rejected
    mismatch = spc.certify_green_phase(
        test_cmd="python -m pytest -q tests/test_other.py", receipt_path=str(rcpt), cwd=str(tmp_path), sandbox_mode="host"
    )
    assert mismatch["status"] == "COMMAND_MISMATCH_REJECTED" and mismatch["passed"] is False

    # 3. Failed green run returns GREEN_FAILED and exit_code=1
    class _FailGreen:
        name = "pytest"
        def execute(self, cmd: str, cwd: str | None = None, timeout: float = 120.0) -> tuple[int, str]:
            return 1, "FAILED tests/test_demo.py::test_demo"

    monkeypatch.setattr(spc, "resolve_test_adapter", lambda *a, **kw: _FailGreen())
    gf = spc.certify_green_phase(
        test_cmd="python -m pytest -q tests/test_demo.py", receipt_path=str(rcpt), cwd=str(tmp_path), sandbox_mode="host"
    )
    assert gf["status"] == "GREEN_FAILED" and gf["exit_code"] == 1 and gf["passed"] is False

    # 4. Passing green run with JUnit certifies once and replay is idempotent
    junit_path = tmp_path / "green_tc30.xml"
    class _PassGreen:
        name = "pytest"
        def execute(self, cmd: str, cwd: str | None = None, timeout: float = 120.0) -> tuple[int, str]:
            junit_path.write_text('<testsuite tests="1"><testcase classname="test_demo" name="test_demo" time="0.01"/></testsuite>', encoding="utf-8")
            return 0, "1 passed"

    monkeypatch.setattr(spc, "resolve_test_adapter", lambda *a, **kw: _PassGreen())
    gp = spc.certify_green_phase(
        test_cmd="python -m pytest -q tests/test_demo.py", receipt_path=str(rcpt), cwd=str(tmp_path),
        sandbox_mode="host", milestone_id="M23N", junit_xml_path=str(junit_path),
    )
    assert gp["status"] == "CERTIFIED_GREEN" and gp["qa_observation"]["imported"] is True
    assert len(qa_history.load_attempts(tmp_path)) == 1
