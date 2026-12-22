# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Reproduce the Gate 7 JSON emitted in GitHub Actions failed-step logs."""

import json
import sys
from pathlib import Path

import pytest
import yaml

from tools.heal.ci_auto_healer import collect_ci_failures, run_ci_auto_heal

MARKER = "[FAIL] Static Defect Sentinel detected critical issues in examples:"
PREFIX = "11 Quality Gates (impact)\tRun gates\t2026-12-21T16:06:35.3342785Z "
SOURCE = "examples/notice.spec.ts"
CODE = "UNAWAITED_ASYNC_ASSERTION"
ISSUE = {"file": SOURCE, "line": 2, "type": CODE, "severity": "CRITICAL"}
TEXT = "async function saved(page) {\n  expect(page).toHaveTitle('Saved');\n}\n"


def logged(report, prefix=PREFIX):
    block = MARKER + "\n" + json.dumps(report, indent=2)
    return "\n".join(prefix + line for line in block.splitlines()) + "\n"


@pytest.fixture
def project(tmp_path):
    repo = tmp_path / "checkout"
    target = repo / SOURCE
    target.parent.mkdir(parents=True)
    target.write_text(TEXT, encoding="utf8")
    evidence = tmp_path / "runner temp"
    evidence.mkdir()
    return repo, evidence / "ci_failed.log"


@pytest.mark.parametrize("prefix", [PREFIX, "", "2026-12-21T16:06:35Z "])
def test_positive_native_gate_without_extra_lint_step(project, prefix):
    repo, log = project
    report = {"defect_details": [{"file": SOURCE, "defects": [ISSUE]}], "all_defects": [ISSUE]}
    log.write_text("unrelated output\n" + logged(report, prefix) + "[GATE 8] next\n", encoding="utf8")
    result = run_ci_auto_heal(str(repo), str(log.parent), apply_patches=True,
                              verify_cmd=f'"{sys.executable}" -c "import pathlib; assert \'await expect\' in pathlib.Path(\'{SOURCE}\').read_text()"')
    assert result["status"] == "HEALED_AND_VERIFIED"
    assert result["verified"] and result["applied_count"] == result["failures_detected"] == 1
    assert (repo / SOURCE).read_text() == TEXT.replace("expect(", "await expect(")


def test_cli_resilience_mixed_reports_and_single_line_deduplicate(project):
    repo, log = project
    log.write_text(logged({"all_defects": [ISSUE, ISSUE]}) + f"{PREFIX}{CODE} at {SOURCE}:2:1\n"
                   + logged({"all_defects": [dict(ISSUE, file="examples/other.spec.ts")]}), encoding="utf8")
    result = collect_ci_failures(str(log.parent), repo_root=str(repo))
    assert sorted((Path(f["file"]).name, f["line"]) for f in result["failures"]) == [
        ("notice.spec.ts", "2"), ("other.spec.ts", "2")]
    dry = run_ci_auto_heal(str(repo), str(log.parent))
    assert dry["planned_count"] == 1 and not dry["verified"]
    assert (repo / SOURCE).read_text() == TEXT


@pytest.mark.parametrize("bad", [None, [], {}, {"all_defects": None}, {"all_defects": [None, {}, "text"]}])
def test_boundary_invalid_report_does_not_hide_later_valid_block(project, bad):
    repo, log = project
    log.write_text(MARKER + "\n{\n" + logged(bad) + logged({"all_defects": [ISSUE]}), encoding="utf8")
    failures = collect_ci_failures(str(log.parent), repo_root=str(repo))["failures"]
    assert len(failures) == 1 and failures[0]["line"] == "2"


@pytest.mark.parametrize("change", [{"line": 0}, {"line": True}, {"line": None}, {"type": None},
                                    {"file": None}, {"file": "../outside.ts"}, {"file": "C:\\tmp\\x.ts"},
                                    {"file": "examples/../outside.ts"}, {"severity": "WARNING"},
                                    {"type": "OTHER", "message": CODE}])
def test_negative_no_unsafe_or_unrelated_edits(project, change):
    repo, log = project
    log.write_text(logged({"all_defects": [ISSUE | change]}), encoding="utf8")
    assert collect_ci_failures(str(log.parent), repo_root=str(repo))["failures"] == []


def test_negative_unmarked_or_truncated_report_is_not_a_signal(project):
    repo, log = project
    log.write_text(json.dumps({"all_defects": [ISSUE]}) + "\n" + logged({"all_defects": [ISSUE]})[:-2], encoding="utf8")
    assert not collect_ci_failures(str(log.parent), repo_root=str(repo))["failures"]


def test_negative_symlink_to_external_source(project):
    repo, log = project
    outside = repo.parent / "outside.ts"
    outside.write_text(TEXT, encoding="utf8")
    (repo / "redirect.ts").symlink_to(outside)
    log.write_text(logged({"all_defects": [dict(ISSUE, file="redirect.ts")]}), encoding="utf8")
    assert not collect_ci_failures(str(log.parent), repo_root=str(repo))["failures"]


def test_resilience_failed_verification_rolls_back(project):
    repo, log = project
    log.write_text(logged({"all_defects": [ISSUE]}), encoding="utf8")
    result = run_ci_auto_heal(str(repo), str(log.parent), apply_patches=True,
                              verify_cmd=f'"{sys.executable}" -c "raise SystemExit(1)"')
    assert result["rolled_back"] and not result["verified"]
    assert (repo / SOURCE).read_text() == TEXT


def test_cli_download_and_verification_use_the_same_external_directory():
    workflow = Path(__file__).resolve().parents[2] / ".github/workflows/ci_auto_heal.yml"
    steps = yaml.safe_load(workflow.read_text(encoding="utf8"))["jobs"]["analyze-and-heal"]["steps"]
    download = next(s["run"] for s in steps if "gh run download" in s.get("run", ""))
    heal = next(s["run"] for s in steps if s.get("id") == "heal")
    assert 'gh run download "$TARGET_RUN_ID" --dir "$RUNNER_TEMP/ci-failure"' in download
    assert '--log-failed > "$RUNNER_TEMP/ci-failure/ci_failed.log"' in download
    assert '--artifacts-dir "$RUNNER_TEMP/ci-failure"' in heal
    assert "--verify-cmd \"python tools/core/verify_all.py --mode hub --tier impact\"" in heal
    assert "mkdir -p artifacts" not in download
