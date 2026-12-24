# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Acceptance contract for normalized runner evidence."""
from pathlib import Path
from typing import Any

import pytest


def summarize(xml: bytes, code: int = 0) -> dict[str, Any]:
    from tools.orchestration.qa_evidence import summarize as parse
    return parse(xml, code)


def test_positive_nominal_stores_only_test_identity() -> None:
    xml = b'<testsuites><testsuite tests="1"><testcase name="test_cart[private]"><system-out>raw output</system-out></testcase></testsuite></testsuites>'
    result = summarize(xml)
    assert result == {"status": "passed", "cases": [{"name": "test_cart", "status": "passed"}]}


@pytest.mark.parametrize("tag", ["error", "failure"])
@pytest.mark.parametrize("code", [0, 1])
def test_negative_failure_always_wins_over_exit_code(tag: str, code: int) -> None:
    xml = f'<testsuite><testcase name="login"><{tag}>private</{tag}></testcase></testsuite>'
    assert summarize(xml.encode(), code) == {"status": "failed", "cases": [{"name": "login", "status": "failed"}]}


@pytest.mark.parametrize("xml", [
    b"", b"<", b"<testsuites/>", b'<testsuite><testcase/></testsuite>',
    b'<!DOCTYPE tag><testsuite><testcase name="case"/></testsuite>',
    b'<other><testcase name="x"/></other>',
    b'<testsuite errors="1"><testcase name="x"/></testsuite>',
    b'<testsuite failures="1"><testcase name="x"/></testsuite>',
    b'<testsuites tests="3"><testsuite><testcase name="x"/></testsuite></testsuites>',
    b'<testsuite tests="bad"><testcase name="x"/></testsuite>',
    b'<testsuite tests="0"><testcase name="x"/></testsuite>',
    b'<testsuite skipped="1"><testcase name="x"/></testsuite>',
    b'<testsuite><testcase name="x"><unknown/></testcase></testsuite>',
    b'<testsuites><testcase name="x"/></testsuites>',
    b'<testsuite><failure/><testcase name="x"/></testsuite>',
    b'<testsuite><testcase name="x"/><system-out><error/></system-out></testsuite>',
    b'<testsuite><testcase name="  "/></testsuite>',
])
def test_boundary_empty_invalid_or_inconsistent_report(xml: bytes) -> None:
    assert summarize(xml)["status"] == "blocked"


def test_integration_nonzero_process_and_skips_never_pass() -> None:
    case = '<testcase name="a"/>'
    assert summarize(f"<testsuite>{case}</testsuite>".encode(), 2)["status"] == "blocked"
    report = f'<testsuite>{case}<testcase name="b"><skipped/></testcase></testsuite>'
    result = summarize(report.encode())
    assert result["status"] == "blocked"
    assert [row["status"] for row in result["cases"]] == ["passed", "skipped"]


def test_resilience_failure_visible_alongside_skips() -> None:
    result = summarize(b'<testsuite><testcase name="one"><skipped/></testcase><testcase name="two"><failure/></testcase></testsuite>')
    assert result["status"] == "failed"
    assert [case["name"] for case in result["cases"]] == ["one", "two"]


# ---------------------------------------------------------------------------
# M2: Per-case attempt extraction, timing, retries, and privacy redaction
# ---------------------------------------------------------------------------


def _qa_evidence_mod() -> Any:
    from tools.orchestration import qa_evidence

    assert hasattr(qa_evidence, "extract_attempts"), "qa_evidence.extract_attempts not implemented yet"
    assert hasattr(qa_evidence, "to_case_attempts"), "qa_evidence.to_case_attempts not implemented yet"
    assert hasattr(qa_evidence, "CaseAttempt"), "qa_evidence.CaseAttempt not implemented yet"
    assert hasattr(qa_evidence, "MAX_XML_BYTES"), "qa_evidence.MAX_XML_BYTES not implemented yet"
    return qa_evidence


def test_positive_extract_attempts_pytest_and_playwright_fixtures() -> None:
    import json
    from dataclasses import FrozenInstanceError, asdict

    ev = _qa_evidence_mod()
    secret = b"m2-secret-key-001"
    canary_1 = "CANARY_PARAM_ALPHA_111"
    canary_2 = "CANARY_PARAM_BETA_222"
    msg_canary = "CANARY_FAILURE_SECRET_MSG_333"

    pytest_xml = (
        '<testsuites><testsuite name="pytest" tests="5" failures="1" errors="0" skipped="0">'
        f'<testcase classname="tests.test_tax.TestTax" name="test_tax[{canary_1}]" time="0.25"/>'
        f'<testcase classname="tests.test_tax.TestTax" name="test_tax[{canary_2}]" time="1.5"/>'
        '<testcase classname="tests.test_tax.TestBilling" name="test_same"/>'
        f'<testcase classname="tests.test_tax.TestTax" name="test_same" time="0.1"><failure type="AssertionError">{msg_canary}</failure></testcase>'
        '<testcase classname="tests.test_tax.TestTax" name="test_same" time="0.05"/>'
        '</testsuite></testsuites>'
    ).encode("utf-8")

    res = ev.extract_attempts(
        pytest_xml,
        0,
        project="shop",
        engine="pytest",
        file_path="tests/test_tax.py",
        secret=secret,
    )
    assert res["status"] == "failed"
    raw_json = json.dumps(res)
    assert canary_1 not in raw_json
    assert canary_2 not in raw_json
    assert msg_canary not in raw_json
    attempts = res["attempts"]
    assert len(attempts) == 5
    # Two same-name parameterized cases have distinct opaque case_ids
    assert attempts[0]["case_id"] != attempts[1]["case_id"]
    assert attempts[0]["duration_ms"] == 250
    assert attempts[1]["duration_ms"] == 1500
    # Missing time preserved as None
    assert attempts[2]["duration_ms"] is None
    # Identical label across different suites has distinct case_id
    assert attempts[2]["case_id"] != attempts[3]["case_id"]
    # Retry preserved as attempt 1 failed + attempt 2 passed, same case_id
    assert attempts[3]["case_id"] == attempts[4]["case_id"]
    assert attempts[3]["attempt"] == 1 and attempts[3]["outcome"] == "failed"
    assert attempts[3]["error_kind"] == "AssertionError"
    assert attempts[4]["attempt"] == 2 and attempts[4]["outcome"] == "passed"
    assert attempts[4]["error_kind"] == ""
    assert res["cases"][0] == {"name": "test_tax", "status": "passed"}

    typed = ev.to_case_attempts(attempts)
    assert len(typed) == 5
    assert isinstance(typed[0], ev.CaseAttempt)
    assert asdict(typed[0]) == {
        "case_id": attempts[0]["case_id"],
        "attempt": 1,
        "outcome": "passed",
        "duration_ms": 250,
    }
    with pytest.raises(FrozenInstanceError):
        typed[0].outcome = "failed"  # type: ignore[misc]

    # Playwright nested suites with flakyFailure retry marker
    pw_xml = (
        '<testsuites name="pw" tests="3">'
        '<testsuite name="chromium" tests="3">'
        '<testsuite name="Checkout" tests="2">'
        '<testcase name="submits order" time="0.4">'
        f'<flakyFailure type="TimeoutError">{msg_canary}</flakyFailure>'
        '</testcase>'
        '<testcase name="calculates total" time="0"/>'
        '</testsuite>'
        '<testsuite name="Billing" tests="1">'
        '<testcase name="calculates total"/>'
        '</testsuite>'
        '</testsuite>'
        '</testsuites>'
    ).encode("utf-8")
    pw_res = ev.extract_attempts(
        pw_xml,
        0,
        project="shop",
        engine="playwright",
        file_path="tests/cart.spec.ts",
        secret=secret,
    )
    assert pw_res["status"] == "failed"
    assert msg_canary not in json.dumps(pw_res)
    pw_att = pw_res["attempts"]
    assert len(pw_att) == 4
    assert pw_att[0]["case_id"] == pw_att[1]["case_id"]
    assert pw_att[0]["attempt"] == 1 and pw_att[0]["outcome"] == "failed" and pw_att[0]["error_kind"] == "TimeoutError"
    assert pw_att[1]["attempt"] == 2 and pw_att[1]["outcome"] == "passed"
    assert pw_att[2]["duration_ms"] == 0
    assert pw_att[3]["duration_ms"] is None
    assert pw_att[2]["case_id"] != pw_att[3]["case_id"]


@pytest.mark.parametrize("bad_time", ["NaN", "Inf", "-Inf", "-0.5", "not-a-number", "999999999"])
def test_negative_invalid_junit_time_blocks(bad_time: str) -> None:
    ev = _qa_evidence_mod()
    xml = f'<testsuite tests="1"><testcase name="test_a" time="{bad_time}"/></testsuite>'.encode("utf-8")
    res = ev.extract_attempts(xml, 0, project="p", engine="pytest", file_path="tests/test_a.py", secret=b"s")
    assert res["status"] == "blocked"
    assert res["attempts"] == []


def test_negative_oversized_duplicate_and_nested_inconsistent_reports() -> None:
    ev = _qa_evidence_mod()
    assert ev.MAX_XML_BYTES == 8 * 1024 * 1024
    huge = b"x" * (ev.MAX_XML_BYTES + 1)
    huge_res = ev.extract_attempts(huge, 0, project="p", engine="pytest", file_path="tests/test_a.py", secret=b"s")
    assert huge_res["status"] == "blocked"
    assert huge_res["reason"] == "oversized_report"

    # Indistinguishable duplicate passing test cases without retry marker are blocked
    dup_xml = b'<testsuite tests="2"><testcase classname="S" name="test_dup"/><testcase classname="S" name="test_dup"/></testsuite>'
    dup_res = ev.extract_attempts(dup_xml, 0, project="p", engine="pytest", file_path="tests/test_a.py", secret=b"s")
    assert dup_res["status"] == "blocked"
    assert dup_res["reason"] == "duplicate_case_identity"

    # Inconsistent nested suite counts block
    nested_bad = b'<testsuites tests="3"><testsuite name="a" tests="1"><testcase name="x"/></testsuite></testsuites>'
    assert ev.extract_attempts(nested_bad, 0, project="p", engine="pytest", file_path="tests/test_a.py", secret=b"s")["status"] == "blocked"

    # Invalid/empty name and unknown child tag block
    assert ev.extract_attempts(b'<testsuite><testcase name="  "/></testsuite>', 0, project="p", engine="pytest", file_path="tests/test_a.py", secret=b"s")["status"] == "blocked"
    assert ev.extract_attempts(b'<testsuite><testcase name="x"><unknown/></testcase></testsuite>', 0, project="p", engine="pytest", file_path="tests/test_a.py", secret=b"s")["status"] == "blocked"
    # Malformed XML blocks
    assert ev.extract_attempts(b'<testsuite><broken', 0, project="p", engine="pytest", file_path="tests/test_a.py", secret=b"s")["status"] == "blocked"


def test_boundary_and_resilience_retry_markers_sanitized_error_and_execution(
    tmp_path: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pathlib import Path
    from tools.orchestration import qa_execution

    ev = _qa_evidence_mod()
    # Explicit rerunFailure and property retry markers plus unsafe error type stripped
    xml = (
        '<testsuite tests="3">'
        '<testcase name="test_rerun" time="0">'
        '<rerunFailure type="Secret Canary With Spaces!">secret</rerunFailure>'
        '</testcase>'
        '<testcase name="test_prop">'
        '<properties><property name="retry" value="1"/></properties>'
        '</testcase>'
        '<testcase name="test_prop">'
        '<properties><property name="retry" value="2"/></properties>'
        '</testcase>'
        '</testsuite>'
    ).encode("utf-8")
    res = ev.extract_attempts(xml, 0, project="p", engine="pytest", file_path="tests/test_r.py", secret=b"k")
    assert res["status"] == "failed"
    assert res["attempts"][0]["error_kind"] == ""
    assert res["attempts"][0]["attempt"] == 1 and res["attempts"][1]["attempt"] == 2
    assert res["attempts"][2]["case_id"] == res["attempts"][3]["case_id"]
    assert res["attempts"][2]["attempt"] == 1 and res["attempts"][3]["attempt"] == 2

    # Nonzero exit code with all passing attempts blocks
    ok_xml = b'<testsuite tests="1"><testcase name="test_ok" time="0.01"/></testsuite>'
    assert ev.extract_attempts(ok_xml, 2, project="p", engine="pytest", file_path="tests/test_ok.py", secret=b"k")["status"] == "blocked"

    # Legacy summarize output remains identical
    assert summarize(ok_xml, 0) == {"status": "passed", "cases": [{"name": "test_ok", "status": "passed"}]}

    # qa_execution.run_file extracts attempts before deleting temp XML and separates runner_duration_ms
    root = Path(tmp_path)
    test_file = root / "tests" / "test_sample.py"
    test_file.parent.mkdir()
    test_file.write_text("def test_sample() -> None: assert True\n", encoding="utf-8")
    item = {"path": "tests/test_sample.py", "engine": "pytest", "sha256": qa_execution.digest(test_file)}
    seen_reports: list[Path] = []

    def fake_invoke(argv: list[str], cwd: Path, env: dict[str, str], timeout: int) -> int:
        junit_arg = next(a for a in argv if a.startswith("--junitxml="))
        report = Path(junit_arg.split("=", 1)[1])
        seen_reports.append(report)
        report.write_text('<testsuite tests="1"><testcase classname="test_sample" name="test_sample[p1]" time="0.125"/></testsuite>', encoding="utf-8")
        return 0

    ticks = iter([10.0, 10.25])
    monkeypatch.setattr(qa_execution.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(qa_execution, "invoke", fake_invoke)
    run_res = qa_execution.run_file(root, item, 30, project_id="proj-m2", secret=b"m2-key-a")
    assert run_res["status"] == "passed"
    assert run_res["cases"] == [{"name": "test_sample", "status": "passed"}]
    assert len(run_res["attempts"]) == 1
    assert run_res["attempts"][0]["duration_ms"] == 125
    assert run_res["runner_duration_ms"] == 250
    assert not seen_reports[0].exists()
    assert not (root / ".synapse").exists()

    # Different explicit secrets change param_token, and omitted secret stays read-only
    ticks_2 = iter([20.0, 20.05])
    monkeypatch.setattr(qa_execution.time, "monotonic", lambda: next(ticks_2))
    run_res_b = qa_execution.run_file(root, item, 30, project_id="proj-m2", secret=b"m2-key-b")
    assert run_res_b["attempts"][0]["param_token"] != run_res["attempts"][0]["param_token"]
    ticks_3 = iter([30.0, 30.05])
    monkeypatch.setattr(qa_execution.time, "monotonic", lambda: next(ticks_3))
    run_res_default = qa_execution.run_file(root, item, 30)
    assert run_res_default["status"] == "passed"
    assert not (root / ".synapse").exists()

    # Missing XML report is blocked with explicit reason
    monkeypatch.setattr(qa_execution, "invoke", lambda *args, **kwargs: 0)
    ticks_4 = iter([40.0, 40.01])
    monkeypatch.setattr(qa_execution.time, "monotonic", lambda: next(ticks_4))
    missing_res = qa_execution.run_file(root, item, 30)
    assert missing_res["status"] == "blocked"
    assert missing_res["reason"] == "missing_or_oversized_report"


def test_tc28_m23l_extract_attempts_helper_decomposition_and_limit() -> None:
    """TC-28 (M23L): extract_attempts stays <= 100 lines preserving both runner contracts."""
    import ast
    from pathlib import Path

    tree = ast.parse(Path("tools/orchestration/qa_evidence.py").read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "extract_attempts")
    span = (fn.end_lineno or fn.lineno) - fn.lineno + 1
    assert span <= 100, f"extract_attempts still oversized: {span} lines"


def test_w2_01_identity_secret_parity_and_repeat_index(tmp_path: Path) -> None:
    """W2-01 (RC-005, RC-006): positive, negative, boundary, resilience checks for secret parity and repeat_index."""
    from tools.orchestration import qa_case, qa_evidence as ev, solo_phase_certifier as spc

    # Positive: /solo ingestion creates .identity.key and matches qa_platform secret parity
    proj = qa_case.canonical_project_id(tmp_path)
    xml_param = b'<testsuite tests="1"><testcase classname="test_p" name="test_p[secret_val_1]" time="0.05"/></testsuite>'
    obs, payload = spc.ingest_solo_observation(
        str(tmp_path),
        milestone="W2-01",
        phase="green",
        receipt_digest="d" * 64,
        test_cmd="pytest tests/test_p.py",
        junit_bytes=xml_param,
        engine="pytest",
        file_path="tests/test_p.py",
        exit_code=0,
        env="local",
        revision="rev1",
    )
    assert obs.imported is True and payload["evidence_gap"] == ""
    key_path = tmp_path / ".synapse/runtime/qa/.identity.key"
    assert key_path.is_file()
    shared_secret = qa_case.project_secret(tmp_path, create=True)
    solo_parsed = ev.extract_attempts(xml_param, 0, project=proj, engine="pytest", file_path="tests/test_p.py", secret=shared_secret)
    solo_run_id = obs.run_id
    run_file = tmp_path / ".synapse/runtime/qa" / f"{solo_run_id}.json"
    import json
    stored = json.loads(run_file.read_text(encoding="utf-8"))
    assert stored["results"][0]["attempts"][0]["case_id"] == solo_parsed["attempts"][0]["case_id"]

    # Positive: Playwright repeated passing entries with repeat attr / repeat_index property produce distinct case_ids
    pw_xml = (
        b'<testsuite tests="3">'
        b'<testcase classname="s" name="repeats" repeat="0" time="0.01"/>'
        b'<testcase classname="s" name="repeats" repeat="1" time="0.01"/>'
        b'<testcase classname="s" name="repeats" time="0.01"><properties><property name="repeat_index" value="2"/></properties></testcase>'
        b'</testsuite>'
    )
    pw_res = ev.extract_attempts(pw_xml, 0, project="p", engine="playwright", file_path="tests/a.spec.ts", secret=b"k")
    assert pw_res["status"] == "passed"
    assert len({a["case_id"] for a in pw_res["attempts"]}) == 3

    # Negative: indistinguishable duplicate passing entries still block; invalid repeat values fail closed
    dup_xml = b'<testsuite tests="2"><testcase classname="s" name="repeats" time="0.01"/><testcase classname="s" name="repeats" time="0.01"/></testsuite>'
    dup_res = ev.extract_attempts(dup_xml, 0, project="p", engine="playwright", file_path="tests/a.spec.ts", secret=b"k")
    assert dup_res["status"] == "blocked" and dup_res["reason"] == "duplicate_case_identity"

    bad_neg = b'<testsuite tests="1"><testcase classname="s" name="repeats" repeat="-1" time="0.01"/></testsuite>'
    assert ev.extract_attempts(bad_neg, 0, project="p", engine="playwright", file_path="tests/a.spec.ts", secret=b"k")["status"] == "blocked"
    bad_alpha = b'<testsuite tests="1"><testcase classname="s" name="repeats" repeat="abc" time="0.01"/></testsuite>'
    assert ev.extract_attempts(bad_alpha, 0, project="p", engine="playwright", file_path="tests/a.spec.ts", secret=b"k")["status"] == "blocked"
    bad_prop = b'<testsuite tests="1"><testcase classname="s" name="repeats" time="0.01"><properties><property name="repeat_index" value="1.5"/></properties></testcase></testsuite>'
    assert ev.extract_attempts(bad_prop, 0, project="p", engine="playwright", file_path="tests/a.spec.ts", secret=b"k")["status"] == "blocked"

    # Boundary: repeat="0" matches omitted repeat_index=0; pytest forwards repeat_index property
    zero_vs_default = (
        b'<testsuite tests="2">'
        b'<testcase classname="s" name="repeats" time="0.01"/>'
        b'<testcase classname="s" name="repeats" repeat="0" time="0.01"/>'
        b'</testsuite>'
    )
    zd_res = ev.extract_attempts(zero_vs_default, 0, project="p", engine="playwright", file_path="tests/a.spec.ts", secret=b"k")
    assert zd_res["status"] == "blocked" and zd_res["reason"] == "duplicate_case_identity"

    py_rep = (
        b'<testsuite tests="2">'
        b'<testcase classname="test_p" name="test_r" time="0.01"><properties><property name="iteration" value="0"/></properties></testcase>'
        b'<testcase classname="test_p" name="test_r" time="0.01"><properties><property name="iteration" value="1"/></properties></testcase>'
        b'</testsuite>'
    )
    py_rep_res = ev.extract_attempts(py_rep, 0, project="p", engine="pytest", file_path="tests/test_p.py", secret=b"k")
    assert py_rep_res["status"] == "passed"
    assert len({a["case_id"] for a in py_rep_res["attempts"]}) == 2

    # Resilience: repeated /solo ingest preserves exact same .identity.key bytes
    key_before = key_path.read_bytes()
    obs2, _ = spc.ingest_solo_observation(
        str(tmp_path),
        milestone="W2-01",
        phase="green",
        receipt_digest="e" * 64,
        test_cmd="pytest tests/test_p.py",
        junit_bytes=xml_param,
        engine="pytest",
        file_path="tests/test_p.py",
        exit_code=0,
        env="local",
        revision="rev2",
    )
    assert obs2.imported is True
    assert key_path.read_bytes() == key_before


