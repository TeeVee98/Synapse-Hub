# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98).
# SPDX-License-Identifier: MIT
"""Regression tests for empty and missing scan targets in both engines."""
import json
from pathlib import Path
import subprocess

import pytest

from tools.lint import infer_linter as lint

CLI = Path(__file__).resolve().parents[1] / "bin" / "agent-qa.js"


@pytest.mark.parametrize("engine", ["python", "native-js"])
@pytest.mark.parametrize("target", ["missing", "empty", "ignored", "notes.md", "tests"])
def test_cli_positive_negative_and_boundary(tmp_path, engine, target):
    (tmp_path / "empty").mkdir()
    (tmp_path / "ignored/node_modules").mkdir(parents=True)
    (tmp_path / "ignored/node_modules/sample.js").write_text("alert(1)")
    (tmp_path / "notes.md").write_text("no code")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_ok.py").write_text("def test_value():\n    assert len('a') == 1\n")
    result = subprocess.run(["node", str(CLI), "lint", target, "--engine", engine, "--format", "json"],
                            cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=30)
    assert result.returncode == (0 if target == "tests" else 2), result.stdout + result.stderr
    report = json.loads(result.stdout)
    if target == "tests":
        assert report["total_scripts"] == 1 and report["critical_defects"] == 0
    else:
        assert report["total_scripts"] == 0 and report["error"] == "NO_ELIGIBLE_FILES"
        assert "No eligible" in result.stderr


def test_negative_empty_scan_preserves_baseline(tmp_path):
    baseline = tmp_path / "baseline.json"
    baseline.write_text('["keep"]')
    assert lint.run_infer_linter(str(tmp_path), generate_baseline_path=baseline) == 2
    assert baseline.read_text() == '["keep"]'


@pytest.mark.parametrize("fmt", ["text", "sarif", "junit", "json"])
def test_boundary_no_default_tests(tmp_path, fmt, capsys):
    assert lint.run_infer_linter(repo_root=tmp_path, output_format=fmt) == 2
    assert "No eligible" in capsys.readouterr().err


def test_positive_explicit_changed_only_no_changes(tmp_path, monkeypatch):
    (tmp_path / "test_real.py").write_text("def test_ok():\n    assert len('a') == 1\n")
    monkeypatch.setattr(lint, "get_git_changed_files", lambda root: set())
    assert lint.run_infer_linter(str(tmp_path), changed_only=True) == 0
    assert lint.run_infer_linter(str(tmp_path / "absent"), changed_only=True) == 2


@pytest.mark.parametrize("engine", ["python", "native-js"])
def test_negative_one_critical_defect_is_not_an_empty_scan(tmp_path, engine):
    spec = tmp_path / "login.spec.ts"
    spec.write_text("import { test } from '@playwright/test';\n"
                    "test('dashboard', async ({ page }) => {\n"
                    "  await page.waitForTimeout(5000);\n});\n", encoding="utf-8")
    result = subprocess.run(["node", str(CLI), "lint", str(spec), "--engine", engine, "--format", "json"],
                            cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=30)
    report = json.loads(result.stdout)
    assert report["total_scripts"] == 1 and report["critical_defects"] == 1
    assert "error" not in report and result.returncode == 1
