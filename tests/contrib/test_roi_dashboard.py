#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario TDD Suite for Milestones 6 & 7:
  100% Local Git-History Executive ROI Analyzer & Zero-CDN HTML Dashboard.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CLI_PY = REPO_ROOT / "tools" / "core" / "cli.py"


def _git(repo: Path, *args: str) -> None:
    env = dict(os.environ)
    env.setdefault("GIT_AUTHOR_NAME", "QA Engineer")
    env.setdefault("GIT_AUTHOR_EMAIL", "qa@example.local")
    env.setdefault("GIT_COMMITTER_NAME", "QA Engineer")
    env.setdefault("GIT_COMMITTER_EMAIL", "qa@example.local")
    subprocess.run(
        ["git", *args],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )


def _init_git_repo_with_remediations(root: Path) -> tuple[Path, str]:
    """Creates a local git repo introducing and then fixing fake pass, hard sleep, and secret leak."""
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init")
    _git(root, "config", "user.name", "QA Engineer")
    _git(root, "config", "user.email", "qa@example.local")

    fake_secret = "ghp_" + ("A" * 36)
    delay_fn = "".join(["ti", "me.", "sl", "eep"])
    sleep_call = f"{delay_fn}(5)"
    tests_dir = root / "tests"
    tests_dir.mkdir(exist_ok=True)
    bad_test = tests_dir / "test_checkout.py"
    bad_test.write_text(
        "import time\n\n"
        "def test_checkout_flow():\n"
        f"    token = '{fake_secret}'\n"
        f"    {sleep_call}\n"
        "    try:\n"
        "        do_checkout(token)\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )
    _git(root, "add", ".")
    _git(root, "commit", "-m", "Add initial flaky checkout test <script>alert(1)</script>")

    bad_test.write_text(
        "import os\n\n"
        "def test_checkout_flow():\n"
        "    token = os.environ.get('GH_TOKEN', '')\n"
        "    result = do_checkout(token)\n"
        "    assert result.status == 'CONFIRMED'\n",
        encoding="utf-8",
    )
    _git(root, "add", ".")
    _git(root, "commit", "-m", "Remediate fake pass, hard sleep, and secret leak")
    return root, fake_secret


def test_git_history_roi_and_redaction_positive(tmp_path: Path) -> None:
    """Positive & Security: Quantifies fake passes, hard sleeps, and secret leaks with zero secret echo or CDN."""
    from tools.contrib import roi_history_analyzer, dashboard_generator

    repo, fake_secret = _init_git_repo_with_remediations(tmp_path / "roi_repo")
    report = roi_history_analyzer.analyze_git_roi_history(str(repo), max_commits=50, since_days=365)

    assert report.is_git_repo is True
    assert report.error_code is None
    assert report.analyzed_commits == 2
    assert report.fake_passes_blocked == 1
    assert report.hard_sleeps_eliminated == 1
    assert report.secret_leaks_prevented == 1
    assert report.total_defects_prevented == 3
    assert report.estimated_hours_saved == 6.0
    assert report.top_improved_files == (("tests/test_checkout.py", 3),)
    assert len(report.weekly_trend) == 1
    assert report.weekly_trend[0][1] == 3
    assert len(report.findings) == 3
    assert all(len(f.commit_hash) == 12 for f in report.findings)

    # Strict secret redaction in serialized report
    report_json = json.dumps(roi_history_analyzer.report_to_dict(report))
    assert fake_secret not in report_json

    # Zero-CDN & XSS-escaped HTML Executive ROI Dashboard
    out_html = tmp_path / "ROI_DASHBOARD.html"
    generated_path = dashboard_generator.generate_roi_dashboard(
        str(repo),
        output_path=str(out_html),
        max_commits=50,
        since_days=365,
        default_lang="en",
    )
    assert Path(generated_path).is_file()
    html_text = Path(generated_path).read_text(encoding="utf-8")
    assert fake_secret not in html_text
    assert "<script>alert(1)</script>" not in html_text
    assert "https://cdn." not in html_text
    assert "<svg" in html_text
    assert "Executive ROI" in html_text


def test_roi_analyzer_negative_non_git_and_branch_injection(tmp_path: Path) -> None:
    """Negative: Non-git directory returns controlled error_code; unsafe branch triggers ValueError."""
    from tools.contrib import roi_history_analyzer

    plain_dir = tmp_path / "not_a_git_repo"
    plain_dir.mkdir()
    res = roi_history_analyzer.analyze_git_roi_history(str(plain_dir))
    assert res.is_git_repo is False
    assert res.error_code == "NOT_A_GIT_REPO"
    assert res.total_defects_prevented == 0

    with pytest.raises(ValueError):
        roi_history_analyzer.analyze_git_roi_history(str(plain_dir), branch="--exec=touch /tmp/pwn")


def test_roi_analyzer_boundary_empty_repo_and_zero_commits(tmp_path: Path) -> None:
    """Boundary: Empty git repository (0 commits) and max_commits=0 return clean zero metrics."""
    from tools.contrib import roi_history_analyzer

    empty_git = tmp_path / "empty_git"
    empty_git.mkdir()
    _git(empty_git, "init")
    res_empty = roi_history_analyzer.analyze_git_roi_history(str(empty_git))
    assert res_empty.is_git_repo is True
    assert res_empty.analyzed_commits == 0
    assert res_empty.total_defects_prevented == 0
    assert res_empty.estimated_hours_saved == 0.0

    repo, _ = _init_git_repo_with_remediations(tmp_path / "zero_limit_repo")
    res_zero = roi_history_analyzer.analyze_git_roi_history(str(repo), max_commits=0)
    assert res_zero.analyzed_commits == 0
    assert res_zero.total_defects_prevented == 0


def test_roi_cli_and_dashboard_mode_resilience(tmp_path: Path) -> None:
    """Resilience / CLI Contract: Both `roi --json` and `dashboard --mode roi` exit 0 with valid output."""
    repo, fake_secret = _init_git_repo_with_remediations(tmp_path / "cli_roi_repo")
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1", SYNAPSE_QUIET="1")

    proc_roi = subprocess.run(
        [sys.executable, str(CLI_PY), "roi", str(repo), "--since", "365", "--json"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert proc_roi.returncode == 0, proc_roi.stderr
    payload = json.loads(proc_roi.stdout)
    assert payload["total_defects_prevented"] >= 3
    assert fake_secret not in proc_roi.stdout

    out_html = tmp_path / "cli_dash_roi.html"
    proc_dash = subprocess.run(
        [sys.executable, str(CLI_PY), "dashboard", str(repo), "--mode", "roi", "--out", str(out_html)],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert proc_dash.returncode == 0, proc_dash.stderr
    assert out_html.is_file()
    assert fake_secret not in out_html.read_text(encoding="utf-8")


def test_roi_internal_helpers_and_exact_arithmetic(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Mutation-hardening unit checks for branch validation, delta subtraction, week buckets, and CLI text/exit paths."""
    from tools.contrib import roi_history_analyzer as rha

    assert rha._should_ignore_roi_path("") is True
    assert rha._should_ignore_roi_path("examples/suite/node_modules/playwright/types/test.d.ts") is True
    assert rha._should_ignore_roi_path("dist/app.min.js") is True
    assert rha._should_ignore_roi_path("package-lock.json") is True
    assert rha._should_ignore_roi_path("tests/test_checkout.py") is False

    # Branch validation edge cases
    assert rha._validate_branch_name(None) is None
    assert rha._validate_branch_name("   ") is None
    assert rha._validate_branch_name("feature/roi-1.0") == "feature/roi-1.0"
    for bad_br in ("-flag", "main..dev", "bad branch", "a;rm"):
        with pytest.raises(ValueError):
            rha._validate_branch_name(bad_br)

    # Week bucket & multiline except counting
    assert rha._week_bucket("2026-12-13") == "2026-W50"
    assert rha._week_bucket("invalid-date") == "unknown"
    assert rha._count_multiline_swallowed_except(["try:", "except Exception:", "    pass", "except ValueError:", "    pass"]) == 2
    assert rha._count_multiline_swallowed_except(["except Exception:", "    raise"]) == 0

    # Net delta subtraction (removed - added): net > 0 kept, net <= 0 ignored
    tok = "ghp_" + ("B" * 36)
    delay_fn = "".join(["ti", "me.", "sl", "eep"])
    swallow_line = "".join(["exc", "ept Exception", ": ", "pa", "ss"])
    sleep_one = f"{delay_fn}(1)"
    sleep_two = f"{delay_fn}(2)"
    findings_net = rha._analyze_file_diff(
        "abcdef1234567890",
        "2026-12-13",
        "Dev",
        "tests/a.py",
        deleted_lines=[
            sleep_one,
            sleep_two,
            swallow_line,
            f"k1 = '{tok}'",
            f"k2 = '{tok}'",
        ],
        added_lines=[
            sleep_one,
            swallow_line,
            f"k1 = '{tok}'",
        ],
    )
    by_cat = {f.category: f.delta_remediated for f in findings_net}
    assert by_cat == {"hard_sleep": 1, "secret_leak": 1}
    assert all(len(f.commit_hash) == 12 for f in findings_net)

    # Direct main() text, json+out, negative non-git, and invalid branch exit codes
    repo, _ = _init_git_repo_with_remediations(tmp_path / "direct_main_repo")
    assert rha.analyze_git_roi_history(str(repo), max_commits=-1).analyzed_commits == 0
    rep_all_time = rha.analyze_git_roi_history(str(repo), max_commits=10, since_days=0, branch="HEAD")
    assert rep_all_time.total_defects_prevented == 3
    assert rep_all_time.estimated_hours_saved == 6.0

    rc_text = rha.main([str(repo), "--since", "365"])
    out_text = capsys.readouterr().out
    assert rc_text == 0
    assert "Fake Passes Blocked     : 1" in out_text
    assert "Hard Sleeps Eliminated  : 1" in out_text
    assert "Secret Leaks Prevented  : 1" in out_text
    assert "Estimated QA Hours Saved: 6.0 hrs" in out_text

    out_html = tmp_path / "direct_roi.html"
    rc_json_out = rha.main([str(repo), "--since", "365", "--out", str(out_html), "--json"])
    json_out = json.loads(capsys.readouterr().out)
    assert rc_json_out == 0
    assert json_out["html_path"] == str(out_html)
    assert out_html.is_file()

    plain = tmp_path / "plain_dir"
    plain.mkdir()
    assert rha.main([str(plain)]) == 1
    assert rha.main([str(repo), "--branch=--exec=bad"]) == 2

    # DTO immutability contracts & _is_git_repository negative/error boundaries
    from dataclasses import FrozenInstanceError
    from unittest.mock import patch

    with pytest.raises(FrozenInstanceError):
        setattr(findings_net[0], "category", "mutated")
    with pytest.raises(FrozenInstanceError):
        setattr(rep_all_time, "repo_name", "mutated")

    assert rha._is_git_repository(tmp_path / "nonexistent_dir_xyz", 5) is False
    fake_res_false = subprocess.CompletedProcess(args=["git"], returncode=0, stdout="false\n", stderr="")
    with patch("subprocess.run", return_value=fake_res_false):
        assert rha._is_git_repository(plain, 5) is False
    fake_res_err = subprocess.CompletedProcess(args=["git"], returncode=128, stdout="true\n", stderr="")
    with patch("subprocess.run", return_value=fake_res_err):
        assert rha._is_git_repository(plain, 5) is False
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="git", timeout=1)):
        assert rha._is_git_repository(plain, 5) is False
    with patch("subprocess.run", side_effect=subprocess.CalledProcessError(128, "git")):
        assert rha._is_git_repository(plain, 5) is False

