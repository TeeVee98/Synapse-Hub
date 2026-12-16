from tests.helpers.cli_harness import run_cli_inprocess
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License


def test_positive_debug_signature_reaches_diagnosis_and_matches_fingerprint(tmp_path):
    from tools.core.cache_resolver import compute_error_fingerprint
    from tools.orchestration.workflow_cli import run_debug_workflow

    signature = "AssertionError: expected 7"
    result = run_debug_workflow(str(tmp_path), error_signature=signature, query_cache=False)
    assert result["auto_heal_diagnosis"]["error_signature"] == signature
    assert result["error_fingerprint"] == compute_error_fingerprint("AssertionError", signature, "")
    assert result["flaky_triage"]["status"] == "NO_DATA"


def test_debug_diagnosis_boundary_falls_back_to_nonblank_legacy_text(tmp_path):
    from tools.heal.auto_heal import diagnose_and_plan_heal

    for payload, expected in (
        ({"error_signature": "  ", "reason": "", "message": "Old message"}, "Old message"),
        ({"error_signature": "primary", "reason": "legacy"}, "primary"),
        ({"error_signature": None, "type": "LegacyType"}, "LegacyType"),
        ({"reason": "LegacyReason"}, "LegacyReason"),
        ({"error": "LegacyError"}, "LegacyError"),
        ({"error_signature": ""}, "UnknownError"),
    ):
        result = diagnose_and_plan_heal(str(tmp_path), failure_info=payload)
        assert result["error_signature"] == expected

def test_debug_cli_rejects_missing_junit(tmp_path):
    import json
    import sys

    result = run_cli_inprocess(
        [sys.executable, "-m", "tools.core.cli", "debug", "--target-dir", str(tmp_path),
         "--junit", "missing.xml", "--no-cache", "--json"], capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert json.loads(result.stdout)["passed"] is False


def test_debug_discovers_legacy_failure_if_latest_report_is_unavailable(tmp_path, monkeypatch):
    from tools.heal import auto_heal

    folder = tmp_path / "allure-results" / "nested"
    folder.mkdir(parents=True)
    latest = tmp_path / "latest.xml"
    xml = '<testsuite><testcase name="case"><failure message="archive"/></testcase></testsuite>'
    legacy = folder / "failure.xml"
    legacy.write_text(xml, encoding="utf-8")
    (folder / "unrelated.txt").write_text(xml, encoding="utf-8")
    monkeypatch.setattr(auto_heal.pinpoint_failure, "find_latest_report", lambda _: str(latest))

    def diagnose():
        return auto_heal.diagnose_and_plan_heal(str(tmp_path))

    latest.write_text(xml.replace("archive", "recent"), encoding="utf-8")
    assert diagnose()["error_signature"] == "recent"
    latest.write_text("<testsuite/>", encoding="utf-8")
    assert diagnose()["status"] == "NO_FAILURE_DETECTED"
    latest.unlink()
    latest.mkdir()
    assert diagnose()["error_signature"] == "archive"
    latest.rmdir()
    assert diagnose()["error_signature"] == "archive"
    legacy.unlink()
    assert diagnose()["status"] == "NO_FAILURE_DETECTED"
