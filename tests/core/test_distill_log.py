#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_distill_log.py — Regression & Quality Gate Suite for Log Distiller 2.0
Verifies zero false passes, robust case-insensitive parsing, exit-code invariants,
budget constraints, and UUID/assertion diff preservation.
"""

import os
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

from distill_log import distill, shrink_tokens
from tools.core.token_estimator import count_tokens


class TestDistillLog(unittest.TestCase):
    """Test suite for Log Distiller 2.0."""

    def test_reproduce_pdf_lowercase_failed(self):
        """Regression test for the bug cited in the Token Assessment PDF: lowercase 'failed'."""
        raw_log = "test_login.py::test_auth failed\nassert response.status_code == 401\n"
        result = distill(raw_log)

        # Must NOT report "ALL TESTS PASSED"
        self.assertNotIn("ALL TESTS PASSED", result)
        # Must detect failure
        self.assertIn("FAILURES", result)
        self.assertIn("assert response.status_code == 401", result)
        self.assertIn("test_login.py::test_auth", result)

    def test_exit_code_zero_clean_pass(self):
        """When exit_code == 0 and no failure patterns exist, report clean pass."""
        raw_log = "Running test suite...\nStep 1 complete\nStep 2 complete\nDone.\n"
        result = distill(raw_log, exit_code=0)

        self.assertIn("ALL TESTS PASSED (Exit Code: 0)", result)
        self.assertNotIn("FAILURES", result)

    def test_exit_code_nonzero_with_no_regex_keywords(self):
        """Truth Anchor: If exit_code != 0, distiller NEVER returns 'ALL TESTS PASSED'."""
        raw_log = "Starting container...\nKilled\n"
        result = distill(raw_log, exit_code=137)

        self.assertNotIn("ALL TESTS PASSED", result)
        self.assertIn("RUNNER_NONZERO_EXIT", result)
        self.assertIn("137", result)

    def test_exit_code_none_unverified_fallback(self):
        """When exit_code is None and no failure keywords match, do NOT assume pass."""
        raw_log = "Build completed without obvious failure keywords.\n"
        result = distill(raw_log, exit_code=None)

        self.assertNotIn("ALL TESTS PASSED", result)
        self.assertIn("NO_FAILURE_SIGNATURE_DETECTED", result)

    def test_playwright_timeout_and_expect_failure(self):
        """Verifies Playwright expect mismatch and timeout extraction."""
        raw_log = (
            "1) [chromium] › tests/login.spec.ts:18:5 › should login successfully\n"
            "   Error: expect(received).toBe(expected) // Object.is equality\n"
            "   Expected: 200\n"
            "   Received: 500\n"
            "   at LoginPage.submit (tests/pages/LoginPage.ts:42:15)\n"
        )
        result = distill(raw_log, exit_code=1)

        self.assertIn("FAILURES DETECTED", result)
        self.assertIn("LoginPage.ts:42", result)
        self.assertIn("Expected: 200", result)
        self.assertIn("Received: 500", result)

    def test_katalon_tc_failure_and_cause(self):
        """Verifies Katalon KRE TC failure and Caused by exception."""
        raw_log = (
            "2026-11-12 10:00:00.123 [INFO] Starting test execution\n"
            "TC-104_CreateCustomer FAILED.\n"
            "Caused by: com.kms.katalon.core.exception.StepFailedException: Unable to click on object\n"
            "at Enterprise.Script104.run(Script104.groovy:35)\n"
        )
        result = distill(raw_log, exit_code=1)

        self.assertIn("Targeted TCs: TC-104_CreateCustomer", result)
        self.assertIn("Script104.groovy:35", result)
        self.assertIn("StepFailedException", result)

    def test_line_budget_enforcement(self):
        """Verifies max_lines budget prevents runaway output."""
        verbose_failures = "\n".join([f"FAILED test_case_{i}: AssertionError on line {i}" for i in range(100)])
        result = distill(verbose_failures, max_lines=25)
        lines = result.splitlines()

        # Output should respect max_lines constraint
        self.assertLessEqual(len(lines), 35)
        self.assertIn("DISTILLER METRICS", result)

    def test_info_log_with_assert_does_not_trigger_failure(self):
        """Verifies informational log statements containing assert/== do not trigger false failures."""
        raw_log = (
            "2026-11-13 10:00:00 [INFO] Starting test suite verification\n"
            "[INFO] expected assert response.status_code == 200 in docs\n"
            "[DEBUG] assert connection pool size == 10\n"
            "Execution completed cleanly.\n"
        )
        result = distill(raw_log, exit_code=0)

        # Must report clean pass, NOT false failure
        self.assertIn("ALL TESTS PASSED (Exit Code: 0)", result)
        self.assertNotIn("FAILURES", result)
        self.assertNotIn("CONFLICTING_SIGNALS", result)

    def test_conflicting_signals_reported_when_exit_zero_has_failures(self):
        """When exit_code == 0 but log contains actual test failure, report CONFLICTING_SIGNALS."""
        raw_log = (
            "test_login.py::test_auth FAILED\n"
            "E   assert 404 == 200\n"
        )
        result = distill(raw_log, exit_code=0)

        self.assertNotIn("ALL TESTS PASSED", result)
        self.assertIn("CONFLICTING_SIGNALS [Exit Code: 0]", result)
        self.assertIn("test_login.py::test_auth", result)

    def test_token_budget_enforcement(self):
        """Verifies token_budget constraint actively truncates large failure payloads and enforces hard cap."""
        verbose_failures = "\n".join([f"FAILED test_case_{i}: AssertionError on line {i} with payload details" for i in range(50)])
        result = distill(verbose_failures, exit_code=1, token_budget=60)

        self.assertIn("constrained by token_budget=60 tokens", result)
        self.assertIn("Truncated: True", result)
        self.assertLessEqual(count_tokens(result), 60, "Entire distilled result must strictly respect token_budget=60")

    def test_token_budget_hard_cap_invariants(self):
        """Audit Hard Invariant: count_tokens(result) <= token_budget across 0, 1, 20, 60, 100, 800 tokens."""
        raw_fail_log = (
            "test_orders.py::test_create_order FAILED\n"
            "E   AssertionError: assert 500 == 200\n"
            "File /app/tests/test_orders.py line 85\n"
            "Stack trace verbose line 1\n"
            "Stack trace verbose line 2\n"
            "Stack trace verbose line 3\n"
            "Stack trace verbose line 4\n"
        )
        raw_clean_log = "Starting suite...\nStep 1 PASS\nStep 2 PASS\nFinished.\n"
        raw_nonzero_log = "Starting container...\nProcess killed by OOM killer\n"
        raw_conflict_log = "test_login.py::test_auth FAILED\nE assert 500 == 200\n"
        raw_pointer = "/tmp/raw_test_failure.log"

        budgets = [0, 1, 10, 20, 35, 60, 100, 250, 800]

        for b in budgets:
            # 1. Failure log with raw pointer
            res_fail = distill(raw_fail_log, exit_code=1, raw_log_path=raw_pointer, token_budget=b)
            tokens_fail = count_tokens(res_fail)
            self.assertLessEqual(tokens_fail, b, f"Failure branch exceeded budget: b={b}, got {tokens_fail}")

            # 2. Clean pass log
            res_clean = distill(raw_clean_log, exit_code=0, raw_log_path=raw_pointer, token_budget=b)
            tokens_clean = count_tokens(res_clean)
            self.assertLessEqual(tokens_clean, b, f"Clean branch exceeded budget: b={b}, got {tokens_clean}")

            # 3. Nonzero exit log with no keyword
            res_nonzero = distill(raw_nonzero_log, exit_code=137, raw_log_path=raw_pointer, token_budget=b)
            tokens_nonzero = count_tokens(res_nonzero)
            self.assertLessEqual(tokens_nonzero, b, f"Nonzero branch exceeded budget: b={b}, got {tokens_nonzero}")

            # 4. Conflicting signals log
            res_conflict = distill(raw_conflict_log, exit_code=0, raw_log_path=raw_pointer, token_budget=b)
            tokens_conflict = count_tokens(res_conflict)
            self.assertLessEqual(tokens_conflict, b, f"Conflict branch exceeded budget: b={b}, got {tokens_conflict}")

            if b == 0:
                self.assertEqual(res_fail, "")
                self.assertEqual(res_clean, "")
                self.assertEqual(res_nonzero, "")
                self.assertEqual(res_conflict, "")

    def test_shrink_tokens_preserves_uuid_and_diff(self):
        """Verifies shrink_tokens does not corrupt UUIDs or assertion diffs."""
        sample = (
            "E   assert 404 == 200\n"
            "Correlation-ID: a1b2c3d4-e5f6-7a8b-9c0d-1e2f3a4b5c6d\n"
            "Internal trace: at node:internal/modules/cjs/loader.js:1234567890abcdef1234567890abcdef\n"
        )
        shrunk = shrink_tokens(sample)

        # UUID must be preserved
        self.assertIn("a1b2c3d4-e5f6-7a8b-9c0d-1e2f3a4b5c6d", shrunk)
        # Assertion diff must be preserved
        self.assertIn("E   assert 404 == 200", shrunk)
        # Long hex internal hash must be replaced with <hash>
        self.assertIn("<hash>", shrunk)

    def test_negative_token_budget_rejected(self):
        """Verifies negative or non-integer token budgets are immediately rejected with ValueError."""
        raw_log = "test_login.py::test_auth FAILED\nE assert 500 == 200\n"

        with self.assertRaises(ValueError) as ctx:
            distill(raw_log, token_budget=-1)
        self.assertIn("token_budget must be a non-negative integer", str(ctx.exception))

        with self.assertRaises(ValueError):
            distill(raw_log, token_budget=-500)

        with self.assertRaises(ValueError):
            distill("Clean log\n", exit_code=0, token_budget=-1)

        with self.assertRaises(ValueError):
            distill("Killed\n", exit_code=137, token_budget=-1)

        with self.assertRaises(ValueError):
            distill(raw_log, token_budget=True)  # type: ignore

    def test_cli_negative_token_budget_rejected(self):
        """Verifies CLI rejects negative token-budget via argparse validation."""
        from tests.helpers.cli_harness import run_cli_inprocess

        cmd = [sys.executable, os.path.join(REPO_ROOT, "tools", "core", "distill_log.py"), "--token-budget", "-1"]
        proc = run_cli_inprocess(cmd, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("token-budget must be a non-negative integer (>= 0)", proc.stderr)


if __name__ == "__main__":
    unittest.main()


def test_distiller_recovers_after_temporary_estimator_failure():
    """A failed first probe must not poison later calls in the same interpreter."""
    from tests.helpers.cli_harness import run_cli_inprocess

    probe = """
from unittest.mock import patch
from tools.hub.harness_sentinel import HarnessSentinel
import os
sentinel = HarnessSentinel(os.getcwd())
with patch("tools.core.token_estimator.count_tokens", side_effect=RuntimeError("temporarily unavailable")):
    failed = sentinel.audit_step6_observability()
    assert failed["status"] == "FAIL"
    assert any("Log Distiller smoke probe failed" in detail for detail in failed["details"])
recovered = sentinel.audit_step6_observability()
assert recovered["passed"], recovered["details"]
assert "Log Distiller callable smoke probe verified" in recovered["details"]
"""
    result = run_cli_inprocess([sys.executable, "-c", probe], cwd=REPO_ROOT, text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_m2_positive_declarative_filter_and_json_parsers(tmp_path):
    """Positive: declarative TOML filter precedence, 8-stage pipeline, and JSON-first QA parsers."""
    from dataclasses import FrozenInstanceError
    import importlib
    import json
    import pytest
    import tools.core.distill_log as dl

    assert importlib.util.find_spec("tools.core.declarative_filters") is not None, "declarative_filters missing"
    df = importlib.import_module("tools.core.declarative_filters")
    assert hasattr(dl, "decode_stream_lines_lossy"), "decode_stream_lines_lossy missing"
    assert hasattr(dl, "parse_qa_json_report"), "parse_qa_json_report missing"
    assert hasattr(dl, "compute_recall_pointer"), "compute_recall_pointer missing"

    # Project-local TOML filter overrides builtin
    cfg_dir = tmp_path / ".synapse"
    cfg_dir.mkdir()
    (cfg_dir / "filters.toml").write_text(
        '[filters.custom_tool]\n'
        'description = "Strip INFO noise"\n'
        'match_command = "^custom-tool"\n'
        'strip_ansi = true\n'
        'strip_lines_matching = ["^\\\\[INFO\\\\]"]\n'
        'max_lines = 5\n',
        encoding="utf-8",
    )
    specs = df.load_declarative_filters(str(tmp_path))
    assert any(s.name == "custom_tool" for s in specs)
    custom = next(s for s in specs if s.name == "custom_tool")
    with pytest.raises(FrozenInstanceError):
        custom.strip_ansi = False  # type: ignore[misc]
    assert custom.strip_ansi is True
    assert custom.exclude_command == ""
    raw = "\x1b[32m[INFO] starting\x1b[0m\n[INFO] loading\nERROR: failed check\n"
    filtered = df.apply_declarative_filter("custom-tool run", raw, custom)
    assert filtered == "ERROR: failed check"

    # Builtin inline tests pass
    builtins, builtin_tests = df.load_builtin_filters_with_tests()
    assert len(builtins) >= 3
    assert len(builtin_tests) >= 3
    test_res = df.run_declarative_filter_tests(builtins, builtin_tests)
    assert test_res["passed"] is True
    assert test_res["failed_count"] == 0

    # Playwright JSON reporter Tier-1 extraction
    pw_json = json.dumps({
        "stats": {"expected": 3, "unexpected": 1, "skipped": 0},
        "suites": [{
            "title": "auth.spec.ts",
            "specs": [{
                "title": "rejects bad token",
                "ok": False,
                "tests": [{
                    "status": "unexpected",
                    "results": [{"status": "failed", "errors": [{"message": "Expected 401 got 200"}]}],
                }],
            }],
        }],
    })
    pw_summary = dl.parse_qa_json_report(pw_json)
    assert pw_summary is not None
    assert "rejects bad token" in pw_summary
    assert "Expected 401 got 200" in pw_summary
    assert "passed=3" in pw_summary and "failed=1" in pw_summary

    # Vitest JSON reporter embedded after banner lines
    vt_raw = "dotenv loading .env\n" + json.dumps({
        "numTotalTests": 5,
        "numPassedTests": 4,
        "numFailedTests": 1,
        "numPendingTests": 0,
        "testResults": [{
            "name": "math.test.ts",
            "assertionResults": [{
                "fullName": "adds numbers",
                "status": "failed",
                "failureMessages": ["expected 4 to be 5"],
            }],
        }],
    })
    vt_summary = dl.parse_qa_json_report(vt_raw)
    assert vt_summary is not None
    assert "adds numbers" in vt_summary
    assert "expected 4 to be 5" in vt_summary
    assert "passed=4" in vt_summary and "failed=1" in vt_summary

    # Optional command argument wires filter + recall pointer into distill()
    distilled = dl.distill(raw, exit_code=1, command="custom-tool run", project_root=str(tmp_path))
    assert "ERROR: failed check" in distilled
    assert "full output ref:" in distilled

    # Verify DTO defaults, immutability, replace/match_output TOML parsing, and 3.10 fallback
    from unittest.mock import patch

    default_spec = df.DeclarativeFilterSpecDTO(name="def", match_command="^def")
    assert default_spec.strip_ansi is True
    assert all(s.strip_ansi is True for s in builtins)
    d_spec = df._spec_from_mapping("d", {"match_command": "^d", "on_empty": "ok"})
    assert d_spec is not None and d_spec.strip_ansi is True and d_spec.on_empty == "ok"
    with pytest.raises(FrozenInstanceError):
        builtin_tests[0].expected = "tampered"  # type: ignore[misc]
    toml_with_pairs = (
        "# comment line\n"
        "orphan_key = 1\n\n"
        "[filters.pair_tool]\n"
        'match_command = "^pair"\n'
        "strip_ansi = false\n"
        'replace = [{ pattern = "verbose", replacement = "v" }]\n'
        'match_output = [{ pattern = "DONE", message = "ok" }]\n'
    )
    pair_doc = df._parse_toml_document(toml_with_pairs)
    pair_spec = df._spec_from_mapping("pair_tool", pair_doc["filters"]["pair_tool"])
    assert pair_spec is not None and pair_spec.strip_ansi is False
    assert pair_spec.replace_rules == (("verbose", "v"),)
    assert pair_spec.match_output == (("DONE", "ok"),)
    assert df._parse_pairs(["bad", {"pattern": "only_one"}], "pattern", "replacement") == ()
    with patch.dict(sys.modules, {"tomllib": None}):
        fb_doc = df._parse_toml_document(
            "\n# comment\nignored = true\n[filters.fb]\nmatch_command = \"^fb\"\nstrip_ansi = true\nkeep_orig = false\n"
        )
        fb_pair_doc = df._parse_toml_document(toml_with_pairs)
        fb_multi_doc = df._parse_toml_document(
            '[filters.multi]\n'
            'match_command = "^multi"\n'
            'replace = [{ pattern = "a=b,c", replacement = "x,y" }, { pattern = "foo", replacement = "bar" }]\n'
            'single_tbl = { pattern = "DONE", message = "ok" }\n'
            'bad_tbl = { broken }\n'
        )
    assert fb_doc["filters"]["fb"]["strip_ansi"] is True
    assert fb_doc["filters"]["fb"]["keep_orig"] is False
    assert fb_doc["filters"]["fb"]["match_command"] == "^fb"
    fb_pair_spec = df._spec_from_mapping("pair_tool", fb_pair_doc["filters"]["pair_tool"])
    assert fb_pair_spec is not None and fb_pair_spec.strip_ansi is False
    assert fb_pair_spec.replace_rules == (("verbose", "v"),)
    assert fb_pair_spec.match_output == (("DONE", "ok"),)
    fb_multi_spec = df._spec_from_mapping("multi", fb_multi_doc["filters"]["multi"])
    assert fb_multi_spec is not None
    assert fb_multi_spec.replace_rules == (("a=b,c", "x,y"), ("foo", "bar"))
    assert fb_multi_doc["filters"]["multi"]["single_tbl"] == {"pattern": "DONE", "message": "ok"}
    assert fb_multi_doc["filters"]["multi"]["bad_tbl"] == "{ broken }"


def test_m2_negative_corrupt_regex_and_never_worse_fail_open():
    """Negative: corrupt regex, non-matching command, and expanding replace rules fail open."""
    import importlib
    import tools.core.distill_log as dl

    assert importlib.util.find_spec("tools.core.declarative_filters") is not None
    df = importlib.import_module("tools.core.declarative_filters")
    raw = "line one\nline two"
    bad_spec = df.DeclarativeFilterSpecDTO(
        name="broken",
        match_command="[unclosed(",
        strip_lines_matching=("[also_broken",),
    )
    assert df.apply_declarative_filter("broken cmd", raw, bad_spec) == raw

    non_match = df.DeclarativeFilterSpecDTO(
        name="only_git",
        match_command=r"^git\b",
        exclude_command=r"(?:^|\s)--json\b",
        strip_lines_matching=("line",),
    )
    assert df.apply_declarative_filter("pytest -q", raw, non_match) == raw
    assert df.apply_declarative_filter("git log --json", raw, non_match) == raw

    expander = df.DeclarativeFilterSpecDTO(
        name="expander",
        match_command="^exp",
        replace_rules=(("line", "MUCH LONGER REPLACEMENT TEXT PAYLOAD"),),
    )
    assert df.apply_declarative_filter("exp run", raw, expander) == raw
    assert dl.parse_qa_json_report("plain text without json") is None
    assert dl.parse_qa_json_report('{"unrelated": 123}') is None


def test_m2_boundary_lossy_bytes_tail_and_on_empty():
    """Boundary: invalid UTF-8 OEM byte never drops trailing lines; on_empty/tail_lines/match_output."""
    import importlib
    import tools.core.distill_log as dl

    assert importlib.util.find_spec("tools.core.declarative_filters") is not None
    df = importlib.import_module("tools.core.declarative_filters")
    assert hasattr(dl, "decode_stream_lines_lossy")

    raw_bytes = b"first line\r\nbad \xff\xfe byte line\nfinal critical error\r\n"
    decoded = dl.decode_stream_lines_lossy(raw_bytes)
    assert len(decoded) == 3
    assert decoded[0] == "first line"
    assert "\ufffd" in decoded[1]
    assert decoded[2] == "final critical error"
    assert dl.decode_stream_lines_lossy(b"") == []

    # on_empty, tail_lines, keep_lines_matching, match_output short-circuit
    empty_spec = df.DeclarativeFilterSpecDTO(
        name="quiet",
        match_command="^q",
        strip_lines_matching=("^noise",),
        on_empty="quiet: ok",
    )
    assert df.apply_declarative_filter("q run", "noise one\nnoise two\n", empty_spec) == "quiet: ok"

    tail_spec = df.DeclarativeFilterSpecDTO(
        name="tailer",
        match_command="^t",
        keep_lines_matching=("^KEEP",),
        tail_lines=2,
        max_lines=5,
    )
    sample = "DROP\nKEEP 1\nKEEP 2\nKEEP 3\n"
    assert df.apply_declarative_filter("t run", sample, tail_spec) == "KEEP 2\nKEEP 3"

    short_spec = df.DeclarativeFilterSpecDTO(
        name="short",
        match_command="^s",
        match_output=(("ALL GREEN SUMMARY", "ok: all green"),),
    )
    assert df.apply_declarative_filter("s run", "line 1\nline 2\nALL GREEN SUMMARY\nline 4", short_spec) == "ok: all green"


def test_m2_resilience_recall_pointer_and_distill_truth_anchor():
    """CLI/Resilience: recall pointer is deterministic 12-hex SHA-256 and exit code truth anchor holds."""
    import hashlib
    import tools.core.distill_log as dl

    assert hasattr(dl, "compute_recall_pointer"), "compute_recall_pointer missing"
    payload = "FAILED test_x.py::test_y\nAssertionError: boom\n"
    expected_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
    ptr = dl.compute_recall_pointer(payload)
    assert ptr == f"[full output ref: {expected_hash}]"
    assert dl.compute_recall_pointer(payload) == ptr

    # Truth anchor: exit_code=1 with empty output after filtering still reports failure
    res = dl.distill("all quiet ok\n", exit_code=1, command="nonexistent-cmd")
    assert "ALL TESTS PASSED" not in res
    assert "RUNNER_NONZERO_EXIT" in res


def test_p2w1_positive_builtin_qa_pack_and_filters_dir(tmp_path):
    """Positive: 8 built-in QA TOML filters pass inline self-tests and .synapse/filters/*.toml loads cleanly."""
    import tools.core.declarative_filters as df

    specs, tests = df.load_builtin_filters_with_tests()
    names = {s.name for s in specs}
    for required in (
        "pre-commit",
        "pytest-summary",
        "playwright-noise",
        "vitest-noise",
        "git-compact",
        "npm-noise",
        "gradle-katalon",
        "docker-build",
    ):
        assert required in names, f"built-in filter {required} missing"
    report = df.run_declarative_filter_tests(specs, tests)
    assert report["passed"] is True, report["failures"]
    assert report["passed_count"] >= 8
    assert report["failed_count"] == 0

    filters_dir = tmp_path / ".synapse" / "filters"
    filters_dir.mkdir(parents=True)
    (filters_dir / "10_custom.toml").write_text(
        '[filters.my-lint]\nmatch_command = "^my-lint"\nstrip_lines_matching = ["^scanning"]\n',
        encoding="utf-8",
    )
    loaded = {s.name: s for s in df.load_declarative_filters(str(tmp_path))}
    assert "my-lint" in loaded
    assert df.apply_declarative_filter("my-lint src", "scanning 10 files\nerror L1\n", loaded["my-lint"]) == "error L1"
    # Project-local .synapse/filters.toml overrides .synapse/filters/*.toml
    (tmp_path / ".synapse" / "filters.toml").write_text(
        '[filters.my-lint]\nmatch_command = "^my-lint"\nstrip_lines_matching = ["^OVERRIDE"]\n',
        encoding="utf-8",
    )
    overridden = {s.name: s for s in df.load_declarative_filters(str(tmp_path))}
    assert df.apply_declarative_filter("my-lint src", "OVERRIDE\nkeep\n", overridden["my-lint"]) == "keep"


def test_p2w1_negative_and_boundary_corrupt_dropin_filter(tmp_path):
    """Negative & Boundary: unreadable/corrupt drop-in TOML in .synapse/filters/ is skipped without breaking built-ins."""
    import tools.core.declarative_filters as df

    filters_dir = tmp_path / ".synapse" / "filters"
    filters_dir.mkdir(parents=True)
    (filters_dir / "99_broken.toml").write_text("[filters.bad\nnot_toml", encoding="utf-8")
    (filters_dir / "notes.txt").write_text("ignore non-toml", encoding="utf-8")
    loaded = {s.name for s in df.load_declarative_filters(str(tmp_path))}
    assert "vitest-noise" in loaded
    assert "docker-build" in loaded
