# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Check the CLI contracts that operators receive in both IDEs."""

from pathlib import Path
import re
import shlex

import pytest

from tools.core.sync_agent_rules import generate_slash_workflow_markdown

ROOT = Path(__file__).resolve().parents[1]
IDE_DIRS = {"claude": ".claude/commands", "windsurf": ".windsurf/workflows"}
# Each group of switches must occur in one runnable command.
REQUIRED = {
    "review": [("--plan", "--strict-solo", "--no-receipt"), ("--strict-solo", "--receipt-out")],
    "ship": [("--dry-run", "--skip-verify"), ("--review-receipt", "--plan")],
    "debug": [("--error", "--json"), ("--test-cmd", "--flaky-runs")],
    "super-plan": [("ambiguity-check", "--non-interactive"), ("run-pipeline", "--non-interactive")],
    "solo": [("--from-plan", "--strict-red"), ("--red", "--require-four-scenarios")],
    "manual": [("audit", "--spec", "--target"), ("green", "--spec", "--target"), ("mutation", "--threshold")],
    "teamwork": [("--plan", "--check-health"), ("--plan", "--manifest"), ("--run-status", "--json")],
}


@pytest.mark.parametrize("workflow", REQUIRED)
def test_renderer_positive_commands_are_complete(workflow):
    text = generate_slash_workflow_markdown(workflow, "claude")
    commands = [shlex.split(line) for line in re.findall(r"^agent-qa .+$", text, re.MULTILINE)]
    for group in REQUIRED[workflow]:
        assert any(cmd[:2] == ["agent-qa", workflow] and set(group) <= set(cmd) for cmd in commands), group


@pytest.mark.parametrize("name,ide", [("", "windsurf"), ("review", "invalid")])
def test_renderer_negative_and_boundary_inputs(name, ide):
    with pytest.raises(ValueError):
        generate_slash_workflow_markdown(name, ide)


@pytest.mark.parametrize("workflow", REQUIRED)
def test_renderer_cli_ide_headers_and_body(workflow):
    plain = generate_slash_workflow_markdown(workflow, "claude")
    wind = generate_slash_workflow_markdown(workflow.upper(), " WIndsurf ")
    assert wind.startswith("---\ndescription: Synapse-Hub /" + workflow + " workflow")
    assert wind.split("---\n\n", 1)[1] == plain
    assert ("# /" + workflow + " ") in plain
    assert "Thế Vị (@TeeVee98)" in plain


@pytest.mark.parametrize("ide,folder", IDE_DIRS.items())
@pytest.mark.parametrize("workflow", REQUIRED, ids=lambda name: "published_" + name.replace("-", "_"))
def test_published_matches_generator(workflow, ide, folder):
    published = (ROOT / folder / (workflow + ".md")).read_text(encoding="utf-8")
    assert published == generate_slash_workflow_markdown(workflow, ide)


# These clauses define which pieces of evidence are jointly required. A change
# from "and" to "or" can otherwise leave the example commands fully executable.
@pytest.mark.parametrize("workflow, clauses", [
    ("super-plan", ("model fit and the suggested path", "clean worktree is required",
                    "exit 3 and UNRESOLVED_FORK", "validate, mutate and calibrate",
                    "plan_path and stage artifacts", "90% kills and successful calibration",
                    "correct the plan before invoking solo")),
    ("review", ("worktree and its approved plan", "working tree and reports directory before and after",
                "M1` and keep `--strict-solo", "finding counts and snapshot identity",
                "passed=true and zero Must fix findings", "APPROVED_WITH_NOTES or CHANGES_REQUESTED",
                "offline or disabled checks may be skipped")),
    ("debug", ("error_signature and retain the fingerprint", "timeout, runner path and test collection",
               "two attempts fail")),
    ("ship", ("full DoD with zero skipped gates or valid signed proof", "stop before harvest")),
    ("solo", ("live mutation >=80% with applicable mutants", "After APPROVED call ship separately")),
    ("manual", ("full requirement coverage", "spec-mutation score of at least 80%")),
    ("teamwork", ("worker_completion_verified and a current approved integration review",)),
])
def test_renderer_evidence_and_stop_conditions(workflow, clauses):
    runbook = generate_slash_workflow_markdown(workflow).lower()
    for clause in clauses:
        assert clause.lower() in runbook
