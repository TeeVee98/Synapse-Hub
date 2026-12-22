# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Representative exporter contracts. Never import these fixtures as project evidence."""
import json

import pytest

from tests.report.test_m23s_offline import report


def decode(name, value, hint=""):
    from scripts import m23s_formats as f
    return f.decode(name, value if isinstance(value, bytes) else json.dumps(value).encode(), hint)


@pytest.mark.parametrize("framework", ["Selenium", "Katalon", "Appium", "Maestro", "Espresso",
                                      "REST Assured", "Pytest", "Cypress", "XCUITest"])
def test_positive_junit_producers(framework):
    body = (f'<testsuite name="{framework}" tests="2" failures="1"><testcase name="private" time=".045"/>'
            '<testcase name="secret" time=".2"><failure message="sensitive"/></testcase></testsuite>')
    got = decode("junit.xml", body.encode())
    assert got.framework == framework and got.format == "JUnit"
    assert [(r[2], r[3]) for r in got.pieces[0][1]] == [("pass", 45), ("fail", 200)]
    assert got.load is None


def test_positive_html_allure_and_generic_ambiguity():
    assert decode("index.html", report()).framework == "Playwright"
    value = {"uuid": "x", "historyId": "abc", "start": 1, "stop": 4, "status": "broken",
             "labels": [{"name": "framework", "value": "pytest"}]}
    parsed = decode("x-result.json", value)
    assert parsed.framework == "Pytest" and parsed.pieces[0][1][0][2] == "error"
    base = b'<testsuite tests="1"><testcase name="client" time="0"/></testsuite>'
    assert decode("results.xml", base).framework == "Unknown"
    assert decode("results.xml", base, "Appium").framework == "Appium"
    assert decode("results.xml", base, "private").framework == "Unknown"


@pytest.mark.parametrize("framework", ["Postman", "Newman"])
def test_positive_api_execution(framework):
    body = {"run": {"executions": [{"item": {"id": "p"}, "response": {"responseTime": 14},
                                    "assertions": [{"error": {"message": "secret"}}]}]}}
    got = decode(framework + ".json", body)
    assert got.framework == framework
    assert got.pieces[0][1][0][2:4] == ("fail", 14)
    assert decode("output.json", body).framework == "Postman/Newman"


def test_positive_native_cypress_and_xcresult_export():
    got = decode("mochawesome.json", {"results": [{"suites": [{"tests": [
        {"fullTitle": "a", "state": "failed", "duration": 4}]}]}], "stats": {"tests": 1}})
    assert got.framework == "Cypress" and got.pieces[0][1][0][2] == "fail"
    got = decode("xcresult.json", {"testNodes": [{"nodeType": "Test Suite", "children": [
        {"nodeType": "Test Case", "nodeIdentifier": "i", "result": "Passed", "duration": "0.22s"}]}]})
    assert got.framework == "XCUITest" and got.pieces[0][1][0][3] == 220


@pytest.mark.parametrize("name,raw,tool", [
    ("results.jtl", b"timeStamp,elapsed,label,success\n1,100,private,true\n2,200,private,false", "JMeter"),
    ("run.jtl", b'<testResults><sample s="true" t="100"/><httpSample s="false" t="200"/></testResults>', "JMeter"),
    ("k6-summary.json", {"metrics": {"http_req_duration": {"values": {"avg": 150, "p(95)": 199}},
                                    "http_reqs": {"values": {"count": 2}},
                                    "http_req_failed": {"values": {"rate": 0.5}}}}, "k6"),
    ("summary.json", {"metrics": {"http_req_duration": {"avg": 150},
                                  "http_reqs": {"count": 2}, "http_req_failed": {"value": 0.5}}}, "k6"),
    ("load_stats.csv", b"Type,Name,Request Count,Failure Count,Average Response Time,95%\n"
                       b"GET,private,2,1,150,200\n,Aggregated,2,1,150,200", "Locust"),
])
def test_positive_load_totals_never_become_functional_cases(name, raw, tool):
    got = decode(name, raw)
    assert got.framework == tool and not got.pieces
    assert got.load[:3] == (2, 1, 150)
    assert "private" not in str(got.load)


@pytest.mark.parametrize("name,raw", [
    ("tests.xml", b"<!DOCTYPE foo><testsuite/>"), ("summary.json", None),
    ("results.json", {"run": {"executions": []}}), ("sample.jtl", b"elapsed,success\n150,other"),
    ("sample.jtl", b"elapsed,success\n-2,true"), ("report.json", {"token": "secret"}),
    ("k6.json", {"metrics": {"http_reqs": {"count": 1}}}),
    ("load_stats.csv", b"Type,Name,Request Count,Failure Count,Average Response Time\n,Aggregated,1,2,0"),
    ("tests.xml", b'<testsuite tests="1"><testcase name="x" time="nan"/></testsuite>'),
    ("result.xml", b'<testsuite tests="0"><testcase name="x" time="0"/></testsuite>'),
])
def test_negative_boundary_reject_invalid_data(name, raw):
    with pytest.raises(ValueError):
        decode(name, raw)


def test_resilience_performance_excess_and_null():
    for value in (None, -1, 1.5, True, float("inf")):
        metrics = {"http_req_duration": {"avg": 2}, "http_reqs": {"count": 100}, "http_req_failed": {"value": value}}
        with pytest.raises(ValueError):
            decode("summary.json", {"metrics": metrics})
