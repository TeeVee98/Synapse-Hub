# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Deterministic-first execution surface escalation router."""

from __future__ import annotations

from typing import Tuple

from tools.computer_use.contracts import CuSurfaceSelectionDTO, ExecutionSurface

ESCALATION_LADDER: Tuple[ExecutionSurface, ...] = (
    "instant",
    "cli_api",
    "playwright",
    "appium",
    "desktop_ax",
    "visual_som",
    "coordinate",
)


def select_execution_surface(
    task_summary: str,
    *,
    is_instant: bool = False,
    has_api: bool = False,
    has_dom: bool = False,
    has_mobile_session: bool = False,
    has_desktop_ax: bool = False,
    sidecar_available: bool = False,
) -> CuSurfaceSelectionDTO:
    """Select the highest-fidelity deterministic surface before pixel fallback."""
    label = (task_summary or "").strip() or "unspecified task"

    if is_instant:
        return CuSurfaceSelectionDTO(
            surface="instant",
            escalation_path=ESCALATION_LADDER,
            requires_sidecar=False,
            rationale=f"Instant deterministic route matched for '{label}'",
        )
    if has_api:
        return CuSurfaceSelectionDTO(
            surface="cli_api",
            escalation_path=ESCALATION_LADDER,
            requires_sidecar=False,
            rationale=f"Direct API/CLI route preferred for '{label}' (never drops to pixels)",
        )
    if has_dom:
        return CuSurfaceSelectionDTO(
            surface="playwright",
            escalation_path=ESCALATION_LADDER,
            requires_sidecar=False,
            rationale=f"DOM/Playwright route preferred for web task '{label}'",
        )
    if has_mobile_session:
        return CuSurfaceSelectionDTO(
            surface="appium",
            escalation_path=ESCALATION_LADDER,
            requires_sidecar=False,
            rationale=f"Active mobile session routes '{label}' via Appium",
        )
    if has_desktop_ax:
        return CuSurfaceSelectionDTO(
            surface="desktop_ax",
            escalation_path=ESCALATION_LADDER,
            requires_sidecar=True,
            rationale=f"Desktop Accessibility tree route selected for '{label}'",
        )
    if sidecar_available:
        return CuSurfaceSelectionDTO(
            surface="visual_som",
            escalation_path=ESCALATION_LADDER,
            requires_sidecar=True,
            rationale=f"No DOM/AX tree; visual SoM grounding selected for '{label}'",
        )
    return CuSurfaceSelectionDTO(
        surface="coordinate",
        escalation_path=ESCALATION_LADDER,
        requires_sidecar=True,
        rationale=f"Last-resort coordinate fallback selected for '{label}'",
    )
