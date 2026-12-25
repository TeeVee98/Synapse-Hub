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


# ---------------------------------------------------------------------------
# M29: Case and runner parity across manual, pytest, browser, and JUnit
# ---------------------------------------------------------------------------


def test_m29_positive_normalized_scoped_attempts_and_runner_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """M29 Positive: normalize manual/pytest/browser/junit with runner version, run_id, artifact, and distinct params."""
    from dataclasses import FrozenInstanceError
    import hashlib
    import json
    from tools.orchestration import qa_evidence as ev, qa_execution as ex

    secret = b"m29-secret-key"
    entries = [
        {
            "source": "manual",
            "case_id": "TC-MAN-1",
            "name": "Login manual",
            "env": "staging",
            "run_id": "run-m1",
            "runner_version": "manual-local",
            "outcome": "passed",
            "actual_result": "Logged in at 2026-12-25T10:00:00Z with req 12345678-1234-1234-1234-123456789abc",
            "artifact_ref": "ev_01.sealed",
            "require_artifact": True,
            "duration_ms": 1200,
        },
        {
            "source": "pytest",
            "name": "test_discount",
            "param": "CANARY_TIER_GOLD",
            "env": "staging",
            "run_id": "run-p1",
            "runner_version": "pytest 9.2.0",
            "outcome": "passed",
            "actual_result": "discount ok",
            "artifact_ref": "junit:abcd",
            "duration_ms": 40,
        },
        {
            "source": "pytest",
            "name": "test_discount",
            "param": "CANARY_TIER_SILVER",
            "env": "staging",
            "run_id": "run-p1",
            "runner_version": "pytest 9.2.0",
            "outcome": "passed",
            "actual_result": "discount ok",
            "artifact_ref": "junit:abcd",
            "duration_ms": 55,
        },
        {
            "source": "browser",
            "name": "checkout_flow",
            "env": "staging",
            "run_id": "run-b1",
            "runner_version": "playwright 1.50.0",
            "outcome": "passed",
            "actual_result": "order confirmed",
            "artifact_ref": "trace.zip",
            "duration_ms": 950,
        },
        {
            "source": "junit",
            "name": "api_health",
            "env": "staging",
            "run_id": "run-j1",
            "runner_version": "junit-import",
            "outcome": "passed",
            "actual_result": "200 OK",
            "artifact_ref": "results.xml",
            "duration_ms": 12,
        },
    ]
    aset = ev.normalize_scoped_attempts(
        entries,
        candidate_sha="a" * 40,
        expected_env="staging",
        required_collectors=("manual", "pytest", "browser", "junit"),
        secret=secret,
    )
    assert isinstance(aset, ev.AttemptSet)
    assert aset.status == "passed"
    assert aset.attempts == 5
    assert aset.expected_env == "staging"
    assert aset.missing_collectors == ()
    assert aset.blocked_reasons == ()
    assert len(aset.records) == 5
    assert len(aset.evidence_digest) == 64

    # Same test name with two distinct params stays distinct and never leaks raw canary text
    assert aset.records[1].case_id != aset.records[2].case_id
    assert aset.records[1].param_token != aset.records[2].param_token
    assert aset.records[1].param_token != ""
    assert "CANARY_TIER_GOLD" not in repr(aset)
    assert "CANARY_TIER_SILVER" not in repr(aset)

    # Volatile tokens redacted in actual_result while preserving runner metadata and artifact ref
    assert "<ts>" in aset.records[0].actual_result
    assert "<uuid>" in aset.records[0].actual_result
    assert aset.records[0].run_id == "run-m1"
    assert aset.records[0].runner_version == "manual-local"
    assert aset.records[0].artifact_ref == "ev_01.sealed"
    assert aset.records[3].runner_version == "playwright 1.50.0"

    # Frozen DTO contract and defaults
    default_rec = ev.NormalizedAttempt(
        case_id="c", name="n", source="manual", param_token="", env="local",
        run_id="r", runner_version="v", outcome="passed", actual_result="ok", artifact_ref="",
    )
    assert (default_rec.attempt, default_rec.exit_code, default_rec.killed, default_rec.require_artifact) == (1, 0, False, False)
    with pytest.raises(FrozenInstanceError):
        aset.status = "failed"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        aset.records[0].outcome = "failed"  # type: ignore[misc]

    # Digest is deterministic, key-sorted, and ASCII-safe (including non-ASCII Unicode)
    from dataclasses import asdict
    uni_set = ev.normalize_scoped_attempts(
        [{"source": "manual", "case_id": "TC-E", "name": "Ki\u1ec3m tra", "param": "", "env": "staging", "outcome": "passed"}],
        candidate_sha="caf\u00e9",
        expected_env="staging",
    )
    assert uni_set.records[0].param_token == ""
    assert uni_set.records[0].case_id == "TC-E"
    raw_digest = hashlib.sha256(
        json.dumps(
            {
                "candidate_sha": "caf\u00e9",
                "expected_env": "staging",
                "status": "passed",
                "attempts": 1,
                "missing_collectors": [],
                "blocked_reasons": [],
                "records": [asdict(r) for r in uni_set.records],
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    ).hexdigest()
    assert uni_set.evidence_digest == raw_digest

    # Empty/omitted name yields empty string rather than "None"
    noname = ev.normalize_scoped_attempts(
        [{"source": "pytest", "env": "staging", "outcome": "passed"}],
        candidate_sha="a" * 40,
        expected_env="staging",
    )
    assert noname.records[0].name == ""

    # detect_runner_version uses probe_fn safely and handles fixed kinds
    assert ex.detect_runner_version("manual") == "manual-local"
    assert ex.detect_runner_version("junit") == "junit-import"
    assert ex.detect_runner_version("pytest", probe_fn=lambda cmd: "pytest 9.2.0\nextra") == "pytest 9.2.0"
    assert ex.detect_runner_version("browser", probe_fn=lambda cmd: "Version 1.50.0\n") == "Version 1.50.0"
    assert ex.detect_runner_version("unknown_runner") == "unknown"


def test_m29_negative_wrong_env_killed_missing_attachment_never_pass() -> None:
    """M29 Negative: empty report, wrong env, killed process, nonzero exit, missing attachment, or bad source never pass."""
    from tools.orchestration import qa_evidence as ev

    # Empty report
    empty = ev.normalize_scoped_attempts(
        [],
        candidate_sha="b" * 40,
        expected_env="staging",
        required_collectors=("pytest", "browser"),
    )
    assert empty.status == "blocked"
    assert empty.attempts == 0
    assert "empty_report" in empty.blocked_reasons
    assert empty.missing_collectors == ("browser", "pytest")

    # Wrong env cannot pass and cannot satisfy required collector
    wrong_env = ev.normalize_scoped_attempts(
        [{"source": "pytest", "name": "test_a", "env": "prod", "outcome": "passed"}],
        candidate_sha="b" * 40,
        expected_env="staging",
        required_collectors=("pytest",),
    )
    assert wrong_env.status == "blocked"
    assert wrong_env.records[0].outcome == "blocked"
    assert wrong_env.records[0].blocked_reason == "env_mismatch"
    assert "env_mismatch" in wrong_env.blocked_reasons
    assert wrong_env.missing_collectors == ("pytest",)

    # Killed process cannot pass and cannot satisfy required collector
    killed = ev.normalize_scoped_attempts(
        [{"source": "browser", "name": "checkout", "env": "staging", "outcome": "passed", "killed": True}],
        candidate_sha="b" * 40,
        expected_env="staging",
        required_collectors=("browser",),
    )
    assert killed.status == "blocked"
    assert killed.records[0].outcome == "blocked"
    assert killed.records[0].blocked_reason == "process_killed"
    assert "process_killed" in killed.blocked_reasons
    assert killed.missing_collectors == ("browser",)

    # Nonzero exit code blocks a claimed pass
    nz = ev.normalize_scoped_attempts(
        [{"source": "pytest", "name": "test_b", "env": "staging", "outcome": "passed", "exit_code": 137}],
        candidate_sha="b" * 40,
        expected_env="staging",
    )
    assert nz.status == "blocked"
    assert nz.records[0].blocked_reason == "nonzero_exit"
    assert "nonzero_exit" in nz.blocked_reasons

    # Missing required attachment blocks
    no_att = ev.normalize_scoped_attempts(
        [{"source": "manual", "name": "Verify invoice", "env": "staging", "outcome": "passed", "require_artifact": True, "artifact_ref": ""}],
        candidate_sha="b" * 40,
        expected_env="staging",
    )
    assert no_att.status == "blocked"
    assert no_att.records[0].blocked_reason == "missing_attachment"
    assert "missing_attachment" in no_att.blocked_reasons

    # Unsupported source blocks
    bad_src = ev.normalize_scoped_attempts(
        [{"source": "shell_eval", "name": "bad", "env": "staging", "outcome": "passed"}],
        candidate_sha="b" * 40,
        expected_env="staging",
    )
    assert bad_src.status == "blocked"
    assert bad_src.records[0].blocked_reason == "unsupported_source"
    assert "unsupported_source" in bad_src.blocked_reasons

    # Failure always wins over skipped/blocked entries
    mixed_fail = ev.normalize_scoped_attempts(
        [
            {"source": "pytest", "name": "t1", "env": "staging", "outcome": "skipped"},
            {"source": "pytest", "name": "t2", "env": "staging", "outcome": "failed"},
        ],
        candidate_sha="b" * 40,
        expected_env="staging",
    )
    assert mixed_fail.status == "failed"


def test_m29_boundary_expected_env_missing_collector_and_unknown_outcome() -> None:
    """M29 Boundary: blank expected_env raises, unknown outcome blocks, missing collector disclosed explicitly."""
    from tools.orchestration import qa_evidence as ev

    with pytest.raises(ValueError, match="expected_env"):
        ev.normalize_scoped_attempts([], candidate_sha="c" * 40, expected_env="   ")

    res = ev.normalize_scoped_attempts(
        [
            {"source": "pytest", "name": "t_ok", "env": "local", "outcome": "passed"},
            {"source": "pytest", "name": "t_weird", "env": "local", "outcome": "maybe"},
        ],
        candidate_sha="c" * 40,
        expected_env="local",
        required_collectors=("pytest", "manual"),
    )
    assert res.status == "blocked"
    assert res.missing_collectors == ("manual",)
    assert res.records[1].outcome == "blocked"
    assert res.records[1].blocked_reason == "unknown_outcome"
    assert "unknown_outcome" in res.blocked_reasons
    assert res.records[0].attempt == 1
    assert res.records[0].duration_ms is None

    # Unicode param distinctness and case_id preservation when param is absent
    uni = ev.normalize_scoped_attempts(
        [
            {"source": "manual", "case_id": "TC-U1", "name": "Kiểm tra đăng nhập", "env": "local", "outcome": "passed"},
            {"source": "pytest", "case_id": "same_base", "name": "test_x", "param": "giá trị A", "env": "local", "outcome": "passed"},
            {"source": "pytest", "case_id": "same_base", "name": "test_x", "param": "giá trị B", "env": "local", "outcome": "passed"},
        ],
        candidate_sha="café",
        expected_env="local",
        secret=b"k",
    )
    assert uni.status == "passed"
    assert uni.records[0].case_id == "TC-U1"
    assert uni.records[1].case_id != uni.records[2].case_id


def test_m29_resilience_normalize_runner_output_and_run_file_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """M29 Resilience: normalize_runner_output handles run_file output, timeout, missing report, and wrong env."""
    from tools.orchestration import qa_execution as ex

    root = tmp_path
    test_file = root / "tests" / "test_parity.py"
    test_file.parent.mkdir()
    test_file.write_text("def test_parity() -> None: assert True\n", encoding="utf-8")
    item = {"path": "tests/test_parity.py", "engine": "pytest", "sha256": ex.digest(test_file)}

    def fake_invoke(argv: list[str], cwd: Path, env: dict[str, str], timeout: int) -> int:
        junit_arg = next(a for a in argv if a.startswith("--junitxml="))
        Path(junit_arg.split("=", 1)[1]).write_text(
            '<testsuite tests="2">'
            '<testcase classname="test_parity" name="test_parity[alpha]" time="0.1"/>'
            '<testcase classname="test_parity" name="test_parity[beta]" time="0.2"/>'
            "</testsuite>",
            encoding="utf-8",
        )
        return 0

    monkeypatch.setattr(ex, "invoke", fake_invoke)
    raw = ex.run_file(root, item, 30, project_id="proj-m29", secret=b"m29-k", env="staging")
    assert raw["env"] == "staging"

    aset = ex.normalize_runner_output(
        raw,
        candidate_sha="d" * 40,
        expected_env="staging",
        run_id="run-29",
        runner_version="pytest 9.2.0",
        required_collectors=("pytest",),
        secret=b"m29-k",
    )
    assert aset.status == "passed"
    assert aset.attempts == 2
    assert aset.records[0].case_id != aset.records[1].case_id
    assert aset.records[0].artifact_ref.startswith("junit:")
    assert aset.records[0].runner_version == "pytest 9.2.0"

    # Environment mismatch blocks runner output
    wrong = ex.normalize_runner_output(
        raw,
        candidate_sha="d" * 40,
        expected_env="prod",
        run_id="run-29",
        required_collectors=("pytest",),
    )
    assert wrong.status == "blocked"
    assert wrong.missing_collectors == ("pytest",)
    assert "env_mismatch" in wrong.blocked_reasons

    # Timeout / missing report produces blocked AttemptSet with explicit reason
    timeout_set = ex.normalize_runner_output(
        {"status": "blocked", "reason": "timeout", "cases": [], "attempts": [], "signals": []},
        candidate_sha="d" * 40,
        expected_env="staging",
        run_id="run-to",
        required_collectors=("pytest",),
    )
    assert timeout_set.status == "blocked"
    assert "timeout" in timeout_set.blocked_reasons
    assert timeout_set.missing_collectors == ("pytest",)

    # Missing required artifact when junit_sha256 is absent blocks
    no_art = ex.normalize_runner_output(
        {"status": "passed", "env": "staging", "exit_code": 0, "attempts": [{"case_id": "c1", "name": "t", "outcome": "passed"}]},
        candidate_sha="d" * 40,
        expected_env="staging",
        run_id="run-noart",
        require_artifact=True,
    )
    assert no_art.status == "blocked"
    assert "missing_attachment" in no_art.blocked_reasons

    # Probe exception, blank, and non-printable output fall back cleanly to "unknown"
    def _boom(cmd: list[str]) -> str:
        raise OSError("missing binary")
    assert ex.detect_runner_version("pytest", probe_fn=_boom) == "unknown"
    assert ex.detect_runner_version("pytest", probe_fn=lambda cmd: "   \n  ") == "unknown"
    assert ex.detect_runner_version("pytest", probe_fn=lambda cmd: "bad\x00ver") == "unknown"

    # Real default probe path (pytest --version) and stderr fallback
    real_ver = ex.detect_runner_version("pytest")
    assert real_ver.lower().startswith("pytest ")
    import types
    monkeypatch.setattr(
        ex.subprocess,
        "run",
        lambda *args, **kwargs: types.SimpleNamespace(stdout="", stderr="pytest-stderr 9.0"),
    )
    assert ex.detect_runner_version("pytest") == "pytest-stderr 9.0"
    captured_kwargs: dict[str, object] = {}
    def _fake_run(cmd, **kwargs):
        captured_kwargs.update(kwargs)
        return types.SimpleNamespace(stdout="pytest 9.x\n", stderr="")
    monkeypatch.setattr(ex.subprocess, "run", _fake_run)
    assert ex.detect_runner_version("pytest") == "pytest 9.x"
    assert captured_kwargs["check"] is False
    assert captured_kwargs["capture_output"] is True
    assert captured_kwargs["text"] is True

    # Playwright/browser without probe_fn validates root, cli.js, and node presence
    assert ex.detect_runner_version("playwright") == "unknown"
    assert ex.detect_runner_version("playwright", root=tmp_path) == "unknown"
    cli_path = tmp_path / "node_modules/@playwright/test/cli.js"
    cli_path.parent.mkdir(parents=True)
    cli_path.write_text("// fake\n", encoding="utf-8")
    monkeypatch.setattr(ex.shutil, "which", lambda name: None)
    assert ex.detect_runner_version("playwright", root=tmp_path) == "unknown"
    monkeypatch.setattr(ex.shutil, "which", lambda name: "node")
    monkeypatch.setattr(ex.subprocess, "run", lambda *args, **kwargs: types.SimpleNamespace(stdout="1.50.0\n", stderr=""))
    assert ex.detect_runner_version("browser", root=tmp_path) == "1.50.0"

    # Default require_artifact=False and missing/None exit_code both pass cleanly
    def_ok = ex.normalize_runner_output(
        {"status": "passed", "env": "staging", "exit_code": None, "attempts": [{"case_id": "c1", "name": "t", "outcome": "passed"}]},
        candidate_sha="d" * 40,
        expected_env="staging",
        run_id="run-defok",
    )
    assert def_ok.status == "passed" and def_ok.records[0].exit_code == 0 and def_ok.records[0].require_artifact is False


