# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Exercise the actual workflow recorder and downloaded bundle verification."""
import hashlib
import json
from pathlib import Path
import runpy

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WEB = "examples/playwright-crm-suite/reports/junit.xml"
API = "reports/rc_api_junit.xml"
MOBILE = "reports/rc_mobile_junit.xml"
PERF = "reports/rc_k6.json"


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    from tools.report.rc_evidence import binding

    env = dict(GITHUB_SHA="build", GITHUB_RUN_ID="753", GITHUB_RUN_ATTEMPT="2", RC_ENV="staging")
    for key, val in env.items():
        monkeypatch.setenv(key, val)
    for name, target, code, filename, keys in (
        ("api-suite", "BOOK_API_BASE_URL", "API", API, ["api"]),
        ("mobile-som-suite", "APPIUM_SERVER_URL", "MOBILE", MOBILE, ["device"]),
        ("e2e-crm-suite", "CRM_BASE_URL", "E2E", WEB, ["chromium", "firefox", "webkit"]),
        ("perf-sla-sentinel", "K6_TARGET_URL", "PERF", PERF, []),
    ):
        endpoint = "https://" + name + ".example.test"
        env[target] = endpoint
        env[f"RC_{code}_EXIT"] = "0"
        token = binding(name, "device" if code == "MOBILE" else "staging", endpoint)
        path = tmp_path / filename
        path.parent.mkdir(exist_ok=True, parents=True)
        if keys:
            props = "".join(f'<property name="rc_{key}" value="{token}"/>' for key in keys)
            body = f'<testsuite tests="1"><properties>{props}</properties><testcase name="sample"/></testsuite>'
        else:
            body = json.dumps(dict(binding=token, requests=1, checks=2, failures=0, p95=10, p99=20))
        path.write_bytes(body.encode())
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci_quality_gates.yml").read_text(encoding="utf-8"))["jobs"]
    execution = next(s for s in jobs["rc-evidence-lane"]["steps"] if s["name"].startswith("Execute Live"))
    assert "--runxfail" in execution["run"]
    assert execution["env"]["SYNAPSE_RC"] == "1"
    step = next(s for s in jobs["rc-evidence-lane"]["steps"] if s["name"].startswith("Record Candidate"))
    source = step["run"].split("<<'PY'\n")[1].rsplit("\nPY", 1)[0]
    script = tmp_path / "record_candidate.py"
    script.write_text(source, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    def record(**override):
        with monkeypatch.context() as context:
            for key, value in {**env, **override}.items():
                context.setenv(key, value)
            try:
                runpy.run_path(str(script), run_name="__main__")
                code = 0
            except SystemExit as exc:
                code = exc.code
        manifest = json.loads((tmp_path / "reports/candidate_manifest.json").read_text(encoding="utf-8"))
        return code, manifest
    return record


def test_positive_cli_valid_bundle(tmp_path, bundle):
    from tools.report.ci_summary_generator import _check_downloaded_candidate

    code, manifest = bundle()
    assert code == 0
    assert manifest["producers"]["api-suite"]["artifact_sha256"] == hashlib.sha256((tmp_path / API).read_bytes()).hexdigest()
    assert ".example.test" not in json.dumps(manifest)
    from tools.report.rc_evidence import verify_bundle

    assert verify_bundle(tmp_path, manifest, "2")
    assert not verify_bundle(tmp_path, manifest, "3")
    path = tmp_path / "reports/candidate_manifest.json"
    assert _check_downloaded_candidate(path, "build", "753", "staging")[0]
    (tmp_path / PERF).write_bytes(b"{}")
    assert not _check_downloaded_candidate(path, "build", "753", "staging")[0]


@pytest.mark.parametrize("override", [{"RC_API_EXIT": "1"}, {"GITHUB_RUN_ATTEMPT": "3"},
                                      {"CRM_BASE_URL": "https://other.example.test"}, {"RC_PERF_EXIT": "2"}])
def test_negative_recorder_rejects_replay_and_failures(bundle, override):
    code, manifest = bundle(**override)
    assert code == 1
    assert any(row["status"] == "failed" for row in manifest["producers"].values())


def test_reject_non_junit_container_with_valid_source_and_counts(bundle, tmp_path):
    path = tmp_path / API
    path.write_bytes(path.read_bytes().replace(b"testsuite", b"unrelated"))
    code, manifest = bundle()
    assert code == 1
    assert manifest["producers"]["api-suite"]["status"] == "failed"


@pytest.mark.parametrize("key", [API, MOBILE, PERF, WEB])
def test_boundary_download_rejects_missing_and_altered_bytes(bundle, tmp_path, key):
    code, manifest = bundle()
    assert code == 0
    from tools.report.rc_evidence import verify_bundle

    path = tmp_path / key
    path.write_bytes(path.read_bytes() + b" ")
    assert not verify_bundle(tmp_path, manifest, "2")
    path.write_bytes(b"")
    assert not verify_bundle(tmp_path, manifest, "2")
    assert bundle()[0] == 1


@pytest.mark.parametrize("field,value", [("artifact_path", "../report.xml"), ("source_binding", None),
                                         ("mode", "mock"), ("run_id", ""), ("build_id", "other"),
                                         ("status", "failed"), ("artifact_sha256", "")])
def test_negative_rejects_invalid_producer_metadata(bundle, tmp_path, field, value):
    code, manifest = bundle()
    assert code == 0
    from tools.report.rc_evidence import verify_bundle

    manifest["producers"]["api-suite"][field] = value
    assert not verify_bundle(tmp_path, manifest, "2")
