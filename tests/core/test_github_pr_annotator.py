#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_github_pr_annotator.py — 4-Scenario Verification Suite for GitHub PR Inline Annotator
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import io
import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

from tools.core.gates.base import GateFindingDTO
from tools.report.github_pr_annotator import (
    STICKY_COMMENT_MARKER,
    PrAnnotationConfigDTO,
    escape_workflow_command_property,
    escape_workflow_command_value,
    format_workflow_command,
    parse_unified_diff_changed_lines,
    publish_pr_annotations,
)


def _sample_findings(count: int = 2) -> List[GateFindingDTO]:
    return [
        GateFindingDTO(
            gate_key="gate_3_clean_pom",
            rule_id="SYNAPSE004",
            message=f"Raw selector violation #{i}",
            file_path="tests/login.spec.ts",
            line=10 + i,
            column=3,
            level="error",
            remediation="Encapsulate locator in LoginPage.",
        )
        for i in range(count)
    ]


# ---------------------------------------------------------------------------
# 1. POSITIVE: Workflow Commands + Diff-Scoped PR Review + Sticky Summary + Step Summary
# ---------------------------------------------------------------------------


def test_positive_pr_annotator_emits_commands_review_and_step_summary(tmp_path: Path) -> None:
    diff_text = (
        "+stray line before any file header\n"
        "diff --git a/tests/deleted.ts b/tests/deleted.ts\n"
        "--- a/tests/deleted.ts\n"
        "+++ /dev/null\n"
        "@@ -1,2 +0,0 @@\n"
        "+must ignore deleted file\n"
        "diff --git a/tests/login.spec.ts b/tests/login.spec.ts\n"
        "--- a/tests/login.spec.ts\n"
        "+++ b/tests/login.spec.ts\n"
        "+stray line before hunk\n"
        "@@ invalid hunk header @@\n"
        "+stray line after invalid hunk\n"
        "@@ -9,3 +10,4 @@\n"
        "-  old removed line\n"
        "+  await page.locator('#a').click();\n"
        "   context line\n"
        "+  await page.locator('#b').click();\n"
    )
    changed = parse_unified_diff_changed_lines(diff_text)
    assert changed == {"tests/login.spec.ts": (10, 12)}

    # Verify warning & notice workflow command severity mapping
    warn_cmd = format_workflow_command(GateFindingDTO("g", "SYNAPSE003", "sleep", "a.ts", 2, level="warning"))
    note_cmd = format_workflow_command(GateFindingDTO("g", "SYNAPSE008", "note", "a.ts", 3, level="note"))
    assert warn_cmd.startswith("::warning ")
    assert note_cmd.startswith("::notice ")

    # Default post_summary_comment must be True and DTOs must be frozen
    default_cfg = PrAnnotationConfigDTO(mode="both", repo_slug="TeeVee98/Synapse-Hub", pr_number=1, commit_sha="a" * 40)
    assert default_cfg.post_summary_comment is True
    with pytest.raises(FrozenInstanceError):
        default_cfg.mode = "off"  # type: ignore[misc]

    calls: List[Tuple[str, str, Optional[Dict[str, Any]]]] = []

    def fake_http(method: str, url: str, headers: Dict[str, str], payload: Optional[Dict[str, Any]], timeout: float) -> Tuple[int, Any]:
        calls.append((method, url, payload))
        if method == "GET":
            return 200, []
        return 201, {"id": 99}

    buf = io.StringIO()
    summary_file = tmp_path / "step_summary.md"
    cfg = PrAnnotationConfigDTO(
        mode="both",
        repo_slug="TeeVee98/Synapse-Hub",
        pr_number=42,
        commit_sha="a" * 40,
        max_inline_comments=30,
        post_summary_comment=True,
        step_summary_path=str(summary_file),
        sarif_file="reports/synapse_quality.sarif",
    )
    findings = [
        GateFindingDTO("gate_3_clean_pom", "SYNAPSE004", "Raw selector #0", "tests/login.spec.ts", 10, 3, "error", "Use LoginPage"),
        GateFindingDTO("gate_3_clean_pom", "SYNAPSE004", "Raw selector #1", "tests/login.spec.ts", 12, 3, "error", "Use LoginPage"),
    ]
    outcome = publish_pr_annotations(
        findings=findings,
        gate_summary={"total": 11, "passed": 10, "failed": 1},
        config=cfg,
        changed_lines_by_file=changed,
        github_token="ghs_dummy_token_for_unit_test",
        http_request=fake_http,
        out_stream=buf,
    )
    with pytest.raises(FrozenInstanceError):
        outcome.inline_comments_posted = 99  # type: ignore[misc]
    assert outcome.workflow_commands_emitted == 2
    assert outcome.inline_comments_posted == 2
    assert outcome.summary_comment_action == "created"
    assert outcome.step_summary_written is True
    assert "::error file=tests/login.spec.ts,line=10,col=3,title=Synapse Hub [SYNAPSE004]::" in buf.getvalue()
    assert STICKY_COMMENT_MARKER in summary_file.read_text(encoding="utf-8")
    assert any(m == "POST" and "/pulls/42/reviews" in u for m, u, _ in calls)
    assert any(m == "POST" and "/issues/42/comments" in u for m, u, _ in calls)


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Fork PR HTTP 403 Fallback, Injection Escaping & Invalid Slug Rejection
# ---------------------------------------------------------------------------


def test_negative_fork_pr_403_degrades_gracefully_and_escapes_commands() -> None:
    # Command injection payloads must be percent-escaped
    malicious = GateFindingDTO(
        gate_key="gate_3_clean_pom",
        rule_id="SYNAPSE004",
        message="bad\n::set-env name=PWN::100%",
        file_path="tests/a:b,c.ts",
        line=5,
        level="error",
    )
    cmd = format_workflow_command(malicious)
    assert "\n" not in cmd
    assert "%0A" in cmd and "%25" in cmd
    assert "a%3Ab%2Cc.ts" in cmd
    assert escape_workflow_command_value("100%\r\n") == "100%25%0D%0A"
    assert escape_workflow_command_property("a:b,c") == "a%3Ab%2Cc"

    # Fork PR read-only token returning HTTP 403 must degrade without crashing
    def forbidden_http(method: str, url: str, headers: Dict[str, str], payload: Optional[Dict[str, Any]], timeout: float) -> Tuple[int, Any]:
        return 403, {"message": "Resource not accessible by integration"}

    buf = io.StringIO()
    cfg = PrAnnotationConfigDTO(
        mode="both",
        repo_slug="TeeVee98/Synapse-Hub",
        pr_number=7,
        commit_sha="b" * 40,
    )
    outcome = publish_pr_annotations(
        findings=_sample_findings(1),
        gate_summary={"total": 11, "passed": 10, "failed": 1},
        config=cfg,
        changed_lines_by_file={"tests/login.spec.ts": (10,)},
        github_token="ghs_readonly_fork",
        http_request=forbidden_http,
        out_stream=buf,
    )
    assert outcome.workflow_commands_emitted == 1
    assert outcome.inline_comments_posted == 0
    assert outcome.summary_comment_action == "fallback_readonly"
    assert outcome.degraded_reason and "403" in outcome.degraded_reason

    # Invalid repo slug or SHA fails closed
    bad_cfg = PrAnnotationConfigDTO(mode="pr-review", repo_slug="../escape", pr_number=1, commit_sha="c" * 40)
    with pytest.raises(ValueError):
        publish_pr_annotations(_sample_findings(1), {}, bad_cfg, github_token="tok", http_request=forbidden_http, out_stream=buf)


# ---------------------------------------------------------------------------
# 3. BOUNDARY: 0 Findings Green Summary & 75 Findings Capped at 30 with Overflow
# ---------------------------------------------------------------------------


def test_boundary_empty_findings_and_75_findings_overflow_cap(tmp_path: Path) -> None:
    buf = io.StringIO()
    summary_file = tmp_path / "green.md"
    cfg_empty = PrAnnotationConfigDTO(
        mode="workflow-commands",
        repo_slug="TeeVee98/Synapse-Hub",
        pr_number=None,
        commit_sha="d" * 40,
        post_summary_comment=False,
        step_summary_path=str(summary_file),
    )
    out_empty = publish_pr_annotations([], {"total": 11, "passed": 11, "failed": 0}, cfg_empty, out_stream=buf)
    assert out_empty.workflow_commands_emitted == 0
    assert "PASS" in summary_file.read_text(encoding="utf-8")

    # 75 findings capped at 30 inline comments (overflow = 45) & 50 workflow commands
    many = _sample_findings(75)
    changed_all = {"tests/login.spec.ts": tuple(range(10, 90))}
    posted_batches: List[int] = []

    def ok_http(method: str, url: str, headers: Dict[str, str], payload: Optional[Dict[str, Any]], timeout: float) -> Tuple[int, Any]:
        if "/reviews" in url and payload:
            posted_batches.append(len(payload.get("comments", [])))
        return 200, []

    buf2 = io.StringIO()
    cfg_many = PrAnnotationConfigDTO(
        mode="both",
        repo_slug="TeeVee98/Synapse-Hub",
        pr_number=88,
        commit_sha="e" * 40,
        max_inline_comments=30,
        post_summary_comment=False,
    )
    out_many = publish_pr_annotations(
        findings=many,
        gate_summary={"total": 11, "passed": 10, "failed": 1},
        config=cfg_many,
        changed_lines_by_file=changed_all,
        github_token="tok",
        http_request=ok_http,
        out_stream=buf2,
    )
    assert out_many.workflow_commands_emitted == 50
    assert out_many.inline_comments_posted == 30
    assert out_many.overflow_findings_count == 45
    assert posted_batches == [30]


# ---------------------------------------------------------------------------
# 4. RESILIENCE & CLI CONTRACT: Sticky Comment Upsert & --json CLI
# ---------------------------------------------------------------------------


def test_resilience_sticky_comment_updates_in_place_and_cli_json(tmp_path: Path) -> None:
    methods: List[Tuple[str, str]] = []

    def upsert_http(method: str, url: str, headers: Dict[str, str], payload: Optional[Dict[str, Any]], timeout: float) -> Tuple[int, Any]:
        methods.append((method, url))
        if method == "GET":
            return 200, [{"id": 555, "body": f"{STICKY_COMMENT_MARKER}\nold content"}]
        return 200, {"id": 555}

    cfg = PrAnnotationConfigDTO(
        mode="workflow-commands",
        repo_slug="TeeVee98/Synapse-Hub",
        pr_number=19,
        commit_sha="f" * 40,
        post_summary_comment=True,
    )
    outcome = publish_pr_annotations(
        findings=[],
        gate_summary={"total": 11, "passed": 11, "failed": 0},
        config=cfg,
        github_token="tok",
        http_request=upsert_http,
        out_stream=io.StringIO(),
    )
    assert outcome.summary_comment_action == "updated"
    assert any(m == "PATCH" and "/issues/comments/555" in u for m, u in methods)

    # CLI contract with --dry-run --json
    report = tmp_path / "verify_all_report.json"
    report.write_text(
        json.dumps({
            "summary": {"total": 11, "passed": 10, "failed": 1},
            "gates": [{"name": "Gate 3: Clean POM", "passed": False, "status": "FAIL"}],
            "findings": [
                {
                    "gate_key": "gate_3_clean_pom",
                    "rule_id": "SYNAPSE004",
                    "message": "Raw CSS selector",
                    "file_path": "tests/a.spec.ts",
                    "line": 7,
                    "level": "error",
                }
            ],
        }),
        encoding="utf-8",
    )
    summary_out = tmp_path / "summary.md"
    proc = run_cli_inprocess(
        [
            sys.executable,
            "tools/report/github_pr_annotator.py",
            "--input",
            str(report),
            "--mode",
            "workflow-commands",
            "--step-summary",
            str(summary_out),
            "--dry-run",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["workflow_commands_emitted"] == 1
    assert payload["step_summary_written"] is True
    assert summary_out.is_file()
