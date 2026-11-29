

# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Public CLI acceptance in a disposable Git project."""

from pathlib import Path
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = ("super-plan", "solo", "review", "teamwork", "debug", "manual", "ship")


@pytest.fixture
def invoke(tmp_path):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, capture_output=True, check=True)

    git("init", "-q")
    (tmp_path / ".gitignore").write_text("reports/\n.synapse/\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    git("add", "app.py")
    git("-c", "user.email=qa@example.test", "-c", "user.name=QA", "commit", "-qm", "fixture")

    installed = os.environ.get("SYNAPSE_ACCEPTANCE_CLIENT") == "1"
    if installed:
        launcher = shutil.which("agent-qa")
        assert launcher, "Installed client CLI was not found"
        prefix = [launcher]
    else:
        prefix = [sys.executable, "-m", "tools.core.cli"]

    def run(*args):
        env = {**os.environ, "SYNAPSE_OFFLINE": "1"}
        if installed:
            env.pop("PYTHONPATH", None)
        else:
            env["PYTHONPATH"] = str(ROOT)
        return subprocess.run(
            [*prefix, *args], cwd=tmp_path, env=env,
            capture_output=True, encoding="utf-8", check=False, timeout=60,
        )

    return run


@pytest.mark.parametrize("command", COMMANDS)
def test_release_positive_public_cli_help(invoke, command):
    result = invoke(command, "--help")
    assert result.returncode == 0
    assert "usage:" in result.stdout.lower() or "usage:" in result.stderr.lower()


@pytest.mark.parametrize("args,key", [
    (("super-plan", "route", "--task", "Inspect local release fixture", "--files", "app.py"), "tier"),
    (("solo", "--status"), "protocol"),
    (("review",), "verdict"),
    (("teamwork", "--check-health"), "broker_health"),
    (("debug", "--no-cache"), "status"),
    (("manual", "--fields", "email"), "status"),
])
def test_release_cli_positive_machine_readable_status(invoke, args, key):
    result = invoke(*args, "--json")
    assert result.returncode == 0, result.stderr + result.stdout
    payload = json.loads(result.stdout)
    assert key in payload or args[0] == "solo" and key in payload.get("status", {})


@pytest.mark.parametrize("args", [
    ("super-plan", "validate", "--file", "missing.md"),
    ("solo", "--from-plan", "missing.md"),
    ("review", "--branch", "missing-release-ref"),
    ("teamwork", "--plan", "missing.md"),
    ("debug", "--junit", "missing.xml", "--no-cache"),
    ("manual", "--fields", "field-that-does-not-exist"),
    ("ship", "--review-receipt", "missing.json", "--dry-run"),
])
def test_release_negative_and_boundary_are_structured(invoke, args):
    result = invoke(*args, "--json")
    assert result.returncode != 0
    assert isinstance(json.loads(result.stdout), dict)
    if args[0] == "super-plan":
        assert json.loads(result.stdout)["passed"] is False


def test_release_resilience_rechecks_stale_ship_receipt(invoke, tmp_path):
    artifact = tmp_path / "reports" / "release-receipt.json"
    reviewed = invoke("review", "--receipt-out", str(artifact), "--json")
    assert reviewed.returncode == 0, reviewed.stderr + reviewed.stdout
    assert json.loads(reviewed.stdout)["verdict"] == "APPROVED"
    ship_args = ("ship", "--dry-run", "--skip-verify", "--review-receipt", str(artifact), "--json")
    dry = invoke(*ship_args)
    assert dry.returncode == 0
    assert json.loads(dry.stdout)["review_gate"]["passed"]
    (tmp_path / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    blocked = invoke(*ship_args)
    assert blocked.returncode == 1
    assert not json.loads(blocked.stdout)["review_gate"]["passed"]


def test_release_ci_includes_all_supported_os_lanes():
    workflow = (ROOT / ".github/workflows/ci_quality_gates.yml").read_text(encoding="utf-8")
    acceptance = workflow.split("  workflow-release-acceptance:\n", 1)
    assert len(acceptance) == 2
    assert "os: [ubuntu-latest, macos-latest, windows-latest]" in acceptance[1]


def test_release_validate_missing_structured_handler(tmp_path, capsys):
    from argparse import Namespace

    from tools.design.super_plan_engine import _cli_handle_validate

    result = _cli_handle_validate(Namespace(file=str(tmp_path / "missing.md"), json=True))
    payload = json.loads(capsys.readouterr().out)
    assert result == 1 and payload["passed"] is False
    assert len(payload["issues"]) == 1 and "missing.md" in payload["issues"][0]
