#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/core/frontmatter_parser.py — Leaf YAML Frontmatter Parser.

Zero-cycle leaf module shared by `tools/hub/sync_skills_manifest.py` and
`tools/lint/validate_skills_schema.py`.
"""

from __future__ import annotations

import importlib.util
import json
import re
from typing import Any, Dict, List, Optional, Tuple


def _scalar(value: str) -> str:
    """Read a single catalog scalar, retaining URL fragments and quoted comments."""
    if value.startswith('"'):
        match = re.fullmatch(r'("(?:[^"\\]|\\.)*")(?:\s+#.*)?', value)
        if not match:
            raise ValueError("invalid double-quoted scalar")
        return str(json.loads(match.group(1)))
    if value.startswith("'"):
        match = re.fullmatch(r"'((?:[^']|'')*)'(?:\s+#.*)?", value)
        if not match:
            raise ValueError("invalid single-quoted scalar")
        return match.group(1).replace("''", "'")
    comment = re.search(r"\s+#", value)
    plain = value[:comment.start()] if comment else value
    if not plain or plain.startswith("#") or re.search(r":(?:\s|$)", plain):
        raise ValueError("expected a scalar, quote text containing ': '")
    return plain


def _catalog_value(key: str, value: str) -> object:
    if value.startswith("["):
        match = re.fullmatch(r"\[(.*)\](?:\s+#.*)?", value)
        if not match:
            raise ValueError("invalid inline list")
        items = match.group(1).strip()
        result = []
        while items:
            token = re.match(r"""("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^'",][^,]*)\s*(?:,|$)""", items)
            if not token:
                raise ValueError("invalid inline list item")
            result.append(_scalar(token.group(1).strip()))
            items = items[token.end():].lstrip()
        return result
    scalar = _scalar(value)
    if key == "freshness_ttl_days" and value.isdecimal():
        return int(scalar)
    return scalar


def _parse_catalog(text: str) -> Dict[str, Any]:
    """Support top-level scalars, flat maps and ordered scalar lists only."""
    data: Dict[str, Any] = {}
    key = ""
    section = ""
    indent = None
    for number, raw in enumerate(text.splitlines(), start=2):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            if not raw[0].isspace():
                indent = None
                key, sep, value = line.partition(":")
                key, value = key.strip(), value.strip()
                if not sep or not key:
                    raise ValueError("expected a field and ':'")
                if key in data:
                    raise ValueError("duplicate field")
                if not value or value.startswith("#"):
                    section = key
                    data[key] = None
                else:
                    section = ""
                    data[key] = _catalog_value(key, value)
                continue

            if not section:
                raise ValueError("unexpected indentation")
            prefix = raw[:len(raw) - len(raw.lstrip())]
            if indent is None:
                indent = prefix
            if prefix != indent:
                raise ValueError("inconsistent indentation")
            block = data[section]
            if line.startswith("- "):
                if block is None:
                    block = data[section] = []
                if not isinstance(block, list):
                    raise ValueError("mixed list and mapping")
                block.append(_scalar(line[2:].strip()))
            else:
                child, sep, value = line.partition(":")
                if not sep or not child:
                    raise ValueError("expected a mapping entry or list item")
                if block is None:
                    block = data[section] = {}
                if not isinstance(block, dict):
                    raise ValueError("mixed list and mapping")
                if child.strip() in block:
                    raise ValueError("duplicate mapping entry")
                block[child.strip()] = _scalar(value.strip())
        except ValueError as exc:
            raise ValueError(f"Line {number} ({key}): {exc}") from exc
    if not data:
        raise ValueError("Expected a frontmatter mapping")
    return data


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

    try:
        return _parse_catalog(fm_text), body, []
    except ValueError as exc:
        return None, "", [str(exc)]


__all__ = ["parse_yaml_frontmatter"]
