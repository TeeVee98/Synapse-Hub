

# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Public CLI acceptance in a disposable Git project."""

from pathlib import Path
import hashlib
import json
import re
import shlex
import tempfile
import os
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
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

    evidence_dir = os.environ.get("SYNAPSE_WORKFLOW_EVIDENCE_DIR")
    if evidence_dir:
        destination = Path(evidence_dir)
        destination.mkdir(parents=True, exist_ok=True)
        candidate = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()

    def snapshot():
        return {
            file.relative_to(tmp_path).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest()
            for file in tmp_path.rglob("*") if file.is_file()
            and ".git" not in file.relative_to(tmp_path).parts
        }

    def run(*args):
        env = {**os.environ, "SYNAPSE_OFFLINE": "1"}
        if installed:
            env.pop("PYTHONPATH", None)
        else:
            env["PYTHONPATH"] = str(ROOT)
        before = snapshot() if evidence_dir else {}
        result = subprocess.run(
            [*prefix, *args], cwd=tmp_path, env=env,
            capture_output=True, encoding="utf-8", check=False, timeout=60,
        )
        if evidence_dir:
            after = snapshot()
            record = {
                "commit": candidate, "installed_client": installed, "platform": sys.platform,
                "command": list(args), "exit_code": result.returncode,
                "stdout_sha256": hashlib.sha256(result.stdout.encode("utf-8")).hexdigest(),
                "stderr_sha256": hashlib.sha256(result.stderr.encode("utf-8")).hexdigest(),
                "changed_files": {p: after.get(p) for p in sorted(before.keys() | after.keys())
                                  if before.get(p) != after.get(p)},
            }
            if "--json" in args and result.stdout.strip():
                payload = json.loads(result.stdout)
                record["outcome"] = {key: payload[key] for key in ("status", "passed", "verdict", "dry_run", "dispatch_status", "worker_completion_verified") if key in payload}
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".json",
                                             dir=destination, delete=False) as log:
                json.dump(record, log, ensure_ascii=False, indent=2)
        return result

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


def _runbook_commands(workflow):
    text = (ROOT / ".windsurf" / "workflows" / (workflow + ".md")).read_text(encoding="utf-8")
    return [shlex.split(line)[1:] for line in text.splitlines() if line.startswith("agent-qa ")]


def _unknown_switches(argv, help_text):
    accepted = set(re.findall(r"(?<![\w-])--[a-z][a-z0-9-]*", help_text))
    return {arg for arg in argv if arg.startswith("--")} - accepted


@pytest.mark.parametrize("workflow", COMMANDS)
def test_published_cli_examples_match_parser(invoke, workflow):
    commands = _runbook_commands(workflow)
    assert commands
    help_by_parser = {}
    for args in commands:
        parser = tuple(args[:2] if args[0] == "super-plan" else args[:1])
        if parser not in help_by_parser:
            result = invoke(*parser, "--help")
            assert result.returncode == 0, result.stderr
            help_by_parser[parser] = result.stdout
        help_text = help_by_parser[parser]
        assert not _unknown_switches(args, help_text), args
        assert _unknown_switches([*args, "--invalid-runbook-option"], help_text) == {"--invalid-runbook-option"}


@pytest.mark.parametrize("workflow, marker, exit_code, field, expected", [
    ("debug", "--error", 0, "status", "TRIAGED"),
    ("manual", "audit", 1, "passed", False),
    ("review", "--no-receipt", 1, "passed", False),
    ("ship", "--dry-run", 1, "passed", False),
    ("solo", "--from-plan", 1, None, None),
    ("super-plan", "ambiguity-check", 3, "status", "UNRESOLVED_FORK"),
    ("teamwork", "--run-status", 1, "passed", False),
])
def test_run_rendered_example_in_fixture(invoke, tmp_path, workflow, marker, exit_code, field, expected):
    args = next(cmd for cmd in _runbook_commands(workflow) if marker in cmd)
    # The disposable repository contains app.py but no plan, suite, or cached assignment.
    if workflow == "teamwork":
        args = ["unknown-fixture-run" if token == "RUN_ID" else token for token in args]
    result = invoke(*args)
    assert result.returncode == exit_code, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    if field:
        assert payload[field] == expected
    else:
        assert payload["plan_execution"]["passed"] is False
    if workflow == "debug":
        assert payload["auto_heal_diagnosis"]["error_signature"] == args[args.index("--error") + 1]
    if workflow == "review":
        assert not (tmp_path / "reports" / "code_review_receipt.json").exists()


def test_ci_archives_source_and_installed_command_evidence():
    workflow = (ROOT / ".github/workflows/ci_quality_gates.yml").read_text(encoding="utf-8")
    job = workflow.split("  workflow-release-acceptance:\n", 1)[1].split("\n  static-gates:", 1)[0]
    for lane in ("source", "client"):
        assert f"SYNAPSE_WORKFLOW_EVIDENCE_DIR: reports/workflow-evidence/{lane}" in job
    assert "reports/workflow-evidence/" in job.split("path: |", 1)[1]
    assert "github.sha" in job


def test_macos_acceptance_capacity_guard():
    import yaml

    jobs = yaml.safe_load((ROOT / ".github/workflows/ci_quality_gates.yml").read_text())["jobs"]
    lane = jobs["workflow-release-acceptance"]
    selector = lane["runs-on"]
    for clause in ("matrix.os == 'macos-latest'", "github.event_name == 'push'",
                   "github.ref == 'refs/heads/main'", "vars.MACOS_ARM_XLARGE == 'true'",
                   "&& 'macos-latest-xlarge' || matrix.os"):
        assert clause in selector
    guard = lane["steps"][0]
    assert guard["if"] == "matrix.os == 'macos-latest'"
    assert 'RUNNER_ARCH' in guard["run"] and 'uname -m' in guard["run"]
    summary = jobs["dod-acceptance"]
    assert "workflow-release-acceptance" in summary["needs"]
    assert any("classify_job" in step.get("run", "") for step in summary["steps"])
