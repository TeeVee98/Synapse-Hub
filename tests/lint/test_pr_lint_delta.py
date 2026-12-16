#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import json
from pathlib import Path
from tests.helpers.cli_harness import run_cli_inprocess
import sys

CLI = Path(__file__).resolve().parents[2] / "tools" / "core" / "cli.py"


def lint(target, base):
    return run_cli_inprocess(
        [sys.executable, "-I", str(CLI), "lint", str(target), "--repo",
         str(target.parent), "--base-dir", str(base), "--format", "json"],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )


def test_new_assertion_after_line_insertion(tmp_path):
    base, head = tmp_path / "base", tmp_path / "head"
    base.mkdir()
    head.mkdir()
    old = "def test_price():\n    result = 42\n    assert result == result\n"
    (base / "test_price.py").write_text(old, encoding="utf-8")
    path = head / "test_price.py"
    path.write_text("# inserted\n" + old, encoding="utf-8")
    shifted = lint(head, base)
    assert shifted.returncode == 0, shifted.stderr
    assert json.loads(shifted.stdout)["all_defects"] == []

    path.write_text("# inserted\n" + old + "    assert result == result\n", encoding="utf-8")
    changed = lint(head, base)
    assert changed.returncode == 1, changed.stderr
    findings = json.loads(changed.stdout)["all_defects"]
    assert len(findings) == 1
    finding = findings[0]
    assert Path(finding["file"]).name == "test_price.py"
    assert (finding["type"], finding["severity"], finding["line"]) == (
        "TAUTOLOGICAL_ASSERTION", "CRITICAL", 5)
    assert "expected value" in finding["message"]
    assert "same expression" in finding["message"]


def test_missing_base_is_an_error(tmp_path):
    result = lint(tmp_path, tmp_path / "missing")
    assert result.returncode == 2
    assert "Baseline comparison unavailable" in result.stderr
    assert not result.stdout.strip()



def test_file_wide_warning_survives_inserted_comment(tmp_path):
    base, head = tmp_path / "base", tmp_path / "head"
    base.mkdir()
    head.mkdir()
    (base / "test_empty.py").write_text("# empty suite\n", encoding="utf-8")
    (head / "test_empty.py").write_text("# inserted\n# empty suite\n", encoding="utf-8")
    result = lint(head, base)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["all_defects"] == []
