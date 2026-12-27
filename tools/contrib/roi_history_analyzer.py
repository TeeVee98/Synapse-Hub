#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/contrib/roi_history_analyzer.py — 100% Local Git-History Executive ROI Engine
-----------------------------------------------------------------------------------
Quantifies immediate QA engineering ROI from local Git commit history with zero
network calls and strict secret redaction:
  - Fake passes blocked / remediated (swallowed catches, tautological/dangling assertions)
  - Hard static sleeps eliminated (Thread.sleep, time.sleep, waitForTimeout, cy.wait, WebUI.delay)
  - Secret / credential leaks prevented or scrubbed (reusing Gate 6 canonical patterns)
  - Transparent estimated QA triage hours saved, top improved files, and weekly trend.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime
import html as html_lib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Dict, List, Literal, Mapping, Optional, Sequence, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.gates.gate_06_credentials import scan_lines_for_credentials

_BRANCH_SAFE_RE = re.compile(r"^[A-Za-z0-9._/-]+$")

_IGNORED_PATH_SEGMENTS = frozenset({
    "node_modules",
    "dist",
    "build",
    "vendor",
    ".venv",
    "venv",
    "__pycache__",
    ".git",
    "htmlcov",
    "playwright-report",
    "allure-results",
    "test-results",
    ".mypy_cache",
    ".pytest_cache",
})
_IGNORED_FILE_SUFFIXES = (
    ".d.ts",
    ".min.js",
    ".min.css",
    ".map",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".lock",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
)


def _should_ignore_roi_path(file_path: str) -> bool:
    """Excludes vendor, dependency, lockfile, and generated build paths from ROI attribution."""
    norm = file_path.replace("\\", "/").strip().lower()
    if not norm:
        return True
    parts = norm.split("/")
    if any(seg in _IGNORED_PATH_SEGMENTS for seg in parts[:-1]):
        return True
    base = parts[-1]
    return base.endswith(_IGNORED_FILE_SUFFIXES)

_HARD_SLEEP_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\btime\.sleep\s*\("), "HARD_DELAY_ANTI_PATTERN:time.sleep"),
    (re.compile(r"\bThread\.sleep\s*\("), "HARD_DELAY_ANTI_PATTERN:Thread.sleep"),
    (re.compile(r"\.waitForTimeout\s*\("), "HARD_DELAY_ANTI_PATTERN:waitForTimeout"),
    (re.compile(r"\bWebUI\.delay\s*\("), "HARD_DELAY_ANTI_PATTERN:WebUI.delay"),
    (re.compile(r"\bcy\.wait\s*\(\s*\d{3,}\s*\)"), "HARD_DELAY_ANTI_PATTERN:cy.wait_ms"),
    (re.compile(r"new\s+Promise\s*\([^)]*setTimeout"), "HARD_DELAY_ANTI_PATTERN:promise_setTimeout"),
)

_FAKE_PASS_LINE_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^\s*except\b.*:\s*pass\b"), "SWALLOWED_EXCEPTION:except_pass"),
    (re.compile(r"catch\s*\([^)]*\)\s*\{\s*\}"), "SWALLOWED_EXCEPTION:empty_catch"),
    (re.compile(r"^\s*assert\s+True\s*(?:#.*)?$"), "TAUTOLOGICAL_ASSERTION:assert_true"),
    (re.compile(r"expect\s*\(\s*true\s*\)\s*\.toBe\s*\(\s*true\s*\)"), "TAUTOLOGICAL_ASSERTION:expect_true"),
    (re.compile(r"^\s*expect\s*\([^)]+\)\s*;?\s*$"), "DANGLING_ASSERTION_NO_MATCHER"),
)

_EXCEPT_HEADER_RE = re.compile(r"^\s*except\b.*:\s*(?:#.*)?$")
_PASS_ONLY_RE = re.compile(r"^\s*pass\s*(?:#.*)?$")

HOURS_PER_FAKE_PASS = 1.5
HOURS_PER_HARD_SLEEP = 0.5
HOURS_PER_SECRET_LEAK = 4.0


@dataclass(frozen=True)
class RoiCommitFindingDTO:
    commit_hash: str
    commit_date: str
    author: str
    file_path: str
    category: str
    rule_id: str
    delta_remediated: int


@dataclass(frozen=True)
class ExecutiveRoiReportDTO:
    repo_name: str
    analyzed_commits: int
    window_days: int
    fake_passes_blocked: int
    hard_sleeps_eliminated: int
    secret_leaks_prevented: int
    total_defects_prevented: int
    estimated_hours_saved: float
    top_improved_files: Tuple[Tuple[str, int], ...]
    weekly_trend: Tuple[Tuple[str, int], ...]
    findings: Tuple[RoiCommitFindingDTO, ...]
    is_git_repo: bool
    error_code: Optional[str] = None


def report_to_dict(report: ExecutiveRoiReportDTO) -> Dict[str, Any]:
    """Serializes ExecutiveRoiReportDTO into a JSON-safe dictionary."""
    data = asdict(report)
    data["top_improved_files"] = [
        {"file": f, "defects_prevented": c} for f, c in report.top_improved_files
    ]
    data["weekly_trend"] = [
        {"week": w, "defects_prevented": c} for w, c in report.weekly_trend
    ]
    return data


def _validate_branch_name(branch: Optional[str]) -> Optional[str]:
    if branch is None:
        return None
    cleaned = branch.strip()
    if not cleaned:
        return None
    if cleaned.startswith("-") or not _BRANCH_SAFE_RE.match(cleaned) or ".." in cleaned:
        raise ValueError(f"Invalid or unsafe git branch name: '{branch}'")
    return cleaned


def _count_pattern_hits(lines: Sequence[str], patterns: Sequence[Tuple[re.Pattern[str], str]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for line in lines:
        for pat, rule_id in patterns:
            if pat.search(line):
                counts[rule_id] = counts.get(rule_id, 0) + 1
    return counts


def _count_multiline_swallowed_except(lines: Sequence[str]) -> int:
    count = 0
    for idx in range(len(lines) - 1):
        if _EXCEPT_HEADER_RE.match(lines[idx]) and _PASS_ONLY_RE.match(lines[idx + 1]):
            count += 1
    return count


def _week_bucket(iso_date: str) -> str:
    try:
        dt = datetime.strptime(iso_date[:10], "%Y-%m-%d")
        iso = dt.isocalendar()
        return f"{iso.year}-W{iso.week:02d}"
    except ValueError:
        return "unknown"


def _is_git_repository(repo_path: Path, timeout_sec: int) -> bool:
    if not repo_path.is_dir():
        return False
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=str(repo_path),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        return res.returncode == 0 and res.stdout.strip().lower() == "true"
    except (OSError, subprocess.SubprocessError):
        return False


def _analyze_file_diff(
    commit_hash: str,
    commit_date: str,
    author: str,
    file_path: str,
    deleted_lines: Sequence[str],
    added_lines: Sequence[str],
) -> List[RoiCommitFindingDTO]:
    findings: List[RoiCommitFindingDTO] = []

    # 1. Hard static sleeps eliminated
    del_sleeps = _count_pattern_hits(deleted_lines, _HARD_SLEEP_PATTERNS)
    add_sleeps = _count_pattern_hits(added_lines, _HARD_SLEEP_PATTERNS)
    for rule_id, d_cnt in del_sleeps.items():
        delta = d_cnt - add_sleeps.get(rule_id, 0)
        if delta > 0:
            findings.append(
                RoiCommitFindingDTO(
                    commit_hash=commit_hash[:12],
                    commit_date=commit_date,
                    author=author,
                    file_path=file_path,
                    category="hard_sleep",
                    rule_id=rule_id,
                    delta_remediated=delta,
                )
            )

    # 2. Fake passes / swallowed catches remediated
    del_fake = _count_pattern_hits(deleted_lines, _FAKE_PASS_LINE_PATTERNS)
    add_fake = _count_pattern_hits(added_lines, _FAKE_PASS_LINE_PATTERNS)
    del_ml = _count_multiline_swallowed_except(deleted_lines)
    add_ml = _count_multiline_swallowed_except(added_lines)
    if del_ml > 0:
        del_fake["SWALLOWED_EXCEPTION:multiline_except_pass"] = (
            del_fake.get("SWALLOWED_EXCEPTION:multiline_except_pass", 0) + del_ml
        )
    if add_ml > 0:
        add_fake["SWALLOWED_EXCEPTION:multiline_except_pass"] = (
            add_fake.get("SWALLOWED_EXCEPTION:multiline_except_pass", 0) + add_ml
        )
    for rule_id, d_cnt in del_fake.items():
        delta = d_cnt - add_fake.get(rule_id, 0)
        if delta > 0:
            findings.append(
                RoiCommitFindingDTO(
                    commit_hash=commit_hash[:12],
                    commit_date=commit_date,
                    author=author,
                    file_path=file_path,
                    category="fake_pass",
                    rule_id=rule_id,
                    delta_remediated=delta,
                )
            )

    # 3. Secret / credential leaks scrubbed or prevented (strictly redacted: only rule description recorded)
    del_sec_hits = scan_lines_for_credentials(deleted_lines, file_path)
    add_sec_hits = scan_lines_for_credentials(added_lines, file_path)
    del_sec_by_rule: Dict[str, int] = {}
    add_sec_by_rule: Dict[str, int] = {}
    for _, _, desc in del_sec_hits:
        del_sec_by_rule[desc] = del_sec_by_rule.get(desc, 0) + 1
    for _, _, desc in add_sec_hits:
        add_sec_by_rule[desc] = add_sec_by_rule.get(desc, 0) + 1
    for desc, d_cnt in del_sec_by_rule.items():
        delta = d_cnt - add_sec_by_rule.get(desc, 0)
        if delta > 0:
            findings.append(
                RoiCommitFindingDTO(
                    commit_hash=commit_hash[:12],
                    commit_date=commit_date,
                    author=author,
                    file_path=file_path,
                    category="secret_leak",
                    rule_id=f"GATE_06:{desc}",
                    delta_remediated=delta,
                )
            )

    return findings


def _parse_git_log_findings(stdout_text: str) -> Tuple[int, List[RoiCommitFindingDTO]]:
    """Parses git log -U0 -p output into (analyzed_commits, findings) with flat nesting."""
    analyzed_commits = 0
    cur_hash = ""
    cur_date = ""
    cur_author = ""
    cur_file = ""
    del_lines: List[str] = []
    add_lines: List[str] = []
    all_findings: List[RoiCommitFindingDTO] = []

    def _flush() -> None:
        nonlocal del_lines, add_lines
        if cur_hash and cur_file and not _should_ignore_roi_path(cur_file) and (del_lines or add_lines):
            all_findings.extend(
                _analyze_file_diff(cur_hash, cur_date, cur_author, cur_file, del_lines, add_lines)
            )
        del_lines = []
        add_lines = []

    for line in stdout_text.splitlines():
        if line.startswith("SYNAPSE_ROI_COMMIT|"):
            _flush()
            parts = line.split("|", 3)
            cur_hash = parts[1] if len(parts) > 1 else ""
            cur_date = parts[2] if len(parts) > 2 else ""
            cur_author = parts[3] if len(parts) > 3 else "unknown"
            cur_file = ""
            analyzed_commits += 1
            continue
        if line.startswith("diff --git "):
            _flush()
            m = re.search(r" b/(.+)$", line)
            cur_file = m.group(1).strip() if m else ""
            continue
        if line.startswith(("---", "+++", "@@")) or not cur_file:
            continue
        if line.startswith("-"):
            del_lines.append(line[1:])
        elif line.startswith("+"):
            add_lines.append(line[1:])

    _flush()
    return analyzed_commits, all_findings


def _aggregate_roi_report(
    repo_name: str,
    analyzed_commits: int,
    since_days: int,
    all_findings: Sequence[RoiCommitFindingDTO],
) -> ExecutiveRoiReportDTO:
    """Aggregates parsed commit findings into an immutable ExecutiveRoiReportDTO."""
    counts = {"fake_pass": 0, "hard_sleep": 0, "secret_leak": 0}
    by_file: Dict[str, int] = {}
    by_week: Dict[str, int] = {}

    for finding in all_findings:
        qty = finding.delta_remediated
        if finding.category in counts:
            counts[finding.category] += qty
        by_file[finding.file_path] = by_file.get(finding.file_path, 0) + qty
        wk = _week_bucket(finding.commit_date)
        by_week[wk] = by_week.get(wk, 0) + qty

    fake_passes = counts["fake_pass"]
    hard_sleeps = counts["hard_sleep"]
    secret_leaks = counts["secret_leak"]
    total_prevented = fake_passes + hard_sleeps + secret_leaks
    hours_saved = round(
        fake_passes * HOURS_PER_FAKE_PASS
        + hard_sleeps * HOURS_PER_HARD_SLEEP
        + secret_leaks * HOURS_PER_SECRET_LEAK,
        2,
    )
    top_files = tuple(sorted(by_file.items(), key=lambda kv: (-kv[1], kv[0]))[:10])
    weekly_trend = tuple(sorted(by_week.items(), key=lambda kv: kv[0]))
    return ExecutiveRoiReportDTO(
        repo_name=repo_name,
        analyzed_commits=analyzed_commits,
        window_days=since_days,
        fake_passes_blocked=fake_passes,
        hard_sleeps_eliminated=hard_sleeps,
        secret_leaks_prevented=secret_leaks,
        total_defects_prevented=total_prevented,
        estimated_hours_saved=hours_saved,
        top_improved_files=top_files,
        weekly_trend=weekly_trend,
        findings=tuple(all_findings),
        is_git_repo=True,
    )


def analyze_git_roi_history(
    repo_root: str,
    max_commits: int = 100,
    since_days: int = 90,
    branch: Optional[str] = None,
    timeout_sec: int = 15,
) -> ExecutiveRoiReportDTO:
    """Computes 100% local Executive ROI metrics from bounded git commit diffs with zero network calls."""
    safe_branch = _validate_branch_name(branch)
    repo_path = Path(repo_root).resolve()
    repo_name = repo_path.name or "repository"

    if not _is_git_repository(repo_path, timeout_sec=timeout_sec):
        return ExecutiveRoiReportDTO(
            repo_name=repo_name,
            analyzed_commits=0,
            window_days=since_days,
            fake_passes_blocked=0,
            hard_sleeps_eliminated=0,
            secret_leaks_prevented=0,
            total_defects_prevented=0,
            estimated_hours_saved=0.0,
            top_improved_files=(),
            weekly_trend=(),
            findings=(),
            is_git_repo=False,
            error_code="NOT_A_GIT_REPO",
        )

    if max_commits <= 0:
        return _aggregate_roi_report(repo_name, 0, since_days, ())

    cmd = [
        "git",
        "log",
        "--no-color",
        "-U0",
        "-p",
        f"-n{int(max_commits)}",
        "--format=SYNAPSE_ROI_COMMIT|%H|%cs|%an",
    ]
    if since_days > 0:
        cmd.append(f"--since={int(since_days)}.days")
    if safe_branch:
        cmd.append(safe_branch)

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(repo_path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ExecutiveRoiReportDTO(
            repo_name=repo_name,
            analyzed_commits=0,
            window_days=since_days,
            fake_passes_blocked=0,
            hard_sleeps_eliminated=0,
            secret_leaks_prevented=0,
            total_defects_prevented=0,
            estimated_hours_saved=0.0,
            top_improved_files=(),
            weekly_trend=(),
            findings=(),
            is_git_repo=True,
            error_code="GIT_LOG_TIMEOUT_OR_ERROR",
        )

    if proc.returncode != 0:
        if "does not have any commits yet" in (proc.stderr or "").lower():
            return _aggregate_roi_report(repo_name, 0, since_days, ())
        return ExecutiveRoiReportDTO(
            repo_name=repo_name,
            analyzed_commits=0,
            window_days=since_days,
            fake_passes_blocked=0,
            hard_sleeps_eliminated=0,
            secret_leaks_prevented=0,
            total_defects_prevented=0,
            estimated_hours_saved=0.0,
            top_improved_files=(),
            weekly_trend=(),
            findings=(),
            is_git_repo=True,
            error_code="GIT_LOG_FAILED",
        )

    analyzed_commits, all_findings = _parse_git_log_findings(proc.stdout)
    return _aggregate_roi_report(repo_name, analyzed_commits, since_days, all_findings)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="synapse-hub roi",
        description="100% Local Executive ROI Dashboard from Git Commit History (Zero Network).",
    )
    parser.add_argument("target", nargs="?", default=".", help="Local git repository path (default: .)")
    parser.add_argument("--max-commits", type=int, default=100, help="Maximum recent commits to inspect (default: 100)")
    parser.add_argument("--since", type=int, default=90, help="Lookback window in days (default: 90)")
    parser.add_argument("--branch", default=None, help="Optional git branch name")
    parser.add_argument("--out", "-o", dest="out", default=None, help="Output path for standalone HTML Executive ROI Dashboard")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Emit machine-readable ROI JSON")
    parser.add_argument("--lang", choices=["en", "vi"], default="en", help="Display language for HTML report")
    args = parser.parse_args(argv)

    try:
        report = analyze_git_roi_history(
            repo_root=args.target,
            max_commits=args.max_commits,
            since_days=args.since,
            branch=args.branch,
        )
    except ValueError as err:
        print(f"[ERROR] {err}", file=sys.stderr)
        return 2

    html_path: Optional[str] = None
    if args.out:
        from tools.contrib.dashboard_html_renderer import render_executive_roi_html
        out_abs = os.path.abspath(args.out)
        os.makedirs(os.path.dirname(out_abs), exist_ok=True)
        html_content = render_executive_roi_html(report_to_dict(report), default_lang=args.lang)
        with open(out_abs, "w", encoding="utf-8", newline="\n") as out_fh:
            out_fh.write(html_content)
        html_path = out_abs

    if args.json_output:
        payload = report_to_dict(report)
        if html_path:
            payload["html_path"] = html_path
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0 if report.is_git_repo else 1

    if not report.is_git_repo:
        print(f"[ERROR] '{args.target}' is not a git repository ({report.error_code}).", file=sys.stderr)
        return 1

    print(f"\n=== SYNAPSE HUB EXECUTIVE ROI DASHBOARD (100% LOCAL) — {report.repo_name} ===")
    print(f"  Commits Analyzed        : {report.analyzed_commits} (window: {report.window_days}d)")
    print(f"  Fake Passes Blocked     : {report.fake_passes_blocked}")
    print(f"  Hard Sleeps Eliminated  : {report.hard_sleeps_eliminated}")
    print(f"  Secret Leaks Prevented  : {report.secret_leaks_prevented}")
    print(f"  Total Defects Prevented : {report.total_defects_prevented}")
    print(f"  Estimated QA Hours Saved: {report.estimated_hours_saved:.1f} hrs")
    if html_path:
        print(f"  HTML Report             : {html_path}")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())


RoiStatus = Literal["LIVE_ARTIFACT", "UNVERIFIED"]
ExportMode = Literal["hub", "target", "roi"]
PortalLang = Literal["vi", "en"]


@dataclass(frozen=True)
class PortalRoiPanelDTO:
    """Immutable snapshot of local Git-history ROI metrics for the Unified Portal."""

    available: bool
    repo_name: str
    commits_analyzed: int
    fake_passes_blocked: int
    hard_sleeps_removed: int
    secrets_prevented: int
    hours_saved: float
    status: RoiStatus
    weekly_trend: Tuple[Tuple[str, int], ...] = ()
    examples: Tuple[Tuple[str, str], ...] = ()
    window_days: int = 90


@dataclass(frozen=True)
class UnifiedExportOptionsDTO:
    """Validated options for single-file offline Unified Portal HTML export."""

    target_dir: str
    output_path: str
    mode: ExportMode
    include_roi: bool
    default_lang: PortalLang


def _unverified_roi_panel(repo_name: str) -> PortalRoiPanelDTO:
    return PortalRoiPanelDTO(
        available=False,
        repo_name=repo_name,
        commits_analyzed=0,
        fake_passes_blocked=0,
        hard_sleeps_removed=0,
        secrets_prevented=0,
        hours_saved=0.0,
        status="UNVERIFIED",
    )


def _safe_non_negative_int(value: object) -> int:
    if isinstance(value, bool):
        return 0
    try:
        parsed = int(value) if isinstance(value, (int, float, str)) else 0
    except (TypeError, ValueError):
        return 0
    return parsed if parsed >= 0 else 0


def _safe_non_negative_float(value: object) -> float:
    if isinstance(value, bool):
        return 0.0
    try:
        parsed = float(value) if isinstance(value, (int, float, str)) else 0.0
    except (TypeError, ValueError):
        return 0.0
    return round(parsed, 1) if parsed >= 0.0 else 0.0


def roi_panel_from_mapping(
    raw: Optional[Mapping[str, object]],
    default_repo: str = "workspace",
) -> PortalRoiPanelDTO:
    """Build a validated PortalRoiPanelDTO from a telemetry mapping without inventing metrics."""
    if not isinstance(raw, Mapping) or not raw.get("available"):
        repo_label = str(raw.get("repo_name") or default_repo) if isinstance(raw, Mapping) else default_repo
        return _unverified_roi_panel(repo_label)
    def pairs(key: str) -> list[Sequence[Any]]:
        values = raw.get(key)
        if not isinstance(values, (list, tuple)):
            return []
        return [row for row in values if isinstance(row, (list, tuple)) and len(row) == 2]

    status_raw = str(raw.get("status", "UNVERIFIED"))
    status: RoiStatus = "LIVE_ARTIFACT" if status_raw == "LIVE_ARTIFACT" else "UNVERIFIED"
    return PortalRoiPanelDTO(
        available=bool(raw.get("available")) and status == "LIVE_ARTIFACT",
        repo_name=str(raw.get("repo_name") or default_repo),
        commits_analyzed=_safe_non_negative_int(raw.get("commits_analyzed", 0)),
        fake_passes_blocked=_safe_non_negative_int(raw.get("fake_passes_blocked", 0)),
        hard_sleeps_removed=_safe_non_negative_int(raw.get("hard_sleeps_removed", 0)),
        secrets_prevented=_safe_non_negative_int(raw.get("secrets_prevented", 0)),
        hours_saved=_safe_non_negative_float(raw.get("hours_saved", 0.0)),
        status=status,
        weekly_trend=tuple((str(row[0]), _safe_non_negative_int(row[1]))
                           for row in pairs("weekly_trend")),
        examples=tuple((str(row[0]), str(row[1])) for row in pairs("examples")[:5]),
        window_days=_safe_non_negative_int(raw.get("window_days", 90)),
    )


def collect_portal_roi_panel(
    repo_root: str,
    *,
    max_commits: int = 100,
    since_days: int = 90,
) -> PortalRoiPanelDTO:
    """Collect honest local Git-history ROI metrics without network calls or fabricated scores."""
    abs_root = os.path.abspath(repo_root)
    repo_name = os.path.basename(abs_root) or abs_root
    if not os.path.isdir(abs_root):
        return _unverified_roi_panel(repo_name)
    try:
        report = analyze_git_roi_history(
            repo_root=abs_root,
            max_commits=max_commits,
            since_days=since_days,
        )
    except (OSError, RuntimeError, ValueError):
        return _unverified_roi_panel(repo_name)

    if not report.is_git_repo:
        return _unverified_roi_panel(report.repo_name or repo_name)

    return PortalRoiPanelDTO(
        available=True,
        repo_name=report.repo_name or repo_name,
        commits_analyzed=_safe_non_negative_int(report.analyzed_commits),
        fake_passes_blocked=_safe_non_negative_int(report.fake_passes_blocked),
        hard_sleeps_removed=_safe_non_negative_int(report.hard_sleeps_eliminated),
        secrets_prevented=_safe_non_negative_int(report.secret_leaks_prevented),
        hours_saved=_safe_non_negative_float(report.estimated_hours_saved),
        status="LIVE_ARTIFACT",
        weekly_trend=report.weekly_trend,
        examples=tuple((item.commit_hash[:10], os.path.basename(item.file_path)) for item in report.findings[:5]),
        window_days=report.window_days,
    )


def render_portal_roi_tab(
    roi_report: PortalRoiPanelDTO,
    *,
    default_lang: PortalLang = "vi",
    active: bool = False,
) -> str:
    """Render an escaped, self-contained Executive ROI tab panel for the Unified Portal."""
    del default_lang  # Body text stays canonical English; data-vi powers instant client switching.
    safe_repo = html_lib.escape(roi_report.repo_name)
    safe_status = html_lib.escape(roi_report.status)
    is_live = roi_report.available and roi_report.status == "LIVE_ARTIFACT"
    badge_cls = "badge-live" if is_live else "badge-warning"
    vi_status = "Đọc từ Git cục bộ" if is_live else "Chưa xác minh"
    cls = "tab-content active" if active else "tab-content"
    hidden_attr = "" if active else " hidden"
    summary_en = (
        f"Local Git history for {safe_repo}: {roi_report.commits_analyzed} commit(s) analyzed."
        if roi_report.available
        else f"No Git history verified for {safe_repo} (UNVERIFIED)."
    )
    summary_vi = (
        f"Lịch sử Git trên máy của {safe_repo}: đã quét {roi_report.commits_analyzed} commit."
        if roi_report.available
        else f"Chưa đọc được lịch sử Git của {safe_repo}."
    )
    cards: Dict[str, tuple[str, str, str]] = {
        "roi-commits": ("Commits Analyzed", "Số commit đã quét", f"{roi_report.commits_analyzed:,}"),
        "roi-fake-passes": ("Fake-Passes Blocked", "Test pass ảo đã chặn", f"{roi_report.fake_passes_blocked:,}"),
        "roi-hard-sleeps": ("Hard Sleeps Removed", "Hard sleep đã gỡ", f"{roi_report.hard_sleeps_removed:,}"),
        "roi-secrets": ("Secrets Prevented", "Lộ mật khẩu/token đã chặn", f"{roi_report.secrets_prevented:,}"),
        "roi-hours": ("Est. QA Hours Saved", "Giờ QA tiết kiệm (ước tính)", f"{roi_report.hours_saved:.1f}h"),
    }
    peak = max((qty for _, qty in roi_report.weekly_trend), default=0) or 1
    trend = "".join(
        f'<div class="trend"><span>{html_lib.escape(week)}</span><meter max="{peak}" value="{qty}">{qty}</meter>'
        f'<strong>{qty}</strong></div>' for week, qty in roi_report.weekly_trend
    )
    examples = "".join(f"<li><code>{html_lib.escape(sha)}</code> · {html_lib.escape(name)}</li>"
                       for sha, name in roi_report.examples)
    formula = (f"{roi_report.fake_passes_blocked} × {HOURS_PER_FAKE_PASS} + "
               f"{roi_report.hard_sleeps_removed} × {HOURS_PER_HARD_SLEEP} + "
               f"{roi_report.secrets_prevented} × {HOURS_PER_SECRET_LEAK} = {roi_report.hours_saved:g} h")
    evidence = f"""
            <div class="panel">
                <h3 class="panel-subhead" data-vi="Cách ước tính thời gian">How the estimate works</h3>
                <p class="panel-subtitle" data-vi="Trong {roi_report.window_days} ngày, đếm số mẫu mã đã giảm theo thứ tự kiểm thử đạt giả, chờ cố định và bí mật ghi trong mã. Đây là ước tính từ Git, không đo trực tiếp thời gian làm việc.">Net reductions in false passes, fixed waits and embedded secrets over {roi_report.window_days} days. Git estimates, not tracked working hours.</p>
                <p><code>{formula}</code></p>
                <h3 class="panel-subhead" data-vi="Số mẫu đã giảm theo tuần">Patterns removed by week</h3>
                {trend or '<span data-vi="Chưa có thay đổi phù hợp">No matching changes</span>'}
                <details class="report-extra"><summary data-vi="Ví dụ từ Git">Git examples</summary><ul>{examples}</ul></details>
            </div>""" if is_live else ""
    card_html = "\n".join(
        f"""                <div class="stat-card">
                    <div class="stat-title"><span data-vi="{vi_label}">{en_label}</span></div>
                    <div class="stat-value" id="{card_id}">{value if is_live else "—"}</div>
                </div>"""
        for card_id, (en_label, vi_label, value) in cards.items()
    )
    return f"""        <section id="tab-roi" class="{cls}" role="tabpanel" aria-labelledby="tab-btn-roi" tabindex="0"{hidden_attr}>
            <div class="panel">
                <div class="panel-head">
                    <div>
                        <h2 class="panel-title"><span data-vi="Hiệu quả kiểm thử (ROI)">Executive ROI</span></h2>
                        <p class="panel-subtitle"><span data-vi="{summary_vi}">{summary_en}</span></p>
                    </div>
                    <span class="{badge_cls}" id="roi-status-badge" data-vi="{vi_status}">{safe_status}</span>
                </div>
                <div class="grid-stats roi-grid">
{card_html}
                </div>
            </div>
            {evidence}
        </section>

"""
