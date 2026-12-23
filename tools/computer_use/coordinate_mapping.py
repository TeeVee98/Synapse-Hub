# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""HiDPI/Retina, multi-monitor, and norm1000 coordinate mapping utilities."""

from __future__ import annotations

from typing import Literal, Tuple

CoordSpace = Literal["pixels", "norm1000"]


def map_screenshot_to_global(
    x: float,
    y: float,
    *,
    screenshot_size: Tuple[int, int],
    display_bounds: Tuple[int, int, int, int],
    coord_space: CoordSpace = "pixels",
) -> Tuple[int, int]:
    """Map screenshot-space or norm1000 coordinates into clamped global logical points."""
    shot_w, shot_h = screenshot_size
    origin_x, origin_y, logical_w, logical_h = display_bounds
    if shot_w <= 0 or shot_h <= 0:
        raise ValueError(f"screenshot_size must be positive, got {screenshot_size}")
    if logical_w <= 0 or logical_h <= 0:
        raise ValueError(f"display_bounds width/height must be positive, got {display_bounds}")

    if coord_space == "pixels":
        rel_x = float(x) / float(shot_w)
        rel_y = float(y) / float(shot_h)
    elif coord_space == "norm1000":
        rel_x = float(x) / 1000.0
        rel_y = float(y) / 1000.0
    else:
        raise ValueError(f"Unsupported coord_space: {coord_space!r}")

    clamped_rx = max(0.0, min(1.0, rel_x))
    clamped_ry = max(0.0, min(1.0, rel_y))
    gx = origin_x + int(round(clamped_rx * logical_w))
    gy = origin_y + int(round(clamped_ry * logical_h))
    gx = max(origin_x, min(origin_x + logical_w - 1, gx))
    gy = max(origin_y, min(origin_y + logical_h - 1, gy))
    return gx, gy
