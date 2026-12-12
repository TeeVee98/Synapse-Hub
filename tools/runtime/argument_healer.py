# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Recover encoded tool arguments when the declared schema confirms the new value."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any, Dict


@dataclass(frozen=True)
class ArgumentHealReceiptDTO:
    healed: bool
    healed_fields: tuple[str, ...]
    debris_stripped_fields: tuple[str, ...]
    arguments: dict[str, object]


def strip_membership_debris(value: str) -> str:
    return value.strip(" \t\r\n:'\"`")


_TYPES = {
    "string": (str,), "boolean": (bool,), "integer": (int,), "number": (int, float),
    "array": (list,), "object": (dict,), "null": (type(None),),
}


def _same_literal(value: object, literal: object) -> bool:
    return type(value) is type(literal) and value == literal


def _matches(value: object, schema: Dict[str, Any]) -> bool:
    """Check the supported discriminators together, declining unconstrained coercion."""
    if not schema.keys() & {"type", "enum", "choices", "anyOf", "const"}:
        return False
    if "type" in schema:
        kinds = schema["type"]
        kinds = kinds if isinstance(kinds, list) else [kinds]
        if not any(type(value) in _TYPES.get(kind, ()) for kind in kinds if isinstance(kind, str)):
            return False
    if isinstance(value, float) and not math.isfinite(value):
        return False
    if "const" in schema and not _same_literal(value, schema["const"]):
        return False
    for key in ("enum", "choices"):
        if key in schema:
            options = schema[key]
            if not isinstance(options, list) or not any(_same_literal(value, item) for item in options):
                return False
    if "anyOf" in schema:
        branches = schema["anyOf"]
        return isinstance(branches, list) and any(
            isinstance(branch, dict) and _matches(value, branch) for branch in branches
        )
    return True


def _has_membership(schema: Dict[str, Any]) -> bool:
    if schema.keys() & {"enum", "choices", "const"}:
        return True
    branches = schema.get("anyOf")
    return isinstance(branches, list) and any(
        isinstance(branch, dict) and _has_membership(branch) for branch in branches
    )


def heal_encoded_arguments(
    args: object, properties_schema: dict[str, dict[str, object]],
) -> ArgumentHealReceiptDTO:
    arguments = dict(args) if isinstance(args, dict) else {}
    healed = []
    stripped = []
    for field, value in arguments.items():
        schema = properties_schema.get(field)
        if not isinstance(schema, dict) or not isinstance(value, str) or _matches(value, schema):
            continue
        try:
            candidate = json.loads(value)
        except (ValueError, RecursionError):
            candidate = value
        if _matches(candidate, schema):
            arguments[field] = candidate
        elif _has_membership(schema) and _matches(clean := strip_membership_debris(value), schema):
            arguments[field] = clean
            stripped.append(field)
        else:
            continue
        healed.append(field)
    return ArgumentHealReceiptDTO(bool(healed), tuple(healed), tuple(stripped), arguments)
