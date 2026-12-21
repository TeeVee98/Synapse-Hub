# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Verify live evidence independently of process exit codes."""
import hashlib
import json
from pathlib import Path
import runpy
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
API = "api-suite"
WEB = "e2e-crm-suite"
MOBILE = "mobile-som-suite"
PERF = "perf-sla-sentinel"
TOKEN = "c" * 64
TARGET = "https://staging.example.test"


def junit(*keys):
    props = "".join(f'<property name="{key}" value="{TOKEN}"/>' for key in keys)
    return f'<testsuites><testsuite tests="1"><properties>{props}</properties><testcase name="run"/></testsuite></testsuites>'


def metrics():
    return dict(binding=TOKEN, requests=6, checks=12, failures=0, p95=299.9, p99=499.9)


@pytest.mark.parametrize("name,body", [
    (API, junit("rc_api")), (MOBILE, junit("rc_device")),
    (WEB, junit("rc_chromium", "rc_firefox", "rc_webkit")), (PERF, json.dumps(metrics())),
])
def test_positive_verified_digest(tmp_path, name, body):
    from tools.report.rc_evidence import verified_digest

    path = tmp_path / "report"
    path.write_bytes(body.encode())
    assert verified_digest(name, path, TOKEN) == hashlib.sha256(body.encode()).hexdigest()


@pytest.mark.parametrize("name,body", [
    (API, ""), (API, "<testsuites/>"), (API, "<invalid"), (API, junit("rc_device")),
    (API, "<!DOCTYPE testsuites>" + junit("rc_api")),
    (MOBILE, junit("rc_mock")), (WEB, junit("rc_chromium", "rc_firefox")),
    (API, junit("rc_api").replace(TOKEN, "b" * 64)),
    (API, junit("rc_api").replace('tests="1"', 'tests="2"')),
    (API, junit("rc_api").replace('name="run"/>', 'name="run"><skipped/></testcase>')),
    (API, junit("rc_api").replace('name="run"/>', 'name="run"><failure/></testcase>')),
    (API, junit("rc_api").replace('name="run"/>', 'name="run"><error/></testcase>')),
    (API, junit("rc_api").replace('tests="1"', 'tests="1" failures="1"')),
    ("other", junit("rc_api")), (PERF, "null"), (PERF, "[]"), (PERF, "{}"),
    (PERF, "timestamp,elapsed"), (MOBILE, junit("rc_device").replace(TOKEN, "")),
])
def test_negative_rejects_unbound_or_incomplete_reports(tmp_path, name, body):
    from tools.report.rc_evidence import verified_digest

    path = tmp_path / "report"
    path.write_text(body, encoding="utf-8")
    assert verified_digest(name, path, TOKEN) == ""
    assert verified_digest(name, tmp_path / "missing", TOKEN) == ""


@pytest.mark.parametrize("change", [
    {"binding": "stale"}, {"requests": 0, "checks": 0}, {"requests": 0.5, "checks": 1},
    {"checks": 11}, {"checks": 13}, {"requests": True, "checks": 2}, {"failures": 1},
    {"p95": 300}, {"p99": 500}, {"p95": -1}, {"p99": 0}, {"p95": float("nan")},
    {"p95": None}, {"p99": "1"}, {"p95": True}, {"p99": 200},
])
def test_boundary_k6_requires_real_samples_and_both_thresholds(tmp_path, change):
    from tools.report.rc_evidence import verified_digest

    path = tmp_path / "report"
    path.write_text(json.dumps({**metrics(), **change}), encoding="utf-8")
    assert verified_digest(PERF, path, TOKEN) == ""


def test_positive_binding_includes_attempt_target_mode_and_producer(monkeypatch):
    from tools.report.rc_evidence import binding

    for key, value in (("GITHUB_SHA", "sha"), ("GITHUB_RUN_ID", "11"), ("GITHUB_RUN_ATTEMPT", "2")):
        monkeypatch.setenv(key, value)
    expected = hashlib.sha256(f"sha|11|2|{API}|staging|{TARGET}".encode()).hexdigest()
    assert binding(API, "staging", TARGET + "/") == expected
    for name, mode, url in [(WEB, "staging", TARGET), (API, "offline", TARGET), (API, "staging", TARGET + "/new")]:
        assert binding(name, mode, url) != expected
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "3")
    assert binding(API, "staging", TARGET) != expected
    with pytest.raises(ValueError):
        binding(API, "staging", " ")
    monkeypatch.setenv("GITHUB_SHA", "")
    with pytest.raises(ValueError):
        binding(API, "staging", TARGET)


def test_cli_workflow_isolates_targets_and_checks_live_sources():
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci_quality_gates.yml").read_text(encoding="utf-8"))["jobs"]
    steps = jobs["rc-evidence-lane"]["steps"]
    execute = next(s for s in steps if s["name"].startswith("Execute Live"))
    env = execute["env"]
    assert env["BASE_URL"] == env["CRM_BASE_URL"]
    assert env["SYNAPSE_MOBILE_MODE"] == "device"
    assert env["SYNAPSE_API_MODE"] == env["SYNAPSE_WEB_MODE"] == "staging"
    assert "benchmark_perf_runner" not in execute["run"]
    assert "k6_smoke_test.js" in execute["run"]
    assert "--project=chromium" not in execute["run"]
    record = next(s for s in steps if s["name"].startswith("Record Candidate"))
    assert "verified_digest" in record["run"] and "binding(" in record["run"]
    assert '"target_url": url' not in record["run"]
    offline = next(s for s in jobs["e2e-crm-suite"]["steps"] if s["name"].startswith("Execute Playwright"))
    assert not {"CRM_PASS", "CRM_USER", "BASE_URL"} & offline["env"].keys()


def test_negative_mobile_never_substitutes_mock_for_unavailable_device(monkeypatch):
    load = runpy.run_path(str(ROOT / "tests/core/test_live_client_modes.py"))["_load_mobile_conftest"]
    mobile = load()
    monkeypatch.delenv("SYNAPSE_MOBILE_MODE", raising=False)
    monkeypatch.delenv("SYNAPSE_MOBILE_STRICT", raising=False)
    monkeypatch.setenv("APPIUM_SERVER_URL", TARGET)
    monkeypatch.setitem(sys.modules, "appium", None)
    with pytest.raises(RuntimeError, match="Appium"):
        mobile.create_mobile_driver()
    for mode in ("offline", "mock"):
        monkeypatch.setenv("SYNAPSE_MOBILE_MODE", mode)
        assert isinstance(mobile.create_mobile_driver(), mobile.StatefulMockAppiumDriver)
    monkeypatch.setenv("SYNAPSE_MOBILE_MODE", "devcie")
    with pytest.raises(ValueError):
        mobile.create_mobile_driver()


def test_cli_playwright_offline_ignores_ambient_url_and_invalid_modes(monkeypatch):
    run = runpy.run_path(str(ROOT / "tests/core/test_live_client_modes.py"))["_eval_playwright_config_js"]
    for mode in ("offline", "mock"):
        for url in ("", TARGET):
            result = run(mode, url)
            assert result.returncode == 0, result.stderr
            assert json.loads(result.stdout)["baseURL"] == "http://127.0.0.1"
    for mode, url in (("offlien", TARGET), ("staging", "   "), ("staging", "file:///tmp")):
        assert run(mode, url).returncode != 0
    assert json.loads(run("staging", TARGET).stdout)["baseURL"] == TARGET
