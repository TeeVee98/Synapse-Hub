# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""HiDPI/Retina, multi-monitor, and norm1000 coordinate mapping utilities."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from typing import Literal, Tuple

CoordSpace = Literal["pixels", "norm1000"]
LiveCoordSpace = Literal["live_norm999", "pixels", "norm1000"]


@dataclass(frozen=True)
class HitPoint:
    """Validated logical global display coordinate bound to its transform digest."""

    display_id: str
    logical_x: float
    logical_y: float
    transform_hash: str


def _require_finite_number(val: object, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {val!r}")
    num = float(val)
    if not math.isfinite(num):
        raise ValueError(f"{name} must be finite, got {val!r}")
    return num


def map_live_point_to_global(
    x: float,
    y: float,
    *,
    display_id: str,
    display_bounds: Tuple[int, int, int, int],
    frame_size: Tuple[int, int],
    coord_space: LiveCoordSpace = "live_norm999",
    scale: float = 1.0,
    window_origin: Tuple[float, float] = (0.0, 0.0),
    crop_box: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0),
    padding: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0),
    expected_geometry_hash: str = "",
    actual_geometry_hash: str = "",
) -> HitPoint:
    """Invert Live 0..999 / norm1000 / pixel point through padding, crop, scale, and origin without clamping."""
    if not isinstance(display_id, str) or not display_id.strip():
        raise ValueError("display_id must be a non-empty string")
    clean_disp = display_id.strip()
    fx = _require_finite_number(x, "x")
    fy = _require_finite_number(y, "y")
    sc = _require_finite_number(scale, "scale")
    if sc <= 0.0:
        raise ValueError(f"scale must be positive, got {sc}")
    origin_x, origin_y, logical_w, logical_h = display_bounds
    frame_w, frame_h = frame_size
    if frame_w <= 0 or frame_h <= 0:
        raise ValueError(f"frame_size must be positive, got {frame_size}")
    if logical_w <= 0 or logical_h <= 0:
        raise ValueError(f"display_bounds width/height must be positive, got {display_bounds}")
    if expected_geometry_hash and expected_geometry_hash != actual_geometry_hash:
        raise ValueError("obsolete geometry hash: frame transform is stale")

    pad_l, pad_t, pad_r, pad_b = (_require_finite_number(v, "padding") for v in padding)
    if min(pad_l, pad_t, pad_r, pad_b) < 0.0:
        raise ValueError("padding values must be non-negative")
    content_w = float(frame_w) - pad_l - pad_r
    content_h = float(frame_h) - pad_t - pad_b
    if content_w <= 0.0 or content_h <= 0.0:
        raise ValueError("padding exceeds frame dimensions")

    win_ox = _require_finite_number(window_origin[0], "window_origin_x")
    win_oy = _require_finite_number(window_origin[1], "window_origin_y")
    crop_x, crop_y, crop_w, crop_h = (_require_finite_number(v, "crop_box") for v in crop_box)
    if crop_w < 0.0 or crop_h < 0.0:
        raise ValueError("crop_box dimensions must be non-negative")

    if coord_space == "live_norm999":
        if fx < 0.0 or fx > 999.0 or fy < 0.0 or fy > 999.0:
            raise ValueError(f"live_norm999 coordinate out-of-frame: ({fx}, {fy})")
        px = (fx / 999.0) * float(frame_w - 1)
        py = (fy / 999.0) * float(frame_h - 1)
    elif coord_space == "norm1000":
        if fx < 0.0 or fx > 1000.0 or fy < 0.0 or fy > 1000.0:
            raise ValueError(f"norm1000 coordinate out-of-frame: ({fx}, {fy})")
        px = (fx / 1000.0) * float(frame_w)
        py = (fy / 1000.0) * float(frame_h)
    elif coord_space == "pixels":
        if fx < 0.0 or fx >= float(frame_w) or fy < 0.0 or fy >= float(frame_h):
            raise ValueError(f"pixel coordinate out-of-frame: ({fx}, {fy})")
        px = fx
        py = fy
    else:
        raise ValueError(f"Unsupported coord_space: {coord_space!r}")

    if px < pad_l or px >= float(frame_w) - pad_r or py < pad_t or py >= float(frame_h) - pad_b:
        raise ValueError(f"coordinate hits letterbox padding outside frame content: ({px}, {py})")

    unpad_x = px - pad_l
    unpad_y = py - pad_t
    if crop_w > 0.0 and crop_h > 0.0:
        src_x = crop_x + (unpad_x / content_w) * crop_w
        src_y = crop_y + (unpad_y / content_h) * crop_h
    else:
        src_x = unpad_x
        src_y = unpad_y

    gx = float(origin_x) + win_ox + (src_x / sc)
    gy = float(origin_y) + win_oy + (src_y / sc)
    if (
        gx < float(origin_x)
        or gx >= float(origin_x + logical_w)
        or gy < float(origin_y)
        or gy >= float(origin_y + logical_h)
    ):
        raise ValueError(f"mapped point ({gx}, {gy}) falls outside display bounds {display_bounds}")

    payload = (
        f"{clean_disp}|{display_bounds}|{frame_size}|{coord_space}|{sc:.6f}|"
        f"{win_ox:.3f},{win_oy:.3f}|{crop_box}|{padding}|{actual_geometry_hash}"
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return HitPoint(
        display_id=clean_disp,
        logical_x=round(gx, 3),
        logical_y=round(gy, 3),
        transform_hash=digest,
    )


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
