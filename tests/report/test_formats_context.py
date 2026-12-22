# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Auto-detected exports must preserve the correct local failure context."""
import json

from scripts import m23s_formats as f


def row(obj):
    return f.decode("report.json", json.dumps(obj).encode()).pieces[0][1][0]


def test_positive_playwright_json_and_junit():
    attempt = {"status": "failed", "duration": 20, "retry": 0, "error": {"message": "Timed out"}}
    spec = {"id": "k", "title": "Checkout", "tests": [{"results": [attempt]}]}
    assert row({"suites": [{"specs": [spec]}]}) == (("k", ""), 1, "fail", 20, "unknown")
    assert row({"suites": [{"specs": [spec]}]}).detail == {"title": "Checkout", "message": "Timed out"}
    raw = b'<testsuite><testcase name="Buy" time="1"><error>Missing button</error></testcase></testsuite>'
    test = f.decode("report.xml", raw).pieces[0][1][0]
    assert test == (("", "Buy"), 0, "error", 1000, "unknown")
    assert test.detail == {"title": "Buy", "message": "Missing button"}


def test_negative_avoid_request_content_and_successes():
    step = {"item": {"name": "Create invoice"}, "response": {"responseTime": 30, "body": "private"},
            "assertions": [{"error": {"message": "Expected 201"}}]}
    obj = {"run": {"executions": [step]}}
    assert row(obj) == ("Create invoice", 0, "fail", 30, "unknown")
    assert row(obj).detail == {"title": "Create invoice", "message": "Expected 201"}
    step["assertions"] = [{"error": None}]
    assert not hasattr(row(obj), "detail")
    step["requestError"] = {"message": "Offline"}
    assert row(obj).detail == {"title": "Create invoice", "message": "Offline"}


def test_boundary_postman_named_assertion_and_no_guess_when_missing():
    item = {"name": "API", "tests": {"ok": True, "status is 200": False}, "time": 10}
    assert row({"results": [item]}) == ("API", 0, "fail", 10, "unknown")
    assert row({"results": [item]}).detail == {"title": "API", "message": "status is 200"}
    item["tests"] = {"ok": True}
    assert not hasattr(row({"results": [item]}), "detail")


def test_resilience_xcresult_and_mochawesome():
    test = {"name": "Submit", "nodeType": "Test Case", "duration": "1s", "result": "Failed",
            "children": [{"nodeType": "Failure Message", "name": "No value"}]}
    assert row({"testNodes": [test]}) == ("Submit", 0, "fail", 1000, "unknown")
    assert row({"testNodes": [test]}).detail == {"title": "Submit", "message": "No value"}
    test["children"] = [{"nodeType": "Attachment", "name": "private"}]
    assert row({"testNodes": [test]}).detail == {"title": "Submit", "message": ""}
    browser = {"title": "Open", "state": "failed", "duration": 30, "err": {"message": "No window"}}
    assert row({"results": [browser], "stats": {}}) == ("Open", 0, "fail", 30, "unknown")
    assert row({"results": [browser], "stats": {}}).detail == {"title": "Open", "message": "No window"}
