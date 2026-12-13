#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/report/github_pr_annotator.py — GitHub PR Inline Annotations & Sticky Review Publisher
---------------------------------------------------------------------------------------------
Pure-stdlib GitHub Actions PR annotation engine supporting:
  1. Zero-permission GitHub Workflow Commands (`::error file=...,line=...,title=...::...`)
  2. Unified-diff hunk filtering + batched PR Diff Review comments (`POST /pulls/{pr}/reviews`)
  3. Idempotent sticky PR summary comment upsert (`<!-- synapse-hub-pr-summary -->`)
  4. Executive `$GITHUB_STEP_SUMMARY` Markdown scorecard
  5. Graceful fork-PR degradation on HTTP 401/403 read-only tokens (zero spurious CI crashes)
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import os
import re
import subprocess
import sys
from typing import Any, Callable, Dict, List, Literal, Optional, Sequence, Tuple
import urllib.error
import urllib.request

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.gates.base import GateFindingDTO

AnnotationMode = Literal["workflow-commands", "pr-review", "both", "off"]
SummaryAction = Literal["created", "updated", "skipped", "fallback_readonly"]

STICKY_COMMENT_MARKER = "<!-- synapse-hub-pr-summary -->"
MAX_WORKFLOW_COMMANDS = 50
SAFE_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
SAFE_COMMIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
GITHUB_API_BASE = "https://api.github.com"


@dataclass(frozen=True)
class PrAnnotationConfigDTO:
    """Configuration for GitHub workflow commands, PR diff review, and step summary."""

    mode: AnnotationMode
    repo_slug: str
    pr_number: Optional[int]
    commit_sha: str
    max_inline_comments: int = 30
    post_summary_comment: bool = True
    step_summary_path: Optional[str] = None
    sarif_file: Optional[str] = None
    dry_run: bool = False


@dataclass(frozen=True)
class PrAnnotationOutcomeDTO:
    """Observable outcome of a PR annotation run."""

    workflow_commands_emitted: int
    inline_comments_posted: int
    overflow_findings_count: int
    summary_comment_action: SummaryAction
    step_summary_written: bool
    degraded_reason: Optional[str] = None


def escape_workflow_command_value(value: str) -> str:
    """Escapes message payloads per GitHub Actions workflow command specification."""
    return (
        str(value)
        .replace("%", "%25")
        .replace("\r", "%0D")
        .replace("\n", "%0A")
    )


def escape_workflow_command_property(value: str) -> str:
    """Escapes property values (`file`, `title`) per GitHub Actions workflow command specification."""
    return (
        escape_workflow_command_value(value)
        .replace(":", "%3A")
        .replace(",", "%2C")
    )


def format_workflow_command(finding: GateFindingDTO) -> str:
    """Formats a GateFindingDTO as a GitHub Actions inline file annotation command."""
    cmd_level = "error" if finding.level == "error" else ("warning" if finding.level == "warning" else "notice")
    file_prop = escape_workflow_command_property(finding.file_path.replace("\\", "/"))
    title_prop = escape_workflow_command_property(f"Synapse Hub [{finding.rule_id}]")
    line_num = max(1, int(finding.line))
    col_num = max(1, int(finding.column))
    msg = finding.message
    if finding.remediation:
        msg = f"{msg} | Fix: {finding.remediation}"
    escaped_msg = escape_workflow_command_value(msg)
    return f"::{cmd_level} file={file_prop},line={line_num},col={col_num},title={title_prop}::{escaped_msg}"


def parse_unified_diff_changed_lines(diff_text: str) -> Dict[str, Tuple[int, ...]]:
    """Extracts new-file line numbers added/modified in a unified git diff."""
    changed: Dict[str, List[int]] = {}
    current_file: Optional[str] = None
    new_line = 0
    in_hunk = False

    for raw_line in (diff_text or "").splitlines():
        if raw_line.startswith("+++ b/"):
            current_file = raw_line[6:].strip().replace("\\", "/")
            changed.setdefault(current_file, [])
            in_hunk = False
            continue
        if raw_line.startswith("+++ /dev/null"):
            current_file = None
            in_hunk = False
            continue
        if raw_line.startswith("@@ "):
            match = HUNK_HEADER_RE.match(raw_line)
            if match and current_file is not None:
                new_line = int(match.group(1))
                in_hunk = True
            else:
                in_hunk = False
            continue
        if not in_hunk or current_file is None:
            continue
        if raw_line.startswith("+") and not raw_line.startswith("+++"):
            changed[current_file].append(new_line)
            new_line += 1
        elif raw_line.startswith("-") and not raw_line.startswith("---"):
            continue
        elif raw_line.startswith("\\"):
            continue
        else:
            new_line += 1

    return {path: tuple(sorted(set(lines))) for path, lines in changed.items() if lines}


def render_pr_summary_markdown(
    findings: Sequence[GateFindingDTO],
    gate_summary: Dict[str, int],
    gates: Optional[Sequence[Dict[str, Any]]] = None,
    sarif_file: Optional[str] = None,
    overflow_count: int = 0,
) -> str:
    """Renders an executive Markdown scorecard for PR sticky comments and $GITHUB_STEP_SUMMARY."""
    total = int(gate_summary.get("total", len(gates or ())))
    passed = int(gate_summary.get("passed", 0))
    failed = int(gate_summary.get("failed", 0))
    badge = "PASS" if failed == 0 and not findings else "FAIL"
    icon = "✅" if badge == "PASS" else "❌"

    lines: List[str] = [
        STICKY_COMMENT_MARKER,
        f"## {icon} Synapse Hub Quality Sentinel — {badge}",
        "",
        "| Metric | Value |",
        "| :--- | :---: |",
        f"| **Quality Gates Passed** | `{passed}/{total}` |",
        f"| **Quality Gates Failed** | `{failed}` |",
        f"| **Structured Findings** | `{len(findings)}` |",
    ]
    if sarif_file:
        lines.append(f"| **SARIF Report** | `{sarif_file}` (GitHub Security -> Code Scanning) |")

    if gates:
        lines.extend(["", "### Quality Gates Breakdown", "", "| Gate | Status |", "| :--- | :---: |"])
        for gate in gates:
            g_name = str(gate.get("name", "Gate"))
            g_status = str(gate.get("status", "PASS" if gate.get("passed") else "FAIL"))
            g_icon = "✅" if gate.get("passed") else "❌"
            lines.append(f"| {g_name} | {g_icon} `{g_status}` |")

    if findings:
        lines.extend([
            "",
            "### Actionable Findings",
            "",
            "| Rule | Severity | Location | Finding |",
            "| :--- | :---: | :--- | :--- |",
        ])
        for f in findings[:25]:
            loc = f"`{f.file_path}:{f.line}`"
            safe_msg = f.message.replace("|", "\\|").replace("\n", " ")
            lines.append(f"| `{f.rule_id}` | `{f.level.upper()}` | {loc} | {safe_msg} |")
        if len(findings) > 25:
            lines.append(f"\n> Showing top 25 of `{len(findings)}` findings. View full list in GitHub Security -> Code Scanning.")
        if overflow_count > 0:
            lines.append(f"\n> Note: `{overflow_count}` additional finding(s) omitted from inline PR review comments to respect GitHub review batch limits.")
    else:
        lines.extend(["", "> All verified quality gates passed with zero structured defects."])

    return "\n".join(lines) + "\n"


HttpRequestFn = Callable[[str, str, Dict[str, str], Optional[Dict[str, Any]], float], Tuple[int, Any]]


def _default_github_request(
    method: str,
    url: str,
    headers: Dict[str, str],
    payload: Optional[Dict[str, Any]],
    timeout: float = 10.0,
) -> Tuple[int, Any]:
    """Executes an HTTPS GitHub REST API request using Python stdlib only."""
    if not url.startswith(GITHUB_API_BASE + "/"):
        raise ValueError(f"Refusing non-GitHub API URL: {url}")
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec B310 - URL strictly pinned to https://api.github.com above
            body_bytes = resp.read()
            parsed = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            return int(resp.status), parsed
    except urllib.error.HTTPError as err:
        return int(err.code), {"error": str(err.reason)}
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        return 0, {"error": str(err)}


def _build_inline_review_comments(
    findings: Sequence[GateFindingDTO],
    changed_lines_by_file: Optional[Dict[str, Tuple[int, ...]]],
    max_inline_comments: int,
) -> Tuple[List[Dict[str, Any]], int]:
    """Filters findings to diff-scoped lines and caps inline review comment count."""
    eligible: List[GateFindingDTO] = []
    for f in findings:
        norm_path = f.file_path.replace("\\", "/").lstrip("./")
        if not norm_path or norm_path == "repository":
            continue
        if changed_lines_by_file is not None:
            allowed_lines = changed_lines_by_file.get(norm_path)
            if not allowed_lines or f.line not in allowed_lines:
                continue
        eligible.append(f)

    cap = max(0, int(max_inline_comments))
    selected = eligible[:cap]
    overflow = max(0, len(findings) - len(selected))

    comments: List[Dict[str, Any]] = []
    for f in selected:
        body = f"**Synapse Hub `{f.rule_id}` ({f.level.upper()})**\n\n{f.message}"
        if f.remediation:
            body += f"\n\n**Suggested Fix:** {f.remediation}"
        comments.append({
            "path": f.file_path.replace("\\", "/").lstrip("./"),
            "line": max(1, int(f.line)),
            "side": "RIGHT",
            "body": body,
        })
    return comments, overflow


def _upsert_sticky_pr_comment(
    repo_slug: str,
    pr_number: int,
    summary_md: str,
    headers: Dict[str, str],
    http_request: HttpRequestFn,
) -> Tuple[SummaryAction, Optional[str]]:
    """Updates an existing sticky PR comment in place, or creates one if absent."""
    list_url = f"{GITHUB_API_BASE}/repos/{repo_slug}/issues/{pr_number}/comments?per_page=100"
    status, existing = http_request("GET", list_url, headers, None, 10.0)
    if status in (401, 403):
        return "fallback_readonly", f"HTTP {status} read-only token while listing PR comments"
    if status == 0 or status >= 400:
        return "skipped", f"HTTP {status} while listing PR comments"

    existing_id: Optional[int] = None
    if isinstance(existing, list):
        for item in existing:
            if isinstance(item, dict) and STICKY_COMMENT_MARKER in str(item.get("body", "")):
                cid = item.get("id")
                if isinstance(cid, int):
                    existing_id = cid
                    break

    if existing_id is not None:
        patch_url = f"{GITHUB_API_BASE}/repos/{repo_slug}/issues/comments/{existing_id}"
        p_status, _ = http_request("PATCH", patch_url, headers, {"body": summary_md}, 10.0)
        if p_status in (401, 403):
            return "fallback_readonly", f"HTTP {p_status} read-only token while updating sticky comment"
        if 200 <= p_status < 300:
            return "updated", None
        return "skipped", f"HTTP {p_status} while updating sticky comment"

    post_url = f"{GITHUB_API_BASE}/repos/{repo_slug}/issues/{pr_number}/comments"
    c_status, _ = http_request("POST", post_url, headers, {"body": summary_md}, 10.0)
    if c_status in (401, 403):
        return "fallback_readonly", f"HTTP {c_status} read-only token while creating sticky comment"
    if 200 <= c_status < 300:
        return "created", None
    return "skipped", f"HTTP {c_status} while creating sticky comment"


def publish_pr_annotations(
    findings: Sequence[GateFindingDTO],
    gate_summary: Dict[str, int],
    config: PrAnnotationConfigDTO,
    changed_lines_by_file: Optional[Dict[str, Tuple[int, ...]]] = None,
    github_token: Optional[str] = None,
    gates: Optional[Sequence[Dict[str, Any]]] = None,
    http_request: Optional[HttpRequestFn] = None,
    out_stream: Any = None,
) -> PrAnnotationOutcomeDTO:
    """Emits workflow commands, posts diff-scoped PR review comments, and writes $GITHUB_STEP_SUMMARY."""
    stream = out_stream if out_stream is not None else sys.stdout
    req_fn = http_request or _default_github_request

    workflow_count = 0
    if config.mode in ("workflow-commands", "both"):
        for finding in findings[:MAX_WORKFLOW_COMMANDS]:
            stream.write(format_workflow_command(finding) + "\n")
            workflow_count += 1
        if len(findings) > MAX_WORKFLOW_COMMANDS:
            extra = len(findings) - MAX_WORKFLOW_COMMANDS
            stream.write(
                f"::notice title=Synapse Hub::{extra} additional finding(s) truncated; inspect SARIF Code Scanning for full details.\n"
            )
        stream.flush()

    comments, overflow_count = _build_inline_review_comments(
        findings,
        changed_lines_by_file=changed_lines_by_file,
        max_inline_comments=config.max_inline_comments,
    )
    summary_md = render_pr_summary_markdown(
        findings=findings,
        gate_summary=gate_summary,
        gates=gates,
        sarif_file=config.sarif_file,
        overflow_count=overflow_count,
    )

    step_summary_written = False
    if config.step_summary_path:
        try:
            parent = os.path.dirname(os.path.abspath(config.step_summary_path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(config.step_summary_path, "a", encoding="utf-8") as sf:
                sf.write(summary_md)
            step_summary_written = True
        except OSError:
            step_summary_written = False

    inline_posted = 0
    summary_action: SummaryAction = "skipped"
    degraded_reason: Optional[str] = None

    wants_api = config.mode in ("pr-review", "both") or config.post_summary_comment
    if config.mode == "off" or config.dry_run or not wants_api:
        return PrAnnotationOutcomeDTO(
            workflow_commands_emitted=workflow_count,
            inline_comments_posted=0,
            overflow_findings_count=overflow_count,
            summary_comment_action="skipped",
            step_summary_written=step_summary_written,
            degraded_reason=None,
        )

    if not github_token or not config.pr_number or config.pr_number <= 0:
        return PrAnnotationOutcomeDTO(
            workflow_commands_emitted=workflow_count,
            inline_comments_posted=0,
            overflow_findings_count=overflow_count,
            summary_comment_action="skipped",
            step_summary_written=step_summary_written,
            degraded_reason="missing_pr_context_or_token",
        )

    if not SAFE_REPO_SLUG_RE.fullmatch(config.repo_slug or "") or ".." in (config.repo_slug or ""):
        raise ValueError(f"Invalid GitHub repository slug: {config.repo_slug!r}")
    if config.commit_sha and not SAFE_COMMIT_SHA_RE.fullmatch(config.commit_sha):
        raise ValueError(f"Invalid 40-hex commit SHA: {config.commit_sha!r}")

    headers = {
        "Authorization": f"Bearer {github_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "Synapse-Hub-Quality-Sentinel",
    }

    if config.mode in ("pr-review", "both") and comments:
        review_url = f"{GITHUB_API_BASE}/repos/{config.repo_slug}/pulls/{config.pr_number}/reviews"
        review_payload: Dict[str, Any] = {
            "event": "COMMENT",
            "body": f"Synapse Hub detected `{len(findings)}` quality finding(s); annotating `{len(comments)}` diff-scoped line(s).",
            "comments": comments,
        }
        if config.commit_sha:
            review_payload["commit_id"] = config.commit_sha
        r_status, _ = req_fn("POST", review_url, headers, review_payload, 10.0)
        if r_status in (401, 403):
            return PrAnnotationOutcomeDTO(
                workflow_commands_emitted=workflow_count,
                inline_comments_posted=0,
                overflow_findings_count=overflow_count,
                summary_comment_action="fallback_readonly",
                step_summary_written=step_summary_written,
                degraded_reason=f"HTTP {r_status} read-only fork PR token; degraded to workflow commands",
            )
        if 200 <= r_status < 300:
            inline_posted = len(comments)
        else:
            degraded_reason = f"HTTP {r_status} while posting PR review"

    if config.post_summary_comment:
        summary_action, err_reason = _upsert_sticky_pr_comment(
            config.repo_slug,
            config.pr_number,
            summary_md,
            headers,
            req_fn,
        )
        if err_reason and not degraded_reason:
            degraded_reason = err_reason

    return PrAnnotationOutcomeDTO(
        workflow_commands_emitted=workflow_count,
        inline_comments_posted=inline_posted,
        overflow_findings_count=overflow_count,
        summary_comment_action=summary_action,
        step_summary_written=step_summary_written,
        degraded_reason=degraded_reason,
    )


def _load_findings_from_report(report_path: str) -> Tuple[List[GateFindingDTO], Dict[str, int], List[Dict[str, Any]]]:
    if not report_path or not os.path.isfile(report_path):
        return [], {"total": 0, "passed": 0, "failed": 0}, []
    with open(report_path, "r", encoding="utf-8") as fp:
        data = json.load(fp)
    if not isinstance(data, dict):
        return [], {"total": 0, "passed": 0, "failed": 0}, []

    findings: List[GateFindingDTO] = []
    for item in data.get("findings", []):
        if not isinstance(item, dict):
            continue
        lvl_raw = str(item.get("level", "error")).lower()
        lvl: Literal["error", "warning", "note"] = (
            "warning" if lvl_raw == "warning" else ("note" if lvl_raw == "note" else "error")
        )
        findings.append(
            GateFindingDTO(
                gate_key=str(item.get("gate_key", "quality_gate")),
                rule_id=str(item.get("rule_id", "SYNAPSE012")),
                message=str(item.get("message", "Quality defect detected")),
                file_path=str(item.get("file_path", "repository")),
                line=max(1, int(item.get("line", 1) or 1)),
                column=max(1, int(item.get("column", 1) or 1)),
                level=lvl,
                remediation=str(item.get("remediation", "")),
            )
        )
    summary_raw = data.get("summary", {})
    summary = summary_raw if isinstance(summary_raw, dict) else {}
    gates_raw = data.get("gates", [])
    gates = [g for g in gates_raw if isinstance(g, dict)] if isinstance(gates_raw, list) else []
    return findings, summary, gates


def _detect_pr_number_from_env() -> Optional[int]:
    ref = os.environ.get("GITHUB_REF", "")
    match = re.match(r"^refs/pull/(\d+)/", ref)
    if match:
        return int(match.group(1))
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    if event_path and os.path.isfile(event_path):
        try:
            with open(event_path, "r", encoding="utf-8") as ep:
                ev = json.load(ep)
            pr_num = ev.get("pull_request", {}).get("number") or ev.get("number")
            if isinstance(pr_num, int) and pr_num > 0:
                return pr_num
        except (OSError, ValueError):
            return None
    return None


def _load_changed_lines(diff_file: Optional[str]) -> Optional[Dict[str, Tuple[int, ...]]]:
    if diff_file and os.path.isfile(diff_file):
        with open(diff_file, "r", encoding="utf-8", errors="replace") as df:
            return parse_unified_diff_changed_lines(df.read())
    base_ref = os.environ.get("GITHUB_BASE_REF", "").strip()
    if base_ref:
        proc = subprocess.run(
            ["git", "diff", "--unified=0", f"origin/{base_ref}...HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10.0,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout:
            return parse_unified_diff_changed_lines(proc.stdout)
    return None


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="GitHub PR Inline Annotations & Sticky Review Publisher")
    parser.add_argument("--input", default="reports/verify_all_report.json", help="Path to verify_all_report.json")
    parser.add_argument("--mode", choices=["workflow-commands", "pr-review", "both", "off"], default="workflow-commands")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""), help="GitHub owner/repo slug")
    parser.add_argument("--pr-number", type=int, default=None, help="Pull Request number (auto-detected in GitHub Actions)")
    parser.add_argument("--commit-sha", default=os.environ.get("GITHUB_SHA", ""), help="40-hex commit SHA")
    parser.add_argument("--diff-file", default=None, help="Optional unified diff file for line scoping")
    parser.add_argument("--step-summary", default=os.environ.get("GITHUB_STEP_SUMMARY", ""), help="Path to $GITHUB_STEP_SUMMARY")
    parser.add_argument("--sarif-file", default=None, help="Optional SARIF file path to display in summary")
    parser.add_argument("--max-comments", type=int, default=30, help="Maximum inline PR review comments")
    parser.add_argument("--no-pr-comment", action="store_true", help="Disable sticky PR summary comment")
    parser.add_argument("--dry-run", action="store_true", help="Do not make outbound GitHub API requests")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print JSON outcome summary to stdout")
    args = parser.parse_args(argv)

    findings, summary, gates = _load_findings_from_report(args.input)
    pr_num = args.pr_number if args.pr_number is not None else _detect_pr_number_from_env()
    changed_lines = _load_changed_lines(args.diff_file)

    config = PrAnnotationConfigDTO(
        mode=args.mode,
        repo_slug=args.repo,
        pr_number=pr_num,
        commit_sha=args.commit_sha,
        max_inline_comments=args.max_comments,
        post_summary_comment=not args.no_pr_comment,
        step_summary_path=args.step_summary or None,
        sarif_file=args.sarif_file,
        dry_run=args.dry_run,
    )
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("INPUT_GITHUB_TOKEN")
    cmd_stream = sys.stderr if args.as_json else sys.stdout
    outcome = publish_pr_annotations(
        findings=findings,
        gate_summary=summary,
        config=config,
        changed_lines_by_file=changed_lines,
        github_token=token,
        gates=gates,
        out_stream=cmd_stream,
    )
    if args.as_json:
        print(json.dumps(asdict(outcome), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
