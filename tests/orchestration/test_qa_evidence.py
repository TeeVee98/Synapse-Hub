# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Acceptance contract for normalized runner evidence."""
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
