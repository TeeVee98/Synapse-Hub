# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Read Gate 7's native infer-linter JSON from local and GitHub failed-step logs."""

import json
import re
from pathlib import Path, PureWindowsPath
from typing import Iterator

_PREFIX = re.compile(r"^(?:[^\t\n]*\t[^\t\n]*\t)?\d{4}-\d\d-\d\dT[\d:.]+Z ", re.M)
_MARKER = re.compile(r"^\[FAIL\] Static Defect Sentinel detected critical issues in [^\n]+:\s*\n", re.M)


def _safe_path(value: object, root: Path) -> str:
    if not isinstance(value, str) or not value or any(ord(c) < 32 for c in value):
        return ""
    path = PureWindowsPath(value)
    if path.anchor or ".." in path.parts:
        return ""
    try:
        target = root.joinpath(*path.parts).resolve()
    except (OSError, RuntimeError, ValueError):
        return ""
    return str(target) if target.is_relative_to(root) else ""


def gate7_findings(content: str, repo_root: str) -> Iterator[tuple[str, int, str]]:
    """Use the flat list once, ignoring duplicate details and free-form messages."""
    root = Path(repo_root).resolve()
    decoder = json.JSONDecoder()
    for block in _MARKER.split(_PREFIX.sub("", content))[1:]:
        try:
            report, _ = decoder.raw_decode(block.lstrip())
        except (ValueError, RecursionError):
            continue
        defects = report.get("all_defects") if isinstance(report, dict) else None
        if not isinstance(defects, list):
            continue
        for defect in defects:
            if not isinstance(defect, dict) or defect.get("severity") != "CRITICAL":
                continue
            number, rule = defect.get("line"), defect.get("type")
            if type(number) is not int or number <= 0 or not isinstance(rule, str):
                continue
            target = _safe_path(defect.get("file"), root)
            if target:
                yield target, number, rule
