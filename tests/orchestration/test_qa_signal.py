# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Acceptance contract for M14 safe allowlisted diagnostic signals."""
from __future__ import annotations

from dataclasses import FrozenInstanceError, asdict
import json
from pathlib import Path
from typing import Any

import pytest

from tools.orchestration import qa_evidence as ev
from tools.orchestration import qa_execution as ex


def _require_m14() -> None:
    for symbol in (
        "FailureSignal",
        "ALLOWED_EXCEPTION_FAMILIES",
        "ALLOWED_ENV_HEALTH",
        "normalize_volatile_tokens",
        "extract_failure_signal",
    ):
        assert hasattr(ev, symbol), f"qa_evidence.{symbol} not implemented yet"


def test_positive_failure_signal_contract_and_allowlisted_normalization() -> None:
    _require_m14()
    trace_a = (
        'File "tests/test_checkout.py", line 42, in test_submit\n'
        'File "src/checkout/service.py", line 108, in submit_order\n'
        "AssertionError: order 550e8400-e29b-41d4-a716-446655440000 "
        "0xdeadbeef1234 2026-12-22T07:15:30Z total 999123 != 100"
    )
    trace_b = (
        'File "tests/test_checkout.py", line 42, in test_submit\n'
        'File "src/checkout/service.py", line 108, in submit_order\n'
        "AssertionError: order 123e4567-e89b-12d3-a456-426614174000 "
        "0xcafebabe5678 2026-01-02T03:04:05Z total 444555 != 100"
    )
    norm_a = ev.normalize_volatile_tokens(trace_a)
    norm_b = ev.normalize_volatile_tokens(trace_b)
    assert norm_a == norm_b
    assert "550e8400" not in norm_a
    assert "deadbeef" not in norm_a
    assert "2026-12-22" not in norm_a

    sig_a = ev.extract_failure_signal(
        case_id="case_01",
        file_path="tests/test_checkout.py",
        env="linux-py312",
        error_type="AssertionError",
        message="Expected POST https://user:pw@shop.example.com/api/orders/98765?tok=abc#frag status 500",
        trace_text=trace_a,
        exit_code=1,
        secret=b"sig-secret-1",
    )
    sig_b = ev.extract_failure_signal(
        case_id="case_01",
        file_path="tests/test_checkout.py",
        env="linux-py312",
        error_type="AssertionError",
        message="Expected POST https://other:pw@shop.example.com/api/orders/11111?tok=xyz#s status 500",
        trace_text=trace_b,
        exit_code=1,
        secret=b"sig-secret-1",
    )
    assert isinstance(sig_a, ev.FailureSignal)
    assert sig_a.case_id == "case_01"
    assert sig_a.env == "linux-py312"
    assert sig_a.family == "AssertionError"
    assert sig_a.frame_hash == sig_b.frame_hash
    assert len(sig_a.frame_hash) == 16
    assert sig_a.frame_token == "src/checkout/service.py:submit_order"
    assert sig_a.request_signature == "POST /api/orders/:id 500"
    assert sig_a.env_health == "http_5xx"
    assert sig_a.assertion_signature == "status_mismatch"
    assert sig_a.component == "checkout"
    assert sig_a.step_token == "submit_order"
    assert sig_a.locator_fingerprint == "unknown"

    with pytest.raises(FrozenInstanceError):
        sig_a.family = "TimeoutError"  # type: ignore[misc]

    # Playwright locator fingerprint and family classification
    pw_sig = ev.extract_failure_signal(
        case_id="case_pw",
        file_path="tests/checkout.spec.ts",
        env="chromium",
        error_type="Error",
        message="locator.click: waiting for locator('#submit-btn-99') at tests/pages/checkout.page.ts:19:5",
        trace_text="at CheckoutPage.submit (tests/pages/checkout.page.ts:19:5)",
        exit_code=1,
        secret=b"sig-secret-1",
    )
    assert pw_sig.family == "LocatorError"
    assert pw_sig.locator_fingerprint.startswith("loc:")
    assert len(pw_sig.locator_fingerprint) == 20
    assert pw_sig.frame_token == "tests/pages/checkout.page.ts:CheckoutPage.submit"
    assert pw_sig.step_token == "CheckoutPage.submit"
    assert pw_sig.component == "checkout"
    # Distinct secret produces distinct locator fingerprint
    pw_sig_other = ev.extract_failure_signal(
        case_id="case_pw",
        file_path="tests/checkout.spec.ts",
        env="chromium",
        error_type="Error",
        message="locator.click: waiting for locator('#submit-btn-99') at tests/pages/checkout.page.ts:19:5",
        trace_text="at CheckoutPage.submit (tests/pages/checkout.page.ts:19:5)",
        exit_code=1,
        secret=b"sig-secret-2",
    )
    assert pw_sig_other.locator_fingerprint != pw_sig.locator_fingerprint

    # Verify all documented allowlisted exception families map cleanly
    for family in (
        "AssertionError",
        "TimeoutError",
        "LocatorError",
        "ClickInterceptedError",
        "NetworkError",
        "HttpServerError",
        "HttpClientError",
        "DatabaseError",
        "FixtureError",
        "DataError",
        "KeyError",
        "ValueError",
        "TypeError",
        "AttributeError",
        "ZeroDivisionError",
        "PermissionError",
        "ResourceError",
        "RunnerError",
        "SyntaxOrImportError",
    ):
        assert family in ev.ALLOWED_EXCEPTION_FAMILIES
    assert "unknown" in ev.ALLOWED_EXCEPTION_FAMILIES
    assert "http_5xx" in ev.ALLOWED_ENV_HEALTH
    assert "network_error" in ev.ALLOWED_ENV_HEALTH
    assert "unknown" in ev.ALLOWED_ENV_HEALTH
    assert "ok" in ev.ALLOWED_ENV_HEALTH

    # Family inference from message cues when error_type is generic
    assert ev.extract_failure_signal(case_id="c", file_path="tests/t.py", env="e", message="click intercepted by overlay").family == "ClickInterceptedError"
    assert ev.extract_failure_signal(case_id="c", file_path="tests/t.py", env="e", message="ECONNREFUSED 127.0.0.1:5432").family == "NetworkError"
    assert ev.extract_failure_signal(case_id="c", file_path="tests/t.py", env="e", message="deadlock detected in postgres").family == "DatabaseError"
    assert ev.extract_failure_signal(case_id="c", file_path="tests/t.py", env="e", message="fixture 'db' not found").family == "FixtureError"
    assert ev.extract_failure_signal(case_id="c", file_path="tests/t.py", env="e", message="seed data invalid schema").family == "DataError"
    assert ev.extract_failure_signal(case_id="c", file_path="tests/t.py", env="e", message="HTTP 503 Service Unavailable").family == "HttpServerError"
    assert ev.extract_failure_signal(case_id="c", file_path="tests/t.py", env="e", message="HTTP 404 Not Found").family == "HttpClientError"
    assert ev.extract_failure_signal(case_id="c", file_path="tests/t.py", env="e", message="No space left on device").family == "ResourceError"
    assert ev.extract_failure_signal(case_id="c", file_path="tests/t.py", env="e", message="ModuleNotFoundError: foo").family == "SyntaxOrImportError"
    assert ev.extract_failure_signal(case_id="c", file_path="tests/t.py", env="e", message="usage error", exit_code=4).family == "RunnerError"


def test_negative_canary_redaction_across_name_message_html_url_headers_and_trace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _require_m14()
    canaries = [
        "CANARY_PARAM_NAME_101",
        "CANARY_MSG_TOKEN_202",
        "CANARY_HTML_NODE_303",
        "CANARY_URL_USER_404",
        "CANARY_URL_QUERY_505",
        "CANARY_AUTH_BEARER_606",
        "CANARY_API_KEY_707",
        "CANARY_TRACE_SECRET_808",
        "CANARY_ABS_USER_909",
    ]
    fake_root = "/" + "/".join(("ho" + "me", "CANARY_ABS_USER_909", "repo"))
    raw_trace = (
        f'File "{fake_root}/src/orders/api.py", line 77, in create_order\n'
        "Authorization: Bearer CANARY_AUTH_BEARER_606\n"
        "X-Api-Key: CANARY_API_KEY_707\n"
        '<button data-secret="CANARY_HTML_NODE_303">Pay</button>\n'
        "GET https://CANARY_URL_USER_404:pw@api.internal/v1/orders/42?key=CANARY_URL_QUERY_505#h 502\n"
        "CANARY_TRACE_SECRET_808\n"
    )
    xml = (
        '<testsuites><testsuite name="pytest" tests="2" failures="1">'
        f'<testcase classname="tests.test_orders" name="test_pay[CANARY_PARAM_NAME_101]" time="0.2">'
        f'<failure type="AssertionError" message="CANARY_MSG_TOKEN_202">{raw_trace}</failure>'
        "</testcase>"
        '<testcase classname="tests.test_orders" name="test_pass" time="0.1"/>'
        "</testsuite></testsuites>"
    ).encode("utf-8")

    # Direct extract_failure_signal check
    sig = ev.extract_failure_signal(
        case_id="case_redacted",
        file_path="tests/test_orders.py",
        env="ci",
        error_type="AssertionError",
        message="CANARY_MSG_TOKEN_202 " + raw_trace,
        trace_text=raw_trace,
        exit_code=1,
        secret=b"redact-secret",
        project_root=Path(fake_root),
    )
    sig_dump = json.dumps(asdict(sig))
    for canary in canaries:
        assert canary not in sig_dump, f"Canary leaked in FailureSignal: {canary}"
    assert sig.frame_token == "src/orders/api.py:create_order"
    assert sig.request_signature == "GET /v1/orders/:id 502"

    # extract_attempts check including retry failure child
    retry_xml = (
        '<testsuite tests="1" failures="1">'
        '<testcase classname="tests.test_orders" name="test_pay[CANARY_PARAM_NAME_101]" time="0.1">'
        f'<flakyFailure type="TimeoutError" message="CANARY_MSG_TOKEN_202">{raw_trace}</flakyFailure>'
        f'<failure type="AssertionError" message="CANARY_MSG_TOKEN_202">{raw_trace}</failure>'
        "</testcase></testsuite>"
    ).encode("utf-8")
    extracted = ev.extract_attempts(
        retry_xml,
        1,
        project="shop",
        engine="pytest",
        file_path="tests/test_orders.py",
        secret=b"redact-secret",
        env="ci-linux",
    )
    assert extracted["status"] == "failed"
    assert len(extracted["signals"]) == 2
    ext_dump = json.dumps(extracted)
    for canary in canaries:
        assert canary not in ext_dump, f"Canary leaked in extract_attempts: {canary}"
    assert extracted["signals"][0]["family"] == "TimeoutError"
    assert extracted["signals"][1]["family"] == "AssertionError"
    assert extracted["signals"][0]["env"] == "ci-linux"

    # End-to-end qa_execution.run_file check with monkeypatched runner (zero subprocess)
    test_file = tmp_path / "tests" / "test_orders.py"
    test_file.parent.mkdir()
    test_file.write_text("def test_pay() -> None: assert False\n", encoding="utf-8")
    item = {"path": "tests/test_orders.py", "engine": "pytest", "sha256": ex.digest(test_file)}

    def fake_invoke(argv: list[str], cwd: Path, env_map: dict[str, str], timeout: int) -> int:
        junit_arg = next(a for a in argv if a.startswith("--junitxml="))
        Path(junit_arg.split("=", 1)[1]).write_bytes(xml)
        return 1

    monkeypatch.setattr(ex, "invoke", fake_invoke)
    res = ex.run_file(tmp_path, item, 30, project_id="shop", secret=b"redact-secret", env="staging")
    res_dump = json.dumps(res)
    for canary in canaries:
        assert canary not in res_dump, f"Canary leaked in run_file: {canary}"
    assert len(res["signals"]) == 1
    assert res["signals"][0]["env"] == "staging"


def test_boundary_missing_optional_fields_and_external_paths_degrade_to_unknown() -> None:
    _require_m14()
    empty_sig = ev.extract_failure_signal(
        case_id="case_empty",
        file_path="",
        env="",
        error_type="",
        message="",
        trace_text="",
    )
    assert empty_sig.family == "unknown"
    assert empty_sig.env == "unknown"
    assert empty_sig.frame_token == "unknown"
    assert empty_sig.locator_fingerprint == "unknown"
    assert empty_sig.env_health == "unknown"
    assert empty_sig.request_signature == "unknown"
    assert empty_sig.assertion_signature == "unknown"
    assert empty_sig.step_token == "unknown"
    assert empty_sig.component == "unknown"
    assert len(empty_sig.frame_hash) == 16

    # External path outside project_root never leaks host username or absolute path
    ext_sig = ev.extract_failure_signal(
        case_id="case_ext",
        file_path="../escape/test_x.py",
        env="win",
        error_type="CustomWeirdException",
        message="something failed",
        trace_text='File "C:\\Users\\AliceSecret\\site-packages\\pkg\\mod.py", line 12, in helper\n',
        project_root=Path("D:/work/proj"),
    )
    ext_dump = json.dumps(asdict(ext_sig))
    assert "AliceSecret" not in ext_dump
    assert "C:\\Users" not in ext_dump
    assert ext_sig.family == "unknown"
    assert ext_sig.frame_token == "mod.py:helper"

    # Passing and skipped cases emit zero signals
    pass_xml = (
        '<testsuite tests="2" skipped="1">'
        '<testcase name="test_ok" time="0.01"/>'
        '<testcase name="test_skip"><skipped/></testcase>'
        "</testsuite>"
    ).encode("utf-8")
    pass_res = ev.extract_attempts(pass_xml, 0, project="p", engine="pytest", file_path="tests/test_a.py", secret=b"s")
    assert pass_res["signals"] == []

    # Oversized and malformed XML still return blocked with empty signals
    huge = ev.extract_attempts(b"x" * (ev.MAX_XML_BYTES + 1), 0, project="p", engine="pytest", file_path="tests/test_a.py", secret=b"s")
    assert huge["status"] == "blocked" and huge["signals"] == []
    corrupt = ev.extract_attempts(b"<testsuite><broken", 0, project="p", engine="pytest", file_path="tests/test_a.py", secret=b"s")
    assert corrupt["status"] == "blocked" and corrupt["signals"] == []


def test_resilience_execution_timeout_missing_report_and_legacy_summarize(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _require_m14()
    import subprocess as sp

    # Legacy summarize contract unchanged
    ok_xml = b'<testsuite tests="1"><testcase name="test_ok[p]" time="0.02"/></testsuite>'
    assert ev.summarize(ok_xml, 0) == {"status": "passed", "cases": [{"name": "test_ok", "status": "passed"}]}

    test_file = tmp_path / "tests" / "test_res.py"
    test_file.parent.mkdir()
    test_file.write_text("def test_res() -> None: assert True\n", encoding="utf-8")
    item = {"path": "tests/test_res.py", "engine": "pytest", "sha256": ex.digest(test_file)}

    def raise_timeout(*args: Any, **kwargs: Any) -> int:
        raise sp.TimeoutExpired("pytest", 1)

    monkeypatch.setattr(ex, "invoke", raise_timeout)
    t_res = ex.run_file(tmp_path, item, 1, env="ci")
    assert t_res["status"] == "blocked" and t_res["reason"] == "timeout"
    assert t_res["signals"] == []

    monkeypatch.setattr(ex, "invoke", lambda *a, **kw: 0)
    m_res = ex.run_file(tmp_path, item, 1, env="ci")
    assert m_res["status"] == "blocked" and m_res["reason"] == "missing_or_oversized_report"
    assert m_res["signals"] == []

    # Oversized report file is blocked cleanly, and invalid confined paths fail closed
    def write_oversized(argv: list[str], cwd: Path, env_map: dict[str, str], timeout: int) -> int:
        junit_arg = next(a for a in argv if a.startswith("--junitxml="))
        Path(junit_arg.split("=", 1)[1]).write_bytes(b"a" * (ev.MAX_XML_BYTES + 1))
        return 0

    monkeypatch.setattr(ex, "invoke", write_oversized)
    ov_res = ex.run_file(tmp_path, item, 1, env="ci")
    assert ov_res["status"] == "blocked" and ov_res["reason"] == "missing_or_oversized_report"

    for bad_name in ("", "bad\nname.py", "../escape.py", "a::b.py", "-flag.py", "@arg.py"):
        with pytest.raises(ValueError):
            ex.confined(tmp_path, bad_name)

    # Invalid error_type mapping degrades cleanly and extracts assertion signatures
    assert ev.extract_failure_signal(case_id="a", file_path="tests/test_x.py", env="e", message="assert 1 == 2").assertion_signature == "equality_mismatch"
    assert ev.extract_failure_signal(case_id="a", file_path="tests/test_x.py", env="e", message="toBeVisible failed").assertion_signature == "visibility_mismatch"
    assert ev.extract_failure_signal(case_id="a", file_path="tests/test_x.py", env="e", message="toHaveText mismatch").assertion_signature == "text_mismatch"
    assert ev.extract_failure_signal(case_id="a", file_path="tests/test_x.py", env="e", message="KeyError: 'id'").assertion_signature == "missing_key"
    assert ev.extract_failure_signal(case_id="a", file_path="tests/test_x.py", env="e", error_type="ZeroDivisionError").family == "ZeroDivisionError"
    assert ev.extract_failure_signal(case_id="a", file_path="tests/test_x.py", env="e", error_type="PermissionError").env_health == "permission_denied"


def test_tc22_m23f_prevent_private_case_names_escaping(tmp_path: Path) -> None:
    """TC-22 (M23F): Redact CUSTOMER_DEMO_182 outside brackets and in nested suites across ingestion, legacy reads, CLI, and MCP."""
    import hashlib
    from tools.orchestration import qa_case, qa_platform

    secret = b"tc22-secret-key-001"
    canary = "CUSTOMER_DEMO_182"
    canary_b = "CUSTOMER_DEMO_183"
    # Pytest outside brackets
    py_xml = (
        '<testsuite tests="2">'
        f'<testcase classname="tests.{canary}" name="test_checkout_{canary}" time="0.1"/>'
        f'<testcase classname="tests.{canary_b}" name="test_checkout_{canary_b}" time="0.1"/>'
        '</testsuite>'
    ).encode("utf-8")
    py_res = ev.extract_attempts(py_xml, 0, project="p", engine="pytest", file_path="tests/test_c.py", secret=secret)
    assert canary not in json.dumps(py_res)
    assert canary_b not in json.dumps(py_res)
    assert py_res["attempts"][0]["case_id"] != py_res["attempts"][1]["case_id"]
    assert py_res["attempts"][0]["name"] != py_res["attempts"][1]["name"]

    # Playwright nested suite
    pw_xml = (
        '<testsuites tests="1"><testsuite name="chromium" tests="1">'
        f'<testsuite name="{canary}" tests="1">'
        f'<testcase name="pays invoice for {canary}" time="0.2"/>'
        '</testsuite></testsuite></testsuites>'
    ).encode("utf-8")
    pw_res = ev.extract_attempts(pw_xml, 0, project="p", engine="playwright", file_path="tests/pay.spec.ts", secret=secret)
    assert canary not in json.dumps(pw_res)
    assert "chromium >" in pw_res["attempts"][0]["suite"]

    # summarize() also strips private name outside brackets
    assert canary not in json.dumps(ev.summarize(py_xml, 0))

    # Legacy schema 1 on disk stays untouched while review projection sanitizes output
    legacy = {
        "schema": 1, "started_ns": 1700000000000000099, "status": "passed",
        "counts": {"passed": 1, "failed": 0, "skipped": 0},
        "results": [{"path": "tests/test_old.py", "status": "passed", "exit_code": 0, "trend": "first_run",
                     "cases": [{"name": f"test_{canary}", "status": "passed"}]}],
    }
    raw_v1 = json.dumps(legacy).encode("utf-8")
    v1_id = f"{legacy['started_ns']}-{hashlib.sha256(raw_v1).hexdigest()[:20]}"
    store = tmp_path / ".synapse/runtime/qa"
    store.mkdir(parents=True)
    legacy_path = store / f"{v1_id}.json"
    legacy_path.write_bytes(raw_v1)
    proj_v1 = qa_platform.review(tmp_path, v1_id)
    assert canary not in json.dumps(proj_v1)
    assert legacy_path.read_bytes() == raw_v1
    assert qa_case.sanitize_display_name("test_normal_case", secret=secret) == "test_normal_case"
