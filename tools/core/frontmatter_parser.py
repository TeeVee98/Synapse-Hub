#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/core/frontmatter_parser.py — Leaf YAML Frontmatter Parser.

Zero-cycle leaf module shared by `tools/core/sync_skills_manifest.py` and
`tools/lint/validate_skills_schema.py`.
"""

from __future__ import annotations

import importlib.util
import re
from typing import Any, Dict, List, Optional, Tuple


def parse_yaml_frontmatter(content: str) -> Tuple[Optional[Dict[str, Any]], str, List[str]]:
    """Extracts and parses YAML frontmatter without external pyyaml dependency.

    Falls back to yaml.safe_load if pyyaml is installed.
    """
    errors: List[str] = []
    if not content.startswith("---"):
        return None, "", ["File does not start with '---' delimiter on line 1"]

    match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", content, re.DOTALL)
    if not match:
        return None, "", ["Frontmatter missing closing '---' delimiter"]

    fm_text = match.group(1)
    body = match.group(2)

    # If PyYAML is available, use it directly
    if importlib.util.find_spec("yaml") is not None:
        import yaml

        try:
            loaded: Any = yaml.safe_load(fm_text)
            if isinstance(loaded, dict):
                return loaded, body, []
            errors.append("PyYAML failed to parse frontmatter as a dictionary")
            return None, "", errors
        except yaml.YAMLError as y_err:
            errors.append(f"PyYAML syntax error: {y_err}")
            return None, "", errors

    # Pure Python stdlib parser for frontmatter
    data: Dict[str, Any] = {}
    current_section: Optional[str] = None

    for line_no, raw_line in enumerate(fm_text.splitlines(), 1):
        line = raw_line.rstrip()
        if not line or line.strip().startswith("#"):
            continue

        indent = len(line) - len(line.lstrip())
        stripped = line.strip()

        if indent == 0:
            if ":" not in stripped:
                errors.append(f"Line {line_no}: Invalid YAML key-value syntax: '{stripped}'")
                continue
            key, val = stripped.split(":", 1)
            key, val = key.strip(), val.strip()
            if not val:
                current_section = key
                data[current_section] = {}
            else:
                current_section = None
                data[key] = val.strip("\"'")
        elif indent >= 2 and current_section:
            if ":" not in stripped:
                errors.append(f"Line {line_no}: Invalid child YAML syntax in '{current_section}': '{stripped}'")
                continue
            ckey, cval = stripped.split(":", 1)
            ckey, cval = ckey.strip(), cval.strip().strip("\"'")
            section_map = data.get(current_section)
            if isinstance(section_map, dict):
                section_map[ckey] = cval

    return data, body, errors


__all__ = ["parse_yaml_frontmatter"]
