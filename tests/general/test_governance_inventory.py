# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
from pathlib import Path
import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys

paths = [
    "tools/core/policy_pack.py",
    "tools/lint/lint_rules.py",
    "tools/lint/flaky_events.py",
    "tools/core/flaky_history.py",
    "tools/lint/flaky_governance.py",
    "tools/lint/quarantine_manifest.py",
    "tools/report/flaky_outbox.py",
    "tools/contrib/flaky_trackers.py",
    "tools/lint/flaky_ci.py",
]


def test_positive_registration():
    registered = json.loads(Path("tools/tools_schema.json").read_text(encoding="utf-8"))["excluded_internal_tools"]
    assert set(paths) <= registered.keys()
    assert all(registered[p]["classification"] == "internal_helper" for p in paths)


def test_negative_public_alias():
    schema = json.loads(Path("tools/tools_schema.json").read_text(encoding="utf-8"))
    assert not set(paths).intersection(item["path"] for item in schema["tools"].values())


def test_boundary_package_files():
    allow = json.loads(Path("package.json").read_text(encoding="utf-8"))["files"]
    assert all(path in allow or Path(path).parent.as_posix() in allow for path in paths)


def test_cli_packaged_imports():
    result = run_cli_inprocess(
        [sys.executable, "tools/core/cli.py", "flaky", "--ci", "report", "--help"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0 and "--run-meta" in result.stdout and "--apply" in result.stdout
