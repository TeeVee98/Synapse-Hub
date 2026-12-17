#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/debt_harvester.py — Technical Debt & Shortcut Harvester
-----------------------------------------------------------
Scans repositories for deliberate simplification markers ('shortcut:' or 'ponytail:').
Compiles them into a structured Technical Debt Ledger so pragmatic compromises
and deferred upgrades are tracked and do not rot into forgotten technical debt.

Usage:
  python3 tools/debt_harvester.py [target_dir]
  python3 tools/debt_harvester.py [target_dir] --output DEBT_LEDGER.md
  python3 tools/debt_harvester.py [target_dir] --json
  python3 tools/debt_harvester.py [target_dir] --keyword "custom-tag:"
"""
import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import re
import json
import argparse
from typing import Dict, List, Any, Optional, Union


@dataclass(frozen=True)
class DebtCleanupPRPayloadDTO:
    branch_name: str
    pr_title: str
    pr_body: str
    items_count: int
    target_files: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_cleanup_pr_payload(
    repo_root: str,
    max_items: int = 10,
    date_slug: str = "",
) -> DebtCleanupPRPayloadDTO:
    """Builds a bounded PR title, branch name, and body from harvested shortcut debt."""
    if max_items <= 0:
        raise ValueError("max_items must be a positive integer.")
    if not isinstance(repo_root, str) or not os.path.isdir(repo_root):
        raise FileNotFoundError(f"Repository directory not found: {repo_root}")

    slug = date_slug.strip() or datetime.now(timezone.utc).strftime("%Y%m%d")
    entries = scan_directory(repo_root)
    selected = entries[:max_items]
    target_files: List[str] = []
    for entry in selected:
        norm = entry.file_path.replace("\\", "/")
        if norm not in target_files:
            target_files.append(norm)

    if not selected:
        pr_body = "No shortcut debt entries found. Clean ledger."
    else:
        bullets = [
            f"- `{e.file_path.replace(chr(92), '/')}:{e.line_no}` — {e.description}"
            for e in selected
        ]
        pr_body = (
            "## Automated Harness & Tech-Debt Digest\n\n"
            + "\n".join(bullets)
        )

    return DebtCleanupPRPayloadDTO(
        branch_name=f"chore/harness-debt-{slug}",
        pr_title=f"chore(harness): nightly evolution & debt cleanup ({slug})",
        pr_body=pr_body,
        items_count=len(selected),
        target_files=target_files,
    )

tools._configure_utf8()

# Default directories to ignore during scan
IGNORED_DIRS = {
    ".git", "node_modules", "dist", "build", ".next", "out",
    "venv", ".venv", "env", ".env", "__pycache__", ".idea",
    ".vscode", "coverage", ".mypy_cache", ".ruff_cache",
    ".pytest_cache", ".sandbox_snapshots", "graphify-out",
    "claude-ecosystem-repos", "Reports", "reports", "TestReports",
    "allure-results", "results", "execution_results", "bin", "Libs", "Drivers",
    "website"
}

# Supported standalone comment markers across major languages
# Anchored to line start (with optional indentation) to avoid matching string literals in tests.
DEBT_REGEX = re.compile(
    r'^\s*(?:#|//|/\*|--|<!--)\s*(?:shortcut|ponytail):\s*(.+?)(?:\*/|-->)?$',
    re.IGNORECASE
)


class ShortcutEntry:
    def __init__(self, file_path: str, line_no: int, raw_comment: str):
        self.file_path = file_path
        self.line_no = line_no
        self.raw_comment = raw_comment.strip()
        self.description = ""
        self.ceiling = ""
        self.upgrade_trigger = ""
        self.owner = "@TeeVee98 (Core Hub)"
        self.sla = "v4.1.0-Sprint"
        self.has_trigger = False
        self._parse()

    def _parse(self) -> None:
        text = self.raw_comment
        # Format patterns:
        # 1. shortcut: <desc>, ceiling: <limit>, upgrade: <trigger>, owner: <owner>, sla: <date>
        # 2. shortcut: <desc>, <limit>, <trigger>
        # 3. shortcut: <limit>, <when to upgrade>

        parts = [p.strip() for p in text.split(',') if p.strip()]

        # Check explicit labels
        ceiling_match = re.search(r'(?:ceiling|limit):\s*([^,]+)', text, re.IGNORECASE)
        upgrade_match = re.search(r'(?:upgrade|when|trigger):\s*([^,]+)', text, re.IGNORECASE)
        owner_match = re.search(r'owner:\s*([^,]+)', text, re.IGNORECASE)
        sla_match = re.search(r'(?:sla|due):\s*([^,]+)', text, re.IGNORECASE)

        if owner_match:
            self.owner = owner_match.group(1).strip()
        if sla_match:
            self.sla = sla_match.group(1).strip()

        if ceiling_match or upgrade_match:
            self.ceiling = ceiling_match.group(1).strip() if ceiling_match else ""
            self.upgrade_trigger = upgrade_match.group(1).strip() if upgrade_match else ""
            # Description is what's left before ceiling/upgrade/owner/sla
            desc_part = re.split(r'(?:ceiling|limit|upgrade|when|trigger|owner|sla|due):', text, flags=re.IGNORECASE)[0]
            self.description = desc_part.strip().rstrip(',')
        elif len(parts) >= 2:
            self.description = parts[0]
            self.ceiling = parts[1]
            if len(parts) >= 3:
                self.upgrade_trigger = parts[2]
            else:
                self.upgrade_trigger = parts[1]
        elif len(parts) == 1:
            self.description = parts[0]
            self.ceiling = "Not specified"
            self.upgrade_trigger = ""

        if self.upgrade_trigger:
            self.has_trigger = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file": self.file_path,
            "line": self.line_no,
            "description": self.description or self.raw_comment,
            "ceiling": self.ceiling or "Not specified",
            "upgrade_trigger": self.upgrade_trigger or "No trigger specified",
            "owner": self.owner,
            "sla": self.sla,
            "has_trigger": self.has_trigger,
            "raw": self.raw_comment
        }


def scan_directory(target_dir: str, keyword: Optional[str] = None) -> List[ShortcutEntry]:
    """Scans all non-ignored source files in target_dir for shortcut/debt markers."""
    target_dir = os.path.abspath(target_dir)
    results: List[ShortcutEntry] = []

    pattern = DEBT_REGEX
    if keyword:
        escaped = re.escape(keyword.rstrip(':'))
        pattern = re.compile(
            rf'^\s*(?:#|//|/\*|--|<!--)\s*{escaped}:\s*(.+?)(?:\*/|-->)?$',
            re.IGNORECASE
        )

    def raise_walk_error(error: OSError) -> None:
        raise error

    if not os.path.isdir(target_dir):
        raise NotADirectoryError(f"Invalid scan directory: {target_dir}")
    for root, dirs, files in os.walk(target_dir, onerror=raise_walk_error):
        # Exclude ignored directories in-place
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS and not d.startswith('.')]

        for f in sorted(files):
            # Skip non-text, binary, and skill/readme instructional docs
            ext = os.path.splitext(f)[1].lower()
            if ext in {".png", ".jpg", ".jpeg", ".svg", ".zip", ".tar", ".gz", ".lock", ".ico", ".pdf"}:
                continue
            if f in {"SKILL.md", "README.md", "README.en.md", "AGENTS.md", "CLAUDE.md"}:
                continue

            file_path = os.path.join(root, f)
            rel_path = os.path.relpath(file_path, target_dir)

            results.extend(_scan_file(file_path, rel_path, pattern))

    return results


def _scan_file(file_path: str, rel_path: str, pattern: re.Pattern[str]) -> List[ShortcutEntry]:
    results = []
    with open(file_path, "r", encoding="utf-8", errors="ignore") as fh:
        for line_idx, line in enumerate(fh, start=1):
            match = pattern.search(line)
            if not match:
                continue
            comment_body = match.group(1).strip()
            if "shortcut: <" in comment_body or "shortcut: (" in comment_body:
                continue
            results.append(ShortcutEntry(rel_path, line_idx, comment_body))
    return results


def format_markdown(entries: List[ShortcutEntry], target_dir: str) -> str:
    """Renders shortcut debt entries into a structured Markdown ledger."""
    total = len(entries)
    no_trigger = sum(1 for e in entries if not e.has_trigger)

    lines = [
        "# Technical Debt & Shortcut Ledger",
        "",
        "> **Ledger Policy:** Deliberate shortcuts prevent over-engineering. Track limits and upgrade triggers so they never rot silently into permanent defects.",
        "",
        f"- **Repository:** `{os.path.basename(target_dir)}`",
        f"- **Total Shortcuts:** `{total}`",
        f"- **Missing Upgrade Triggers:** `{no_trigger}` " + ("⚠️ *(Action Required)*" if no_trigger > 0 else "✅ *(All tracked)*"),
        "",
        "---",
        "",
    ]

    if not entries:
        lines.append("🎉 **No shortcut debt found. Clean ledger.**")
        return "\n".join(lines)

    lines.append("| Location | Description | Ceiling (Limit) | Upgrade Trigger | Owner | SLA | Status |")
    lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")

    for e in entries:
        status = "✅ Tracked" if e.has_trigger else "⚠️ `no-trigger`"
        loc = f"`{e.file_path}:{e.line_no}`"
        lines.append(f"| {loc} | {e.description} | {e.ceiling} | {e.upgrade_trigger or 'None'} | {e.owner} | {e.sla} | {status} |")

    lines.append("")
    lines.append("### Recommended Action")
    if no_trigger > 0:
        lines.append(f"1. Review the `{no_trigger}` shortcut(s) tagged `no-trigger` above and define concrete upgrade conditions.")
    else:
        lines.append("1. All tracked shortcuts have defined upgrade boundaries. Review them during sprint refactoring cycles.")
    lines.append("2. Run `agent-qa debt` in CI to monitor debt accumulation.")

    return "\n".join(lines)


def run_debt_harvest(
    target_dir: str,
    keyword: Optional[str] = None,
    output_file: Optional[str] = None,
    as_json: bool = False,
    return_payload: bool = False,
) -> Union[int, Dict[str, Any]]:
    """Executes the debt scan and prints/writes results, or returns structured JSON payload when return_payload=True."""
    entries = scan_directory(target_dir, keyword)
    total = len(entries)
    no_trigger = sum(1 for e in entries if not e.has_trigger)
    status = "CLEAN" if total == 0 else ("ACTION_REQUIRED" if no_trigger > 0 else "TRACKED")
    out_abs = os.path.abspath(output_file) if output_file else None
    payload: Dict[str, Any] = {
        "status": status,
        "target": os.path.abspath(target_dir),
        "total": total,
        "no_trigger_count": no_trigger,
        "items": [e.to_dict() for e in entries],
        "output_file": out_abs,
    }

    if out_abs is not None and not as_json:
        md_report = format_markdown(entries, target_dir)
        out_dir = os.path.dirname(out_abs)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(out_abs, "w", encoding="utf-8") as f:
            f.write(md_report)
        if not return_payload:
            print(f"\n✅ Technical Debt Ledger saved to: {out_abs} ({total} entries)")
    elif not return_payload:
        if as_json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            md_report = format_markdown(entries, target_dir)
            print("\n" + md_report)

    if return_payload:
        return payload
    return 0


def run_cli(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Harvest shortcut: and deliberate debt comments into a tracked technical debt ledger."
    )
    parser.add_argument("target", nargs="?", default=".", help="Directory to scan (default: current directory)")
    parser.add_argument("--keyword", "-k", default=None, help="Custom marker keyword (default: shortcut or ponytail)")
    parser.add_argument("--output", "-o", default=None, help="Save report to Markdown file")
    parser.add_argument("--format", choices=["ledger", "pr-body"], default="ledger", help="Output format")
    parser.add_argument("--max-items", type=int, default=10, help="Max shortcut entries in pr-body mode")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")

    args = parser.parse_args(argv)
    try:
        if args.format == "pr-body":
            payload = build_cleanup_pr_payload(args.target, max_items=args.max_items)
            if args.json:
                print(json.dumps(payload.to_dict(), indent=2, ensure_ascii=False))
            else:
                print(payload.pr_body)
            return 0
        res = run_debt_harvest(args.target, args.keyword, args.output, args.json)
        return int(res) if isinstance(res, int) else 0
    except OSError as exc:
        if args.json:
            print(json.dumps({"status": "INCOMPLETE", "target": args.target, "error": str(exc)}))
        else:
            print(f"Debt scan incomplete: {exc}", file=sys.stderr)
        return 2


def main() -> None:
    sys.exit(run_cli())


if __name__ == "__main__":
    main()
