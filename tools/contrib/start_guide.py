# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Use the same evidence for dashboard badges and the suggested next action."""

from typing import Literal, Mapping


def execution_stage(report: Mapping[str, object] | None) -> Literal["first", "failed", "partial", "complete"]:
    """Classify a normalized test report. Skips are never evidence of a full pass."""
    if not report or not report.get("available") or not report.get("total"):
        return "first"
    if report.get("failures") or report.get("errors"):
        return "failed"
    if report.get("skipped") or report.get("passed") != report["total"]:
        return "partial"
    return "complete"
