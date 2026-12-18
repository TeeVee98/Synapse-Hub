# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
"""Refresh the single-file validator from the supported stdlib catalog parser.

The fallback supports the skill catalog subset. Unlike PyYAML it rejects
duplicate keys, does not resolve aliases and retains most scalars as strings.
"""
from __future__ import annotations

import argparse
import ast
from pathlib import Path
import sys
import textwrap
from typing import Sequence

VALIDATOR = Path(__file__).with_name("validate_skills_schema.py")
SOURCE = Path(__file__).resolve().parents[1] / "core/frontmatter_parser.py"
BEGIN = "    # BEGIN generated catalog helpers (sync_catalog_fallback.py)"
END = "    # END generated catalog helpers"
HELPERS = ("_scalar", "_catalog_value", "_parse_catalog")


def render(source: str, validator: str) -> str:
    """Replace only the marked region, requiring every helper exactly once."""
    prefix, body = validator.split(BEGIN)
    _, suffix = body.split(END)
    if validator.count(END) != 1:
        raise ValueError("Unexpected catalog end marker")
    nodes = [node for node in ast.parse(source).body
             if isinstance(node, ast.FunctionDef) and node.name in HELPERS]
    if tuple(node.name for node in nodes) != HELPERS:
        raise ValueError("Missing, reordered or ambiguous catalog helpers")
    lines = source.splitlines()
    helpers = "\n\n".join("\n".join(lines[n.lineno - 1:n.end_lineno]) for n in nodes)
    output = prefix + BEGIN + "\n" + textwrap.indent(helpers, "    ") + "\n" + END + suffix
    ast.parse(output)
    return output


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    try:
        current = VALIDATOR.read_text("utf8")
        expected = render(SOURCE.read_text("utf8"), current)
        if current == expected:
            return 0
        if args.check:
            print("Catalog helper drift. Run sync_catalog_fallback.py --write", file=sys.stderr)
            return 1
        VALIDATOR.write_text(expected, encoding="utf8", newline="\n")
        return 0
    except (ValueError, SyntaxError, OSError) as exc:
        print(f"Cannot synchronize catalog helpers: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
