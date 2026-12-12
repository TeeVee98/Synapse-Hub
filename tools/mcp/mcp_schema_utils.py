#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/mcp/mcp_schema_utils.py — Leaf MCP Schema & Output Cap Helpers.

Zero-cycle leaf module shared by `tools/mcp/mcp_server.py` and
`tools/mcp/synapse_meta_mcp.py`. Must NOT import `tools.core.verify_all`,
`tools.api.*`, or `tools.mcp.mcp_server`.
"""

from __future__ import annotations

import os
import sys
from typing import Any, Dict, FrozenSet, Optional

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.context.output_budget import (  # noqa: E402
    DEFAULT_INLINE_MAX_BYTES,
    BudgetFitResultDTO,
    fit_sections_to_utf8_budget,
    truncate_head_tail_utf8_bytes,
)
from tools.context.output_offloader import reserve_secure_spill  # noqa: E402

_MINIMAL_SCHEMA_STRIPPED_KEYWORDS: FrozenSet[str] = frozenset(
    {
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minItems",
        "maxItems",
        "minLength",
        "maxLength",
        "pattern",
        "multipleOf",
    }
)


def sanitize_schema_to_minimal_subset(schema_node: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively strips JSON Schema range/pattern keywords while preserving property names like 'pattern'."""
    out: Dict[str, Any] = {}
    for key, value in schema_node.items():
        if key in _MINIMAL_SCHEMA_STRIPPED_KEYWORDS:
            continue
        if key == "properties" and isinstance(value, dict):
            props: Dict[str, Any] = {}
            for prop_name, prop_schema in value.items():
                props[prop_name] = (
                    sanitize_schema_to_minimal_subset(prop_schema)
                    if isinstance(prop_schema, dict)
                    else prop_schema
                )
            out["properties"] = props
        elif isinstance(value, dict):
            out[key] = sanitize_schema_to_minimal_subset(value)
        elif isinstance(value, list):
            out[key] = [
                sanitize_schema_to_minimal_subset(item) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            out[key] = value
    return out


def enforce_mcp_inline_cap(
    tool_name: str,
    raw_text: str,
    max_bytes: int = DEFAULT_INLINE_MAX_BYTES,
    spill_dir: Optional[str] = None,
) -> BudgetFitResultDTO:
    """Guarantees MCP tool text output is <= max_bytes UTF-8 and appends a spill footer on truncation."""
    limit = max(64, int(max_bytes))
    raw_bytes = len(raw_text.encode("utf-8", errors="replace"))
    if raw_bytes <= limit:
        return BudgetFitResultDTO(
            text=raw_text,
            byte_length=raw_bytes,
            truncated=False,
            collapsed_green_lines=0,
            spill_path=None,
        )

    reservation = reserve_secure_spill(
        tool_name=tool_name,
        raw_content=raw_text,
        available_body_bytes=limit,
        total_max_bytes=limit,
        spill_dir=spill_dir,
    )
    body_budget = limit - reservation.footer_bytes if reservation is not None else limit
    fitted = fit_sections_to_utf8_budget([raw_text], max_bytes=body_budget, truncate_mode="head-tail")

    footer = reservation.commit() if reservation is not None else None
    if footer:
        combined = f"{fitted.text}{footer}"
        if len(combined.encode("utf-8")) > limit:
            avail = max(64, limit - len(footer.encode("utf-8")))
            combined = f"{truncate_head_tail_utf8_bytes(fitted.text, avail)}{footer}"
        return BudgetFitResultDTO(
            text=combined,
            byte_length=len(combined.encode("utf-8")),
            truncated=True,
            collapsed_green_lines=fitted.collapsed_green_lines,
            spill_path=reservation.candidate_path if reservation is not None else None,
        )

    return BudgetFitResultDTO(
        text=fitted.text,
        byte_length=fitted.byte_length,
        truncated=True,
        collapsed_green_lines=fitted.collapsed_green_lines,
        spill_path=None,
    )


__all__ = [
    "_MINIMAL_SCHEMA_STRIPPED_KEYWORDS",
    "DEFAULT_INLINE_MAX_BYTES",
    "BudgetFitResultDTO",
    "enforce_mcp_inline_cap",
    "sanitize_schema_to_minimal_subset",
]
